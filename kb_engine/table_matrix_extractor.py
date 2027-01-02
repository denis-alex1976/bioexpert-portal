
class _ReqResp:
    def __init__(self, r): self._r = r; self.status = r.status_code
    def read(self): return self._r.content
    def __enter__(self): return self
    def __exit__(self, *a): self._r.close()

def _requests_urlopen(req, timeout=55):
    import requests
    hdrs = dict(req.header_items()) if hasattr(req, "header_items") else {}
    hdrs.setdefault("User-Agent", "BioExpertPortal/1.0")
    if getattr(req, "data", None) is not None:
        r = requests.post(req.full_url, data=req.data, headers=hdrs, timeout=timeout)
    else:
        r = requests.get(req.full_url, headers=hdrs, timeout=timeout)
    r.raise_for_status()
    return _ReqResp(r)

import hashlib, json, re, sqlite3, urllib.request
from datetime import datetime
from pathlib import Path
import pymupdf
from kb_engine.autopilot_core import db_write_with_retry

STATE_FILE = Path("knowledge_core/table_matrix_state.json")
DB_PATH = "knowledge_core/kb.sqlite"
KW_RE = re.compile(r"(г/кг|мг/кг|мдж|мг/сут|мг/мл|рацион|корм|питательн|дозиров|сух\w*\s+вещ|dry\s*matter|\bcp\b|\bndf\b|\badf\b|\bnel\b|mg/kg|\biu\b|табл)", re.I)

def _load_state() -> dict:
    if STATE_FILE.exists():
        try: return json.loads(STATE_FILE.read_text(encoding="utf-8-sig"))
        except Exception: pass
    return {"done_hashes": [], "cur_hash": "", "cur_page": 0, "cards_added": 0, "metrics_added": 0}

def _save_state(st: dict):
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")

def _ds_chat_json(api_key: str, sys_p: str, usr_p: str) -> dict:
    from pilot_kb_lab import DS_PRICING, TOKEN_LEDGER_FILE, USD_TO_BYN
    body = json.dumps({"model": "deepseek-chat", "temperature": 0.1, "response_format": {"type": "json_object"}, "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}]}).encode("utf-8")
    req = urllib.request.Request("https://" + ".".join(("api", "deepseek", "com")) + "/chat/completions", data=body, headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "BioExpertPortal/1.0"})
    with _requests_urlopen(req, timeout=90) as resp:
        d = json.loads(resp.read().decode("utf-8"))
    u = d.get("usage") or {}
    pt, ct = int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))
    ch = int(u.get("prompt_cache_hit_tokens", 0))
    pr = DS_PRICING.get("deepseek-chat", {"hit": 0.028, "miss": 0.28, "out": 0.42})
    usd = round(((pt - ch) * pr["miss"] + ch * pr["hit"] + ct * pr["out"]) / 1_000_000.0, 6)
    with TOKEN_LEDGER_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "model": "deepseek-chat", "prompt_tokens": pt, "cache_hit_tokens": ch, "completion_tokens": ct, "usd": usd, "byn": round(usd * USD_TO_BYN, 4), "source": "daemon_3_table_matrix"}, ensure_ascii=False) + "\n")
    return json.loads(d["choices"][0]["message"]["content"])

