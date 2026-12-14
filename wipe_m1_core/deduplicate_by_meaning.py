#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
DEDUPLICATE_BY_MEANING.PY
Дедупликация микрофайлов по смыслу (v2.0 — КАЧЕСТВЕННАЯ)
"""

import json
import os
from difflib import SequenceMatcher
from pathlib import Path
from collections import defaultdict

LIVER_DIR = Path("D:/АЛЬГИМЕД/RAG/DIGITAL COW/ПЕЧЕНЬ")
MICROFILES_FILE = LIVER_DIR / "микрофайлы.jsonl"
BACKUP_FILE = LIVER_DIR / "микрофайлы_backup.jsonl"
OUTPUT_FILE = LIVER_DIR / "микрофайлы_уникальные.jsonl"

SIMILARITY_THRESHOLD = 0.8

def is_quality_mf(mf: dict) -> bool:
    filled = 0
    for field in ['structure', 'function', 'regulation']:
        if mf.get(field, '').strip():
            filled += 1
    return filled >= 2

def load_microfiles(filepath: Path) -> list:
    if not filepath.exists():
        print(f"❌ Файл не найден: {filepath}")
        return []
    mfs = []
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                try:
                    mfs.append(json.loads(line))
                except:
                    pass
    return mfs

def save_microfiles(filepath: Path, mfs: list):
    with open(filepath, 'w', encoding='utf-8') as f:
        for mf in mfs:
            f.write(json.dumps(mf, ensure_ascii=False) + '\n')
    print(f"✅ Сохранено {len(mfs)} микрофайлов в {filepath}")

def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()

def is_similar_name(name1: str, name2: str) -> bool:
    return similarity(name1, name2) >= SIMILARITY_THRESHOLD

def get_best_mf(group: list) -> dict:
    def score(mf):
        s = 0
        s += len(mf.get('function', '')) * 2
        s += len(mf.get('regulation', '')) * 1.5
        s += len(mf.get('structure', '')) * 1
        s += len(mf.get('development', '')) * 0.5
        # Предпочитаем качественные MF
        if is_quality_mf(mf):
            s += 10
        return s
    
    return max(group, key=score)

def main():
    print("=" * 60)
    print("ДЕДУПЛИКАЦИЯ МИКРОФАЙЛОВ ПО СМЫСЛУ (v2.0)")
    print("=" * 60)
    print(f"📁 Папка: {LIVER_DIR}")
    print(f"📄 Файл: {MICROFILES_FILE.name}")
    print(f"🎯 Порог схожести: {SIMILARITY_THRESHOLD * 100}%")
    print()

    mfs = load_microfiles(MICROFILES_FILE)
    if not mfs:
        print("❌ Нет данных для обработки")
        return

    print(f"📊 Загружено MF: {len(mfs)}")

    save_microfiles(BACKUP_FILE, mfs)
    print(f"💾 Резервная копия: {BACKUP_FILE}")

    # Группируем по точному названию
    groups = defaultdict(list)
    for mf in mfs:
        name = mf.get('name', '').strip()
        groups[name].append(mf)

    print(f"📊 Групп по точному названию: {len(groups)}")

    # Объединяем похожие группы
    merged_groups = []
    used = set()

    for name, group in groups.items():
        if name in used:
            continue

        similar_groups = [group]
        similar_names = [name]

        for other_name, other_group in groups.items():
            if other_name in used or other_name == name:
                continue
            if is_similar_name(name, other_name):
                similar_groups.append(other_group)
                similar_names.append(other_name)
                used.add(other_name)

        used.add(name)

        merged_group = []
        for g in similar_groups:
            merged_group.extend(g)

        merged_groups.append(merged_group)

    print(f"📊 Групп после объединения по смыслу: {len(merged_groups)}")

    # Выбираем лучший MF из каждой группы
    unique_mfs = []
    for group in merged_groups:
        if len(group) == 1:
            unique_mfs.append(group[0])
        else:
            best = get_best_mf(group)
            if len(group) > 1:
                best['conflict'] = True
                best['conflict_with'] = [mf.get('id') for mf in group if mf.get('id') != best.get('id')]
                best['description'] = f"Объединено {len(group)} дублей по смыслу"
            unique_mfs.append(best)

    print(f"📊 Уникальных MF: {len(unique_mfs)}")
    print(f"🗑️ Удалено дублей: {len(mfs) - len(unique_mfs)}")

    save_microfiles(OUTPUT_FILE, unique_mfs)

    # Статистика по качеству
    quality_count = sum(1 for mf in unique_mfs if is_quality_mf(mf))
    print(f"\n📊 Качественных MF (>=2 полей): {quality_count} из {len(unique_mfs)}")

    print("\n" + "=" * 60)
    print("✅ ДЕДУПЛИКАЦИЯ ЗАВЕРШЕНА")
    print("=" * 60)
    print(f"📁 Результат: {OUTPUT_FILE}")
    print(f"💾 Резервная копия: {BACKUP_FILE}")
    print("\n⚠️ Чтобы заменить основной файл, выполни:")
    print(f"   copy {OUTPUT_FILE} {MICROFILES_FILE}")

if __name__ == "__main__":
    main()