import json

path = 'D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/рёбра_графа_печени_sterile.jsonl'

with open(path, 'r', encoding='utf-8') as f:
    edges = [json.loads(line) for line in f if line.strip()]

print(f'ВСЕГО РЁБЕР: {len(edges)}')
print()

# Показываем полную структуру первого ребра
print('СТРУКТУРА ПЕРВОГО РЕБРА:')
print(json.dumps(edges[0], ensure_ascii=False, indent=2)[:2000])
print()

# Показываем ключевые поля всех рёбер
print('КЛЮЧЕВЫЕ ПОЛЯ ВСЕХ РЁБЕР:')
for i, edge in enumerate(edges, 1):
    src = edge.get('source', '?')
    tgt = edge.get('target', '?')
    pred = edge.get('relationship_type', '?')
    justification = edge.get('justification', edge.get('evidence', ''))
    if isinstance(justification, list):
        justification = ' | '.join(str(j)[:50] for j in justification[:2])
    elif isinstance(justification, str):
        justification = justification[:100]
    
    print(f'{i:3}. {src[:15]:15} -> {tgt[:15]:15} | {pred:15} | {justification}')