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
    for p_cand in (KB_CASES_FILE, BIO_CORE_DIR / "data" / "cattle_biochemistry_1_395_group_refs_v4.4.jsonl"):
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

    st.caption("Загрузите пару файлов: протокол с результатами и заключение эксперта. Система извлечёт нарушения, причины, связи и паттерны и выполнит сравнительный аудит «Эксперт vs Биоэксперт».")
    u1, u2 = st.columns(2)
    up_pr = u1.file_uploader("1. Протокол с результатами (Excel / CSV / PDF / фото):", type=["xlsx", "xls", "csv", "pdf", "png", "jpg", "jpeg"], key="kb_pair_pr")
    up_ex = u2.file_uploader("2. Интерпретация эксперта (DOCX / PDF / TXT / фото):", type=["docx", "pdf", "txt", "png", "jpg", "jpeg"], key="kb_pair_ex")
    exp_manual_txt = st.text_area("Или вставьте текст заключения эксперта вручную:", height=90, key="kb_exp_manual_txt")

    proto_obj = None
    if up_pr is not None:
        ext_p = up_pr.name.rsplit(".", 1)[-1].lower()
        proto_obj = audit_protocol_with_confidence(parse_excel_fn(up_pr, ""), "excel") if (ext_p in ("xlsx", "xls", "csv") and parse_excel_fn) else parse_pdf_or_image_protocol(up_pr.name, up_pr.getvalue(), "")

    exp_text = exp_manual_txt.strip()
    if up_ex is not None and not exp_text:
        ext_e = up_ex.name.rsplit(".", 1)[-1].lower()
        exp_text = parse_expert_word_conclusion(up_ex).get("full_text", "") if ext_e == "docx" else "\n".join(str(p.get("text") or "") for p in load_document_pages(up_ex.name, up_ex.getvalue()))
    if not exp_text: return

    u_login = str((st.session_state.get("current_user") or {}).get("login", "vet_specialist"))
    if st.session_state.get("c1_last_txt") != exp_text:
        st.session_state["c1_entities"] = extract_expert_entities_deterministic(exp_text)
        st.session_state["c1_last_txt"] = exp_text
        e0 = st.session_state["c1_entities"]
        log_c1_audit("expert_text_extracted", {"mode_auto_suggested": e0["mode_auto_suggested"], "mode_chosen": "deterministic", "sentence_coverage_pct": e0["sentence_coverage_pct"], "entity_coverage_pct": e0["entity_coverage_pct"], "out_of_dictionary_mentions": e0.get("out_of_dictionary_mentions", []), "user": u_login, "cost_usd": 0.0})

    ent = st.session_state["c1_entities"]
    if ent.get("extraction_mode") == "deterministic":
        ood_str = f" · Вне словаря: `{', '.join(ent['out_of_dictionary_mentions'])}`" if ent.get("out_of_dictionary_mentions") else ""
        st.caption(f"📝 Детерминированный разбор: покрытие предложений **{ent.get('sentence_coverage_pct', 0)}%** ({ent.get('sentences_covered', 0)}/{ent.get('sentences_total', 0)}) · покрытие по словарю **{ent.get('entity_coverage_pct', 0)}%** ({ent.get('dict_matched', 0)}/{ent.get('dict_total', 0)}){ood_str}.")
        if ent.get("mode_auto_suggested") == "llm_suggested":
            st.info("ℹ️ Покрытие ниже 70%, обнаружены термины вне словаря или текст без явных маркеров — рекомендуется разбор через DeepSeek с проверкой цитат (~$0.0005 / ~0.0016 BYN).")
            if st.button("🤖 Разобрать через DeepSeek с проверкой цитат (~$0.0005 / ~0.0016 BYN)", key="c1_btn_llm"):
                ent_llm, _ = extract_expert_entities_llm(exp_text, u_login)
                st.session_state["c1_entities"] = ent_llm; ent = ent_llm

    stages = load_cattle_stages()
    gres = resolve_customer_group_label((proto_obj or {}).get("metadata", {}).get("customer_group", ""))
    stg_obj = gres.get("matched_stage")
    s_opts = ["— Уточните стадию цикла КРС —"] + [f"{s['title']} [{s['abbr']}]" for s in stages]
    def_idx = next((i + 1 for i, s in enumerate(stages) if stg_obj and s["abbr"] == stg_obj["abbr"]), 0)
    pick_s = st.selectbox("Стадия технологического цикла КРС:", s_opts, index=def_idx, key="c1_stage_sel")
    if pick_s != s_opts[0]: stg_obj = next(s for s in stages if f"{s['title']} [{s['abbr']}]" == pick_s)

    cmp_res = compare_expert_vs_bioexpert(proto_obj, ent, stg_obj)
    m1, m2 = st.columns(2)
    m1.metric("1. Полнота структуры (completeness)", f"{cmp_res['completeness_pct']}%")
    m2.metric("2. Согласованность с цифрами (reliability)", f"{cmp_res['reliability_pct']}%")

    c1, c2, c3 = st.columns(3)
    c1.markdown("**1. Совпало (оба выявили):**\n" + ("\n".join(f"- {x}" for x in cmp_res["matched_both"]) or "- Совпадений не выявлено"))
    c2.markdown("**2. Расхождения, требующие ревью:**\n" + ("\n".join(f"- {x}" for x in cmp_res["only_expert_review"]) or "- Новых расхождений нет"))
    c3.markdown("**3. Дополнительно выявила платформа (предикторы / риски):**\n" + ("\n".join(f"- {x['label']}" for x in cmp_res["only_platform_tagged"]) or "- Дополнительных сигналов нет"))

    if cmp_res["direct_contradiction"]:
        st.error("⛔ Прямое противоречие между выводом эксперта («норма») и отклонениями в протоколе: создание draft-гипотезы заблокировано.")
    elif cmp_res["only_expert_raw"] and not cmp_res["draft_allowed"]:
        st.warning(f"⚠️ Согласованность ({cmp_res['reliability_pct']}%) < 30%: создание draft-гипотезы заблокировано.")
    elif cmp_res["needs_extra_review"]:
        st.warning("🟡 Серая зона согласованности (30–70%): создание draft разрешено с пометкой усиленной проверки (`needs_extra_review`).")

    if st.button("💾 Сохранить прецедент и аудит сравнения (тройной SHA-256)", type="primary", key="c1_btn_save"):
        if gres.get("status") in ("ambiguous", "unknown") and gres.get("customer_raw") and stg_obj:
            _p_sha = hashlib.sha256(json.dumps(proto_obj or {}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
            record_stage_alias_draft(gres["customer_raw"], stg_obj, u_login, protocol_sha256=_p_sha)
        sv = save_compared_expert_case(proto_obj, exp_text, ent, cmp_res, stg_obj["abbr"] if stg_obj else "UNSET", u_login)
        if not sv["saved"]:
            st.warning(f"Точный дубль пары уже сохранён ранее (`{sv['confirmed_conclusion_of']}`).")
        else:
            st.session_state["c1_unexported_pending"] = True
            st.success(f"Прецедент сохранён (`{sv['case_id']}`, статус: `{sv['version_status']}`, по текущей версии: `{sv['confirmation_count']}` раз, по всей цепочке версий `version_of` включая предыдущие: `{sv.get('chain_confirmation_total', 1)}` раз).")
