import hashlib, json, re, sqlite3, py_compile
from pathlib import Path
from typing import Any, Dict, List, Optional
from kb_engine.doubt_matrix_engine import evaluate_active_hypotheses

CASES_JSONL = Path("knowledge_core/expert_biochem_cases.jsonl")
SYNDROMES = {
    "Кетоз / ОЭБ": ["кетоз", "бгмк", "bhb", "нэжк", "nefa", "дефицит энерг", "энергодефицит", "оэб", "гипогликем", "гипергликем"],
    "Гепатодистрофия / холестаз": ["гепато", "печен", "печень", "липидоз", "аст", "алт", "ггт", "билирубин", "холестаз", "холецистит", "холангит", "желчевывод", "де ритиса", "деритиса", "холестерол"],
    "Гипокальциемия / парез": ["гипокальц", "парез", "молочн", "кальциево-фосфорн", "кальц"],
    "Гипофосфатемия / остеодистрофия": ["гипофосф", "гиперфосф", "фосфор", "остеодистроф", "рахит"],
    "Гипомагниемия": ["гипомагн", "магн", "тетани"],
    "Ацидоз рубца": ["ацидоз", "рубец", "рубцов", "лактат"],
    "Дефицит IgG (FPT)": ["колострал", "igg", "иммуноглобулин", "молозив"],
    "Белковый обмен / нефропатия": ["гипопротеин", "гипоальбумин", "гипоглобулин", "мочевин", "креатинин", "нефро", "альбумин-глобулин"],
    "Панкреопатия": ["панкреопат", "панкреатит", "липаз", "амилаз"],
    "Смещение сычуга": ["смещение сычуга", "смещению сычуга", "гипокалием"],
    "Железодефицитная анемия": ["анеми", "гипоферроем", "желез"],
}

def compute_triple_hashes(proto: Optional[Dict[str, Any]], exp_txt: str) -> Dict[str, str]:
    pb = json.dumps((proto or {}).get("animals") or [], sort_keys=True, ensure_ascii=False)
    ph = hashlib.sha256(pb.encode("utf-8")).hexdigest()[:24]
    eh = hashlib.sha256(str(exp_txt or "").strip().encode("utf-8")).hexdigest()[:24]
    return {"protocol_sha256": ph, "expert_text_sha256": eh, "pair_sha256": hashlib.sha256(f"{ph}:{eh}".encode()).hexdigest()[:24]}

def _ensure_conclusion_counts_table(cx: sqlite3.Connection) -> None:
    cx.execute("CREATE TABLE IF NOT EXISTS expert_conclusion_counts (conclusion_hash TEXT PRIMARY KEY, confirmation_count INTEGER NOT NULL DEFAULT 1, version_of TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, last_case_id TEXT)")
    cols = {r[1] for r in cx.execute("PRAGMA table_info(expert_conclusion_counts)").fetchall()}
    if "version_of" not in cols: cx.execute("ALTER TABLE expert_conclusion_counts ADD COLUMN version_of TEXT")

def get_chain_confirmation_total(cx: sqlite3.Connection, conclusion_hash: str) -> int:
    tot, cur, seen = 0, conclusion_hash, set()
    while cur and cur not in seen:
        seen.add(cur)
        r = cx.execute("SELECT confirmation_count, version_of FROM expert_conclusion_counts WHERE conclusion_hash=?", (cur,)).fetchone()
        if not r: break
        tot += int(r[0]); cur = r[1]
    return max(1, tot)

def classify_case_version_status(hashes: Dict[str, str]) -> Dict[str, Any]:
    e_hash, cur_cnt = hashes["expert_text_sha256"], 1
    if DB_PATH.exists():
        cx = sqlite3.connect(DB_PATH, timeout=10)
        try:
            _ensure_conclusion_counts_table(cx)
            rc = cx.execute("SELECT confirmation_count FROM expert_conclusion_counts WHERE conclusion_hash=?", (e_hash,)).fetchone()
            if rc: cur_cnt = int(rc[0])
        finally: cx.close()
    if not CASES_JSONL.exists(): return {"version_status": "new_pair", "changed": "both", "version_of": None, "prev_conclusion_hash": None, "confirmed_conclusion_of": None, "confirmation_count": 1}
    rows = [json.loads(l) for l in CASES_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]
    for c in reversed(rows):
        if (c.get("hashes") or {}).get("pair_sha256") == hashes["pair_sha256"]: return {"version_status": "exact_duplicate", "changed": "none", "version_of": None, "prev_conclusion_hash": None, "confirmed_conclusion_of": c.get("case_id"), "confirmation_count": cur_cnt}
    for c in reversed(rows):
        ch = c.get("hashes") or {}
        if ch.get("protocol_sha256") == hashes["protocol_sha256"]: return {"version_status": "new_expert_version", "changed": "expert_text", "version_of": c.get("case_id"), "prev_conclusion_hash": ch.get("expert_text_sha256"), "confirmed_conclusion_of": None, "confirmation_count": 1}
    same_txt = [c for c in rows if (c.get("hashes") or {}).get("expert_text_sha256") == e_hash]
    if same_txt: return {"version_status": "same_expert_conclusion", "changed": "protocol", "version_of": None, "prev_conclusion_hash": None, "confirmed_conclusion_of": same_txt[-1].get("case_id"), "confirmation_count": cur_cnt + 1}
    return {"version_status": "new_pair", "changed": "both", "version_of": None, "prev_conclusion_hash": None, "confirmed_conclusion_of": None, "confirmation_count": 1}

