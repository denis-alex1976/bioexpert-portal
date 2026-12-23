import hashlib, json, sqlite3
from datetime import datetime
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
    raw = str(customer_text or "").strip()
    low = raw.lower()
    stages = load_cattle_stages()
    if not raw or not stages:
        return {"status": "unknown", "customer_raw": raw, "matched_stage": None, "confidence": 0.0, "ambiguous_candidates": stages}
    if any(w in low for w in ("транзит", "переходн", "transition")) and not any(k in low for k in ("сухост", "до отёл", "до отела", "новотельн", "после отёл", "после отела", "сух-2", "нов-тр")):
        cands = [s for s in stages if s["stage_id"] in ("dry_closeup", "fresh_transition")]
        return {"status": "ambiguous", "customer_raw": raw, "matched_stage": None, "confidence": 0.50, "ambiguous_candidates": cands}
    scored = [(sum(1 for kw in (s.get("keywords") or []) if kw in low) + (3 if s["abbr"].lower() in low else 0), s) for s in stages]
    scored = [x for x in scored if x[0] > 0]
    scored.sort(key=lambda x: -x[0])
    if not scored:
        return {"status": "unknown", "customer_raw": raw, "matched_stage": None, "confidence": 0.0, "ambiguous_candidates": stages}
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return {"status": "ambiguous", "customer_raw": raw, "matched_stage": None, "confidence": 0.50, "ambiguous_candidates": [x[1] for x in scored]}
    return {"status": "matched", "customer_raw": raw, "matched_stage": scored[0][1], "confidence": (0.95 if scored[0][0] >= 2 else 0.90), "ambiguous_candidates": []}

def record_stage_alias_draft(raw_label: str, stage: Dict[str, Any], user_login: str = "vet_specialist", protocol_sha256: str = "", db_path: str = "knowledge_core/kb.sqlite") -> None:
    lbl = str(raw_label or "").strip()
    if not lbl or not stage or get_stage_by_title_or_legacy(lbl): return
    p_hash = str(protocol_sha256 or "").strip() or hashlib.sha256(f"{lbl.lower()}:{user_login}".encode("utf-8")).hexdigest()
    cx = sqlite3.connect(db_path, timeout=10)
    cx.execute("CREATE TABLE IF NOT EXISTS stage_alias_drafts (raw_label TEXT PRIMARY KEY, suggested_stage_id TEXT, suggested_abbr TEXT, occurrences INTEGER NOT NULL DEFAULT 1, sample_user TEXT, changed_by_user INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending', updated_at TEXT)")
    cx.execute("CREATE TABLE IF NOT EXISTS stage_alias_seen_protocols (protocol_sha256 TEXT PRIMARY KEY, raw_label TEXT, stage_id TEXT, user_login TEXT, updated_at TEXT)")
    now_i = datetime.now().isoformat()
    seen = cx.execute("SELECT raw_label, stage_id FROM stage_alias_seen_protocols WHERE protocol_sha256=?", (p_hash,)).fetchone()
    row = cx.execute("SELECT suggested_stage_id, occurrences, changed_by_user FROM stage_alias_drafts WHERE LOWER(raw_label)=LOWER(?)", (lbl,)).fetchone()
    if seen:
        if seen[1] != stage["stage_id"]:
            cx.execute("UPDATE stage_alias_seen_protocols SET stage_id=?, user_login=?, updated_at=? WHERE protocol_sha256=?", (stage["stage_id"], user_login, now_i, p_hash))
            if row: cx.execute("UPDATE stage_alias_drafts SET suggested_stage_id=?, suggested_abbr=?, sample_user=?, changed_by_user=1, updated_at=? WHERE LOWER(raw_label)=LOWER(?)", (stage["stage_id"], stage["abbr"], user_login, now_i, lbl))
    else:
        cx.execute("INSERT INTO stage_alias_seen_protocols VALUES (?,?,?,?,?)", (p_hash, lbl, stage["stage_id"], user_login, now_i))
        if row:
            chg = 1 if row[0] != stage["stage_id"] else int(row[2] or 0)
            cx.execute("UPDATE stage_alias_drafts SET suggested_stage_id=?, suggested_abbr=?, occurrences=?, sample_user=?, changed_by_user=?, updated_at=? WHERE LOWER(raw_label)=LOWER(?)", (stage["stage_id"], stage["abbr"], int(row[1]) + 1, user_login, chg, now_i, lbl))
        else:
            cx.execute("INSERT INTO stage_alias_drafts VALUES (?,?,?,1,?,0,'pending',?)", (lbl, stage["stage_id"], stage["abbr"], user_login, now_i))
    cx.commit(); cx.close()

def review_stage_alias_drafts_batch(decisions: List[Dict[str, str]], db_path: str = "knowledge_core/kb.sqlite") -> Dict[str, int]:
    if not decisions: return {"approved": 0, "rejected": 0}
    cx = sqlite3.connect(db_path, timeout=10)
    now_i = datetime.now().isoformat()
    doc = json.loads(STAGES_PATH.read_text(encoding="utf-8")) if STAGES_PATH.exists() else {"version": "1.1.0", "stages": []}
    app_cnt, rej_cnt = 0, 0
    for d in decisions:
        raw_l, act, tgt_id = str(d.get("raw_label") or "").strip(), d.get("action"), d.get("target_stage_id")
        if not raw_l: continue
        if act == "reject":
            cx.execute("UPDATE stage_alias_drafts SET status='rejected', updated_at=? WHERE raw_label=?", (now_i, raw_l))
            rej_cnt += 1
        elif act == "approve" and tgt_id:
            kw_new = raw_l.lower()
            for s in doc.get("stages") or []:
                if s.get("stage_id") == tgt_id and kw_new not in s.setdefault("keywords", []):
                    s["keywords"].append(kw_new)
            cx.execute("UPDATE stage_alias_drafts SET suggested_stage_id=?, status='approved', updated_at=? WHERE raw_label=?", (tgt_id, now_i, raw_l))
            app_cnt += 1
    if app_cnt > 0 and STAGES_PATH.exists():
        parts = str(doc.get("version") or "1.1.0").split(".")
        if len(parts) == 3 and parts[-1].isdigit():
            parts[-1] = str(int(parts[-1]) + 1)
            doc["version"] = ".".join(parts)
        doc["updated_at"] = now_i[:10]
        STAGES_PATH.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    cx.commit(); cx.close()
    return {"approved": app_cnt, "rejected": rej_cnt}

def format_dual_group_badge(customer_raw: str, stage: Optional[Dict[str, Any]]) -> str:
    if not stage: return f"⚠️ Группа по акту Заказчика: *«{customer_raw or 'не указана'}»* — **не подтверждена (выберите канон из линейки ниже)**"
    cust_part = f"Формулировка Заказчика: *«{customer_raw}»* → " if customer_raw and customer_raw != stage["title"] else ""
    return f"{cust_part}**{stage['title']}** **`[{stage['abbr']}]`**"

def format_lifecycle_legend_md() -> str:
    stages = load_cattle_stages()
    if not stages: return ""
    items = [f"**[{s['abbr']}]** {s.get('period_label', '')} — {s['title'].split('—')[0].split('(')[0].strip()}" for s in stages]
    return "*Справочник-легенда сроков технологических групп КРС:* " + " | ".join(items)
