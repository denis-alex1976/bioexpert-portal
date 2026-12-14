# m3_factory_sterilizer.py (v8.0_DYNAMIC_ETALON)
import json
import os
import re
import sys
from pathlib import Path

# v7.0: Интеграция FilterManager
from filter_manager import get_filter_manager

# v8.0: Интеграция DynamicEtalon
from dynamic_etalon import DynamicEtalon

# v6.0: FORBIDDEN_PAIRS_M3 — ручной список абсурдных пар
FORBIDDEN_PAIRS_M3 = {
    ("глюкоза", "оэ"), ("глюкоза", "са"), ("глюкоза", "белок"),
    ("треонин", "биотин"), ("треонин", "витамин d"),
    ("аминокислоты", "трипсин"), ("аминокислоты", "пепсин"),
    ("медь", "медь (cu"), ("цинк", "цинк (zn"),
    ("ацетил-коа", "а, ме"), ("ацетил-коа", "метионин")
}

# v6.0: FORBIDDEN_UNITS_SET
FORBIDDEN_UNITS_SET = {
    "г", "мг", "мкг", "кг", "л", "мл", "м.е.", "ме", "кое",
    "мдж", "ккал", "%", "+", "-", "сут", "мес", "нед", "дн", "день", "час"
}


def load_calibration_standard():
    calib_path = Path(__file__).parent / "pipeline_calibration_standard.json"
    if not calib_path.exists():
        return []
    
    with open(calib_path, "r", encoding="utf-8") as f:
        calib = json.load(f)
    
    return calib.get("M3_STAGE_INPUT", {}).get("edges", [])


