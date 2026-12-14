from dynamic_etalon import DynamicEtalon
import json
from pathlib import Path

etalon = DynamicEtalon()
edges = [json.loads(l) for l in open('D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/рёбра_графа_печени_sterile.jsonl','r',encoding='utf-8') if l.strip()]
result = etalon.spot_check(edges[:20])
print(f'Валидность: {result["ratio"]:.0%} ({result["valid"]}/{result["total"]})')
for d in result['details']:
    s = 'OK' if d['is_valid'] else 'NO'
    print(f'  {s} {d["edge"]["source"]} -> {d["edge"]["predicate"]} -> {d["edge"]["target"]}')
    print(f'     {d["reason"]}')