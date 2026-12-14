# m1_show_valid_links.py
"""Показывает valid-связи с семантикой."""
import json
from pathlib import Path

LIVER = Path(__file__).parent.parent.parent / "LIVER"

facts = {}
with open(LIVER / "микрофайлы.jsonl", encoding='utf-8') as f:
    for l in f:
        if l.strip():
            fact = json.loads(l)
            facts[fact["id"]] = fact

print(f"Фактов (уникальных): {len(facts)}")

valid = []
with open(LIVER / "связи.jsonl", encoding='utf-8') as f:
    for l in f:
        if l.strip():
            link = json.loads(l)
            if link["source_id"] in facts and link["target_id"] in facts:
                valid.append(link)

print(f"Valid-связей: {len(valid)}")
print()

for i, v in enumerate(valid, 1):
    src = facts[v["source_id"]]
    tgt = facts[v["target_id"]]
    print(f"{i}. [chunk {v['source_chunk']}]")
    print(f"   {src.get('subject', '?')} ({src.get('gap', '?')}) --{v['type']}--> {tgt.get('subject', '?')} ({tgt.get('gap', '?')})")
    print(f"   src_quote: {src.get('quote', '')[:100]}...")
    print(f"   tgt_quote: {tgt.get('quote', '')[:100]}...")
    print()