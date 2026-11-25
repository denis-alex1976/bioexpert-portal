import streamlit as st
import pandas as pd
from typing import Dict, Any

from ration_engine import (
    GROUP_RATION_PRESETS,
    FEEDS_JSONL,
    NASEM_JSONL,
    RYAD_JSONL,
    load_feeds_from_jsonl,
    append_feed_to_jsonl,
    load_biochem_feed_rules,
    calculate_requirements_dual,
    evaluate_ration_full,
)


def _render_photo_helper(key_prefix: str) -> None:
    """Панель загрузки фото/скана рационной ведомости или протокола хим. анализа кормов для сверки."""
    with st.expander("📷 Загрузить фото / скан рационной ведомости или анализа кормов хозяйства", expanded=False):
        up = st.file_uploader(
            "Прикрепите фото ведомости / протокола лаборатории (JPG, PNG, PDF)",
            type=["png", "jpg", "jpeg", "pdf"],
            key=f"{key_prefix}_photo",
        )
        if up is not None:
            if up.type.startswith("image/"):
                st.image(up, caption=f"Документ для сверки: {up.name}", use_container_width=True)
            else:
                st.info(f"📄 Загружен документ: **{up.name}** ({round(up.size / 1024, 1)} КБ). Сверьте цифры и внесите в таблицу ниже.")


