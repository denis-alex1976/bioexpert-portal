from datetime import datetime
import streamlit as st
import pandas as pd
from typing import Dict, Any

from audit_logger import log_activity, save_client_report
from auth_rbac import has_access
from doc_workflow_engine import build_docx_bytes, build_pdf_bytes, render_printable_html
from ration_engine import (
    GROUP_RATION_PRESETS,
    FEEDS_JSONL,
    NASEM_JSONL,
    RYAD_JSONL,
    apply_biochem_corrections_to_ration,
    load_feeds_from_jsonl,
    append_feed_to_jsonl,
    delete_custom_feed_from_jsonl,
    optimize_ration_linprog,
    publish_feed_in_jsonl,
    load_biochem_feed_rules,
    calculate_requirements_dual,
    evaluate_ration_full,
)


def _render_photo_helper(key_prefix: str) -> None:
    """Панель загрузки фото/скана рационной ведомости или протокола анализа кормов."""
    with st.expander("📷 Загрузить фото / скан ведомости или протокола анализа кормов", expanded=False):
        up = st.file_uploader(
            "Прикрепите фото ведомости / протокола лаборатории (JPG, PNG, PDF)",
            type=["png", "jpg", "jpeg", "pdf"],
            key=f"{key_prefix}_photo",
        )
        if up is not None:
            if up.type.startswith("image/"):
                st.image(up, caption=f"Документ для сверки: {up.name}", use_container_width=True)
            else:
                st.info(f"📄 Загружен документ: **{up.name}** ({round(up.size / 1024, 1)} КБ).")


