import csv, json, re, unicodedata
from pathlib import Path
from typing import Any, Dict, List
from kb_engine.biochem_protocol_loader import ALIAS_TO_CODE

TPL_DIR = Path("knowledge_core/protocol_templates")

def list_protocol_templates() -> List[Dict[str, Any]]:
    TPL_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for p in sorted(TPL_DIR.glob("*.json")):
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(obj, dict) and obj.get("template_id"): out.append(obj)
        except Exception: pass
    return out

def save_protocol_template(raw_json: str) -> Dict[str, Any]:
    obj = json.loads(raw_json)
    tid = re.sub(r"[^a-zA-Z0-9_-]", "_", str(obj.get("template_id") or "custom_tpl")).strip("_")
    if not tid: raise ValueError("Missing template_id")
    obj["template_id"] = tid
    TPL_DIR.mkdir(parents=True, exist_ok=True)
    (TPL_DIR / f"{tid}.json").write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return obj

ANALYZER_MAP = {
    "p ii": "P", "p": "P", "po4": "P", "phos": "P",
    "mg ii": "MG", "mg": "MG",
    "ca": "CA", "cai": "CA_ION",
    "glu-g": "GLU", "glu": "GLU",
    "d-bil-v": "BIL_D", "dbil": "BIL_D", "bild": "BIL_D",
    "t-bil-v": "BIL_T", "tbil": "BIL_T", "bil": "BIL_T",
    "ast": "AST", "got": "AST", "ast(got)": "AST",
    "alt": "ALT", "gpt": "ALT", "alt(gpt)": "ALT",
    "g-gt": "GGT", "ggt": "GGT", "γ-gt": "GGT",
    "tp ii": "TP", "tp": "TP", "ge": "TP",
    "a-amy": "AMYL", "amy": "AMYL", "amyl": "AMYL", "α-amy": "AMYL",
    "tg": "TRIG", "trig": "TRIG", "tri": "TRIG",
    "tc": "CHOL", "chol": "CHOL",
    "crea-s": "CREA", "crea": "CREA", "krea": "CREA",
    "urea": "UREA", "hst": "UREA",
    "fe": "FE",
    "alb ii": "ALB", "alb": "ALB",
    "ca/p": "CA_P_RATIO", "capo4p": "CA_P_RATIO",
    "ast/alt": "AST_ALT_RATIO", "kori": "AST_ALT_RATIO",
    "glo ii": "GLOB", "glo": "GLOB",
    "a/g ii": "AG_RATIO", "albgq": "AG_RATIO",
}

def _norm_test_code(raw_s: str) -> str:
    s = unicodedata.normalize('NFKC', str(raw_s or '')).strip().lower()
    return ANALYZER_MAP.get(s) or ALIAS_TO_CODE.get(s) or ''

