import json, hashlib, pandas as pd, streamlit as st
from datetime import datetime
from kb_engine.kb_storage import get_kb_conn
from pilot_kb_lab import extract_pages_from_uploaded_doc
def _ensure_vac_schema(cx):
    cx.executescript("CREATE TABLE IF NOT EXISTS farm_scheme_versions (version_id TEXT PRIMARY KEY, farm_hash TEXT, breed TEXT, colostrum_igg REAL, first_feed_hr REAL, head_count INTEGER, scheme_json TEXT, audit_json TEXT, conservative_mode INTEGER, created_at TEXT);"); cx.commit()
def _calc_mda_window(igg: float, feed_hr: float) -> tuple:
    k_abs = max(0.45, 1.0 - max(0.0, feed_hr - 2.0) * 0.08)
    end_day = int(round(max(14.0, min(65.0, igg * k_abs * 0.52))))
    return max(7, end_day - 14), end_day
def _run_cattle_audit(df: pd.DataFrame, vac_db: list, igg: float, feed_hr: float, heads: int, conservative: bool) -> dict:
    mda_s, mda_e = _calc_mda_window(igg, feed_hr)
    stress_days = [(0, 3, "Выпойка молозива и неонатальная адаптация"), (55, 65, "Снятие с выпойки / отъём")]
    findings = []; elisa_pts = []; pcr_pts = []
    v_map = {str(v["trade_name"]).lower(): v for v in vac_db}
    for r in df.to_dict(orient="records"):
        age = int(r.get("Возраст_дн") or 0); vname = str(r.get("Вакцина") or str()); vtype = str(r.get("Тип") or str()).lower()
        m = next((v for k, v in v_map.items() if k and (k in vname.lower() or vname.lower() in k)), None)
        if m and int(m.get("age_start_days") or 0) > age:
            findings.append({"Уровень": "CRITICAL", "Вакцина": vname, "Риск": f"Возраст {age} дн. меньше порога инструкции ({m['age_start_days']} дн.)", "Источник": f"Инструкция {m['inst_id']} (Tier 1)"})
        if age <= mda_e and ("жив" in vtype or (m and "жив" in str(m.get("vaccine_type")).lower())):
            findings.append({"Уровень": "CRITICAL", "Вакцина": vname, "Риск": f"Колостральная блокада (MDA до {mda_e} дн. при IgG={igg} г/л)", "Источник": "Граф КРС + профиль молозива"})
        for ss, se, slbl in stress_days:
            if ss <= age <= se:
                findings.append({"Уровень": "WARNING", "Вакцина": vname, "Риск": f"Попадание в технологический стресс ({slbl}, {ss}-{se} дн.)", "Источник": "Регламент КРС"})
        elisa_pts.append({"Возраст": f"{age + 21} дн.", "Цель ИФА": f"Контроль титра и CV% после {vname}", "Проб": "12-15 голов"})
    if not conservative and mda_e - mda_s >= 10:
        findings.append({"Уровень": "INFO", "Вакцина": "Иммунная яма", "Риск": f"Окно уязвимости на спаде MDA: {mda_s}–{mda_e} дн.", "Источник": "Модель Tier 2"})
        pcr_pts.append({"Возраст": f"{mda_s}-{mda_e} дн.", "Биоматериал": "Носовые смывы / фекалии", "Цель ПЦР": "Скрининг ИРТ/ВД-БС/ПГ-3/РСВ и рота-коронавирусов", "Проб": "10-12 голов"})
    cn = sum(1 for f in findings if f["Уровень"] == "CRITICAL"); wn = sum(1 for f in findings if f["Уровень"] == "WARNING")
    lc = round(heads * (cn * 38.0 + wn * 14.0 + 18.0), 2); lo = round(heads * 11.5, 2)
    return {"mda_window": f"{mda_s}–{mda_e} дн.", "findings": findings, "elisa": elisa_pts, "pcr": pcr_pts, "econ": {"loss_cur_byn": lc, "loss_opt_byn": lo, "net_save_byn": round(max(0.0, lc - lo), 2)}}
