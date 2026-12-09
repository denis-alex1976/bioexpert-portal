from datetime import datetime
import pandas as pd
import streamlit as st

from audit_logger import log_activity, save_client_report
from auth_rbac import has_access
from colostrum_storage import (
    add_colostrum_batch,
    evaluate_colostrum_brix,
    fetch_colostrum_batches,
    fetch_containers,
    get_or_save_bank_plan,
    update_batch_thaw_or_consume,
    upsert_container_stock,
)
from doc_workflow_engine import render_printable_html


def render_colostrum_bank_module() -> None:
    st.markdown("<div class='top-sticky-module-title'>🧊 Модуль «Биоэксперт: Банк молозива, качество и складской учёт»</div>", unsafe_allow_html=True)
    log_activity(module_name="Банк молозива")

    farm_in = st.sidebar.text_input("Ферма / МТФ / Отделение:", value="МТФ №1 «Центральная»", key="cb_farm_name").strip() or "Основная МТФ"
    batches = fetch_colostrum_batches(farm_in)
    containers = fetch_containers(farm_in)
    plan_cfg = get_or_save_bank_plan(farm_in)

    active_b = [b for b in batches if float(b["volume_left_l"]) > 0.05 and "Брак" not in b["quality_grade"]]
    gold_l = round(sum(float(b["volume_left_l"]) for b in active_b if "Золотой" in b["quality_grade"]), 1)
    std_l = round(sum(float(b["volume_left_l"]) for b in active_b if "Стандарт" in b["quality_grade"]), 1)
    low_l = round(sum(float(b["volume_left_l"]) for b in active_b if "Низкое" in b["quality_grade"]), 1)
    total_bank_l = round(gold_l + std_l + low_l, 1)

    need_per_calf_l = round(float(plan_cfg["first_day_l"]) + max(0, int(plan_cfg["colostrum_days"]) - 1) * float(plan_cfg["next_days_l_per_day"]), 1)
    daily_calvings = max(0.1, float(plan_cfg["monthly_calvings"]) / 30.0)
    target_bank_l = round(float(plan_cfg["monthly_calvings"]) * need_per_calf_l * (1.0 + float(plan_cfg["reserve_pct"]) / 100.0), 1)
    calves_covered = int(total_bank_l // max(0.1, need_per_calf_l))
    days_covered = round(calves_covered / daily_calvings, 1)
    deficit_l = max(0.0, round(target_bank_l - total_bank_l, 1))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Фактический запас в Банке", f"{total_bank_l:.1f} л", f"Золотой запас (≥25% Brix): {gold_l:.1f} л")
    m2.metric("Планируемый уровень Банка", f"{target_bank_l:.1f} л", f"Период {plan_cfg['colostrum_days']} дн. + {plan_cfg['reserve_pct']:.0f}% резерв")
    m3.metric("Хватит на поголовье", f"{calves_covered} телят", f"≈ {days_covered:.1f} дн. отёлов (норма {need_per_calf_l} л/гол.)")
    m4.metric("Дефицит до оптимума", f"{deficit_l:.1f} л" if deficit_l > 0 else "0.0 л (Оптимум)", "Требуется дозаготовка" if deficit_l > 0 else "Запас в норме")

    if has_access("cb_block_plan_calc"):
        with st.expander("📊 1. Расчёт потребности Банка молозива, длительности периода и рекомендации", expanded=True):
            pc1, pc2, pc3, pc4 = st.columns(4)
            p_cows = pc1.number_input("Поголовье коров и нетелей (гол.):", 10, 10000, int(plan_cfg["herd_cows"]), 10, key="cb_p_cows")
            p_calv = pc2.number_input("План отёлов в месяц (гол.):", 1, 2000, int(plan_cfg["monthly_calvings"]), 1, key="cb_p_calv")
            p_days = pc3.number_input("Продолжительность молозивного периода (сут):", 1, 10, int(plan_cfg["colostrum_days"]), 1, key="cb_p_days")
            p_res = pc4.number_input("Страховой резерв (%):", 0.0, 100.0, float(plan_cfg["reserve_pct"]), 5.0, key="cb_p_res")

            pc5, pc6, pc7 = st.columns([1.2, 1.2, 1.6])
            p_d1_l = pc5.number_input("Норма 1-х суток на телёнка (л):", 3.0, 12.0, float(plan_cfg["first_day_l"]), 0.5, key="cb_p_d1")
            p_dn_l = pc6.number_input("Норма 2..N суток на телёнка (л/сут):", 2.0, 10.0, float(plan_cfg["next_days_l_per_day"]), 0.5, key="cb_p_dn")
            if pc7.button("💾 Сохранить параметры расчёта Банка", type="primary", use_container_width=True, key="cb_save_plan"):
                get_or_save_bank_plan(farm_in, {"herd_cows": p_cows, "monthly_calvings": p_calv, "colostrum_days": p_days, "first_day_l": p_d1_l, "next_days_l_per_day": p_dn_l, "reserve_pct": p_res})
                st.rerun()

            if deficit_l > 0:
                packs_4l = int((deficit_l + 3.9) // 4)
                st.warning(f"📌 **Рекомендация для выхода на оптимальный уровень:** заготовить дополнительно **{deficit_l:.1f} л** качественного молозива (≥22% Brix) — это **{packs_4l} пакетов по 4,0 л** от полновозрастных здоровых коров (2+ лактация) в первые 1–2 часа после отёла.")
            else:
                st.success("✅ **Оптимальный уровень Банка достигнут:** запаса качественного молозива достаточно для бесперебойной выпойки всех новорождённых телят с учётом страхового резерва.")

    if has_access("cb_block_containers"):
        with st.expander("🧴 2. Справочник и складской учёт используемой тары для хранения", expanded=False):
            ct1, ct2, ct3, ct4 = st.columns([1.8, 1, 1, 1])
            c_name = ct1.text_input("Наименование тары *:", placeholder="Пакет для заморозки 4,0 л", key="cb_c_name")
            c_vol = ct2.number_input("Объём 1 ед. (л):", 0.5, 20.0, 4.0, 0.5, key="cb_c_vol")
            c_qty = ct3.number_input("Остаток чистой тары (шт.):", 0, 5000, 50, 5, key="cb_c_qty")
            if ct4.button("➕ Сохранить тару", use_container_width=True, key="cb_c_add") and c_name.strip():
                upsert_container_stock(farm_in, c_name.strip(), c_vol, c_qty)
                st.rerun()
            if containers:
                st.dataframe(pd.DataFrame([{"Тара для хранения": x["container_name"], "Объём (л)": x["volume_l"], "На складе (шт.)": x["stock_qty"], "Суммарная вместимость (л)": round(x["volume_l"] * x["stock_qty"], 1)} for x in containers]), use_container_width=True, hide_index=True)

    if has_access("cb_block_intake"):
        with st.expander("➕ 3. Приёмка молозива, контроль качества (% Brix / IgG) и закладка в Банк", expanded=True):
            now_s = datetime.now().strftime("%Y-%m-%dT%H:%M")
            default_code = f"МЛ-{datetime.now().strftime('%m%d-%H%M')}"
            in1, in2, in3, in4 = st.columns([1.2, 1.3, 1.1, 0.9])
            b_code = in1.text_input("Учётный номер порции (№ бирки) *:", value=default_code, key="cb_b_code")
            b_dt = in2.text_input("Дата и время отбора *:", value=now_s, key="cb_b_dt")
            b_cow = in3.text_input("Инв. № коровы-донора *:", placeholder="BY-4512", key="cb_b_cow")
            b_lact = in4.number_input("Лактация:", 1, 12, 2, 1, key="cb_b_lact")

            q1, q2, q3, q4 = st.columns([1.1, 1.1, 1.1, 1.2])
            b_brix = q1.number_input("Рефрактометр (% Brix) *:", 10.0, 40.0, 25.5, 0.5, key="cb_b_brix")
            b_vol = q2.number_input("Отобранный объём (л) *:", 0.5, 30.0, 6.0, 0.5, key="cb_b_vol")
            b_vacc = q3.checkbox("Вакцинирована в сухостое", value=True, key="cb_b_vacc")
            b_abx = q4.checkbox("Чисто от антибиотиков / мастита", value=True, key="cb_b_abx")

            igg_prev, grade_prev = evaluate_colostrum_brix(b_brix, b_abx)
            st.info(f"**Экспресс-оценка пробы:** концентрация иммуноглобулинов **IgG ≈ {igg_prev:.1f} г/л** | Категория: **{grade_prev}**")

            cont_opts = [f"{c['container_name']} ({c['volume_l']} л)" for c in containers] or ["Пакет для заморозки 4,0 л (4.0 л)", "ПЭТ-бутылка 2,0 л (2.0 л)"]
            st1, st2, st3, st4 = st.columns([1.4, 1.3, 1.1, 1.2])
            b_cont = st1.selectbox("Используемая тара:", cont_opts, key="cb_b_cont")
            b_place = st2.selectbox("Режим и место хранения:", ["Морозильник (-18..-20°C)", "Холодильник (+2..+4°C, до 48 ч)"], key="cb_b_place")
            b_cell = st3.text_input("Ячейка / полка:", value="Камера 1 / Полка А", key="cb_b_cell")
            b_resp = st4.text_input("Ответственный специалист *:", placeholder="Иванова А.П.", key="cb_b_resp")

            sp1, sp2 = st.columns([1.2, 2.8])
            b_past = sp1.checkbox("Пастеризовано (60°C × 60 мин)", value=False, key="cb_b_past")
            b_note = sp2.text_input("Примечание (особенности отёла, сохранность):", key="cb_b_note")

            if st.button("✅ Зарегистрировать порцию в Банке молозива и сформировать бирку", type="primary", key="cb_add_batch_btn"):
                if not b_code.strip() or not b_cow.strip() or not b_resp.strip():
                    st.error("⚠️ Укажите номер порции, инвентарный номер коровы и ФИО ответственного!")
                else:
                    try:
                        c_vol_val = float(b_cont.split("(")[-1].replace("л)", "").strip())
                    except Exception:
                        c_vol_val = 4.0
                    c_cnt = max(1, int((b_vol + c_vol_val - 0.01) // c_vol_val))
                    add_colostrum_batch({
                        "batch_code": b_code.strip(), "farm_name": farm_in, "collected_at": b_dt.strip(),
                        "cow_id": b_cow.strip(), "lactation_num": b_lact, "vaccinated": 1 if b_vacc else 0,
                        "antibiotic_clean": 1 if b_abx else 0, "brix_pct": b_brix, "volume_total_l": b_vol,
                        "container_type": b_cont, "container_count": c_cnt, "pasteurized": 1 if b_past else 0,
                        "storage_place": b_place, "shelf_cell": b_cell.strip(), "responsible_person": b_resp.strip(), "notes": b_note.strip(),
                    })
                    st.session_state["cb_last_label"] = (
                        f"БИРКА БАНКА МОЛОЗИВА — {farm_in}\n"
                        f"========================================\n"
                        f"НОМЕР ПОРЦИИ: {b_code.strip()}\n"
                        f"КАТЕГОРИЯ: {grade_prev} (IgG {igg_prev} г/л)\n"
                        f"Корова-донор: № {b_cow.strip()} ({b_lact}-я лакт.)\n"
                        f"Дата отбора: {b_dt.strip()} | Объём: {b_vol} л ({c_cnt} ед. тары)\n"
                        f"Хранение: {b_place} | {b_cell.strip()}\n"
                        f"Ответственный: {b_resp.strip()}"
                    )
                    st.success(f"✅ Порция `{b_code}` ({b_vol} л, {c_cnt} ед. тары) заложена в Банк молозива!")
                    st.rerun()

            if st.session_state.get("cb_last_label"):
                st.download_button("🏷️ Печать этикетки / бирки на тару (HTML / PDF)", data=render_printable_html("Бирка Банка молозива", st.session_state["cb_last_label"]).encode("utf-8"), file_name="Birka_Molozivo.html", mime="text/html")

    if has_access("cb_block_registry"):
        st.subheader("🗂️ 4. Картотека Банка молозива, разморозка (≤42 °C) и контроль сроков")
        if not batches:
            st.info("В Банке молозива пока нет зарегистрированных порций.")
        else:
            now_s = datetime.now().strftime("%Y-%m-%dT%H:%M")
            exp_soon = [b for b in batches if float(b["volume_left_l"]) > 0.05 and b["expires_at"] <= now_s]
            if exp_soon:
                st.error(f"⏰ **Истёк срок хранения по {len(exp_soon)} порциям:** {', '.join(x['batch_code'] for x in exp_soon)} — требуется проверка или списание!")

            df_b = pd.DataFrame([
                {
                    "№ Порции": b["batch_code"], "Дата отбора": b["collected_at"].replace("T", " "),
                    "Корова №": b["cow_id"], "Лакт.": b["lactation_num"], "% Brix": b["brix_pct"],
                    "IgG (г/л)": b["igg_gl"], "Категория": b["quality_grade"],
                    "Остаток / Всего (л)": f"{b['volume_left_l']:.1f} / {b['volume_total_l']:.1f}",
                    "Место и ячейка": f"{b['storage_place']} ({b['shelf_cell']})",
                    "Годен до": b["expires_at"].replace("T", " "), "Статус": b["status"],
                    "Ответственный": b["responsible_person"],
                }
                for b in batches
            ])
            st.dataframe(df_b, use_container_width=True, hide_index=True)

            avail_codes = [b["batch_code"] for b in batches if float(b["volume_left_l"]) > 0.05]
            if avail_codes:
                st.markdown("**🔥 Перевод порции на разморозку / подготовку к выпойке:**")
                th1, th2, th3 = st.columns([1.4, 1, 1.4])
                sel_th_code = th1.selectbox("Выберите № порции:", avail_codes, key="cb_th_code")
                th_temp = th2.number_input("Температура водяной бани (°C):", 20.0, 60.0, 40.0, 0.5, key="cb_th_temp")
                if th_temp > 42.0:
                    st.warning("⚠️ **Внимание! Температура выше 42 °C разрушает иммуноглобулины IgG!** Снизьте температуру воды до 39–41 °C.")
                if th3.button("🌡️ Зафиксировать начало разморозки", key="cb_th_btn", use_container_width=True):
                    update_batch_thaw_or_consume(sel_th_code, consume_l=0.0, new_status="На разморозке (готово к выпойке)", thaw_temp=th_temp)
                    st.success(f"✅ Порция `{sel_th_code}` переведена на разморозку при {th_temp} °C!")
                    st.rerun()

    if has_access("cb_func_dry_cow_alert") and len(batches) >= 3:
        low_cnt = sum(1 for b in batches if float(b["brix_pct"]) < 22.0)
        low_pct = round(low_cnt / len(batches) * 100.0, 1)
        if low_pct >= 25.0:
            st.warning(f"🐄 **Сигнал для зоотехника и ветврача:** доля проб молозива с качеством ниже 22% Brix достигла **{low_pct}%** ({low_cnt} из {len(batches)}). Проверьте белково-энергетический баланс сухостойных коров в модуле **«Рационы КРС»**!")

    uname_cur = st.session_state.get("auth_user", {}).get("username", "user")
    if st.button("📑 Сохранить ведомость Банка молозива в Личный кабинет", key="cb_save_rep"):
        rep_h = render_printable_html(
            f"Ведомость Банка молозива — {farm_in}",
            f"Ферма: {farm_in} | Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n"
            f"Фактический запас в Банке: {total_bank_l} л (Золотой запас: {gold_l} л)\n"
            f"Планируемый уровень: {target_bank_l} л | Обеспеченность: {calves_covered} телят ({days_covered} дн.)"
        )
        save_client_report(uname_cur, "Банк молозива", f"Ведомость Банка молозива ({farm_in})", farm_name=farm_in, html_content=rep_h)
        st.success("✅ Ведомость сохранена в архив Личного кабинета!")