def parse_analyzer_csv(file_bytes: bytes, default_group: str = "") -> Dict[str, Any]:
    txt = ""
    if file_bytes.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in file_bytes[:64]:
        txt = file_bytes.decode("utf-16", errors="replace")
    else:
        for enc in ("utf-8-sig", "cp1251", "utf-8"):
            try: txt = file_bytes.decode(enc); break
            except Exception: continue
    lines = [l for l in txt.splitlines() if l.strip()]
    if not lines: return {"animals": [], "flagged_cells": [], "unknown_codes": []}
    k_an = ("химанализ", "item", "тест", "анализ")
    k_val = ("резул", "result", "знач")
    hdr_idx = next((i for i, l in enumerate(lines[:15]) if any(k in l.lower() for k in k_an + k_val)), 0)
    delim = "\t" if lines[hdr_idx].count("\t") >= 2 else (";" if lines[hdr_idx].count(";") >= 2 else ",")
    rows = list(csv.reader(lines[hdr_idx:], delimiter=delim))
    hdr = [c.strip().lower() for c in rows[0]]
    id_col = next((i for i, h in enumerate(hdr) if any(k in h for k in ("ид пробы", "sample", "проб"))), 1 if len(hdr) > 1 else 0)
    bc_col = next((i for i, h in enumerate(hdr) if any(k in h for k in ("штрих", "бар", "code"))), 2 if len(hdr) > 2 else id_col)
    an_col = next((i for i, h in enumerate(hdr) if any(k in h for k in k_an)), -1)
    val_col = next((i for i, h in enumerate(hdr) if any(k in h for k in k_val)), -1)
    flg_col = next((i for i, h in enumerate(hdr) if any(k in h for k in ("флаг", "flag"))), -1)
    animals_map, flagged, unk = {}, [], set()
    if an_col >= 0 and val_col >= 0:
        for r in rows[1:]:
            if len(r) <= max(an_col, val_col): continue
            sid = str(r[id_col] if id_col < len(r) else "").strip() or "1"
            bc = str(r[bc_col] if bc_col < len(r) else "").strip()
            raw_test, raw_val = str(r[an_col]).strip(), str(r[val_col]).strip().replace(",", ".")
            flg = str(r[flg_col]).strip() if (0 <= flg_col < len(r)) else ""
            if not raw_test or not raw_val: continue
            an_rec = animals_map.setdefault(sid, {"sample_no": sid, "animal_id": sid, "barcode": bc, "group": default_group, "values": {}, "text_overrides": {}, "cai_is_calc": False})
            canon = _norm_test_code(raw_test)
            if not canon: unk.add(raw_test); continue
            try: v_num = float(raw_val)
            except Exception: continue
            an_rec["values"][canon] = v_num
            if v_num < 0 or "<" in flg: flagged.append({"sample_no": sid, "barcode": bc, "raw_test": raw_test, "canon": canon, "value": v_num, "flag": flg})
    return {"animals": [a for a in animals_map.values() if a["values"]], "flagged_cells": flagged, "unknown_codes": sorted(unk), "debug_hdr": hdr[:15]}

def compute_derived_and_hybrid_cai(animals: List[Dict[str, Any]]) -> None:
    for a in animals:
        v = a.setdefault("values", {})
        if v.get("AST") is not None and v.get("ALT") and float(v["ALT"]) > 0: v["AST_ALT_RATIO"] = round(float(v["AST"]) / float(v["ALT"]), 1)
        if v.get("CA") is not None and v.get("P") and float(v["P"]) > 0: v["CA_P_RATIO"] = round(float(v["CA"]) / float(v["P"]), 2)
        if v.get("TP") is not None and v.get("ALB") is not None: v["GLOB"] = round(max(0.0, float(v["TP"]) - float(v["ALB"])), 1)
        if v.get("ALB") is not None and v.get("GLOB") and float(v["GLOB"]) > 0: v["AG_RATIO"] = round(float(v["ALB"]) / float(v["GLOB"]), 2)
        if v.get("CHOL") is not None and v.get("HDL") and float(v["HDL"]) > 0: v["ATHERO_INDEX"] = round((float(v["CHOL"]) - float(v["HDL"])) / float(v["HDL"]), 2)
        if v.get("BIL_T") is not None and v.get("BIL_D") is not None: v["BIL_I"] = round(max(0.0, float(v["BIL_T"]) - float(v["BIL_D"])), 2)
        if v.get("UREA") is not None and v.get("CREA") and float(v["CREA"]) > 0: v["UREA_CREA_RATIO"] = round((float(v["UREA"]) * 1000.0) / float(v["CREA"]), 1)
        if v.get("CA_ION") is None and v.get("CA") is not None:
            alb_v = float(v["ALB"]) if v.get("ALB") is not None else 34.0
            v["CA_ION"] = round(max(0.1, float(v["CA"]) * 0.48 - 0.005 * (alb_v - 34.0)), 2)
            a["cai_is_calc"] = True

