import json, re, sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import streamlit as st
from kb_engine.multiformat_loader import load_document_pages
from kb_engine.lifecycle_stages import resolve_customer_group_label, load_cattle_stages, format_dual_group_badge

DB_PATH = Path("knowledge_core/kb.sqlite")
ALIAS_DRAFTS_PATH = Path("knowledge_core/stage_alias_drafts.json")

PLAUSIBLE_BOUNDS: Dict[str, Tuple[float, float]] = {
    "GLU": (0.5, 15.0), "BHB": (0.02, 12.0), "NEFA": (0.01, 4.0), "UREA": (0.5, 35.0),
    "TP": (20.0, 130.0), "ALB": (10.0, 70.0), "GLOB": (10.0, 90.0), "AST": (10.0, 1500.0),
    "GGT": (2.0, 800.0), "BIL_T": (0.2, 150.0), "CA": (0.8, 5.5), "P": (0.4, 5.0),
    "MG": (0.2, 3.5), "CAROTENE": (0.02, 3.0), "IGG": (0.5, 80.0), "ALT": (1.0, 300.0), "AST_ALT_RATIO": (0.3, 15.0), "BIL_D": (0.01, 40.0), "AMYL": (5.0, 500.0), "LIPA": (1.0, 200.0), "CHOL": (0.3, 15.0), "TRIG": (0.01, 5.0), "CREA": (15.0, 600.0), "NA": (100.0, 180.0), "K": (2.0, 9.0), "CA_ION": (0.5, 2.5), "CL": (60.0, 140.0), "CA_P_RATIO": (0.3, 6.0), "FE": (1.0, 80.0), "AG_RATIO": (0.2, 4.0),
}

ALIAS_TO_CODE: Dict[str, str] = {
    "глюкоза": "GLU", "glu": "GLU", "бгмк": "BHB", "bhb": "BHB", "бутират": "BHB",
    "нэжк": "NEFA", "nefa": "NEFA", "мочевина": "UREA", "urea": "UREA",
    "общий белок": "TP", "белок общий": "TP", "tp": "TP", "альбумин": "ALB", "alb": "ALB",
    "глобулин": "GLOB", "glob": "GLOB", "аст": "AST", "ast": "AST",
    "ггт": "GGT", "ggt": "GGT", "билирубин": "BIL_T", "bil": "BIL_T",
    "кальций": "CA", "ca": "CA", "фосфор": "P", "p": "P", "магний": "MG", "mg": "MG",
    "каротин": "CAROTENE", "igg": "IGG", "иммуноглобулин": "IGG",
}


CUSTOM_ALIASES_PATH = Path("knowledge_core/biochem_custom_aliases.json")

def _load_custom_aliases() -> Dict[str, str]:
    if not CUSTOM_ALIASES_PATH.exists(): return {}
    try:
        return {str(k).strip().lower(): str(v).strip().upper() for k, v in json.loads(CUSTOM_ALIASES_PATH.read_text(encoding="utf-8")).items() if str(k).strip() and str(v).strip()}
    except Exception:
        return {}

ALIAS_TO_CODE.update(_load_custom_aliases())
from kb_engine.custom_analytes_manager import load_custom_analytes as _load_ca
for _ca_code, _ca_item in _load_ca(only_active=True).items():
    PLAUSIBLE_BOUNDS[_ca_code] = (float(_ca_item.get("plausible_min", 0.0)), float(_ca_item.get("plausible_max", 10000.0)))
    for _al in (_ca_item.get("aliases") or []):
        ALIAS_TO_CODE[str(_al).lower()] = _ca_code


