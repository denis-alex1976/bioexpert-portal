import json
from typing import Any, Callable, Dict, Optional
import pandas as pd
import streamlit as st
from kb_engine.lab_csv_adapter import list_protocol_templates, save_protocol_template, parse_analyzer_csv, compute_derived_and_hybrid_cai, build_protocol_excel_bytes
from kb_engine.custom_analytes_manager import draft_new_analyte_with_llm

def render_lab_gateway_ui(group_refs_map: Dict[str, Dict[str, tuple]], can_gen_tpl: bool = True, lab_opts: Dict[str, bool] = None) -> None:
    opts = {"tpl_select": True, "tpl_clone": True, "tpl_upload": True, "header_fields": True, "input_mode": True}
    if lab_opts: opts.update(lab_opts)
    st.markdown("### 🔬 Кабинет лаборатории: импорт CSV, формирование бланка и интерпретация")
    tpls = list_protocol_templates()
    tpl_map = {t["template_id"]: t for t in tpls}
    sel_tid = "cattle_biochemistry_protocol_v1" if "cattle_biochemistry_protocol_v1" in tpl_map else (list(tpl_map.keys())[0] if tpl_map else "")
    if opts.get("tpl_select") or opts.get("tpl_clone") or opts.get("tpl_upload"):
        with st.container(border=True):
            if opts.get("tpl_select") and tpl_map:
                sel_tid = st.selectbox("Шаблон бланка протокола:", list(tpl_map.keys()), index=list(tpl_map.keys()).index(sel_tid), format_func=lambda x: f"{x} — {tpl_map[x].get('template_name', '')}", key="lab_tpl_sel")
            if opts.get("tpl_clone") or opts.get("tpl_upload"):
                t_cols = st.columns(2 if (opts.get("tpl_clone") and opts.get("tpl_upload")) else 1); ci = 0
                if opts.get("tpl_clone"):
                    with t_cols[ci].expander("🧬 Изменить / клонировать шаблон под другой вид", expanded=False):
                        sp_new = st.text_input("Название вида в шапке (напр. СВИНЕЙ):", key="lab_clone_sp")
                        id_new = st.text_input("Код шаблона (напр. swine_biochem_v1):", key="lab_clone_id")
                        if sp_new.strip() and id_new.strip() and st.button("Создать копию шаблона", key="lab_clone_btn"):
                            import copy, json; _cl = copy.deepcopy(tpl_map[sel_tid]); _cl["template_id"] = id_new.strip(); _cl["template_name"] = f"Протокол ({sp_new.strip()})"; _cl["species_title"] = sp_new.strip().upper()
                            save_protocol_template(json.dumps(_cl, ensure_ascii=False)); st.success(f"Шаблон `{id_new.strip()}` создан!"); st.rerun()
                    ci += 1
                if opts.get("tpl_upload"):
                    with t_cols[ci].expander("➕ Загрузить новый шаблон (Excel + JSON)", expanded=False):
                        up_x = st.file_uploader("1. Эталонный бланк Excel (.xlsx):", type=["xlsx"], key="lab_up_tpl_xlsx")
                        up_j = st.file_uploader("2. JSON-описание (.json):", type=["json"], key="lab_up_tpl_json")
                        if up_j and st.button("Сохранить шаблон", key="lab_sv_tpl"):
                            tid = save_protocol_template(up_j.getvalue().decode("utf-8"), excel_bytes=(up_x.getvalue() if up_x else b"")); st.success(f"Шаблон `{tid}` сохранён!"); st.rerun()
    meta = {"party_role": "Заказчик", "customer": "ООО «Альгимед-Агро»", "applicant": "", "protocol_no": "№401-Б", "protocol_date": "", "act_no": "", "act_date": "", "sample_date": "", "test_date": ""}
    if opts.get("header_fields"):
        with st.container(border=True):
            pr1, pr2 = st.columns(2)
            meta["party_role"] = pr1.radio("Сторона 1 (поле 1):", ["Заказчик", "Исполнитель"], horizontal=True, key="lab_party_role")
            meta["app_role"] = pr2.radio("Сторона 2 (поле 2):", ["Заявитель (хозяйство)", "Заказчик"], horizontal=True, key="lab_app_role")
            r1, r2, r3, r4 = st.columns(4)
            meta["customer"] = r1.text_input(f"{meta['party_role']}:", value=meta["customer"], key="lab_m_cust")
            meta["applicant"] = r2.text_input(f"{meta['app_role']}:", value="", key="lab_m_app")
            meta["protocol_no"] = r3.text_input("№ протокола:", value=meta["protocol_no"], key="lab_m_pno")
            meta["protocol_date"] = r4.text_input("Дата протокола:", value="", key="lab_m_pdt")
            d0, d1, d2, d3 = st.columns(4)
            meta["act_no"] = d0.text_input("Акт отбора (№):", value="", key="lab_m_act")
            meta["act_date"] = d1.text_input("Дата акта отбора:", value="", key="lab_m_ad")
            meta["sample_date"] = d2.text_input("Дата получения биоматериала:", value="", key="lab_m_sd")
            meta["test_date"] = d3.text_input("Дата испытания:", value="", key="lab_m_td")
    _u_obj = st.session_state.get("auth_user") or {}
    _u_login = str(_u_obj.get("username") or st.session_state.get("username") or "guest")
    _org_name = str(_u_obj.get("org_name") or meta.get("applicant") or "")
    _client_lbl = _org_name or str(_u_obj.get("full_name") or _u_login)
    from kb_engine.lab_profiles_and_groups import get_full_analyte_catalog, list_custom_tech_groups, get_cattle_general_indicative_refs, PROTOCOL_INDICATIVE_DISCLAIMER
    from kb_engine.lab_libraries_ui import render_profiles_and_groups_panels
    from kb_engine.lab_org_and_clients import list_lab_customers, save_lab_customer, get_org_members, delegate_org_member_features
    _org_id = str(_u_obj.get("org_id") or _u_login)
    all_group_refs = dict(group_refs_map)
    for _cg in list_custom_tech_groups(_u_login, _org_name): all_group_refs[_cg["group_name"]] = _cg["refs"]
    with st.expander("⚙️ Настройки лаборатории, профилей, заказчиков, референсов и прав сотрудников", expanded=False):
        if opts.get("ref_choice", True):
            _ref_src = st.radio("Источник референсных интервалов:", ["Экспертная база «Биоэксперт» (по группам)", "Общие ориентировочные референсы КРС (с примечанием)"], horizontal=True, key="lab_ref_source_mode")
            if "Общие" in _ref_src:
                _ind_m = {k: (v["min"], v["max"]) for k, v in get_cattle_general_indicative_refs().items()}
                all_group_refs = {g: _ind_m for g in (all_group_refs.keys() or ["Общая группа КРС"])}
                meta["indicative_disclaimer"] = PROTOCOL_INDICATIVE_DISCLAIMER
        if opts.get("client_db", True):
            _custs = list_lab_customers(_org_id)
            cc1, cc2, cc3, cc4 = st.columns([2, 1.5, 1, 1])
            _sel_c = cc1.selectbox("База заказчиков (хозяйств):", ["— Выбрать из списка —"] + [c["name"] for c in _custs], key="lab_pick_cust")
            if _sel_c != "— Выбрать из списка —": meta["customer"] = _sel_c
            _nc_n = cc2.text_input("Новый заказчик:", key="lab_new_cname")
            _nc_u = cc3.text_input("УНП:", key="lab_new_cunp")
            if cc4.button("➕ В базу", key="lab_add_cbtn") and _nc_n.strip():
                save_lab_customer(_org_id, _nc_n, _nc_u); st.rerun()
        if _u_obj.get("is_org_admin"):
            _members = get_org_members(_org_id, _u_login)
            if _members:
                _m_pick = st.selectbox("👥 Делегирование прав сотруднику организации:", list(_members.keys()), key="lab_org_mem_sel")
                _pool = sorted(_u_obj.get("features") or [])
                _cur_mf = [f for f in (_members[_m_pick].get("features") or []) if f in _pool]
                _new_mf = st.multiselect("Разрешённые опции сотрудника (в рамках пакета организации):", _pool, default=_cur_mf, key="lab_org_mem_feats")
                if st.button("Сохранить права сотрудника", key="lab_org_mem_save"):
                    delegate_org_member_features(_u_login, _m_pick, _new_mf); st.success("Права сотрудника обновлены!")
        grp_names = list(all_group_refs.keys()) or ["Общая группа КРС"]
        _picked_grp, _man_codes = render_profiles_and_groups_panels(all_group_refs, _u_login, _org_name, _client_lbl, show_profiles=opts.get("profiles", True), show_groups=opts.get("custom_groups", True))
    sel_grp = grp_names[0] if _picked_grp.startswith("—") else _picked_grp
    _cat_map = {x["canon"]: x for x in get_full_analyte_catalog()}
    if not _man_codes: _man_codes = list(_cat_map.keys())[:21]
    src_mode = st.radio("Источник данных:", ["Выгрузка CSV анализатора", "Ручное заполнение"], horizontal=True, key="lab_src_m") if opts.get("input_mode") else "Выгрузка CSV анализатора"
    animals, flagged = [], []
    if src_mode.startswith("Выгрузка"):
        up_csv = st.file_uploader("CSV / TXT файл с прибора:", type=["csv", "txt", "tsv"], key="lab_up_csv")
        if up_csv:
            parsed = parse_analyzer_csv(up_csv.getvalue(), default_group="")
            animals = [a for a in (parsed.get("animals") or []) if any(v is not None and not pd.isna(v) for v in (a.get("values") or {}).values())]
            for _idx_a, _a in enumerate(animals, 1): _a["sample_no"] = str(_idx_a)
            flagged = parsed.get("flagged_cells", [])
    else:
        with st.container(border=True):
            mg1, mg2 = st.columns([2.2, 1.0])
            sel_grp = mg1.selectbox("Технологическая группа животных (включая библиотеку аккаунта):", grp_names, key="lab_grp_sel")
            n_rows = mg2.number_input("Количество проб:", min_value=1, max_value=150, value=5, key="lab_man_cnt")
            col_cfg = {c: st.column_config.NumberColumn(_cat_map[c]["short"], help=_cat_map[c]["full"]) for c in _man_codes if c in _cat_map}
            base_df = pd.DataFrame([{"№": i+1, "Инв. номер": f"{i+1:03d}", "Бар-код": f"{i+1:03d}", "Группа": sel_grp, **{c: None for c in _man_codes if c in _cat_map}} for i in range(int(n_rows))])
            ed_df = st.data_editor(base_df, column_config=col_cfg, use_container_width=True, hide_index=True, key="lab_man_ed")
            g_r = all_group_refs.get(sel_grp, {})
            def _hl_cell(val, col):
                if col not in g_r or val is None or pd.isna(val): return ""
                try: vf = float(val)
                except Exception: return "background-color:#FEE2E2;color:#991B1B;font-weight:700;"
                if vf < 0: return "background-color:#FEE2E2;color:#991B1B;font-weight:700;"
                lo, hi = g_r[col][0], g_r[col][1]
                if lo is not None and vf < float(lo): return "background-color:#DBEAFE;color:#1E40AF;font-weight:700;"
                if hi is not None and vf > float(hi): return "background-color:#FEE2E2;color:#991B1B;font-weight:700;"
                return ""
            st.caption("Контроль значений (красный — < 0 или выше нормы, синий — ниже нормы):")
            st.dataframe(ed_df.style.apply(lambda s: [_hl_cell(v, s.name) for v in s], axis=0), column_config=col_cfg, use_container_width=True, hide_index=True)
            for _, r in ed_df.iterrows():
                vals = {c: float(r[c]) for c in _man_codes if c in _cat_map and pd.notna(r.get(c))}
                if vals: animals.append({"sample_no": str(r["№"]), "animal_id": str(r["Инв. номер"]), "barcode": str(r["Бар-код"]), "group": str(r.get("Группа") or sel_grp), "values": vals, "text_overrides": {}, "cai_is_calc": False})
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
    _a4_ok, _a4_pages = False, max(1, (len(animals) + 14) // 15)
    if _xls_bytes:
        import io as _io_a4
        from openpyxl import load_workbook as _lw_a4
        _wb_chk = _lw_a4(_io_a4.BytesIO(_xls_bytes)); _ws_chk = _wb_chk.active
        _a4_ok = (_ws_chk.page_setup.paperSize == 9 and int(_ws_chk.page_setup.fitToWidth or 0) == 1 and len(_ws_chk.row_breaks.brk) == max(0, _a4_pages - 1))
    b1, b2 = st.columns(2)
    if _xls_bytes:
        with b1:
            _chk_a4 = st.checkbox(f"✅ Бланк протокола проверен на соответствие формату A4 без разрывов и артефактов ({_a4_pages} лист. A4)", value=_a4_ok, key="lab_chk_a4_verified")
            if _chk_a4:
                st.download_button("📥 Скачать Excel-протокол (.xlsx)", data=_xls_bytes, file_name=f"Protocol_{meta.get('protocol_no', 'lab')}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="lab_dl_xlsx", use_container_width=True)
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
            if opts.get("auto_summary", True): d1.download_button(f"📋 1. Резюме ({_dp['summary_pages']} стр., PDF)", data=_dp["summary_pdf"], file_name=f"{_dp['summary_no']}.pdf", mime="application/pdf", key="lab_dl_sum", use_container_width=True)
            if opts.get("full_interp", True): d2.download_button(f"📑 2. Полная интерпретация ({_dp['full_pages']} стр., PDF)", data=_dp["full_pdf"], file_name=f"{_dp['full_no']}.pdf", mime="application/pdf", key="lab_dl_full", use_container_width=True)
            d3.download_button(f"💼 3. {_dp['act_no']} ({_dp['act_pages']} стр., PDF)", data=_dp["act_pdf"], file_name=f"{_dp['act_no']}.pdf", mime="application/pdf", key="lab_dl_act", use_container_width=True)
    with st.expander("🗄️ Архив документов и отпечатков SHA-256" + (" (все аккаунты)" if _is_sa else " (мой аккаунт)"), expanded=False):
        from kb_engine.biochem_archive_manager import list_archive_records
        _recs = list_archive_records(_u_login, is_superadmin=_is_sa)
        if _recs: st.dataframe(pd.DataFrame(_recs)[["id", "created_at", "owner_user", "org_name", "protocol_no", "samples_cnt", "sum_doc_no", "int_doc_no", "act_doc_no", "sha256_act", "delivery_channels_json"]], use_container_width=True, hide_index=True)
        else: st.info("В архиве пока нет сформированных пакетов документов.")