import uuid, requests
from datetime import datetime
from pilot_kb_lab import load_deepseek_api_key
DB_PATH = Path("knowledge_core/kb.sqlite")

def log_c1_audit(op: str, details: Dict[str, Any]) -> None:
    if not DB_PATH.exists(): return
    cx = sqlite3.connect(DB_PATH, timeout=10)
    try:
        cx.execute("INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?,?,?,?)", (datetime.now().isoformat(), op, "v2.0", json.dumps(details, ensure_ascii=False)))
        cx.commit()
    finally: cx.close()

def extract_expert_entities_deterministic(expert_text: str) -> Dict[str, Any]:
    from kb_engine.lifecycle_stages import resolve_customer_group_label
    _clean_lines, _tbl_findings, _cur_grp, _cur_abbr = [], [], "", ""
    for _rl in str(expert_text or "").splitlines():
        _srl = _rl.strip()
        if "|" in _srl:
            _cells = [c.strip() for c in _srl.strip("|").split("|") if c.strip() and not set(c.strip()) <= {"-", ":"}]
            if _cells:
                _nums = [float(c.replace(",", ".")) for c in _cells[1:] if re.fullmatch(r"\d+(?:[.,]\d+)?", c)]
                if not _nums:
                    for _hc in _cells:
                        if len(_hc) >= 3 and not any(w in _hc.lower() for w in ("показател", "количеств", "таблиц")):
                            _gr = resolve_customer_group_label(_hc)
                            _cur_grp = _hc
                            _cur_abbr = _gr["matched_stage"]["abbr"] if _gr.get("matched_stage") else "UNSET"
                    _clean_lines.append(_rl)
                    continue
                if all(v == 0.0 for v in _nums): continue
                _ind = _cells[0]
                _syn_hit = next((s for s, kws in SYNDROMES.items() if any(k in _ind.lower() for k in kws)), _ind)
                _cnt_v = int(_nums[0]) if len(_nums) >= 1 else None
                _pct_v = float(_nums[1]) if len(_nums) >= 2 else None
                _tbl_findings.append({"group_raw": _cur_grp or "Не указана", "stage_abbr": _cur_abbr or "UNSET", "indicator": _ind, "syndrome": _syn_hit, "animals_count": _cnt_v, "pct": _pct_v})
                _clean_lines.append(f"{_cur_grp}: {_ind} ({_cnt_v} жив., {_pct_v}%)" if _pct_v is not None else f"{_cur_grp}: {_ind} ({_cnt_v} жив.)")
                continue
        else:
            _gr2 = resolve_customer_group_label(_srl)
            if len(_srl) <= 75 and _gr2.get("matched_stage"):
                _cur_grp, _cur_abbr = _srl, _gr2["matched_stage"]["abbr"]
        _clean_lines.append(_rl)
    expert_text = "\n".join(_clean_lines)
    txt = str(expert_text or "").strip(); low = txt.lower()
    sents = [x.strip() for x in re.split(r'[.\n;]+', txt) if x.strip()]
    has_m = any(m in low for m in ("нарушен", "причин", "следств", "связ", "паттерн", "->", "→"))
    viols = [s for s, kws in SYNDROMES.items() if any(k in low for k in kws)]
    causes, links, pats, cov_sents = [], [], [], set()
    for idx_s, ln in enumerate(sents):
        ll = ln.lower()
        if any(any(k in ll for k in kws) for kws in SYNDROMES.values()): cov_sents.add(idx_s)
        if any(w in ll for w in ("причин", "вследствие", "на фоне", "из-за", "обусловлен", "дефицит", "избыток")): causes.append(ln); cov_sents.add(idx_s)
        if "->" in ln or "→" in ln or any(w in ll for w in ("приводит к", "вызывает", "следствием", "переход")): links.append(ln); cov_sents.add(idx_s)
        if any(w in ll for w in ("паттерн", "сочетани", "синдром", "профиль")): pats.append(ln); cov_sents.add(idx_s)
    sent_cov = round((len(cov_sents) / max(1, len(sents))) * 100)
    dict_m = re.findall(r'\b(bhb|бгмк|nefa|нэжк|ast|аст|ggt|ггт|билирубин|кальц\w*|фосфор\w*|магн\w*|глюкоз\w*|мочевин\w*|белок\w*|альбумин\w*|igg|лактат\w*|кетоз\w*|липидоз\w*|парез\w*|ацидоз\w*)\b', low)
    matched_d = sum(1 for m in dict_m if any(any(k in m for k in kws) for kws in SYNDROMES.values()))
    dict_cov = round((matched_d / max(1, len(dict_m))) * 100) if dict_m else (100 if viols else 0)
    sug = "deterministic_structured" if (has_m and min(sent_cov, dict_cov) >= 70) else "llm_suggested"
    ood_terms = sorted(set(re.findall(r'\b(гаптоглобин\w*|фибриноген\w*|параоксоназ\w*|церулоплазмин\w*|амилоид\w*|селен\w*|кобальт\w*|цинк\w*|медь|меди|йод\w*|витамин\s*[a-eа-е0-9]+|sdh|gldh|ck|кфк|ldh|лдг)\b', low)))
    if ood_terms: sug = "llm_suggested"
    return {"extraction_mode": "deterministic", "group_table_findings": _tbl_findings, "mode_auto_suggested": sug, "sentences_covered": len(cov_sents), "sentences_total": len(sents), "sentence_coverage_pct": sent_cov, "dict_matched": matched_d, "dict_total": len(dict_m), "entity_coverage_pct": dict_cov, "out_of_dictionary_mentions": ood_terms, "violations": viols, "causes": causes, "causal_links": links, "patterns": pats, "raw_text_low": low}

