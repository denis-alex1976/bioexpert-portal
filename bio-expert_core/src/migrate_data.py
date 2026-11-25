# -*- coding: utf-8 -*-
"""
migrate_data.py — миграция старых данных в структуру bio-expert_core v3.0.

Двухстадийный режим:
  --stage collect  — собрать уникальные группы из старых референсов
                     и протокола, создать mapping_groups.suggested.json.
  --stage migrate  — валидировать mapping, затем:
                     1) скопировать паттерны (operator->op + нормализация D-034..D-036),
                     2) скопировать граф без изменений,
                     3) слить референсы v6.4 (полный, 70 аналитов, 21 группа)
                        со старой reference_matrix (сохраняя school/species/clinical_*).

D-046a: полный v6.4 берётся из D:\АЛЬГИМЕД\RAG\... (приоритет 1).
D-046b: species=sheep для группы SHEEP_ALL.

Нормализация паттернов:
  - operator -> op
  - graph_role: middle -> intermediate
  - target_groups: null сохраняется как null (D-041a: null -> все группы)
  - prognosis_codes: [] -> null
  - therapeutic_protocol: list -> {"supportive_care": list}
  - extraction_notes: list -> "; "-склейка в строку
"""
import argparse
import json
import sys
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "system_config.json"

# D-046a: полный v6.4 (70 аналитов, 21 группа) — приоритет 1
RAG_V64_DIR = Path(r"D:\АЛЬГИМЕД\RAG\БОХ-прот&инт\Структура базы данных авторского стиля эксперта")


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve_path(cfg, key_or_rel):
    if key_or_rel in cfg.get("files", {}):
        rel = cfg["files"][key_or_rel]
    elif key_or_rel in cfg.get("paths", {}):
        rel = cfg["paths"][key_or_rel]
    else:
        rel = key_or_rel
    return (CONFIG_PATH.parent.parent / rel).resolve()


def read_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"[WARN] {path.name}:{i} — невалидный JSON: {e}")
    return rows


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


# ---------- Поиск старых файлов ----------
def _find_old_references(cfg):
    """D-046a: приоритет 1 — полный v6.4 из RAG (70 аналитов, 21 группа)."""
    candidates = [
        RAG_V64_DIR / "reference_ranges_v6.4.jsonl.txt",
        RAG_V64_DIR / "reference_ranges_v6.4.jsonl",
    ]
    legacy = cfg.get("legacy_references_path")
    if legacy:
        candidates.append(Path(legacy))
    archive = Path(cfg["archive_path"])
    candidates.append(archive / "reference_ranges_v6.4.jsonl")
    candidates.append(archive / "reference_ranges_v6.4.jsonl.txt")
    candidates.append(CONFIG_PATH.parent.parent / "data" / "references" / "reference_ranges_v6.4.jsonl")

    for p in candidates:
        if p.exists():
            return p
    print("[ERR] Не найден reference_ranges_v6.4.jsonl. Проверены пути:")
    for p in candidates:
        print(f"  - {p}")
    return None


def _find_old_protocol(cfg):
    archive = Path(cfg["archive_path"])
    candidates = [
        archive / "parsed_393b_full.json",
        CONFIG_PATH.parent.parent / "tests" / "parsed_393b_full.json",
    ]
    for p in candidates:
        if p.exists():
            return p
    print("[ERR] Не найден parsed_393b_full.json. Проверены пути:")
    for p in candidates:
        print(f"  - {p}")
    return None


# ---------- Stage 1: collect ----------
def stage_collect(cfg):
    old_refs_path = _find_old_references(cfg)
    old_protocol_path = _find_old_protocol(cfg)
    if old_refs_path is None or old_protocol_path is None:
        return 1

    print(f"[INFO] Референсы: {old_refs_path}")
    print(f"[INFO] Протокол:  {old_protocol_path}")

    groups = set()
    for row in read_jsonl(old_refs_path):
        g = row.get("group")
        if g:
            groups.add(str(g).strip())

    with open(old_protocol_path, "r", encoding="utf-8") as f:
        proto = json.load(f)
    if proto.get("metadata", {}).get("group"):
        groups.add(str(proto["metadata"]["group"]).strip())
    for animal in proto.get("animals", []):
        g = animal.get("group")
        if g:
            groups.add(str(g).strip())

    suggested_path = resolve_path(cfg, "mapping_groups").with_name(
        "mapping_groups.suggested.json"
    )
    write_json(suggested_path, {g: "" for g in sorted(groups)})

    print(f"[OK] Уникальных групп: {len(groups)}")
    print(f"[OK] Файл: {suggested_path}")
    print("-" * 60)
    for g in sorted(groups):
        print(f"  {g!r}")
    print("-" * 60)
    print("Действие: заполните коды в suggested-файле и запустите:")
    print("  python migrate_data.py --stage migrate")
    return 0


