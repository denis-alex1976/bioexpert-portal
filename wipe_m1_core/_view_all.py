import json
import os

LIVER = 'D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER'

print('=' * 70)
print('М1: ВЕРИФИЦИРОВАННЫЕ ФАКТЫ (первые 5)')
print('=' * 70)
with open(f'{LIVER}/одиночные_факты_м1_верифицированные.jsonl', 'r', encoding='utf-8') as f:
    for i, line in enumerate(f):
        if i >= 5:
            break
        fact = json.loads(line)
        print(f'Факт {i+1}:')
        print(f'  subject: {fact.get("subject", "?")}')
        print(f'  object: {fact.get("object", fact.get("target", "?"))}')
        print(f'  predicate: {fact.get("predicate", "?")}')
        print(f'  reference_range: {fact.get("reference_range", "НЕТ")}')
        print()

print('=' * 70)
print('М2: ХАБЫ (первые 15)')
print('=' * 70)
with open(f'{LIVER}/пакеты_сущностей_печень.jsonl', 'r', encoding='utf-8') as f:
    for i, line in enumerate(f):
        if i >= 15:
            break
        hub = json.loads(line)
        meta = hub.get('meta_calibration', {})
        print(f'{i+1:3}. {hub.get("entity_subject","?")[:35]:35} | organ={hub.get("target_organ","?"):10} | evidence={meta.get("evidence_count",0)}')

print()
print('=' * 70)
print('М3: СТЕРИЛЬНЫЕ РЁБРА (все)')
print('=' * 70)
with open(f'{LIVER}/рёбра_графа_печени_sterile.jsonl', 'r', encoding='utf-8') as f:
    for i, line in enumerate(f):
        edge = json.loads(line)
        print(f'{i+1:3}. {edge.get("source","?")[:20]:20} --{edge.get("relationship_type",edge.get("predicate","?")):15}--> {edge.get("target","?")[:20]}')

print()
print('=' * 70)
print('М4: ВЗВЕШЕННЫЙ ГРАФ (все)')
print('=' * 70)
with open(f'{LIVER}/взвешенный_граф_печени.json', 'r', encoding='utf-8') as f:
    weighted = json.load(f)
edges = weighted if isinstance(weighted, list) else weighted.get('edges', [])
for i, edge in enumerate(edges, 1):
    print(f'{i:3}. {edge.get("source","?")[:20]:20} --{edge.get("relationship_type",edge.get("predicate","?")):15}--> {edge.get("target","?")[:20]} | weight={edge.get("weight","?")}')

print()
print('=' * 70)
print('М5: GAP-МАТРИЦА (все 20)')
print('=' * 70)
with open(f'{LIVER}/отчёт_покрытия_gaps.json', 'r', encoding='utf-8') as f:
    gaps_data = json.load(f)
gap_list = gaps_data if isinstance(gaps_data, list) else gaps_data.get('gaps', [])
for gap in gap_list:
    status = 'CLOSED' if gap.get('closed') else 'OPEN'
    print(f'[{status:6}] {gap.get("gap_id","?"):6} {gap.get("name","?")[:40]:40} edges={gap.get("edges_found",0)}/{gap.get("required_edges",0)}')