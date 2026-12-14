#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
QUALITY_LOOP.PY
Автоматический цикл качества MF.
Версия 2.0 — добавлена привязка к GAP.

Шаги:
1. Дедупликация ID
2. Привязка к GAP
3. Коррекция уровней
4. Заполнение пустых полей
5. Проверка связей
6. Итоговый отчёт

Запуск: python quality_loop.py
"""

import json
import subprocess
import sys
from pathlib import Path
from datetime import datetime
from collections import Counter

SCRIPT_DIR = Path(__file__).parent
MF_FILE = Path(r'D:\АЛЬГИМЕД\RAG\DIGITAL COW\ПЕЧЕНЬ\микрофайлы.jsonl')
LINKS_FILE = Path(r'D:\АЛЬГИМЕД\RAG\DIGITAL COW\ПЕЧЕНЬ\связи.jsonl')


def load_mfs():
    mfs = []
    if MF_FILE.exists():
        with open(MF_FILE, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        mfs.append(json.loads(line))
                    except:
                        continue
    return mfs


def load_links():
    links = []
    if LINKS_FILE.exists():
        with open(LINKS_FILE, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        links.append(json.loads(line))
                    except:
                        continue
    return links


def check_duplicates(mfs):
    ids = [mf.get('id') for mf in mfs]
    dup_count = len(ids) - len(set(ids))
    return dup_count


def check_levels(mfs):
    levels = Counter(mf.get('level', 'unknown') for mf in mfs)
    return levels


def check_fields(mfs):
    total = len(mfs)
    struct = sum(1 for mf in mfs if mf.get('structure'))
    reg = sum(1 for mf in mfs if mf.get('regulation'))
    dev = sum(1 for mf in mfs if mf.get('development'))
    return {
        'structure': f'{struct}/{total}',
        'regulation': f'{reg}/{total}',
        'development': f'{dev}/{total}',
    }


def check_links(links, mfs):
    mf_ids = {mf.get('id') for mf in mfs}
    invalid = 0
    for link in links:
        source = link.get('from', link.get('source', ''))
        target = link.get('to', link.get('target', ''))
        if source not in mf_ids or target not in mf_ids:
            invalid += 1
    return invalid


def print_report(mfs, links):
    print(f"\n{'='*60}")
    print(f"  ОТЧЁТ КАЧЕСТВА MF")
    print(f"{'='*60}")
    print(f"  Дата: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*60}")
    
    print(f"\n  1. КОЛИЧЕСТВО:")
    print(f"     MF: {len(mfs)}")
    print(f"     Связей: {len(links)}")
    
    print(f"\n  2. ДУБЛИКАТЫ:")
    dups = check_duplicates(mfs)
    print(f"     Дублей ID: {dups}")
    
    print(f"\n  3. УРОВНИ:")
    levels = check_levels(mfs)
    for level, count in levels.most_common():
        print(f"     {level}: {count}")
    
    print(f"\n  4. ЗАПОЛНЕННОСТЬ:")
    fields = check_fields(mfs)
    print(f"     structure: {fields['structure']}")
    print(f"     regulation: {fields['regulation']}")
    print(f"     development: {fields['development']}")
    
    print(f"\n  5. СВЯЗИ:")
    invalid = check_links(links, mfs)
    print(f"     Всего: {len(links)}")
    print(f"     Невалидных: {invalid}")
    
    print(f"\n{'='*60}")
    
    print(f"\n  РЕКОМЕНДАЦИИ:")
    if dups > 0:
        print(f"  → Запустить дедупликацию: python fix_duplicate_ids.py")
    if invalid > 0:
        print(f"  → Исправить невалидные связи")
    
    levels = check_levels(mfs)
    if levels.get('органный', 0) > 10:
        print(f"  → Много органного уровня — запустить коррекцию: python fix_levels.py")
    
    fields = check_fields(mfs)
    if '0/' in fields['regulation'] or '0/' in fields['development']:
        print(f"  → Заполнить пустые поля: python fill_mf_fields.py")
    
    print(f"{'='*60}\n")


def main():
    print("=" * 60)
    print("  QUALITY LOOP — АВТОМАТИЧЕСКИЙ ЦИКЛ КАЧЕСТВА")
    print("=" * 60)
    
    mfs = load_mfs()
    links = load_links()
    
    if not mfs:
        print("[ERROR] База пуста — нет MF")
        return
    
    print_report(mfs, links)
    
    print("[INFO] Автоматические исправления...")
    
    # 1. Дедупликация
    dups = check_duplicates(mfs)
    if dups > 0:
        print("  [1] Дедупликация...")
        subprocess.run([sys.executable, str(SCRIPT_DIR / 'fix_duplicate_ids.py')])
    
    # 2. Привязка к GAP
    print("  [2] Привязка к GAP...")
    subprocess.run([sys.executable, str(SCRIPT_DIR / 'assign_gap.py')])
    
    # 3. Коррекция уровней
    print("  [3] Коррекция уровней...")
    subprocess.run([sys.executable, str(SCRIPT_DIR / 'fix_levels.py')])
    
    # 4. Заполнение полей
    mfs = load_mfs()
    fields = check_fields(mfs)
    if '0/' in fields['regulation'] or '0/' in fields['development']:
        print("  [4] Заполнение полей...")
        subprocess.run([sys.executable, str(SCRIPT_DIR / 'fill_mf_fields.py')])
    
    # Финальный отчёт
    mfs = load_mfs()
    links = load_links()
    print(f"\n[OK] Цикл качества завершён")
    print_report(mfs, links)


if __name__ == '__main__':
    main()