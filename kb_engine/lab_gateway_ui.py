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
    with c_t2.expander("➕ Загрузить новый JSON-шаблон бланка"):
        up_tpl = st.file_uploader("JSON-спецификация:", type=["json"], key="lab_up_tpl")
        if up_tpl and st.button("Сохранить шаблон", key="lab_sv_tpl"):
            save_protocol_template(up_tpl.getvalue().decode("utf-8")); st.rerun()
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
    b1, b2 = st.columns(2)
    if can_gen_tpl and sel_tid in tpl_map:
        b1.download_button("📥 Скачать Excel-протокол (.xlsx)", data=build_protocol_excel_bytes(animals, meta, tpl_map[sel_tid], group_refs_map), file_name=f"Protocol_{meta.get('protocol_no', 'lab')}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="lab_dl_xlsx")
    if on_send_to_interp and b2.button("🧠 Передать в интерпретацию", key="lab_to_interp"):
        on_send_to_interp({"metadata": meta, "animals": animals})