def render_ration_builder_module() -> None:
    st.title("Биоэксперт: Составление, аудит и оптимизация рационов КРС")

    feeds_db = load_feeds_from_jsonl()
    if not feeds_db:
        st.error("⚠️ База кормов `feeding_db/feeds_composition.jsonl` не найдена. Запустите `python build_feeds_and_rules_db.py`.")
        return

    # =========================================================================
    # ЛЕВЫЙ САЙДБАР: ВСЕ НАСТРОЙКИ, СТАНДАРТЫ, ГЛУБИНА И СПРАВОЧНИКИ
    # =========================================================================
    with st.sidebar:
        st.header("1. Стандарт и режим работы")
        if has_access("rb_opt_dual_standard"):
            std_label = st.radio(
                "Система нормирования:",
                ["NASEM 2021 (8-е изд.)", "В. Г. Рядчиков (2014)"],
                key="rb_standard_radio",
            )
            standard_code = "NASEM_2021" if "NASEM" in std_label else "RYADCHIKOV_2014"
        else:
            std_label = "NASEM 2021 (8-е изд.)"
            standard_code = "NASEM_2021"

        avail_modes = ["1. Аудит фактического рациона", "2. Составление рациона «с нуля» / из эталона"]
        if has_access("rb_mode_biochem_fix"):
            avail_modes.append("3. Коррекция рациона под биохимию крови")
        work_mode = st.radio("Режим специалиста:", avail_modes, key="rb_work_mode")

        st.header("2. Глубина расчёта")
        st.checkbox("Уровень 1: Базовый (СВ, ОЭ, СБ, НДК, КДК, Крахмал, Ca:P)", value=True, disabled=True, key="rb_lvl1")
        lvl_protein_aa = st.checkbox("Уровень 2: Белок (РРБ, НРБ, ОБ) и 9 аминокислот", value=True, key="rb_lvl2") if has_access("rb_lvl_protein_aa") else False
        lvl_minerals_dcad = st.checkbox("Уровень 3: Доступные Ca/P, КАБ (DCAD) и микроэлементы", value=True, key="rb_lvl3") if has_access("rb_lvl_minerals_dcad") else False

        st.header("3. Группа и продуктивность")
        grp_names = list(GROUP_RATION_PRESETS.keys())
        sel_grp = st.selectbox("Технологическая группа КРС:", grp_names, key="rb_group_sel")
        preset = GROUP_RATION_PRESETS[sel_grp]
        stage_code = preset["stage_code"]

        bw_kg = st.number_input("Живая масса (кг)", 80.0, 950.0, float(preset["bw_kg"]), 10.0, key="rb_bw")
        milk_kg = st.number_input("Удой молока (кг/сут)", 0.0, 75.0, float(preset["milk_kg"]), 1.0, key="rb_milk")
        c_mf, c_mp = st.columns(2)
        fat_pct = c_mf.number_input("Жир (%)", 0.0, 6.5, float(preset["fat_pct"]), 0.1, key="rb_fat")
        prot_pct = c_mp.number_input("Белок (%)", 0.0, 5.0, float(preset["prot_pct"]), 0.1, key="rb_prot")
        c_lw, c_pr = st.columns(2)
        lact_week = c_lw.number_input("Неделя лакт.", 0, 60, int(preset["lact_week"]), 1, key="rb_lweek")
        preg_days = c_pr.number_input("Стельность (дн.)", 0, 285, int(preset["preg_days"]), 5, key="rb_preg")

        if has_access("rb_func_custom_feed"):
            st.header("4. Свой корм хозяйства")
            with st.expander("➕ Добавить корм по анализу"):
                new_fname = st.text_input("Название корма", placeholder="Сенаж злаковый 2026", key="rb_nf_name")
                new_ftype = st.selectbox("Тип", ["roughage", "concentrate", "mineral"], format_func=lambda x: {"roughage": "Объёмистый", "concentrate": "Концентрат", "mineral": "Мин./Буфер"}[x], key="rb_nf_type")
                s1, s2 = st.columns(2)
                new_dm = s1.number_input("СВ (%)", 10.0, 100.0, 45.0, 1.0, key="rb_nf_dm")
                new_price = s2.number_input("Цена BYN/т", 0.0, 10000.0, 90.0, 5.0, key="rb_nf_price")
                s3, s4 = st.columns(2)
                new_me = s3.number_input("ОЭ (МДж)", 0.0, 40.0, 9.5, 0.1, key="rb_nf_me")
                new_cp = s4.number_input("СБ (г/кг)", 0.0, 1500.0, 145.0, 5.0, key="rb_nf_cp")
                s5, s6 = st.columns(2)
                new_ndf = s5.number_input("НДК (г/кг)", 0.0, 900.0, 480.0, 10.0, key="rb_nf_ndf")
                new_starch = s6.number_input("Крахмал (г/кг)", 0.0, 800.0, 20.0, 5.0, key="rb_nf_starch")
                s7, s8 = st.columns(2)
                new_ca = s7.number_input("Ca (г/кг)", 0.0, 400.0, 8.5, 0.5, key="rb_nf_ca")
                new_p = s8.number_input("P (г/кг)", 0.0, 250.0, 2.8, 0.2, key="rb_nf_p")

                if st.button("💾 Сохранить корм в базу", key="rb_nf_save", use_container_width=True):
                    if new_fname.strip():
                        rec = {
                            "id": f"custom_{abs(hash(new_fname)) % 100000}",
                            "name": new_fname.strip(),
                            "type": new_ftype,
                            "dm_pct": new_dm, "me_mj": new_me, "nel_mj": round(new_me * 0.63, 2),
                            "cp_g": new_cp, "rup_pct_cp": 28.0, "rup_dig": 0.70,
                            "ndf_g": new_ndf, "adf_g": round(new_ndf * 0.62, 1), "ee_g": 30.0, "ash_g": 75.0,
                            "nfc_g": max(0.0, round(1000.0 - new_cp - new_ndf - 105.0, 1)),
                            "starch_g": new_starch, "sugar_g": 35.0,
                            "ca_g": new_ca, "ca_bio": 0.35 if new_ftype == "roughage" else 0.65,
                            "p_g": new_p, "p_bio": 0.65,
                            "mg_g": 2.2, "k_g": 18.0 if new_ftype == "roughage" else 5.0,
                            "na_g": 0.5, "cl_g": 4.0 if new_ftype == "roughage" else 1.0, "s_g": 2.0,
                            "eaa_rup_pct": {"His": 1.8, "Ile": 3.5, "Leu": 6.5, "Lys": 3.8, "Met": 1.4, "Phe": 4.1, "Thr": 3.7, "Trp": 1.1, "Val": 4.7},
                            "price_byn_t": new_price,
                        }
                        append_feed_to_jsonl(rec)
                        st.session_state["rb_toast"] = f"✅ Корм «{new_fname.strip()}» добавлен в базу!"
                        st.rerun()
                    else:
                        st.warning("Введите название корма.")

            cur_u = st.session_state.get("auth_user") or {}
            u_name, u_role = cur_u.get("username", ""), cur_u.get("role", "user")
            custom_feeds = {
                k: v for k, v in feeds_db.items()
                if "created_by" in v and (u_role == "superadmin" or v.get("created_by") == u_name)
            }
            if custom_feeds:
                with st.expander("🗑️ Управление добавленными кормами"):
                    sel_cf = st.selectbox(
                        "Выберите корм:",
                        list(custom_feeds.keys()),
                        format_func=lambda x: f"{x} [автор: {custom_feeds[x].get('created_by')}]",
                        key="rb_del_cf_sel",
                    )
                    c_d1, c_d2 = st.columns(2)
                    if c_d1.button("🗑️ Удалить", key="rb_del_cf_btn", use_container_width=True):
                        if delete_custom_feed_from_jsonl(sel_cf):
                            st.session_state["rb_toast"] = f"🗑️ Корм «{sel_cf}» удалён!"
                            st.rerun()
                    if u_role == "superadmin" and not custom_feeds[sel_cf].get("is_global", False):
                        if c_d2.button("⭐ Для всех", key="rb_pub_cf_btn", use_container_width=True):
                            if publish_feed_in_jsonl(sel_cf):
                                st.session_state["rb_toast"] = f"⭐ Корм «{sel_cf}» опубликован для всех!"
                                st.rerun()

        if has_access("rb_func_jsonl_io"):
            st.header("5. База норм (.jsonl)")
            with st.expander("📂 Импорт / Экспорт справочников"):
                if FEEDS_JSONL.exists():
                    st.download_button("⬇️ Скачать корма (.jsonl)", FEEDS_JSONL.read_bytes(), file_name="feeds_composition.jsonl", use_container_width=True)
                if NASEM_JSONL.exists():
                    st.download_button("⬇️ Скачать нормы NASEM 2021", NASEM_JSONL.read_bytes(), file_name="norms_nasem_2021.jsonl", use_container_width=True)
                if RYAD_JSONL.exists():
                    st.download_button("⬇️ Скачать нормы Рядчикова", RYAD_JSONL.read_bytes(), file_name="norms_ryadchikov.jsonl", use_container_width=True)
                up_jsonl = st.file_uploader("Загрузить обновлённый .jsonl", type=["jsonl"], key="rb_upload_jsonl")
                if up_jsonl is not None:
                    t_file = st.selectbox("Целевой файл:", ["feeds_composition.jsonl", "norms_nasem_2021.jsonl", "norms_ryadchikov.jsonl"], key="rb_target_jsonl")
                    if st.button("✅ Применить файл", key="rb_apply_jsonl", use_container_width=True):
                        (FEEDS_JSONL.parent / t_file).write_bytes(up_jsonl.getvalue())
                        st.session_state["rb_toast"] = f"✅ Файл {t_file} обновлён!"
                        st.rerun()

        if has_access("rb_func_lab_import"):
            st.header("6. Импорт анализов кормов")
            with st.expander("📄 Загрузить протокол кормов (.xlsx / .docx)"):
                import io
                tpl_df = pd.DataFrame([{
                    "Название корма": "Сенаж люцерновый траншея 1",
                    "Тип (roughage/concentrate/mineral)": "roughage",
                    "СВ %": 46.5, "ОЭ МДж/кг": 9.4, "СБ г/кг": 162.0, "НДК г/кг": 455.0,
                    "Крахмал г/кг": 18.0, "Сахар г/кг": 22.0, "Ca г/кг": 15.5, "P г/кг": 2.3, "Цена BYN/т": 95.0,
                }])
                buf_xl = io.BytesIO()
                tpl_df.to_excel(buf_xl, index=False)
                st.download_button("📥 Скачать Excel-шаблон анализа кормов", buf_xl.getvalue(), file_name="Shablon_analiza_kormov.xlsx", use_container_width=True)

                up_lab = st.file_uploader("Загрузить Excel (.xlsx) или Word (.docx) протокол анализа", type=["xlsx", "docx"], key="rb_lab_file")
                if up_lab is not None and st.button("✅ Распознать и добавить в базу кормов", key="rb_lab_parse_btn", use_container_width=True):
                    added_cnt = 0
                    if up_lab.name.lower().endswith(".xlsx"):
                        df_in = pd.read_excel(up_lab)
                        for idx_r, rw in df_in.iterrows():
                            vals_r = rw.tolist()
                            fn = str(vals_r[0]).strip() if len(vals_r) > 0 else ""
                            if not fn or fn.lower() == "nan":
                                continue
                            ft = str(vals_r[1]).strip() if len(vals_r) > 1 else "roughage"
                            if ft not in ("roughage", "concentrate", "mineral"):
                                ft = "roughage"
                            def _num_c(i: int, d: float) -> float:
                                return float(vals_r[i]) if len(vals_r) > i and pd.notna(vals_r[i]) else d
                            dm_v, me_v, cp_v = _num_c(2, 45.0), _num_c(3, 9.5), _num_c(4, 140.0)
                            ndf_v, st_v, sg_v = _num_c(5, 480.0), _num_c(6, 20.0), _num_c(7, 30.0)
                            ca_v, p_v, pr_v = _num_c(8, 8.0), _num_c(9, 2.5), _num_c(10, 90.0)
                            append_feed_to_jsonl({
                                "id": f"lab_{abs(hash(fn)) % 100000}_{idx_r}",
                                "name": fn, "type": ft, "dm_pct": dm_v, "me_mj": me_v, "nel_mj": round(me_v * 0.63, 2),
                                "cp_g": cp_v, "rup_pct_cp": 28.0, "rup_dig": 0.70, "ndf_g": ndf_v, "adf_g": round(ndf_v * 0.62, 1),
                                "ee_g": 30.0, "ash_g": 75.0, "nfc_g": max(0.0, round(1000.0 - cp_v - ndf_v - 105.0, 1)),
                                "starch_g": st_v, "sugar_g": sg_v, "ca_g": ca_v, "ca_bio": 0.35 if ft == "roughage" else 0.65,
                                "p_g": p_v, "p_bio": 0.65, "mg_g": 2.2, "k_g": 18.0, "na_g": 0.5, "cl_g": 4.0, "s_g": 2.0,
                                "eaa_rup_pct": {"His": 1.8, "Ile": 3.5, "Leu": 6.5, "Lys": 3.8, "Met": 1.4, "Phe": 4.1, "Thr": 3.7, "Trp": 1.1, "Val": 4.7},
                                "price_byn_t": pr_v,
                            })
                            added_cnt += 1
                    elif up_lab.name.lower().endswith(".docx"):
                        import docx, re
                        doc_f = docx.Document(up_lab)
                        full_t = "\n".join(p.text for p in doc_f.paragraphs)
                        for tbl in doc_f.tables:
                            for row_t in tbl.rows:
                                full_t += "\n" + " | ".join(c.text.strip() for c in row_t.cells)
                        def _grab(pat: str, default_v: float) -> float:
                            m = re.search(pat, full_t, flags=re.IGNORECASE)
                            return float(m.group(1).replace(",", ".")) if m else default_v
                        dm_v = _grab(r"(?:сухое вещество|св)[^\d]{0,15}(\d+(?:[.,]\d+)?)", 45.0)
                        me_v = _grab(r"(?:обменная энергия|оэ)[^\d]{0,15}(\d+(?:[.,]\d+)?)", 9.5)
                        cp_v = _grab(r"(?:сырой протеин|сырой белок|сп)[^\d]{0,15}(\d+(?:[.,]\d+)?)", 145.0)
                        ndf_v = _grab(r"(?:ндк|ndf)[^\d]{0,15}(\d+(?:[.,]\d+)?)", 480.0)
                        ca_v = _grab(r"(?:кальций|ca)[^\d]{0,15}(\d+(?:[.,]\d+)?)", 8.5)
                        p_v = _grab(r"(?:фосфор|\bp\b)[^\d]{0,15}(\d+(?:[.,]\d+)?)", 2.8)
                        append_feed_to_jsonl({
                            "id": f"docx_{abs(hash(up_lab.name)) % 100000}",
                            "name": f"{up_lab.name.rsplit('.', 1)[0]} (протокол Word)", "type": "roughage",

                            "dm_pct": dm_v, "me_mj": me_v, "nel_mj": round(me_v * 0.63, 2),
                            "cp_g": cp_v, "rup_pct_cp": 28.0, "rup_dig": 0.70, "ndf_g": ndf_v, "adf_g": round(ndf_v * 0.62, 1),
                            "ee_g": 30.0, "ash_g": 75.0, "nfc_g": max(0.0, round(1000.0 - cp_v - ndf_v - 105.0, 1)),
                            "starch_g": 20.0, "sugar_g": 30.0, "ca_g": ca_v, "ca_bio": 0.35, "p_g": p_v, "p_bio": 0.65,
                            "mg_g": 2.2, "k_g": 18.0, "na_g": 0.5, "cl_g": 4.0, "s_g": 2.0,
                            "eaa_rup_pct": {"His": 1.8, "Ile": 3.5, "Leu": 6.5, "Lys": 3.8, "Met": 1.4, "Phe": 4.1, "Thr": 3.7, "Trp": 1.1, "Val": 4.7},
                            "price_byn_t": 90.0,
                        })
                        added_cnt = 1
                    st.session_state["rb_toast"] = f"✅ Импортировано кормов из протокола: {added_cnt}!"
                    st.rerun()

    # =========================================================================
    # ОСНОВНАЯ РАБОЧАЯ ОБЛАСТЬ (ЧИСТАЯ, БЕЗ ПЕРЕГРУЗКИ НАСТРОЙКАМИ)
    # =========================================================================
    if "rb_toast" in st.session_state:
        st.toast(st.session_state.pop("rb_toast"))

    req = calculate_requirements_dual(
        standard=standard_code, stage_code=stage_code, bw_kg=bw_kg, milk_kg=milk_kg,
        fat_pct=fat_pct, prot_pct=prot_pct, lact_week=int(lact_week), preg_days=int(preg_days),
        adg_kg=float(preset["adg_kg"]),
    )

    # Информационная шапка выбранного сценария
    st.markdown(
        f"<div class='block-banner-green'>🐄 {sel_grp} &nbsp;|&nbsp; Стандарт: {std_label} &nbsp;|&nbsp; Режим: {work_mode}</div>",
        unsafe_allow_html=True,
    )

    if has_access("rb_func_upload_photo") and (work_mode.startswith("1.") or work_mode.startswith("2.")):
        _render_photo_helper("rb_main")

    # Инициализация рецепта
    state_key = f"rb_ration_{sel_grp}_{work_mode[:2]}"
    if state_key not in st.session_state:
        if work_mode.startswith("1."):
            st.session_state[state_key] = {k: 0.0 for k in feeds_db.keys()}
        else:
            st.session_state[state_key] = {k: float(preset["feeds"].get(k, 0.0)) for k in feeds_db.keys()}

    # Блок 3: Адресная коррекция под биохимию крови
    rules_list = load_biochem_feed_rules()
    if work_mode.startswith("3.") and has_access("rb_mode_biochem_fix"):
        with st.container(border=True):
            st.markdown("<div class='block-banner-amber'>🩸 Адресная перебалансировка рациона по отклонениям биохимии крови</div>", unsafe_allow_html=True)
            bio_from_session = st.session_state.get("biochem_detected_patterns", [])
            if bio_from_session:
                st.success(f"Подхвачены синдромы из модуля «Биохимия крови»: **{', '.join(bio_from_session)}**")

            pattern_labels = {r["pattern_code"]: f"{r['pattern_code']} ({', '.join(r['biochem_signs'][:2])})" for r in rules_list}
            default_codes = [c for c in bio_from_session if c in pattern_labels]
            selected_biochem_patterns = st.multiselect(
                "Выберите выявленные по крови синдромы для коррекции рецепта:",
                options=list(pattern_labels.keys()),
                default=default_codes,
                format_func=lambda x: pattern_labels.get(x, x),
                key="rb_bio_sel",
            )
            for r in rules_list:
                if r["pattern_code"] in selected_biochem_patterns:
                    st.markdown(f"**Синдром `{r['pattern_code']}`** ({', '.join(r['biochem_signs'])}) — причины в рационе: *{'; '.join(r['ration_causes'])}*")
                    for act in r["ration_actions"]:
                        st.markdown(f"- {act}")

    # Рабочие вкладки основной области
    tab_names = ["🥗 Редактор рациона и баланс (Факт vs Норма)", "🩺 Аудит рисков и задание на биохимию"]
    t_ration, t_audit = st.tabs(tab_names)

    log_activity(module_name="Рационы КРС")
    if "biochem_to_ration_bridge" in st.session_state:
        bio_br = st.session_state["biochem_to_ration_bridge"]
        b_syns = bio_br.get("syndromes", [])
        if b_syns:
            bc1, bc2 = st.columns([2.6, 1.4])
            bc1.warning(f"🔗 **Из модуля «🩸 Биохимия крови» ({bio_br.get('group')}) переданы синдромы:** {', '.join(b_syns)}")
            if bc2.button("⚡ Автокоррекция под биохимию", type="primary", use_container_width=True, key="rb_apply_bio_fix"):
                fixed_r, fix_notes = apply_biochem_corrections_to_ration(st.session_state[state_key], feeds_db, b_syns, stage_code)
                st.session_state[state_key] = fixed_r
                st.session_state["rb_toast"] = "✅ Рацион перебалансирован: " + " ".join(fix_notes)
                st.rerun()

    with t_ration:
        b_col1, b_col2, b_col3, b_col4 = st.columns(4)
        if b_col1.button("📋 Загрузить эталон группы", key="rb_btn_preset", use_container_width=True):
            st.session_state[state_key] = {k: float(preset["feeds"].get(k, 0.0)) for k in feeds_db.keys()}
            st.rerun()
        if b_col2.button("🎯 Оптимизатор цены (LP)", key="rb_btn_opt_lp", use_container_width=True):
            opt_res = optimize_ration_linprog(feeds_db, req, stage_code, st.session_state[state_key])
            if opt_res:
                st.session_state[state_key] = opt_res
                st.session_state["rb_toast"] = "🎯 Рецепт оптимизирован на минимум стоимости при 100% закрытии норм!"
                st.rerun()
            else:
                st.warning("Не удалось найти допустимое решение для текущего набора кормов — добавьте концентрат или объёмистый корм.")
        if b_col3.button("🧹 Очистить дозы (0 кг)", key="rb_btn_zero", use_container_width=True):
            st.session_state[state_key] = {k: 0.0 for k in feeds_db.keys()}
            st.rerun()
        if b_col4.button("📦 В «Кормовой бюджет»", key="rb_to_budget_btn", use_container_width=True):
            st.session_state["ration_to_budget_bridge"] = {"group": sel_grp, "feeds_kg": dict(st.session_state[state_key])}
            st.session_state["rb_toast"] = "📦 Рецепт передан в модуль «Кормовой бюджет и закупки»!"

        show_only_active = st.checkbox("Показать только корма с ненулевой дачей (> 0 кг)", value=False, key="rb_only_act")

        rows_ui = []
        for fname, fdata in feeds_db.items():
            kg_val = float(st.session_state[state_key].get(fname, 0.0))
            if show_only_active and kg_val <= 0:
                continue
            rows_ui.append({
                "Корм / Добавка": fname,
                "Группа": {"roughage": "Объёмистый", "concentrate": "Концентрат", "mineral": "Мин./Буфер"}.get(fdata["type"], fdata["type"]),
                "СВ, %": fdata["dm_pct"],
                "Дача натуры, кг/сут": kg_val,
                "СВ, кг/сут": round(kg_val * fdata["dm_pct"] / 100.0, 2),
                "Цена, BYN/т": fdata.get("price_byn_t", 0.0),
            })

        edited_df = st.data_editor(
            pd.DataFrame(rows_ui),
            use_container_width=True,
            hide_index=True,
            disabled=["Корм / Добавка", "Группа", "СВ, %", "СВ, кг/сут"],
            column_config={
                "Дача натуры, кг/сут": st.column_config.NumberColumn(min_value=0.0, max_value=60.0, step=0.05, format="%.2f"),
                "Цена, BYN/т": st.column_config.NumberColumn(min_value=0.0, max_value=50000.0, step=5.0, format="%.1f"),
            },
            key=f"rb_editor_{state_key}_{show_only_active}",
        )

        updated_ration = dict(st.session_state[state_key])
        for _, row in edited_df.iterrows():
            updated_ration[row["Корм / Добавка"]] = float(row["Дача натуры, кг/сут"])
        st.session_state[state_key] = updated_ration

        res = evaluate_ration_full(updated_ration, feeds_db, req, stage_code)
        norm_r = req.get("norm_row", {})

        st.markdown("<hr class='block-sep'>", unsafe_allow_html=True)
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Сухое вещество (СВ), кг", f"{res['tot_dmi_kg']}", f"Норма: {req['dmi_req']} кг")
        m2.metric("Обменная энергия (ОЭ), МДж", f"{res['tot_me']}", f"Норма: {req['me_req']} МДж")
        m3.metric("Сырой протеин, % СВ", f"{res['cp_pct']}%", f"Норма: {norm_r.get('cp_pct', 16.5)}%")
        m4.metric("НДК / НДК грубых, % СВ", f"{res['ndf_pct']}% / {res['fndf_pct']}%", f"Мин: {norm_r.get('ndf_min_pct', 25)}% / {norm_r.get('fndf_min_pct', 19)}%")
        m5.metric("Стоимость рациона", f"{res['cost_byn']} BYN/сут", f"Грубые/Конц: {res['rough_pct']}/{res['conc_pct']}%")

        st.markdown("<div class='block-banner-blue'>📊 Уровень 1: Базовый свод питательности и структуры рациона</div>", unsafe_allow_html=True)
        lvl1_rows = [
            {"Показатель": "Потребление сухого вещества (СВ), кг/сут", "Факт": res["tot_dmi_kg"], "Норма / Ориентир": req["dmi_req"]},
            {"Показатель": "Обменная энергия (ОЭ), МДж/сут", "Факт": res["tot_me"], "Норма / Ориентир": req["me_req"]},
            {"Показатель": "Концентрация ОЭ в 1 кг СВ, МДж", "Факт": res["me_density"], "Норма / Ориентир": norm_r.get("me_mj_kg", 10.8)},
            {"Показатель": "Сырой протеин (СБ), г/сут", "Факт": res["tot_cp"], "Норма / Ориентир": req["cp_req"]},
            {"Показатель": "Нейтрально-детергентная клетчатка (НДК), % СВ", "Факт": res["ndf_pct"], "Норма / Ориентир": f"{norm_r.get('ndf_min_pct', 25)}–{norm_r.get('ndf_max_pct', 33)}"},
            {"Показатель": "Кислотно-детергентная клетчатка (КДК), % СВ", "Факт": res["adf_pct"], "Норма / Ориентир": "≥ 17–19"},
            {"Показатель": "Неструктурные углеводы (НСУ / NFC), % СВ", "Факт": res["nfc_pct"], "Норма / Ориентир": "36–44 (лакт.) / ≤ 35 (сухост.)"},
            {"Показатель": "Крахмал / Сахар, % СВ", "Факт": f"{res['starch_pct']}% / {res['sugar_pct']}%", "Норма / Ориентир": f"Крахмал ≤ {norm_r.get('starch_max_pct', 30)}%"},
            {"Показатель": "Сахаро-протеиновое отношение", "Факт": res["sugar_cp_ratio"], "Норма / Ориентир": "0.80–1.20 : 1"},
            {"Показатель": "Сырой жир, % СВ", "Факт": res["ee_pct"], "Норма / Ориентир": "≤ 6.0%"},
            {"Показатель": "Кальций общий / Фосфор общий, г/сут", "Факт": f"{res['ca_tot']} / {res['p_tot']}", "Норма / Ориентир": f"Ca:P = {res['ca_p_ratio']} (норма 1.5–2.0)"},
        ]
        st.dataframe(pd.DataFrame(lvl1_rows), use_container_width=True, hide_index=True)

        if lvl_protein_aa:
            st.markdown("<div class='block-banner-green'>🧬 Уровень 2: Фракции протеина (РРБ, НРБ, ОБ) и 9 незаменимых аминокислот</div>", unsafe_allow_html=True)
            p_rows = [
                {"Показатель": "Расщепляемый в рубце белок (РРБ / RDP), г/сут", "Факт": res["tot_rdp"], "Норма": round(res["tot_dmi_kg"] * norm_r.get("rdp_pct", 10.0) * 10.0, 0)},
                {"Показатель": "Нерасщепляемый в рубце белок (НРБ / RUP), г/сут", "Факт": res["tot_rup"], "Норма": round(res["tot_dmi_kg"] * norm_r.get("rup_pct", 7.0) * 10.0, 0)},
                {"Показатель": "Обменный белок (ОБ / MP), г/сут", "Факт": res["mp_total"], "Норма": req["mp_req"]},
            ]
            for aa_code, aa_req_val in req["eaa_req"].items():
                p_rows.append({"Показатель": f"Усвояемая аминокислота: {aa_code}, г/сут", "Факт": res["eaa_total"].get(aa_code, 0.0), "Норма": aa_req_val})
            st.dataframe(pd.DataFrame(p_rows), use_container_width=True, hide_index=True)

        if lvl_minerals_dcad:
            st.markdown("<div class='block-banner-amber'>⚗️ Уровень 3: Доступные Ca/P, электролиты, КАБ (DCAD) и микроэлементы</div>", unsafe_allow_html=True)
            m_rows = [
                {"Показатель": "Доступный (усвояемый) Кальций Ca, г/сут", "Факт": res["ca_avail"], "Норма": req["ca_avail_req"]},
                {"Показатель": "Доступный (усвояемый) Фосфор P, г/сут", "Факт": res["p_avail"], "Норма": req["p_avail_req"]},
                {"Показатель": "Катионно-анионный баланс КАБ (DCAD-S), мЭкв/кг СВ", "Факт": res["dcad_meq_kg"], "Норма": req["dcad_target_kg"]},
                {"Показатель": "Магний (Mg) / Калий (K), % СВ", "Факт": f"{res['mg_pct']}% / {res['k_pct']}%", "Норма": f"{norm_r.get('mg_pct', 0.18)}% / {norm_r.get('k_pct', 1.0)}%"},
                {"Показатель": "Натрий (Na) / Хлор (Cl) / Сера (S), % СВ", "Факт": f"{res['na_pct']}% / {res['cl_pct']}% / {res['s_pct']}%", "Норма": f"{norm_r.get('na_pct', 0.22)}% / {norm_r.get('cl_pct', 0.30)}% / 0.20%"},
                {"Показатель": "Медь (Cu) / Цинк (Zn) / Марганец (Mn), мг/кг СВ", "Факт": f"{res['micro_per_kg_dm']['cu_mg']} / {res['micro_per_kg_dm']['zn_mg']} / {res['micro_per_kg_dm']['mn_mg']}", "Норма": f"{norm_r.get('cu_mg_kg', 10)} / {norm_r.get('zn_mg_kg', 60)} / {norm_r.get('mn_mg_kg', 30)}"},
                {"Показатель": "Кобальт (Co) / Йод (I) / Селен (Se), мг/кг СВ", "Факт": f"{res['micro_per_kg_dm']['co_mg']} / {res['micro_per_kg_dm']['i_mg']} / {res['micro_per_kg_dm']['se_mg']}", "Норма": f"{norm_r.get('co_mg_kg', 0.2)} / {norm_r.get('i_mg_kg', 0.5)} / {norm_r.get('se_mg_kg', 0.3)}"},
            ]
            st.dataframe(pd.DataFrame(m_rows), use_container_width=True, hide_index=True)

    with t_audit:
        st.subheader("Ветеринарно-зоотехнический аудит рисков и задание на биохимию крови")
        if not res["matched_patterns"]:
            st.success("✅ Критических дисбалансов по энергии, клетчатке, протеиновым фракциям и DCAD не выявлено.")
        else:
            st.session_state["ration_predicted_patterns"] = res["matched_patterns"]
            for r in rules_list:
                if r["pattern_code"] in res["matched_patterns"]:
                    with st.container(border=True):
                        st.warning(f"**Обнаружен кормовой триггер `{r['pattern_code']}`** — проверьте в биохимии крови: **{', '.join(r['biochem_signs'])}**")
                        st.markdown("**Рекомендуемые шаги коррекции рецепта:**")
                        for act in r["ration_actions"]:
                            st.markdown(f"- {act}")

    from pilot_kb_lab import render_rag_knowledge_box
    render_rag_knowledge_box([sel_grp, "жировая дистрофия", "кетоз", "кормление"], "🔬 Научное обоснование из базы знаний knowledge_core/")

    try:
        from kb_engine.kb_platform_bridge import query_verified_evidence as _qve_rat
        _ev_rat = _qve_rat(f"рацион {sel_grp}", species_shard="cattle", matrix_type="feed", limit=3)
        if _ev_rat:
            with st.expander(f"📚 Научные рекомендации из Единой базы знаний по группе «{sel_grp}» ({len(_ev_rat)} факт.)", expanded=False):
                for _er in _ev_rat:
                    st.markdown(f"- **`{_er['mf_id']}`** [Ур. **{_er.get('evidence_grade','C')}**]: {_er['fact_summary']}")
    except Exception:
        pass
    st.markdown("<hr class='block-sep'>", unsafe_allow_html=True)
    active_lines = [f"- {fn}: {kg:.2f} кг/сут" for fn, kg in updated_ration.items() if kg > 0]
    rat_doc_txt = (
        f"КОРМОВАЯ ВЕДОМОСТЬ И РАСЧЁТ РАЦИОНА КРС ({std_label})\n"
        f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')} | Группа: {sel_grp} | Масса: {bw_kg} кг | Удой: {milk_kg} кг/сут\n"
        f"СВ: {res['tot_dmi_kg']} кг (норма {req['dmi_req']} кг) | ОЭ: {res['tot_me']} МДж (норма {req['me_req']} МДж) | СБ: {res['cp_pct']}% | Стоимость: {res['cost_byn']} BYN/сут\n"
        f"====================================================================\n"
        f"Состав рациона (кг натуры/гол/сут):\n" + ("\n".join(active_lines) or "- Дозы не заданы")
    )
    ex1, ex2, ex3, ex4 = st.columns(4)
    ex1.download_button("📥 Ведомость Word (.docx)", data=build_docx_bytes(f"Рацион КРС — {sel_grp}", rat_doc_txt), file_name="Ration_KRS.docx", use_container_width=True)
    ex2.download_button("📄 Ведомость PDF (.pdf)", data=build_pdf_bytes(f"Рацион КРС — {sel_grp}", rat_doc_txt), file_name="Ration_KRS.pdf", mime="application/pdf", use_container_width=True)
    ex3.download_button("🖨️ Печать (HTML)", data=render_printable_html(f"Рацион КРС — {sel_grp}", rat_doc_txt).encode("utf-8"), file_name="Ration_KRS.html", mime="text/html", use_container_width=True)
    uname_r = st.session_state.get("auth_user", {}).get("username", "user")
    if ex4.button("📑 В Личный кабинет", key="rb_save_cab_btn", use_container_width=True):
        save_client_report(uname_r, "Рационы КРС", f"Рацион КРС ({sel_grp})", html_content=render_printable_html(f"Рацион КРС — {sel_grp}", rat_doc_txt))
        st.success("✅ Ведомость рациона сохранена в Личный кабинет!")