import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import os, sys, time, json, sqlite3, subprocess
from pathlib import Path
from datetime import datetime

STATE_FILE = Path("knowledge_core/kb_maintenance_state.json")
EVENTS_FILE = Path("knowledge_core/kb_maintenance_events.jsonl")
PID_FILE = Path("backups/_job_queue/kb_maint.pid")
DB_PATH = "knowledge_core/kb.sqlite"

def load_maint_state() -> dict:
    default = {
        "enabled": True, "status": "idle", "stage_idx": 1, "stage_name": "Ожидание запуска",
        "trigger_reason": "", "started_at": "", "updated_at": "", "last_completed_at": "",
        "stats": {"hygiene_fixed": 0, "quotes_added": 0, "cards_confirmed": 0, "cards_deprecated": 0, "hyp_activated": 0, "alts_added": 0},
        "last_report": "", "unread_alert": "",
    }
    if STATE_FILE.exists():
        try: default.update(json.loads(STATE_FILE.read_text(encoding="utf-8")))
        except Exception: pass
    return default

def save_maint_state(st: dict):
    st["updated_at"] = datetime.now().isoformat()
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")

def log_maint_event(msg: str, level: str = "info"):
    EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "level": level, "msg": msg}, ensure_ascii=False) + "\n")


def _get_ledger_usd() -> float:
    try:
        from pilot_kb_lab import get_total_token_ledger_summary
        val = round(float(get_total_token_ledger_summary().get("all_usd", 0.0)), 6)
        p = Path("knowledge_core/ds_pricing_state.json")
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            if round(float(d.get("total_usd", -1.0)), 6) != val:
                d["total_usd"] = val
                p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        return val
    except Exception:
        return 0.0

def _set_stage(st: dict, idx: int, name: str):
    st["stage_idx"] = idx
    st["tot_stages"] = 5
    st["stage_name"] = name
    st["stage_started_at"] = datetime.now().isoformat()

def is_worker_busy() -> bool:
    try:
        cx = sqlite3.connect(DB_PATH, timeout=60.0)
        cnt = cx.execute("SELECT COUNT(*) FROM jobs WHERE status='running'").fetchone()[0]
        cx.close(); return cnt > 0
    except Exception: return False

def ensure_maintenance_daemon_running(trigger_reason: str = "Автозапуск платформы"):
    with open("knowledge_core/kb_maintenance_events.jsonl", "a", encoding="utf-8") as _ef: _ef.write(json.dumps({"ts": datetime.now().isoformat(), "event": "blocked_legacy_daemon", "reason": trigger_reason}, ensure_ascii=False) + "\n")
    return False
    # AUTOPILOT_V2_REPLACED
    return
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    if PID_FILE.exists():
        try:
            pid = int(PID_FILE.read_text(encoding="utf-8").strip())
            res = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True, creationflags=0x08000000)
            if str(pid) in res.stdout: return False
        except Exception: pass
    st = load_maint_state()
    if not st.get("enabled", True): return False
    st["trigger_reason"] = trigger_reason
    save_maint_state(st)
    subprocess.Popen([sys.executable, str(Path(__file__).resolve())], creationflags=0x08000000 | 0x00000008)
    return True

def _step_hygiene() -> int:
    from kb_engine.kb_storage import sanitize_card_record
    import kb_validator
    healed_v = int(kb_validator.auto_heal_kb() or 0)
    kb_validator.run_kb_validation(True)
    cx = sqlite3.connect(DB_PATH, timeout=60.0); cx.row_factory = sqlite3.Row; fixed = 0
    try:
        for r in cx.execute("SELECT * FROM cards WHERE status != 'deprecated' AND (species_shard='general' OR TRIM(COALESCE(clinical_signs,''))='' OR TRIM(COALESCE(matrix_type,''))='') LIMIT 400").fetchall():
            rd = dict(r); clean = sanitize_card_record(rd)
            if clean.get("species_shard") != rd.get("species_shard") or clean.get("clinical_signs") != rd.get("clinical_signs") or clean.get("matrix_type") != rd.get("matrix_type"):
                cx.execute("UPDATE cards SET species_shard=?, clinical_signs=?, matrix_type=?, lifecycle_stage=?, evidence_grade=? WHERE mf_id=?",
                           (clean.get("species_shard"), clean.get("clinical_signs",""), clean.get("matrix_type",""), clean.get("lifecycle_stage","general"), clean.get("evidence_grade","C"), rd["mf_id"]))
                cx.execute("UPDATE metrics SET species_shard=? WHERE mf_id=?", (clean.get("species_shard"), rd["mf_id"]))
                fixed += 1
        cx.commit()
    finally:
        cx.close()
    return fixed + healed_v

