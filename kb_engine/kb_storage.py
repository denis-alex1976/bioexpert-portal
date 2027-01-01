import json, time, sqlite3, hashlib
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

KB_DB_PATH = Path('knowledge_core/kb.sqlite')
KC_DIR = Path('knowledge_core')

def get_kb_conn(db_path: Path = KB_DB_PATH) -> sqlite3.Connection:
    if db_path == KB_DB_PATH:
        from kb_engine.cloud_sync_pack import restore_cloud_snapshot_if_needed
        restore_cloud_snapshot_if_needed(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(str(db_path), check_same_thread=False)
    cx.row_factory = sqlite3.Row
    cx.execute('PRAGMA journal_mode=WAL'); cx.execute('PRAGMA busy_timeout=60000')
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
    cx.execute("CREATE TABLE IF NOT EXISTS expert_conclusion_counts (conclusion_hash TEXT PRIMARY KEY, confirmation_count INTEGER NOT NULL DEFAULT 1, version_of TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, last_case_id TEXT)")
    cx.commit()

def detect_species_shard(text: str) -> str:
    t = (text or "").lower()
    if any(w in t for w in ("лосос", "форел", "акварус", "осетр", "карп", "рыб")):
        return "aquaculture"
    if any(w in t for w in ("крупного рогатого", "крупного и мелкого рогатого", "жвачных", "коров", "нетел", "телят", "бычк", "нодулярного дерматита", "узелкового дерматита", "эмфизематозного карбункула", "мастит")):
        return "cattle"
    if any(w in t for w in ("птиц", "кур", "цыплят", "бройлер", "индеек", "индюшат", "утят", "уток", "гусят", "гусей", "цесарок", "голуб", "ньюкасл", "марека", "гамборо", "бурсальной", "бронхита кур", "ларинготрахеит")):
        return "poultry"
    if any(w in t for w in ("свиней", "свинь", "поросят", "свиноматок", "хряк")):
        return "swine"
    if any(w in t for w in ("овец", "коз", "ягнят", "баранов", "мелких жвачных", "мелкого рогатого")):
        return "small_ruminants"
    if any(w in t for w in ("лошад", "жеребят", "кобыл", "верблюд", "мулов", "ослов", "сапа")):
        return "equine"
    if any(w in t for w in ("кролик", "миксоматоз", "вгбк", "геморрагической болезни кроликов", "пушн", "норок", "песц", "лисиц", "енотовидн", "собак", "кошек", "хорьк", "плотоядн")):
        return "pets"
    return "general"


_ANALYTE_NORM_MAP = {
    "кальций": "calcium", "кальций общий": "calcium", "ca": "calcium", "ca2+": "calcium",
    "фосфор": "phosphorus_inorg", "фосфор неорганический": "phosphorus_inorg", "p": "phosphorus_inorg",
    "магний": "magnesium", "mg": "magnesium", "глюкоза": "glucose", "общий белок": "total_protein",
    "альбумин": "albumin", "альбумины": "albumin", "глобулин": "globulin", "глобулины": "globulin",
    "мочевина": "urea", "креатинин": "creatinine", "билирубин общий": "bilirubin_total",
    "аст": "ast", "алт": "alt", "щф": "alp", "ггт": "ggt", "лдг": "ldh", "кфк": "ck",
    "бета-гидроксибутират": "bhb", "бгб": "bhb", "нэжк": "nefa", "каротин": "carotene",
    "витамин а": "vitamin_a", "витамин е": "vitamin_e", "селен": "selenium", "медь": "copper", "цинк": "zinc",
    "лизин": "lysine", "метионин": "methionine", "сырой белок": "crude_protein", "сырой протеин": "crude_protein",
    "сырой жир": "crude_fat", "сырая клетчатка": "crude_fiber", "ндк": "ndf", "кдк": "adf", "обменная энергия": "metabolizable_energy",
}

def normalize_metric_fields(analyte: str, species: str, age_group: str, unit: str, min_v, max_v):
    an_raw = str(analyte or "").strip()
    an_c = _ANALYTE_NORM_MAP.get(an_raw.lower(), an_raw)
    sp_raw = str(species or "").strip()
    sp_low = sp_raw.lower()
    age_c = str(age_group or "").strip()
    if any(w in sp_low for w in ("пшениц", "кукуруз", "тимофеев", "злаков", "корм", "трав", "растен", "силос", "сенаж", "жмых", "шрот")):
        shard, sp_c, mod_c = "feeds_raw", sp_raw, "rations_cattle"
    else:
        shard = detect_species_shard(sp_raw)
        if sp_low in ("крс", "крупный рогатый скот", "крупного рогатого скота") or sp_low.startswith("крс ") or sp_low.startswith("крс(") or sp_low.startswith("крупный рогатый"):
            shard, sp_c = "cattle", "КРС"
        elif any(w in sp_low for w in ("телят", "телк", "тёлк", "бычк", "нетел")):
            shard, sp_c = "cattle", "КРС"
            if not age_c: age_c = sp_raw
        elif shard == "swine":
            sp_c = "Свиньи"
            if "порос" in sp_low and not age_c: age_c = "поросята"
        elif shard == "poultry":
            sp_c = "Птица"
            if any(w in sp_low for w in ("бройлер", "цыпл", "несуш", "молодняк")) and not age_c: age_c = sp_raw
        elif shard == "small_ruminants":
            sp_c = "МРС"
        elif shard == "equine":
            sp_c = "Лошади"
        elif shard == "pets":
            sp_c = "Собаки и кошки" if ("собак" in sp_low and "кош" in sp_low) else ("Собаки" if "собак" in sp_low else ("Кошки" if "кош" in sp_low else sp_raw))
        else:
            sp_c = sp_raw
        if an_c in ("lysine", "methionine", "crude_protein", "crude_fat", "crude_fiber", "ndf", "adf", "metabolizable_energy"):
            mod_c = "rations_cattle"
        elif "молозив" in sp_low or "colostrum" in an_c.lower():
            mod_c = "colostrum_krs"
        elif "молок" in sp_low or "milk" in an_c.lower():
            mod_c = "lactation_milk"
        elif shard == "cattle":
            mod_c = "biochem_cattle"
        else:
            mod_c = "general_norms"
    if min_v is not None and max_v is not None and float(min_v) > float(max_v):
        min_v, max_v = max_v, min_v
    return an_c, sp_c, age_c, shard, mod_c, sp_raw, min_v, max_v

def upsert_card_to_sqlite(cx: sqlite3.Connection, c: Dict[str, Any]) -> None:
    mid = str(c.get('mf_id') or '')
    if not mid: return
    ch = c.get('content_hash') or hashlib.sha256((str(c.get('species',''))+'|'+str(c.get('fact_summary',''))).encode('utf-8')).hexdigest()[:16]
    cs = str(c.get('clinical_signs') or '')
    mf = str(c.get('macroscopic_findings') or '')
    st = str(c.get('status') or 'unverified')
    tr = str(c.get('source_tier') or 'tier_3')
    cx.execute('INSERT OR REPLACE INTO cards (mf_id, content_hash, species, age_group, chain_role, status, source_tier, ruleset_version, fact_summary, exact_quote, raw_ocr, pathogenesis_chain, modern_standard_note, quality_notes, clinical_signs, macroscopic_findings, domains_json, sources_json, page_num, updated_at, species_shard) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (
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
        _an_c, _sp_c, _ag_c, _sh_c, _md_c, _sp_r, _mn_v, _mx_v = normalize_metric_fields(
            m.get('analyte_canon'), m.get('species') or c.get('species'), m.get('age_group'), m.get('unit'), m.get('min'), m.get('max')
        )
        _src_m = str((c.get('sources') or [''])[0] or '').strip()
        cx.execute('INSERT INTO metrics (mf_id, analyte_canon, species, age_group, condition, unit, min_val, max_val, exact_val, year_from, year_to, source_table, status, source_tier, species_shard, module_code, raw_species, source_name) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (
            mid, _an_c, _sp_c, _ag_c, str(m.get('condition') or ''), str(m.get('unit') or ''),
            _mn_v, _mx_v, m.get('exact'), m.get('year_from'), m.get('year_to'),
            str(m.get('source_table') or ''), st, tr, _sh_c, _md_c, _sp_r, _src_m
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


def resolve_clinical_metric(analyte_canon: str, species: str, condition: str = "норма", allow_partial: bool = False, cx: Optional[sqlite3.Connection] = None, metric_kind: str = "lab_reference") -> Dict[str, Any]:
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
        if metric_kind and (d.get("metric_kind") or "lab_reference") != metric_kind: continue
        _ul = str(d.get("unit") or "").lower()
        if metric_kind == "lab_reference" and ("/кг" in _ul or "/kg" in _ul) and not any(o in _ul for o in ("осм", "mosm", "ммоль/кг", "mmol/kg")): continue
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

def sweep_stale_jobs(timeout_sec: float = 180.0, cx: Optional[sqlite3.Connection] = None) -> int:
    cx = ensure_jobs_schema(cx)
    try:
        hb_p = Path("backups/_job_queue/worker_heartbeat.ts")
        if hb_p.exists():
            parts = hb_p.read_text(encoding="utf-8").strip().split("|")
            if len(parts) >= 3 and (time.time() - float(parts[2])) < 60.0:
                import subprocess as _sp_sw
                _out_sw = _sp_sw.check_output(["wmic", "process", "where", f"ProcessId={int(parts[0])}", "get", "CommandLine"], text=True, errors="ignore")
                if "worker.py" in _out_sw:
                    return 0
    except Exception:
        pass
    t_val = float(timeout_sec)
    cur = cx.execute('UPDATE jobs SET status=?, error_text=?, updated_at=? WHERE status=? AND heartbeat_at < ?', ('failed', f'worker_heartbeat_timeout_{int(t_val)}s', datetime.now().isoformat(), 'running', time.time() - t_val))
    cx.commit()
    return cur.rowcount

# === DIGITAL TWINS UNIFIED DASHBOARD AGGREGATOR ===
UNIT_NODE_TARGET = 180
SHARD_META = {
    "cattle": ("КРС", 14040, 12000),
    "swine": ("Свиньи", 14040, 12000),
    "poultry": ("Птица", 14040, 12000),
    "small_ruminants": ("МРС", 14040, 12000),
    "equine": ("Лошади", 14040, 12000),
    "pets": ("МДЖ", 14040, 12000),
    "general": ("Общебиологический слой (General)", 14040, 12000),
}

SYSTEM_KEYWORDS = {
    "Кровь, гемопоэз и биохимия": ("кров", "биохим", "гематолог", "сыворот", "эритроцит", "лейкоцит", "тромбоцит", "кщс", "гемоглобин"),
    "Сердечно-сосудистая и лимфатическая": ("сердц", "миокард", "сосуд", "кардио", "перикард", "кровообращ", "артери", "вен", "лимф"),
    "Органы дыхания и газообмен": ("дыхан", "легк", "бронх", "пневмон", "трахе", "плевр", "респиратор", "альвеол"),
    "ЖКТ, пищеварение и микробиом": ("жкт", "желуд", "кишеч", "рубец", "пищевар", "энтерит", "диаре", "ацидоз", "микробиом", "зуб"),
    "Печень и межуточный обмен веществ": ("печен", "гепат", "желч", "обмен", "метабол", "кетоз", "гликоген", "липид", "белков", "минерал"),
    "Почки, мочевыделение и ВЭБ": ("почк", "нефр", "моч", "уреми", "цистит", "мочевыдел", "электролит", "осмоляр"),
    "Нервная система и анализаторы": ("нерв", "мозг", "цнс", "периферическ", "нейрон", "рефлекс", "глаз", "зрен", "слух", "ухо", "обонян"),
    "Эндокринная (гормональная) система": ("гормон", "эндокрин", "гипофиз", "щитовид", "надпочеч", "инсулин", "кортизол", "прогестерон", "эстроген", "тестостерон", "паратгормон"),
    "Опорно-двигательный аппарат": ("кост", "скелет", "сустав", "мышц", "хрящ", "копыт", "сухожил", "связк", "миопат", "остео"),
    "Покровная система и терморегуляция": ("кож", "шерст", "перо", "щетин", "эпидерм", "дермат", "волос", "терморегул", "потов", "сальн"),
    "Репродукция, акушерство и вымя": ("репродук", "матк", "яичник", "вымя", "мастит", "стельност", "отел", "плод", "лактац", "молоз", "сперм"),
    "Иммунитет, инфекции и АМР": ("иммун", "инфекц", "вирус", "бактер", "вакцин", "антител", "сепсис", "резистент", "антимикроб"),
    "Фармакология, токсикология и PBPK": ("фармако", "токсик", "препарат", "доза", "антибиот", "пдк", "mrl", "pbpk", "выведен", "биодоступ"),
}

LEVEL_KEYWORDS = {
    "1. Организменный (клиника и фазы)": ("клинич", "симптом", "продуктив", "удой", "привес", "возраст", "стад", "кондиц", "температур", "поведен"),
    "2. Системный (регуляция и цепи)": ("систем", "регуляц", "патогенез", "гемодинамик", "нейрогуморал", "гомеостаз", "синдром", "цепь"),
    "3. Органный (анатомия и пробы)": ("орган", "анатом", "топограф", "патанат", "макроскоп", "доля", "оболочк", "полост", "проба"),
    "4. Тканевый (гистология и PBPK Kp)": ("ткан", "гистолог", "барьер", "эпители", "стром", "регенерац", "распределен", "kp"),
    "5. Клеточный (гематология и цитология)": ("клетк", "гематолог", "эритроцит", "лейкоцит", "лимфоцит", "нейтрофил", "фагоцит", "гепатоцит", "цитолог"),
    "6. Молекулярно-биохимический (нормы)": ("фермент", "метаболит", "гормон", "рецептор", "цитокин", "ммоль", "мкмоль", "ед/л", "г/л", "концентрац"),
}

def _map_metric_species_shard(sp_raw: str) -> str:
    s = str(sp_raw or "").lower()
    if any(w in s for w in ("крс", "коров", "телят", "бык", "нетел", "первотел", "cattle", "bovine")): return "cattle"
    if any(w in s for w in ("свин", "порос", "свиномат", "хряк", "swine", "porcine")): return "swine"
    if any(w in s for w in ("птиц", "кур", "бройлер", "несуш", "индейк", "утк", "гус", "poultry", "avian")): return "poultry"
    if any(w in s for w in ("овц", "коз", "ягн", "мрс", "баран", "sheep", "goat", "ovine")): return "small_ruminants"
    if any(w in s for w in ("лошад", "жереб", "кобыл", "кон", "equine", "horse")): return "equine"
    if any(w in s for w in ("собак", "кошк", "щен", "кот", "мдж", "canine", "feline", "dog", "cat")): return "pets"
    return "general"

def get_digital_twins_dashboard_data(db_path: str = "knowledge_core/kb.sqlite") -> dict:
    import sqlite3
    sys_target = UNIT_NODE_TARGET * len(LEVEL_KEYWORDS)
    lvl_target = UNIT_NODE_TARGET * len(SYSTEM_KEYWORDS)
    shards = {k: {"label": lbl, "target": tgt, "metrics_target": mtgt, "total": 0, "confirmed": 0, "partial": 0, "unverified": 0, "conflict": 0, "metrics": 0} for k, (lbl, tgt, mtgt) in SHARD_META.items()}
    systems_by_shard = {k: {s: {"count": 0, "verified": 0, "target": sys_target} for s in SYSTEM_KEYWORDS} for k in SHARD_META}
    levels_by_shard = {k: {l: {"count": 0, "verified": 0, "target": lvl_target} for l in LEVEL_KEYWORDS} for k in SHARD_META}
    matrix_hits = {k: {(s, l): 0 for s in SYSTEM_KEYWORDS for l in LEVEL_KEYWORDS} for k in SHARD_META}
    conn = sqlite3.connect(db_path)
    try:
        for sh_raw, st_raw, dom, clin, macro, patho, fact in conn.execute("SELECT species_shard, status, domains_json, clinical_signs, macroscopic_findings, pathogenesis_chain, fact_summary FROM cards"):
            sh = sh_raw if sh_raw in shards else "general"
            st = (st_raw or "confirmed").lower()
            is_ver = st in ("confirmed", "partially_confirmed")
            shards[sh]["total"] += 1
            if st == "confirmed": shards[sh]["confirmed"] += 1
            elif st == "partially_confirmed": shards[sh]["partial"] += 1
            elif st == "conflict": shards[sh]["conflict"] += 1
            else: shards[sh]["unverified"] += 1
            blob = f"{dom or ''} {clin or ''} {macro or ''} {patho or ''} {fact or ''}".lower()
            hit_s = [s for s, kws in SYSTEM_KEYWORDS.items() if any(w in blob for w in kws)]
            hit_l = [l for l, kws in LEVEL_KEYWORDS.items() if any(w in blob for w in kws)]
            for s in hit_s:
                systems_by_shard[sh][s]["count"] += 1
                if is_ver: systems_by_shard[sh][s]["verified"] += 1
            for l in hit_l:
                levels_by_shard[sh][l]["count"] += 1
                if is_ver: levels_by_shard[sh][l]["verified"] += 1
            for s in hit_s:
                for l in hit_l:
                    if is_ver: matrix_hits[sh][(s, l)] += 1
        for (sp_m,) in conn.execute("SELECT species FROM metrics"):
            shards[_map_metric_species_shard(sp_m)]["metrics"] += 1
        tot_metrics = sum(x["metrics"] for x in shards.values())
        act_hyp = conn.execute("SELECT COUNT(*) FROM hypotheses WHERE status='active'").fetchone()[0]
        alt_pairs = conn.execute("SELECT COUNT(*) FROM hypothesis_alternatives").fetchone()[0] // 2
        inst_tot = conn.execute("SELECT COUNT(*) FROM product_instructions").fetchone()[0]
        cases_tot = conn.execute("SELECT COUNT(*) FROM necropsy_cases").fetchone()[0]
    finally:
        conn.close()
    for sh, info in shards.items():
        info["verified"] = info["confirmed"] + info["partial"]
        info["pct"] = round(min(100.0, info["verified"] * 100.0 / max(1, info["target"])), 1)
        info["nodes_closed"] = sum(1 for v in matrix_hits[sh].values() if v >= 45)
        info["nodes_total"] = len(SYSTEM_KEYWORDS) * len(LEVEL_KEYWORDS)
        for s_info in systems_by_shard[sh].values():
            s_info["pct"] = round(min(100.0, s_info["verified"] * 100.0 / max(1, s_info["target"])), 1)
        for l_info in levels_by_shard[sh].values():
            l_info["pct"] = round(min(100.0, l_info["verified"] * 100.0 / max(1, l_info["target"])), 1)
    ranks = {
        "cards_total": sum(x["total"] for x in shards.values()),
        "cards_verified": sum(x["verified"] for x in shards.values()),
        "metrics_total": tot_metrics,
        "hypotheses_active": act_hyp,
        "hypothesis_pairs": alt_pairs,
        "instructions_total": inst_tot,
        "cases_total": cases_tot,
    }
    return {"shards": shards, "systems_by_shard": systems_by_shard, "levels_by_shard": levels_by_shard, "ranks": ranks}


# === CLINICAL & NECROPSY CASES + VISUAL MEDIA BANK ===
def ensure_cases_schema(cx: Optional[sqlite3.Connection] = None) -> sqlite3.Connection:
    if cx is None:
        cx = get_kb_conn()
    cx.executescript('''
        CREATE TABLE IF NOT EXISTS necropsy_cases (
            case_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            user_login TEXT,
            species_shard TEXT NOT NULL,
            species_label TEXT,
            age_group TEXT,
            organ_system TEXT,
            anamnesis TEXT,
            macro_description TEXT,
            vlm_extracted_signs TEXT,
            preliminary_dx TEXT,
            confirmed_dx TEXT,
            status TEXT DEFAULT 'draft',
            linked_mf_id TEXT,
            matched_mf_ids TEXT
        );
        CREATE TABLE IF NOT EXISTS case_images (
            img_id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            file_path TEXT NOT NULL,
            width INTEGER,
            height INTEGER,
            blur_score REAL,
            brightness REAL,
            quality_ok INTEGER DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_cases_shard ON necropsy_cases(species_shard);
        CREATE INDEX IF NOT EXISTS idx_case_imgs_cid ON case_images(case_id);
    ''')
    cx.commit()
    return cx

def save_clinical_case(
    user_login: str,
    species_shard: str,
    species_label: str,
    age_group: str,
    organ_system: str,
    anamnesis: str,
    macro_description: str,
    preliminary_dx: str,
    matched_mf_ids: List[str],
    photos: Optional[List[Dict[str, Any]]] = None,
    vlm_extracted_signs: str = "",
) -> str:
    import hashlib, json, uuid
    from datetime import datetime
    cx = ensure_cases_schema()
    now = datetime.now()
    case_id = f"CASE-{now.strftime('%y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
    cx.execute(
        '''INSERT INTO necropsy_cases
           (case_id, created_at, user_login, species_shard, species_label, age_group,
            organ_system, anamnesis, macro_description, vlm_extracted_signs,
            preliminary_dx, confirmed_dx, status, linked_mf_id, matched_mf_ids)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (
            case_id, now.isoformat(timespec="seconds"), user_login or "guest",
            species_shard or "general", species_label or "", age_group or "",
            organ_system or "", anamnesis or "", macro_description or "",
            vlm_extracted_signs or "", preliminary_dx or "", "",
            "draft", "", json.dumps(matched_mf_ids or [], ensure_ascii=False),
        ),
    )
    media_dir = Path("knowledge_core") / "case_media" / now.strftime("%Y%m")
    media_dir.mkdir(parents=True, exist_ok=True)
    for idx, ph in enumerate(photos or []):
        raw = ph.get("bytes") or b""
        if not raw:
            continue
        h = hashlib.sha256(raw).hexdigest()
        ext = (ph.get("ext") or "jpg").lstrip(".").lower()
        if ext not in ("jpg", "jpeg", "png", "webp"):
            ext = "jpg"
        fpath = media_dir / f"{h[:16]}.{ext}"
        if not fpath.exists():
            fpath.write_bytes(raw)
        img_id = f"IMG-{now.strftime('%y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        cx.execute(
            '''INSERT INTO case_images
               (img_id, case_id, sha256, file_path, width, height, blur_score, brightness, quality_ok)
               VALUES (?,?,?,?,?,?,?,?,?)''',
            (
                img_id, case_id, h, str(fpath).replace("\\", "/"),
                int(ph.get("width") or 0), int(ph.get("height") or 0),
                float(ph.get("blur_score") or 0.0), float(ph.get("brightness") or 0.0),
                1 if ph.get("quality_ok", True) else 0,
            ),
        )
    cx.commit()
    cx.close()
    return case_id

def list_clinical_cases(limit: int = 50) -> List[Dict[str, Any]]:
    import json
    cx = ensure_cases_schema()
    rows = cx.execute(
        '''SELECT c.case_id, c.created_at, c.user_login, c.species_shard, c.species_label,
                  c.age_group, c.organ_system, c.anamnesis, c.macro_description,
                  c.preliminary_dx, c.confirmed_dx, c.status, c.linked_mf_id, c.matched_mf_ids,
                  (SELECT COUNT(*) FROM case_images i WHERE i.case_id = c.case_id) AS img_cnt
           FROM necropsy_cases c ORDER BY c.created_at DESC LIMIT ?''',
        (int(limit),),
    ).fetchall()
    out = []
    for r in rows:
        imgs = [x[0] for x in cx.execute("SELECT file_path FROM case_images WHERE case_id=?", (r[0],)).fetchall()]
        out.append({
            "case_id": r[0], "created_at": r[1], "user_login": r[2], "species_shard": r[3],
            "species_label": r[4], "age_group": r[5], "organ_system": r[6], "anamnesis": r[7],
            "macro_description": r[8], "preliminary_dx": r[9], "confirmed_dx": r[10],
            "status": r[11], "linked_mf_id": r[12],
            "matched_mf_ids": json.loads(r[13] or "[]"), "img_cnt": r[14], "images": imgs,
        })
    cx.close()
    return out

def update_case_confirmed_dx(case_id: str, confirmed_dx: str) -> None:
    cx = ensure_cases_schema()
    cx.execute(
        "UPDATE necropsy_cases SET confirmed_dx=?, status='confirmed' WHERE case_id=?",
        (confirmed_dx.strip(), case_id),
    )
    cx.commit()
    cx.close()

def convert_case_to_mf_card(case_id: str) -> Dict[str, Any]:
    import hashlib, json, uuid
    from datetime import datetime
    from kb_engine.quality_gate import evaluate_and_sanitize_card
    cx = ensure_cases_schema()
    row = cx.execute(
        '''SELECT species_shard, species_label, age_group, organ_system,
                  anamnesis, macro_description, preliminary_dx, confirmed_dx, linked_mf_id
           FROM necropsy_cases WHERE case_id=?''',
        (case_id,),
    ).fetchone()
    if not row:
        cx.close()
        raise ValueError(f"Кейс {case_id} не найден")
    sh, sp_lbl, age_g, org_sys, anam, macro, pre_dx, conf_dx, linked = row
    if linked:
        cx.close()
        return {"mf_id": linked, "already_exists": True}
    dx_final = (conf_dx or pre_dx or "").strip()
    if not dx_final:
        cx.close()
        raise ValueError("Укажите подтверждённый или предварительный диагноз перед конвертацией")
    now = datetime.now()
    mf_id = f"MF-{now.strftime('%y%m%d')}-CS{uuid.uuid4().hex[:3].upper()}"
    fact = f"[{sp_lbl or sh}, {age_g or 'все группы'}] Диагноз: {dx_final}. Макрокартина/клиника: {macro}. Анамнез: {anam}.".strip()
    card = {
        "mf_id": mf_id,
        "species": sp_lbl or sh,
        "species_shard": sh or "general",
        "age_group": age_g or "все группы",
        "organs": [org_sys] if org_sys else [],
        "domains": ["Клинический случай", "Патвскрытие", org_sys or "Диагностика"],
        "chain_role": "Диагностика и Маркеры",
        "fact_summary": fact,
        "exact_quote": (macro or anam or dx_final)[:180],
        "clinical_signs": anam or "",
        "macroscopic_findings": macro or "",
        "pathogenesis_chain": f"{anam[:80]} -> {macro[:80]} -> {dx_final}",
        "source_tier": "tier_3",
        "sources": [f"Клинический архив Биоэксперт ({case_id}, {now.strftime('%Y-%m-%d')})"],
        "content_hash": hashlib.md5(fact.encode("utf-8")).hexdigest()[:12],
    }
    checked, _ = evaluate_and_sanitize_card(card, {})
    upsert_card_to_sqlite(cx, checked)
    jsonl_p = Path("knowledge_core") / "kb_clinical_cases.jsonl"
    with jsonl_p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(checked, ensure_ascii=False) + chr(10))
    cx.execute(
        "UPDATE necropsy_cases SET status='converted_to_mf', linked_mf_id=? WHERE case_id=?",
        (mf_id, case_id),
    )
    cx.commit()
    cx.close()
    return {"mf_id": mf_id, "status": checked.get("status", "partially_confirmed")}

REQUIRED_SCHEMA_TABLES = ["cards", "metrics", "conflicts", "ingest_runs", "necropsy_cases", "case_images", "hypotheses", "hypothesis_alternatives", "signal_bus", "clinician_feedback", "expert_conclusion_counts"]
RUNTIME_LOG_TABLES = ["audit_log", "jobs"]

def ensure_runtime_tables(db_path: str | pathlib.Path = "knowledge_core/kb.sqlite") -> None:
    cx = sqlite3.connect(str(db_path), timeout=15)
    try:
        cx.execute("CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, operation TEXT, ruleset_version TEXT, details_json TEXT)")
        cx.execute("CREATE TABLE IF NOT EXISTS jobs (job_id TEXT PRIMARY KEY, status TEXT, created_at TEXT, updated_at TEXT, payload_json TEXT)")
        cx.execute("CREATE TABLE IF NOT EXISTS expert_conclusion_counts (conclusion_hash TEXT PRIMARY KEY, confirmation_count INTEGER NOT NULL DEFAULT 1, version_of TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, last_case_id TEXT)")
        cx.execute("CREATE TABLE IF NOT EXISTS pending_metrics (canon_metric TEXT PRIMARY KEY, raw_examples_json TEXT, occurrences INTEGER NOT NULL DEFAULT 1, sample_mf_ids_json TEXT, status TEXT NOT NULL DEFAULT 'pending', biochem_code TEXT, unit TEXT, mandatory_group TEXT, updated_at TEXT)")
        cx.execute("CREATE TABLE IF NOT EXISTS out_of_scope_metrics (canon_metric TEXT PRIMARY KEY, detected_matrix TEXT, occurrences INTEGER NOT NULL DEFAULT 1, sample_mf_ids_json TEXT, target_future_module TEXT, updated_at TEXT)")
        cx.execute("CREATE TABLE IF NOT EXISTS stage_alias_drafts (raw_label TEXT PRIMARY KEY, suggested_stage_id TEXT, suggested_abbr TEXT, occurrences INTEGER NOT NULL DEFAULT 1, sample_user TEXT, changed_by_user INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending', updated_at TEXT)")
        cx.execute("CREATE TABLE IF NOT EXISTS stage_alias_seen_protocols (protocol_sha256 TEXT PRIMARY KEY, raw_label TEXT, stage_id TEXT, user_login TEXT, updated_at TEXT)")
        cx.execute("CREATE TABLE IF NOT EXISTS biochem_alias_drafts (raw_code TEXT PRIMARY KEY, suggested_canon TEXT, unit_hint TEXT, occurrences INTEGER NOT NULL DEFAULT 1, sample_file TEXT, status TEXT NOT NULL DEFAULT 'pending', updated_at TEXT)")
        cx.commit()
    finally:
        cx.close()


def sanitize_card_record(card: Dict[str, Any]) -> Dict[str, Any]:
    """Входной барьер качества карточки перед записью в kb.sqlite: исправляет видовой шард, чистит dict в механизме и шапки Россельхознадзора."""
    import ast, re
    c = dict(card)
    sp_low = str(c.get("species") or "").lower()
    cur_sh = str(c.get("species_shard") or "general").strip()
    if cur_sh in ("", "general"):
        sp_rules = [
            ("cattle", ("крс", "коров", "телят", "бычк", "нетел", "bovine", "cattle", "dairy", "calf")),
            ("swine", ("свин", "порос", "хряк", "свиномат", "swine", "pig", "porcine")),
            ("poultry", ("птиц", "кур", "цыпл", "бройлер", "индейк", "уток", "гус", "poultry", "chicken", "avian")),
            ("small_ruminants", ("овц", "овец", "коз", "ягнят", "мрс", "sheep", "goat", "ovine", "caprine")),
            ("equine", ("лошад", "жереб", "кобыл", "equine", "horse")),
            ("pets", ("собак", "кош", "щен", "кот", "canine", "feline", "dog", "cat")),
        ]
        matched = [sh for sh, kws in sp_rules if any(w in sp_low for w in kws)]
        if len(matched) == 1:
            c["species_shard"] = matched[0]
        elif len(matched) > 1:
            c["species_shard"] = "multi_species"
    pc = str(c.get("pathogenesis_chain") or "").strip()
    if pc.startswith("{") and pc.endswith("}"):
        try:
            d_obj = ast.literal_eval(pc)
            if isinstance(d_obj, dict):
                lbl = {"nature_of_object": "Природа препарата", "natural_pathogenesis_reference": "Естественный патогенез", "immunological_mechanism": "Иммунологический механизм", "mechanism_limitation": "Ограничения", "pharmacodynamics": "Фармакодинамика", "pharmacokinetics": "Фармакокинетика"}
                parts = [f"{lbl.get(k, k)}: {str(v).strip()}" for k, v in d_obj.items() if str(v or "").strip()]
                if parts:
                    c["pathogenesis_chain"] = " | ".join(parts)
        except Exception:
            pass
    eq = str(c.get("exact_quote") or "").strip()
    if eq.startswith("СОГЛАСОВАНО") or "Заместитель Руководителя" in eq:
        c["exact_quote"] = ""
    qn = str(c.get("quality_notes") or "")
    if str(c.get("status") or "") in ("confirmed", "partially_confirmed") and len(str(c.get("exact_quote") or "").strip()) < 15 and "reasoner_ok:" not in qn:
        c["status"] = "unverified"
        if "quote_missing" not in qn:
            c["quality_notes"] = f"{qn}; quote_missing".strip(" ;,")
    if not str(c.get("clinical_signs") or "").strip():
        blob_s = f"{c.get('fact_summary') or ''} {c.get('pathogenesis_chain') or ''}".lower()
        sign_d = [
            ("кетоз / кетонемия", ("кетоз", "кетонеми", "ketosis", "ketonemia")),
            ("гипокальциемия / родильный парез", ("гипокальциеми", "родильный парез", "hypocalcemia", "milk fever")),
            ("смещение сычуга", ("смещение сычуга", "displaced abomasum", "lda", "rda")),
            ("жировая дистрофия печени", ("жировая дистрофия печени", "жировая инфильтрация печени", "hepatic lipidosis", "fatty liver")),
            ("рубцовый ацидоз", ("ацидоз рубца", "рубцовый ацидоз", "ruminal acidosis", "sara")),
            ("диарея / дегидратация", ("диаре", "дегидратац", "diarrhea", "diarrhoea")),
            ("мастит", ("мастит", "mastitis")),
            ("задержание последа / метрит", ("задержание последа", "эндометрит", "метрит", "retained placenta", "metritis")),
            ("хромота / ламинит", ("хромот", "ламинит", "lameness", "laminitis")),
        ]
        found_s = [lbl for lbl, kws in sign_d if any(w in blob_s for w in kws)]
        if found_s:
            c["clinical_signs"] = ", ".join(found_s)
    blob_all = f"{c.get('fact_summary') or ''} {c.get('pathogenesis_chain') or ''} {c.get('age_group') or ''}".lower()
    if not c.get("matrix_type"):
        for mc, kws in [("colostrum", ("молозив", "colostrum")), ("serum", ("сыворот", "плазм", "в крови", "биохимич", "serum", "plasma", "blood")), ("urine", ("в моче", "кетонури", "urine")), ("rumen_fluid", ("рубцов", "ацидоз рубца", "rumen")), ("milk", ("в молоке", "состав молока", "удой", "in milk")), ("feed", ("в корме", "в рационе", "dmi", "dietary")), ("tissue", ("в печени", "в мышцах", "hepatic", "tissue"))]:
            if any(w in blob_all for w in kws):
                c["matrix_type"] = mc; break
    c.setdefault("lifecycle_stage", "general")
    if not c.get("lifecycle_stage") or c.get("lifecycle_stage") == "general":
        for sc, kws in [("dry_close_up", ("предотёл", "предотел", "перед отёл", "перед отел", "до отёл", "до отел", "close-up", "prepartum")), ("dry_early", ("сухостой", "dry cow")), ("fresh_0_21", ("новотел", "послеотёл", "после отёл", "после отел", "postpartum", "fresh cow")), ("calf_neonatal", ("новорожден", "neonatal")), ("calf_weaning", ("телят", "calf", "weaning"))]:
            if any(w in blob_all for w in kws):
                c["lifecycle_stage"] = sc; break
    if not c.get("evidence_grade"):
        t_v = str(c.get("source_tier") or "tier_3")
        c["evidence_grade"] = "A" if t_v == "tier_1" else ("B" if t_v == "tier_2" else ("C" if t_v == "tier_3" else "D"))
    return c


def sanitize_metric_record(m: Dict[str, Any]) -> Dict[str, Any]:
    """Входной барьер качества числовых норм (metrics): нормализация синонимов аналитов, разметка module_code и отсев шума."""
    import re
    rec = dict(m)
    ac_raw = str(rec.get("analyte_canon") or "").strip()
    ac_low = ac_raw.lower()
    canon_map = {
        "белок общий": "total_protein", "общий белок": "total_protein", "total protein": "total_protein", "белок общий (total protein)": "total_protein",
        "сырой белок": "crude_protein", "сырой белок (сб)": "crude_protein", "кальций": "calcium", "кальций (ca)": "calcium",
        "фосфор": "phosphorus_inorg", "фосфор (p)": "phosphorus_inorg", "фосфор общий": "phosphorus_inorg", "общий фосфор": "phosphorus_inorg",
        "глюкоза": "glucose", "мочевина": "urea", "мочевина (bun)": "urea", "альбумин": "albumin", "креатинин": "creatinine",
        "натрий": "sodium", "калий": "potassium", "магний": "magnesium", "обменная энергия": "metabolizable_energy", "обменная энергия (оэ)": "metabolizable_energy",
        "лизин": "lysine", "метионин": "methionine", "триптофан": "tryptophan", "треонин": "threonine", "аргинин": "arginine",
    }
    ac_norm = canon_map.get(ac_low, ac_raw)
    rec["analyte_canon"] = ac_norm
    sp_low = str(rec.get("species") or "").strip().lower()
    _u_map = {"mmol/l": "ммоль/л", "mmol/л": "ммоль/л", "umol/l": "мкмоль/л", "µmol/l": "мкмоль/л", "meq/l": "мЭкв/л", "мэкв/л": "мЭкв/л", "g/l": "г/л", "g/dl": "г/дл", "mg/dl": "мг/дл", "mg/kg": "мг/кг", "u/l": "Ед/л", "iu/l": "МЕ/л", "days": "дней", "hours": "ч", "min": "мин", "months": "мес", "years": "лет"}
    _u_raw = str(rec.get("unit") or "").strip()
    rec["unit"] = _u_map.get(_u_raw.lower(), _u_raw)
    un_low = rec["unit"].lower()
    if (
        ac_low.startswith("параметр_") or "не указан" in ac_low or not un_low
        or sp_low in ("человек", "крысы", "крыса", "мыши", "мышь", "слон")
        or re.search(r"(коэффициент мета-регрессии|se коэффициента|корреляция_|p-value)", ac_low)
    ):
        rec["status"] = "deprecated"
    sh = str(rec.get("species_shard") or "general")
    if not rec.get("module_code") or rec.get("module_code") == "general_norms":
        if ac_norm.lower() in ("calcium", "phosphorus_inorg", "glucose", "urea", "total_protein", "albumin", "creatinine", "sodium", "potassium", "magnesium", "bhb", "nefa", "ast", "alt", "ggt"):
            rec["module_code"] = "biochem_cattle" if sh == "cattle" else "biochem_general"
        elif ac_norm.lower() in ("crude_protein", "metabolizable_energy", "nel", "crude_fiber", "ndf", "adf", "lysine", "methionine", "tryptophan", "threonine", "arginine"):
            rec["module_code"] = "rations_cattle" if sh == "cattle" else "rations_general"
    blob_m = f"{rec.get('condition') or ''} {rec.get('age_group') or ''} {rec.get('unit') or ''}".lower()
    if not rec.get("matrix_type"):
        for mc, kws in [("colostrum", ("молозив", "colostrum")), ("milk", ("молок", "milk")), ("urine", ("моч", "urine")), ("rumen_fluid", ("рубец", "рубц", "rumen")), ("feed", ("корм", "рацион", "dmi", "feed", "diet", "мдж/кг")), ("serum", ("сыворот", "плазм", "кров", "serum", "plasma", "ммоль/л", "мкмоль/л", "мэкв/л", "ед/л", "г/л"))]:
            if any(w in blob_m for w in kws):
                rec["matrix_type"] = mc; break
    if not rec.get("lifecycle_stage") or rec.get("lifecycle_stage") == "general":
        for sc, kws in [("dry_close_up", ("предотёл", "предотел", "перед отёл", "перед отел", "до отёл", "до отел", "close-up", "prepartum")), ("dry_early", ("сухостой", "dry cow")), ("fresh_0_21", ("новотел", "послеотёл", "после отёл", "после отел", "postpartum", "fresh cow")), ("calf_neonatal", ("новорожден", "neonatal")), ("calf_weaning", ("телят", "calf", "weaning"))]:
            if any(w in blob_m for w in kws):
                rec["lifecycle_stage"] = sc; break
    return rec
