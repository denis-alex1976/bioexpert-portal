import json

path = 'D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/отчёт_покрытия_gaps.json'

with open(path, 'r', encoding='utf-8') as f:
    data = json.load(f)

gaps = data.get('gaps_audit', [])

print(f'ВСЕГО GAP: {len(gaps)}')
print()

for g in gaps:
    gap_id = g.get('gap_id', '?')
    name = g.get('name', '?')
    severity = g.get('severity', '?')
    status = g.get('status', 'OPEN')
    
    metrics = g.get('metrics', {})
    edges_found = metrics.get('relevant_edges_found', 0)
    edges_req = metrics.get('required_edges_threshold', 0)
    weight = metrics.get('average_knowledge_weight', 0)
    gate = metrics.get('weight_gate_passed', False)
    
    marker = '✅' if status == 'CLOSED' else '❌'
    print(f'{marker} {gap_id} [{severity:8}] {name[:45]:45} | edges={edges_found}/{edges_req} | weight={weight} | gate={gate}')