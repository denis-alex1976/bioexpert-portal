import json

with open('D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/отчёт_покрытия_gaps.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

if isinstance(data, list):
    gaps = data
elif isinstance(data, dict):
    gaps = data.get('gaps', data.get('GAPS', []))
else:
    gaps = []

print(f'ВСЕГО GAP: {len(gaps)}')
print()
for g in gaps:
    status = 'CLOSED' if g.get('closed', g.get('status') == 'CLOSED') else 'OPEN'
    gap_id = g.get('gap_id', '?')
    name = g.get('name', g.get('gap_name', '?'))
    edges_found = g.get('edges_found', g.get('relevant_edges_found', 0))
    edges_req = g.get('required_edges', g.get('required_edges_threshold', 0))
    weight = g.get('average_knowledge_weight', g.get('avg_weight', 0))
    gate = g.get('weight_gate_passed', False)
    print(f'[{status:6}] {gap_id:6} | edges={edges_found}/{edges_req} | weight={weight} | gate={gate}')