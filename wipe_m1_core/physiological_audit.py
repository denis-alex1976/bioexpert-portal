#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sys
import io
# Принудительная UTF-8 для консоли Windows
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import json
import re
import time
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Any
from collections import defaultdict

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

# ============================================================
# ПРОВЕРКА НА ГАЛЛЮЦИНАЦИИ
# ============================================================

HALLUCINATION_PATTERNS = [
    # Несуществующие сущности
    (r"печень\s+(синтезирует|вырабатывает|производит)\s+инсулин", "Инсулин синтезируется в поджелудочной железе, а не в печени"),
    (r"печень\s+(синтезирует|вырабатывает|производит)\s+кортизол", "Кортизол синтезируется в коре надпочечников, а не в печени"),
    (r"печень\s+(синтезирует|вырабатывает|производит)\s+альдостерон", "Альдостерон синтезируется в коре надпочечников, а не в печени"),
    (r"печень\s+вырабатывает\s+эритропоэтин", "Эритропоэтин вырабатывается в почках, а не в печени (у плода — да, у взрослого — нет)"),
    (r"печень\s+вырабатывает\s+ренин", "Ренин вырабатывается в почках, а не в печени"),
    
    # Неправильные ферменты
    (r"печень\s+содержит\s+амилазу", "Амилаза в основном вырабатывается в слюнных железах и поджелудочной железе"),
    (r"печень\s+содержит\s+липазу", "Липаза в основном вырабатывается в поджелудочной железе"),
    (r"печень\s+синтезирует\s+пепсин", "Пепсин вырабатывается в желудке, а не в печени"),
    
    # Неправильные процессы
    (r"глюконеогенез\s+происходит\s+в\s+митохондриях\s+и\s+цитоплазме", "Глюконеогенез происходит преимущественно в цитоплазме, частично в митохондриях — проверь уточнение"),
    (r"печень\s+синтезирует\s+гемоглобин", "Гемоглобин синтезируется в эритроцитах костного мозга, а не в печени (у плода — да, у взрослого — нет)"),
    (r"печень\s+синтезирует\s+лейкоциты", "Лейкоциты синтезируются в костном мозге, а не в печени"),
    
    # Неправильные гормоны
    (r"печень\s+синтезирует\s+тироксин", "Тироксин синтезируется в щитовидной железе, а не в печени"),
    (r"печень\s+синтезирует\s+эстроген", "Эстроген в основном синтезируется в яичниках, печень участвует в его метаболизме"),
]

# ============================================================
# ФИЗИОЛОГИЧЕСКАЯ ПРОВЕРКА
# ============================================================

def detect_hallucinations(text: str) -> List[Tuple[str, str]]:
    """Проверяет текст на наличие галлюцинаций"""
    if not text:
        return []
    
    issues = []
    for pattern, message in HALLUCINATION_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            issues.append((pattern, message))
    
    return issues

def is_physiologically_correct(mf: Dict) -> Tuple[bool, List[str]]:
    """Проверяет MF на физиологическую корректность"""
    issues = []
    name = mf.get('name', '')
    structure = mf.get('structure', '')
    function = mf.get('function', '')
    regulation = mf.get('regulation', '')
    development = mf.get('development', '')
    
    # Проверяем все поля на галлюцинации
    for field, text in [
        ('structure', structure),
        ('function', function),
        ('regulation', regulation),
        ('development', development)
    ]:
        if text:
            hallucination_issues = detect_hallucinations(text)
            for pattern, message in hallucination_issues:
                issues.append(f"[{field}] {message}: '{text[:50]}...'")
    
    # Проверка: печень не должна синтезировать инсулин
    if 'печень' in (name + structure + function).lower():
        if 'инсулин' in (name + structure + function).lower():
            if not re.search(r'регулируется\s+инсулином|инсулин\s+регулирует|инсулинозависимый', 
                           (structure + function).lower()):
                if not any(kw in (structure + function).lower() for kw in ['действие инсулина', 'сигнальный']):
                    issues.append("Печень НЕ синтезирует инсулин. Инсулин синтезируется в поджелудочной железе.")
    
    # Проверка: печень не должна синтезировать кортизол
    if 'печень' in (name + structure + function).lower():
        if 'кортизол' in (name + structure + function).lower():
            issues.append("Печень НЕ синтезирует кортизол. Кортизол синтезируется в коре надпочечников.")
    
    # Проверка: печень не должна синтезировать альдостерон
    if 'печень' in (name + structure + function).lower():
        if 'альдостерон' in (name + structure + function).lower():
            issues.append("Печень НЕ синтезирует альдостерон. Альдостерон синтезируется в коре надпочечников.")
    
    # Проверка: гемоглобин синтезируется в костном мозге, а не в печени (у взрослых)
    if 'гемоглобин' in (name + structure + function).lower():
        if not re.search(r'у\s+плода|эмбриональный|гемопоэз', (structure + function + development).lower()):
            issues.append("У взрослых гемоглобин синтезируется в костном мозге, а не в печени.")
    
    # Проверка: печень не вырабатывает эритропоэтин (у взрослых)
    if 'эритропоэтин' in (name + structure + function).lower():
        if not re.search(r'у\s+плода|эмбриональный', (structure + function + development).lower()):
            issues.append("У взрослых эритропоэтин вырабатывается в почках, а не в печени.")
    
    return len(issues) == 0, issues


