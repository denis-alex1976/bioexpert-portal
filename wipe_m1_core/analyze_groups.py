# analyze_groups.py
import json
from collections import defaultdict, Counter
from pathlib import Path

input_path = Path(r"D:\АЛЬГИМЕД\RAG\DIGITAL COW\LIVER\микрофайлы.jsonl")

groups = defaultdict(int)
with open(input_path, 'r', encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        fact = json.loads(line)
        key = (fact.get('gap', 'нет'), fact.get('subject', '').lower().strip(), fact.get('level', 'молекулярный'))
        groups[key] += 1

print(f"Всего уникальных групп: {len(groups)}")
print(f"Среднее число фактов на группу: {sum(groups.values())/len(groups):.1f}")
print()

print("ТОП-10 КРУПНЕЙШИХ СЕМАНТИЧЕСКИХ УЗЛОВ:")
for k, v in sorted(groups.items(), key=lambda x: -x[1])[:10]:
    print(f"  GAP: {k[0]} | Subj: {k[1]} | Lvl: {k[2]} -> {v} фактов")

print()
print("РАСПРЕДЕЛЕНИЕ:")
dist = Counter(groups.values())
for n, c in sorted(dist.items()):
    print(f"  {n} фактов: {c} групп")

# Статистика для M2
singles = sum(1 for v in groups.values() if v == 1)
doubles = sum(1 for v in groups.values() if v == 2)
multi = sum(1 for v in groups.values() if v >= 3)

print()
print(f"Одиночных (1 факт): {singles} групп — изолируем как сырые")
print(f"Двойных (2 факта): {doubles} групп — локальный шаблон")
print(f"Множественных (>=3): {multi} групп — полный LLM-синтез")