def step_extract_table_matrix(api_key: str) -> tuple:
    st = _load_state()
    done_set = set(st.get("done_hashes") or [])
    lib_pdfs = sorted(Path(r"D:\BIOEXPERT_PORTABLE\БИБЛИОТЕКА\!\ОБРАБОТАНО").rglob("*.pdf")) if Path(r"D:\BIOEXPERT_PORTABLE\БИБЛИОТЕКА\!\ОБРАБОТАНО").exists() else []
    pdfs = sorted(Path("backups/_job_queue").glob("*.pdf")) + lib_pdfs
    cx = sqlite3.connect(DB_PATH, timeout=30.0)
    inst_re = re.compile(r"(инструкц\w*\s+по\s+(ветеринарн\w+\s+)?применен|листок[-\s]?вкладыш|наставлен\w*\s+по\s+применен|согласовано\s+(россельхознадзор|департамент\w*\s+ветеринар))", re.I)
    h_map = {r[0]: r[1] for r in cx.execute("SELECT DISTINCT file_hash, source_name FROM jobs WHERE COALESCE(file_hash,'') != '' AND COALESCE(source_name,'') != '' AND job_id NOT LIKE 'INST%' AND COALESCE(file_path,'') NOT LIKE '%_inst_queue%' AND LOWER(COALESCE(source_name,'')) != 'auto'").fetchall() if not inst_re.search(str(r[1]))}
    for lp in lib_pdfs:
        if not inst_re.search(lp.name): h_map.setdefault(lp.stem, lp.stem.lstrip("!- "))
    target = next((p for p in pdfs if p.stem in h_map and p.stem not in done_set), None)
    if not target:
        cx.close(); return 0, 0, "Таблицы PDF: архив проверен", len(done_set), max(1, len(h_map))
    src_name = h_map[target.stem]
    cov_pages = {int(r[0]) for r in cx.execute("SELECT DISTINCT page_num FROM cards WHERE sources_json LIKE ? AND record_type IN ('nutrition_norm','drug_dosage_pk')", (f"%{src_name[:40]}%",)).fetchall() if r[0]}
    cx.close()
    doc = pymupdf.open(str(target))
    head_txt = "\n".join((doc[i].get_text("text") or "") for i in range(min(2, len(doc))))
    if inst_re.search(head_txt):
        doc.close(); done_set.add(target.stem); st["done_hashes"] = sorted(done_set); _save_state(st)
        return 0, 0, f"Пропущена инструкция: {src_name[:24]}", len(done_set), max(1, len(h_map))
    start_p = int(st.get("cur_page", 0)) if st.get("cur_hash") == target.stem else 0
    found_txt, found_pg = "", 0
    for pno in range(start_p, len(doc)):
        if (pno + 1) in cov_pages: continue
        pg = doc[pno]
        txt = pg.get_text("text") or ""
        if not KW_RE.search(txt): continue
        tabs = pg.find_tables()
        if tabs and len(tabs.tables) > 0:
            found_pg = pno + 1
            md_tabs = "\n\n".join(t.to_markdown() for t in tabs.tables[:3])[:5500]
            found_txt = f"Источник: {src_name} | Стр. {found_pg}\n{md_tabs}"
            st["cur_hash"], st["cur_page"] = target.stem, pno + 1
            _save_state(st)
            break
    doc.close()
    if not found_txt:
        done_set.add(target.stem); st["done_hashes"] = sorted(done_set); st["cur_hash"] = ""; st["cur_page"] = 0; _save_state(st)
        return 0, 0, f"PDF {src_name[:28]} завершён", len(done_set), max(1, len(h_map))
    sys_p = 'Извлеки из научной таблицы кормов или дозировок строгий JSON: {"cards":[{"record_type":"nutrition_norm|drug_dosage_pk","species_shard":"cattle|swine|poultry|small_ruminants|equine|pets|general","species":"вид","fact_summary":"краткий факт","exact_quote":"дословная строка/заголовок из таблицы >=25 симв","metrics":[{"analyte_canon":"показатель","unit":"ед","min_val":null,"max_val":null,"exact_val":null,"source_table":"название таблицы","metric_kind":"nutrition_norm|drug_dosage","basis":"DM|as_fed|BW|per_head_day"}]}]}. Если таблица не про корма и не про дозировки, верни {"cards":[]}.'
    res = _ds_chat_json(api_key, sys_p, found_txt)
    ops, c_add, m_add = [], 0, 0
    for c in (res.get("cards") or []):
        rt = str(c.get("record_type") or "")
        eq = str(c.get("exact_quote") or "").strip()
        if rt not in ("nutrition_norm", "drug_dosage_pk") or len(eq) < 20: continue
        chash = hashlib.sha256(f"{src_name}|{found_pg}|{eq}".encode("utf-8")).hexdigest()[:24]
        mf_id = f"MF-TBL-{chash[:12].upper()}"
        sh = str(c.get("species_shard") or "general")
        sp = str(c.get("species") or "КРС")
        ops.append(("INSERT OR IGNORE INTO cards (mf_id,content_hash,species,status,source_tier,ruleset_version,fact_summary,exact_quote,sources_json,page_num,updated_at,species_shard,record_type) VALUES (?,?,?,'unverified','tier_2','tbl_matrix_1.0',?,?,?,?,?,?,?)", (mf_id, chash, sp, str(c.get("fact_summary") or eq[:180]), eq, json.dumps([src_name], ensure_ascii=False), found_pg, datetime.now().isoformat(timespec="seconds"), sh, rt)))
        c_add += 1
        for m in (c.get("metrics") or []):
            if m.get("min_val") is None and m.get("max_val") is None and m.get("exact_val") is None: continue
            ops.append(("INSERT INTO metrics (mf_id,analyte_canon,species,unit,min_val,max_val,exact_val,source_table,status,source_tier,species_shard,source_name,metric_kind,basis) VALUES (?,?,?,?,?,?,?,?,'unverified','tier_2',?,?,?,?)", (mf_id, str(m.get("analyte_canon") or ""), sp, str(m.get("unit") or ""), m.get("min_val"), m.get("max_val"), m.get("exact_val"), str(m.get("source_table") or f"Табл. стр. {found_pg}"), sh, src_name, str(m.get("metric_kind") or "nutrition_norm"), str(m.get("basis") or ""))))
            m_add += 1
    if ops: db_write_with_retry("daemon_3", ops)
    st["cards_added"] = int(st.get("cards_added", 0)) + c_add
    st["metrics_added"] = int(st.get("metrics_added", 0)) + m_add
    _save_state(st)
    return c_add, m_add, f"Таблицы: {src_name[:24]} (стр. {found_pg}, +{c_add} карт.)", len(done_set), max(1, len(h_map))