def extract_expert_entities_llm(expert_text: str, user_login: str = "vet_specialist") -> Tuple[Dict[str, Any], float]:
    api_key = load_deepseek_api_key()
    url = "https://" + ".".join(("api", "deepseek", "com")) + "/chat/completions"
    sys_p = 'Извлеки из текста эксперта JSON: {"items": [{"type": "violation|cause|causal_link|pattern", "text": "...", "source_quote": "точная цитата из текста"}]}. Верни ТОЛЬКО JSON.'
    resp = requests.post(url, json={"model": "deepseek-chat", "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": expert_text[:6000]}], "response_format": {"type": "json_object"}, "temperature": 0.1}, headers={"User-Agent": "BioExpertPortal/1.0", "Authorization": f"Bearer {api_key}"}, timeout=45)
    resp.raise_for_status()
    data = resp.json(); u = data.get("usage", {})
    usd = round((u.get("prompt_tokens", 0) * 0.28 + u.get("completion_tokens", 0) * 0.42) / 1e6, 6)
    items = json.loads(data["choices"][0]["message"]["content"]).get("items") or []
    low_src = expert_text.lower()
    viols, causes, links, pats, no_quote = [], [], [], [], 0
    for it in items:
        q = str(it.get("source_quote") or "").strip()
        if not q or q.lower() not in low_src: no_quote += 1; continue
        tp, tx = it.get("type"), str(it.get("text") or "").strip()
        if tp == "violation": viols.append(tx)
        elif tp == "cause": causes.append(tx)
        elif tp == "causal_link": links.append(tx)
        elif tp == "pattern": pats.append(tx)
    res = {"extraction_mode": "llm_verified_quotes", "mode_auto_suggested": "llm_suggested", "violations": viols, "causes": causes, "causal_links": links, "patterns": pats, "entities_found": len(items) - no_quote, "entities_without_quote": no_quote, "cost_usd": usd, "raw_text_low": low_src}
    log_c1_audit("expert_text_extracted", {"llm_mode": True, "user": user_login, "cost_usd": usd, "entities_found": res["entities_found"], "entities_without_quote": no_quote})
    return res, usd