# ============================================================
# АВТОИСПРАВЛЕНИЕ
# ============================================================

def auto_fix_mf(mf: Dict) -> Dict:
    """Автоматически исправляет физиологические ошибки в MF"""
    name = mf.get('name', '')
    structure = mf.get('structure', '')
    function = mf.get('function', '')
    regulation = mf.get('regulation', '')
    development = mf.get('development', '')
    
    # Исправляем: печень → синтезирует инсулин → регуляция
    if 'инсулин' in (structure + function).lower():
        if 'синтезирует' in (structure + function).lower() or 'вырабатывает' in (structure + function).lower():
            # Заменяем на правильную формулировку
            if 'печень' in (structure + function).lower():
                function = function.replace('инсулин', 'глюкозу').replace('синтезирует', 'регулируется')
                mf['function'] = function
                if not regulation:
                    mf['regulation'] = 'инсулин (регулирует метаболизм)'
    
    # Исправляем: гемоглобин в печени (у взрослых)
    if 'гемоглобин' in (structure + function).lower():
        if not re.search(r'у\s+плода|эмбриональный|гемопоэз', (structure + function + development).lower()):
            if 'печень' in (structure + function).lower():
                function = function.replace('синтезирует гемоглобин', 'метаболизирует гем')
                mf['function'] = function
                if not development:
                    mf['development'] = 'у плода выполняет гемопоэз, у взрослого — метаболизм гема'
    
    # Исправляем: кортизол в печени
    if 'кортизол' in (structure + function).lower():
        if 'синтезирует' in (structure + function).lower() or 'вырабатывает' in (structure + function).lower():
            function = function.replace('синтезирует кортизол', 'метаболизирует кортизол')
            mf['function'] = function
    
    # Добавляем стандартную регуляцию, если её нет
    if not regulation:
        if 'глюконеогенез' in name.lower() or 'глюконеогенез' in function.lower():
            mf['regulation'] = 'глюкагон, кортизол (стимулируют), инсулин (подавляет)'
        elif 'гликоген' in name.lower() or 'гликоген' in function.lower():
            mf['regulation'] = 'глюкагон, адреналин (стимулируют гликогенолиз), инсулин (стимулирует синтез)'
        elif 'кетогенез' in name.lower() or 'кетон' in name.lower():
            mf['regulation'] = 'глюкагон (стимулирует), инсулин (подавляет)'
        elif 'мочевина' in name.lower() or 'аммиак' in name.lower():
            mf['regulation'] = 'глюкагон (стимулирует), N-ацетилглутамат (активатор)'
        elif 'желчь' in name.lower() or 'желчные кислоты' in name.lower():
            mf['regulation'] = 'холестерин, желчные кислоты (обратная связь)'
        elif 'альбумин' in name.lower() or 'белок' in name.lower():
            mf['regulation'] = 'инсулин, гормон роста'
        else:
            mf['regulation'] = 'инсулин, глюкагон'
    
    return mf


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