def load_actual_edges(liver_dir):
    edges_path = liver_dir / "рёбра_графа_печени.jsonl"
    if not edges_path.exists():
        return []
    
    edges = []
    with open(edges_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                edges.append(json.loads(line))
    
    return edges


def load_level_map(base_dir):
    level_map = {}
    calib_path = base_dir / "pipeline_calibration_standard.json"
    if calib_path.exists():
        with open(calib_path, "r", encoding="utf-8") as f:
            calib = json.load(f)
        for mf in calib.get("M2_STAGE_INPUT", {}).get("microfiles", []):
            name_key = mf.get("entity_subject", "").lower().strip()
            level = mf.get("system_level", "")
            if name_key and level:
                level_map[name_key] = level
    return level_map


def load_direction_rules(base_dir):
    rules_path = base_dir / "predicate_direction_rules.json"
    if not rules_path.exists():
        return None
    with open(rules_path, "r", encoding="utf-8") as f:
        return json.load(f)


def normalize_name(name: str) -> str:
    n = str(name).lower().strip()
    n = re.sub(r'\s*\(.*$', '', n)
    return n.strip()


def check_self_loops(edge):
    src = edge.get("source", "").lower().strip()
    tgt = edge.get("target", "").lower().strip()
    return src == tgt


def check_stem_self_loops(edge):
    src = normalize_name(edge.get("source", ""))
    tgt = normalize_name(edge.get("target", ""))
    if not src or not tgt:
        return False
    return src == tgt


def check_forbidden_pair(edge):
    src = edge.get("source", "").lower().strip()
    tgt = edge.get("target", "").lower().strip()
    return (src, tgt) in FORBIDDEN_PAIRS_M3 or (tgt, src) in FORBIDDEN_PAIRS_M3


def check_target_unit(edge):
    tgt = edge.get("target", "").lower().strip()
    return tgt in FORBIDDEN_UNITS_SET


def check_part_of_direction(edge):
    """Проверяет направление part_of."""
    pred = edge.get("relationship_type", "").lower().strip()
    
    if pred != "part_of":
        return True
    
    fm = get_filter_manager()
    
    src = edge.get("source", "").lower().strip()
    tgt = edge.get("target", "").lower().strip()
    
    # 1. Точное совпадение
    if src == tgt:
        return False
    
    # 2. Синонимы (RU/EN)
    src_canon = fm.resolve_synonym(src)
    tgt_canon = fm.resolve_synonym(tgt)
    if src_canon == tgt_canon:
        return False
    
    # 3. Орган/ткань не может быть частью молекулы
    large_entities = {
        "печень", "liver", "кровь", "blood", "плазма", "plasma",
        "гепатоцит", "hepatocyte"
    }
    if src in large_entities and tgt not in large_entities:
        return False
    
    return True


def check_predicate_validity(edge):
    allowed_predicates = {
        "synthesizes", "substrate_for", "activates", "inhibits",
        "transports", "produces", "part_of", "causes",
        "синтезирует", "субстрат_для", "активирует", "ингибирует",
        "транспортирует", "производит", "часть_чего", "вызывает"
    }
    pred = edge.get("relationship_type", "").lower().strip()
    return pred in allowed_predicates


def check_level_validity(edge, level_map, rules):
    src = edge.get("source", "").lower().strip()
    tgt = edge.get("target", "").lower().strip()
    pred = edge.get("relationship_type", "").lower().strip()
    
    src_level = level_map.get(src, "unknown")
    tgt_level = level_map.get(tgt, "unknown")
    
    if src_level == "unknown" or tgt_level == "unknown":
        return True
    
    if not rules:
        return True
    
    for exc in rules.get("exceptions", []):
        if (exc.get("source", "").lower() == src and
            exc.get("target", "").lower() == tgt and
            exc.get("allowed_predicate", "").lower() == pred):
            return True
    
    pred_rules = rules.get("predicate_directions", {}).get(pred)
    if not pred_rules:
        return True
    
    allowed_src = pred_rules.get("source_levels", [])
    allowed_tgt = pred_rules.get("target_levels", [])
    
    if src_level not in allowed_src:
        return False
    if tgt_level not in allowed_tgt:
        return False
    
    return True


def sterilize(edges, level_map=None, direction_rules=None):
    """v7.0: Стерилизация + самообучение через FilterManager."""
    
    fm = get_filter_manager()
    
    accepted = []
    rejected = {
        "self_loops": [],
        "stem_self_loops": [],
        "duplicates": [],
        "inversions": [],
        "invalid_predicates": [],
        "level_violations": [],
        "forbidden_pairs": [],
        "target_units": []
    }
    
    seen_edges = set()
    all_edges = set()
    
    for edge in edges:
        src = edge.get("source", "").lower().strip()
        tgt = edge.get("target", "").lower().strip()
        
        # v7.0: Проверка через FilterManager (learned forbidden pairs)
        if fm.check_forbidden_pair(src, tgt):
            rejected["forbidden_pairs"].append(edge)
            continue
        
        if check_stem_self_loops(edge):
            fm.log_rejection("M3", (src, tgt), "forbidden_pair")
            rejected["stem_self_loops"].append(edge)
            continue
        
        if check_self_loops(edge):
            fm.log_rejection("M3", (src, tgt), "forbidden_pair")
            rejected["self_loops"].append(edge)
            continue
        
        if check_target_unit(edge):
            fm.log_rejection("M3", (src, tgt), "forbidden_pair")
            rejected["target_units"].append(edge)
            continue

        if not check_part_of_direction(edge):
            fm.log_rejection("M3", (src, tgt), "forbidden_pair")
            rejected["forbidden_pairs"].append(edge)
            continue
        
        pred = edge.get("relationship_type", "").lower().strip()
        edge_key = (src, tgt, pred)
        inv_key = (tgt, src, pred)
        
        if edge_key in seen_edges:
            rejected["duplicates"].append(edge)
            all_edges.add(edge_key)
            continue
        
        if inv_key in all_edges:
            rejected["inversions"].append(edge)
            all_edges.add(edge_key)
            continue
        
        if not check_predicate_validity(edge):
            rejected["invalid_predicates"].append(edge)
            all_edges.add(edge_key)
            continue
        
        if level_map and direction_rules:
            if not check_level_validity(edge, level_map, direction_rules):
                fm.log_rejection("M3", (src, tgt), "forbidden_pair")
                rejected["level_violations"].append(edge)
                all_edges.add(edge_key)
                continue
        
        seen_edges.add(edge_key)
        all_edges.add(edge_key)
        accepted.append(edge)
    
    # v7.0: Сохранение обученной базы
    fm.save()
    
    return accepted, rejected


def compute_f1_score(calibration_edges, actual_edges):
    calib_unique = set()
    inversion_table = {
        "produces": "part_of",
        "synthesizes": "substrate_for"
    }
    
    for edge in calibration_edges:
        cat = edge.get("expected_category", "")
        
        if cat in ["DUP", "T1", "I2"]:
            continue
        
        src = edge.get("source", "").lower().strip()
        tgt = edge.get("target", "").lower().strip()
        pred = edge.get("relationship_type", "").lower().strip()
        
        if cat == "I1":
            if pred in inversion_table:
                src, tgt = tgt, src
                pred = inversion_table[pred]
        
        key = (src, tgt, pred)
        calib_unique.add(key)
    
    actual_set = set()
    for edge in actual_edges:
        key = (
            edge.get("source", "").lower().strip(),
            edge.get("target", "").lower().strip(),
            edge.get("relationship_type", "").lower().strip()
        )
        actual_set.add(key)
    
    tp = len(calib_unique & actual_set)
    fp = len(actual_set - calib_unique)
    fn = len(calib_unique - actual_set)
    
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    
    return {
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": precision,
        "recall": recall,
        "f1_score": f1,
        "total_unique_calibration": len(calib_unique),
        "total_actual_unique": len(actual_set)
    }


def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
    LIVER_DIR = LIVER_DIR.resolve()
    
    FACTORY_MODE = os.environ.get("GLOBAL_FACTORY_MODE", "CALIBRATION").upper().strip()
    
    print("=" * 70)
    print(f"ОТК ЦЕХА М3: СТЕРИЛИЗАЦИЯ РЁБЕР (v8.0_DYNAMIC_ETALON) [{FACTORY_MODE}]")
    print("=" * 70)
    
    # v8.0: Инициализация DynamicEtalon
    etalon = DynamicEtalon()
    print(f"[INFO] Динамический эталон: v{etalon.active_version:03d}, рёбер: {len(etalon.active_edges)}")
    
    calibration_edges = etalon.active_edges if etalon.active_edges else load_calibration_standard()
    print(f"[INFO] Калибровочный эталон: {len(calibration_edges)} рёбер")
    
    actual_edges = load_actual_edges(LIVER_DIR)
    print(f"[INFO] Фактические рёбра: {len(actual_edges)} рёбер")
    
    if not actual_edges:
        print("[ERROR] Нет рёбер для проверки!")
        return
    
    level_map = load_level_map(BASE_DIR)
    direction_rules = load_direction_rules(BASE_DIR)
    print(f"[INFO] Карта уровней: {len(level_map)} сущностей")
    
    accepted, rejected = sterilize(actual_edges, level_map, direction_rules)
    
    total_rejected = sum(len(v) for v in rejected.values())
    
    print(f"\n[RESULT] Принято рёбер: {len(accepted)}")
    print(f"[RESULT] Отклонено рёбер: {total_rejected}")
    print(f"  - Self-loops: {len(rejected['self_loops'])}")
    print(f"  - Stem self-loops: {len(rejected['stem_self_loops'])}")
    print(f"  - Дубликаты: {len(rejected['duplicates'])}")
    print(f"  - Инверсии: {len(rejected['inversions'])}")
    print(f"  - Невалидные предикаты: {len(rejected['invalid_predicates'])}")
    print(f"  - Нарушения уровней: {len(rejected['level_violations'])}")
    print(f"  - Запрещённые пары: {len(rejected['forbidden_pairs'])}")
    print(f"  - Target-единицы: {len(rejected['target_units'])}")
    part_of_rejected = len([e for e in rejected['forbidden_pairs'] if e.get('relationship_type', '').lower() == 'part_of'])
    print(f"  - Неверное направление part_of: {part_of_rejected}")
    
    # v8.0: Spot-Check — если есть API и рёбра
    spot_result = None
    if accepted and etalon.client:
        print(f"\n[SPOT-CHECK] Выборка {min(20, len(accepted))} рёбер...")
        spot_result = etalon.spot_check(accepted)
        print(f"  Валидность: {spot_result['ratio']:.0%} ({spot_result['valid']}/{spot_result['total']})")
        
        SPOT_CHECK_THRESHOLD = 0.75
        if spot_result["ratio"] < SPOT_CHECK_THRESHOLD:
            print(f"[DIRTY_STREAM] Валидность {spot_result['ratio']*100:.0f}% < {SPOT_CHECK_THRESHOLD*100:.0f}% — БЛОКИРОВКА ОБНОВЛЕНИЯ")
            print(f"  Рёбра отправлены на ручную модерацию.")
            
            # Сохранить отчёт для анализа
            report = {
                "total_input": len(actual_edges),
                "accepted": len(accepted),
                "rejected": {k: len(v) for k, v in rejected.items()},
                "spot_check": spot_result,
                "status": "DIRTY_STREAM"
            }
            report_path = BASE_DIR / "m3_otc_report.json"
            with open(report_path, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
            print(f"[INFO] Отчёт сохранён: {report_path.name}")
            
            sys.exit(1)
    else:
        print(f"\n[SPOT-CHECK] Пропущен (нет API или рёбер)")
    
    # v8.0: Sanity Check — проверка констант
    sanity_result = etalon.sanity_check(accepted)
    print(f"\n[SANITY CHECK] Констант найдено: {sanity_result['found_constants']}/{sanity_result['total_constants']}")
    
    if not sanity_result["passed"]:
        print(f"[SANITY_CHECK_FAIL] Отсутствуют константы:")
        for src, pred, tgt in sanity_result["missing_constants"][:5]:
            print(f"  ❌ {src} → {pred} → {tgt}")
        print(f"  ROLLBACK к v{etalon.active_version:03d}")
        etalon.rollback()
        sys.exit(1)
    
    # Сохранение стерилизованных рёбер
    sterilized_path = LIVER_DIR / "рёбра_графа_печени_sterile.jsonl"
    with open(sterilized_path, "w", encoding="utf-8") as f:
        for edge in accepted:
            f.write(json.dumps(edge, ensure_ascii=False) + "\n")
    
    print(f"\n[INFO] Стерилизованные рёбра сохранены: {sterilized_path.name}")
    
    # v8.0: Commit обновления эталона
    if spot_result and spot_result["ratio"] >= 0.75:
        print(f"\n[COMMIT] Обновление эталона v{etalon.active_version:03d} → v{etalon.active_version + 1:03d}...")
        etalon.commit_update(accepted, spot_result["ratio"])
        print(f"  Новый эталон: v{etalon.active_version:03d}, рёбер: {len(accepted)}")
        print(f"  Хэш: {etalon.active_hash[:16]}...")
    
    if FACTORY_MODE == "PRODUCTION":
        print("\n" + "=" * 70)
        print("ОТК ЦЕХА М3: БОЕВОЙ РЕЖИМ (ДАННЫЕ ЗАПЕЧАТАНЫ)")
        print("=" * 70)
        print(f"  Боевой граф: {len(accepted)} рёбер сохранено.")
        print("\n[STATUS] PASS")
        print("=" * 70)
        sys.exit(0)
    
    f1_metrics = compute_f1_score(calibration_edges, accepted)
    
    print(f"\n[МЕТРИКИ]")
    print(f"  True Positives: {f1_metrics['true_positives']}")
    print(f"  False Positives: {f1_metrics['false_positives']}")
    print(f"  False Negatives: {f1_metrics['false_negatives']}")
    print(f"  Precision: {f1_metrics['precision']:.3f}")
    print(f"  Recall: {f1_metrics['recall']:.3f}")
    print(f"  F1-Score: {f1_metrics['f1_score']:.3f}")
    
    if f1_metrics['f1_score'] >= 0.95:
        status = "PASS"
    elif f1_metrics['f1_score'] >= 0.75:
        status = "WARN"
    else:
        status = "FAIL"
    
    print(f"\n[STATUS] {status}")
    
    report = {
        "total_input": len(actual_edges),
        "accepted": len(accepted),
        "rejected": {k: len(v) for k, v in rejected.items()},
        "spot_check": spot_result,
        "sanity_check": sanity_result,
        "etalon_version": etalon.active_version,
        "f1_metrics": f1_metrics,
        "status": status
    }
    
    report_path = BASE_DIR / "m3_otc_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    
    print(f"[INFO] Отчёт ОТК сохранён: {report_path.name}")


if __name__ == "__main__":
    main()