def compare_expert_vs_bioexpert(protocol_obj: Optional[Dict[str, Any]], expert_entities: Dict[str, Any], stage_obj: Optional[Dict[str, Any]], engine_titles: Optional[List[str]] = None) -> Dict[str, Any]:
    has_nums = bool(protocol_obj and (protocol_obj.get("animals") or []))
    exp_v = set(expert_entities.get("violations") or [])
    has_cl = bool((expert_entities.get("causes") or []) or (expert_entities.get("causal_links") or []))
    comp = (30 if has_nums else 0) + (25 if stage_obj else 0) + (25 if exp_v else 0) + (20 if has_cl else 0)
    plat_tagged: Dict[str, str] = {}
    for et in (engine_titles or []):
        for s, kws in SYNDROMES.items():
            if any(k in et.lower() for k in kws): plat_tagged[s] = "risk"
    if has_nums and stage_obj:
        for m in evaluate_active_hypotheses(protocol_obj, stage_obj["legacy_biochem_key"], list(engine_titles or [])):
            if m["eval_state"] in ("core_matched", "core_partial_support"):
                tag = "early_predictor" if m["eval_state"] == "core_partial_support" else "risk"
                for s, kws in SYNDROMES.items():
                    if any(k in m["title_ru"].split("(")[0].lower() for k in kws): plat_tagged.setdefault(s, tag)
    plat_s = set(plat_tagged.keys())
    both, only_e, only_p_keys = sorted(exp_v & plat_s), sorted(exp_v - plat_s), sorted(plat_s - exp_v)
    review_items = [f"Эксперт утверждает: «{v}»; платформа не подтверждает по текущим правилам/данным; требуется проверка источника или гипотезы эксперта." for v in only_e]
    plat_extra = [{"title": k, "tag": plat_tagged[k], "label": f"{k} (`{'ранний предиктор' if plat_tagged[k]=='early_predictor' else 'метаболический / каскадный риск'}`)"} for k in only_p_keys]
    low_t = str(expert_entities.get("raw_text_low") or "")
    direct_contra = bool(any(w in low_t for w in ("в пределах нормы", "отклонений не выявлено", "клинически здорово", "патологии нет")) and len(plat_s) > 0)
    rel = 50 if not has_nums else (90 if (not exp_v and not plat_s) else round((len(both) / max(1, len(exp_v | plat_s))) * 100))
    if not only_e or direct_contra or rel < 30: draft_ok, extra_rev = False, False
    elif rel < 70: draft_ok, extra_rev = True, True
    else: draft_ok, extra_rev = True, False
    from kb_engine.lifecycle_stages import resolve_customer_group_label
    _grp_totals, _grp_syn_hits = {}, {}
    for _an in ((protocol_obj or {}).get("animals") or []):
        _g_res = resolve_customer_group_label(str(_an.get("group") or (protocol_obj.get("metadata") or {}).get("customer_group") or ""))
        _ab = _g_res["matched_stage"]["abbr"] if _g_res.get("matched_stage") else (stage_obj["abbr"] if stage_obj else "UNSET")
        _grp_totals[_ab] = _grp_totals.get(_ab, 0) + 1
        _vals = _an.get("values") or {}
        if _vals.get("GLU") is not None and float(_vals["GLU"]) < 2.3: _grp_syn_hits[(_ab, "Кетоз / ОЭБ")] = _grp_syn_hits.get((_ab, "Кетоз / ОЭБ"), 0) + 1
        if (_vals.get("LIPA") is not None and float(_vals["LIPA"]) > 8.0) or (_vals.get("AMYL") is not None and float(_vals["AMYL"]) > 60.0): _grp_syn_hits[(_ab, "Панкреопатия")] = _grp_syn_hits.get((_ab, "Панкреопатия"), 0) + 1
        if (_vals.get("AST_ALT_RATIO") is not None and float(_vals["AST_ALT_RATIO"]) > 2.0) or (_vals.get("BIL_D") is not None and float(_vals["BIL_D"]) > 2.5): _grp_syn_hits[(_ab, "Гепатодистрофия / холестаз")] = _grp_syn_hits.get((_ab, "Гепатодистрофия / холестаз"), 0) + 1
        if (_vals.get("CA_P_RATIO") is not None and float(_vals["CA_P_RATIO"]) < 1.3) or (_vals.get("CA") is not None and float(_vals["CA"]) < 2.1): _grp_syn_hits[(_ab, "Гипокальциемия / парез")] = _grp_syn_hits.get((_ab, "Гипокальциемия / парез"), 0) + 1
    _grp_cmp_rows, _disc_cnt, _unmatched_grps = [], 0, []
    for _tf in (expert_entities.get("group_table_findings") or []):
        _sab, _graw, _syn = _tf.get("stage_abbr", "UNSET"), _tf.get("group_raw", ""), _tf.get("syndrome", "")
        _ec, _ep = _tf.get("animals_count"), _tf.get("pct")
        _exp_str = f"{_ec} ({_ep}%)" if _ep is not None else str(_ec)
        if _sab == "UNSET" or _sab not in _grp_totals:
            if _sab == "UNSET" and _graw and _graw != "Не указана" and _graw not in _unmatched_grps:
                _unmatched_grps.append(_graw)
            _grp_cmp_rows.append({"Группа": f"{_graw} [{_sab}]", "Нарушение": _tf.get("indicator", _syn), "Эксперт": _exp_str, "Биоэксперт": "—", "Статус": "❓ Группа не сопоставлена (unmatched)"})
            continue
        _ptot = _grp_totals[_sab]
        _phit = _grp_syn_hits.get((_sab, _syn), 0)
        _ppct = round((_phit / max(1, _ptot)) * 100, 1)
        _plat_str = f"{_phit} из {_ptot} ({_ppct}%)"
        _cnt_ok = (_ec is not None and _ec == _phit)
        _pct_ok = (_ep is None or abs(float(_ep) - _ppct) <= 0.5)
        if _cnt_ok and _pct_ok:
            _st_lbl = "✅ Совпало по поголовью"
        else:
            _disc_cnt += 1
            _st_lbl = "⚠️ Расхождение по числу голов"
        _grp_cmp_rows.append({"Группа": f"{_graw} [{_sab}]", "Нарушение": _tf.get("indicator", _syn), "Эксперт": _exp_str, "Биоэксперт": _plat_str, "Статус": _st_lbl})
    return {"completeness_pct": comp, "group_count_comparison": _grp_cmp_rows, "group_count_discrepancy": _disc_cnt, "unmatched_expert_groups": _unmatched_grps, "reliability_pct": rel, "direct_contradiction": direct_contra, "draft_allowed": draft_ok, "needs_extra_review": extra_rev, "matched_both": both, "only_expert_review": review_items, "only_expert_raw": only_e, "only_platform_tagged": plat_extra}

