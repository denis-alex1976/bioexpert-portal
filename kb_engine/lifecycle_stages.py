import json
from pathlib import Path
from typing import Any, Dict, List, Optional

STAGES_PATH = Path("knowledge_core/cattle_lifecycle_stages.json")

def load_cattle_stages() -> List[Dict[str, Any]]:
    if not STAGES_PATH.exists(): return []
    return json.loads(STAGES_PATH.read_text(encoding="utf-8")).get("stages") or []

def get_stage_by_title_or_legacy(label: str) -> Optional[Dict[str, Any]]:
    lbl = str(label or "").strip()
    for stg in load_cattle_stages():
        if lbl in (stg.get("title"), stg.get("legacy_biochem_key"), stg.get("abbr"), stg.get("stage_id")):
            return stg
    return None

def resolve_customer_group_label(customer_text: str) -> Dict[str, Any]:
    """
    Три явных состояния (по правилу не угадывать вслепую):
      - status='matched' (conf >= 0.85): однозначный канон
      - status='ambiguous' (conf == 0.50): двусмысленность (matched_stage=None, выбор из candidates)
      - status='unknown' (conf < 0.30): неизвестная формулировка (matched_stage=None, ручной выбор)
    """
    raw = str(customer_text or "").strip()
    low = raw.lower()
    stages = load_cattle_stages()
    if not raw or not stages:
        return {"status": "unknown", "customer_raw": raw, "matched_stage": None, "confidence": 0.0, "ambiguous_candidates": [], "interpretation_allowed": False}

    if any(w in low for w in ("транзит", "переходн", "transition")) and not any(k in low for k in ("сухост", "до отёл", "до отел", "новотельн", "после отёл", "после отел", "раздой", "21-0", "21–0", "0-21", "0–21")):
        cands = [s for s in stages if s["stage_id"] in ("dry_closeup", "fresh_transition")]
        return {"status": "ambiguous", "customer_raw": raw, "matched_stage": None, "confidence": 0.50, "ambiguous_candidates": cands, "interpretation_allowed": False}

    scored = []
    for s in stages:
        hits = sum(1 for kw in (s.get("keywords") or []) if kw in low)
        if s["abbr"].lower() in low: hits += 3
        if hits > 0: scored.append((hits, s))
    scored.sort(key=lambda x: -x[0])

    if not scored:
        return {"status": "unknown", "customer_raw": raw, "matched_stage": None, "confidence": 0.0, "ambiguous_candidates": [], "interpretation_allowed": False}
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return {"status": "ambiguous", "customer_raw": raw, "matched_stage": None, "confidence": 0.50, "ambiguous_candidates": [x[1] for x in scored[:2]], "interpretation_allowed": False}

    conf = 0.95 if scored[0][0] >= 2 else 0.90
    return {"status": "matched", "customer_raw": raw, "matched_stage": scored[0][1], "confidence": conf, "ambiguous_candidates": [], "interpretation_allowed": True}

def format_dual_group_badge(customer_raw: str, stage: Optional[Dict[str, Any]]) -> str:
    if not stage:
        return f"⚠️ Группа по акту Заказчика: *«{customer_raw or 'не указана'}»* — **не подтверждена (выберите канон из списка 7 стадий или добавьте формулировку для ревью; интерпретация недоступна)**"
    cust_part = f"Формулировка Заказчика: *«{customer_raw}»* → " if customer_raw and customer_raw != stage["title"] else ""
    return f"{cust_part}**{stage['title']}** **`[{stage['abbr']}]`**"

def format_lifecycle_legend_md() -> str:
    stages = load_cattle_stages()
    if not stages: return ""
    return "*Справочник-легенда технологических групп КРС («Живая линейка цикла»):* " + " | ".join(f"**[{s['abbr']}]** — *{s['title']}: {s['short_desc']}*" for s in stages)
