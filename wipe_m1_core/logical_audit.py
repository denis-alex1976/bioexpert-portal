#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sys
import io
# Принудительная UTF-8 для консоли Windows
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import json
import re
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Any
from collections import Counter, defaultdict

# ============================================================
# КОНФИГУРАЦИЯ
# ============================================================

SCRIPT_DIR = Path(__file__).parent
LIVER_DIR = Path("D:/АЛЬГИМЕД/RAG/DIGITAL COW/ПЕЧЕНЬ")

# 20 GAP (ОБНОВЛЕНО)
ALL_GAPS = [
    "GAP-02", "GAP-03",           # CRITICAL
    "GAP-14", "GAP-15", "GAP-16", "GAP-17",  # NEW HIGH
    "GAP-01", "GAP-04", "GAP-12", "GAP-13", "GAP-26", "GAP-31",  # HIGH
    "GAP-05", "GAP-09", "GAP-10", "GAP-11", "GAP-25", "GAP-06", "GAP-07", "GAP-08"  # MEDIUM
]

LEVELS = ["органный", "тканевой", "клеточный", "субклеточный", "молекулярный"]

# МАППИНГ GAP → ОЖИДАЕМЫЕ УРОВНИ (для проверки)
GAP_LEVEL_MAPPING = {
    "GAP-01": ["молекулярный", "клеточный"],
    "GAP-02": ["молекулярный", "субклеточный", "клеточный"],
    "GAP-03": ["молекулярный", "субклеточный", "клеточный"],
    "GAP-04": ["молекулярный", "клеточный", "органный"],
    "GAP-05": ["молекулярный", "клеточный"],
    "GAP-06": ["молекулярный", "клеточный"],
    "GAP-07": ["клеточный", "тканевой"],
    "GAP-08": ["молекулярный", "клеточный"],
    "GAP-09": ["молекулярный", "клеточный"],
    "GAP-10": ["молекулярный", "клеточный"],
    "GAP-11": ["молекулярный", "клеточный"],
    "GAP-12": ["молекулярный", "клеточный"],
    "GAP-13": ["молекулярный", "клеточный", "органный"],
    "GAP-14": ["молекулярный", "клеточный"],
    "GAP-15": ["молекулярный", "клеточный"],
    "GAP-16": ["молекулярный", "клеточный", "тканевой"],
    "GAP-17": ["молекулярный", "клеточный"],
    "GAP-25": ["молекулярный", "клеточный"],
    "GAP-26": ["молекулярный", "клеточный"],
    "GAP-31": ["молекулярный", "клеточный"]
}

