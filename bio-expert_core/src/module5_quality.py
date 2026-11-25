# -*- coding: utf-8 -*-
"""Module 5: Preanalytics (иммунная система).

D-010: не выдумывать. Нет поля hemolysis -> proxy (confidence: medium) или deferred.
D-017: не подгонять. Значения порогов - из reference_ranges_for_quality.json.
Принцип 10: М5 только помечает, фильтрация - в module2_patterns.

Два уровня:
  validate_protocol(animals) -> {status, groups: {...}, blocked_analytes: [...]}
  validate_animal(animal, group_code, protocol_status) -> {status, rejected_analytes: [...]}
"""
import json
import statistics
from pathlib import Path

DEFAULT_RULES = "data/preanalytics/preanalytics_rules.json"
DEFAULT_RANGES = "data/preanalytics/reference_ranges_for_quality.json"


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _load_rules():
    return _load_json(DEFAULT_RULES)


def _load_ranges():
    return _load_json(DEFAULT_RANGES)


def _rule_by_id(rules, rule_id):
    for r in rules.get("rules", []):
        if r.get("rule_id") == rule_id:
            return r
    return None


def _median_glu(animals):
    """median GLU по всем животным протокола (только не-null)."""
    vals = []
    for a in animals:
        v = (a.get("values") or {}).get("GLU")
        if v is not None:
            vals.append(v)
    return statistics.median(vals) if vals else None


def _count_by_group(animals):
    counts = {}
    for a in animals:
        g = a.get("group") or "UNKNOWN"
        counts[g] = counts.get(g, 0) + 1
    return counts


def validate_protocol(animals, rules=None, ranges=None):
    """Уровень протокола (стадо).

    Возвращает:
      {
        "status": "VALID_GREEN" | "WARNING_YELLOW" | "CRITICAL_RED",
        "blocked_analytes": [...],
        "groups": {group: {"n_animals": N, "status": "..." }},
        "notes": [...]
      }
    """
    rules = rules or _load_rules()
    ranges = ranges or _load_ranges()
    status = "VALID_GREEN"
    blocked = []
    notes = []

    # Rule 1: GLYCOLYSIS (median GLU <= 1.5 mmol/l)
    r = _rule_by_id(rules, "GLYCOLYSIS")
    if r and r.get("status") == "active":
        med = _median_glu(animals)
        thr = ranges["thresholds"]["GLU_GLYCOLYSIS_MAX_MEDIAN"]["value"]
        if med is not None and med <= thr:
            blocked.append("GLU")
            status = "CRITICAL_RED"
            notes.append(f"GLYCOLYSIS: median(GLU)={med} <= {thr} mmol/l -> BLOCK_GLUCOSE")

    # Rule 2: SMALL_SAMPLE (n_animals per group < 5)
    r = _rule_by_id(rules, "SMALL_SAMPLE")
    groups = {}
    if r and r.get("status") == "active":
        thr = ranges["thresholds"]["SMALL_SAMPLE_MIN"]["value"]
        for g, n in _count_by_group(animals).items():
            if n < thr:
                groups[g] = {"n_animals": n, "status": "WARNING_YELLOW"}
                if status == "VALID_GREEN":
                    status = "WARNING_YELLOW"
                notes.append(f"SMALL_SAMPLE: group={g} n={n} < {thr} -> WARNING_YELLOW")
            else:
                groups[g] = {"n_animals": n, "status": "VALID_GREEN"}

    return {
        "status": status,
        "blocked_analytes": blocked,
        "groups": groups,
        "notes": notes,
    }


