import json, time, sqlite3, hashlib
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

KB_DB_PATH = Path('knowledge_core/kb.sqlite')
KC_DIR = Path('knowledge_core')

def get_kb_conn(db_path: Path = KB_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(str(db_path), check_same_thread=False)
    cx.row_factory = sqlite3.Row
    cx.execute('PRAGMA journal_mode=WAL;')
    cx.execute('PRAGMA synchronous=NORMAL;')
    init_kb_schema(cx)
    return cx

def init_kb_schema(cx: sqlite3.Connection) -> None:
    cx.executescript(
        'CREATE TABLE IF NOT EXISTS cards (mf_id TEXT PRIMARY KEY, content_hash TEXT, species TEXT, age_group TEXT, chain_role TEXT, status TEXT, source_tier TEXT, ruleset_version TEXT, fact_summary TEXT, exact_quote TEXT, raw_ocr TEXT, pathogenesis_chain TEXT, modern_standard_note TEXT, quality_notes TEXT, clinical_signs TEXT, macroscopic_findings TEXT, domains_json TEXT, sources_json TEXT, page_num INTEGER, updated_at TEXT);'
        'CREATE INDEX IF NOT EXISTS idx_cards_species ON cards(species);'
        'CREATE INDEX IF NOT EXISTS idx_cards_status ON cards(status);'
        'CREATE INDEX IF NOT EXISTS idx_cards_role ON cards(chain_role);'
        'CREATE TABLE IF NOT EXISTS metrics (id INTEGER PRIMARY KEY AUTOINCREMENT, mf_id TEXT, analyte_canon TEXT, species TEXT, age_group TEXT, condition TEXT, unit TEXT, min_val REAL, max_val REAL, exact_val REAL, year_from INTEGER, year_to INTEGER, source_table TEXT, status TEXT, source_tier TEXT);'
        'CREATE INDEX IF NOT EXISTS idx_met_analyte ON metrics(analyte_canon, species, status);'
        'CREATE TABLE IF NOT EXISTS conflicts (id INTEGER PRIMARY KEY AUTOINCREMENT, mf_id TEXT, conflict_with_id TEXT, conflict_type TEXT, detail TEXT, created_at TEXT);'
        'CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, operation TEXT, ruleset_version TEXT, details_json TEXT);'
        'CREATE VIRTUAL TABLE IF NOT EXISTS cards_fts USING fts5(mf_id UNINDEXED, species, fact_summary, exact_quote, pathogenesis_chain, clinical_signs, macroscopic_findings);'
    )
    cx.commit()

def detect_species_shard(sp: str) -> str:
    s = (sp or str()).lower()
    if chr(44) in s or 'все' in s or 'межвид' in s or not s.strip(): return 'general'
    if any(k in s for k in ('крс', 'крупный рогатый', 'коров', 'тел', 'бык', 'нетел')): return 'cattle'
    if any(k in s for k in ('свин', 'порос', 'хряк', 'свиномат')): return 'swine'
    if any(k in s for k in ('птиц', 'кур', 'цыпл', 'бройл', 'индей', 'утк', 'гус')): return 'poultry'
    if any(k in s for k in ('мрс', 'овц', 'овец', 'ягн', 'коз', 'баран')): return 'small_ruminants'
    if any(k in s for k in ('лошад', 'жереб', 'кобыл', 'конь')): return 'equine'
    if any(k in s for k in ('собак', 'щен', 'кошк', 'кот', 'мелк')): return 'pets'
    return 'general'

def upsert_card_to_sqlite(cx: sqlite3.Connection, c: Dict[str, Any]) -> None:
    mid = str(c.get('mf_id') or '')
    if not mid: return
    ch = c.get('content_hash') or hashlib.sha256((str(c.get('species',''))+'|'+str(c.get('fact_summary',''))).encode('utf-8')).hexdigest()[:16]
    cs = str(c.get('clinical_signs') or '')
    mf = str(c.get('macroscopic_findings') or '')
    st = str(c.get('status') or 'unverified')
    tr = str(c.get('source_tier') or 'tier_3')
    cx.execute('INSERT OR REPLACE INTO cards VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (
        mid, ch, str(c.get('species') or ''), str(c.get('age_group') or ''), str(c.get('chain_role') or ''),
        st, tr, str(c.get('ruleset_version') or '1.0.0'), str(c.get('fact_summary') or ''),
        str(c.get('exact_quote') or ''), str(c.get('raw_ocr') or ''), str(c.get('pathogenesis_chain') or ''),
        str(c.get('modern_standard_note') or ''), str(c.get('quality_notes') or ''), cs, mf,
        json.dumps(c.get('domains') or [], ensure_ascii=False), json.dumps(c.get('sources') or [], ensure_ascii=False),
        int(c.get('page_num') or 1), datetime.now().isoformat(), detect_species_shard(str(c.get('species') or str()))
    ))
    cx.execute('DELETE FROM cards_fts WHERE mf_id = ?', (mid,))
    cx.execute('INSERT INTO cards_fts VALUES (?,?,?,?,?,?,?)', (mid, str(c.get('species') or ''), str(c.get('fact_summary') or ''), str(c.get('exact_quote') or ''), str(c.get('pathogenesis_chain') or ''), cs, mf))
    cx.execute('DELETE FROM metrics WHERE mf_id = ?', (mid,))
    for m in (c.get('structured_metrics') or []):
        if not isinstance(m, dict): continue
        cx.execute('INSERT INTO metrics (mf_id, analyte_canon, species, age_group, condition, unit, min_val, max_val, exact_val, year_from, year_to, source_table, status, source_tier) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (
            mid, str(m.get('analyte_canon') or ''), str(m.get('species') or c.get('species') or ''),
            str(m.get('age_group') or ''), str(m.get('condition') or ''), str(m.get('unit') or ''),
            m.get('min'), m.get('max'), m.get('exact'), m.get('year_from'), m.get('year_to'),
            str(m.get('source_table') or ''), st, tr
        ))
    cx.execute('UPDATE cards SET species_shard=? WHERE mf_id=?', (detect_species_shard(str(c.get('species') or str())), mid))
    try:
        import numpy as _np
        from kb_engine.hybrid_search import _get_text_vec
        _vb = _get_text_vec(' '.join([str(c.get('species',str())), str(c.get('fact_summary',str())), str(c.get('pathogenesis_chain',str()))]), dim=384).astype(_np.float32).tobytes()
        cx.execute('INSERT OR REPLACE INTO card_embeddings VALUES (?,?)', (mid, _vb))
    except Exception: pass
    cx.execute('DELETE FROM conflicts WHERE mf_id = ?', (mid,))
    for cf in (c.get('conflict_with') or []):
        cx.execute('INSERT INTO conflicts (mf_id, conflict_with_id, conflict_type, detail, created_at) VALUES (?,?,?,?,?)', (mid, str(cf.get('card_id') or ''), str(cf.get('type') or ''), str(cf.get('detail') or ''), datetime.now().isoformat()))

