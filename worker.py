from kb_engine.autopilot_core import get_effective_budget, record_process_spend, update_proc_state
import re
import os, sys, json, time, sqlite3, threading
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kb_engine.kb_storage import ensure_jobs_schema, sweep_stale_jobs, get_kb_storage_snapshot, diff_kb_storage_snapshots
from pilot_kb_lab import load_deepseek_api_key, probe_large_pdf_plan, process_pdf_volume_with_audit, load_doc_checkpoints

LOCK_PATH = Path("backups/_job_queue/worker.pid")

def _acquire_singleton_lock() -> bool:
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_PATH.exists():
        try:
            old_pid = int(LOCK_PATH.read_text(encoding="utf-8").strip())
            if old_pid != os.getpid():
                import subprocess as _sp
                _out = _sp.check_output(["tasklist", "/FI", f"PID eq {old_pid}"], text=True, errors="ignore")
                if f" {old_pid} " in _out and "python" in _out.lower():
                    return False
        except Exception:
            pass
    LOCK_PATH.write_text(str(os.getpid()), encoding="utf-8")
    return True

def _open_cx():
    cx = ensure_jobs_schema()
    cx.execute("PRAGMA busy_timeout=60000")
    return cx

HB_MARKER = Path("backups/_job_queue/worker_heartbeat.ts")

def _hb_loop(job_id: str, stop_ev: threading.Event):
    while not stop_ev.wait(5.0):
        try:
            HB_MARKER.parent.mkdir(parents=True, exist_ok=True)
            HB_MARKER.write_text(f"{os.getpid()}|{job_id}|{time.time()}", encoding="utf-8")
        except Exception:
            pass
        try:
            cx = ensure_jobs_schema()
            cx.execute("PRAGMA busy_timeout=5000")
            cx.execute("UPDATE jobs SET heartbeat_at=?, updated_at=? WHERE job_id=? AND status=?", (time.time(), datetime.now().isoformat(), job_id, "running"))
            cx.commit(); cx.close()
        except Exception:
            import traceback
            print(f"[HB_DB_WARN] {traceback.format_exc()}", flush=True)