def validate_animal(animal, group_code, protocol_status=None, rules=None, ranges=None):
    """Уровень животного.

    Возвращает:
      {
        "status": "VALID" | "PARTIAL_VALID" | "REJECTED",
        "rejected_analytes": [...],
        "notes": [...]
      }
    """
    rules = rules or _load_rules()
    ranges = ranges or _load_ranges()
    values = animal.get("values") or {}
    status = "VALID"
    rejected = []
    notes = []

    # Rule 1: HEMOLYSIS_PROXY (K > 6.5 AND FE > 50)
    r = _rule_by_id(rules, "HEMOLYSIS_PROXY")
    if r and r.get("status") == "active":
        thr_k = ranges["thresholds"]["K_HEMOLYSIS_MIN"]["value"]
        thr_fe = ranges["thresholds"]["FE_HEMOLYSIS_MIN"]["value"]
        k = values.get("K")
        fe = values.get("FE")
        if k is not None and fe is not None and k > thr_k and fe > thr_fe:
            for a in ("K", "FE", "PO4"):
                if a not in rejected:
                    rejected.append(a)
            status = "PARTIAL_VALID"
            notes.append(f"HEMOLYSIS_PROXY: K={k}>{thr_k} AND FE={fe}>{thr_fe} -> PARTIAL_VALID")

    # Rule 2: PREANALYTICAL_HEMOLYSIS / HEMOLYSIS_SUSPECTED (П12, D-010: пороги из reference_matrix COWS_ALL)
    # K>6.5 AND GOT>160 -> гемолиз; если GGT<=39 AND BIL<=8.2 -> PREANALYTICAL (печёночные в норме)
    # если GGT или BIL отсутствуют -> HEMOLYSIS_SUSPECTED (low), не диагноз
    thr_k   = ranges["thresholds"].get("K_HEMOLYSIS_MIN", {}).get("value")
    thr_got = ranges["thresholds"].get("GOT_HEMOLYSIS_MIN", {}).get("value")
    thr_ggt = ranges["thresholds"].get("GGT_LIVER_MAX", {}).get("value")
    thr_bil = ranges["thresholds"].get("BIL_LIVER_MAX", {}).get("value")
    k_val   = values.get("K")
    got_val = values.get("GOT")
    ggt_val = values.get("GGT")
    bil_val = values.get("BIL")
    if (thr_k is not None and thr_got is not None
            and isinstance(k_val, (int, float)) and isinstance(got_val, (int, float))
            and k_val > thr_k and got_val > thr_got):
        has_ggt = isinstance(ggt_val, (int, float))
        has_bil = isinstance(bil_val, (int, float))
        if has_ggt and has_bil and thr_ggt is not None and thr_bil is not None \
                and ggt_val <= thr_ggt and bil_val <= thr_bil:
            for a in ("K", "GOT"):
                if a not in rejected:
                    rejected.append(a)
            status = "PARTIAL_VALID"
            notes.append(f"PREANALYTICAL_HEMOLYSIS: K={k_val}>{thr_k} AND GOT={got_val}>{thr_got} AND GGT={ggt_val}<={thr_ggt} AND BIL={bil_val}<={thr_bil} -> PARTIAL_VALID")
        elif not (has_ggt and has_bil):
            status = "PARTIAL_VALID"
            notes.append(f"HEMOLYSIS_SUSPECTED (low): K={k_val}>{thr_k} AND GOT={got_val}>{thr_got}, но GGT/BIL отсутствуют — нельзя отличить от печени")
    # Если протокол заблокировал GLU — отмечаем животное как PARTIAL_VALID,
    # но GLU не добавляем в rejected_analytes (это уровень протокола, не животного).
    if protocol_status and "GLU" in protocol_status.get("blocked_analytes", []):
        if status == "VALID":
            status = "PARTIAL_VALID"
        notes.append("GLYCOLYSIS (protocol): GLU blocked на уровне протокола")

    return {
        "status": status,
        "rejected_analytes": rejected,
        "notes": notes,
    }


if __name__ == "__main__":
    # smoke test на 393-Б
    import sys
    proto_path = sys.argv[1] if len(sys.argv) > 1 else "tests/parsed_393b_full.json"
    with open(proto_path, encoding="utf-8") as f:
        proto = json.load(f)
    animals = proto.get("animals") or []
    ps = validate_protocol(animals)
    print(f"[PROTOCOL] status={ps['status']} blocked={ps['blocked_analytes']}")
    for g, info in ps["groups"].items():
        print(f"  group={g} n={info['n_animals']} status={info['status']}")
    for a in animals:
        r = validate_animal(a, a.get("group"), ps)
        if r["status"] != "VALID":
            print(f"  animal={a.get('animal_id')} status={r['status']} rejected={r['rejected_analytes']}")