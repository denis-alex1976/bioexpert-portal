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
    "MG": (0.2, 3.5), "CAROTENE": (0.02, 3.0), "IGG": (0.5, 80.0),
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

def audit_protocol_with_confidence(protocol_obj: Dict[str, Any], source_kind: str) -> Dict[str, Any]:
    fallback_base = {"excel": 1.0, "pdf_text": 0.92, "ocr_scan": 0.78}.get(source_kind, 0.85)
    thresh = {"excel": 0.95, "pdf_text": 0.95, "ocr_scan": 0.80}.get(source_kind, 0.85)
    doubtful_cells: List[Dict[str, Any]] = []
    dist = {"ge_095": 0, "btw_080_095": 0, "lt_080": 0}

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
