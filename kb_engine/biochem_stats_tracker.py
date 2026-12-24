import json, sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

DB_PATH = Path("knowledge_core/kb.sqlite")

def record_protocol_population_stats(protocol_obj: Dict[str, Any], syndromes: List[str], source_mode: str = "doctor", db_path: Path = DB_PATH) -> int:
    animals = (protocol_obj or {}).get("animals") or []
    if not animals or not db_path.exists(): return 0
    meta = (protocol_obj or {}).get("metadata") or {}
    cx = sqlite3.connect(str(db_path), timeout=10)
    cx.execute("CREATE TABLE IF NOT EXISTS biochem_population_stats (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, source_mode TEXT, farm_name TEXT, protocol_no TEXT, animal_id TEXT, group_raw TEXT, values_json TEXT, syndromes_json TEXT)")
    now_i = datetime.now().isoformat()
    syn_s = json.dumps(syndromes or [], ensure_ascii=False)
    for a in animals:
        cx.execute("INSERT INTO biochem_population_stats (ts, source_mode, farm_name, protocol_no, animal_id, group_raw, values_json, syndromes_json) VALUES (?,?,?,?,?,?,?,?)", (now_i, source_mode, str(meta.get("applicant") or meta.get("farm_name") or ""), str(meta.get("protocol_no") or ""), str(a.get("animal_id") or ""), str(a.get("group") or ""), json.dumps(a.get("values") or {}, ensure_ascii=False), syn_s))
    cx.commit(); cx.close()
    return len(animals)

def get_anonymized_population_benchmark(group_hint: str = "", db_path: Path = DB_PATH) -> Dict[str, Any]:
    if not db_path.exists(): return {"total_animals": 0, "top_syndromes": []}
    cx = sqlite3.connect(str(db_path), timeout=10)
    cx.execute("CREATE TABLE IF NOT EXISTS biochem_population_stats (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, source_mode TEXT, farm_name TEXT, protocol_no TEXT, animal_id TEXT, group_raw TEXT, values_json TEXT, syndromes_json TEXT)")
    rows = cx.execute("SELECT group_raw, syndromes_json FROM biochem_population_stats").fetchall()
    cx.close()
    tot, syn_cnt = 0, {}
    gh = str(group_hint or "").strip().lower()
    for gr, sj in rows:
        if gh and gh not in str(gr or "").lower(): continue
        tot += 1
        for s in json.loads(sj or "[]"): syn_cnt[s] = syn_cnt.get(s, 0) + 1
    top_s = [(k, v, round(v * 100.0 / max(1, tot), 1)) for k, v in sorted(syn_cnt.items(), key=lambda x: -x[1])[:5]]
    return {"total_animals": tot, "top_syndromes": top_s}