def save_compared_expert_case(protocol_obj: Optional[Dict[str, Any]], expert_text: str, entities: Dict[str, Any], cmp_res: Dict[str, Any], stage_abbr: str, user_login: str) -> Dict[str, Any]:
    hashes = compute_triple_hashes(protocol_obj, expert_text)
    ver_info = classify_case_version_status(hashes)
    if ver_info["version_status"] == "exact_duplicate":
        log_c1_audit("expert_case_compared", {"action": "skipped_exact_duplicate", "user": user_login, **ver_info})
        return {"saved": False, **ver_info}
    cid = f"case_{uuid.uuid4().hex[:10]}"; now_i = datetime.now().isoformat()
    if DB_PATH.exists():
        cx = sqlite3.connect(DB_PATH, timeout=10)
        try:
            _ensure_conclusion_counts_table(cx)
            eh = hashes["expert_text_sha256"]
            if ver_info["version_status"] == "same_expert_conclusion":
                cx.execute("UPDATE expert_conclusion_counts SET confirmation_count = confirmation_count + 1, last_seen = ?, last_case_id = ? WHERE conclusion_hash = ?", (now_i, cid, eh))
                rc = cx.execute("SELECT confirmation_count FROM expert_conclusion_counts WHERE conclusion_hash=?", (eh,)).fetchone()
                ver_info["confirmation_count"] = int(rc[0]) if rc else 1
            else:
                v_of = ver_info.get("prev_conclusion_hash") if ver_info["version_status"] == "new_expert_version" else None
                cx.execute("INSERT OR REPLACE INTO expert_conclusion_counts (conclusion_hash, confirmation_count, version_of, first_seen, last_seen, last_case_id) VALUES (?,1,?,?,?,?)", (eh, v_of, now_i, now_i, cid))
                ver_info["confirmation_count"] = 1
            ver_info["chain_confirmation_total"] = get_chain_confirmation_total(cx, eh)
            cx.commit()
        finally: cx.close()
    rec = {"case_id": cid, "ts": now_i, "user": user_login, "stage_abbr": stage_abbr, "status": "draft_review", "hashes": hashes, "version_info": ver_info, "entities": {k: v for k, v in entities.items() if k != "raw_text_low"}, "comparison": cmp_res, "protocol_animals": (protocol_obj or {}).get("animals") or [], "expert_text": expert_text[:8000]}
    CASES_JSONL.parent.mkdir(parents=True, exist_ok=True)
    with open(CASES_JSONL, "a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    log_c1_audit("expert_case_compared", {"action": "saved", "case_id": cid, "user": user_login, "mode_auto_suggested": entities.get("mode_auto_suggested"), "mode_chosen": entities.get("extraction_mode"), "completeness_pct": cmp_res.get("completeness_pct"), "reliability_pct": cmp_res.get("reliability_pct"), "needs_extra_review": cmp_res.get("needs_extra_review"), **ver_info})
    return {"saved": True, "case_id": cid, **ver_info}

EXPORT_STATE_PATH = Path("knowledge_core/last_cases_export.json")

def export_cases_bundle_json(only_new: bool = True, mark_exported: bool = False) -> Tuple[str, int]:
    st_obj = json.loads(EXPORT_STATE_PATH.read_text(encoding="utf-8")) if EXPORT_STATE_PATH.exists() else {}
    since_ts = str(st_obj.get("last_exported_ts") or "") if only_new else ""
    all_c = [json.loads(l) for l in CASES_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()] if CASES_JSONL.exists() else []
    sel_c = [c for c in all_c if not since_ts or str(c.get("ts") or "") > since_ts]
    counts = []
    if DB_PATH.exists():
        cx = sqlite3.connect(DB_PATH, timeout=10)
        try:
            _ensure_conclusion_counts_table(cx)
            counts = [dict(zip(["conclusion_hash", "confirmation_count", "version_of", "first_seen", "last_seen", "last_case_id"], r)) for r in cx.execute("SELECT * FROM expert_conclusion_counts").fetchall()]
        finally: cx.close()
    now_iso = datetime.now().isoformat()
    if mark_exported and sel_c:
        EXPORT_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        EXPORT_STATE_PATH.write_text(json.dumps({"last_exported_ts": now_iso, "last_count": len(sel_c)}, ensure_ascii=False, indent=2), encoding="utf-8")
    payload = {"bundle_type": "bioexpert_cases_sync_v2", "export_id": f"exp_{uuid.uuid4().hex[:10]}", "exported_at": now_iso, "export_since": since_ts or None, "cases": sel_c, "counters": counts}
    return json.dumps(payload, ensure_ascii=False, indent=2), len(sel_c)

def merge_cloud_cases_bundle(bundle_raw: str, user_login: str = "master_admin") -> Dict[str, int]:
    data = json.loads(bundle_raw)
    incoming = data.get("cases") or []
    existing = [json.loads(l) for l in CASES_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()] if CASES_JSONL.exists() else []
    by_pair = {((c.get("hashes") or {}).get("pair_sha256"), (c.get("hashes") or {}).get("expert_text_sha256")): c for c in existing}
    by_proto = {(c.get("hashes") or {}).get("protocol_sha256"): c for c in existing}
    added_new, added_ver, skipped = 0, 0, 0
    CASES_JSONL.parent.mkdir(parents=True, exist_ok=True)
    with open(CASES_JSONL, "a", encoding="utf-8") as f:
        for c in incoming:
            ch = c.get("hashes") or {}
            ph, eh, prh = ch.get("pair_sha256"), ch.get("expert_text_sha256"), ch.get("protocol_sha256")
            if (ph, eh) in by_pair:
                skipped += 1; continue
            if prh and prh in by_proto:
                prev = by_proto[prh]
                vi = c.setdefault("version_info", {})
                vi["version_status"] = "new_expert_version"
                vi["version_of"] = prev.get("case_id")
                vi["prev_conclusion_hash"] = (prev.get("hashes") or {}).get("expert_text_sha256")
                added_ver += 1
            else:
                added_new += 1
            by_pair[(ph, eh)] = c
            if prh: by_proto[prh] = c
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    if DB_PATH.exists() and (data.get("counters") or data.get("conclusion_counts")):
        cx = sqlite3.connect(DB_PATH, timeout=10)
        try:
            _ensure_conclusion_counts_table(cx)
            for cc in (data.get("counters") or data.get("conclusion_counts") or []):
                eh = cc.get("conclusion_hash")
                if not eh: continue
                row = cx.execute("SELECT confirmation_count FROM expert_conclusion_counts WHERE conclusion_hash=?", (eh,)).fetchone()
                if row:
                    cx.execute("UPDATE expert_conclusion_counts SET confirmation_count = MAX(confirmation_count, ?), last_seen = ? WHERE conclusion_hash = ?", (int(cc.get("confirmation_count", 1)), cc.get("last_seen", datetime.now().isoformat()), eh))
                else:
                    cx.execute("INSERT INTO expert_conclusion_counts (conclusion_hash, confirmation_count, version_of, first_seen, last_seen, last_case_id) VALUES (?,?,?,?,?,?)", (eh, int(cc.get("confirmation_count", 1)), cc.get("version_of"), cc.get("first_seen", datetime.now().isoformat()), cc.get("last_seen", datetime.now().isoformat()), cc.get("last_case_id")))
            cx.commit()
        finally: cx.close()
    log_c1_audit("cloud_cases_bundle_merged", {"user": user_login, "added_new": added_new, "added_versions": added_ver, "skipped_duplicates": skipped})
    return {"added_new": added_new, "added_versions": added_ver, "skipped": skipped}


def _extract_doc_tokens(name: str, text_preview: str = "") -> Dict[str, Any]:
    stem = re.sub(r"\.[a-z0-9]{2,5}$", "", str(name or "").lower()).strip()
    norm_stem = re.sub(r"[^a-zа-яё0-9]+", "_", stem).strip("_")
    nums = set(re.findall(r"\b\d{2,8}\b", f"{stem} {text_preview[:800]}"))
    words = {w for w in re.findall(r"[a-zа-яё]{4,}", f"{stem} {text_preview[:800]}".lower()) if w not in ("протокол", "заключение", "эксперт", "анализ", "кровь", "биохимия", "protocol", "expert", "report")}
    return {"stem": norm_stem, "nums": nums, "words": words}

def match_protocol_expert_batch(proto_items: List[Dict[str, Any]], expert_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Сопоставление пар строго по имени/ID и содержимому (без слепого угадывания по порядку)."""
    e_meta = [(_extract_doc_tokens(e["name"], e.get("text", "")), e) for e in expert_items]
    pairs = []
    for idx_p, pr in enumerate(proto_items):
        pt = _extract_doc_tokens(pr["name"], pr.get("preview", ""))
        best_idx, best_score, reason = None, 0, ""
        for idx_e, (et, ex) in enumerate(e_meta):
            sc, r_parts = 0, []
            if pt["stem"] and et["stem"] and (pt["stem"] in et["stem"] or et["stem"] in pt["stem"]):
                sc += 10; r_parts.append("имя файла")
            common_nums = pt["nums"] & et["nums"]
            if common_nums:
                sc += 6 * len(common_nums); r_parts.append(f"№/дата {', '.join(sorted(common_nums)[:2])}")
            common_w = pt["words"] & et["words"]
            if common_w:
                sc += 2 * len(common_w); r_parts.append(f"общие маркеры ({len(common_w)})")
            if sc > best_score:
                best_score, best_idx, reason = sc, idx_e, ", ".join(r_parts)
        is_matched = (best_idx is not None and best_score >= 6)
        pairs.append({
            "proto_idx": idx_p,
            "proto_name": pr["name"],
            "expert_idx": best_idx if is_matched else None,
            "status": "auto_matched" if is_matched else "needs_manual_link",
            "match_reason": reason if is_matched else "Не найдено однозначного ID/имени — выберите вручную",
        })
    return pairs

def compute_interpretation_depth_report(expert_entities: Dict[str, Any], cmp_res: Dict[str, Any], eval_matches: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Отчёт глубины интерпретации по единому словарю: Эксперт vs Платформа."""
    exp_syndromes = sorted(set(expert_entities.get("violations") or []))
    exp_links = list(expert_entities.get("causes") or []) + list(expert_entities.get("causal_links") or [])
    plat_core = [m["title_ru"] for m in eval_matches if m.get("eval_state") == "core_matched"]
    plat_early = [m["title_ru"] for m in eval_matches if m.get("eval_state") == "core_partial_support"]
    plat_alts = sorted({a.get("title_ru", "") for m in eval_matches for a in (m.get("alternatives") or []) if a.get("title_ru")})
    missed_by_platform = list(cmp_res.get("only_expert_raw") or [])
    return {
        "expert_syndromes_cnt": len(exp_syndromes),
        "expert_causal_links_cnt": len(exp_links),
        "platform_core_cnt": len(plat_core),
        "platform_early_predictors_cnt": len(plat_early),
        "platform_alternatives_cnt": len(plat_alts),
        "missed_by_platform_entities": missed_by_platform,
        "missed_by_platform_details": list(cmp_res.get("only_expert_review") or []),
        "platform_early_list": plat_early,
        "platform_alts_list": plat_alts,
    }

def verify_and_stage_novel_patterns(only_expert_raw: List[str], stage_obj: Optional[Dict[str, Any]], user_login: str = "vet_specialist", db_path: str = "knowledge_core/kb.sqlite") -> List[Dict[str, Any]]:
    """Поиск подтверждения в БД (cards/metrics) перед созданием draft-гипотезы (0 токенов API)."""
    from kb_engine.hypothesis_validator import save_extracted_hypotheses_to_kb
    if not only_expert_raw or not Path(db_path).exists():
        return []
    cx = sqlite3.connect(db_path, timeout=10)
    results = []
    ctx = (stage_obj or {}).get("condition_context") or "general"
    for syn in only_expert_raw:
        kws = SYNDROMES.get(syn) or [w.lower() for w in re.findall(r"[a-z\u0430-\u044f\u0451]{4,}", syn.lower()) if w.lower() not in ("синдром", "нарушение", "нарушения", "патология", "дефицит", "избыток", "болезнь", "риск", "syndrome", "disorder")]
        like_clauses = " OR ".join("LOWER(fact_summary) LIKE ?" for _ in kws[:4])
        params = [f"%{k}%" for k in kws[:4]]
        rows = cx.execute(f"SELECT mf_id, source_tier, fact_summary FROM cards WHERE species_shard IN ('cattle','general') AND ({like_clauses}) ORDER BY source_tier ASC LIMIT 6", params).fetchall() if params else []
        if not rows:
            results.append({"syndrome": syn, "status": "needs_expert_source", "mf_ids": [], "tier_summary": "нет подтверждений в БД", "note": "Подтверждение в верифицированной базе (10 451 карт.) не найдено: draft не создан, кейс сохранён со статусом needs_expert_source."})
            continue
        mf_ids = [r[0] for r in rows]
        tiers = sorted({str(r[1] or "tier_2") for r in rows})
        code_slug = "hyp_case_" + re.sub(r"[^a-z0-9]+", "_", syn.lower().encode("ascii", "ignore").decode() or f"pat_{abs(hash(syn))%10000}").strip("_")
        # Определяем первичный маркер из словаря SYNDROMES
        m_guess = "bhb" if "кетоз" in syn.lower() else ("ast" if "гепат" in syn.lower() else ("ca" if "кальц" in syn.lower() else ("p" if "фосф" in syn.lower() else ("mg" if "магн" in syn.lower() else ("igg" if "igg" in syn.lower() else "tp")))))
        g_guess = "energy_markers" if m_guess == "bhb" else ("hepatic_markers" if m_guess == "ast" else ("mineral_markers" if m_guess in ("ca", "p", "mg") else ("immunity_markers" if m_guess == "igg" else "protein_markers")))
        cand = [{
            "code": code_slug,
            "title_json": {"ru": f"{syn} (паттерн из практики эксперта, подтверждён по {', '.join(mf_ids[:3])})", "en": f"Expert clinical pattern: {syn}"},
            "species_shard": "cattle",
            "age_group": "calf" if ctx == "calf_colostrum_period" else "adult",
            "condition_context": ctx,
            "core_signs_json": [{"metric": m_guess, "direction": "down" if m_guess in ("ca", "p", "mg", "igg", "tp") else "up", "degree": "moderate", "mandatory_group": g_guess, "context_adjust": None}],
            "supporting_json": [],
            "refuting_json": [{"metric": m_guess, "condition": "normal", "penalty": 0.3}],
            "missing_hints_json": [{"metric": m_guess, "why": f"Уточнить референсный порог и динамику показателя по источникам {', '.join(mf_ids[:2])}"}],
            "signals_out_json": [{"target_module": "biochemistry_cattle", "signal_code": "sig_energy_deficit_group" if g_guess == "energy_markers" else "sig_hepatic_stress_group", "severity": "moderate"}],
            "source_mf_ids_json": mf_ids,
        }]
        added, rejected = save_extracted_hypotheses_to_kb(cand, ruleset_version="v2.0")
        results.append({
            "syndrome": syn,
            "status": "draft_created" if added > 0 else "validation_note",
            "mf_ids": mf_ids,
            "tier_summary": ", ".join(tiers),
            "note": f"Достоверность: подтверждено {len(mf_ids)} карточками БД ({', '.join(mf_ids[:4])}, уровень {', '.join(tiers)}). Ценность: расширяет покрытие контекста `{ctx}`. Статус: {'создан draft и отправлен в Реестр гипотез на ревью' if added > 0 else 'уже присутствует в базе или требует ручного уточнения'}.",
        })
    cx.close()
    return results
