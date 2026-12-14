# m1_clean_links_strict.py
"""Удаляет tautology и self-loop из связи.jsonl."""
import json
from pathlib import Path

LIVER = Path(__file__).parent.parent.parent / "LIVER"


def clean():
    facts = {}
    with open(LIVER / "микрофайлы.jsonl", encoding='utf-8') as f:
        for l in f:
            if l.strip():
                fact = json.loads(l)
                facts[fact["id"]] = fact

    valid = []
    rejected = []
    with open(LIVER / "связи.jsonl", encoding='utf-8') as f:
        for l in f:
            if not l.strip():
                continue
            link = json.loads(l)
            src_id = link.get("source_id")
            tgt_id = link.get("target_id")

            # Self-loop
            if src_id == tgt_id:
                rejected.append({**link, "reason": "self-loop"})
                continue

            src_fact = facts.get(src_id)
            tgt_fact = facts.get(tgt_id)

            if not src_fact or not tgt_fact:
                rejected.append({**link, "reason": "fact not found"})
                continue

            # Tautology по subject И object
            src_subj = str(src_fact.get("subject", "")).lower().strip()
            tgt_subj = str(tgt_fact.get("subject", "")).lower().strip()
            src_obj = str(src_fact.get("object", "")).lower().strip()
            tgt_obj = str(tgt_fact.get("object", "")).lower().strip()

            if src_subj == tgt_subj and src_obj == tgt_obj:
                rejected.append({**link, "reason": f"tautology: {src_subj}/{src_obj}"})
                continue

            # Cross-GAP part_of → метка
            if link.get("type") == "part_of":
                src_gap = src_fact.get("gap", "")
                tgt_gap = tgt_fact.get("gap", "")
                if src_gap != tgt_gap:
                    link["cross_gap"] = True

            valid.append(link)

    # Backup
    backup = LIVER / "связи.jsonl.bak_strict"
    with open(LIVER / "связи.jsonl", "r", encoding='utf-8') as src:
        with open(backup, "w", encoding='utf-8') as dst:
            dst.write(src.read())

    # Перезапись
    with open(LIVER / "связи.jsonl", "w", encoding='utf-8') as f:
        for link in valid:
            f.write(json.dumps(link, ensure_ascii=False) + "\n")

    print(f"Valid: {len(valid)}")
    print(f"Rejected (tautology + self-loop): {len(rejected)}")
    print(f"Backup: {backup}")


if __name__ == "__main__":
    clean()