# ---------- Stage 2: migrate ----------
def _convert_condition(c):
    """operator -> op; сохраняем source для conditions_soft."""
    out = {
        "analyte": c.get("analyte"),
        "op": c.get("op") if c.get("op") is not None else c.get("operator"),
        "value_type": c.get("value_type", "absolute"),
        "value": c.get("value"),
    }
    if "source" in c and c["source"] is not None:
        out["source"] = c["source"]
    return out


def _normalize_pattern(r, default_species):
    """Нормализация старого паттерна к целевой схеме (D-034..D-041a)."""
    gr = r.get("graph_role")
    if gr == "middle":
        gr = "intermediate"

    tg = r.get("target_groups")  # null сохраняется (D-041a: null -> все группы)

    pc = r.get("prognosis_codes")
    if isinstance(pc, list) and len(pc) == 0:
        pc = None

    tp = r.get("therapeutic_protocol")
    if isinstance(tp, list):
        tp = {"supportive_care": tp}

    en = r.get("extraction_notes")
    if isinstance(en, list):
        en = "; ".join(str(x) for x in en)

    return {
        "pattern_code": r.get("pattern_code"),
        "name": r.get("name"),
        "rule_status": r.get("rule_status"),
        "source_priority": r.get("source_priority"),
        "target_species": r.get("target_species") or default_species,
        "target_groups": tg,
        "dim_range": r.get("dim_range"),
        "logic_operator": r.get("logic_operator", "AND"),
        "conditions": [_convert_condition(c) for c in r.get("conditions", [])],
        "conditions_soft": [_convert_condition(c) for c in r.get("conditions_soft", [])],
        "exclude_if": [_convert_condition(c) for c in r.get("exclude_if", [])],
        "sources": r.get("sources", []),
        "prognosis_codes": pc,
        "min_sample_size": r.get("min_sample_size"),
        "probability": r.get("probability"),
        "probability_source": r.get("probability_source"),
        "therapeutic_protocol": tp,
        "extraction_notes": en,
        "confidence_level": r.get("confidence_level"),
        "can_be_high_risk": r.get("can_be_high_risk"),
        "graph_role": gr,
    }


def _migrate_patterns(cfg, force):
    archive = Path(cfg["archive_path"])
    old_path = archive / "patterns_rules_engine_v1_7_0.json"
    new_path = resolve_path(cfg, "patterns_rules_engine")

    if not old_path.exists():
        print(f"[ERR] Не найден файл паттернов: {old_path}")
        return False
    if new_path.exists() and not force:
        print(f"[WARN] {new_path.name} уже существует (--force для перезаписи)")
        return True

    with open(old_path, "r", encoding="utf-8") as f:
        old = json.load(f)
    rules = old.get("pattern_rules", [])

    new_rules = [_normalize_pattern(r, cfg["defaults"]["species"]) for r in rules]

    write_json(new_path, {
        "version": "3.0",
        "migrated_from": old.get("version"),
        "pattern_rules": new_rules,
    })
    print(f"[OK] patterns_rules_engine.json: {len(new_rules)} правил (нормализовано)")
    return True


def _copy_graph(cfg, force):
    archive = Path(cfg["archive_path"])
    old_path = archive / "pathogenesis_graph.json"
    new_path = resolve_path(cfg, "pathogenesis_graph")

    if not old_path.exists():
        print(f"[ERR] Не найден файл графа: {old_path}")
        return False
    if new_path.exists() and not force:
        print(f"[WARN] {new_path.name} уже существует (--force для перезаписи)")
        return True

    with open(old_path, "r", encoding="utf-8") as f:
        graph = json.load(f)
    write_json(new_path, graph)
    print(f"[OK] pathogenesis_graph.json скопирован")
    return True