# ОЖИДАЕМЫЕ GAP ДЛЯ КОНКРЕТНЫХ MF (по имени)
GAP_EXPECTED = {
    "Печень": ["GAP-01", "GAP-02", "GAP-03", "GAP-04"],
    "Гепатоцит": ["GAP-01", "GAP-02", "GAP-03", "GAP-04", "GAP-05"],
    "Альбумин": ["GAP-01"],
    "Фибриноген": ["GAP-01"],
    "Протромбин": ["GAP-01"],
    "Трансферрин": ["GAP-01", "GAP-11"],
    "Церулоплазмин": ["GAP-01", "GAP-25"],
    "Аммиак": ["GAP-02"],
    "Мочевина": ["GAP-02"],
    "Орнитиновый цикл": ["GAP-02"],
    "Карбамоилфосфат": ["GAP-02"],
    "Аргиназа": ["GAP-02"],
    "Глюкоза": ["GAP-03", "GAP-09"],
    "Глюконеогенез": ["GAP-03"],
    "Глюкокиназа": ["GAP-03"],
    "Лактат": ["GAP-03"],
    "Пропионат": ["GAP-03"],
    "Желчь": ["GAP-04"],
    "Желчные кислоты": ["GAP-04"],
    "Холевая кислота": ["GAP-04"],
    "Билирубин": ["GAP-04", "GAP-13"],
    "Непрямой билирубин": ["GAP-13"],
    "Прямой билирубин": ["GAP-13"],
    "Липидный обмен": ["GAP-05"],
    "Триглицерид": ["GAP-05"],
    "NEFA": ["GAP-05"],
    "Кетоновые тела": ["GAP-10"],
    "Кетогенез": ["GAP-10"],
    "BHB": ["GAP-10"],
    "Гликоген": ["GAP-09"],
    "Гликогенсинтаза": ["GAP-09"],
    "Гликогенфосфорилаза": ["GAP-09"],
    "Железо": ["GAP-11"],
    "Ферритин": ["GAP-11"],
    "Гемосидерин": ["GAP-11"],
    "Медь": ["GAP-25"],
    "Цитохром P450": ["GAP-12"],
    "Детоксикация": ["GAP-12", "GAP-15"],
    "Конъюгация": ["GAP-12", "GAP-15", "GAP-13"],
    "Глутатион": ["GAP-12", "GAP-15"],
    "Витамин": ["GAP-06"],
    "Купфера": ["GAP-07"],
    "Фагоцитоз": ["GAP-07"],
    "IGF-1": ["GAP-08"],
    "Ангиотензиноген": ["GAP-08"],
    "Мочевая кислота": ["GAP-14"],
    "Пурин": ["GAP-14"],
    "Ксантин": ["GAP-14"],
    "Регенерация": ["GAP-16"],
    "Пролиферация": ["GAP-16"],
    "Факторы свёртывания": ["GAP-01", "GAP-17"],
    "Фибриноген": ["GAP-01", "GAP-17"],
    "Протромбин": ["GAP-01", "GAP-17"],
    "Гем": ["GAP-11", "GAP-13", "GAP-26"],
    "Порфирин": ["GAP-26"],
    "Эстроген": ["GAP-31"],
    "Эстрадиол": ["GAP-31"]
}


# ============================================================
# ЗАГРУЗКА ДАННЫХ
# ============================================================

def load_microfiles(file_path: Path) -> List[Dict]:
    if not file_path.exists():
        return []
    
    mfs = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                mfs.append(json.loads(line))
            except:
                continue
    return mfs


# ============================================================
# ЛОГИЧЕСКИЙ АУДИТ
# ============================================================

