import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import pandas as pd
import streamlit as st

KB_CASES_FILE = Path("biochem_cases_kb.jsonl")
_LOCAL_CORE = Path("bio-expert_core")
_DESKTOP_CORE = Path(__file__).resolve().parent / "bio-expert_core"
BIO_CORE_DIR = _LOCAL_CORE if _LOCAL_CORE.exists() else _DESKTOP_CORE

def load_biochem_cases_kb() -> List[Dict[str, Any]]:
    """Загружает накопленные прецеденты (Протокол Excel + Заключение эксперта Word) из JSONL."""
    cases: List[Dict[str, Any]] = []
    for p_cand in (Path("knowledge_core/expert_biochem_cases.jsonl"), KB_CASES_FILE, BIO_CORE_DIR / "data" / "cattle_biochemistry_1_395_group_refs_v4.4.jsonl"):
        if p_cand.exists():
            for ln in p_cand.read_text(encoding="utf-8", errors="ignore").splitlines():
                if ln.strip():
                    try:
                        cases.append(json.loads(ln))
                    except Exception:
                        pass
    return cases

def parse_expert_word_conclusion(docx_file) -> Dict[str, Any]:
    """Извлекает структуру экспертного заключения из Word (.docx): хозяйство, группу, паттерны и рекомендации."""
    import docx
    doc = docx.Document(docx_file)
    paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    full_txt = "\n".join(paras)
    low = full_txt.lower()

    farm_m = re.search(r"(?:принадлежащих|хозяйств[оау]|оао|спк|кфх|суп|зао)\s+[«\"]?([А-Яа-яA-Za-z0-9\s\-№\.]{3,45})[»\"]?", full_txt, re.IGNORECASE)
    farm_name = farm_m.group(1).strip() if farm_m else docx_file.name.rsplit(".", 1)[0]

    detected_patterns: List[str] = []
    kw_map = {
        "Гепатодистрофия / гепатоз": ["гепатодистроф", "гепатоз", "белково-синтетическ", "печен"],
        "Холестаз / патология желчевыводящих путей": ["холестаз", "желчевывод", "холангит", "билирубин"],
        "Панкреопатия": ["панкреопат", "панкреатит", "поджелудочн", "липаз", "амилаз"],
        "Остеодистрофия (ацидозная / алкалозная)": ["остеодистроф", "рахит", "кальциево-фосфорн"],
        "Кетоз / энергодефицит": ["кетоз", "энергодефицит", "гипогликем", "бгмк"],
        "Нефропатия (нефроз / нефрит)": ["нефроз", "нефрит", "нефропат", "почечн"],
        "Алиментарная анемия": ["анеми", "железодефицит"],
    }
    for pat_lbl, kws in kw_map.items():
        if any(k in low for k in kws):
            detected_patterns.append(pat_lbl)

    recs = [p for p in paras if any(w in p.lower() for w in ["рекоменд", "ввести", "примен", "скоррект", "исключ", "контрол"])][:6]
    for tbl in getattr(doc, "tables", []):
        for row in tbl.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            if any(cells):
                paras.append("| " + " | ".join(cells) + " |")
    return {
        "farm": farm_name,
        "raw_text": full_txt,
        "patterns": detected_patterns or ["Индивидуальный метаболический профиль"],
        "recommendations": recs,
    }

def find_similar_kb_cases(detected_titles: List[str], top_k: int = 3) -> List[Dict[str, Any]]:
    """Подбирает похожие разобранные случаи из базы прецедентов РБ по совпадению паттернов."""
    cases = load_biochem_cases_kb()
    if not cases or not detected_titles:
        return []
    q_words = set(" ".join(detected_titles).lower().split())
    scored = []
    for c in cases:
        c_txt = json.dumps(c, ensure_ascii=False).lower()
        hits = sum(1 for w in q_words if len(w) > 4 and w in c_txt)
        if hits > 0:
            scored.append((hits, c))
    scored.sort(key=lambda x: -x[0])
    return [x[1] for x in scored[:top_k]]