def _migrate_references(cfg, mapping, force):
    """D-046a: слияние полного v6.4 (70 аналитов, 21 группа) со старой reference_matrix.
    - v6.4 обновляет low/high/critical_*/unit (и добавляет новые аналиты).
    - school/species/clinical_*/extraction_notes сохраняются из старой матрицы.
    - D-046b: species=sheep для SHEEP_ALL.
    - без --force только отчёт, без записи.
    """
    old_path = _find_old_references(cfg)
    if old_path is None:
        return False
    new_path = resolve_path(cfg, "reference_matrix")

    # обратный маппинг: русское имя -> group_code
    reverse_map = {}
    for ru, code in mapping.items():
        if code:
            reverse_map[str(ru).strip()] = str(code).strip()

    # старая матрица -> {(analyte, group_code): row}
    old_rows = {}
    if new_path.exists():
        for r in read_jsonl(new_path):
            old_rows[(r.get("analyte"), r.get("group"))] = r
    print(f"[INFO] Старая reference_matrix: {len(old_rows)} строк")

    merged = dict(old_rows)
    updated = added = conflicts = skipped = 0
    for row in read_jsonl(old_path):
        analyte = row.get("analyte")
        ru_group = str(row.get("group", "")).strip()
        code = reverse_map.get(ru_group)
        if not code:
            skipped += 1
            continue
        key = (analyte, code)
        v64_fields = {
            "low": row.get("low"),
            "high": row.get("high"),
            "critical_low": row.get("critical_low"),
            "critical_high": row.get("critical_high"),
            "unit": row.get("unit"),
        }
        if key in old_rows:
            base = dict(old_rows[key])
            diffs = []
            for f, val in v64_fields.items():
                if val is not None and base.get(f) != val:
                    diffs.append(f"{f} {base.get(f)}→{val}")
                    base[f] = val
            if diffs:
                conflicts += 1
                base["extraction_notes"] = (
                    (base.get("extraction_notes") or "") + "; v6.4: " + ", ".join(diffs)
                ).strip("; ")
            merged[key] = base
            updated += 1
        else:
            merged[key] = {
                "analyte": analyte,
                "group": code,
                "school": cfg["defaults"]["school"],
                "species": "sheep" if code == "SHEEP_ALL" else cfg["defaults"]["species"],
                "low": row.get("low"),
                "high": row.get("high"),
                "clinical_low": row.get("clinical_low"),
                "clinical_high": row.get("clinical_high"),
                "critical_low": row.get("critical_low"),
                "critical_high": row.get("critical_high"),
                "unit": row.get("unit"),
                "extraction_notes": "added from v6.4 (D-046a)",
            }
            added += 1

    # D-046b: species=sheep для SHEEP_ALL (в т.ч. для старых строк)
    for k, r in merged.items():
        if r.get("group") == "SHEEP_ALL":
            r["species"] = "sheep"

    rows_out = list(merged.values())
    report = (
        f"v6.4: {old_path}\n"
        f"old: {len(old_rows)} | updated: {updated} | added: {added} | "
        f"conflicts: {conflicts} | skipped (no code): {skipped}\n"
        f"total: {len(rows_out)}\n"
    )
    report_path = new_path.with_name("_migration_report.txt")
    report_path.write_text(report, encoding="utf-8")
    print(report)
    print(f"[OK] отчёт: {report_path}")

    if not force:
        print("[INFO] без --force запись не выполнена (только отчёт). Добавьте --force для записи.")
        return True

    write_jsonl(new_path, rows_out)
    print(f"[OK] reference_matrix.jsonl: {len(rows_out)} строк (записано)")
    return True


def stage_migrate(cfg, force=False):
    suggested_path = resolve_path(cfg, "mapping_groups").with_name(
        "mapping_groups.suggested.json"
    )
    if not suggested_path.exists():
        print(f"[ERR] Нет {suggested_path.name}. Сначала --stage collect.")
        return 1

    with open(suggested_path, "r", encoding="utf-8") as f:
        mapping = json.load(f)

    empty = [g for g, code in mapping.items() if not code or not str(code).strip()]
    if empty:
        print(f"[ERR] Не заполнены коды для групп ({len(empty)}):")
        for g in empty:
            print(f"  - {g!r}")
        return 1

    mapping_path = resolve_path(cfg, "mapping_groups")
    if mapping_path.exists() and not force:
        print(f"[WARN] {mapping_path.name} уже существует (--force для перезаписи)")
    else:
        write_json(mapping_path, mapping)
        print(f"[OK] mapping_groups.json сохранен")

    ok = True
    ok = _migrate_patterns(cfg, force) and ok
    ok = _copy_graph(cfg, force) and ok
    ok = _migrate_references(cfg, mapping, force) and ok

    print("-" * 60)
    print("[DONE]" if ok else "[DONE WITH ERRORS]")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["collect", "migrate"], required=True)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    cfg = load_config()
    if args.stage == "collect":
        return stage_collect(cfg)
    return stage_migrate(cfg, force=args.force)


if __name__ == "__main__":
    sys.exit(main())