def build_protocol_excel_bytes(animals: List[Dict[str, Any]], meta: Dict[str, str], tpl_spec: Dict[str, Any], group_refs_map: Dict[str, Dict[str, tuple]]) -> bytes:
    import io, math
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.worksheet.pagebreak import Break
    wb = Workbook(); ws = wb.active; ws.title = "Protocol"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4; ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0; ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = 0.35; ws.page_margins.right = 0.35; ws.page_margins.top = 0.4; ws.page_margins.bottom = 0.4
    step = int(tpl_spec.get("page_step_rows") or 63); per_pg = int(tpl_spec.get("animals_per_page") or 15)
    tot_pg = max(1, math.ceil(max(1, len(animals)) / per_pg))
    thin = Side(style="thin", color="000000"); b_thin = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_g5 = PatternFill("solid", fgColor="F2F2F2"); fill_g15 = PatternFill("solid", fgColor="D9D9D9")
    f_hdr = Font(name="Times New Roman", size=14, bold=True); f_lbl = Font(name="Times New Roman", size=10, bold=True)
    f_val = Font(name="Times New Roman", size=11, bold=False); f_low = Font(name="Times New Roman", size=11, bold=True, color="0000FF")
    f_high = Font(name="Times New Roman", size=11, bold=True, color="C00000"); f_note = Font(name="Times New Roman", size=8, italic=True)
    act_str = f"{meta.get('act_no', '')} от {meta.get('act_date', '')}".strip() if meta.get("act_date") else meta.get("act_no", "")
    for pg in range(tot_pg):
        off = pg * step; chunk = animals[pg * per_pg : (pg + 1) * per_pg]
        ws.merge_cells(start_row=2+off, start_column=11, end_row=2+off, end_column=21); ws.cell(2+off, 11, "РЕЗУЛЬТАТЫ ИССЛЕДОВАНИЙ БИОХИМИИ КРОВИ").font = f_hdr
        ws.merge_cells(start_row=3+off, start_column=11, end_row=3+off, end_column=21); ws.cell(3+off, 11, str(tpl_spec.get("species_title") or "КРУПНОГО РОГАТОГО СКОТА").upper()).font = f_hdr
        reqs = [(f"{meta.get('party_role') or 'Заказчик'}:", meta.get("customer", "")), (f"{meta.get('app_role') or 'Заявитель'}:", meta.get("applicant", "")), ("Акт отбора:", act_str), ("Дата отбора биоматериала:", meta.get("sample_date", "")), ("Дата испытания:", meta.get("test_date", ""))]
        for idx_r, (rl, rv) in enumerate(reqs):
            ws.merge_cells(start_row=4+idx_r+off, start_column=2, end_row=4+idx_r+off, end_column=3); ws.cell(4+idx_r+off, 2, rl).font = f_lbl
            ws.merge_cells(start_row=4+idx_r+off, start_column=4, end_row=4+idx_r+off, end_column=10); ws.cell(4+idx_r+off, 4, rv).font = f_val
        ws.cell(4+off, 21, f"стр.{pg+1}/{tot_pg}").font = f_lbl
        ws.merge_cells(start_row=5+off, start_column=11, end_row=5+off, end_column=21); ws.cell(5+off, 11, f"Протокол испытаний {meta.get('protocol_no', '')}").font = f_hdr
        ws.merge_cells(start_row=6+off, start_column=11, end_row=6+off, end_column=21); ws.cell(6+off, 11, f"от {(meta.get('protocol_date') or meta.get('test_date') or '')}").font = f_lbl
        for r_idx, title_r in [(10, "Индивидуальный номер животного"), (11, "Бар-код пробы"), (12, "Технологическая группа / возраст")]:
            ws.merge_cells(start_row=r_idx+off, start_column=2, end_row=r_idx+off, end_column=6); ws.cell(r_idx+off, 2, title_r).font = f_lbl
        ws.cell(13+off, 2, "Полное наименование показателя").font = f_lbl; ws.cell(13+off, 3, "Код").font = f_lbl
        ws.cell(13+off, 4, "Мин. реф.").font = f_lbl; ws.cell(13+off, 5, "Макс. реф.").font = f_lbl; ws.cell(13+off, 6, "Ед. изм.").font = f_lbl
        for j in range(per_pg):
            col = 7 + j; ws.cell(14+off, col, pg * per_pg + j + 1 if j < len(chunk) else None).font = f_lbl
            if j < len(chunk):
                an = chunk[j]
                for r_i, val_h in [(10, an.get("animal_id")), (11, an.get("barcode")), (12, an.get("group"))]:
                    c_h = ws.cell(r_i+off, col, val_h); c_h.fill = fill_g5; c_h.border = b_thin; c_h.alignment = Alignment(horizontal="center")
        from kb_engine.lab_profiles_and_groups import get_cattle_general_indicative_refs
        _gen_refs = get_cattle_general_indicative_refs()
        for item in ((tpl_spec.get("standard_analytes") or list()) + (tpl_spec.get("additional_analytes") or list())):
            rr = int(item["row"]) + off; canon = item["canon"]; gr_ind = _gen_refs.get(canon, dict())
            ws.cell(rr, 2, item["full"]).font = f_val; ws.cell(rr, 3, item["short"]).font = f_val
            ws.cell(rr, 4, gr_ind.get("min", item.get("min"))).font = f_lbl; ws.cell(rr, 5, gr_ind.get("max", item.get("max"))).font = f_lbl; ws.cell(rr, 6, item.get("unit")).font = f_val
            has_any = False
            for j in range(per_pg):
                col = 7 + j; cell = ws.cell(rr, col); cell.border = b_thin; cell.alignment = Alignment(horizontal="center")
                if j >= len(chunk): cell.fill = fill_g15; continue
                an = chunk[j]; t_ov = (an.get("text_overrides") or dict()).get(canon); val_f = (an.get("values") or dict()).get(canon)
                if t_ov: cell.value = t_ov; cell.font = f_val; has_any = True
                elif val_f is not None and str(val_f) != "<LOD":
                    dg = int(item.get("digits", 2)); cell.value = round(float(val_f), dg) if dg > 0 else int(round(float(val_f))); has_any = True
                    g_refs = group_refs_map.get(str(an.get("group") or ""), dict())
                    r_pair = g_refs.get(canon) or (gr_ind.get("min", item.get("min")), gr_ind.get("max", item.get("max")))
                    r_lo, r_hi = (r_pair[0], r_pair[1]) if isinstance(r_pair, (list, tuple)) else (r_pair.get("min"), r_pair.get("max"))
                    if r_lo is not None and float(val_f) < float(r_lo): cell.font = f_low
                    elif r_hi is not None and float(val_f) > float(r_hi): cell.font = f_high
                    else: cell.font = f_val
                else:
                    cell.value = "—"; cell.font = f_val
            if int(item["row"]) >= 41 and not has_any: ws.row_dimensions[rr].hidden = True
        _fn_txt = " | ".join(x for x in (str(tpl_spec.get("footer_note") or "").strip(), str(meta.get("indicative_disclaimer") or "").strip()) if x)
        ws.merge_cells(start_row=62+off, start_column=2, end_row=62+off, end_column=21); ws.cell(62+off, 2, _fn_txt).font = f_note
        ws.cell(63+off, 4, "Должность").font = f_lbl; ws.cell(63+off, 10, "Подпись, МП").font = f_lbl; ws.cell(63+off, 15, "ФИО").font = f_lbl
        if pg < tot_pg - 1: ws.row_breaks.append(Break(id=off + step))
    bio = io.BytesIO(); wb.save(bio); return bio.getvalue()


