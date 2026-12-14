import json

LIVER = 'D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER'

print('=' * 70)
print('М3: СТЕРИЛЬНЫЕ РЁБРА (11 шт — с цитатами)')
print('=' * 70)
with open(f'{LIVER}/рёбра_графа_печени_sterile.jsonl', 'r', encoding='utf-8') as f:
    edges = [json.loads(line) for line in f if line.strip()]

for i, edge in enumerate(edges, 1):
    src = edge.get('source', '?')
    tgt = edge.get('target', '?')
    pred = edge.get('relationship_type', '?')
    just = edge.get('justification', '')
    if isinstance(just, list):
        just = ' | '.join(str(j)[:80] for j in just[:2])
    elif isinstance(just, str):
        just = just[:100]
    print(f'{i:3}. {src[:18]:18} --{pred:15}--> {tgt[:18]:18}')
    print(f'     {just}')
    print()

print()
print('=' * 70)
print('М4: ВЗВЕШЕННЫЙ ГРАФ (11 шт — с весами)')
print('=' * 70)
with open(f'{LIVER}/взвешенный_граф_печени.json', 'r', encoding='utf-8') as f:
    weighted = json.load(f)
w_edges = weighted if isinstance(weighted, list) else weighted.get('edges', [])
for i, edge in enumerate(w_edges, 1):
    src = edge.get('source', '?')
    tgt = edge.get('target', '?')
    pred = edge.get('relationship_type', '?')
    weight = edge.get('weight', '?')
    print(f'{i:3}. {src[:18]:18} --{pred:15}--> {tgt[:18]:18} | weight={weight}')

print()
print('=' * 70)
print('М5: GAP-МАТРИЦА (CLOSED)')
print('=' * 70)
with open(f'{LIVER}/отчёт_покрытия_gaps.json', 'r', encoding='utf-8') as f:
    data = json.load(f)
gaps = data.get('gaps_audit', [])
for g in gaps:
    if g.get('status') == 'CLOSED':
        gap_id = g.get('gap_id', '?')
        name = g.get('name', '?')
        m = g.get('metrics', {})
        print(f'  {gap_id}: {name} | edges={m.get("relevant_edges_found",0)}/{m.get("required_edges_threshold",0)} | weight={m.get("average_knowledge_weight",0)}')

print()
print('=' * 70)
print('RAG-МОНОЛИТ (11 шт)')
print('=' * 70)
with open(f'{LIVER}/rag_context_monolith.jsonl', 'r', encoding='utf-8') as f:
    rag = [json.loads(line) for line in f if line.strip()]
for i, edge in enumerate(rag, 1):
    src = edge.get('source', '?')
    tgt = edge.get('target', '?')
    pred = edge.get('relationship_type', edge.get('predicate', '?'))
    print(f'{i:3}. {src[:18]:18} --{pred:15}--> {tgt[:18]:18}')