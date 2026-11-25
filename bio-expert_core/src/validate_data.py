# -*- coding: utf-8 -*-
"""
validate_data.py — валидация мигрированных данных по JSON-схемам.

Проверяет:
  - reference_matrix.jsonl     -> reference_schema.json (построчно)
  - patterns_rules_engine.json -> pattern_schema.json (каждое правило)

Выход: [OK] / [FAIL] с перечнем ошибок.
"""
import json
import sys
from pathlib import Path

try:
    import jsonschema
    from jsonschema import Draft7Validator
except ImportError:
    print("[ERR] Не установлен пакет jsonschema. Установите: pip install jsonschema")
    sys.exit(2)

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "system_config.json"


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve(cfg, key_or_rel):
    if key_or_rel in cfg.get("files", {}):
        rel = cfg["files"][key_or_rel]
    elif key_or_rel in cfg.get("paths", {}):
        rel = cfg["paths"][key_or_rel]
    else:
        rel = key_or_rel
    return (ROOT / rel).resolve()


def load_schema(cfg, name):
    path = resolve(cfg, "schemas") / name
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f), path


def validate_jsonl(cfg, data_path, schema_path):
    schema, schema_file = load_schema(cfg, schema_path)
    validator = Draft7Validator(schema)
    errors = []
    total = 0
    with open(data_path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            total += 1
            try:
                row = json.loads(line)
            except json.JSONDecodeError as e:
                errors.append(f"строка {i}: JSON ошибка: {e}")
                continue
            for err in validator.iter_errors(row):
                errors.append(f"строка {i}: {err.message} (путь: {'/'.join(map(str, err.absolute_path)) or '<root>'})")
    return total, errors


def validate_patterns(cfg, data_path, schema_path):
    schema, _ = load_schema(cfg, schema_path)
    validator = Draft7Validator(schema)
    with open(data_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    rules = data.get("pattern_rules", [])
    errors = []
    seen_codes = set()
    for idx, rule in enumerate(rules, 1):
        for err in validator.iter_errors(rule):
            errors.append(f"правило #{idx} ({rule.get('pattern_code', '?')}): {err.message} (путь: {'/'.join(map(str, err.absolute_path)) or '<root>'})")
        code = rule.get("pattern_code")
        if code:
            if code in seen_codes:
                errors.append(f"правило #{idx}: дубликат pattern_code {code!r}")
            seen_codes.add(code)
    return len(rules), errors


def main():
    cfg = load_config()
    all_ok = True

    # 1) reference_matrix.jsonl
    ref_data = resolve(cfg, "reference_matrix")
    print(f"[CHECK] {ref_data.name}")
    if not ref_data.exists():
        print(f"  [FAIL] файл не найден: {ref_data}")
        all_ok = False
    else:
        total, errs = validate_jsonl(cfg, ref_data, "reference_schema.json")
        if errs:
            print(f"  [FAIL] {len(errs)} ошибок из {total} строк:")
            for e in errs[:20]:
                print(f"    - {e}")
            if len(errs) > 20:
                print(f"    ... и ещё {len(errs) - 20}")
            all_ok = False
        else:
            print(f"  [OK] {total} строк валидны")

    # 2) patterns_rules_engine.json
    pat_data = resolve(cfg, "patterns_rules_engine")
    print(f"[CHECK] {pat_data.name}")
    if not pat_data.exists():
        print(f"  [FAIL] файл не найден: {pat_data}")
        all_ok = False
    else:
        total, errs = validate_patterns(cfg, pat_data, "pattern_schema.json")
        if errs:
            print(f"  [FAIL] {len(errs)} ошибок из {total} правил:")
            for e in errs[:20]:
                print(f"    - {e}")
            if len(errs) > 20:
                print(f"    ... и ещё {len(errs) - 20}")
            all_ok = False
        else:
            print(f"  [OK] {total} правил валидны")

    # 3) protocol (parsed_393b_full.json) — для контроля
    proto_data = (ROOT / "tests" / "parsed_393b_full.json")
    if not proto_data.exists():
        proto_data = Path(cfg["archive_path"]) / "parsed_393b_full.json"
    print(f"[CHECK] {proto_data.name}")
    if not proto_data.exists():
        print(f"  [SKIP] не найден")
    else:
        schema, _ = load_schema(cfg, "protocol_schema.json")
        validator = Draft7Validator(schema)
        with open(proto_data, "r", encoding="utf-8") as f:
            proto = json.load(f)
        errs = [f"{err.message} (путь: {'/'.join(map(str, err.absolute_path)) or '<root>'})" for err in validator.iter_errors(proto)]
        # доп. проверка: animals_count == len(animals)
        ac = proto.get("animals_count")
        al = len(proto.get("animals", []))
        if ac != al:
            errs.append(f"animals_count={ac} != len(animals)={al}")
        if errs:
            print(f"  [FAIL] {len(errs)} ошибок:")
            for e in errs[:20]:
                print(f"    - {e}")
            all_ok = False
        else:
            print(f"  [OK] протокол валиден ({al} животных)")

    print("-" * 60)
    print("[ALL OK]" if all_ok else "[FAILED]")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())