def record_biochem_alias_draft(raw_code: str, unit_hint: str = "", sample_file: str = "", db_path: str = "knowledge_core/kb.sqlite") -> None:
    rc = str(raw_code or "").strip()
    if not rc or len(rc) < 2 or rc.lower() in ALIAS_TO_CODE: return
    cx = sqlite3.connect(db_path, timeout=10)
    cx.execute("CREATE TABLE IF NOT EXISTS biochem_alias_drafts (raw_code TEXT PRIMARY KEY, suggested_canon TEXT, unit_hint TEXT, occurrences INTEGER NOT NULL DEFAULT 1, sample_file TEXT, status TEXT NOT NULL DEFAULT 'pending', updated_at TEXT)")
    now_i = datetime.now().isoformat()
    row = cx.execute("SELECT occurrences FROM biochem_alias_drafts WHERE LOWER(raw_code)=LOWER(?)", (rc,)).fetchone()
    if row:
        cx.execute("UPDATE biochem_alias_drafts SET occurrences=?, sample_file=?, updated_at=? WHERE LOWER(raw_code)=LOWER(?)", (int(row[0]) + 1, sample_file[:80], now_i, rc))
    else:
        cx.execute("INSERT INTO biochem_alias_drafts VALUES (?,'',?,1,?,'pending',?)", (rc, unit_hint[:30], sample_file[:80], now_i))
    cx.commit(); cx.close()

def review_biochem_alias_drafts_batch(decisions: List[Dict[str, str]], db_path: str = "knowledge_core/kb.sqlite") -> Dict[str, int]:
    if not decisions: return {"approved": 0, "rejected": 0}
    cx = sqlite3.connect(db_path, timeout=10)
    now_i = datetime.now().isoformat()
    cur_map = _load_custom_aliases()
    app_c, rej_c = 0, 0
    for d in decisions:
        rc, act, tgt = str(d.get("raw_code") or "").strip(), d.get("action"), str(d.get("target_canon") or "").strip().upper()
        if not rc: continue
        if act == "reject":
            cx.execute("UPDATE biochem_alias_drafts SET status='rejected', updated_at=? WHERE raw_code=?", (now_i, rc))
            rej_c += 1
        elif act == "approve" and tgt:
            cur_map[rc.lower()] = tgt
            ALIAS_TO_CODE[rc.lower()] = tgt
            cx.execute("UPDATE biochem_alias_drafts SET suggested_canon=?, status='approved', updated_at=? WHERE raw_code=?", (tgt, now_i, rc))
            app_c += 1
    if app_c > 0:
        CUSTOM_ALIASES_PATH.parent.mkdir(parents=True, exist_ok=True)
        CUSTOM_ALIASES_PATH.write_text(json.dumps(cur_map, ensure_ascii=False, indent=2), encoding="utf-8")
    cx.commit(); cx.close()
    return {"approved": app_c, "rejected": rej_c}

