# -*- coding: utf-8 -*-
import json
from pathlib import Path

liver_dir = Path("D:/АЛЬГИМЕД/RAG/DIGITAL COW/ПЕЧЕНЬ")
mf_file = liver_dir / "микрофайлы.jsonl"
backup_file = liver_dir / "микрофайлы_backup.jsonl"

print("=" * 50)
print("ДЕДУПЛИКАЦИЯ МИКРОФАЙЛОВ")
print("=" * 50)

# 1. Создаём резервную копию
if mf_file.exists():
    with open(mf_file, 'r', encoding='utf-8') as f:
        data = f.read()
    with open(backup_file, 'w', encoding='utf-8') as f:
        f.write(data)
    print(f"[OK] Резервная копия: {backup_file}")

# 2. Загружаем все MF
mf_list = []
with open(mf_file, 'r', encoding='utf-8') as f:
    for line in f:
        if line.strip():
            mf_list.append(json.loads(line))

print(f"[INFO] Всего MF в файле: {len(mf_list)}")

# 3. Удаляем дубли по (name, function)
seen = {}
unique = []
duplicates = 0

for mf in mf_list:
    key = (mf.get('name', '').strip(), mf.get('function', '').strip())
    if key not in seen:
        seen[key] = True
        unique.append(mf)
    else:
        duplicates += 1

print(f"[OK] Уникальных: {len(unique)}")
print(f"[DEL] Удалено дублей: {duplicates}")

# 4. Сохраняем уникальные MF
with open(mf_file, 'w', encoding='utf-8') as f:
    for mf in unique:
        f.write(json.dumps(mf, ensure_ascii=False) + '\n')

print(f"[OK] Сохранено {len(unique)} уникальных MF")
print("=" * 50)
print("ГОТОВО")