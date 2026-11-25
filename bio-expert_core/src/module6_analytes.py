# -*- coding: utf-8 -*-
"""М6 Analytes: реестр аналитов, map_column(header), add_custom_analyte.
D-010: нет нормы — no_ref, не выдумывать. cyrillic_to_latin deferred.
"""
import json
from pathlib import Path
from typing import Optional, Dict, Any


def _load_json(p: Path) -> Dict[str, Any]:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _save_json(p: Path, d: Dict[str, Any]) -> None:
    p = Path(p)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def get_analyte(code: str, cfg: Dict[str, Path]) -> Optional[Dict[str, Any]]:
    """Код -> запись реестра или custom. None если нет."""
    if not code:
        return None
    reg = _load_json(cfg["registry"])["analytes"]
    if code in reg:
        return reg[code]
    custom = _load_json(cfg["custom"])["analytes"]
    for a in custom:
        if a.get("code") == code:
            return a
    return None


def _normalize_header(header: str, cfg: Dict[str, Path]) -> str:
    """Применить активные правила из mapping_parser_rules.json. Deferred пропускаем."""
    if not header:
        return ""
    rules = _load_json(cfg["rules"])["rules"]
    s = header
    for r in rules:
        if r.get("status") != "active":
            continue
        op = r.get("op")
        if op == "strip":
            s = s.strip()
        elif op == "upper":
            s = s.upper()
        elif op == "collapse_whitespace":
            s = " ".join(s.split())
        elif op == "strip_chars":
            chars = r.get("chars", "")
            for c in chars:
                s = s.replace(c, "")
    return s


def map_column(header: str, cfg: Dict[str, Path]) -> Optional[str]:
    """Заголовок Excel-колонки -> канонический код аналита. None если не найден."""
    h = _normalize_header(header, cfg)
    if not h:
        return None
    # 1) прямой код
    if get_analyte(h, cfg) is not None:
        return h
    # 2) синоним из _import_mapping.json
    mp = _load_json(Path(cfg["registry"]).parent.parent / "literature" / "_import_mapping.json")
    if h in mp:
        return mp[h]
    # 3) синоним из custom (по synonyms)
    custom = _load_json(cfg["custom"])["analytes"]
    for a in custom:
        if h in (a.get("synonyms") or []):
            return a["code"]
    return None


def add_custom_analyte(code: str, unit: str = "", name: str = "", synonyms=None, cfg: Dict[str, Path] = None) -> Dict[str, Any]:
    """Добавить пользовательский аналит в custom_analytes.json. Идемпотентно: если есть — обновляем."""
    if cfg is None:
        raise ValueError("cfg required")
    if not code:
        return {"status": "error", "reason": "empty code"}
    path = Path(cfg["custom"])
    doc = _load_json(path)
    arr = doc["analytes"]
    for a in arr:
        if a.get("code") == code:
            a["unit"] = unit or a.get("unit", "")
            a["name"] = name or a.get("name", code)
            if synonyms:
                a["synonyms"] = sorted(set(a.get("synonyms", []) + list(synonyms)))
            _save_json(path, doc)
            return {"status": "updated", "code": code}
    arr.append({
        "code": code,
        "name": name or code,
        "unit": unit,
        "synonyms": sorted(synonyms) if synonyms else [],
        "status": "custom",
        "source_mapping": False,
        "source_reference": None,
        "extraction_notes": "user-added",
    })
    _save_json(path, doc)
    return {"status": "ok", "code": code}

# ============================================================
# parse_by_header — заготовка М6 (6a/6b deferred: BHB/NEFA нет в шаблоне Excel)
# Контракт: (workbook, cfg, header_row) -> {animal_id: {code: value}}
# unknown header -> skip + extraction_notes
# ============================================================

ROW_ANIMAL_ID = 10
ROW_FIRST_VALUE = 10  # значения по строкам животных начинаются здесь (как в excel_parser.py)


def parse_by_header_from_dict(headers_to_values, cfg):
    """Синтетический тест-аналог parse_by_header (без Excel).
    headers_to_values: {header: value} для ОДНОГО животного.
    Возвращает {animal_id: {code: value}} + extraction_notes для unknown.
    """
    out = {}
    notes = []
    for header, value in headers_to_values.items():
        code = map_column(header, cfg)
        if code is None:
            notes.append(f"unknown header: {header}")
            continue
        out[code] = value
    return {"animal_id": "SYNTH", "values": out, "extraction_notes": notes or None}


def parse_by_header(workbook, cfg, header_row=1, animal_id_row=ROW_ANIMAL_ID,
                    first_value_row=ROW_FIRST_VALUE):
    """Читает Excel по заголовкам (не по фикс. строкам). Заготовка, не используется в pipeline.
    Возвращает {animal_id: {code: value}} + extraction_notes.
    """
    ws = workbook.active
    # заголовки: {col_index: header_text}
    headers = {}
    for col in range(1, ws.max_column + 1):
        v = ws.cell(row=header_row, column=col).value
        if v:
            headers[col] = str(v)
    # animal_ids по строкам
    result = {}
    for row in range(first_value_row, ws.max_row + 1):
        aid = ws.cell(row=row, column=1).value
        if aid is None:
            continue
        aid = str(aid)
        values = {}
        notes = []
        for col, header in headers.items():
            code = map_column(header, cfg)
            if code is None:
                notes.append(f"unknown header: {header}")
                continue
            val = ws.cell(row=row, column=col).value
            if val is not None:
                values[code] = val
        result[aid] = {"values": values, "extraction_notes": notes or None}
    return result
