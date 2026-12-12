from datetime import datetime
from pathlib import Path
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from audit_logger import log_activity, save_client_report
from auth_rbac import has_access
from colostrum_storage import (
    COLOSTRUM_PHOTOS_DIR,
    build_milk_transition_schedule,
    calc_calf_energy_protein_and_checkpoints,
    calc_pbpk_colostrum_physiology,
    complete_feeding_step,
    fetch_calves_and_steps,
    fetch_colostrum_batches,
    fmt_sp,
    get_or_save_bank_plan,
    predict_transition_diarrhea_risk,
    register_newborn_calf,
    update_calf_end_weight,
    update_calf_serum_tp,
)
from doc_workflow_engine import render_printable_html

def _cf_hint(text: str) -> None:
    st.markdown(f"<div style='color:#1b7e34; font-style:italic; font-size:0.83rem; margin-top:-0.35rem; margin-bottom:0.55rem; line-height:1.35;'>✔ {text}</div>", unsafe_allow_html=True)

def render_colostrum_feeding_module() -> None:
    st.markdown("<div class='top-sticky-module-title'>🍼 Модуль «Биоэксперт: Выпойка новорождённых телят и фотоконтроль»</div>", unsafe_allow_html=True)
    log_activity(module_name="Выпойка новорождённых телят")

    farm_in = st.sidebar.text_input("Ферма / МТФ / Отделение:", value="МТФ №1 «Центральная»", key="cf_farm_name").strip() or "Основная МТФ"
    plan_cfg = get_or_save_bank_plan(farm_in)
    calves, steps = fetch_calves_and_steps(farm_in)
    batches = fetch_colostrum_batches(farm_in)

    pending_steps = [s for s in steps if s["status"] == "Ожидает выпойки"]
    done_steps = [s for s in steps if s["status"] != "Ожидает выпойки"]
    step1_done = [s for s in done_steps if int(s["step_num"]) == 1]
    gold_hr_pct = round(sum(1 for s in step1_done if int(s["on_time"]) == 1) / max(1, len(step1_done)) * 100.0, 0) if step1_done else 100.0
    tested_calves = [c for c in calves if float(c["serum_tp_gdl"]) > 0]
    fpt_fail_cnt = sum(1 for c in tested_calves if float(c["serum_tp_gdl"]) < 5.1)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Телят на молозивной выпойке", f"{len(calves)} гол.", f"Установлен период: {plan_cfg['colostrum_days']} сут.")
    k2.metric("Ожидают выполнения шагов", f"{len(pending_steps)} выпоек", f"Выполнено с фото: {len(done_steps)}")
    k3.metric("Соблюдение «Золотого часа»", f"{gold_hr_pct:.0f}%", "1-я выпойка до 2 ч жизни")
    k4.metric("Провал иммунитета (FPT <5,1)", f"{fpt_fail_cnt} из {len(tested_calves)}", "Контроль белка 24–48 ч")

    if has_access("cf_block_new_calf"):
        with st.expander("➕ 1. Регистрация новорождённого телёнка и расчёт пошаговой инструкции", expanded=(len(calves) == 0)):
            c1, c2, c3, c4 = st.columns([1.2, 1.2, 1.3, 0.9])
            c_tag = c1.text_input("Бирковой № телёнка *:", placeholder="BY-90014", key="cf_c_tag")
            c_dam = c2.text_input("Инв. № матери:", placeholder="BY-4512", key="cf_c_dam")
            c_bdt = c3.text_input("Дата и время рождения *:", value=datetime.now().strftime("%Y-%m-%dT%H:%M"), key="cf_c_bdt")
            c_sex = c4.selectbox("Пол:", ["Тёлочка", "Бычок"], key="cf_c_sex")

            c5, c6, c7, c8 = st.columns([1, 1.2, 1.2, 1.1])
            c_wt = c5.number_input("Масса при рождении (кг):", 20.0, 65.0, 38.0, 1.0, key="cf_c_wt")
            c_ease = c6.selectbox("Характер отёла:", ["Лёгкий", "Тяжёлый (родовспоможение)", "Двойня"], key="cf_c_ease")
            c_refl = c7.selectbox("Сосательный рефлекс:", ["Активный", "Слабый (требуется дренчер)", "Отсутствует (дренчер)"], key="cf_c_refl")
            c_days = c8.number_input("Длительность периода (сут):", 1, 10, int(plan_cfg["colostrum_days"]), 1, key="cf_c_days")

            r1, r2 = st.columns([1.4, 2.6])
            c_resp = r1.text_input("Ответственный исполнитель *:", placeholder="Петрова М.И.", key="cf_c_resp")
            c_note = r2.text_input("Особые отметки (гипотермия, витальность):", key="cf_c_note")

            if st.button("📋 Зарегистрировать телёнка и сформировать пошаговый график", type="primary", key="cf_add_calf_btn"):
                if not c_tag.strip() or not c_resp.strip():
                    st.error("⚠️ Укажите бирковой номер телёнка и ФИО ответственного лица!")
                else:
                    register_newborn_calf({
                        "calf_tag": c_tag.strip(), "farm_name": farm_in, "dam_id": c_dam.strip(),
                        "birth_dt": c_bdt.strip(), "sex": c_sex, "birth_weight_kg": c_wt,
                        "calving_ease": c_ease, "suckle_reflex": c_refl, "period_days": c_days,
                        "responsible_person": c_resp.strip(), "notes": c_note.strip(),
                    })
                    st.success(f"✅ Телёнок `{c_tag}` зарегистрирован! Сформирована пошаговая инструкция на {c_days} сут.")
                    st.rerun()

    if has_access("cf_block_protocol_exec"):
        st.subheader("⏱️ 2. Пошаговая инструкция исполнителя, таймеры и фотоподтверждение")
        if not calves:
            st.info("Зарегистрируйте первого новорождённого телёнка в блоке выше.")
        else:
            sel_c_idx = st.selectbox(
                "Выберите телёнка для контроля выпойки:",
                range(len(calves)),
                format_func=lambda i: f"Бирка № {calves[i]['calf_tag']} ({calves[i]['sex']}, {calves[i]['birth_weight_kg']} кг) | Отёл: {calves[i]['birth_dt'].replace('T', ' ')} | Ответственный: {calves[i]['responsible_person']}",
                key="cf_sel_calf",
            )
            cur_calf = calves[sel_c_idx]
            c_steps = [s for s in steps if s["calf_id"] == cur_calf["calf_id"]]
            tot_igg_got = round(sum(float(s["igg_delivered_g"]) for s in c_steps if s["status"] != "Ожидает выпойки"), 1)
            step1_igg = next((float(s["igg_delivered_g"]) for s in c_steps if int(s["step_num"]) == 1 and s["status"] != "Ожидает выпойки"), 0.0)
            pbpk_c = calc_pbpk_colostrum_physiology(float(cur_calf["birth_weight_kg"]), step1_igg or tot_igg_got, 1.5)

            st.info(
                f"**Телёнок № {cur_calf['calf_tag']}** | Получено: **{fmt_sp(tot_igg_got)} г IgG** (цель первых 24 ч ≥ 200 г) | "
                f"**РВРК (Lin et al., 2020):** сычуг **{fmt_sp(pbpk_c['abomasum_g'], 0)} г** (лимит 1 дачи ≤ **{pbpk_c['safe_meal_l']} л**), "
                f"ОЦК **{pbpk_c['blood_vol_l']} л**, прогноз IgG сыворотки **{pbpk_c['est_serum_igg_gl']} г/л** (белок ~{pbpk_c['est_serum_tp_gdl']} г/дл) | "
                f"Факт крови: **{cur_calf['fpt_status']}**"
            )

            df_steps = pd.DataFrame([
                {
                    "День": s["day_num"], "Этап инструкции": s["step_title"],
                    "Окно выпойки": f"{s['planned_dt'].split('T')[-1]} – {s['deadline_dt'].split('T')[-1]}",
                    "Объём (л)": s["target_vol_l"], "Способ": s["feed_method"],
                    "№ Порции Банка": s["batch_code"] or "—", "IgG (г)": s["igg_delivered_g"],
                    "Факт время": s["actual_dt"].replace("T", " ") if s["actual_dt"] else "—",
                    "Исполнитель": s["responsible_person"],
                    "Статус и фото": f"✅ {s['status']}" if s["photo_path"] else ("⚠️ Выполнено без фото" if s["status"] != "Ожидает выпойки" else "⏳ Ожидает"),
                }
                for s in c_steps
            ])
            st.dataframe(df_steps, use_container_width=True, hide_index=True)

            open_c_steps = [s for s in c_steps if s["status"] == "Ожидает выпойки"]
            if open_c_steps:
                st.markdown("**📸 Отметка об исполнении текущего шага ответственным лицом:**")
                cur_st = open_c_steps[0]
                now_dt = datetime.now()
                dead_dt = datetime.fromisoformat(cur_st["deadline_dt"])
                mins_left = int((dead_dt - now_dt).total_seconds() // 60)
                if mins_left >= 0:
                    st.success(f"🟢 **Текущий шаг:** {cur_st['step_title']} | До закрытия окна времени осталось: **{mins_left} мин.** | Способ: **{cur_st['feed_method']}**")
                else:
                    st.error(f"🔴 **Внимание! Окно времени просрочено на {abs(mins_left)} мин.:** {cur_st['step_title']}")

                avail_batches = [b for b in batches if float(b["volume_left_l"]) >= 0.5 and "Брак" not in b["quality_grade"]]
                if int(cur_st["step_num"]) == 1:
                    avail_batches = [b for b in avail_batches if float(b["brix_pct"]) >= 22.0] or avail_batches
                b_opts = [f"{b['batch_code']} ({b['quality_grade']}, остаток {b['volume_left_l']} л)" for b in avail_batches] or ["Свежее молозиво матери (без номера Банка)"]

                ex1, ex2, ex3, ex4 = st.columns([1.6, 0.9, 0.9, 1.2])
                sel_b_lbl = ex1.selectbox("Порция молозива из Банка *:", b_opts, key=f"cf_b_{cur_st['step_id']}")
                act_vol = ex2.number_input("Выпоено (л) *:", 0.5, 6.0, float(cur_st["target_vol_l"]), 0.5, key=f"cf_v_{cur_st['step_id']}")
                act_temp = ex3.number_input("t° перед дачей (°C):", 35.0, 42.0, 38.5, 0.5, key=f"cf_t_{cur_st['step_id']}")
                act_resp = ex4.text_input("Исполнитель (ФИО) *:", value=cur_st["responsible_person"], key=f"cf_r_{cur_st['step_id']}")

                up_photo = st.file_uploader("📷 Обязательное фото-подтверждение факта выпойки (бирка телёнка + поилка/зонд) *:", type=["jpg", "jpeg", "png"], key=f"cf_ph_{cur_st['step_id']}")
                if st.button("✅ Подтвердить выполнение шага с фиксацией времени и фото", type="primary", key=f"cf_done_{cur_st['step_id']}"):
                    if not act_resp.strip():
                        st.error("⚠️ Укажите ФИО ответственного исполнителя!")
                    elif up_photo is None:
                        st.error("⚠️ Загрузите фото факта исполнения! Без фото шаг не подтверждается.")
                    else:
                        COLOSTRUM_PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
                        ph_file = COLOSTRUM_PHOTOS_DIR / f"{cur_calf['calf_tag']}_step{cur_st['step_num']}_{up_photo.name}"
                        ph_file.write_bytes(up_photo.read())
                        b_code_clean = sel_b_lbl.split(" (")[0].strip() if "(" in sel_b_lbl else ""
                        complete_feeding_step(cur_st["step_id"], b_code_clean, act_vol, act_temp, act_resp.strip(), str(ph_file))
                        st.success(f"✅ Шаг № {cur_st['step_num']} подтверждён в {datetime.now().strftime('%H:%M')} с фотофиксацией!")
                        st.rerun()

            photos_done = [s for s in c_steps if s.get("photo_path") and Path(s["photo_path"]).exists()]
            if photos_done:
                with st.expander(f"🖼️ Архив фотофиксации выпоек телёнка № {cur_calf['calf_tag']} ({len(photos_done)} фото)", expanded=False):
                    p_cols = st.columns(min(4, len(photos_done)))
                    for idx_p, st_p in enumerate(photos_done):
                        p_cols[idx_p % len(p_cols)].image(st_p["photo_path"], caption=f"День {st_p['day_num']}, Шаг {st_p['step_num']} ({st_p['actual_dt'].split('T')[-1]}) — {st_p['responsible_person']}", use_container_width=True)

            with st.expander(f"⚖️ Потребность в ОЭ/белке, контрольные точки массы и переход на молоко/ЗЦМ (после {cur_calf['period_days']}-х сут.)", expanded=False):
                ep1, ep2, ep3, ep4 = st.columns(4)
                b_wt_f = float(cur_calf["birth_weight_kg"])
                e_wt_cur = float(cur_calf.get("end_weight_kg") or 0.0)
                barn_t = ep1.number_input("t° воздуха в телятнике (°C):", -15.0, 35.0, 16.0, 1.0, key=f"cf_bt_{cur_calf['calf_id']}")
                feed_freq = ep2.selectbox("Кратность выпойки (раз/сут):", [3, 2, 4], index=0, key=f"cf_ff_{cur_calf['calf_id']}")
                trans_days = ep3.selectbox("Переход на молоко/ЗЦМ (дн.):", [3, 2, 1, 0], index=0, key=f"cf_td_{cur_calf['calf_id']}")
                in_end_wt = ep4.number_input("Факт масса при переводе (кг):", 20.0, 90.0, e_wt_cur if e_wt_cur > 0 else round(b_wt_f + 1.2, 1), 0.5, key=f"cf_ewt_{cur_calf['calf_id']}")

                ep_bal = calc_calf_energy_protein_and_checkpoints(b_wt_f, float(plan_cfg["first_day_l"]), 24.5, barn_t)
                has_fpt_flag = 0 < float(cur_calf["serum_tp_gdl"]) < 5.1
                d_risk = predict_transition_diarrhea_risk(trans_days, has_fpt_flag, feed_freq)
                _cf_hint(
                    f"<b>Рекомендуемый регламент ({feed_freq} выпойки/сут = {feed_freq * int(cur_calf['period_days'])} выпоек за {cur_calf['period_days']} дн.):</b> "
                    f"1-я дача 3,5–4,0 л (Золотой запас ≥25% Brix, 39,0 °C) + повторные дачи по 2,0 л через 7–8 ч из сосковой поилки (38,5 °C — смыкание пищеводного жёлоба, исключение руминального питья). "
                    f"Потребность в ОЭ: <b>{ep_bal['me_maint_mj']} МДж/сут</b> (покрытие <b>{ep_bal['me_cov_pct']:.0f}%</b>), СП: <b>{ep_bal['cp_intake_g']:.0f} из {ep_bal['cp_target_g']:.0f} г/сут ({ep_bal['cp_cov_pct']:.0f}%)</b>. "
                    f"Контрольные точки массы (РВРК Lin et al.): <b>0-й день: {b_wt_f} кг → 3-й день: {ep_bal['cp_day3_kg']} кг → 6-й день: {ep_bal['cp_day6_kg']} кг</b>."
                )

                if d_risk["prob_pct"] >= 30:
                    st.error(f"🚨 **Прогноз диареи при переходе ({trans_days} дн.):** **{d_risk['diarrhea_type']} — вероятность {d_risk['prob_pct']:.0f}%**. {d_risk['reason']}")
                elif d_risk["prob_pct"] >= 12:
                    st.warning(f"⚠️ **Прогноз диареи при переходе ({trans_days} дн.):** **{d_risk['diarrhea_type']} — вероятность {d_risk['prob_pct']:.0f}%**. {d_risk['reason']}")
                else:
                    st.success(f"🟢 **Прогноз диареи при плавном переходе ({trans_days} дн.):** **{d_risk['diarrhea_type']} — риск {d_risk['prob_pct']:.0f}%**. {d_risk['reason']}")

                if st.button("💾 Зафиксировать контрольное взвешивание", key=f"cf_ewt_btn_{cur_calf['calf_id']}"):
                    update_calf_end_weight(cur_calf["calf_id"], in_end_wt)
                    st.rerun()

                df_trans = pd.DataFrame(build_milk_transition_schedule(in_end_wt, int(cur_calf["period_days"]), float(plan_cfg["first_day_l"])))
                st.dataframe(df_trans, use_container_width=True, hide_index=True)

                ch1, ch2 = st.columns(2)
                with ch1:
                    hrs_x = [1, 8, 16, 24, 32, 40, 48, 56, 64]
                    aea_y = [max(5.0, round(36.0 * (0.91 ** h), 1)) for h in hrs_x]
                    fig_aea = go.Figure()
                    fig_aea.add_trace(go.Scatter(x=[f"Вып.{i+1} ({h}ч)" for i, h in enumerate(hrs_x)], y=aea_y, mode="lines+markers", name="Всасывание IgG (AEA %)", line=dict(color="#dc2626", width=3)))
                    fig_aea.update_layout(title="Кинетика закрытия кишечного барьера по 9 выпойкам", yaxis_title="Эффективность всасывания IgG (%)", height=270, margin=dict(l=20, r=20, t=40, b=20))
                    st.plotly_chart(fig_aea, use_container_width=True)
                with ch2:
                    fig_r = go.Figure(data=[go.Bar(x=["Резкий переход (0 дн.)", "Сокращённый (1 дн.)", "Плавный 3-дн. (66→33→0%)"], y=[42, 24, 7], marker_color=["#dc2626", "#f59e0b", "#16a34a"])])
                    fig_r.update_layout(title="Вероятность осмотической диареи при переходе (%)", yaxis_title="Риск диареи (%)", height=270, margin=dict(l=20, r=20, t=40, b=20))
                    st.plotly_chart(fig_r, use_container_width=True)

    if has_access("cf_block_fpt_refractometer") and calves:
        with st.expander("🩸 3. Контроль пассивного иммунитета в 24–48 ч (4-ступенчатая шкала Lombard 2020 / Голубков 2024)", expanded=False):
            st.caption("Международная 4-уровневая градация сыворотки крови телят на 24–36 часу жизни: 🟢 Отличная ≥ 9,4% Brix (IgG ≥ 25,0 г/л) | 🟢 Хорошая 8,9–9,3% Brix (IgG 18,0–24,9 г/л) | 🟡 Удовлетворительная 8,1–8,8% Brix (IgG 10,0–17,9 г/л) | 🔴 Плохая (FPT) < 8,1% Brix (IgG < 10,0 г/л).")
            sel_tp_i = st.selectbox("Телёнок (возраст 24–48 часов):", range(len(calves)), format_func=lambda i: f"Бирка № {calves[i]['calf_tag']} ({calves[i]['fpt_status']})", key="cf_tp_sel")
            tp_c = calves[sel_tp_i]
            tp1, tp2, tp3 = st.columns([1.2, 1.2, 1.4])
            in_tp = tp1.number_input("Общий белок сыворотки (г/дл):", 3.0, 9.5, float(tp_c["serum_tp_gdl"]) or 6.0, 0.1, key="cf_tp_val")
            in_bx = tp2.number_input("Brix сыворотки (%, опционально):", 0.0, 15.0, float(tp_c["serum_brix_pct"]), 0.1, key="cf_tp_bx")
            if tp3.button("💾 Зафиксировать контроль иммунитета", key="cf_tp_btn", use_container_width=True):
                update_calf_serum_tp(tp_c["calf_id"], in_tp, in_bx)
                st.rerun()

    if has_access("cf_block_staff_kpi") and steps:
        with st.expander("🏆 4. KPI-рейтинг ответственности смен и телятниц (для премирования на МТФ)", expanded=False):
            staff_stats = {}
            for s in steps:
                rp = s["responsible_person"] or "Не назначен"
                staff_stats.setdefault(rp, {"total": 0, "done": 0, "on_time": 0, "with_photo": 0})
                staff_stats[rp]["total"] += 1
                if s["status"] != "Ожидает выпойки":
                    staff_stats[rp]["done"] += 1
                    if int(s["on_time"]) == 1:
                        staff_stats[rp]["on_time"] += 1
                    if s["photo_path"]:
                        staff_stats[rp]["with_photo"] += 1
            st.dataframe(pd.DataFrame([
                {
                    "Ответственный исполнитель": k, "Назначено выпоек": v["total"], "Выполнено": v["done"],
                    "Вовремя (%)": f"{round(v['on_time']/max(1, v['done'])*100)}%" if v["done"] else "—",
                    "С фотофиксацией (%)": f"{round(v['with_photo']/max(1, v['done'])*100)}%" if v["done"] else "—",
                }
                for k, v in staff_stats.items()
            ]), use_container_width=True, hide_index=True)

    if has_access("cf_func_zcm_bridge") and calves:
        avg_tp = round(sum(float(c["serum_tp_gdl"]) for c in tested_calves) / len(tested_calves), 2) if tested_calves else 0.0
        st.session_state["colostrum_to_zcm_bridge"] = {
            "farm_name": farm_in, "calves_count": len(calves),
            "gold_hour_pct": gold_hr_pct, "avg_serum_tp": avg_tp,
            "fpt_fail_cnt": fpt_fail_cnt,
        }
        st.caption("🔗 Данные о соблюдении «Золотого часа» и уровне пассивного иммунитета (FPT) автоматически переданы в модуль **«ЗЦМ и кормление телят»**.")

    uname_cur = st.session_state.get("auth_user", {}).get("username", "user")
    if st.button("📑 Сохранить журнал выпойки телят в Личный кабинет", key="cf_save_rep"):
        rep_h = render_printable_html(
            f"Журнал молозивной выпойки — {farm_in}",
            f"Ферма: {farm_in} | Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n"
            f"Телят на выпойке: {len(calves)} гол. | Выполнено шагов с фото: {len(done_steps)} | Соблюдение «Золотого часа»: {gold_hr_pct:.0f}%"
        )
        save_client_report(uname_cur, "Выпойка новорождённых телят", f"Журнал молозивной выпойки ({farm_in})", farm_name=farm_in, html_content=rep_h)
        st.success("✅ Журнал выпойки сохранён в архив Личного кабинета!")