def audit_protocol_with_confidence(protocol_obj: Dict[str, Any], source_kind: str) -> Dict[str, Any]:
    fallback_base = {"excel": 1.0, "pdf_text": 0.92, "ocr_scan": 0.78}.get(source_kind, 0.85)
    thresh = {"excel": 0.95, "pdf_text": 0.95, "ocr_scan": 0.80}.get(source_kind, 0.85)
    doubtful_cells: List[Dict[str, Any]] = []
    dist = {"ge_095": 0, "btw_080_095": 0, "lt_080": 0}

    for unk in (protocol_obj.get("unknown_analytes") or []):
        if isinstance(unk, dict): record_biochem_alias_draft(unk.get("raw_code", ""), unk.get("unit", ""), protocol_obj.get("file_name", ""))
        elif isinstance(unk, str): record_biochem_alias_draft(unk, "", protocol_obj.get("file_name", ""))
    for idx_a, an in enumerate(protocol_obj.get("animals") or []):
        meta = an.setdefault("meta", {})
        vals = an.get("values") or {}
        for code, val in vals.items():
            cm = meta.setdefault(code, {})
            raw_c = cm.get("parser_confidence") if cm.get("parser_confidence") is not None else cm.get("confidence")
            p_conf = float(raw_c) if raw_c is not None else fallback_base
            unit_ok = bool(cm.get("unit_ok", True))
            reason = str(cm.get("reason") or "")
            lo_p, hi_p = PLAUSIBLE_BOUNDS.get(code, (None, None))
            if lo_p is not None and hi_p is not None and (float(val) < lo_p or float(val) > hi_p):
                p_conf = min(p_conf, 0.65)
                reason = f"Значение {val} выходит за правдоподобные пределы ({lo_p}–{hi_p}), возможен сдвиг разряда или единицы"
            if not unit_ok:
                p_conf = min(p_conf, 0.70)
                reason = reason or "Требуется проверка единицы измерения"
            if p_conf < thresh and not reason:
                reason = f"Техническая уверенность парсера ({int(p_conf*100)}%) ниже порога ({int(thresh*100)}%)"

            p_conf = round(p_conf, 2)
            v_user = bool(cm.get("verified_by_user", False))
            eff_conf = 1.0 if v_user else p_conf
            cm["parser_confidence"] = p_conf
            cm["verified_by_user"] = v_user
            cm["effective_confidence"] = eff_conf
            cm["unit_ok"] = unit_ok

            if p_conf >= 0.95: dist["ge_095"] += 1
            elif p_conf >= 0.80: dist["btw_080_095"] += 1
            else: dist["lt_080"] += 1

            if eff_conf < thresh:
                doubtful_cells.append({"cell_id": f"cell_{idx_a}_{code}", "animal_idx": idx_a, "animal_id": an.get("animal_id", f"Проба №{idx_a+1}"), "code": code, "value": float(val), "parser_confidence": p_conf, "raw_line": cm.get("raw_line", f"{code}: {val}"), "reason": reason, "resolved": False})

    raw_grp = str((protocol_obj.get("metadata") or {}).get("customer_group") or (protocol_obj.get("animals") or [{}])[0].get("group") or "")
    grp_res = resolve_customer_group_label(raw_grp)
    protocol_obj["verification"] = {"source_kind": source_kind, "threshold": thresh, "distribution": dist, "doubtful_cells": doubtful_cells, "group_resolution": grp_res}
    return protocol_obj

def parse_pdf_or_image_protocol(file_name: str, data_bytes: bytes, fallback_group: str = "") -> Dict[str, Any]:
    pages = load_document_pages(file_name, data_bytes)
    is_ocr = any(p.get("layer") == "ocr" for p in pages)
    src_kind = "ocr_scan" if is_ocr else "pdf_text"
    animals_map: Dict[str, Dict[str, Any]] = {}
    cur_id = "Проба №1"
    for pg in pages:
        pg_conf = pg.get("confidence")
        for line in str(pg.get("text") or "").splitlines():
            ln = line.strip()
            if not ln: continue
            m_id = re.search(r'(?:проба|животное|инв\.?\s*№?|№)\s*([A-Za-zА-Яа-я0-9\-]+)', ln, re.I)
            if m_id and len(ln) < 45: cur_id = f"Проба №{m_id.group(1)}"
            low_ln = ln.lower()
            for alias, code in ALIAS_TO_CODE.items():
                if re.search(rf'(?<![a-zа-яё]){re.escape(alias)}(?![a-zа-яё])', low_ln):
                    m_num = re.search(r'(\d+(?:[.,]\d+)?)', ln[low_ln.find(alias):])
                    if m_num:
                        val = float(m_num.group(1).replace(",", "."))
                        unit_ok = not ("мг/дл" in low_ln or "mg/dl" in low_ln)
                        an = animals_map.setdefault(cur_id, {"animal_id": cur_id, "group": fallback_group, "values": {}, "meta": {}})
                        an["values"][code] = val
                        ce: Dict[str, Any] = {"unit_ok": unit_ok, "raw_line": ln[:120], "reason": ("Обнаружена единица мг/дл (требуется ммоль/л)" if not unit_ok else "")}
                        if pg_conf is not None: ce["parser_confidence"] = float(pg_conf)
                        an["meta"][code] = ce
    return audit_protocol_with_confidence({"metadata": {"protocol_id": Path(file_name).stem, "customer_group": fallback_group, "source_file": file_name}, "animals": list(animals_map.values())}, src_kind)

