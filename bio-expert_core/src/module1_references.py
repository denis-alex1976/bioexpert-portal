# -*- coding: utf-8 -*-
"""
module1_references.py — Модуль 1: матрица референсов.

Функции:
  load_reference_matrix(cfg) -> list[dict]
  get_reference(cfg, analyte, group_code, school=None, species=None) -> dict | None
      Возвращает {low, high, clinical_low, clinical_high, critical_low, critical_high, unit}
      с каскадом наследования D-034 (если нет для group_code — берем из inherit[group_code]).

  get_reference_status(value, ref) -> "LOW"|"NORMAL"|"HIGH"|"CRITICAL_LOW"|"CRITICAL_HIGH"|None
      Классификация значения относительно нормы.

Порядок проверок (D-037): critical_low -> critical_high -> low -> high -> NORMAL.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import load_config, resolve_path, load_json, load_jsonl, log


# ---------- Загрузка матрицы ----------
def load_reference_matrix(cfg):
    path = resolve_path(cfg, "reference_matrix")
    rows = load_jsonl(path)
    pass  # кэшируется в engine.py; лог убран (косметика)
    return rows


def load_inherit_rules(cfg):
    path = resolve_path(cfg, "reference_mapping_rules")
    if not path.exists():
        return {}
    data = load_json(path)
    return data.get("inherit", {})


# ---------- Поиск референса ----------
def _find_row(matrix, analyte, group_code, school, species):
    for row in matrix:
        if row.get("analyte") != analyte:
            continue
        if row.get("group") != group_code:
            continue
        if school and row.get("school") != school:
            continue
        if species and row.get("species") not in (None, species):
            continue
        return row
    return None


def get_reference(cfg, analyte, group_code, school=None, species=None, _matrix=None, _inherit=None):
    """
    Возвращает dict с полями low/high/clinical_low/clinical_high/critical_low/critical_high/unit
    либо None, если норма не найдена даже с учетом наследования.
    """
    if school is None:
        school = cfg["defaults"]["school"]
    if species is None:
        species = cfg["defaults"]["species"]

    matrix = _matrix if _matrix is not None else load_reference_matrix(cfg)
    inherit = _inherit if _inherit is not None else load_inherit_rules(cfg)

    row = _find_row(matrix, analyte, group_code, school, species)
    if row is None and group_code in inherit:
        parents = inherit[group_code]
        if isinstance(parents, str):
            parents = [parents]
        for parent in parents:
            log(f"  наследование: {group_code} -> {parent} для {analyte}", "INFO")
            row = _find_row(matrix, analyte, parent, school, species)
            if row is not None:
                break
    if row is None:
        return None

    return {
        "low": row.get("low"),
        "high": row.get("high"),
        "clinical_low": row.get("clinical_low"),
        "clinical_high": row.get("clinical_high"),
        "critical_low": row.get("critical_low"),
        "critical_high": row.get("critical_high"),
        "unit": row.get("unit"),
        "group_used": row.get("group"),
        "school_used": row.get("school"),
    }


# ---------- Классификация ----------
def get_reference_status(value, ref):
    """
    Классифицировать value относительно ref.
    Порядок: critical_low -> critical_high -> low -> high -> NORMAL.
    Возвращает строку или None, если value/ref некорректны.
    """
    if value is None or ref is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None

    cl = ref.get("critical_low")
    ch = ref.get("critical_high")
    low = ref.get("low")
    high = ref.get("high")

    if cl is not None and v < float(cl):
        return "CRITICAL_LOW"
    if ch is not None and v > float(ch):
        return "CRITICAL_HIGH"
    if low is not None and v < float(low):
        return "LOW"
    if high is not None and v > float(high):
        return "HIGH"
    return "NORMAL"


# ---------- CLI ----------
if __name__ == "__main__":
    cfg = load_config()

    print("=" * 60)
    print("Тест 1: get_reference(CA, DRY_2) — должно быть через наследование")
    ref = get_reference(cfg, "CA", "DRY_2")
    print(f"  ref = {ref}")
    assert ref is not None, "FAIL: референс для CA/DRY_2 не найден"
    assert ref["low"] == 2.5 and ref["high"] == 3.1, f"FAIL: ожидалось low=2.5 high=3.1, получено {ref}"
    print("  [OK]")

    print("=" * 60)
    print("Тест 2: get_reference_status(2.35, ref) -> LOW")
    status = get_reference_status(2.35, ref)
    print(f"  status = {status}")
    assert status == "LOW", f"FAIL: ожидалось LOW, получено {status}"
    print("  [OK]")

    print("=" * 60)
    print("Тест 3: get_reference_status(1.5, ref) -> CRITICAL_LOW")
    status = get_reference_status(1.5, ref)
    print(f"  status = {status}")
    assert status == "CRITICAL_LOW", f"FAIL: ожидалось CRITICAL_LOW, получено {status}"
    print("  [OK]")

    print("=" * 60)
    print("Тест 4 (бонус): get_reference_status(2.7, ref) -> NORMAL")
    status = get_reference_status(2.7, ref)
    print(f"  status = {status}")
    assert status == "NORMAL", f"FAIL: ожидалось NORMAL, получено {status}"
    print("  [OK]")

    print("=" * 60)
    print("[ALL OK]")