def render_ration_builder_module() -> None:
    st.markdown("## 🌾 Составление, аудит и оптимизация рационов КРС")
    st.caption(
        "Двухсистемный расчётный модуль: стандарты NASEM (2021, 8-е изд.) и В. Г. Рядчикова (2014) • "
        "Модульная глубина анализа и сквозная связка с биохимией крови."
    )

    feeds_db = load_feeds_from_jsonl()
    if not feeds_db:
        st.error("⚠️ База кормов `feeding_db/feeds_composition.jsonl` не найдена. Запустите `python build_feeds_and_rules_db.py`.")
        return

    # --- Верхняя панель управления: Стандарт, Режим работы и Уровни глубины расчёта ---
    c_std, c_mode = st.columns([1.1, 1.4])
    with c_std:
        std_label = st.radio(
            "📚 Система нормирования (переключение в реальном времени):",
            ["NASEM 2021 (8-е изд., США)", "В. Г. Рядчиков (2014 / РФ-РБ)"],
            horizontal=True,
            key="rb_standard_radio",
        )
        standard_code = "NASEM_2021" if "NASEM" in std_label else "RYADCHIKOV_2014"

    with c_mode:
        work_mode = st.radio(
            "🧭 Режим работы специалиста:",
            [
                "1. Аудит фактического рациона",
                "2. Составление рациона «с нуля» / из эталона",
                "3. Коррекция рациона под биохимию крови",
            ],
            horizontal=False,
            key="rb_work_mode",
        )

    st.markdown("**🎚️ Подключаемые уровни глубины расчёта:**")
    d1, d2, d3 = st.columns(3)
    with d1:
        st.checkbox("Уровень 1: Базовый (СВ, ОЭ, СБ, НДК, КДК, Крахмал, Сахар, Ca:P, Цена)", value=True, disabled=True, key="rb_lvl1")
    with d2:
        lvl_protein_aa = st.checkbox("Уровень 2: Фракции белка (РРБ, НРБ, ОБ) и 9 аминокислот", value=True, key="rb_lvl2")
    with d3:
        lvl_minerals_dcad = st.checkbox("Уровень 3: Доступные Ca/P, КАБ (DCAD), микроэлементы", value=True, key="rb_lvl3")

    st.divider()

    # --- Параметры технологической группы ---
    grp_names = list(GROUP_RATION_PRESETS.keys())
    sel_grp = st.selectbox("🐄 Технологическая группа КРС:", grp_names, key="rb_group_sel")
    preset = GROUP_RATION_PRESETS[sel_grp]
    stage_code = preset["stage_code"]

    p1, p2, p3, p4, p5, p6 = st.columns(6)
    with p1:
        bw_kg = st.number_input("Живая масса, кг", 80.0, 950.0, float(preset["bw_kg"]), 10.0, key="rb_bw")
    with p2:
        milk_kg = st.number_input("Удой, кг/сут", 0.0, 75.0, float(preset["milk_kg"]), 1.0, key="rb_milk")
    with p3:
        fat_pct = st.number_input("Жир молока, %", 0.0, 6.5, float(preset["fat_pct"]), 0.1, key="rb_fat")
    with p4:
        prot_pct = st.number_input("Белок молока, %", 0.0, 5.0, float(preset["prot_pct"]), 0.1, key="rb_prot")
    with p5:
        lact_week = st.number_input("Неделя лактации", 0, 60, int(preset["lact_week"]), 1, key="rb_lweek")
    with p6:
        preg_days = st.number_input("День стельности", 0, 285, int(preset["preg_days"]), 5, key="rb_preg")

    req = calculate_requirements_dual(
        standard=standard_code, stage_code=stage_code, bw_kg=bw_kg, milk_kg=milk_kg,
        fat_pct=fat_pct, prot_pct=prot_pct, lact_week=int(lact_week), preg_days=int(preg_days),
        adg_kg=float(preset["adg_kg"]),
    )

    # --- Фото-загрузчик для режимов Аудита и Составления ---
    if work_mode.startswith("1.") or work_mode.startswith("2."):
        _render_photo_helper("rb_main")

    # --- Конструктор собственного корма хозяйства (сохранение в feeding_db/feeds_composition.jsonl) ---
    with st.expander("🧪 Добавить свой корм хозяйства (по протоколу анализа → сохранить в базу .jsonl)", expanded=False):
        cf1, cf2, cf3, cf4 = st.columns([2, 1, 1, 1])
        with cf1:
            new_fname = st.text_input("Название корма (например, Сенаж тимофеевка 2026)", key="rb_nf_name")
        with cf2:
            new_ftype = st.selectbox("Тип корма", ["roughage", "concentrate", "mineral"], format_func=lambda x: {"roughage": "Объёмистый", "concentrate": "Концентрат", "mineral": "Мин./Буфер"}[x], key="rb_nf_type")
        with cf3:
            new_dm = st.number_input("СВ, %", 10.0, 100.0, 45.0, 1.0, key="rb_nf_dm")
        with cf4:
            new_price = st.number_input("Цена, BYN/т", 0.0, 10000.0, 90.0, 5.0, key="rb_nf_price")

        cn1, cn2, cn3, cn4, cn5, cn6 = st.columns(6)
        with cn1:
            new_me = st.number_input("ОЭ, МДж/кг СВ", 0.0, 40.0, 9.5, 0.1, key="rb_nf_me")
        with cn2:
            new_cp = st.number_input("Сырой белок, г/кг СВ", 0.0, 1500.0, 145.0, 5.0, key="rb_nf_cp")
        with cn3:
            new_ndf = st.number_input("НДК, г/кг СВ", 0.0, 900.0, 480.0, 10.0, key="rb_nf_ndf")
        with cn4:
            new_starch = st.number_input("Крахмал, г/кг СВ", 0.0, 800.0, 20.0, 5.0, key="rb_nf_starch")
        with cn5:
            new_ca = st.number_input("Ca, г/кг СВ", 0.0, 400.0, 8.5, 0.5, key="rb_nf_ca")
        with cn6:
            new_p = st.number_input("P, г/кг СВ", 0.0, 250.0, 2.8, 0.2, key="rb_nf_p")

        if st.button("💾 Сохранить корм в базу feeding_db/feeds_composition.jsonl", key="rb_nf_save"):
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
                st.success(f"✅ Корм «{new_fname.strip()}» сохранён в `feeding_db/feeds_composition.jsonl`!")
                st.rerun()
            else:
                st.warning("Введите название корма.")

    # --- Инициализация состава рациона в зависимости от режима работы ---
    state_key = f"rb_ration_{sel_grp}_{work_mode[:2]}"
    if state_key not in st.session_state:
        if work_mode.startswith("1."):
            st.session_state[state_key] = {k: 0.0 for k in feeds_db.keys()}
        else:
            st.session_state[state_key] = {k: float(preset["feeds"].get(k, 0.0)) for k in feeds_db.keys()}

    b_col1, b_col2, b_col3 = st.columns(3)
    with b_col1:
        if st.button("📋 Загрузить эталон группы", key="rb_btn_preset"):
            st.session_state[state_key] = {k: float(preset["feeds"].get(k, 0.0)) for k in feeds_db.keys()}
            st.rerun()
    with b_col2:
        if st.button("🧹 Очистить все дозы (0 кг)", key="rb_btn_zero"):
            st.session_state[state_key] = {k: 0.0 for k in feeds_db.keys()}
            st.rerun()
    with b_col3:
        st.info(f"Норматив: **{std_label}**")

    # --- Режим 3: Коррекция рациона под показатели биохимии крови ---
    rules_list = load_biochem_feed_rules()
    selected_biochem_patterns = []
    if work_mode.startswith("3."):
        st.markdown("### 🩸 Коррекция рациона по выявленным отклонениям биохимии крови")
        bio_from_session = st.session_state.get("biochem_detected_patterns", [])
        if bio_from_session:
            st.success(f"Подхвачены синдромы из модуля «Биохимия крови»: **{', '.join(bio_from_session)}**")

        pattern_labels = {r["pattern_code"]: f"{r['pattern_code']} ({', '.join(r['biochem_signs'][:2])})" for r in rules_list}
        default_codes = [c for c in bio_from_session if c in pattern_labels]
        selected_biochem_patterns = st.multiselect(
            "Выберите выявленные по биохимии крови синдромы для перебалансировки рациона:",
            options=list(pattern_labels.keys()),
            default=default_codes,
            format_func=lambda x: pattern_labels.get(x, x),
            key="rb_bio_sel",
        )
        for r in rules_list:
            if r["pattern_code"] in selected_biochem_patterns:
                with st.container(border=True):
                    st.markdown(f"**Синдром:** `{r['pattern_code']}` — {', '.join(r['biochem_signs'])}")
                    st.markdown("**Вероятные причины в рационе:** " + "; ".join(r["ration_causes"]))
                    st.markdown("**Рекомендуемые шаги коррекции рецепта:**")
                    for act in r["ration_actions"]:
                        st.markdown(f"- {act}")

    # --- Таблица редактирования рациона (кг натуры/гол/сут) ---
    st.markdown("### 🥗 Состав рациона (кг натурального корма / гол / сутки)")
    rows_ui = []
    for fname, fdata in feeds_db.items():
        kg_val = float(st.session_state[state_key].get(fname, 0.0))
        rows_ui.append({
            "Корм / Добавка": fname,
            "Группа": {"roughage": "Объёмистый", "concentrate": "Концентрат", "mineral": "Мин./Буфер"}.get(fdata["type"], fdata["type"]),
            "СВ, %": fdata["dm_pct"],
            "Дача натуры, кг/сут": kg_val,
            "СВ, кг/сут": round(kg_val * fdata["dm_pct"] / 100.0, 2),
            "Цена, BYN/т": fdata.get("price_byn_t", 0.0),
        })

    df_edit = pd.DataFrame(rows_ui)
    edited_df = st.data_editor(
        df_edit,
        use_container_width=True,
        hide_index=True,
        disabled=["Корм / Добавка", "Группа", "СВ, %", "СВ, кг/сут"],
        column_config={
            "Дача натуры, кг/сут": st.column_config.NumberColumn(min_value=0.0, max_value=60.0, step=0.05, format="%.2f"),
            "Цена, BYN/т": st.column_config.NumberColumn(min_value=0.0, max_value=50000.0, step=5.0, format="%.1f"),
        },
        key=f"rb_editor_{state_key}",
    )

    updated_ration: Dict[str, float] = {}
    for _, row in edited_df.iterrows():
        updated_ration[row["Корм / Добавка"]] = float(row["Дача натуры, кг/сут"])
    st.session_state[state_key] = updated_ration

    # --- Расчёт показателей по 3 уровням глубины ---
    res = evaluate_ration_full(updated_ration, feeds_db, req, stage_code)
    norm_r = req.get("norm_row", {})

    st.markdown("### 📊 Баланс питательных веществ: Факт vs Норма")
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Сухое вещество (СВ), кг", f"{res['tot_dmi_kg']}", f"Норма: {req['dmi_req']} кг")
    m2.metric("Обменная энергия (ОЭ), МДж", f"{res['tot_me']}", f"Норма: {req['me_req']} МДж")
    m3.metric("Сырой протеин, % СВ", f"{res['cp_pct']}%", f"Норма: {norm_r.get('cp_pct', 16.5)}%")
    m4.metric("НДК / НДК грубых, % СВ", f"{res['ndf_pct']}% / {res['fndf_pct']}%", f"Мин: {norm_r.get('ndf_min_pct', 25)}% / {norm_r.get('fndf_min_pct', 19)}%")
    m5.metric("Стоимость рациона", f"{res['cost_byn']} BYN/сут", f"Грубые/Конц: {res['rough_pct']}/{res['conc_pct']}%")

    # Уровень 1: Базовый свод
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

    # Уровень 2: Протеиновые фракции и 9 незаменимых аминокислот
    if lvl_protein_aa:
        with st.expander("🧬 Уровень 2: Фракции протеина (РРБ, НРБ, ОБ) и 9 незаменимых аминокислот", expanded=True):
            p_rows = [
                {"Показатель": "Расщепляемый в рубце белок (РРБ / RDP), г/сут", "Факт": res["tot_rdp"], "Норма": round(res["tot_dmi_kg"] * norm_r.get("rdp_pct", 10.0) * 10.0, 0)},
                {"Показатель": "Нерасщепляемый в рубце белок (НРБ / RUP), г/сут", "Факт": res["tot_rup"], "Норма": round(res["tot_dmi_kg"] * norm_r.get("rup_pct", 7.0) * 10.0, 0)},
                {"Показатель": "Обменный белок (ОБ / MP), г/сут", "Факт": res["mp_total"], "Норма": req["mp_req"]},
            ]
            for aa_code, aa_req_val in req["eaa_req"].items():
                p_rows.append({
                    "Показатель": f"Усвояемая аминокислота: {aa_code}, г/сут",
                    "Факт": res["eaa_total"].get(aa_code, 0.0),
                    "Норма": aa_req_val,
                })
            st.dataframe(pd.DataFrame(p_rows), use_container_width=True, hide_index=True)

    # Уровень 3: Доступные Ca/P, электролиты, КАБ (DCAD) и микроэлементы
    if lvl_minerals_dcad:
        with st.expander("⚗️ Уровень 3: Доступные Ca/P, электролиты, КАБ (DCAD) и микроэлементы", expanded=True):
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

    # --- Автоматическая диагностика рисков и связка с биохимией крови ---
    st.markdown("### 🩺 Ветеринарно-зоотехнический аудит рисков и задание на биохимию крови")
    if not res["matched_patterns"]:
        st.success("✅ Критических дисбалансов по энергии, клетчатке, протеиновым фракциям и DCAD не выявлено.")
    else:
        st.session_state["ration_predicted_patterns"] = res["matched_patterns"]
        for r in rules_list:
            if r["pattern_code"] in res["matched_patterns"]:
                st.warning(
                    f"**Обнаружен кормовой триггер `{r['pattern_code']}`** — "
                    f"проверьте в биохимии крови: **{', '.join(r['biochem_signs'])}**.\n\n"
                    f"**Обнаружен кормовой триггер `{r['pattern_code']}`** — "
                    f"проверьте в биохимии крови: **{', '.join(r['biochem_signs'])}**.\n\n"
                    f"Рекомендация: {r['ration_actions'][0]}"
                )

    # --- Импорт / Экспорт файлов базы знаний .jsonl ---
    with st.expander("📂 Управление файлами базы знаний (feeding_db/*.jsonl)", expanded=False):
        ex1, ex2, ex3 = st.columns(3)
        if FEEDS_JSONL.exists():
            ex1.download_button("⬇️ Скачать feeds_composition.jsonl", FEEDS_JSONL.read_bytes(), file_name="feeds_composition.jsonl")
        if NASEM_JSONL.exists():
            ex2.download_button("⬇️ Скачать norms_nasem_2021.jsonl", NASEM_JSONL.read_bytes(), file_name="norms_nasem_2021.jsonl")
        if RYAD_JSONL.exists():
            ex3.download_button("⬇️ Скачать norms_ryadchikov.jsonl", RYAD_JSONL.read_bytes(), file_name="norms_ryadchikov.jsonl")

        up_jsonl = st.file_uploader("Загрузить обновлённый файл стандартов или кормов (.jsonl)", type=["jsonl"], key="rb_upload_jsonl")
        if up_jsonl is not None:
            target_choice = st.selectbox("Куда сохранить загруженный .jsonl:", ["feeds_composition.jsonl", "norms_nasem_2021.jsonl", "norms_ryadchikov.jsonl"], key="rb_target_jsonl")
            if st.button("✅ Применить и перезаписать файл в feeding_db/", key="rb_apply_jsonl"):
                (FEEDS_JSONL.parent / target_choice).write_bytes(up_jsonl.getvalue())
                st.success(f"Файл `{target_choice}` обновлён!")
                st.rerun()