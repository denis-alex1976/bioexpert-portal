# -*- coding: utf-8 -*-
"""
module2_patterns.py — Модуль 2: экспертная база (паттерны).

Функции:
  load_patterns(cfg) -> list[dict]
  check_pattern(cfg, pattern, animal_values, group_code, species, _ref_cache=None)
      -> dict с результатом:
         {
           "pattern_code": str,
           "status": "CONFIRMED" | "SUSPECTED" | "SKIPPED" | "EXCLUDED" | "NOT_APPLICABLE",
           "matched_hard": [analyte, ...],
           "matched_soft": [analyte, ...],
           "excluded_by": analyte | None,
           "notes": [str, ...]
         }

Логика:
  1) target_species: null = все; иначе должен совпасть с species (иначе NOT_APPLICABLE, тихо).
  2) target_groups: null/[] -> все группы (D-041a, v1.7.0, test_rule_engine_v8.py:72–75); иначе group_code должен быть в списке
     (иначе NOT_APPLICABLE, тихо).
  3) exclude_if: если любое выполнено -> EXCLUDED.
  4) conditions: все hard условия должны выполниться (AND/OR по logic_operator).
     Если все выполнены -> CONFIRMED.
  5) conditions_soft: если все hard выполнены, но не все soft -> SUSPECTED.
     (Пока простая модель: hard все -> CONFIRMED, иначе если хотя бы один soft
      И hard все, но soft не все — SUSPECTED. Иначе NOT_APPLICABLE.)
  6) value_type == "reference_variable": берем ref через module1 и подставляем
     CLINICAL_LOW / REF_LOW / CRITICAL_HIGH и т.п.

Порядок условий D-037 (не путать с reference_status):
  Мы здесь НЕ классифицируем значения, а проверяем оператором из условия.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import load_config, resolve_path, load_json, op_compare, log
from module1_references import get_reference


# ---------- Загрузка ----------
def load_patterns(cfg):
    path = resolve_path(cfg, "patterns_rules_engine")
    data = load_json(path)
    rules = data.get("pattern_rules", [])
    log(f"patterns_rules_engine: загружено {len(rules)} правил", "DEBUG")
    return rules


# ---------- Подстановка reference_variable ----------
_VAR_MAP = {
    "REF_LOW": "low",
    "REF_HIGH": "high",
    "CLINICAL_LOW": "clinical_low",
    "CLINICAL_HIGH": "clinical_high",
    "CRITICAL_LOW": "critical_low",
    "CRITICAL_HIGH": "critical_high",
}


def _resolve_value(cfg, cond, analyte_for_ref, group_code, species, ref_cache, _matrix=None, _inherit=None):
    """
    Возвращает число (из cond['value']) либо None, если переменная не разрешилась.
    Для value_type == 'reference_variable' — тянет ref через module1.
    """
    vt = cond.get("value_type", "absolute")
    val = cond.get("value")
    if vt == "absolute":
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    # reference_variable
    if not isinstance(val, str) or val not in _VAR_MAP:
        return None
    key = (analyte_for_ref, group_code, species)
    if key not in ref_cache:
        ref_cache[key] = get_reference(cfg, analyte_for_ref, group_code, species=species,
                                       _matrix=_matrix, _inherit=_inherit)
    ref = ref_cache[key]
    if ref is None:
        return None
    field = _VAR_MAP[val]
    raw = ref.get(field)
    try:
        return float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


# ---------- UNIT GUARD (П11, D-010) ----------
UNIT_GUARD_MULT = 3.0

def unit_guard(cfg, values, group_code, species, _matrix=None, _inherit=None):
    """D-010: value >= critical_high*3 -> UNIT_SUSPECTED. Показатель исключается из L2.
    Возвращает (filtered_values, flags). Нет критического порога -> значение не трогаем."""
    if not values:
        return values, []
    filtered = dict(values)
    flags = []
    for aname, val in list(values.items()):
        if not isinstance(val, (int, float)):
            continue
        ref = get_reference(cfg, aname, group_code, species=species, _matrix=_matrix, _inherit=_inherit)
        ch = ref.get("critical_high") if ref else None
        if ch is None:
            continue
        try:
            if float(val) >= float(ch) * UNIT_GUARD_MULT:
                filtered.pop(aname, None)
                flags.append({"analyte": aname, "value": val, "critical_high": ch, "rule": "UNIT_SUSPECTED"})
        except (TypeError, ValueError):
            continue
    return filtered, flags

def merge_unit_guard(animal_status, flags):
    """Флаги UNIT_GUARD -> в rejected_analytes/notes (единый путь с М5)."""
    if not flags:
        return animal_status
    st = dict(animal_status or {})
    rej = list(st.get("rejected_analytes") or [])
    notes = list(st.get("notes") or [])
    for f in flags:
        a = f["analyte"]
        if a not in rej:
            rej.append(a)
        notes.append(f"UNIT_SUSPECTED: {a}={f['value']} >= critical_high({f['critical_high']})*{UNIT_GUARD_MULT}; исключён из L2")
    st["rejected_analytes"] = rej
    st["notes"] = notes
    if st.get("status") in (None, "VALID"):
        st["status"] = "PARTIAL_VALID"
    return st

# ---------- Проверка условий ----------
def _eval_conditions(cfg, conditions, animal_values, group_code, species, ref_cache, _matrix=None, _inherit=None):
    """
    Возвращает (all_ok: bool, matched: list[str], unresolved: list[str]).
    """
    matched = []
    unresolved = []
    results = []
    for c in conditions:
        analyte = c.get("analyte")
        op = c.get("op")
        raw_val = animal_values.get(analyte)
        if raw_val is None:
            # нет данных — условие не выполнено
            results.append(False)
            continue
        rhs = _resolve_value(cfg, c, analyte, group_code, species, ref_cache, _matrix, _inherit)
        if rhs is None:
            unresolved.append(analyte)
            results.append(False)
            continue
        try:
            lhs = float(raw_val)
        except (TypeError, ValueError):
            results.append(False)
            continue
        ok = op_compare(lhs, op, rhs)
        if ok is True:
            matched.append(analyte)
            results.append(True)
        else:
            results.append(False)
    return results, matched, unresolved


def _combine(results, logic_operator):
    if not results:
        return False
    if logic_operator == "OR":
        return any(results)
    return all(results)  # по умолчанию AND


# ---------- Основная функция ----------
def check_pattern(cfg, pattern, animal_values, group_code, species, preanalytics=None, _ref_cache=None, allow_null_groups=False, _matrix=None, _inherit=None):
    ref_cache = _ref_cache if _ref_cache is not None else {}

    code = pattern.get("pattern_code", "?")
    result = {
        "pattern_code": code,
        "status": None,
        "matched_hard": [],
        "matched_soft": [],
        "excluded_by": None,
        "notes": [],
    }

    # 1) species
    ts = pattern.get("target_species")
    if ts is not None and ts != species:
        result["status"] = "NOT_APPLICABLE"
        result["notes"].append(f"target_species={ts!r} != {species!r}")
        return result

    # 2) groups — D-041a (v1.7.0, test_rule_engine_v8.py:72–75): null/[] → все группы
    tg = pattern.get("target_groups")
    if tg and group_code not in tg:
        result["status"] = "NOT_APPLICABLE"
        result["notes"].append(f"group {group_code!r} не в {tg!r}")
        return result

    # 3) exclude_if
    for c in pattern.get("exclude_if", []):
        analyte = c.get("analyte")
        raw_val = animal_values.get(analyte)
        if raw_val is None:
            continue
        rhs = _resolve_value(cfg, c, analyte, group_code, species, ref_cache, _matrix, _inherit)
        if rhs is None:
            continue
        try:
            lhs = float(raw_val)
        except (TypeError, ValueError):
            continue
        if op_compare(lhs, c.get("op"), rhs) is True:
            result["status"] = "EXCLUDED"
            result["excluded_by"] = analyte
            result["notes"].append(f"excluded_by {analyte}")
            return result

    # [preanalytics_check] Вариант A: SKIPPED если pattern.preanalytics_check is True
    # и set(hard_analytes) ⊆ set(rejected_analytes). Soft не учитывается. D-010.
    if preanalytics is not None and pattern.get("preanalytics_check") is True:
        _rejected = set(preanalytics.get("rejected_analytes", []))
        _hard = set(c.get("analyte") for c in (pattern.get("conditions") or []) if c.get("analyte"))
        # Вариант A: все hard отвергнуты
        if _hard and _hard.issubset(_rejected):
            result["status"] = "SKIPPED_PREANALYTICS"
            result["notes"].append(
                f"preanalytics: все hard-аналиты {sorted(_hard)} отвергнуты "
                f"(rejected={sorted(_rejected)})"
            )
            return result
        # M5-A1: key-аналит отвергнут -> SKIPPED_PREANALYTICS (хотя бы один)
        _key = set(pattern.get("preanalytics_key_analytes") or [])
        _key_rej = _key & _rejected
        if _key and _key_rej:
            result["status"] = "SKIPPED_PREANALYTICS"
            result["notes"].append(
                f"preanalytics: key-аналит(ы) {sorted(_key_rej)} отвергнуты "
                f"(rejected={sorted(_rejected)})"
            )
            return result

    # 4) hard conditions (все, AND)
    hard_results, matched_hard, _ = _eval_conditions(
        cfg, pattern.get("conditions", []), animal_values, group_code, species, ref_cache,
        _matrix, _inherit
    )
    result["matched_hard"] = matched_hard
    hard_ok = _combine(hard_results, "AND") if hard_results else False

    if hard_ok:
        result["status"] = "CONFIRMED"
        return result

    # 5) soft conditions (хотя бы одно, OR) — только если hard не сработал
    soft_results, matched_soft, _ = _eval_conditions(
        cfg, pattern.get("conditions_soft", []), animal_values, group_code, species, ref_cache,
        _matrix, _inherit
    )
    result["matched_soft"] = matched_soft
    soft_ok = any(r is True for r in soft_results) if soft_results else False

    if soft_ok:
        result["status"] = "SUSPECTED"
        return result

    result["status"] = "NOT_APPLICABLE"
    return result


# ---------- CLI (мини-демо) ----------
if __name__ == "__main__":
    cfg = load_config()
    patterns = load_patterns(cfg)

    # Демо на одной корове из протокола
    protocol_path = Path(__file__).resolve().parent.parent / "tests" / "parsed_393b_full.json"
    if not protocol_path.exists():
        protocol_path = Path(cfg["archive_path"]) / "parsed_393b_full.json"
    import json
    with open(protocol_path, "r", encoding="utf-8") as f:
        proto = json.load(f)
    animal = proto["animals"][0]
    values = animal["values"]
    group_code = "DRY_2"  # «Коровы перед запуском»
    species = "cattle"

    print(f"Животное {animal['animal_id']}, группа={group_code}")
    print("=" * 60)
    counts = {"CONFIRMED": 0, "SUSPECTED": 0, "EXCLUDED": 0, "SKIPPED": 0, "NOT_APPLICABLE": 0}
    for p in patterns:
        r = check_pattern(cfg, p, values, group_code, species)
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        if r["status"] in ("CONFIRMED", "SUSPECTED"):
            print(f"  {r['status']:10s} {r['pattern_code']}  hard={r['matched_hard']} soft={r['matched_soft']}")
    print("=" * 60)
    print("Итого:", counts)