def save_microfiles(file_path: Path, mfs: List[Dict]):
    with open(file_path, 'w', encoding='utf-8') as f:
        for mf in mfs:
            f.write(json.dumps(mf, ensure_ascii=False) + '\n')


# ============================================================
# ОСНОВНАЯ ФУНКЦИЯ
# ============================================================

def physiological_audit(mfs: List[Dict], auto_fix: bool = True) -> Dict:
    print("=" * 60)
    print("ФИЗИОЛОГИЧЕСКИЙ АУДИТ (AI) — v2.0")
    print("=" * 60)
    
    stats = {
        "total": len(mfs),
        "checked": 0,
        "problems_found": 0,
        "auto_fixed": 0,
        "needs_review": 0
    }
    
    results = []
    fixed_mfs = []
    
    # Проверяем только качественные MF
    quality_mfs = []
    for mf in mfs:
        filled = 0
        for field in ['structure', 'function', 'regulation']:
            if mf.get(field, '').strip():
                filled += 1
        if filled >= 2:
            quality_mfs.append(mf)
    
    print(f"[STATS] Проверяемых сущностей: {len(quality_mfs)}")
    print(f"[CONFIG] Автоисправление: {'ВКЛ' if auto_fix else 'ВЫКЛ'}")
    
    for mf in quality_mfs:
        name = mf.get('name', 'unknown')
        mf_id = mf.get('id', 'unknown')
        
        print(f"\n[SEARCH] [{mf_id}] {name}")
        
        is_correct, issues = is_physiologically_correct(mf)
        
        if not is_correct:
            stats["problems_found"] += len(issues)
            print(f"   [WARN] Найдено проблем: {len(issues)}")
            for issue in issues:
                print(f"      - {issue[:100]}...")
            
            if auto_fix:
                print(f"   [FIX] Исправление {name}...")
                mf = auto_fix_mf(mf)
                # Проверяем ещё раз
                is_correct_after, issues_after = is_physiologically_correct(mf)
                if is_correct_after:
                    stats["auto_fixed"] += 1
                    print(f"   [OK] {name} прошёл проверку")
                else:
                    stats["needs_review"] += 1
                    print(f"   [WARN] {name} требует ручной проверки (осталось {len(issues_after)} проблем)")
            else:
                stats["needs_review"] += 1
        else:
            print(f"   [OK] {name} прошёл проверку")
        
        fixed_mfs.append(mf)
        stats["checked"] += 1
    
    # Обновляем MF
    if auto_fix and stats["auto_fixed"] > 0:
        # Заменяем старые MF на исправленные
        mf_ids = {mf['id']: mf for mf in fixed_mfs}
        updated_mfs = []
        for mf in mfs:
            if mf.get('id') in mf_ids:
                updated_mfs.append(mf_ids[mf['id']])
            else:
                updated_mfs.append(mf)
        
        # Сохраняем
        backup_file = LIVER_DIR / "микрофайлы_до_физиологического_аудита.jsonl"
        if not backup_file.exists():
            save_microfiles(backup_file, mfs)
            print(f"\n[SAVE] Резервная копия: {backup_file}")
        
        save_microfiles(LIVER_DIR / "микрофайлы.jsonl", updated_mfs)
        print(f"[SAVE] Обновлено {stats['auto_fixed']} MF")
    
    print("\n" + "=" * 60)
    print("СТАТИСТИКА АУДИТА:")
    print("=" * 60)
    print(f"   Проверено: {stats['checked']}")
    print(f"   Найдено проблем: {stats['problems_found']}")
    print(f"   Автоисправлено: {stats['auto_fixed']}")
    print(f"   Требует ручной проверки: {stats['needs_review']}")
    
    return {
        "stats": stats,
        "results": results
    }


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
    
    result = physiological_audit(mfs, auto_fix=True)
    
    # Сохраняем отчёт
    report_file = LIVER_DIR / "reports" / "physiological_audit_report.json"
    report_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(report_file, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    
    print(f"\n[FILE] Отчёт сохранён: {report_file}")


if __name__ == "__main__":
    main()