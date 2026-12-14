import json
from pathlib import Path

LIVER = Path('D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER')
input_file = LIVER / 'рёбра_графа_печени_sterile.jsonl'

FORBIDDEN = {
    ('глюкоза', 'аминокислоты'), ('глюкоза', 'аспартат'),
    ('жиры', 'жир'), ('холестерин', 'пируват')
}

edges = []
with open(input_file, 'r', encoding='utf-8') as f:
    for line in f:
        if line.strip():
            edges.append(json.loads(line))

purified = []
seen = set()
for e in edges:
    src = e.get('source', '').lower().strip()
    tgt = e.get('target', '').lower().strip()
    key = (src, tgt)
    
    if key in seen:
        continue
    if key in FORBIDDEN or (tgt, src) in FORBIDDEN:
        continue
    if src == tgt:
        continue
    
    seen.add(key)
    purified.append(e)

with open(input_file, 'w', encoding='utf-8') as f:
    for e in purified:
        f.write(json.dumps(e, ensure_ascii=False) + '\n')

print(f'Очищено: {len(edges)} -> {len(purified)}')