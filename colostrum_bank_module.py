from datetime import datetime
import math
import pandas as pd
import streamlit as st

from audit_logger import log_activity, save_client_report
from auth_rbac import has_access
from colostrum_storage import (
    add_colostrum_batch,
    evaluate_colostrum_brix,
    fetch_colostrum_batches,
    fetch_colostrum_sales,
    fetch_containers,
    fmt_sp,
    get_or_save_bank_plan,
    record_colostrum_sale,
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

    res_mult = 1.0 + float(plan_cfg["reserve_pct"]) / 100.0
    calv_m = float(plan_cfg["monthly_calvings"])
    # Раздельная потребность по 3 фракциям качества (на 1 телёнка за весь молозивный период):
    # 1) Золотой запас (≥25% Brix): 4.0 л на 1-ю выпойку («Золотой час»)
    # 2) Стандарт (22–24.9% Brix): остаток 1-х суток (first_day_l - 4.0)
    # 3) Переходное (<22% Brix / 2–4-й удои): 2..N сутки (next_days_l_per_day * (colostrum_days - 1))
    gold_per_calf = min(4.0, float(plan_cfg["first_day_l"]))
    std_per_calf = max(0.0, round(float(plan_cfg["first_day_l"]) - gold_per_calf, 1))
    trans_per_calf = round(max(0, int(plan_cfg["colostrum_days"]) - 1) * float(plan_cfg["next_days_l_per_day"]), 1)
    need_per_calf_l = round(gold_per_calf + std_per_calf + trans_per_calf, 1)

    plan_gold_l = round(calv_m * gold_per_calf * res_mult, 1)
    plan_std_l = round(calv_m * std_per_calf * res_mult, 1)
    plan_trans_l = round(calv_m * trans_per_calf * res_mult, 1)
    target_bank_l = round(plan_gold_l + plan_std_l + plan_trans_l, 1)

    only_gold_mode = (gold_l > 0 and std_l == 0 and low_l == 0)
    calves_covered = int(total_bank_l // max(0.1, need_per_calf_l))
    days_covered = round(calves_covered / max(0.1, calv_m / 30.0), 1)
    deficit_l = max(0.0, round(target_bank_l - total_bank_l, 1))
    surplus_gold_l = max(0.0, round(gold_l - plan_gold_l, 1))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Фактический запас в Банке", f"{fmt_sp(total_bank_l)} л", f"Золото: {fmt_sp(gold_l)} | Станд: {fmt_sp(std_l)} | Перех: {fmt_sp(low_l)} л")
    m2.metric("Планируемый уровень Банка", f"{fmt_sp(target_bank_l)} л", f"Период {plan_cfg['colostrum_days']} дн. (+{fmt_sp(plan_cfg['reserve_pct'], 0)}% резерв)")
    m3.metric("Хватит на поголовье", f"{fmt_sp(calves_covered, 0)} телят", f"≈ {fmt_sp(days_covered)} дн. отёлов (норма {fmt_sp(need_per_calf_l)} л/гол.)")
    m4.metric("Дефицит / Излишек Банка", f"−{fmt_sp(deficit_l)} л" if deficit_l > 0 else f"+{fmt_sp(surplus_gold_l)} л излишек", "Требуется дозаготовка" if deficit_l > 0 else "Можно реализовать излишек")

    if has_access("cb_block_plan_calc"):
        with st.expander("📊 1. Расчёт потребности по фракциям качества и длительности периода", expanded=True):
            pc1, pc2, pc3, pc4 = st.columns(4)
            p_cows = pc1.number_input("Поголовье коров (гол.):", 10, 10000, int(plan_cfg["herd_cows"]), 10, key="cb_p_cows")
            p_calv = pc2.number_input("План отёлов (гол./мес):", 1, 2000, int(plan_cfg["monthly_calvings"]), 1, key="cb_p_calv")
            p_days = pc3.number_input("Молозивный период (сут):", 1, 10, int(plan_cfg["colostrum_days"]), 1, key="cb_p_days")
            p_res = pc4.number_input("Страховой резерв (%):", 0.0, 100.0, float(plan_cfg["reserve_pct"]), 5.0, key="cb_p_res")

            pc5, pc6, pc7, pc8 = st.columns(4)
            p_d1_l = pc5.number_input("Норма 1-х суток (л/гол):", 3.0, 12.0, float(plan_cfg["first_day_l"]), 0.5, key="cb_p_d1")
            p_dn_l = pc6.number_input("Норма 2..N сут (л/сут):", 2.0, 10.0, float(plan_cfg["next_days_l_per_day"]), 0.5, key="cb_p_dn")
            p_frz_v = pc7.number_input("Объём 1 морозильника (л):", 100.0, 2000.0, float(plan_cfg.get("freezer_vol_l", 400.0)), 50.0, key="cb_p_frz")
            p_frg_v = pc8.number_input("Объём 1 холодильника (л):", 100.0, 2000.0, float(plan_cfg.get("fridge_vol_l", 300.0)), 50.0, key="cb_p_frg")

            if st.button("💾 Сохранить параметры расчёта Банка и оборудования", type="primary", use_container_width=True, key="cb_save_plan"):
                get_or_save_bank_plan(farm_in, {"herd_cows": p_cows, "monthly_calvings": p_calv, "colostrum_days": p_days, "first_day_l": p_d1_l, "next_days_l_per_day": p_dn_l, "reserve_pct": p_res, "freezer_vol_l": p_frz_v, "fridge_vol_l": p_frg_v, "cost_per_l_byn": plan_cfg.get("cost_per_l_byn", 1.85), "sale_price_l_byn": plan_cfg.get("sale_price_l_byn", 6.50)})
                st.rerun()

            df_frac = pd.DataFrame([
                {"Фракция качества и назначение": "🟢 Золотой запас (≥25% Brix — 1-я выпойка «Золотой час»)", "Норма на 1 телёнка": f"{fmt_sp(gold_per_calf)} л", "План Банка (с резервом)": f"{fmt_sp(plan_gold_l)} л", "Факт в Банке": f"{fmt_sp(gold_l)} л", "Хватит на телят": f"{fmt_sp(int(gold_l // max(0.1, gold_per_calf)), 0)} гол."},
                {"Фракция качества и назначение": "🟡 Стандарт (22–24,9% Brix — 2-я выпойка 1-х суток)", "Норма на 1 телёнка": f"{fmt_sp(std_per_calf)} л", "План Банка (с резервом)": f"{fmt_sp(plan_std_l)} л", "Факт в Банке": f"{fmt_sp(std_l)} л", "Хватит на телят": f"{fmt_sp(int(std_l // max(0.1, std_per_calf)), 0) if std_per_calf > 0 else '—'} гол."},
                {"Фракция качества и назначение": f"🟠 Переходное (<22% Brix / 2–4 удой — 2..{plan_cfg['colostrum_days']}-е сутки)", "Норма на 1 телёнка": f"{fmt_sp(trans_per_calf)} л", "План Банка (с резервом)": f"{fmt_sp(plan_trans_l)} л", "Факт в Банке": f"{fmt_sp(low_l)} л", "Хватит на телят": f"{fmt_sp(int(low_l // max(0.1, trans_per_calf)), 0) if trans_per_calf > 0 else '—'} гол."},
            ])
            st.dataframe(df_frac, use_container_width=True, hide_index=True)
            if only_gold_mode:
                st.info(f"ℹ️ **Режим распределения только Золотого запаса:** в Банке сейчас находится только молозиво категории «Золотой запас» ({fmt_sp(gold_l)} л) — при распределении на все {fmt_sp(need_per_calf_l)} л/гол его хватит на **{fmt_sp(calves_covered, 0)} телят** (а если использовать его строго на 1-ю выпойку по 4,0 л — на **{fmt_sp(int(gold_l // 4.0), 0)} телят**).")

    if has_access("cb_block_containers"):
        with st.expander("🧴 2. Подбор тары, расчёт морозильников/холодильников и схема раскладки", expanded=False):
            st.info(
                "💡 **Правило выбора объёма тары («1 разморозка = 1 выпойка без остатка»):**  \n"
                "• **Пакеты / бутылки 4,0 л** — строго для **1-й выпойки («Золотой час»)** новорождённого телёнка массой 38–42 кг (`10% ЖМ = 3,8–4,0 л`).  \n"
                "• **Пакеты / бутылки 2,0–2,5 л** — для **2-й и последующих выпоек** (по 2,0–2,5 л на кормление), чтобы не хранить размороженные остатки и не замораживать повторно."
            )
            frz_cap_eff = max(50.0, float(plan_cfg.get("freezer_vol_l", 400.0)) * 0.72)
            frg_cap_eff = max(40.0, float(plan_cfg.get("fridge_vol_l", 300.0)) * 0.65)
            need_freezers = max(1, math.ceil((plan_gold_l + plan_std_l) / frz_cap_eff))
            daily_need_l = round((calv_m / 30.0) * need_per_calf_l, 1)
            need_fridges = max(1, math.ceil((daily_need_l * 2.0 + plan_trans_l * 0.25) / frg_cap_eff))

            eq1, eq2, eq3 = st.columns(3)
            eq1.metric("Морозильных камер (−18…−20 °C)", f"{need_freezers} шт.", f"По {fmt_sp(plan_cfg.get('freezer_vol_l', 400), 0)} л (полезн. {fmt_sp(frz_cap_eff)} л)")
            eq2.metric("Холодильников (+2…+4 °C, 48 ч)", f"{need_fridges} шт.", f"По {fmt_sp(plan_cfg.get('fridge_vol_l', 300), 0)} л (оборот 48 ч: {fmt_sp(daily_need_l * 2)} л)")
            eq3.metric("Рекомендуемая тара (4 л + 2,5 л)", f"{math.ceil(plan_gold_l / 4.0)} шт. × 4л", f"+ {math.ceil((plan_std_l + plan_trans_l) / 2.5)} шт. × 2,5л")

            ct1, ct2, ct3, ct4 = st.columns([1.8, 1, 1, 1])
            c_name = ct1.text_input("Наименование тары *:", placeholder="Пакет для заморозки 4,0 л", key="cb_c_name")
            c_vol = ct2.number_input("Объём 1 ед. (л):", 0.5, 20.0, 4.0, 0.5, key="cb_c_vol")
            c_qty = ct3.number_input("Остаток на складе (шт.):", 0, 5000, 50, 5, key="cb_c_qty")
            if ct4.button("➕ Сохранить тару", use_container_width=True, key="cb_c_add") and c_name.strip():
                upsert_container_stock(farm_in, c_name.strip(), c_vol, c_qty)
                st.rerun()
            if containers:
                st.dataframe(pd.DataFrame([{"Тара для хранения": x["container_name"], "Объём (л)": fmt_sp(x["volume_l"]), "На складе (шт.)": fmt_sp(x["stock_qty"], 0), "Суммарная вместимость (л)": fmt_sp(x["volume_l"] * x["stock_qty"])} for x in containers]), use_container_width=True, hide_index=True)

            st.markdown("**🗺️ Визуальная схема размещения тары в морозильных камерах (по качеству и сроку годности):**")
            sorted_act = sorted(active_b, key=lambda x: x["expires_at"])
            cells_html = "<div style='display:grid; grid-template-columns:repeat(4, 1fr); gap:8px; margin-top:6px;'>"
            for idx_cell in range(1, 13):
                cell_lbl = f"Камера {(idx_cell - 1)//4 + 1} / Полка {(idx_cell - 1)%4 + 1}"
                if idx_cell <= len(sorted_act):
                    b_it = sorted_act[idx_cell - 1]
                    bg = "#dcfce7" if "Золотой" in b_it["quality_grade"] else ("#fef9c3" if "Стандарт" in b_it["quality_grade"] else "#ffedd5")
                    bd = "#16a34a" if "Золотой" in b_it["quality_grade"] else ("#ca8a04" if "Стандарт" in b_it["quality_grade"] else "#ea580c")
                    cells_html += f"<div style='background:{bg}; border:1.5px solid {bd}; border-radius:7px; padding:7px; font-size:12px;'><b>{cell_lbl}</b><br/>№ <b>{b_it['batch_code']}</b> ({fmt_sp(b_it['volume_left_l'])} л)<br/>{b_it['quality_grade'].split(' ')[0]} {b_it['brix_pct']}% Brix<br/><small>Годен до: {b_it['expires_at'][:10]}</small></div>"
                else:
                    cells_html += f"<div style='background:#f8fafc; border:1px dashed #94a3b8; border-radius:7px; padding:7px; font-size:12px; color:#64748b;'><b>{cell_lbl}</b><br/>⬜ Свободная ячейка<br/><small>Резерв под закладку</small></div>"
            cells_html += "</div>"
            st.markdown(cells_html, unsafe_allow_html=True)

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

    if has_access("cb_block_economy_sales"):
        with st.expander("💰 5. Экономика Банка молозива, прогноз здоровья и продажа излишков", expanded=False):
            ec1, ec2, ec3, ec4 = st.columns(4)
            c_pack = ec1.number_input("Тара + этикетка (BYN/л):", 0.0, 20.0, 0.45, 0.05, key="cb_ec_pack")
            c_elec = ec2.number_input("Пастеризация + холод (BYN/л):", 0.0, 20.0, 0.35, 0.05, key="cb_ec_elec")
            c_labor = ec3.number_input("Труд и контроль Brix (BYN/л):", 0.0, 20.0, 0.65, 0.05, key="cb_ec_lab")
            c_raw = ec4.number_input("Учётная оценка сырья (BYN/л):", 0.0, 20.0, 0.40, 0.05, key="cb_ec_raw")
            cost_1l = round(c_pack + c_elec + c_labor + c_raw, 2)
            bank_val_byn = round(total_bank_l * cost_1l, 2)
            # Экономический прогноз по здоровью: каждый телёнок с успешным трансфером IgG экономит ~85 BYN на лечении диареи/БРК и даёт +450 кг молока в 1-ю лактацию (Soberon et al., 2012)
            vet_save_byn = round(calves_covered * 85.0, 2)
            future_milk_kg = round(calves_covered * 0.5 * 450.0, 0)

            em1, em2, em3, em4 = st.columns(4)
            em1.metric("Себестоимость 1 л в Банке", f"{fmt_sp(cost_1l, 2)} BYN/л", f"Затраты на 1 телёнка: {fmt_sp(cost_1l * need_per_calf_l, 2)} BYN")
            em2.metric("Стоимость запасов в Банке", f"{fmt_sp(bank_val_byn, 2)} BYN", f"Объём: {fmt_sp(total_bank_l)} л")
            em3.metric("Экономия на ветлечении", f"+{fmt_sp(vet_save_byn, 2)} BYN", f"Защита {fmt_sp(calves_covered, 0)} гол. от диареи/БРК")
            em4.metric("Будущее молоко (1-я лакт.)", f"+{fmt_sp(future_milk_kg, 0)} кг", "Эффект высокого IgG у тёлочек")

            st.markdown("---")
            st.markdown("**🤝 Реализация (продажа) излишков качественного молозива соседним хозяйствам:**")
            sellable_b = [b for b in active_b if "Золотой" in b["quality_grade"] or "Стандарт" in b["quality_grade"]]
            if not sellable_b:
                st.info("В Банке пока нет доступных для реализации партий категорий «Золотой запас» или «Стандарт».")
            else:
                if surplus_gold_l > 0:
                    st.success(f"🟢 **Доступный профицит Золотого запаса сверх резерва:** **{fmt_sp(surplus_gold_l)} л** (потенциальная выручка: **{fmt_sp(surplus_gold_l * float(plan_cfg.get('sale_price_l_byn', 6.50)), 2)} BYN**).")
                sl1, sl2, sl3, sl4 = st.columns([1.4, 1.4, 0.9, 0.9])
                s_buyer = sl1.text_input("Покупатель (СПК / ОАО / КФХ) *:", placeholder="ОАО «Рассвет»", key="cb_s_buyer")
                s_bcode = sl2.selectbox("Партия для отгрузки:", [f"{b['batch_code']} ({fmt_sp(b['volume_left_l'])} л, {b['brix_pct']}% Brix)" for b in sellable_b], key="cb_s_bcode")
                s_vol = sl3.number_input("Объём продажи (л):", 1.0, 500.0, 12.0, 2.0, key="cb_s_vol")
                s_prc = sl4.number_input("Цена (BYN/л):", 1.0, 50.0, float(plan_cfg.get("sale_price_l_byn", 6.50)), 0.5, key="cb_s_prc")
                s_resp = st.text_input("Отпустил (ФИО ответственного) *:", key="cb_s_resp")
                if st.button("💸 Оформить продажу излишков и сформировать Ветеринарное удостоверение", key="cb_sell_btn"):
                    if not s_buyer.strip() or not s_resp.strip():
                        st.error("⚠️ Укажите наименование покупателя и ФИО ответственного!")
                    else:
                        bc_clean = s_bcode.split(" (")[0].strip()
                        record_colostrum_sale(farm_in, s_buyer.strip(), bc_clean, s_vol, s_prc, s_resp.strip())
                        tot_s = round(s_vol * s_prc, 2)
                        st.session_state["cb_last_sale_doc"] = (
                            f"ВЕТЕРИНАРНОЕ УДОСТОВЕРЕНИЕ КАЧЕСТВА И АКТ ОТПУСКА МОЛОЗИВА\n"
                            f"Поставщик: {farm_in} | Дата: {datetime.now().strftime('%d.%m.%Y')}\n"
                            f"Покупатель: {s_buyer.strip()} | Партия № {bc_clean}\n"
                            f"Отпущено: {fmt_sp(s_vol)} л по цене {fmt_sp(s_prc, 2)} BYN/л = {fmt_sp(tot_s, 2)} BYN\n"
                            f"Гарантия качества: молоко от здоровых вакцинированных коров, свободно от антибиотиков и мастита, хранение −18…−20 °C.\n"
                            f"Отпустил: _____________ / {s_resp.strip()} /"
                        )
                        st.success(f"✅ Продажа {fmt_sp(s_vol)} л на сумму {fmt_sp(tot_s, 2)} BYN проведена и списана из Банка!")
                        st.rerun()
                if st.session_state.get("cb_last_sale_doc"):
                    st.download_button("🖨️ Скачать Накладную и Удостоверение качества (HTML)", data=render_printable_html("Отпуск молозива", st.session_state["cb_last_sale_doc"]).encode("utf-8"), file_name="Otpusk_Moloziva.html", mime="text/html")

            sales_hist = fetch_colostrum_sales(farm_in)
            if sales_hist:
                st.dataframe(pd.DataFrame([{"Дата": x["sale_date"], "Покупатель": x["buyer_name"], "Партия": x["batch_code"], "Объём (л)": fmt_sp(x["sold_l"]), "Цена (BYN/л)": fmt_sp(x["price_byn_l"], 2), "Сумма (BYN)": fmt_sp(x["total_byn"], 2)} for x in sales_hist]), use_container_width=True, hide_index=True)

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