def render_vaccination_audit_module():
    st.markdown("## 💉 Аудит и оптимизация схем вакцинаций КРС")
    cx = get_kb_conn(); _ensure_vac_schema(cx)
    vac_db = [dict(r) for r in cx.execute("SELECT * FROM product_instructions WHERE category=? AND species_shard=?", ("vaccine", "cattle")).fetchall()]
    st.info(f"📚 В Реестре инструкций доступно вакцин КРС: **{len(vac_db)} шт.** (рекомендуемый минимум: 15–20 для полного покрытия).")
    c1, c2, c3, c4 = st.columns(4)
    farm_code = c1.text_input("Код хозяйства (обезличивается)", value="МТФ-1")
    breed = c2.selectbox("Порода КРС", ["Голштинская", "Белорусская чёрно-пёстрая", "Симментальская", "Красная датская"])
    igg = c3.number_input("Средний IgG молозива (г/л)", 20.0, 140.0, 65.0, 5.0)
    feed_hr = c4.number_input("Первая выпойка молозива (ч)", 0.5, 12.0, 2.0, 0.5)
    c5, c6 = st.columns([2, 2])
    heads = c5.number_input("Поголовье группы (голов)", 10, 10000, 300, 10)
    cons = c6.checkbox("🛡️ Режим консерватора (строго по официальным инструкциям Tier 1)", value=False)
    up_s = st.file_uploader("Загрузить действующую схему хозяйства (XLSX, CSV, DOCX, PDF, скан JPG/PNG):", type=["xlsx", "csv", "docx", "pdf", "jpg", "png"], key="vac_scheme_up")
    def_rows = [{"Группа": "Телята", "Возраст_дн": 14, "Вакцина": "Бовилис Бовипаст RSP", "Тип": "Инактивированная", "Доза_мл": 5.0, "Способ": "п/к"}, {"Группа": "Телята", "Возраст_дн": 42, "Вакцина": "Бовилис Бовипаст RSP (ревакц.)", "Тип": "Инактивированная", "Доза_мл": 5.0, "Способ": "п/к"}]
    if up_s and up_s.name.lower().endswith((".csv", ".xlsx")):
        def_rows = (pd.read_csv(up_s) if up_s.name.lower().endswith(".csv") else pd.read_excel(up_s)).to_dict(orient="records")
    elif up_s:
        st.warning("⚠️ Скан/документ распознан: обязательно проверьте и подтвердите ячейки в таблице ниже перед расчётом.")
        pgs = extract_pages_from_uploaded_doc(up_s)
        st.text_area("Распознанный текст файла (для сверки):", chr(10).join([p.get("text", str()) for p in pgs])[:3000], height=120)
    st.markdown("#### 📋 Верификация схемы вакцинаций (редактируемая таблица)")
    ed_df = st.data_editor(pd.DataFrame(def_rows), num_rows="dynamic", use_container_width=True, key="vac_ed_df")
    if st.button("🔬 Провести аудит схемы, расчёт экономики и сохранить версию", type="primary"):
        res = _run_cattle_audit(ed_df, vac_db, igg, feed_hr, int(heads), cons)
        fh = hashlib.sha256(("BIOEXPERT_SALT::" + farm_code.strip().lower()).encode("utf-8")).hexdigest()[:16]
        vid = "VAC-" + datetime.now().strftime("%y%m%d-%H%M%S")
        cx.execute("INSERT INTO farm_scheme_versions VALUES (?,?,?,?,?,?,?,?,?,?)", (vid, fh, breed, igg, feed_hr, int(heads), ed_df.to_json(orient="records", force_ascii=False), json.dumps(res, ensure_ascii=False), int(cons), datetime.now().isoformat())); cx.commit()
        st.success(f"✅ Версия {vid} сохранена в обезличенный архив (farm_hash={fh}). Окно колостральной блокады MDA: {res['mda_window']}")
        if res["findings"]: st.dataframe(res["findings"], use_container_width=True)
        ec = res["econ"]; m1, m2, m3 = st.columns(3)
        m1.metric("Прогноз потерь (текущая схема)", f"{ec['loss_cur_byn']:.2f} BYN")
        m2.metric("Прогноз потерь (оптимизированная)", f"{ec['loss_opt_byn']:.2f} BYN")
        m3.metric("Чистый эффект корректировки", f"+{ec['net_save_byn']:.2f} BYN")
        if res["elisa"]: st.markdown("**🧪 План ИФА-контроля иммунитета:**"); st.dataframe(res["elisa"], use_container_width=True)
        if res["pcr"]: st.markdown("**🧬 План ПЦР-скрининга возбудителей:**"); st.dataframe(res["pcr"], use_container_width=True)
        st.download_button("📥 Скачать протокол аудита (JSON)", data=json.dumps({"version_id": vid, "farm_hash": fh, "audit": res}, ensure_ascii=False, indent=2), file_name=f"{vid}.json", mime="application/json")