def _step_backfill_quotes(api_key: str) -> int:
    from pilot_kb_lab import backfill_quotes_from_local_pdf
    cx = sqlite3.connect(DB_PATH, timeout=60.0)
    jobs = cx.execute("SELECT DISTINCT source_name, file_name FROM jobs WHERE status='completed' ORDER BY rowid DESC LIMIT 15").fetchall()
    cx.close()
    for sn, fn in jobs:
        rb = backfill_quotes_from_local_pdf(api_key, sn or "", fn or "", max_pages_batch=4)
        if rb.get("pages_done", 0) > 0: return int(rb.get("updated", 0))
    return 0

def _step_reasoner_cards(api_key: str, priority_only: bool = False, parallel_batches: int = 1) -> tuple:
    from pilot_kb_lab import audit_kb_conflicts_and_unverified_with_reasoner
    cx = sqlite3.connect(DB_PATH, timeout=60.0)
    seq = [("conflict", "cattle"), ("conflict", "Все"), ("unverified", "cattle"), ("unverified", "Все")] if priority_only else [("unverified", "Все"), ("partially_confirmed", "cattle"), ("partially_confirmed", "Все")]
    for st_n, sh in seq:
        q = "SELECT COUNT(*) FROM cards WHERE status=? AND COALESCE(quality_notes,'') NOT LIKE 'reasoner_keep_final:%'"
        p = [st_n] + (["cattle"] if sh == "cattle" else [])
        if sh == "cattle": q += " AND species_shard=?"
        if st_n == "partially_confirmed": q += " AND LENGTH(TRIM(COALESCE(exact_quote,''))) >= 15"
        if cx.execute(q, p).fetchone()[0] > 0:
            cx.close()
            rc = audit_kb_conflicts_and_unverified_with_reasoner(api_key, target_status=st_n, batch_size=4, species_shard=sh, parallel_batches=parallel_batches)
            return int(rc.get("checked", 0)), int(rc.get("confirmed", 0)), int(rc.get("deprecated", 0)), f"{st_n} ({sh})"
    cx.close(); return 0, 0, 0, ""

def _step_review_hypotheses(api_key: str) -> int:
    from pilot_kb_lab import audit_draft_hypotheses_with_reasoner
    cx = sqlite3.connect(DB_PATH, timeout=60.0)
    cnt = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft' AND TRIM(COALESCE(ai_review_json,'')) = ''").fetchone()[0]
    cx.close()
    if cnt <= 0:
        return 0
    res = audit_draft_hypotheses_with_reasoner(api_key, batch_size=6, module_filter="Все") or {}
    return int(res.get("activated", 0) or res.get("confirmed", 0) or res.get("checked", 0))

