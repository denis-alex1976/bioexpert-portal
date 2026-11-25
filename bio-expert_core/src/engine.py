# -*- coding: utf-8 -*-
"""engine.py — ядро v3.0. Оркестрация Модулей 1+2+3, CLI, сверка с v1.7.0."""
import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import load_config, resolve_path, load_json, log
from module2_patterns import load_patterns, check_pattern, unit_guard, merge_unit_guard
from module3_graph import load_graph, get_risk_report
from module5_quality import validate_protocol, validate_animal
from module10_prognosis import get_prognosis


def map_group(cfg, human_group):
    path = resolve_path(cfg, "mapping_groups")
    if not path.exists():
        return None
    mapping = load_json(path)
    return mapping.get(human_group)


def load_protocol(cfg, explicit=None):
    if explicit:
        p = Path(explicit)
    else:
        p = Path(cfg["archive_path"]) / "parsed_393b_full.json"
        if not p.exists():
            p = Path(__file__).resolve().parent.parent / "tests" / "parsed_393b_full.json"
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def run_engine(cfg, protocol, allow_null_groups=False):
    patterns = load_patterns(cfg)
    from module1_references import load_reference_matrix, load_inherit_rules
    _matrix = load_reference_matrix(cfg)
    _inherit = load_inherit_rules(cfg)
    graph = load_graph(cfg)
    species = cfg["defaults"]["species"]
    # [preanalytics_integration] уровень протокола
    _protocol_status = validate_protocol(protocol.get("animals", []))
    out = {"protocol_id": protocol.get("metadata", {}).get("protocol_id"),
           "animals": [],
           "summary": {
               "total_animals": 0,
               "protocol_data_confidence": _protocol_status.get("status"),
               "blocked_analytes": _protocol_status.get("blocked_analytes", []),
               "by_pattern_status": {},
               "by_preanalytics_skipped": {},
           }}
    counter = {}
    skipped_counter = {}
    for animal in protocol.get("animals", []):
        human_group = animal.get("group") or protocol.get("metadata", {}).get("group")
        group_code = map_group(cfg, human_group)
        if group_code is None:
            log(f"animal {animal.get('animal_id')}: группа {human_group!r} не в mapping", "WARN")
            continue
        # [preanalytics_integration] уровень животного
        _animal_status = validate_animal(animal, group_code, _protocol_status)
        values, _ug_flags = unit_guard(cfg, animal.get("values", {}), group_code, species, _matrix, _inherit)
        if _ug_flags:
            _animal_status = merge_unit_guard(_animal_status, _ug_flags)
        results = [check_pattern(cfg, p, values, group_code, species,
                                 preanalytics=_animal_status,
                                 allow_null_groups=allow_null_groups,
                                 _matrix=_matrix, _inherit=_inherit) for p in patterns]
        report = get_risk_report(cfg, results, graph)
        confirmed = [r["pattern_code"] for r in results if r["status"] == "CONFIRMED"]
        suspected = [r["pattern_code"] for r in results if r["status"] == "SUSPECTED"]
        skipped = [r["pattern_code"] for r in results if r["status"] == "SKIPPED_PREANALYTICS"]
        # D-040 (test_rule_engine_v8.py:115): SUSPECTED вычитает CONFIRMED ∪ HIGH_RISK
        hr_codes = {h["risk_id"] for h in report["high_risk"]}
        _exclude = set(confirmed) | hr_codes | set(skipped)  # D-040 + preanalytics
        suspected = [c for c in suspected if c not in _exclude]
        for code in confirmed:
            counter[(code, "CONFIRMED")] = counter.get((code, "CONFIRMED"), 0) + 1
        for code in suspected:
            counter[(code, "SUSPECTED")] = counter.get((code, "SUSPECTED"), 0) + 1
        for h in report["high_risk"]:
            code = h["risk_id"]
            counter[(code, "HIGH_RISK")] = counter.get((code, "HIGH_RISK"), 0) + 1
        for code in skipped:
            skipped_counter[code] = skipped_counter.get(code, 0) + 1
        # [M10 prognosis] confirmed ∪ high_risk (не SUSPECTED — правила min_match)
        _prognosis_codes = list(confirmed) + [h["risk_id"] for h in report["high_risk"]]
        _prognosis = get_prognosis(_prognosis_codes, cfg)
        out["animals"].append({
            "animal_id": animal.get("animal_id"), "group_code": group_code,
            "confirmed": confirmed, "suspected": suspected,
            "high_risk": [h["risk_id"] for h in report["high_risk"]],
            "skipped_preanalytics": skipped,
            "animal_data_confidence": _animal_status.get("status"),
            "rejected_analytes": _animal_status.get("rejected_analytes", []),
            "quality_notes": _animal_status.get("notes", []),
            "prognosis": _prognosis,
        })
    # Сортировка: по паттерну, затем по статусу (CONFIRMED -> SUSPECTED -> HIGH_RISK).
    _status_order = {"CONFIRMED": 0, "SUSPECTED": 1, "HIGH_RISK": 2}

    out["summary"]["total_animals"] = len(out["animals"])
    out["summary"]["by_pattern_status"] = {
            f"{code}|{st}": n
            for (code, st), n in sorted(
                counter.items(),
                key=lambda x: (x[0][0], _status_order.get(x[0][1], 99)),
            )
    }
    out["summary"]["by_preanalytics_skipped"] = dict(sorted(skipped_counter.items()))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--protocol", help="путь к протоколу (по умолчанию parsed_393b_full.json)")
    ap.add_argument("--patterns", help="путь к JSON правил (по умолчанию из cfg)")
    ap.add_argument("--allow-null-groups", action="store_true",
                    help="D-035: разрешить паттерны с target_groups=null (для сверки с v1.7.0)")
    ap.add_argument("--output", help="сохранить JSON-отчет")
    args = ap.parse_args()

    cfg = load_config()
    if getattr(args, "patterns", None):
        cfg.setdefault("files", {})["patterns_rules_engine"] = args.patterns
    protocol = load_protocol(cfg, args.protocol)
    log(f"протокол: {protocol.get('metadata', {}).get('protocol_id')} "
        f"({len(protocol.get('animals', []))} животных), allow_null_groups={args.allow_null_groups}")

    result = run_engine(cfg, protocol, allow_null_groups=args.allow_null_groups)

    print("=" * 60)
    print("SUMMARY: by_pattern_status")
    for key, n in result["summary"]["by_pattern_status"].items():
        code, st = key.split("|", 1)
        print(f"  {code:45s} {st:12s} {n}/{result['summary']['total_animals']}")
    if result["summary"].get("by_preanalytics_skipped"):
        print("SUMMARY: by_preanalytics_skipped (не диагностировали)")
        for code, n in result["summary"]["by_preanalytics_skipped"].items():
            print(f"  {code:45s} {n}/{result['summary']['total_animals']}")
    if result["summary"].get("protocol_data_confidence") not in (None, "VALID_GREEN"):
        print(f"PROTOCOL DATA: {result['summary']['protocol_data_confidence']}")
        if result["summary"].get("blocked_analytes"):
            print(f"  blocked: {result['summary']['blocked_analytes']}")
    print("=" * 60)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"[OK] сохранено: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