def render_kb_lb_updater_ui(parse_excel_fn=None) -> None:
    import streamlit as st
    from kb_engine.multiformat_loader import load_document_pages
    from kb_engine.biochem_protocol_loader import audit_protocol_with_confidence, parse_pdf_or_image_protocol
    from kb_engine.lifecycle_stages import resolve_customer_group_label, load_cattle_stages, record_stage_alias_draft
    from kb_engine.expert_case_comparator import extract_expert_entities_deterministic, extract_expert_entities_llm, compare_expert_vs_bioexpert, save_compared_expert_case, log_c1_audit, export_cases_bundle_json, merge_cloud_cases_bundle


    if st.session_state.get("c1_unexported_pending"):
        b_json, b_cnt = export_cases_bundle_json(only_new=True, mark_exported=False)
        st.error(f"🚨 **Внимание:** у вас есть невыгруженные прецеденты (**{b_cnt}** шт.). В облачном режиме (Streamlit Cloud) они будут потеряны при перезапуске контейнера — скачайте пакет прямо сейчас:")
        if st.download_button("📥 Скачать сформированный пакет прецедентов (.json)", data=b_json, file_name="bioexpert_cases_bundle.json", mime="application/json", type="primary", key="c1_urgent_dl"):
            export_cases_bundle_json(only_new=True, mark_exported=True)
            st.session_state["c1_unexported_pending"] = False
            st.rerun()
    with st.expander("🔄 Обмен прецедентами: Облако ↔ Локальный мастер-узел (экспорт / импорт .json)", expanded=False):
        st.caption("Локальный мастер-узел (`D:\\BIOEXPERT_PORTABLE\\PBPK\\PBPK-база`) является источником истины для сборки облачного снапшота `kb_cloud.sqlite.gz`. При работе с двух машин перед сборкой выполняется `git pull` и бесконфликтное слияние пакетов.")
        only_n = st.checkbox("Выгружать только новые прецеденты (с момента последнего экспорта)", value=True, key="c1_only_new_chk")
        b_data, b_num = export_cases_bundle_json(only_new=only_n, mark_exported=False)
        sc1, sc2 = st.columns(2)
        if sc1.download_button(f"📥 Скачать пакет (.json, кейсов: {b_num})", data=b_data, file_name="bioexpert_cases_bundle.json", mime="application/json", key="c1_dl_bundle"):
            export_cases_bundle_json(only_new=only_n, mark_exported=True)
            st.session_state["c1_unexported_pending"] = False
        imp_f = sc2.file_uploader("📤 Импортировать пакет из облака в мастер-узел (.json):", type=["json"], key="c1_ul_bundle")
        if imp_f is not None and st.button("🔀 Выполнить бесконфликтное слияние в мастер-базу", key="c1_merge_btn"):
            mr = merge_cloud_cases_bundle(imp_f.getvalue().decode("utf-8"), u_login)
            st.success(f"Слияние завершено: новых **{mr['added_new']}**, новых версий эксперта **{mr['added_versions']}**, пропущено дублей **{mr['skipped']}**.")

    st.caption("Загрузите одну или несколько пар файлов (протоколы и заключения эксперта). Система сопоставит пары по имени/ID, сравнит глубину интерпретации и проверит новые паттерны по базе знаний (10 451 карт.).")
    u1, u2 = st.columns(2)
    up_prs = u1.file_uploader("1. Протоколы с результатами (Excel / CSV / PDF / фото):", type=["xlsx", "xls", "csv", "pdf", "png", "jpg", "jpeg"], accept_multiple_files=True, key="kb_pr_up")
    up_exs = u2.file_uploader("2. Интерпретации эксперта (DOCX / PDF / TXT / фото):", type=["docx", "pdf", "txt", "png", "jpg", "jpeg"], accept_multiple_files=True, key="kb_ex_up")
    exp_manual_txt = st.text_area("Или вставьте текст заключения эксперта вручную (для одиночного протокола):", height=80, key="kb_exp_manual_txt")

    def _read_proto(f_obj):
        ext_p = f_obj.name.rsplit(".", 1)[-1].lower()
        if ext_p in ("xlsx", "xls", "csv") and parse_excel_fn:
            return audit_protocol_with_confidence(parse_excel_fn(f_obj, ""), "excel")
        return audit_protocol_with_confidence(parse_pdf_or_image_protocol(f_obj.name, f_obj.getvalue()), ext_p)

    def _read_expert_txt(f_obj):
        ext_e = f_obj.name.rsplit(".", 1)[-1].lower()
        if ext_e == "docx":
            return parse_expert_word_conclusion(f_obj).get("full_text", "")
        return "\n".join(str(pg.get("text") or "") for pg in load_document_pages(f_obj.name, f_obj.getvalue())).strip()

    if not up_prs and not up_exs and not exp_manual_txt.strip():
        return

    u_login = str((st.session_state.get("current_user") or {}).get("login", "vet_specialist"))
    proto_list = [{"name": f.name, "obj": _read_proto(f), "preview": json.dumps((_read_proto(f) or {}).get("metadata") or {}, ensure_ascii=False)} for f in (up_prs or [])]
    expert_list = [{"name": f.name, "text": _read_expert_txt(f)} for f in (up_exs or [])]
    if exp_manual_txt.strip():
        expert_list.append({"name": "Ручной ввод текста", "text": exp_manual_txt.strip()})
    if not expert_list:
        st.info("Загрузите заключение эксперта или вставьте текст вручную для запуска сравнения.")
        return

    from kb_engine.expert_case_comparator import match_protocol_expert_batch, compute_interpretation_depth_report, verify_and_stage_novel_patterns
    from kb_engine.doubt_matrix_engine import evaluate_active_hypotheses
    stages = load_cattle_stages()
    s_opts = ["— Уточните стадию цикла КРС —"] + [f"{s['title']} [{s['abbr']}]" for s in stages]
    if not proto_list:
        proto_list = [{"name": "Без файла протокола (только текст)", "obj": None, "preview": ""}]

    matched_pairs = match_protocol_expert_batch(proto_list, expert_list)
    if len(proto_list) > 1 or len(expert_list) > 1:
        st.markdown("### 🔗 Сцена сопоставления пар (Протокол ↔ Заключение эксперта)")
        ex_names = ["— Не выбрано (пропустить) —"] + [e["name"] for e in expert_list]
        for mp in matched_pairs:
            c_p, c_st, c_sel = st.columns([2.2, 1.8, 2.5])
            c_p.markdown(f"📄 **{mp['proto_name']}**")
            c_st.caption(f"{'✅ ' + mp['match_reason'] if mp['status'] == 'auto_matched' else '⚠️ ' + mp['match_reason']}")
            def_e = (mp["expert_idx"] + 1) if mp["expert_idx"] is not None else 0
            pick_e = c_sel.selectbox("Заключение", ex_names, index=def_e, key=f"pair_ex_sel_{mp['proto_idx']}", label_visibility="collapsed")
            mp["expert_idx"] = (ex_names.index(pick_e) - 1) if pick_e != ex_names[0] else None
    elif len(proto_list) == 1 and len(expert_list) == 1 and matched_pairs[0]["expert_idx"] is None:
        matched_pairs[0]["expert_idx"] = 0

    active_pairs = [mp for mp in matched_pairs if mp["expert_idx"] is not None]
    if not active_pairs:
        st.warning("Выберите хотя бы одно заключение эксперта в сцене сопоставления пар.")
        return

    batch_ready = []
    for idx_pair, mp in enumerate(active_pairs):
        pr_item = proto_list[mp["proto_idx"]]
        ex_item = expert_list[mp["expert_idx"]]
        proto_obj = pr_item["obj"]
        exp_text = ex_item["text"]
        if not exp_text:
            continue

        with st.container(border=True):
            st.markdown(f"#### Пара #{idx_pair + 1}: `{pr_item['name']}` ↔ `{ex_item['name']}`")
            ent = extract_expert_entities_deterministic(exp_text)
            if ent.get("extraction_mode") == "deterministic":
                ood_str = f" · Вне словаря: `{', '.join(ent['out_of_dictionary_mentions'])}`" if ent.get("out_of_dictionary_mentions") else ""
                st.caption(f"📝 Детерминированный разбор: покрытие **{ent.get('sentence_coverage_pct', 0)}%**{ood_str}")
                if ent.get("mode_auto_suggested") == "llm_suggested":
                    if st.button(f"🤖 Разобрать через DeepSeek с проверкой цитат (~$0.0005)", key=f"c1_llm_{idx_pair}"):
                        ent, _ = extract_expert_entities_llm(exp_text, u_login)

            gres = resolve_customer_group_label((proto_obj or {}).get("metadata", {}).get("customer_group", ""))
            stg_obj = gres.get("matched_stage")
            def_idx = next((i + 1 for i, s in enumerate(stages) if stg_obj and s["abbr"] == stg_obj["abbr"]), 0)
            pick_s = st.selectbox("Стадия технологического цикла КРС:", s_opts, index=def_idx, key=f"c1_stg_{idx_pair}")
            if pick_s != s_opts[0]:
                stg_obj = next(s for s in stages if f"{s['title']} [{s['abbr']}]" == pick_s)

            eval_m = evaluate_active_hypotheses(proto_obj, stg_obj["legacy_biochem_key"], []) if (proto_obj and stg_obj) else []
            cmp_res = compare_expert_vs_bioexpert(proto_obj, ent, stg_obj, [m["title_ru"] for m in eval_m if m.get("eval_state") == "core_matched"])
            depth_rep = compute_interpretation_depth_report(ent, cmp_res, eval_m)

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Полнота структуры", f"{cmp_res['completeness_pct']}%")
            m2.metric("Согласованность", f"{cmp_res['reliability_pct']}%")
            m3.metric("Глубина: Эксперт", f"{depth_rep['expert_syndromes_cnt']} синдр. / {depth_rep['expert_causal_links_cnt']} связ.")
            m4.metric("Глубина: Биоэксперт", f"{depth_rep['platform_core_cnt']} ядро / {depth_rep['platform_early_predictors_cnt']} предикт.")

            c1, c2, c3 = st.columns(3)
            c1.markdown("**1. Совпало (оба выявили):**\n" + ("\n".join(f"- {x}" for x in cmp_res["matched_both"]) or "- Совпадений нет"))
            c2.markdown("**2. Назвал эксперт (пропущено платформой):**\n" + ("\n".join(f"- {x}" for x in cmp_res["only_expert_review"]) or "- Расхождений нет"))
            c3.markdown("**3. Дополнительно выявила платформа:**\n" + ("\n".join(f"- {x['label']}" for x in cmp_res["only_platform_extra"]) or "- Нет"))
            if cmp_res.get("group_count_comparison"):
                st.markdown(f"**📊 Количественное сравнение по группам (расхождений по поголовью: {cmp_res.get('group_count_discrepancy', 0)}):**")
                st.dataframe(pd.DataFrame(cmp_res["group_count_comparison"]), use_container_width=True, hide_index=True)

            if cmp_res["direct_contradiction"]:
                st.error("⛔ Прямое противоречие между выводом эксперта («норма») и отклонениями в протоколе: создание draft заблокировано.")
            elif cmp_res["only_expert_raw"] and not cmp_res["draft_allowed"]:
                st.warning(f"⚠️ Согласованность ({cmp_res['reliability_pct']}%) < 30%: создание draft-гипотезы заблокировано.")
            elif cmp_res["needs_extra_review"]:
                st.warning("🟡 Серая зона согласованности (30–70%): при подтверждении по базе знаний draft будет помечен усиленной проверкой.")

            batch_ready.append((pr_item, ex_item, proto_obj, exp_text, ent, gres, stg_obj, cmp_res, depth_rep))

    if batch_ready and st.button(f"💾 Сохранить пакет прецедентов ({len(batch_ready)} шт.) и проверить новые паттерны по БД", type="primary", key="c1_btn_save_batch"):
        saved_n, dup_n, drafts_n, no_src_n = 0, 0, 0, 0
        for pr_item, ex_item, proto_obj, exp_text, ent, gres, stg_obj, cmp_res, depth_rep in batch_ready:
            if gres.get("status") in ("ambiguous", "unknown") and gres.get("customer_raw") and stg_obj:
                _p_sha = hashlib.sha256(json.dumps(proto_obj or {}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
                record_stage_alias_draft(gres["customer_raw"], stg_obj, u_login, protocol_sha256=_p_sha)
            for _ug in (cmp_res.get("unmatched_expert_groups") or []):
                record_stage_alias_draft(_ug, stg_obj, u_login)
            sv = save_compared_expert_case(proto_obj, exp_text, ent, cmp_res, stg_obj["abbr"] if stg_obj else "UNSET", u_login)
            if not sv["saved"]:
                dup_n += 1
                continue
            saved_n += 1
            if cmp_res.get("draft_allowed") and cmp_res.get("only_expert_raw"):
                nov_res = verify_and_stage_novel_patterns(cmp_res["only_expert_raw"], stg_obj, u_login)
                for nr in nov_res:
                    if nr["status"] == "draft_created":
                        drafts_n += 1
                        st.info(f"🧠 **Новый паттерн `{nr['syndrome']}` передан в Реестр гипотез (`draft`):** {nr['note']}")
                    elif nr["status"] == "needs_expert_source":
                        no_src_n += 1
                        st.warning(f"📚 **Паттерн `{nr['syndrome']}` (`needs_expert_source`):** {nr['note']}")
        if saved_n > 0:
            st.session_state["c1_unexported_pending"] = True
        st.success(f"Пакет обработан: сохранено **{saved_n}** прецедентов (дублей пропущено: {dup_n}) · Новых draft-гипотез в Реестре: **{drafts_n}** · Требуют первоисточника (`needs_expert_source`): **{no_src_n}**.")
