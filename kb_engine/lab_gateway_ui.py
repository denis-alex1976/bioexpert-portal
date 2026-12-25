import json
from typing import Any, Callable, Dict, Optional
import pandas as pd
import streamlit as st
from kb_engine.lab_csv_adapter import list_protocol_templates, save_protocol_template, parse_analyzer_csv, compute_derived_and_hybrid_cai, build_protocol_excel_bytes
from kb_engine.custom_analytes_manager import draft_new_analyte_with_llm

def render_lab_gateway_ui(group_refs_map: Dict[str, Dict[str, tuple]], can_gen_tpl: bool = True, on_send_to_interp: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
    st.markdown("### 🔬 Кабинет лаборатории: импорт CSV, формирование бланка и интерпретация")
    tpls = list_protocol_templates()
    tpl_map = {t["template_id"]: t for t in tpls}
    c_t1, c_t2 = st.columns([2.5, 2.0], vertical_alignment="bottom")
    sel_tid = c_t1.selectbox("Шаблон бланка протокола:", list(tpl_map.keys()), key="lab_tpl_pick") if tpl_map else ""
    with c_t2.expander("➕ Загрузить новый шаблон (Excel + JSON)", expanded=False):
        up_x = st.file_uploader("1. Эталонный бланк Excel (.xlsx):", type=["xlsx"], key="lab_up_tpl_xlsx")
        up_j = st.file_uploader("2. JSON-описание структуры (.json):", type=["json"], key="lab_up_tpl_json")
        if up_j and st.button("Сохранить шаблон", key="lab_sv_tpl"):
            tid = save_protocol_template(up_j.getvalue().decode("utf-8"), excel_bytes=(up_x.getvalue() if up_x else b""))
            st.success(f"Шаблон `{tid}` сохранён!"); st.rerun()
    m1, m2, m3, m4 = st.columns(4)
    meta = {
        "customer": m1.text_input("Заказчик:", value="ООО «Альгимед-Агро»", key="lab_m_cust"),
        "applicant": m2.text_input("Заявитель (хозяйство):", value="", key="lab_m_app"),
        "protocol_no": m3.text_input("№ протокола:", value="№401-Б", key="lab_m_pno"),
        "act_no": m4.text_input("Акт отбора:", value="", key="lab_m_act"),
    }
    d0, d1, d2, d3 = st.columns(4)
    meta["act_date"] = d0.text_input("Дата акта отбора:", value="", key="lab_m_ad")
    meta["sample_date"] = d1.text_input("Дата отбора:", value="", key="lab_m_sd")
    meta["test_date"] = d2.text_input("Дата исследования:", value="", key="lab_m_td")
    meta["protocol_date"] = meta["test_date"]
    def_grp = d3.selectbox("Технологическая группа КРС:", list(group_refs_map.keys()) or ["Новотельные коровы"], key="lab_def_grp")

    src_mode = st.radio("Источник данных:", ["Выгрузка CSV анализатора", "Ручное заполнение"], horizontal=True, key="lab_src_m")
    animals, flagged = [], []
    if src_mode.startswith("Выгрузка"):
        up_csv = st.file_uploader("CSV / TXT файл с прибора:", type=["csv", "txt", "tsv"], key="lab_up_csv")
        if up_csv:
            parsed = parse_analyzer_csv(up_csv.getvalue(), default_group=def_grp)
            animals, flagged = parsed["animals"], parsed["flagged_cells"]
            if parsed.get("unknown_codes"): st.warning(f"⚠️ Новые коды вне словаря: `{', '.join(parsed['unknown_codes'])}`")
    else:
        n_man = st.number_input("Количество проб:", min_value=1, max_value=150, value=5, key="lab_man_n")
        animals = [{"sample_no": str(i+1), "animal_id": f"AN-{i+1:03d}", "barcode": f"{i+1:03d}", "group": def_grp, "values": {}, "text_overrides": {}, "cai_is_calc": False} for i in range(int(n_man))]
    with st.expander("➕ Добавить новый показатель (AI-черновик на ревью Суперадмина)"):
        nc1, nc2, nc3 = st.columns([1.2, 2.0, 1.0])
        n_code, n_name, n_unit = nc1.text_input("Код:", key="lab_new_c"), nc2.text_input("Название:", key="lab_new_n"), nc3.text_input("Ед. изм.:", key="lab_new_u")
        if st.button("🤖 Сформировать AI-черновик", key="lab_new_ai") and n_code.strip():
            draft_new_analyte_with_llm(n_code.strip(), n_name.strip(), n_unit.strip()); st.success("Отправлено на ревью Суперадмину!")
    if not animals:
        if src_mode.startswith("Выгрузка") and up_csv: st.warning("⚠️ Не удалось распознать пробы в CSV. Проверьте структуру колонок файла.")
        return
    if flagged:
        st.error(f"🚨 Отрицательные значения / флаг `<` ({len(flagged)} яч.):")
        st.dataframe(pd.DataFrame(flagged).style.map(lambda _: "background-color: #FFD6D6; color: #900000; font-weight: bold"), use_container_width=True, hide_index=True)
        neg_only = [f for f in flagged if float(f.get("value", 0)) < 0]
        lt_pos = [f for f in flagged if float(f.get("value", 0)) >= 0]
        fc1, fc2 = st.columns(2)
        tpl_neg = fc1.selectbox(f"Замена для < 0 ({len(neg_only)} яч.):", ["Не заменять", "ниже предела обнаружения", "< 0.1", "следы", "—", "Свой текст..."], index=1 if neg_only else 0, key="lab_neg_sel")
        tpl_pos = fc2.selectbox(f"Замена для флага < при числе > 0 ({len(lt_pos)} яч.):", ["Не заменять", "ниже предела обнаружения", "< 0.1", "—"], key="lab_pos_sel")
        rep_neg = st.text_input("Свой текст для < 0:", key="lab_lt_cust") if tpl_neg == "Свой текст..." else tpl_neg
        if tpl_neg != "Не заменять" and rep_neg:
            for f in neg_only:
                for a in animals:
                    if a["sample_no"] == f["sample_no"]: a["text_overrides"][f["canon"]] = rep_neg
        if tpl_pos != "Не заменять":
            for f in lt_pos:
                for a in animals:
                    if a["sample_no"] == f["sample_no"]: a["text_overrides"][f["canon"]] = tpl_pos
    edit_codes = ["AST", "ALT", "GGT", "BIL_T", "BIL_D", "CHOL", "HDL", "TRIG", "UREA", "CREA", "CA", "CA_ION", "P", "MG", "FE", "GLU", "TP", "ALB", "NEFA", "BHB"]
    ed_df = st.data_editor(pd.DataFrame([{"Проба": a["sample_no"], "Инв. №": a["animal_id"], "Бар-код": a["barcode"], "Группа": a["group"], **{ec: a["values"].get(ec) for ec in edit_codes}} for a in animals]), use_container_width=True, hide_index=True, key="lab_grid_ed")
    for idx_r, r_ser in ed_df.iterrows():
        if idx_r < len(animals):
            animals[idx_r].update({"animal_id": str(r_ser["Инв. №"] or animals[idx_r]["animal_id"]), "barcode": str(r_ser["Бар-код"] or animals[idx_r]["barcode"]), "group": str(r_ser["Группа"] or def_grp)})
            for ec in edit_codes:
                if pd.notna(r_ser.get(ec)) and str(r_ser.get(ec)).strip() != "": animals[idx_r]["values"][ec] = float(r_ser[ec])
    compute_derived_and_hybrid_cai(animals)
    if any(a.get("cai_is_calc") for a in animals): st.caption("ℹ️ CAI рассчитан по Ca и альбумину.")
    _u_obj = st.session_state.get("auth_user") or {}
    _u_login = str(_u_obj.get("username") or st.session_state.get("username") or "guest")
    _is_sa = (str(_u_obj.get("role") or "").lower() == "superadmin" or _u_login == "superadmin")
    _c_type = "legal" if (str(_u_obj.get("account_type") or _u_obj.get("org_type") or "").lower() == "legal" or bool(_u_obj.get("org_name") or _u_obj.get("unp"))) else "individual"
    _doc3_lbl = "Акт выполненных работ для юрлиц (PDF)" if _c_type == "legal" else "Отчёт о проделанной работе (PDF)"
    _xls_bytes = build_protocol_excel_bytes(animals, meta, tpl_map[sel_tid], group_refs_map) if (can_gen_tpl and sel_tid in tpl_map) else b""
    b1, b2 = st.columns(2)
    if _xls_bytes: b1.download_button("📥 Скачать Excel-протокол (.xlsx)", data=_xls_bytes, file_name=f"Protocol_{meta.get('protocol_no', 'lab')}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="lab_dl_xlsx", use_container_width=True)
    if b2.button("📄 Сформировать документы", key="lab_make_docs", type="primary", use_container_width=True):
        st.session_state["lab_docs_proto"] = {"metadata": meta, "animals": animals}; st.session_state.pop("lab_arch_id", None)
    b2.markdown(f"<div style='color:#4B5563;font-size:0.86rem;font-style:italic;line-height:1.45;'>1. Краткое резюме (отклонения и выводы — PDF)<br/>2. Полная интерпретация (таблицы, графики, причины, прогноз, рекомендации — PDF)<br/>3. {_doc3_lbl}</div>", unsafe_allow_html=True)
    if st.session_state.get("lab_docs_proto"):
        from biochem_module import build_expert_biochem_report
        from kb_engine.biochem_docs_generator import generate_three_biochem_pdfs
        from kb_engine.biochem_archive_manager import save_archive_package, append_archive_delivery
        _lp = st.session_state["lab_docs_proto"]; _rep = build_expert_biochem_report(_lp["animals"])
        with st.container(border=True):
            st.markdown("#### 📤 Отправка и скачивание сформированных документов")
            _ch_sel = st.multiselect("Каналы отправки клиенту:", ["E-mail", "Viber", "Telegram"], default=st.session_state.get("lab_ch_sel", ["E-mail"]), key="lab_ch_sel")
            _deliv = {}
            if _ch_sel:
                _cc = st.columns(len(_ch_sel))
                for _ci, _cn in enumerate(_ch_sel):
                    _v = _cc[_ci].text_input(f"{_cn} получателя:", key=f"lab_dst_{_cn}")
                    if _v.strip(): _deliv[_cn] = _v.strip()
            _dp = generate_three_biochem_pdfs(_lp, _rep, client_type=_c_type, delivery_channels=_deliv)
            if "lab_arch_id" not in st.session_state:
                st.session_state["lab_arch_id"] = save_archive_package(_u_login, str(_u_obj.get("org_name") or meta.get("applicant") or ""), _c_type, _lp, _dp, excel_bytes=_xls_bytes, delivery_info=_deliv)
            if _deliv and st.button("✉️ Зафиксировать отправку в аккаунте и архиве", key="lab_log_deliv"):
                append_archive_delivery(st.session_state["lab_arch_id"], _deliv); st.success("Отправка зафиксирована в архиве аккаунта!")
            d1, d2, d3 = st.columns(3)
            d1.download_button(f"📋 1. Резюме ({_dp['summary_pages']} стр., PDF)", data=_dp["summary_pdf"], file_name=f"{_dp['summary_no']}.pdf", mime="application/pdf", key="lab_dl_sum", use_container_width=True)
            d2.download_button(f"📑 2. Полная интерпретация ({_dp['full_pages']} стр., PDF)", data=_dp["full_pdf"], file_name=f"{_dp['full_no']}.pdf", mime="application/pdf", key="lab_dl_full", use_container_width=True)
            d3.download_button(f"💼 3. {_dp['act_no']} ({_dp['act_pages']} стр., PDF)", data=_dp["act_pdf"], file_name=f"{_dp['act_no']}.pdf", mime="application/pdf", key="lab_dl_act", use_container_width=True)
    with st.expander("🗄️ Архив документов и отпечатков SHA-256" + (" (все аккаунты)" if _is_sa else " (мой аккаунт)"), expanded=False):
        from kb_engine.biochem_archive_manager import list_archive_records
        _recs = list_archive_records(_u_login, is_superadmin=_is_sa)
        if _recs: st.dataframe(pd.DataFrame(_recs)[["id", "created_at", "owner_user", "org_name", "protocol_no", "samples_cnt", "sum_doc_no", "int_doc_no", "act_doc_no", "sha256_act", "delivery_channels_json"]], use_container_width=True, hide_index=True)
        else: st.info("В архиве пока нет сформированных пакетов документов.")
