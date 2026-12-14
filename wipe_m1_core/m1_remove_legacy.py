# m1_remove_legacy.py
"""Удаляет M1-A факты (category: raw_production_stream) из микрофайлы.jsonl."""
import json
from pathlib import Path

LIVER = Path(__file__).parent.parent.parent / "LIVER"


def clean():
    facts = []
    removed = 0
    with open(LIVER / "микрофайлы.jsonl", encoding='utf-8') as f:
        for l in f:
            if not l.strip():
                continue
            fact = json.loads(l)
            if fact.get("category") == "raw_production_stream":
                removed += 1
                continue
            facts.append(fact)

    # Backup
    backup = LIVER / "микрофайлы.jsonl.bak_legacy"
    with open(LIVER / "микрофайлы.jsonl", "r", encoding='utf-8') as src:
        with open(backup, "w", encoding='utf-8') as dst:
            dst.write(src.read())

    # Перезапись
    with open(LIVER / "микрофайлы.jsonl", "w", encoding='utf-8') as f:
        for fact in facts:
            f.write(json.dumps(fact, ensure_ascii=False) + "\n")

    print(f"Оставлено M1-B: {len(facts)}")
    print(f"Удалено M1-A: {removed}")
    print(f"Backup: {backup}")


if __name__ == "__main__":
    clean()