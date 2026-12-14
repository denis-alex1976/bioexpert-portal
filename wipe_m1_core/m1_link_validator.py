# m1_link_validator.py
"""Пост-валидатор связей M1. Проверяет семантическую корректность."""
import json
from pathlib import Path
from typing import Dict, List, Set

# Запрещённые предикаты для пар
FORBIDDEN_PATTERNS = {
    ("part_of", "same_subject"): True,
    ("marker_of", "reverse"): True,
    ("causes", "same_subject"): True,
}

VALID_PREDICATES = {"causes", "inhibits", "activates", "synthesizes", "part_of", "marker_of"}


def validate_links(links_path: Path, microfiles_path: Path) -> Dict:
    """Валидирует связи по семантике."""
    
    # Загружаем факты
    facts = {}
    with open(microfiles_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                fact = json.loads(line)
                facts[fact["id"]] = fact
    
    valid_links = []
    rejected_links = []
    
    with open(links_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            link = json.loads(line)
            
            src_id = link.get("source_id")
            tgt_id = link.get("target_id")
            link_type = link.get("type", "").lower()
            
            # 1. Самоссылка
            if src_id == tgt_id:
                rejected_links.append({**link, "reason": "self-loop"})
                continue
            
            # 2. Предикат
            if link_type not in VALID_PREDICATES:
                rejected_links.append({**link, "reason": f"invalid predicate: {link_type}"})
                continue
            
            src_fact = facts.get(src_id)
            tgt_fact = facts.get(tgt_id)
            
            if not src_fact or not tgt_fact:
                rejected_links.append({**link, "reason": "fact not found"})
                continue
            
            # 3. Тавтология (одна сущность)
            src_subj = str(src_fact.get("subject", "")).lower().strip()
            tgt_subj = str(tgt_fact.get("subject", "")).lower().strip()
            if src_subj == tgt_subj:
                rejected_links.append({**link, "reason": f"tautology: {src_subj}"})
                continue
            
            # 4. part_of между разными GAP → подозрительно
            if link_type == "part_of" and src_fact.get("gap") != tgt_fact.get("gap"):
                rejected_links.append({**link, "reason": f"part_of across GAPs: {src_fact.get('gap')} → {tgt_fact.get('gap')}"})
                continue
            
            valid_links.append(link)
    
    return {
        "total": len(valid_links) + len(rejected_links),
        "valid": len(valid_links),
        "rejected": len(rejected_links),
        "rejected_details": rejected_links[:20]
    }


if __name__ == "__main__":
    BASE_DIR = Path(__file__).parent
    LIVER_DIR = BASE_DIR / "../../LIVER"
    result = validate_links(LIVER_DIR / "связи.jsonl", LIVER_DIR / "микрофайлы.jsonl")
    print(json.dumps(result, ensure_ascii=False, indent=2))