def migrate_all_jsonl_to_sqlite() -> Dict[str, Any]:
    cx = get_kb_conn()
    for fp in sorted(KC_DIR.glob('kb_*.jsonl')):
        for ln in fp.read_text(encoding='utf-8').splitlines():
            if not ln.strip(): continue
            upsert_card_to_sqlite(cx, json.loads(ln))
    cx.commit()
    return verify_sqlite_vs_jsonl(cx)

def verify_sqlite_vs_jsonl(cx: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    if cx is None: cx = get_kb_conn()
    j_cards = 0; j_mets = 0
    for fp in sorted(KC_DIR.glob('kb_*.jsonl')):
        for ln in fp.read_text(encoding='utf-8').splitlines():
            if not ln.strip(): continue
            r = json.loads(ln); j_cards += 1; j_mets += len(r.get('structured_metrics') or [])
    s_cards = cx.execute('SELECT COUNT(*) FROM cards').fetchone()[0]
    s_mets = cx.execute('SELECT COUNT(*) FROM metrics').fetchone()[0]
    return {'jsonl_cards': j_cards, 'sqlite_cards': s_cards, 'card_diff': abs(j_cards - s_cards), 'jsonl_metrics': j_mets, 'sqlite_metrics': s_mets, 'metric_diff': abs(j_mets - s_mets)}

def backup_and_check_sqlite() -> str:
    bdir = Path('backups'); bdir.mkdir(exist_ok=True)
    dst = bdir / ('kb_sqlite_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '.sqlite')
    src_cx = get_kb_conn(); dst_cx = sqlite3.connect(str(dst))
    src_cx.backup(dst_cx); dst_cx.close()
    chk_cx = sqlite3.connect(str(dst))
    res = chk_cx.execute('PRAGMA integrity_check;').fetchone()[0]
    chk_cx.close()
    return f'{dst.name} -> integrity_check: {res}'


def resolve_clinical_metric(analyte_canon: str, species: str, condition: str = "норма", allow_partial: bool = False, cx: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    if cx is None: cx = get_kb_conn()
    allowed_st = {"confirmed", "partially_confirmed"} if allow_partial else {"confirmed"}
    from kb_engine.nlp_normalizer import canon_analyte
    a_q = (canon_analyte(analyte_canon) or analyte_canon or str()).lower().strip()
    s_q = (species or str()).lower().strip()
    sp_keys = {"крс", "крупный рогатый", "коров", "тел"} if s_q in ("крс", "коров") else {s_q}
    all_r = cx.execute("SELECT m.*, c.sources_json FROM metrics m JOIN cards c ON m.mf_id=c.mf_id WHERE m.source_tier IN (?, ?)", ("tier_1", "tier_2")).fetchall()
    rows = []
    for r in all_r:
        d = dict(r)
        if d.get("status") not in allowed_st: continue
        if a_q and a_q not in str(d.get("analyte_canon") or str()).lower(): continue
        sp_v = str(d.get("species") or str()).lower()
        if s_q and not any(k in sp_v for k in sp_keys): continue
        rows.append(d)
    rows.sort(key=lambda x: (0 if x.get("status") == "confirmed" else 1, 0 if (x.get("min_val") is not None or x.get("max_val") is not None) else 1, 0 if x.get("source_tier") == "tier_1" else 1, -int(x.get("id") or 0)))
    rows = rows[:5]
    cx.execute("INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?,?,?,?)", (datetime.now().isoformat(), "resolve", "1.0.0", json.dumps({"analyte": analyte_canon, "species": species, "hits": len(rows)}, ensure_ascii=False)))
    cx.commit()
    return {"ok": bool(rows), "best": rows[0] if rows else None, "candidates": rows}

def get_kb_storage_snapshot() -> Dict[str, Dict[str, Any]]:
    snap = {}
    for fp in sorted(list(KC_DIR.glob('kb_*.jsonl')) + [KB_DB_PATH, KC_DIR / 'kb_audit.jsonl']):
        if fp.exists():
            lns = sum(1 for x in fp.read_text(encoding='utf-8', errors='ignore').splitlines() if x.strip()) if fp.suffix == '.jsonl' else None
            snap[fp.name] = {'bytes': fp.stat().st_size, 'kb': round(fp.stat().st_size / 1024, 1), 'lines': lns}
    return snap

def diff_kb_storage_snapshots(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    out = []
    for fn in sorted(set(before) | set(after)):
        b_kb = before.get(fn, {}).get('kb', 0.0)
        a_kb = after.get(fn, {}).get('kb', 0.0)
        tag = ' [НОВЫЙ]' if fn not in before else ''
        diff_kb = round(a_kb - b_kb, 1)
        sign = '+' if diff_kb >= 0 else ''
        b_ln, a_ln = before.get(fn, {}).get('lines'), after.get(fn, {}).get('lines')
        ln_txt = f', строк: {b_ln or 0} -> {a_ln} ({a_ln - (b_ln or 0):+d})' if a_ln is not None else ''
        out.append(f'{fn}{tag}: {b_kb} КБ -> {a_kb} КБ ({sign}{diff_kb} КБ{ln_txt})')
    return out


def ensure_jobs_schema(cx: Optional[sqlite3.Connection] = None) -> sqlite3.Connection:
    if cx is None: cx = get_kb_conn()
    cx.executescript(
        'CREATE TABLE IF NOT EXISTS jobs (job_id TEXT PRIMARY KEY, file_path TEXT, file_name TEXT, file_hash TEXT, source_name TEXT, targets_json TEXT, save_brands INTEGER, ai_audit INTEGER, status TEXT, cur_vol INTEGER, tot_vols INTEGER, step_text TEXT, log_json TEXT, storage_diff_json TEXT, error_text TEXT, started_at TEXT, updated_at TEXT, heartbeat_at REAL);'
        'CREATE TABLE IF NOT EXISTS ingest_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, source_name TEXT, file_name TEXT, pages INTEGER, cards_added INTEGER, metrics_added INTEGER, elapsed_sec REAL, cost_usd REAL, cost_byn REAL, completeness_pct INTEGER, storage_diff_json TEXT);'
    )
    cx.commit()
    return cx

def sweep_stale_jobs(timeout_sec: float = 60.0, cx: Optional[sqlite3.Connection] = None) -> int:
    cx = ensure_jobs_schema(cx)
    cutoff = time.time() - timeout_sec
    cur = cx.execute('UPDATE jobs SET status=?, error_text=?, updated_at=? WHERE status=? AND heartbeat_at < ?', ('failed', 'worker_heartbeat_timeout_60s', datetime.now().isoformat(), 'running', cutoff))
    cx.commit()
    return cur.rowcount