def run_worker_once() -> bool:
    cx = _open_cx()
    sweep_stale_jobs(180.0, cx)
    row = cx.execute("SELECT * FROM jobs WHERE job_id NOT LIKE 'INST_BATCH_%' AND status=? ORDER BY started_at ASC LIMIT 1", ("queued",)).fetchone()
    if not row:
        cx.close()
        return False
    if str(row["job_id"]).startswith("BATCH_"):
        from kb_engine.multiformat_loader import load_document_pages
        from pilot_kb_lab import prescan_document_value_and_cost, run_deepseek_multithreaded_extraction, save_verified_cards_to_kb
        api_key = load_deepseek_api_key()
        man_path = Path(row["file_path"])
        rep_path = man_path.parent / "report.json"
        man = json.loads(man_path.read_text(encoding="utf-8"))
        flist = man.get("files") or []
        tot_f, tot_pgs = max(1, len(flist)), max(1, sum(int(x.get("useful_pages") or 10) for x in flist))
        stop_ev = threading.Event()
        threading.Thread(target=_hb_loop, args=(row["job_id"], stop_ev), daemon=True).start()
        saved_tot, usd_tot, pgs_done, rep_rows = 0, 0.0, 0, []
        try:
            for idx_f, item in enumerate(flist, 1):
                st_now = cx.execute("SELECT status FROM jobs WHERE job_id=?", (row["job_id"],)).fetchone()
                if st_now and st_now[0] == "paused": return True
                f_pgs = max(1, int(item.get("useful_pages") or 10))
                rep_path.write_text(json.dumps({"pgs_done": pgs_done, "tot_pgs": tot_pgs, "cur_file_pgs": f_pgs, "rows": rep_rows}, ensure_ascii=False), encoding="utf-8")
                cx.execute("UPDATE jobs SET status=?, cur_vol=?, tot_vols=?, step_text=?, updated_at=?, heartbeat_at=? WHERE job_id=?", ("running", idx_f - 1, tot_f, f"Файл {idx_f}/{tot_f}: {item['name']} ({f_pgs} стр.)...", datetime.now().isoformat(), time.time(), row["job_id"]))
                cx.commit()
                t_f0 = time.time()
                fb = Path(item["path"]).read_bytes()
                sc = prescan_document_value_and_cost(load_document_pages(item["name"], fb), fb, item["name"], 0)
                act_pgs = len(sc.get("useful_pages") or []) or f_pgs
                c_ext, c_sav, m_sav, f_usd = 0, 0, 0, 0.0
                src_map = {}
                exp_cards = max(1, int(round(act_pgs * 1.4)))
                if sc.get("useful_pages"):
                    res = run_deepseek_multithreaded_extraction(sc, api_key, man.get("routing_mode", "auto"), int(man.get("workers", 4)), man.get("source_name") or item["name"], save_brands=bool(man.get("save_brands", True)))
                    cards = res.get("cards") or []
                    c_ext = len(cards)
                    for c in cards:
                        c["audit_status"] = "green"
                        cm_cnt = len(c.get("metrics") or [])
                        m_sav += cm_cnt
                        for s_nm in (c.get("sources") or [item["name"]]):
                            s_k = str(s_nm).strip()[:140] or item["name"]
                            if s_k not in src_map:
                                src_map[s_k] = {"source": s_k, "file": item["name"], "cards": 0, "metrics": 0}
                            src_map[s_k]["cards"] += 1
                            src_map[s_k]["metrics"] += cm_cnt
                    c_sav, _ = save_verified_cards_to_kb(cards, res.get("scan_meta"))
                    saved_tot += c_sav
                    f_usd = float((res.get("stats") or {}).get("usd", 0.0))
                    usd_tot += f_usd
                comp_pct = min(100, int(round((c_ext / exp_cards) * 100))) if c_ext > 0 else 0
                pgs_done += act_pgs
                rep_rows.append({"file": item["name"], "path": item["path"], "pages": act_pgs, "extracted": c_ext, "saved": c_sav, "metrics": m_sav, "completeness": comp_pct, "sources": list(src_map.values()), "min": round((time.time() - t_f0) / 60.0, 2), "usd": round(f_usd, 4), "weak": bool((act_pgs >= 5 and c_sav < 3) or comp_pct < 65)})
                rep_path.write_text(json.dumps({"pgs_done": pgs_done, "tot_pgs": tot_pgs, "cur_file_pgs": 0, "rows": rep_rows}, ensure_ascii=False), encoding="utf-8")
            cx.execute("UPDATE jobs SET status=?, cur_vol=?, tot_vols=?, step_text=?, updated_at=?, heartbeat_at=? WHERE job_id=?", ("done", tot_f, tot_f, f"Пакет завершён (+{saved_tot} карт., расход ${usd_tot:.4f})", datetime.now().isoformat(), time.time(), row["job_id"]))
            cx.commit()
        except Exception as exc:
            cx.execute("UPDATE jobs SET status=?, step_text=?, updated_at=? WHERE job_id=?", ("failed", f"Ошибка пакета: {str(exc)[:140]}", datetime.now().isoformat(), row["job_id"]))
            cx.commit()
        finally:
            stop_ev.set(); cx.close()
        return True
    jid = row["job_id"]
    cx.execute(
        "UPDATE jobs SET status=?, heartbeat_at=?, updated_at=? WHERE job_id=?",
        ("running", time.time(), datetime.now().isoformat(), jid),
    )
    cx.commit()
    stop_ev = threading.Event()
    t_hb = threading.Thread(target=_hb_loop, args=(jid, stop_ev), daemon=True)
    t_hb.start()
    try:
        t0 = time.time()
        snap_before = get_kb_storage_snapshot()
        if jid.startswith("STD_BATCH_"):
            from pilot_kb_lab import run_mandatory_standards_queue
            _sm = json.loads(row["targets_json"] or "{}")
            _ak = load_deepseek_api_key()
            def _scb():
                r_s = cx.execute("SELECT status FROM jobs WHERE job_id=?", (jid,)).fetchone()
                return "manual_pause" if (not r_s or r_s["status"] == "paused") else ""
            def _pcb(c_i, t_i, msg_i):
                cx.execute("UPDATE jobs SET cur_vol=?, tot_vols=?, step_text=?, heartbeat_at=?, updated_at=? WHERE job_id=?", (c_i, max(1, t_i), msg_i, time.time(), datetime.now().isoformat(), jid)); cx.commit()
            _qres = run_mandatory_standards_queue(_ak, limit=int(_sm.get("limit") or 0), max_minutes=float(_sm.get("max_minutes") or 0), progress_cb=_pcb, stop_check_cb=_scb)
            _fst = "paused" if (_qres.get("stopped_reason") and _qres["remaining"] > 0) else "done"
            _fmsg = f"Пауза (осталось {_qres['remaining']} стандартов)" if _fst == "paused" else f"Стандарты сформированы (+{_qres['saved_cards']} карт., расход ${_qres['usd']:.4f})"
            cx.execute("UPDATE jobs SET status=?, step_text=?, updated_at=? WHERE job_id=?", (_fst, _fmsg, datetime.now().isoformat(), jid)); cx.commit()
            return True
        _fp = Path(str(row["file_path"] or ""))
        if not _fp.is_file() or _fp.stat().st_size == 0:
            raise FileNotFoundError(f"Файл отсутствует в очереди ({_fp.name}) — выберите PDF заново в окне загрузки")
        fb = _fp.read_bytes()
        plan = probe_large_pdf_plan(fb, row["file_name"], 20)
        tot_v = len(plan["volumes"])
        targets = json.loads(row["targets_json"] or "[]")
        ds_key = load_deepseek_api_key()
        logs = []
        tot_saved = 0
        tot_usd = 0.0
        for k, vi in enumerate(targets, 1):
            st_now = cx.execute("SELECT status FROM jobs WHERE job_id=?", (jid,)).fetchone()
            if st_now and st_now["status"] == "paused":
                break
            _fh_w = plan["file_hash"]; _dv_w = {x for k, v in load_doc_checkpoints().items() if k == _fh_w for x in (v.get("done_vols") or list())}
            if vi in _dv_w:
                continue
            ps, pe = plan["volumes"][vi - 1]
            _tv0 = time.time(); _m_before = int(cx.execute("SELECT COUNT(*) FROM metrics").fetchone()[0])
            _hist_m = [float(x) for lg in logs for x in re.findall(r"время\s+([0-9.]+)\s+мин", str(lg)) if 1.5 <= float(x) <= 180.0]
            _base_vm = (sum(_hist_m[-3:]) / len(_hist_m[-3:])) if _hist_m else (24.0 if bool(row["ai_audit"]) else 14.0)
            _w_done = {1: 0.02, 2: 0.12, 3: 0.42, 4: 0.90}
            def _cb(sn, stot, smsg):
                _el_v = max(0.1, (time.time() - _tv0) / 60.0)
                _wd = _w_done.get(int(sn), 0.5)
                _est_tot_v = max(_el_v + 0.5, (_el_v / _wd) if int(sn) >= 3 else _base_vm)
                _rem_v = max(0.2, round(_est_tot_v - _el_v, 1))
                _st_str = f"Том {vi}/{tot_v} [{k}/{len(targets)}] | Шаг {sn}/{stot}: {smsg} | Том: прошло {round(_el_v, 1)} мин, осталось ~{_rem_v} мин"
                cx.execute(
                    "UPDATE jobs SET cur_vol=?, tot_vols=?, step_text=?, heartbeat_at=?, updated_at=? WHERE job_id=?",
                    (vi, tot_v, _st_str, time.time(), datetime.now().isoformat(), jid),
                )
                cx.commit()
            vr = process_pdf_volume_with_audit(
                fb, row["file_name"], vi, ps, pe, ds_key, "auto", 6,
                row["source_name"], bool(row["save_brands"]), bool(row["ai_audit"]), step_cb=_cb
            )
            sv = int(vr.get("saved") or 0)
            rc = int(vr.get("recall_pct") or 0)
            us = float(vr.get("usd") or 0.0)
            tot_saved += sv
            tot_usd += us
            ic = "🟢" if rc >= 85 else ("🟡" if rc >= 60 else "🔴")
            _m_add = max(0, int(cx.execute("SELECT COUNT(*) FROM metrics").fetchone()[0]) - _m_before)
            logs.append(f"{ic} **Том {vi}/{tot_v} (стр. {ps}-{pe}):** +{sv} карт., +{_m_add} метрик, полнота {rc}%, {vr.get('qc_summary', 'аудит БД: ОК')}, время {round((time.time()-_tv0)/60.0, 2)} мин, расход {us:.4f} USD ({us*3.25:.3f} BYN)")
            cx.execute(
                "UPDATE jobs SET log_json=?, heartbeat_at=?, updated_at=? WHERE job_id=?",
                (json.dumps(logs, ensure_ascii=False), time.time(), datetime.now().isoformat(), jid),
            )
            cx.commit()
        snap_after = get_kb_storage_snapshot()
        sdiff = diff_kb_storage_snapshots(snap_before, snap_after)
        st_end = cx.execute("SELECT status FROM jobs WHERE job_id=?", (jid,)).fetchone()
        _dv_end = load_doc_checkpoints().get(plan["file_hash"], {}).get("done_vols", [])
        _all_done = all(v in _dv_end for v in targets)
        fin_st = "paused" if ((st_end and st_end["status"] == "paused") or not _all_done) else "completed"
        cx.execute(
            "UPDATE jobs SET status=?, storage_diff_json=?, step_text=?, updated_at=? WHERE job_id=?",
            (fin_st, json.dumps(sdiff, ensure_ascii=False), "Готово", datetime.now().isoformat(), jid),
        )
        try:
            try:
                from pilot_kb_lab import backfill_quotes_from_local_pdf as _bf_w
                for _ in range(40):
                    _rw = _bf_w(ds_key, row["source_name"] or "", row["file_name"] or "", max_pages_batch=8)
                    if _rw.get("error") or _rw["pages_done"] <= 0 or _rw["remaining_cards"] <= 0: break
            except Exception:
                import traceback
                print(f"[BACKFILL ERR]\n{traceback.format_exc()}", flush=True)
            from pilot_kb_lab import extract_module_hypotheses_for_source
            if fin_st == "completed" and tot_saved > 0:
                extract_module_hypotheses_for_source(row["source_name"] or row["file_name"] or "", load_deepseek_api_key(), max_cards=40)
                from kb_maintenance_daemon import ensure_maintenance_daemon_running
                ensure_maintenance_daemon_running(f"Автозапуск после загрузки: {fname[:45]}")
        except Exception:
            pass
        if tot_saved > 0 or tot_usd > 0:
            _rc_vals = [int(m) for lg in logs for m in re.findall(r"полнота\s+(\d+)%", str(lg))]
            _avg_rc = int(round(sum(_rc_vals) / len(_rc_vals))) if _rc_vals else 0
            cx.execute(
                "INSERT INTO ingest_runs (ts, source_name, file_name, pages, cards_added, metrics_added, elapsed_sec, cost_usd, cost_byn, completeness_pct, storage_diff_json) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (datetime.now().isoformat(), row["source_name"], row["file_name"], len(targets)*20, tot_saved, (sdiff.get("metrics_added") or 0) if isinstance(sdiff, dict) else 0, round(time.time()-t0, 1), round(tot_usd, 4), round(tot_usd*3.25, 4), _avg_rc, json.dumps(sdiff, ensure_ascii=False)),
            )
        cx.commit()
    except Exception as exc:
        cx.execute(
            "UPDATE jobs SET status=?, error_text=?, updated_at=? WHERE job_id=?",
            ("failed", str(exc)[:400], datetime.now().isoformat(), jid),
        )
        cx.commit()
    finally:
        stop_ev.set()
        cx.close()
    return True

if __name__ == "__main__":
    if _acquire_singleton_lock():
        try:
            while True:
                try:
                    if not run_worker_once():
                        time.sleep(2.0)
                except Exception as _w_exc:
                    import traceback
                    print(f"[WORKER RETRY] {_w_exc}\n{traceback.format_exc()}", flush=True)
                    time.sleep(3.0)
        finally:
            try:
                LOCK_PATH.unlink(missing_ok=True)
            except Exception:
                pass