def render_protocol_verification_ui(protocol_obj: Dict[str, Any], u_login: str = "vet_specialist") -> Tuple[bool, int, Optional[Dict[str, Any]]]:
    import streamlit as st
    from kb_engine.lifecycle_stages import load_cattle_stages, resolve_customer_group_label, format_dual_group_badge, record_stage_alias_draft
    ver = protocol_obj.get("verification") or {}
    grp_res = ver.get("group_resolution") or {}
    doubtful = ver.get("doubtful_cells") or []
    stages = load_cattle_stages()
    resolved_stg = grp_res.get("matched_stage")
    raw_grp = str(grp_res.get("customer_raw") or (protocol_obj.get("metadata") or {}).get("customer_group") or "").strip()

    st.markdown(format_dual_group_badge(raw_grp, resolved_stg))
    if not resolved_stg and stages:
        s_opts = ["— Автоопределение по каждому животному протокола —"] + [f"{s['title']} [{s['abbr']}]" for s in stages]
        pick = st.selectbox("Общая стадия цикла КРС (если в протоколе одна группа):", s_opts, index=0, key="bio_ver_stg_pick")
        if pick != s_opts[0]:
            resolved_stg = next((s for s in stages if f"{s['title']} [{s['abbr']}]" == pick), None)
            if resolved_stg and raw_grp:
                record_stage_alias_draft(raw_grp, resolved_stg, u_login)

    unconf_cnt = 0
    if doubtful:
        with st.expander(f"⚠️ Проверка сомнительных ячеек протокола ({len(doubtful)} шт.)", expanded=False):
            for idx_d, dc in enumerate(doubtful[:25]):
                c_ok = st.checkbox(f"{dc.get('animal_id')} — {dc.get('code')}: {dc.get('value')} ({dc.get('reason')})", value=False, key=f"bio_dc_{idx_d}_{dc.get('cell_id')}")
                if not c_ok:
                    unconf_cnt += 1
    return True, unconf_cnt, resolved_stg

def render_anonymized_manual_or_api_form(stage_obj: Optional[Dict[str, Any]], analyte_names: Dict[str, str]) -> Optional[Dict[str, Any]]:
    import streamlit as st
    from kb_engine.lifecycle_stages import load_cattle_stages
    stages = load_cattle_stages()
    st_opts = [f"{s['title']} [{s['abbr']}]" for s in stages]
    def_idx = next((i for i, s in enumerate(stages) if stage_obj and s["abbr"] == stage_obj.get("abbr")), 0)
    c1, c2 = st.columns([1.2, 1.8])
    anim_id = c1.text_input("Инв. № животного (обезличено):", value="AN-001", key="bio_man_aid")
    grp_pick = c2.selectbox("Технологическая группа КРС:", st_opts, index=def_idx, key="bio_man_grp") if st_opts else ""
    sel_codes = st.multiselect("Показатели для ввода:", list(analyte_names.keys()), default=[k for k in ("GLU", "BHB", "NEFA", "CA", "P", "AST", "TP") if k in analyte_names], format_func=lambda c: f"{analyte_names.get(c, c)} ({c})", key="bio_man_codes")
    vals = {}
    cols = st.columns(3)
    for idx_c, code in enumerate(sel_codes):
        v = cols[idx_c % 3].number_input(f"{analyte_names.get(code, code)} ({code})", min_value=0.0, value=0.0, step=0.01, key=f"bio_man_v_{code}")
        if v > 0: vals[code] = float(v)
    if not vals: return None
    raw_p = {"metadata": {"customer_group": grp_pick}, "animals": [{"animal_id": anim_id.strip() or "AN-001", "group": grp_pick, "values": vals}]}
    return audit_protocol_with_confidence(raw_p, "manual")

def _log_c3_audit(event: str, details: Dict[str, Any], db_path: str = "knowledge_core/kb.sqlite") -> None:
    try:
        cx = sqlite3.connect(db_path, timeout=5)
        cx.execute("INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?, ?, 'v2.0', ?)", (datetime.now().isoformat(), str(event or "c3_audit"), json.dumps(details or {}, ensure_ascii=False)))
        cx.commit(); cx.close()
    except Exception:
        pass