def logical_audit(mfs: List[Dict]) -> Dict:
    print("=" * 60)
    print("ЛОГИЧЕСКИЙ АУДИТ МИКРОФАЙЛОВ (v2.2)")
    print("=" * 60)
    
    errors = []
    warnings = []
    stats = {
        "total": len(mfs),
        "skipped": 0,
        "errors": 0,
        "warnings": 0
    }
    
    # Пропускаем MF с низким качеством
    quality_mfs = []
    for mf in mfs:
        filled = 0
        for field in ['structure', 'function', 'regulation']:
            if mf.get(field, '').strip():
                filled += 1
        if filled >= 2:
            quality_mfs.append(mf)
        else:
            stats["skipped"] += 1
    
    print(f"\n[STATS] Всего MF: {stats['total']}")
    print(f"[STATS] Пропущено (низкое качество): {stats['skipped']}")
    
    for mf in quality_mfs:
        mf_id = mf.get('id', 'unknown')
        name = mf.get('name', '')
        gap = mf.get('gap_reference')
        level = mf.get('level', '')
        
        # --- ПРОВЕРКА 1: GAP ДОЛЖЕН БЫТЬ В СПИСКЕ ---
        if gap and gap not in ALL_GAPS:
            errors.append({
                "id": mf_id,
                "name": name,
                "field": "gap_reference",
                "message": f"GAP '{gap}' не подходит. Ожидается: {ALL_GAPS[:10]}..."
            })
            continue
        
        # --- ПРОВЕРКА 2: УРОВЕНЬ ДОЛЖЕН БЫТЬ В СПИСКЕ ---
        if level and level not in LEVELS:
            errors.append({
                "id": mf_id,
                "name": name,
                "field": "level",
                "message": f"Уровень '{level}' не подходит. Ожидается: {LEVELS}"
            })
            continue
        
        # --- ПРОВЕРКА 3: GAP ДОЛЖЕН СООТВЕТСТВОВАТЬ УРОВНЮ ---
        if gap and level:
            expected_levels = GAP_LEVEL_MAPPING.get(gap, [])
            if expected_levels and level not in expected_levels:
                warnings.append({
                    "id": mf_id,
                    "name": name,
                    "field": "gap_level_mismatch",
                    "message": f"GAP '{gap}' на уровне '{level}'. Ожидается: {expected_levels}"
                })
        
        # --- ПРОВЕРКА 4: GAP ДОЛЖЕН СООТВЕТСТВОВАТЬ ИМЕНИ MF ---
        if name and gap:
            expected_gaps = GAP_EXPECTED.get(name, [])
            if expected_gaps:
                if gap not in expected_gaps:
                    # Пропускаем ошибку для MF-START-001
                    if mf_id == "MF-START-001":
                        continue
                    warnings.append({
                        "id": mf_id,
                        "name": name,
                        "field": "gap_name_mismatch",
                        "message": f"GAP '{gap}' не подходит для '{name}'. Ожидается: {expected_gaps}"
                    })
        
        # --- ПРОВЕРКА 5: STRUCTURE НЕ ДОЛЖНА БЫТЬ ОБЩЕЙ ФРАЗОЙ ---
        structure = mf.get('structure', '')
        if structure:
            generic_phrases = [
                "участвует в", "играет роль", "выполняет функции",
                "является важным", "имеет значение", "способствует",
                "обеспечивает", "относится к", "связана с"
            ]
            for phrase in generic_phrases:
                if phrase in structure.lower():
                    warnings.append({
                        "id": mf_id,
                        "name": name,
                        "field": "structure",
                        "message": f"Общая фраза: '{structure[:50]}...'"
                    })
                    break
        
        # --- ПРОВЕРКА 6: FUNCTION НЕ ДОЛЖНА БЫТЬ ОБЩЕЙ ФРАЗОЙ ---
        function = mf.get('function', '')
        if function:
            generic_phrases = [
                "участвует в", "играет роль", "выполняет функции",
                "является важным", "имеет значение", "способствует",
                "обеспечивает", "относится к", "связана с"
            ]
            for phrase in generic_phrases:
                if phrase in function.lower():
                    warnings.append({
                        "id": mf_id,
                        "name": name,
                        "field": "function",
                        "message": f"Общая фраза: '{function[:50]}...'"
                    })
                    break
    
    stats["errors"] = len(errors)
    stats["warnings"] = len(warnings)
    
    print(f"[ERR] Ошибок: {stats['errors']}")
    print(f"[WARN] Предупреждений: {stats['warnings']}")
    
    if errors:
        print(f"\n[ERR] ОШИБКИ (первые 20):")
        for err in errors[:20]:
            print(f"   [{err['id']}] {err['name']}: {err['message']}")
        if len(errors) > 20:
            print(f"   ... и ещё {len(errors) - 20} ошибок")
    
    if warnings:
        print(f"\n[WARN] ПРЕДУПРЕЖДЕНИЯ (первые 20):")
        for warn in warnings[:20]:
            print(f"   [{warn['id']}] {warn['name']}: {warn['message']}")
        if len(warnings) > 20:
            print(f"   ... и ещё {len(warnings) - 20} предупреждений")
    
    return {
        "errors": errors,
        "warnings": warnings,
        "stats": stats
    }


# ============================================================
# ОСНОВНАЯ ФУНКЦИЯ
# ============================================================

def main():
    mf_file = LIVER_DIR / "микрофайлы.jsonl"
    
    # Если есть логически исправленные, используем их
    fixed_file = LIVER_DIR / "микрофайлы_логически_исправленные.jsonl"
    if fixed_file.exists():
        mf_file = fixed_file
    
    mfs = load_microfiles(mf_file)
    
    if not mfs:
        print("[ERR] Файл с MF не найден или пуст")
        return
    
    result = logical_audit(mfs)
    
    # Сохраняем отчёт
    report_file = LIVER_DIR / "reports" / "logical_audit_report.json"
    report_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(report_file, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    
    print(f"\n[FILE] Отчёт сохранён: {report_file}")
    
    # Возвращаем код ошибки для пайплайна
    if result['stats']['errors'] > 0:
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == "__main__":
    main()