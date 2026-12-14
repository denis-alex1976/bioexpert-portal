# m1_dedup_microfiles.py
"""Удаляет дубликаты из микрофайлы.jsonl по id."""
import json
from pathlib import Path

LIVER = Path(__file__).parent.parent.parent / "LIVER"


def dedup():
    seen = set()
    unique = []
    duplicates = 0

    with open(LIVER / "микрофайлы.jsonl", encoding='utf-8') as f:
        for l in f:
            if not l.strip():
                continue
            fact = json.loads(l)
            fid = fact.get("id")
            if fid and fid not in seen:
                seen.add(fid)
                unique.append(fact)
            else:
                duplicates += 1

    # Backup
    backup = LIVER / "микрофайлы.jsonl.bak"
    with open(LIVER / "микрофайлы.jsonl", "r", encoding='utf-8') as src:
        with open(backup, "w", encoding='utf-8') as dst:
            dst.write(src.read())

    # Перезапись
    with open(LIVER / "микрофайлы.jsonl", "w", encoding='utf-8') as f:
        for fact in unique:
            f.write(json.dumps(fact, ensure_ascii=False) + "\n")

    print(f"Уникальных: {len(unique)}")
    print(f"Удалено дубликатов: {duplicates}")
    print(f"Backup: {backup}")


if __name__ == "__main__":
    dedup()