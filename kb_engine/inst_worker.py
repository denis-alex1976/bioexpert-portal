import time, json, hashlib
from pathlib import Path
from datetime import datetime
from kb_engine.kb_storage import ensure_jobs_schema
import os, importlib.util
_sp_ip = importlib.util.spec_from_file_location("instruction_parser", os.path.join(os.path.dirname(os.path.abspath(__file__)), "instruction_parser.py"))
_mod_ip = importlib.util.module_from_spec(_sp_ip); _sp_ip.loader.exec_module(_mod_ip)
parse_and_enrich_instruction = _mod_ip.parse_and_enrich_instruction
from pilot_kb_lab import load_deepseek_api_key, extract_pages_from_uploaded_doc
def run_inst_worker():
    cx = ensure_jobs_schema()
    row = cx.execute("SELECT * FROM jobs WHERE job_id LIKE ? AND status IN (?,?) ORDER BY started_at ASC LIMIT 1", ("INST_BATCH_%", "queued", "running")).fetchone()
    if not row: return
    jid = row["job_id"]; ak = load_deepseek_api_key()
    meta = json.loads(row["targets_json"] or "{}")
    files = meta.get("files", []); cat = meta.get("category", "vaccine"); t2 = bool(meta.get("tier2", True))
    logs = json.loads(row["log_json"] or "[]")
    cx.execute("UPDATE jobs SET status=?, heartbeat_at=? WHERE job_id=?", ("running", time.time(), jid)); cx.commit()
    for idx, fi in enumerate(files, 1):
        st = cx.execute("SELECT status FROM jobs WHERE job_id=?", (jid,)).fetchone()
        if not st or st[0] == "paused": return
        fp = Path(fi["path"]); fn = fi["name"]
        cx.execute("UPDATE jobs SET cur_vol=?, step_text=?, heartbeat_at=? WHERE job_id=?", (idx, f"[{idx}/{len(files)}] Разбор и Tier 2: {fn}...", time.time(), jid)); cx.commit()
        pgs = extract_pages_from_uploaded_doc(type("F", (), {"name": fn, "getvalue": lambda s, b=fp.read_bytes(): b})())
        rt = chr(10).join([p.get("text", str()) for p in pgs])
        ch = hashlib.sha256(rt[:12000].encode("utf-8")).hexdigest()[:20]
        ex = cx.execute("SELECT inst_id FROM product_instructions WHERE content_hash=?", (ch,)).fetchone()
        if ex: logs.append(f"⏭️ **{fn}:** уже в базе ({ex[0]})")
        else:
            res = parse_and_enrich_instruction(rt, fn, cat, ak, use_reasoner_tier2=t2)
            logs.append(f"🟢 **{fn} -> {res['inst_id']}:** время {res['elapsed_min']} мин, расход {res['usd']:.4f} USD ({res['usd']*3.25:.3f} BYN)")
        cx.execute("UPDATE jobs SET cur_vol=?, log_json=?, updated_at=?, heartbeat_at=? WHERE job_id=?", (idx, json.dumps(logs, ensure_ascii=False), datetime.now().isoformat(), time.time(), jid)); cx.commit()
    cx.execute("UPDATE jobs SET status=?, step_text=?, updated_at=? WHERE job_id=?", ("done", "Пакет инструкций обработан", datetime.now().isoformat(), jid)); cx.commit()
if __name__ == "__main__": run_inst_worker()
