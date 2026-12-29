from datetime import datetime
import math
import pandas as pd
import streamlit as st

from audit_logger import log_activity, save_client_report
from auth_rbac import has_access
from colostrum_storage import (
    add_colostrum_batch,
    compute_colostrum_logistics_and_surplus,
    delete_colostrum_batch,
    delete_container_stock,
    estimate_colostrum_nutrition,
    evaluate_colostrum_brix,
    fetch_calves_and_steps,
    fetch_colostrum_batches,
    fetch_colostrum_sales,
    fetch_containers,
    fmt_sp,
    get_donor_cows_rating,
    get_or_save_bank_plan,
    record_colostrum_sale,
    split_milk_into_standard_containers,
    update_batch_thaw_or_consume,
    update_colostrum_batch_fields,
    upsert_container_stock,
)
from doc_workflow_engine import build_docx_bytes, build_pdf_bytes, render_printable_html

def _cb_hint(text: str) -> None:
    st.markdown(f"<div style='color:#1b7e34; font-style:italic; font-size:0.83rem; margin-top:-0.4rem; margin-bottom:0.55rem; line-height:1.35;'>✔ {text}</div>", unsafe_allow_html=True)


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

    res_mult = 1.0 + float(plan_cfg["reserve_pct"]) / 100.0
    calv_m = float(plan_cfg["monthly_calvings"])
    # Раздельная потребность по 3 фракциям качества (на 1 телёнка за весь молозивный период):
    # 1) Золотой запас (≥25% Brix): 4.0 л на 1-ю выпойку («Золотой час»)
    # 2) Стандарт (22–24.9% Brix): остаток 1-х суток (first_day_l - 4.0)
    # 3) Переходное (<22% Brix / 2–4-й удои): 2..N сутки (next_days_l_per_day * (colostrum_days - 1))
    # В Банке молозива (Морозильник −18..−20 °C) накапливаем ТОЛЬКО молозиво 1-х суток (Золотой запас + Стандарт).
    # 2..5-й удои (переходное молозиво) НЕ замораживаются, а идут в ежедневном обороте из родильного отделения!
    bank_d1_fact_l = round(gold_l + std_l, 1)
    gold_per_calf = min(4.0, float(plan_cfg["first_day_l"]))
    std_per_calf = max(0.0, round(float(plan_cfg["first_day_l"]) - gold_per_calf, 1))
    need_d1_per_calf = round(gold_per_calf + std_per_calf, 1)
    trans_per_calf = round(max(0, int(plan_cfg["colostrum_days"]) - 1) * float(plan_cfg["next_days_l_per_day"]), 1)
    need_per_calf_l = round(need_d1_per_calf + trans_per_calf, 1)

    plan_gold_l = round(calv_m * gold_per_calf * res_mult, 1)
    plan_std_l = round(calv_m * std_per_calf * res_mult, 1)
    target_bank_l = round(plan_gold_l + plan_std_l, 1)
    plan_trans_l = round(calv_m * trans_per_calf, 1)

    calves_covered = int(bank_d1_fact_l // max(0.1, need_d1_per_calf))
    days_covered = round(calves_covered / max(0.1, calv_m / 30.0), 1)
    deficit_l = max(0.0, round(target_bank_l - bank_d1_fact_l, 1))
    surplus_gold_l = max(0.0, round(gold_l - plan_gold_l, 1))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Фактический запас в Банке (1-й удой)", f"{fmt_sp(bank_d1_fact_l)} л", f"Золото: {fmt_sp(gold_l)} л | Стандарт: {fmt_sp(std_l)} л")
    m2.metric("Планируемый уровень Банка", f"{fmt_sp(target_bank_l)} л", f"Норма 1-х сут. {fmt_sp(need_d1_per_calf)} л + {fmt_sp(plan_cfg['reserve_pct'], 0)}% рез.")
    m3.metric("Хватит на поголовье", f"{fmt_sp(calves_covered, 0)} телят", f"≈ {fmt_sp(days_covered)} дн. отёлов")
    m4.metric("Дефицит / Излишек Банка", f"−{fmt_sp(deficit_l)} л" if deficit_l > 0 else f"+{fmt_sp(surplus_gold_l)} л излишек", "Дозаготовить 1-й удой" if deficit_l > 0 else "Доступно к реализации")

    calves_all, steps_all = fetch_calves_and_steps(farm_in)
    log_info = compute_colostrum_logistics_and_surplus(batches, calves_all, steps_all, plan_cfg)

    import plotly.graph_objects as go
    stk_p4 = sum(int(c["stock_qty"]) for c in containers if float(c["volume_l"]) >= 3.5)
    stk_p2 = sum(int(c["stock_qty"]) for c in containers if 1.5 <= float(c["volume_l"]) < 3.5)
    need_p4_m = max(1, math.ceil(calv_m * 1.15))
    need_p2_m = max(1, math.ceil((calv_m * max(2.0, std_per_calf) * 1.15) / 2.0))
    frz_cap_eff = max(50.0, float(plan_cfg.get("freezer_vol_l", 400.0)) * 0.72)

    pct_gold = min(130, round(gold_l / max(1.0, plan_gold_l) * 100))
    pct_std = min(130, round(std_l / max(1.0, plan_std_l) * 100)) if plan_std_l > 0 else 100
    pct_pack = min(130, round((stk_p4 + stk_p2) / max(1, need_p4_m + need_p2_m) * 100))
    pct_cold = min(130, round(log_info["freezer_l"] / max(1.0, frz_cap_eff) * 100))

    d_left, d_right = st.columns([1.45, 1.15])
    with d_left:
        labels_d = ["Загрузка морозильника (%)", "Обеспеченность тарой (4л+2л)", "Стандарт (2,0 л, 22–24,9%)", "Золотой запас (4,0 л, ≥25%)"]
        vals_d = [pct_cold, pct_pack, pct_std, pct_gold]
        colors_d = ["#16a34a" if v >= 80 else ("#f59e0b" if v >= 40 else "#dc2626") for v in vals_d]
        fig_dash = go.Figure(go.Bar(x=vals_d, y=labels_d, orientation="h", marker_color=colors_d, text=[f"{v}%" for v in vals_d], textposition="auto"))
        fig_dash.add_vline(x=100, line_dash="dash", line_color="#1e293b", annotation_text="Норма 100%")
        fig_dash.update_layout(title="🧭 Обзор ситуации в Банке молозива (% от целевой нормы)", xaxis=dict(range=[0, 135]), height=250, margin=dict(l=10, r=20, t=38, b=15))
        st.plotly_chart(fig_dash, use_container_width=True)
    with d_right:
        strong_pts, weak_pts = [], []
        (strong_pts if pct_gold >= 80 else weak_pts).append(f"Золотой запас (4 л): {pct_gold}% ({fmt_sp(gold_l)} из {fmt_sp(plan_gold_l)} л)")
        (strong_pts if pct_std >= 80 else weak_pts).append(f"Стандарт (2 л): {pct_std}% ({fmt_sp(std_l)} из {fmt_sp(plan_std_l)} л)")
        (strong_pts if pct_pack >= 80 else weak_pts).append(f"Тара 4л+2л на складе: {stk_p4 + stk_p2} шт. ({pct_pack}%)")
        if log_info["fridge_l"] > 0:
            strong_pts.append(f"В холодильнике на ближайшие 48 ч: {fmt_sp(log_info['fridge_l'])} л")
        if strong_pts:
            st.success("💪 **Сильные стороны (в норме):**\n\n" + "\n\n".join(f"• {x}" for x in strong_pts))
        if weak_pts:
            st.warning("⚠️ **Куда обратить внимание сейчас:**\n\n" + "\n\n".join(f"• {x}" for x in weak_pts))

    if has_access("cb_block_plan_calc"):
        with st.expander("📊 1. Расчёт потребности по фракциям качества и живая логистика", expanded=False):
            pc1, pc2, pc3, pc4 = st.columns(4)
            p_cows = pc1.number_input("Фуражные коровы + нетели (гол.):", 10, 10000, int(plan_cfg["herd_cows"]), 10, key="cb_p_cows")
            if st.session_state.get("_cb_prev_cows") != p_cows:
                st.session_state["_cb_prev_cows"] = p_cows
                st.session_state["cb_p_calv"] = max(1, round(p_cows * 0.92 / 12))
            p_calv = pc2.number_input("План отёлов (гол./мес):", 1, 2000, int(st.session_state.get("cb_p_calv", plan_cfg["monthly_calvings"])), 1, key="cb_p_calv")
            p_days = pc3.number_input("Молозивный период (сут):", 1, 10, int(plan_cfg["colostrum_days"]), 1, key="cb_p_days")
            p_res = pc4.number_input("Страховой резерв (%):", 0.0, 100.0, float(plan_cfg["reserve_pct"]), 5.0, key="cb_p_res")

            pc5, pc6, pc7, pc8 = st.columns(4)
            p_d1_l = pc5.number_input("Норма 1-х суток (л/гол):", 3.0, 12.0, float(plan_cfg["first_day_l"]), 0.5, key="cb_p_d1")
            p_dn_l = pc6.number_input("Норма 2..N сут (л/сут):", 2.0, 10.0, float(plan_cfg["next_days_l_per_day"]), 0.5, key="cb_p_dn")
            p_frz_v = pc7.number_input("Объём 1 морозильника (л):", 100.0, 2000.0, float(plan_cfg.get("freezer_vol_l", 400.0)), 50.0, key="cb_p_frz")
            p_frg_v = pc8.number_input("Объём 1 холодильника (л):", 100.0, 2000.0, float(plan_cfg.get("fridge_vol_l", 300.0)), 50.0, key="cb_p_frg")

            _cb_hint(
                "Научное обоснование (РВРК Lin et al., 2020 — s007; Godden et al., 2019; NASEM, 2021): объём пустого сычуга новорождённого (38–40 кг) = 145–152 г, "
                "разовый безопасный лимит выпойки ≤ 8,5–10% ЖМ (3,5–4,0 л в первые 2 ч для ≥ 150–200 г IgG) + 2,5–3,0 л через 6–8 ч = <b>6,5–7,0 л в 1-е сутки</b>. "
                "На 2–5-е сутки даётся <b>5,0–6,0 л/сут</b> переходного молозива (местный иммунитет IgA и факторы роста ворсинок ЖКТ)."
            )

            if st.button("💾 Сохранить параметры расчёта Банка и оборудования", type="primary", use_container_width=True, key="cb_save_plan"):
                get_or_save_bank_plan(farm_in, {"herd_cows": p_cows, "monthly_calvings": p_calv, "colostrum_days": p_days, "first_day_l": p_d1_l, "next_days_l_per_day": p_dn_l, "reserve_pct": p_res, "freezer_vol_l": p_frz_v, "fridge_vol_l": p_frg_v, "cost_per_l_byn": plan_cfg.get("cost_per_l_byn", 4.30), "sale_price_l_byn": plan_cfg.get("sale_price_l_byn", 15.00)})
                st.rerun()

            df_frac = pd.DataFrame([
                {"Фракция качества и назначение": "🟢 Золотой запас (≥25% Brix — 1-я выпойка «Золотой час»)", "Норма/гол.": f"{fmt_sp(gold_per_calf)} л", "План Банка": f"{fmt_sp(plan_gold_l)} л", "Факт в Банке": f"{fmt_sp(gold_l)} л", "Хватит на телят": f"{fmt_sp(int(gold_l // max(0.1, gold_per_calf)), 0)} гол."},
                {"Фракция качества и назначение": "🟡 Стандарт (22–24,9% Brix — 2-я выпойка 1-х суток)", "Норма/гол.": f"{fmt_sp(std_per_calf)} л", "План Банка": f"{fmt_sp(plan_std_l)} л", "Факт в Банке": f"{fmt_sp(std_l)} л", "Хватит на телят": f"{fmt_sp(int(std_l // max(0.1, std_per_calf)), 0) if std_per_calf > 0 else '—'} гол."},
                {"Фракция качества и назначение": f"🟠 Переходное (<22% Brix / 2–4 удой — 2..{plan_cfg['colostrum_days']}-е сутки)", "Норма/гол.": f"{fmt_sp(trans_per_calf)} л", "План Банка": f"{fmt_sp(plan_trans_l)} л", "Факт в Банке": f"{fmt_sp(low_l)} л", "Хватит на телят": f"{fmt_sp(int(low_l // max(0.1, trans_per_calf)), 0) if trans_per_calf > 0 else '—'} гол."},
            ])
            st.dataframe(df_frac, use_container_width=True, hide_index=True)

            st.markdown("**🚚 Оперативный логистический баланс (Холодильник vs Морозильник на ближайшие 24 ч):**")
            lg1, lg2, lg3 = st.columns(3)
            lg1.metric("В Холодильнике (+2…+4 °C, до 48 ч)", f"{fmt_sp(log_info['fridge_l'])} л", f"План на 24 ч (повторн. + перех.): {fmt_sp(log_info['new_calves_need_rest_l'] + log_info['old_calves_pending_24h_l'])} л")
            lg2.metric("В Морозильнике (−18…−20 °C, до 12 мес.)", f"{fmt_sp(log_info['freezer_l'])} л", f"План «Золотого часа» на 24 ч: {fmt_sp(log_info['new_calves_need_1st_l'])} л")
            lg3.metric("Активных телят в зоне выпойки", f"{len(calves_all)} гол.", f"Ожидается отёлов/сут: ~{log_info['daily_calvings_est']}")
            _cb_hint(
                "Зачем разделять оборудование: <b>Холодильник (+2…+4 °C, 48 ч)</b> — оперативный буфер на ближайшие 1–2 дня отёлов и повторных выпоек без затрат на заморозку/разморозку; "
                "<b>Морозильник (−18…−20 °C, 12 мес.)</b> — страховой и селекционный «Золотой запас» (≥25% Brix) и коммерческий фонд реализации."
            )
            if log_info["over_12m_batches"]:
                st.warning(f"⏳ **Срок хранения > 12 мес. по {len(log_info['over_12m_batches'])} партиям** ({', '.join(x['batch_code'] for x in log_info['over_12m_batches'])}): IgG сохранены, но возможна прогорклость жира — после проверки органолептики **переведите на 2..5-е сутки выпойки** (утилизация не требуется, если нет прогоркания).")

    if has_access("cb_block_containers"):
        with st.expander("🧴 2. Подбор тары (4,0 л + 2,0 л), склад пакетов и раздельные схемы Холодильника / Морозильника", expanded=False):
            _cb_hint("Оптимальная фасовка под 3-кратную выпойку («1 разморозка = 1 выпойка без остатков»): плоские пакеты <b>4,0 л</b> — на 1-ю выпойку («Золотой час»); плоские пакеты <b>2,0 л</b> — на 2-ю и 3-ю выпойки. Плоский пакет компактно ложится на полку, легко переносится и равномерно оттаивает за 15–20 мин при 39–40 °C.")
            frg_cap_eff = max(40.0, float(plan_cfg.get("fridge_vol_l", 300.0)) * 0.65)
            need_freezers = max(1, math.ceil((plan_gold_l + plan_std_l) / frz_cap_eff))
            daily_need_l = round((calv_m / 30.0) * need_per_calf_l, 1)
            need_fridges = max(1, math.ceil((daily_need_l * 2.0) / frg_cap_eff))

            eq1, eq2, eq3, eq4 = st.columns(4)
            eq1.metric("Морозильных камер", f"{need_freezers} шт.", f"По {fmt_sp(plan_cfg.get('freezer_vol_l', 400), 0)} л")
            eq2.metric("Холодильников (+2…+4 °C)", f"{need_fridges} шт.", f"По {fmt_sp(plan_cfg.get('fridge_vol_l', 300), 0)} л")
            eq3.metric("Пакеты 4,0 л (1-я дача)", f"Факт: {fmt_sp(stk_p4, 0)} шт.", f"План/мес: ~{fmt_sp(need_p4_m, 0)} шт.")
            eq4.metric("Пакеты 2,0 л (повторные)", f"Факт: {fmt_sp(stk_p2, 0)} шт.", f"План/мес: ~{fmt_sp(need_p2_m, 0)} шт.")

            ct1, ct2, ct3, ct4 = st.columns([1.8, 1, 1, 1])
            c_name = ct1.text_input("Наименование тары *:", placeholder="Пакет 2,0 л (повторная выпойка)", key="cb_c_name")
            c_vol = ct2.number_input("Объём 1 ед. (л):", 0.5, 20.0, 2.0, 0.5, key="cb_c_vol")
            c_qty = ct3.number_input("Остаток на складе (шт.):", 0, 5000, 100, 5, key="cb_c_qty")
            if ct4.button("➕ Сохранить тару", use_container_width=True, key="cb_c_add") and c_name.strip():
                upsert_container_stock(farm_in, c_name.strip(), c_vol, c_qty)
                st.rerun()
            if containers:
                st.dataframe(pd.DataFrame([{"Тара для хранения": x["container_name"], "Объём (л)": fmt_sp(x["volume_l"]), "На складе (шт.)": fmt_sp(x["stock_qty"], 0), "Вместимость (л)": fmt_sp(x["volume_l"] * x["stock_qty"])} for x in containers]), use_container_width=True, hide_index=True)
                del_c1, del_c2 = st.columns([2, 1])
                sel_del_c = del_c1.selectbox("Удалить ошибочную тару со склада:", range(len(containers)), format_func=lambda i: f"{containers[i]['container_name']} ({containers[i]['volume_l']} л)", key="cb_del_c_sel")
                if del_c2.button("🗑️ Удалить позицию тары", key="cb_del_c_btn", use_container_width=True):
                    delete_container_stock(containers[sel_del_c]["cont_id"])
                    st.rerun()

            frg_items = [b for b in active_b if "Холодильник" in b.get("storage_place", "")]
            frz_items = sorted([b for b in active_b if "Морозил" in b.get("storage_place", "")], key=lambda x: x["expires_at"])

            st.markdown("**🌡️ Схема № 1: Холодильник (+2…+4 °C — оперативный буфер до 48 часов):**")
            h_frg = "<div style='display:grid; grid-template-columns:repeat(4, 1fr); gap:8px; margin-bottom:10px;'>"
            for i_f in range(1, 5):
                if i_f <= len(frg_items):
                    bi = frg_items[i_f - 1]
                    h_frg += f"<div style='background:#e0f2fe; border:1.5px solid #0284c7; border-radius:7px; padding:7px; font-size:12px;'><b>Холодильник / Полка {i_f}</b><br/>№ <b>{bi['batch_code']}</b> ({fmt_sp(bi['volume_left_l'])} л)<br/>{bi['brix_pct']}% Brix | {bi['status']}<br/><small>Использовать до: {bi['expires_at'].replace('T', ' ')}</small></div>"
                else:
                    h_frg += f"<div style='background:#f8fafc; border:1px dashed #94a3b8; border-radius:7px; padding:7px; font-size:12px; color:#64748b;'><b>Холодильник / Полка {i_f}</b><br/>⬜ Свободно</div>"
            st.markdown(h_frg + "</div>", unsafe_allow_html=True)

            st.markdown("**❄️ Схема № 2: Морозильные камеры (−18…−20 °C — долгосрочный Банк по FEFO):**")
            h_frz = "<div style='display:grid; grid-template-columns:repeat(4, 1fr); gap:8px;'>"
            for i_z in range(1, 9):
                c_lbl = f"Морозилка {(i_z - 1)//4 + 1} / Полка {(i_z - 1)%4 + 1}"
                if i_z <= len(frz_items):
                    bi = frz_items[i_z - 1]
                    bg = "#dcfce7" if "Золотой" in bi["quality_grade"] else "#fef9c3"
                    bd = "#16a34a" if "Золотой" in bi["quality_grade"] else "#ca8a04"
                    h_frz += f"<div style='background:{bg}; border:1.5px solid {bd}; border-radius:7px; padding:7px; font-size:12px;'><b>{c_lbl}</b><br/>№ <b>{bi['batch_code']}</b> ({fmt_sp(bi['volume_left_l'])} л)<br/>{bi['brix_pct']}% Brix | {bi['shelf_cell']}<br/><small>Годен до: {bi['expires_at'][:10]}</small></div>"
                else:
                    h_frz += f"<div style='background:#f8fafc; border:1px dashed #94a3b8; border-radius:7px; padding:7px; font-size:12px; color:#64748b;'><b>{c_lbl}</b><br/>⬜ Свободная ячейка</div>"
            st.markdown(h_frz + "</div>", unsafe_allow_html=True)

    if has_access("cb_block_intake"):
        with st.expander("➕ 3. Приёмка молозива, контроль качества (% Brix / IgG) и закладка в Банк", expanded=False):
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
            nut_prev = estimate_colostrum_nutrition(b_brix)
            packs_plan = split_milk_into_standard_containers(b_vol)
            packs_lbl = " + ".join(f"{p['count']} × {p['vol_each']} л ({p['suffix']})" for p in packs_plan) or "1 порция"
            st.info(
                f"**Экспресс-оценка по {b_brix}% Brix:** **IgG ≈ {igg_prev:.1f} г/л** | Категория: **{grade_prev}**  \n"
                f"**Расчётная питательность:** СВ **{nut_prev['dm_pct']}%** | Белок **{nut_prev['cp_pct']}%** | Жир **{nut_prev['fat_pct']}%** | ОЭ **{nut_prev['me_mj_l']} МДж/л**  \n"
                f"**Автофасовка по регламенту («1 разморозка = 1 выпойка»):** {packs_lbl}"
            )

            cont_opts = ["Авторазбивка: пакеты 4,0 л (1-я дача) + 2,0 л (повторные) (4.0 л)"] + [f"{c['container_name']} ({c['volume_l']} л)" for c in containers]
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

    if batches:
            with st.expander("✏️ Исправить ошибку или удалить неверно введённую партию молозива", expanded=False):
                ed_idx = st.selectbox("Выберите партию для исправления / удаления:", range(len(batches)), format_func=lambda i: f"№ {batches[i]['batch_code']} | Корова {batches[i]['cow_id']} | {batches[i]['brix_pct']}% Brix | {batches[i]['volume_left_l']} л | {batches[i]['storage_place']}", key="cb_ed_idx")
                eb = batches[ed_idx]
                ec1, ec2, ec3, ec4 = st.columns([1.1, 0.9, 0.9, 1.4])
                ed_cow = ec1.text_input("Инв. № коровы:", value=eb["cow_id"], key=f"cb_ed_cow_{eb['batch_id']}")
                ed_brix = ec2.number_input("% Brix:", 10.0, 40.0, float(eb["brix_pct"]), 0.5, key=f"cb_ed_bx_{eb['batch_id']}")
                ed_vol = ec3.number_input("Остаток (л):", 0.0, 50.0, float(eb["volume_left_l"]), 0.5, key=f"cb_ed_vl_{eb['batch_id']}")
                ed_place = ec4.selectbox("Место хранения:", ["Морозильник (-18..-20°C)", "Холодильник (+2..+4°C, до 48 ч)"], index=0 if "Морозил" in eb["storage_place"] else 1, key=f"cb_ed_pl_{eb['batch_id']}")
                ed_cell = st.text_input("Ячейка / полка:", value=eb["shelf_cell"], key=f"cb_ed_cl_{eb['batch_id']}")
                eb1, eb2 = st.columns(2)
                if eb1.button("💾 Сохранить исправления по партии", key=f"cb_ed_save_{eb['batch_id']}", use_container_width=True):
                    update_colostrum_batch_fields(eb["batch_id"], ed_cow.strip(), ed_brix, ed_vol, ed_place, ed_cell.strip())
                    st.success("✅ Запись обновлена!")
                    st.rerun()
                if eb2.button("🗑️ Удалить ошибочную партию навсегда", key=f"cb_ed_del_{eb['batch_id']}", use_container_width=True):
                    delete_colostrum_batch(eb["batch_id"])
                    st.warning("🗑️ Ошибочная партия удалена из базы.")
                    st.rerun()

    if has_access("cb_func_dry_cow_alert") and len(batches) >= 3:
        low_cnt = sum(1 for b in batches if float(b["brix_pct"]) < 22.0)
        low_pct = round(low_cnt / len(batches) * 100.0, 1)
        if low_pct >= 25.0:
            st.warning(f"🐄 **Сигнал для зоотехника и ветврача:** доля проб молозива с качеством ниже 22% Brix достигла **{low_pct}%** ({low_cnt} из {len(batches)}). Проверьте белково-энергетический баланс сухостойных коров в модуле **«Рационы КРС»**!")

    donors_list = get_donor_cows_rating(batches)
    if donors_list:
        with st.expander(f"🐄 5. Реестр и рейтинг коров-доноров Банка молозива ({len(donors_list)} коров)", expanded=False):
            st.dataframe(pd.DataFrame(donors_list), use_container_width=True, hide_index=True)

    if has_access("cb_block_economy_sales"):
        with st.expander("💰 6. Экономика 3 категорий, маржинальность, пул излишков и пакет документов на продажу", expanded=False):
            ec1, ec2, ec3, ec4 = st.columns(4)
            cost_gold = ec1.number_input("Себестоим. Золота (BYN/л):", 0.5, 30.0, 4.30, 0.1, key="cb_cg")
            cost_std = ec2.number_input("Себестоим. Стандарта (BYN/л):", 0.5, 30.0, 3.20, 0.1, key="cb_cs")
            price_gold_s = ec3.number_input("Цена продажи Золота (BYN/л):", 1.0, 50.0, 15.00, 0.5, key="cb_pgs")
            price_std_s = ec4.number_input("Цена продажи Стандарта (BYN/л):", 1.0, 50.0, 10.00, 0.5, key="cb_pss")
            _cb_hint(f"Коммерческий ориентир РБ: доза 4,0 л «Золотого запаса» = <b>{fmt_sp(price_gold_s * 4.0, 2)} BYN</b> (300–400 г нативного IgG — в 2 раза дешевле сухого импортного заменителя за 120–145 BYN). Маржа на Золоте: <b>+{fmt_sp(price_gold_s - cost_gold, 2)} BYN/л ({round((price_gold_s - cost_gold)/max(0.1, price_gold_s)*100, 1)}%)</b>.")

            res_gold_l = min(gold_l, plan_gold_l)
            res_std_l = min(std_l, plan_std_l)
            surp_g = log_info["surplus_gold_l"]
            surp_s = log_info["surplus_std_l"]
            df_ec_cat = pd.DataFrame([
                {"Категория и питательность": "🟢 Золотой запас (≥25% Brix | ≥75 г/л IgG | СВ 27% | СП 13,5% | ОЭ 6,2 МДж/л)", "Себестоим.": f"{fmt_sp(cost_gold, 2)} BYN/л", "Цена продажи": f"{fmt_sp(price_gold_s, 2)} BYN/л ({fmt_sp(price_gold_s*4, 0)} BYN/4л)", "Резерв Банка": f"{fmt_sp(res_gold_l)} л ({fmt_sp(res_gold_l*cost_gold, 2)} BYN)", "Пул излишков": f"{fmt_sp(surp_g)} л", "Прибыль с излишков": f"+{fmt_sp(surp_g * (price_gold_s - cost_gold), 2)} BYN"},
                {"Категория и питательность": "🟡 Стандарт (22–24,9% Brix | 50–74 г/л IgG | СВ 24,5% | СП 11,8% | ОЭ 5,5 МДж/л)", "Себестоим.": f"{fmt_sp(cost_std, 2)} BYN/л", "Цена продажи": f"{fmt_sp(price_std_s, 2)} BYN/л", "Резерв Банка": f"{fmt_sp(res_std_l)} л ({fmt_sp(res_std_l*cost_std, 2)} BYN)", "Пул излишков": f"{fmt_sp(surp_s)} л", "Прибыль с излишков": f"+{fmt_sp(surp_s * (price_std_s - cost_std), 2)} BYN"},
                {"Категория и питательность": "🟠 Переходное (<22% Brix | 2–4 удой | СВ 20% | СП 8,5% | ОЭ 4,3 МДж/л)", "Себестоим.": "2,00 BYN/л", "Цена продажи": "Для своих телят (2..5 сут)", "Резерв Банка": f"{fmt_sp(low_l)} л ({fmt_sp(low_l*2.0, 2)} BYN)", "Пул излишков": "0,0 л", "Прибыль с излишков": "—"},
            ])
            st.dataframe(df_ec_cat, use_container_width=True, hide_index=True)

            with st.expander("📋 Обязательные условия, проверки и пакет документов для легальной реализации (РБ)", expanded=False):
                st.markdown(
                    "1. **Контроль каждой партии при заготовке:** рефрактометрия (`% Brix` / `IgG г/л`), экспресс-тест на **остатки антибиотиков** (*Бетастар / Дельвотест*), проба на **скрытый мастит (КМТ)**, пастеризация (`60 °C × 60 мин`) или отбор от клинически здоровых коров.\n"
                    "2. **Периодический контроль (1 раз в квартал в ветлаборатории):** микробиология (КМАФАнМ ≤ 1×10⁵ КОЕ/см³, БГКП), массовая доля белка, жира, СВ и кислотность (°Т).\n"
                    "3. **Пакет документов покупателю:** ① Товарная/ТТН накладная (ТН-2 / ТТН-1); ② Ветеринарное свидетельство (форма № 1 / ВСД о благополучии фермы по лейкозу, бруцеллёзу, туберкулёзу, BVD); ③ Паспорт (удостоверение) качества партии."
                )

            surp_pool = log_info["surplus_batches"]
            if surp_pool:
                st.success(f"🟢 **Сформирован пул излишков к реализации:** **{fmt_sp(surp_g + surp_s)} л** (потенциальная выручка: **{fmt_sp(surp_g * price_gold_s + surp_s * price_std_s, 2)} BYN**, чистая прибыль: **+{fmt_sp(surp_g * (price_gold_s - cost_gold) + surp_s * (price_std_s - cost_std), 2)} BYN**).")
            sellable_b = surp_pool or [b for b in active_b if "Золотой" in b["quality_grade"] or "Стандарт" in b["quality_grade"]]
            if sellable_b:
                sl1, sl2, sl3, sl4 = st.columns([1.4, 1.5, 0.9, 0.9])
                s_buyer = sl1.text_input("Покупатель (СПК / ОАО / КФХ) *:", placeholder="ОАО «Рассвет»", key="cb_s_buyer")
                s_bcode = sl2.selectbox("Партия из пула:", [f"{b['batch_code']} ({fmt_sp(b.get('avail_for_sale_l', b['volume_left_l']))} л, {b['brix_pct']}% Brix)" for b in sellable_b], key="cb_s_bcode")
                s_vol = sl3.number_input("Объём отгрузки (л):", 1.0, 500.0, 12.0, 4.0, key="cb_s_vol")
                s_prc = sl4.number_input("Цена сделки (BYN/л):", 1.0, 50.0, float(price_gold_s), 0.5, key="cb_s_prc")
                s_resp = st.text_input("Отпустил (ФИО ответственного) *:", key="cb_s_resp")
                if st.button("💸 Оформить продажу и сформировать пакет документов (Паспорт качества + ВСД + Накладная)", key="cb_sell_btn"):
                    if not s_buyer.strip() or not s_resp.strip():
                        st.error("⚠️ Укажите покупателя и ФИО ответственного!")
                    else:
                        bc_clean = s_bcode.split(" (")[0].strip()
                        record_colostrum_sale(farm_in, s_buyer.strip(), bc_clean, s_vol, s_prc, s_resp.strip())
                        tot_s = round(s_vol * s_prc, 2)
                        st.session_state["cb_last_sale_doc"] = (
                            f"ПАСПОРТ КАЧЕСТВА, ВЕТЕРИНАРНОЕ УДОСТОВЕРЕНИЕ И НАКЛАДНАЯ НА ОТПУСК МОЛОЗИВА\n"
                            f"Поставщик: {farm_in} | Дата отгрузки: {datetime.now().strftime('%d.%m.%Y')}\n"
                            f"Покупатель: {s_buyer.strip()} | Партия № {bc_clean}\n"
                            f"Количество: {fmt_sp(s_vol)} л ({math.ceil(s_vol/4.0)} доз по 4 л) | Цена: {fmt_sp(s_prc, 2)} BYN/л | Итого: {fmt_sp(tot_s, 2)} BYN\n"
                            f"Результаты лабораторного контроля партии: антибиотики (Бетастар/Дельвотест) — ОТРИЦАТЕЛЬНО; мастит (КМТ) — ОТРИЦАТЕЛЬНО; температура хранения — −18…−20 °C.\n"
                            f"Хозяйство-поставщик благополучно по инфекционным заболеваниям КРС.\n"
                            f"Отпустил: _____________ / {s_resp.strip()} /    Принял: _____________ / ____________ /"
                        )
                        st.success(f"✅ Отгрузка {fmt_sp(s_vol)} л на сумму {fmt_sp(tot_s, 2)} BYN оформлена!")
                        st.rerun()
                if st.session_state.get("cb_last_sale_doc"):
                    sd1, sd2, sd3 = st.columns(3)
                    sd1.download_button("📥 Пакет документов Word (.docx)", data=build_docx_bytes("Пакет документов на отпуск молозива", st.session_state["cb_last_sale_doc"]), file_name="Paket_Molozivo.docx", use_container_width=True)
                    sd2.download_button("📄 Пакет документов PDF (.pdf)", data=build_pdf_bytes("Пакет документов на отпуск молозива", st.session_state["cb_last_sale_doc"]), file_name="Paket_Molozivo.pdf", mime="application/pdf", use_container_width=True)
                    sd3.download_button("🖨️ Печать пакета (HTML)", data=render_printable_html("Пакет документов на отпуск молозива", st.session_state["cb_last_sale_doc"]).encode("utf-8"), file_name="Paket_Molozivo.html", mime="text/html", use_container_width=True)

            sales_hist = fetch_colostrum_sales(farm_in)
            if sales_hist:
                st.dataframe(pd.DataFrame([{"Дата": x["sale_date"], "Покупатель": x["buyer_name"], "Партия": x["batch_code"], "Объём (л)": fmt_sp(x["sold_l"]), "Цена (BYN/л)": fmt_sp(x["price_byn_l"], 2), "Сумма (BYN)": fmt_sp(x["total_byn"], 2)} for x in sales_hist]), use_container_width=True, hide_index=True)

    try:
        from kb_engine.kb_platform_bridge import query_verified_evidence as _qve_col
        _ev_col = _qve_col("молозиво", species_shard="cattle", matrix_type="colostrum", limit=3)
        if _ev_col:
            with st.expander(f"📚 Доказательные нормы молозива и колострального иммунитета из БД ({len(_ev_col)} факт.)", expanded=False):
                for _ec in _ev_col:
                    st.markdown(f"- **`{_ec['mf_id']}`** [Ур. **{_ec.get('evidence_grade','C')}**]: {_ec['fact_summary']}")
    except Exception:
        pass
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