def _extract_csv_header_meta(file_bytes: bytes) -> Dict[str, str]:
    txt = file_bytes.decode("utf-16", errors="replace") if (file_bytes.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in file_bytes[:64]) else file_bytes.decode("utf-8-sig", errors="replace")
    meta = {}
    for ln in txt.splitlines()[:15]:
        low = ln.lower()
        m_p = re.search(r"(?:протокол|заказ|order|protocol)[^\w\d]{0,4}([№#]?\s*[a-zа-я0-9/-]{2,20})", low)
        if m_p and "protocol_no" not in meta: meta["protocol_no"] = m_p.group(1).strip().upper()
        m_d = re.search(r"(\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})", ln)
        if m_d and "test_date" not in meta: meta["test_date"] = m_d.group(1)
        m_c = re.search(r"(?:заказчик|хозяйство|client|customer)\s*[:;\t]\s*([^\t;\r\n]{3,60})", ln, flags=re.I)
        if m_c and "customer" not in meta: meta["customer"] = m_c.group(1).strip()
    return meta

def parse_multi_analyzer_csv(files_bytes_list: List[bytes], default_group: str = "") -> Dict[str, Any]:
    merged, flagged, unk, conflicts, extracted_meta = {}, [], set(), [], {}
    for idx_f, fb in enumerate(files_bytes_list, 1):
        if not fb: continue
        for k, v in _extract_csv_header_meta(fb).items():
            if v and not extracted_meta.get(k): extracted_meta[k] = v
        one = parse_analyzer_csv(fb, default_group=default_group)
        unk.update(one.get("unknown_codes") or [])
        for fl in (one.get("flagged_cells") or []):
            fl_c = dict(fl); fl_c["device"] = f"Прибор {idx_f}"; flagged.append(fl_c)
        for an in (one.get("animals") or []):
            vals = {k: v for k, v in (an.get("values") or {}).items() if v is not None}
            if not vals: continue
            key = str(an.get("barcode") or an.get("animal_id") or an.get("sample_no")).strip()
            if key not in merged:
                rec = dict(an); rec["values"] = dict(vals); rec["devices"] = [f"Прибор {idx_f}"]; merged[key] = rec
            else:
                rec = merged[key]
                if f"Прибор {idx_f}" not in rec["devices"]: rec["devices"].append(f"Прибор {idx_f}")
                for c, v in vals.items():
                    if c in rec["values"] and abs(float(rec["values"][c]) - float(v)) > 1e-6:
                        conflicts.append(f"Проба {key} ({c}): Прибор 1 = {rec['values'][c]} vs Прибор {idx_f} = {v}")
                    rec["values"][c] = v
    out_animals = list(merged.values())
    for i, a in enumerate(out_animals, 1): a["sample_no"] = str(i)
    return {"animals": out_animals, "flagged_cells": flagged, "unknown_codes": sorted(unk), "merge_conflicts": conflicts, "extracted_meta": extracted_meta, "devices_used": len([x for x in files_bytes_list if x])}

