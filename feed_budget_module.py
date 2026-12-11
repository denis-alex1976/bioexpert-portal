import calendar
from datetime import datetime
from typing import Any, Dict, List
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from audit_logger import log_activity, save_client_report
from doc_workflow_engine import build_docx_bytes, build_pdf_bytes, render_printable_html

MONTH_NAMES_RU = [
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"
]
MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def _render_table(df: pd.DataFrame) -> None:
    st.markdown(df.to_html(index=False, classes="bio-table", escape=False), unsafe_allow_html=True)


def _badge(text: str, status: str) -> str:
    st_map = {
        "ok": "background-color:#dcfce7; color:#166534; font-weight:700; padding:3px 8px; border-radius:5px;",
        "warn": "background-color:#fef9c3; color:#854d0e; font-weight:700; padding:3px 8px; border-radius:5px;",
        "bad": "background-color:#fee2e2; color:#991b1b; font-weight:700; padding:3px 8px; border-radius:5px;",
    }
    return f"<span style='{st_map.get(status, '')}'>{text}</span>"


def render_feed_budget_module() -> None:
    """Модуль «Биоэксперт: Кормовой бюджет и экономика молочного комплекса на 12 месяцев»."""
    st.title("Биоэксперт: Кормовой бюджет и экономика стада (12 месяцев)")
    log_activity(module_name="Кормовой бюджет")
    st.caption(
        "Помесячное планирование потребности в энергии (ОЭ), сухом веществе (СВ), собственных и покупных кормах, "
        "ЗЦМ/престартерах и расчёт маржи молока над стоимостью кормов (IOFC) для хозяйств РБ."
    )

    default_conc_cow = 3.5
    if "ration_to_budget_bridge" in st.session_state:
        rb_br = st.session_state["ration_to_budget_bridge"]
        f_kg_map = rb_br.get("feeds_kg", {})
        conc_sum = round(sum(v for k, v in f_kg_map.items() if v > 0 and any(w in k.lower() for w in ["зерно", "шрот", "жмых", "отруб", "жом", "паток", "жир", "комбикорм"])), 2)
        if conc_sum > 0:
            default_conc_cow = min(15.0, conc_sum)
        st.info(f"🔗 **Подключён рацион из модуля «🌾 Рационы КРС» ({rb_br.get('group')}):** суммарная дача концентратов = **{conc_sum:.2f} кг/гол/сут**.")

    default_zcm_g = 350.0
    if "full_opt_res" in st.session_state:
        z_cur = st.session_state["full_opt_res"].get("cur_eval", {})
        if z_cur.get("dry_zcm_g_day", 0) > 0:
            default_zcm_g = min(1000.0, float(z_cur["dry_zcm_g_day"]))
            st.info(f"🔗 **Подключена схема выпойки из модуля «🥛 ЗЦМ»:** расход сухого ЗЦМ = **{default_zcm_g:.0f} г/гол/сут**.")

    with st.sidebar:
        st.header("1. Параметры стада и продукции")
        start_month_idx = st.selectbox("Стартовый месяц планирования", range(12), format_func=lambda i: MONTH_NAMES_RU[i], index=0)
        n_months = st.slider("Горизонт планирования (месяцев)", 3, 12, 12)

        n_milking = st.number_input("Дойные коровы (гол.)", 10, 5000, 400, 10)
        milk_yield_L = st.number_input("Средний удой на дойную корову (л/сут)", 5.0, 45.0, 22.0, 0.5)
        milk_fat_pct = st.number_input("Жирность молока (%)", 2.8, 5.5, 3.85, 0.05)
        milk_prot_pct = st.number_input("Белок молока (%)", 2.6, 4.5, 3.25, 0.05)
        cow_bw_kg = st.number_input("Средняя живая масса коровы (кг)", 400, 750, 580, 10)
        milk_price_byn = st.number_input("Цена реализации молока (BYN / кг или л)", 0.50, 3.50, 1.35, 0.05)

        st.header("2. Сухостой и ремонтный молодняк")
        n_dry = st.number_input("Сухостойные коровы (гол.)", 0, 1500, 70, 5)
        n_heifers = st.number_input("Тёлки старше 6 мес. (гол.)", 0, 3000, 180, 10)
        n_calves = st.number_input("Телята молочного периода 0–3 мес. (гол.)", 0, 1500, 90, 5)

        st.header("3. Нормы ОЭ и энергетический базис")
        me_base_mj = st.number_input("Базисная энергетическая плотность СВ (МДж ОЭ/кг СВ)", 9.5, 12.5, 11.0, 0.1)
        # Коррекция ОЭ на 1 л молока по содержанию жира и белка (NASEM, 2021)
        me_per_L_milk = round(1.47 + 0.40 * milk_fat_pct + 0.23 * milk_prot_pct + 1.50, 2)
        me_maint_cow = round(0.48 * ((0.94 * cow_bw_kg) ** 0.75) * 1.15, 1)
        st.info(f"Расчётная потребность дойной коровы: **{me_maint_cow} МДж** (поддержание) + **{me_per_L_milk} МДж/л** молока.")

        me_dry_day = st.number_input("ОЭ сухостойной коровы (МДж/гол/сут)", 70.0, 140.0, 105.0, 5.0)
        me_heifer_day = st.number_input("ОЭ ремонтной тёлки (МДж/гол/сут)", 50.0, 120.0, 82.0, 2.0)
        me_calf_day = st.number_input("ОЭ телёнка 0–3 мес. (МДж/гол/сут)", 15.0, 45.0, 24.0, 1.0)

    # --- БЛОК 1: СОБСТВЕННАЯ КОРМОВАЯ БАЗА И ПОКУПНЫЕ КОРМА (КАЧЕСТВО, СВ%, ПОТЕРИ, ЦЕНА) ---
    col_own, col_buy = st.columns(2)

    with col_own:
        with st.container(border=True):
            st.markdown("<div class='block-banner-green'>🌾 1. Собственные корма хозяйства (наличие в месяц, качество, себестоимость)</div>", unsafe_allow_html=True)
            st.caption("Укажите среднемесячный объём собственных кормов в натуральной массе (тонн/мес.), их СВ%, питательность и себестоимость.")

            c_o1, c_o2 = st.columns(2)
            silage_t_mo = c_o1.number_input("Сенаж / силос качественный (т натуры/мес.)", 0.0, 5000.0, 260.0, 10.0)
            silage_dm_pct = c_o2.number_input("СВ сенажа/силоса (%)", 20.0, 65.0, 35.0, 1.0)
            c_o3, c_o4, c_o5 = st.columns(3)
            silage_me = c_o3.number_input("ОЭ сенажа (МДж/кг СВ)", 7.5, 12.0, 10.2, 0.1)
            silage_waste = c_o4.number_input("Потери раздачи (%)", 0.0, 40.0, 15.0, 1.0, key="w_sil")
            silage_cost_t = c_o5.number_input("Себест. (BYN/т натуры)", 10.0, 500.0, 65.0, 5.0)

            st.markdown("---")
            c_h1, c_h2 = st.columns(2)
            hay_t_mo = c_h1.number_input("Сено / грубые корма (т натуры/мес.)", 0.0, 2000.0, 35.0, 5.0)
            hay_dm_pct = c_h2.number_input("СВ сена (%)", 75.0, 92.0, 84.0, 1.0)
            c_h3, c_h4, c_h5 = st.columns(3)
            hay_me = c_h3.number_input("ОЭ сена (МДж/кг СВ)", 6.0, 10.5, 8.2, 0.1)
            hay_waste = c_h4.number_input("Потери раздачи (%)", 0.0, 40.0, 18.0, 1.0, key="w_hay")
            hay_cost_t = c_h5.number_input("Себест. сена (BYN/т натуры)", 20.0, 600.0, 140.0, 10.0)

            st.markdown("---")
            c_g1, c_g2 = st.columns(2)
            own_grain_t_mo = c_g1.number_input("Зернофураж собственный (т натуры/мес.)", 0.0, 2000.0, 40.0, 5.0)
            own_grain_dm_pct = c_g2.number_input("СВ зернофуража (%)", 80.0, 92.0, 86.0, 1.0)
            c_g3, c_g4, c_g5 = st.columns(3)
            own_grain_me = c_g3.number_input("ОЭ зерна (МДж/кг СВ)", 10.0, 14.5, 12.6, 0.1)
            own_grain_waste = c_g4.number_input("Потери раздачи (%)", 0.0, 25.0, 3.0, 1.0, key="w_gr")
            own_grain_cost_t = c_g5.number_input("Себест. зерна (BYN/т)", 100.0, 1200.0, 420.0, 10.0)

    with col_buy:
        with st.container(border=True):
            st.markdown("<div class='block-banner-blue'>🛒 2. Покупные комбикорма, шроты и программа ЗЦМ для телят</div>", unsafe_allow_html=True)
            st.caption("Задайте плановые нормы ввода покупных концентратов на голову в сутки и параметры выпойки телят.")

            cb1, cb2 = st.columns(2)
            conc_cow_kg_day = cb1.number_input("Покупной комбикорм / шрот дойным (кг натуры/гол/сут)", 0.0, 15.0, float(default_conc_cow), 0.2)
            conc_heif_kg_day = cb2.number_input("Концентраты сухостою и тёлкам (кг натуры/гол/сут)", 0.0, 6.0, 1.0, 0.2)
            cb3, cb4, cb5 = st.columns(3)
            conc_dm_pct = cb3.number_input("СВ комбикорма (%)", 84.0, 94.0, 88.0, 0.5)
            conc_me = cb4.number_input("ОЭ комбикорма (МДж/кг СВ)", 10.5, 14.5, 12.4, 0.1)
            conc_price_t = cb5.number_input("Цена закупки (BYN/т)", 200.0, 2500.0, 890.0, 20.0)
            conc_waste = st.slider("Потери при раздаче концентратов (%)", 0.0, 15.0, 2.0, 0.5)

            st.markdown("---")
            st.markdown("**Программа выпойки телят (связка с модулем ЗЦМ и высвобождение товарного молока):**")
            cz1, cz2 = st.columns(2)
            zcm_g_calf_day = cz1.number_input("Норма сухого ЗЦМ на 1 телёнка (г/сут)", 0.0, 1000.0, float(default_zcm_g), 25.0)
            zcm_price_kg = cz2.number_input("Цена ЗЦМ (BYN/кг)", 2.0, 15.0, 6.50, 0.10)
            cz3, cz4 = st.columns(2)
            starter_kg_calf_day = cz3.number_input("Престартер на 1 телёнка (кг/сут)", 0.0, 2.5, 0.65, 0.05)
            starter_price_kg = cz4.number_input("Цена престартера (BYN/кг)", 0.5, 5.0, 1.45, 0.05)
            milk_saved_L_calf_day = st.number_input("Высвобождение товарного молока за счёт ЗЦМ + стартера (л/гол/сут)", 0.0, 8.0, 2.5, 0.5)

    # --- РАСЧЁТ ПОМЕСЯЧНОГО КОРМОВОГО БЮДЖЕТА И ЭКОНОМИКИ ---
    rows_budget: List[Dict[str, Any]] = []
    tot_milk_rev = 0.0
    tot_feed_cost = 0.0
    tot_deficit_t = 0.0
    tot_zcm_extra_rev = 0.0

    for step in range(n_months):
        m_idx = (start_month_idx + step) % 12
        m_name = MONTH_NAMES_RU[m_idx]
        d_cnt = MONTH_DAYS[m_idx]

        # 1. Потребность в ОЭ (МДж) и приведённом СВ (тонн базисного СВ при me_base_mj)
        me_cow_day = me_maint_cow + me_per_L_milk * milk_yield_L
        me_req_mj_month = (
            n_milking * me_cow_day
            + n_dry * me_dry_day
            + n_heifers * me_heifer_day
            + n_calves * me_calf_day
        ) * d_cnt
        req_base_dm_t = round((me_req_mj_month / me_base_mj) / 1000.0, 2)

        # 2. Собственные корма (чистое СВ после потерь -> перевод в базисное СВ)
        sil_net_dm_t = silage_t_mo * (silage_dm_pct / 100.0) * (1.0 - silage_waste / 100.0)
        hay_net_dm_t = hay_t_mo * (hay_dm_pct / 100.0) * (1.0 - hay_waste / 100.0)
        grn_net_dm_t = own_grain_t_mo * (own_grain_dm_pct / 100.0) * (1.0 - own_grain_waste / 100.0)

        own_base_dm_t = round(
            sil_net_dm_t * (silage_me / me_base_mj)
            + hay_net_dm_t * (hay_me / me_base_mj)
            + grn_net_dm_t * (own_grain_me / me_base_mj),
            2,
        )
        own_cost_byn = round(
            silage_t_mo * silage_cost_t + hay_t_mo * hay_cost_t + own_grain_t_mo * own_grain_cost_t, 2
        )

        # 3. Покупные концентраты, ЗЦМ и престартер
        conc_nat_t = ((n_milking * conc_cow_kg_day + (n_dry + n_heifers) * conc_heif_kg_day) * d_cnt) / 1000.0
        conc_net_dm_t = conc_nat_t * (conc_dm_pct / 100.0) * (1.0 - conc_waste / 100.0)

        zcm_t = (n_calves * (zcm_g_calf_day / 1000.0) * d_cnt) / 1000.0
        st_t = (n_calves * starter_kg_calf_day * d_cnt) / 1000.0

        bought_base_dm_t = round(
            conc_net_dm_t * (conc_me / me_base_mj)
            + zcm_t * 0.96 * (18.5 / me_base_mj)
            + st_t * 0.88 * (12.0 / me_base_mj),
            2,
        )
        bought_cost_byn = round(
            conc_nat_t * conc_price_t + (zcm_t * 1000.0) * zcm_price_kg + (st_t * 1000.0) * starter_price_kg, 2
        )

        # 4. Баланс дефицита / профицита (тонн базисного СВ) и экономика (IOFC)
        net_balance_t = round((own_base_dm_t + bought_base_dm_t) - req_base_dm_t, 2)
        milk_sold_t = round((n_milking * milk_yield_L * d_cnt) / 1000.0, 2)
        saved_milk_t = round((n_calves * milk_saved_L_calf_day * d_cnt) / 1000.0, 2)

        milk_rev_byn = round((milk_sold_t + saved_milk_t) * 1000.0 * milk_price_byn, 2)
        total_month_feed_cost = round(own_cost_byn + bought_cost_byn, 2)
        iofc_byn = round(milk_rev_byn - total_month_feed_cost, 2)
        feed_cost_per_L = round(total_month_feed_cost / max(1.0, (milk_sold_t + saved_milk_t) * 1000.0), 3)

        tot_milk_rev += milk_rev_byn
        tot_feed_cost += total_month_feed_cost
        tot_zcm_extra_rev += round(saved_milk_t * 1000.0 * milk_price_byn, 2)
        if net_balance_t < 0:
            tot_deficit_t += abs(net_balance_t)

        rows_budget.append({
            "Месяц": m_name,
            "Потребность стада (т баз. СВ)": req_base_dm_t,
            "Собств. корма (т баз. СВ)": own_base_dm_t,
            "Покупные корма + ЗЦМ (т баз. СВ)": bought_base_dm_t,
            "Баланс (+профицит / −дефицит, т СВ)": _badge(f"{net_balance_t:+.2f} т", "ok" if net_balance_t >= -0.5 else ("warn" if net_balance_t >= -5.0 else "bad")),
            "Баланс_num": net_balance_t,
            "Выручка за молоко + высвобожд. от ЗЦМ (BYN)": f"{milk_rev_byn:,.2f}".replace(",", " "),
            "Затраты на все корма (BYN)": f"{total_month_feed_cost:,.2f}".replace(",", " "),
            "Маржа над кормами IOFC (BYN)": f"<b>{iofc_byn:,.2f}</b>".replace(",", " "),
            "Кормовая себест. 1 л молока (BYN/л)": f"{feed_cost_per_L:.3f}",
        })

    df_b = pd.DataFrame(rows_budget)

    # Итоговые KPI-карточки за весь период планирования
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Выручка от молока за период", f"{tot_milk_rev:,.0f} BYN".replace(",", " "))
    k2.metric("Общие затраты на корма", f"{tot_feed_cost:,.0f} BYN".replace(",", " "))
    k3.metric("Доход над кормами (IOFC)", f"{(tot_milk_rev - tot_feed_cost):,.0f} BYN".replace(",", " "))
    k4.metric("Доп. выручка от высвобождения молока (ЗЦМ)", f"+{tot_zcm_extra_rev:,.0f} BYN".replace(",", " "))

    if tot_deficit_t > 0.5:
        extra_conc_need_t = round((tot_deficit_t * me_base_mj) / max(1.0, conc_me * (conc_dm_pct / 100.0)), 1)
        st.warning(
            f"⚠️ **Выявлен суммарный дефицит энергии за {n_months} мес.: {tot_deficit_t:.1f} т базисного СВ.** "
            f"Для предотвращения кетоза и падения удоев рекомендуется дополнительно законтрактовать **{extra_conc_need_t} т натурального комбикорма/шрота** "
            f"(ориентировочный бюджет: **{round(extra_conc_need_t * conc_price_t):,} BYN**).".replace(",", " ")
        )
    else:
        st.success("✅ **Кормовой баланс стада полностью обеспечен** на весь выбранный период планирования без дефицита энергии.")

    # Графики баланса СВ и экономики по месяцам
    g1, g2 = st.columns(2)
    with g1:
        fig_dm = go.Figure()
        fig_dm.add_trace(go.Bar(name="Собственные корма (т баз. СВ)", x=df_b["Месяц"], y=df_b["Собств. корма (т баз. СВ)"], marker_color="#16a34a"))
        fig_dm.add_trace(go.Bar(name="Покупные корма + ЗЦМ (т баз. СВ)", x=df_b["Месяц"], y=df_b["Покупные корма + ЗЦМ (т баз. СВ)"], marker_color="#2563eb"))
        fig_dm.add_trace(go.Scatter(name="Потребность стада (т баз. СВ)", x=df_b["Месяц"], y=df_b["Потребность стада (т баз. СВ)"], mode="lines+markers", line=dict(color="#dc2626", width=3)))
        fig_dm.update_layout(title="Помесячный баланс сухого вещества (тонн баз. СВ)", barmode="stack", yaxis_title="Тонн баз. СВ", height=360)
        st.plotly_chart(fig_dm, use_container_width=True)

    with g2:
        fig_bal_line = go.Figure()
        bal_vals = df_b["Баланс_num"].tolist()
        fig_bal_line.add_trace(go.Bar(
            x=df_b["Месяц"], y=bal_vals,
            marker_color=["#16a34a" if v >= 0 else "#dc2626" for v in bal_vals],
            text=[f"{v:+.1f} т" for v in bal_vals], textposition="auto",
        ))
        fig_bal_line.add_hline(y=0, line_color="black")
        fig_bal_line.update_layout(title="Остаток кормов (+профицит / −дефицит, т баз. СВ)", yaxis_title="Тонн баз. СВ", height=360)
        st.plotly_chart(fig_bal_line, use_container_width=True)

    st.subheader("Сводная таблица кормового бюджета и экономики по месяцам")
    disp_cols = [c for c in df_b.columns if c != "Баланс_num"]
    _render_table(df_b[disp_cols])

    csv_export = df_b.drop(columns=["Баланс_num", "Баланс (+профицит / −дефицит, т СВ)"]).assign(**{"Баланс (т баз. СВ)": df_b["Баланс_num"]})
    tot_days_p = sum(MONTH_DAYS[(start_month_idx + s) % 12] for s in range(n_months))
    tot_conc_t = round(((n_milking * conc_cow_kg_day + (n_dry + n_heifers) * conc_heif_kg_day) * tot_days_p) / 1000.0, 1)
    tot_zcm_t = round((n_calves * (zcm_g_calf_day / 1000.0) * tot_days_p) / 1000.0, 2)
    tot_st_t = round((n_calves * starter_kg_calf_day * tot_days_p) / 1000.0, 2)

    bud_doc_txt = (
        f"КОРМОВОЙ БЮДЖЕТ И ПЛАН ЗАКУПОК НА {n_months} МЕСЯЦЕВ\n"
        f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')} | Поголовье: {n_milking} дойных, {n_dry} сухост., {n_heifers} тёлок, {n_calves} телят\n"
        f"====================================================================\n"
        f"Выручка от молока (с учётом высвобождения от ЗЦМ): {tot_milk_rev:,.2f} BYN\n"
        f"Затраты на все корма: {tot_feed_cost:,.2f} BYN | Маржа над кормами (IOFC): {(tot_milk_rev - tot_feed_cost):,.2f} BYN\n"
        f"План закупок на период: комбикорм/шрот {tot_conc_t} т, сухой ЗЦМ {tot_zcm_t} т, престартер {tot_st_t} т."
    ).replace(",", " ")

    ex1, ex2, ex3, ex4, ex5 = st.columns(5)
    ex1.download_button("📥 CSV (Excel)", csv_export.to_csv(index=False).encode("utf-8-sig"), "feed_budget.csv", "text/csv", use_container_width=True)
    ex2.download_button("📥 Word (.docx)", data=build_docx_bytes(f"Кормовой бюджет ({n_months} мес.)", bud_doc_txt), file_name="Feed_Budget.docx", use_container_width=True)
    ex3.download_button("📄 PDF (.pdf)", data=build_pdf_bytes(f"Кормовой бюджет ({n_months} мес.)", bud_doc_txt), file_name="Feed_Budget.pdf", mime="application/pdf", use_container_width=True)
    ex4.download_button("🖨️ Печать (HTML)", data=render_printable_html(f"Кормовой бюджет ({n_months} мес.)", bud_doc_txt).encode("utf-8"), file_name="Feed_Budget.html", mime="text/html", use_container_width=True)
    uname_fb = st.session_state.get("auth_user", {}).get("username", "user")
    if ex5.button("📑 В Личный кабинет", key="fb_save_cab_btn", use_container_width=True):
        save_client_report(uname_fb, "Кормовой бюджет", f"Кормовой бюджет на {n_months} мес.", econ_effect_byn=round(tot_milk_rev - tot_feed_cost, 2), html_content=render_printable_html(f"Кормовой бюджет ({n_months} мес.)", bud_doc_txt))
        st.success("✅ Кормовой бюджет сохранён в Личный кабинет!")