def _step_rebuild_alternatives(api_key: str = "") -> int:
    cx = sqlite3.connect(DB_PATH, timeout=60.0)
    try:
        act = cx.execute("SELECT hypothesis_id, code, title_json, condition_context, core_signs_json FROM hypotheses WHERE status='active'").fetchall()
        ex = {(r[0], r[1]) for r in cx.execute("SELECT hypothesis_id, alternative_id FROM hypothesis_alternatives").fetchall()}
        added = 0
        for i in range(len(act)):
            for j in range(i + 1, len(act)):
                h1, c1, t1, ctx1, s1 = act[i]; h2, c2, t2, ctx2, s2 = act[j]
                if (h1, h2) in ex or ctx1 != ctx2: continue
                try: inter = {str(x).lower() for x in json.loads(s1 or "[]")} & {str(x).lower() for x in json.loads(s2 or "[]")}
                except Exception: continue
                if len(inter) >= 2 and api_key:
                    try:
                        from pilot_kb_lab import call_deepseek_json
                        ru1 = json.loads(t1 or "{}").get("ru") or c1
                        ru2 = json.loads(t2 or "{}").get("ru") or c2
                        pr = f"Проверь, являются ли две ветеринарные гипотезы КРС дифференциальными альтернативами в контексте '{ctx1}': 1) {ru1}; 2) {ru2}. Верни JSON: {{\"is_alt\": true/false, \"weight_delta\": 0.10..0.25, \"reason\": \"кратко\"}}"
                        ans = call_deepseek_json(api_key, "Ты клинический патофизиолог КРС. Отвечай строго JSON.", pr, model="deepseek-reasoner") or {}
                        if ans.get("is_alt"):
                            wd = max(0.05, min(0.30, float(ans.get("weight_delta") or 0.15)))
                            note = json.dumps({"note": str(ans.get("reason") or f"Общие маркеры ({', '.join(sorted(inter)[:3])})")[:180]}, ensure_ascii=False)
                            cx.execute("INSERT OR IGNORE INTO hypothesis_alternatives VALUES (?, ?, ?, ?)", (h1, h2, wd, note))
                            cx.execute("INSERT OR IGNORE INTO hypothesis_alternatives VALUES (?, ?, ?, ?)", (h2, h1, wd, note))
                            ex.add((h1, h2)); ex.add((h2, h1)); added += 1
                    except Exception:
                        pass
        cx.commit()
    finally:
        cx.close()
    return added

def _save_or_pause(st: dict) -> bool:
    disk_st = load_maint_state()
    if not disk_st.get("enabled", True):
        disk_st["enabled"] = False
        disk_st["status"] = "paused_user"
        disk_st["stage_name"] = "Приостановлен пользователем"
        if isinstance(st.get("stats"), dict): disk_st["stats"] = st["stats"]
        save_maint_state(disk_st)
        return False
    st["enabled"] = True; save_maint_state(st); return True