def parse_lis_api_payload(raw_json: str, default_group: str = "") -> Dict[str, Any]:
    obj = json.loads(raw_json)
    meta = obj.get("meta") if isinstance(obj.get("meta"), dict) else {}
    raw_samples = obj.get("samples") or obj.get("animals") or []
    animals, flagged = [], []
    for i, s in enumerate(raw_samples, 1):
        sid = str(s.get("sample_no") or i); aid = str(s.get("animal_id") or sid); bc = str(s.get("barcode") or aid)
        grp = str(s.get("group") or default_group); vals, tov = {}, {}
        for k, v in (s.get("values") or {}).items():
            cn = _norm_test_code(k) or str(k).upper()
            if v is None or str(v).strip() == "": continue
            try: vf = float(str(v).replace(",", "."))
            except Exception: tov[cn] = str(v); continue
            vals[cn] = vf
            if vf < 0: flagged.append({"sample_no": sid, "barcode": bc, "raw_test": k, "canon": cn, "value": vf, "flag": "<0", "device": "ЛИС API"})
        if vals or tov:
            animals.append({"sample_no": sid, "animal_id": aid, "barcode": bc, "group": grp, "values": vals, "text_overrides": tov, "cai_is_calc": False})
    return {"animals": animals, "flagged_cells": flagged, "unknown_codes": [], "merge_conflicts": [], "extracted_meta": meta}
