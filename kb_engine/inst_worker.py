import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import os, time, json, hashlib, importlib.util
from pathlib import Path
from datetime import datetime
from kb_engine.kb_storage import ensure_jobs_schema
from pilot_kb_lab import load_deepseek_api_key, extract_pages_from_uploaded_doc

_sp = importlib.util.spec_from_file_location("instruction_parser", os.path.join(os.path.dirname(os.path.abspath(__file__)), "instruction_parser.py"))
_mp = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(_mp)

def run_inst_worker():
    cx = ensure_jobs_schema()
    row = cx.execute("SELECT * FROM jobs WHERE job_id LIKE ? AND status IN (?,?) ORDER BY started_at ASC LIMIT 1", ("INST_BATCH_%", "queued", "running")).fetchone()
    if not row: return
    jid = row["job_id"]; ak = load_deepseek_api_key()
    try:
        meta = json.loads(row["targets_json"] or "{}")
        logs = json.loads(row["log_json"] or "[]")
        cx.execute("UPDATE jobs SET status=?, heartbeat_at=? WHERE job_id=?", ("running", time.time(), jid)); cx.commit()
        if meta.get("task") == "tier2_audit":
            t0_w = time.time(); max_min = float(meta.get("max_minutes") or 0)
            def _stop_chk():
                st = cx.execute("SELECT status FROM jobs WHERE job_id=?", (jid,)).fetchone()
                if not st or st[0] == "paused": return "manual_pause"
                if max_min > 0 and (time.time() - t0_w) >= max_min * 60.0: return "time_limit"
                return ""
            def _t2_cb(c, t, tn):
                cx.execute("UPDATE jobs SET cur_vol=?, tot_vols=?, step_text=?, heartbeat_at=? WHERE job_id=?", (c, max(1, t), f"[{c}/{t}] Tier 2 v2.0: {tn}", time.time(), jid)); cx.commit()
            res = _mp.upgrade_instructions_tier2_v2(ak, mode=meta.get("mode", "upgrade_v2"), limit=int(meta.get("limit") or 0), progress_cb=_t2_cb, stop_check_cb=_stop_chk)
            logs.append(f"🧬 Tier 2 v2.0: обновлено **{res['upgraded']}** шт., осталось **{res['remaining']}** шт., расход **{res['usd']:.4f} USD** ({res['usd']*3.25:.2f} BYN)")
            fin_st = "paused" if (res.get("stopped_reason") and res["remaining"] > 0) else "done"
            fin_msg = f"Пауза (осталось {res['remaining']} шт. — можно продолжить позже)" if fin_st == "paused" else "Актуализация Tier 2 v2.0 завершена"
            cx.execute("UPDATE jobs SET status=?, step_text=?, log_json=?, updated_at=? WHERE job_id=?", (fin_st, fin_msg, json.dumps(logs, ensure_ascii=False), datetime.now().isoformat(), jid)); cx.commit()
            return
        files = meta.get("files", []); cat = meta.get("category", "auto"); t2 = bool(meta.get("tier2", True))
        for idx, fi in enumerate(files, 1):
            st = cx.execute("SELECT status FROM jobs WHERE job_id=?", (jid,)).fetchone()
            if not st or st[0] == "paused": return
            fp = Path(fi["path"]); fn = fi["name"]
            def _step(msg, _i=idx, _f=fn): cx.execute("UPDATE jobs SET cur_vol=?, step_text=?, heartbeat_at=? WHERE job_id=?", (_i, f"[{_i}/{len(files)}] {_f} | {msg}", time.time(), jid)); cx.commit()
            _step("Шаг 1/3: Чтение и OCR страниц...")
            pgs = extract_pages_from_uploaded_doc(type("F", (), {"name": fn, "getvalue": lambda s, b=fp.read_bytes(): b})())
            rt = chr(10).join([p.get("text", "") for p in pgs])
            ex = _mp.find_existing_instruction(cx, rt, fn)
            if ex:
                logs.append(f"⏭️ **{fn}:** уже в базе ({ex[0]})")
            else:
                try:
                    res = _mp.parse_and_enrich_instruction(rt, fn, cat, ak, use_reasoner_tier2=t2, progress_cb=_step)
                    logs.append(f"🟢 **{fn} -> {res['inst_id']} ({res['tier1'].get('trade_name')}):** время {res['elapsed_min']} мин, расход {res['usd']:.4f} USD ({res['usd']*3.25:.3f} BYN)")
                except Exception as f_err:
                    logs.append(f"⚠️ **{fn}:** пропущено из-за ошибки ({f_err})")
            cx.execute("UPDATE jobs SET cur_vol=?, log_json=?, updated_at=?, heartbeat_at=? WHERE job_id=?", (idx, json.dumps(logs, ensure_ascii=False), datetime.now().isoformat(), time.time(), jid)); cx.commit()
        cx.execute("UPDATE jobs SET status=?, step_text=?, updated_at=? WHERE job_id=?", ("done", "Пакет инструкций обработан", datetime.now().isoformat(), jid)); cx.commit()
    except Exception as ex_e:
        cx.execute("UPDATE jobs SET status=?, step_text=?, updated_at=? WHERE job_id=?", ("failed", f"Ошибка: {ex_e}", datetime.now().isoformat(), jid)); cx.commit()

if __name__ == "__main__": run_inst_worker()
