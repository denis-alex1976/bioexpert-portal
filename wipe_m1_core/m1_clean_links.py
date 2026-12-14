# m1_clean_links.py
"""Очищает связи.jsonl от orphan-связей (без фактов)."""
import json
from pathlib import Path

LIVER = Path(__file__).parent.parent.parent / "LIVER"


def clean():
    # Загружаем все факты
    facts = {}
    with open(LIVER / "микрофайлы.jsonl", encoding='utf-8') as f:
        for l in f:
            if l.strip():
                fact = json.loads(l)
                facts[fact["id"]] = fact

    print(f"Фактов: {len(facts)}")

    valid = []
    orphan = []
    with open(LIVER / "связи.jsonl", encoding='utf-8') as f:
        for l in f:
            if l.strip():
                link = json.loads(l)
                src_ok = link.get("source_id") in facts
                tgt_ok = link.get("target_id") in facts
                if src_ok and tgt_ok:
                    valid.append(link)
                else:
                    orphan.append(link)

    # Backup
    backup = LIVER / "связи.jsonl.bak"
    with open(LIVER / "связи.jsonl", "r", encoding='utf-8') as src:
        with open(backup, "w", encoding='utf-8') as dst:
            dst.write(src.read())

    # Перезапись
    with open(LIVER / "связи.jsonl", "w", encoding='utf-8') as f:
        for link in valid:
            f.write(json.dumps(link, ensure_ascii=False) + "\n")

    print(f"Valid: {len(valid)}")
    print(f"Orphan (удалено): {len(orphan)}")
    print(f"Backup: {backup}")


if __name__ == "__main__":
    clean()