def run_daemon_loop():
    PID_FILE.parent.mkdir(parents=True, exist_ok=True); PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    from pilot_kb_lab import load_deepseek_api_key
    st = load_maint_state()
    if not st.get("started_at"): st["started_at"] = datetime.now().isoformat()
    log_maint_event(f"Фоновый авто-аудит запущен ({st.get('trigger_reason') or 'штатный цикл'})")
    try:
        while True:
            try:
                st = load_maint_state()
                if not st.get("enabled", True):
                    st["status"] = "paused_user"; st["stage_name"] = "Приостановлен пользователем"
                    _save_or_pause(st); time.sleep(15); continue
                if is_worker_busy() or bool(st.get("ui_manual_busy", False)):
                    st["status"] = "paused_worker"
                    st["stage_name"] = "⏸ Пауза: выполняется ручной аудит в интерфейсе" if st.get("ui_manual_busy") else "⏸ Пауза: уступает ресурсы воркеру книг"
                    if not _save_or_pause(st): time.sleep(15); continue
                    time.sleep(10); continue
                api_key = load_deepseek_api_key(); st["status"] = "running"; _u0 = _get_ledger_usd()
                st["stats"].setdefault("usd", 0.0)
                _set_stage(st, 1, "Этап 1/5: Гигиена БД")
                if not _save_or_pause(st): time.sleep(15); continue
                fx = _step_hygiene()
                if fx > 0:
                    st["stats"]["hygiene_fixed"] += fx
                    if not _save_or_pause(st): time.sleep(15); continue
                _set_stage(st, 2, "Этап 2/5: Доизвлечение цитат из PDF")
                if not _save_or_pause(st): time.sleep(15); continue
                qu = _step_backfill_quotes(api_key)
                if qu > 0:
                    st["stats"]["quotes_added"] += qu; st["stats"]["usd"] = round(float(st["stats"].get("usd", 0.0)) + max(0.0, _get_ledger_usd() - _u0), 4)
                    if not _save_or_pause(st): time.sleep(15); continue
                    time.sleep(2); continue
                _set_stage(st, 3, "Этап 3/5: ИИ-арбитр Reasoner (приоритет: конфликты и КРС)")
                if not _save_or_pause(st): time.sleep(15); continue
                chk, ok_c, dep_c, sub_lbl = _step_reasoner_cards(api_key, priority_only=True)
                if chk > 0:
                    st["stats"]["cards_confirmed"] += ok_c; st["stats"]["cards_deprecated"] += dep_c
                    st["stage_name"] = f"Этап 3/5: Reasoner [{sub_lbl}] (+{ok_c} подтв. / +{dep_c} архив)"
                    st["stats"]["usd"] = round(float(st["stats"].get("usd", 0.0)) + max(0.0, _get_ledger_usd() - _u0), 4)
                    if not _save_or_pause(st): time.sleep(15); continue
                    time.sleep(2); continue
                _set_stage(st, 4, "Этап 4/5: Консилиум гипотез (draft -> active)")
                if not _save_or_pause(st): time.sleep(15); continue
                ha = _step_review_hypotheses(api_key)
                if ha > 0:
                    st["stats"]["hyp_activated"] += ha; st["stats"]["usd"] = round(float(st["stats"].get("usd", 0.0)) + max(0.0, _get_ledger_usd() - _u0), 4)
                    if not _save_or_pause(st): time.sleep(15); continue
                    time.sleep(2); continue
                _set_stage(st, 5, "Этап 5/5: Матрица альтернативных пар + Валидация БД")
                if not _save_or_pause(st): time.sleep(15); continue
                aa = _step_rebuild_alternatives(api_key)
                if aa > 0: st["stats"]["alts_added"] += aa
                chk2, ok2, dep2, sub2 = _step_reasoner_cards(api_key, priority_only=False)
                if chk2 > 0:
                    st["stats"]["cards_confirmed"] += ok2; st["stats"]["cards_deprecated"] += dep2
                    st["stage_name"] = f"Фоновый резерв: Reasoner [{sub2}] (+{ok2} подтв. / +{dep2} архив)"
                    if not _save_or_pause(st): time.sleep(15); continue
                    time.sleep(3); continue
                try:
                    import kb_validator as _kv
                    _kv.run_kb_validation(True)
                    from kb_engine.cloud_sync_pack import build_cloud_snapshot
                    build_cloud_snapshot()
                except Exception:
                    pass
                s = st["stats"]
                rep = f"Авто-аудит завершён ({datetime.now().strftime('%d.%m %H:%M')}): гигиена +{s['hygiene_fixed']}, цитаты +{s['quotes_added']}, подтв. карт. +{s['cards_confirmed']}, архив +{s['cards_deprecated']}, гипотез +{s['hyp_activated']}, альт. пар +{s['alts_added']}."
                st["status"] = "completed_idle"; st["stage_name"] = "✅ Все 5 этапов выполнены (ожидание новых данных)"; st["last_completed_at"] = datetime.now().isoformat(); st["last_report"] = rep; st["unread_alert"] = rep
                if not _save_or_pause(st): time.sleep(15); continue
                log_maint_event(rep, "success"); time.sleep(60)
            except Exception as _d_exc:
                log_maint_event(f"Ошибка этапа демона: {_d_exc}", "error")
                try:
                    _se = load_maint_state(); _se["stage_name"] = f"⚠ Ошибка: {str(_d_exc)[:120]}"; _save_or_pause(_se)
                except Exception: pass
                time.sleep(10)
    finally:
        PID_FILE.unlink(missing_ok=True)

if __name__ == "__main__":
    run_daemon_loop()
