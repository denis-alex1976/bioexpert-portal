import json, os, sqlite3, time
from datetime import datetime
from pathlib import Path
from kb_engine.autopilot_core import db_write_with_retry, get_effective_budget, replay_pending_commits, load_all_proc_states, load_budget_cfg, record_process_spend, update_proc_state
from kb_engine.table_matrix_extractor import step_extract_table_matrix
from kb_maintenance_daemon import _get_ledger_usd, _step_rebuild_alternatives, _step_review_hypotheses, is_worker_busy
from pilot_kb_lab import load_deepseek_api_key

PROC_ID = "daemon_3"

def _auto_promote_verified_hyps(thresh: float) -> int:
    cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=30.0)
    rows = cx.execute("SELECT hypothesis_id, ai_review_json FROM hypotheses WHERE status='draft' AND LENGTH(COALESCE(ai_review_json,'')) > 10").fetchall()
    cx.close()
    ops = []
    for hid, rj in rows:
        try:
            d = json.loads(rj)
            conf = float(d.get("confidence", 0.0) or 0.0)
            if conf > 1.0: conf = conf / 100.0
            verd = str(d.get("verdict") or "").upper()
            if verd == "APPROVE" and conf >= thresh:
                ops.append(("UPDATE hypotheses SET status='active', auto_promoted=1, confidence_score=? WHERE hypothesis_id=?", (round(conf, 3), hid)))
        except Exception:
            pass
    if ops:
        db_write_with_retry(PROC_ID, ops)
    return len(ops)

def _refresh_profile_health():
    cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=30.0)
    c = cx.cursor()
    ac = c.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated'").fetchone()[0]
    ok_c = c.execute("SELECT COUNT(*) FROM cards WHERE status='confirmed'").fetchone()[0]
    q_ok = c.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND LENGTH(TRIM(COALESCE(exact_quote,''))) >= 15").fetchone()[0]
    clin_tot = max(1, c.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND record_type IN ('clinical_fact','lab_reference','assay_cutoff')").fetchone()[0])
    clin_bio = c.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND record_type IN ('clinical_fact','lab_reference','assay_cutoff') AND LENGTH(COALESCE(biomarkers_json,'')) > 4").fetchone()[0]
    cx.close()
    hs = round(min(100.0, 55.0 + 25.0 * (q_ok / max(1, ac)) + 12.0 * (clin_bio / clin_tot) + 8.0 * (ok_c / max(1, ac))), 1)
    rep = {"checked_at": datetime.now().isoformat(timespec="seconds"), "health_score": hs, "active_cards": ac, "confirmed_cards": ok_c, "quote_coverage_pct": round(100.0 * q_ok / max(1, ac), 1)}
    Path("knowledge_core/kb_validator_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")

def main():
    replay_pending_commits(PROC_ID)
    update_proc_state(PROC_ID, status="running", pid=os.getpid(), task_title="Инициализация Синтезатора знаний", force_start=True)
    _syn_tick = 0
    while True:
        _syn_tick += 1
        st = load_all_proc_states().get(PROC_ID, {})
        if st.get("status") in ("paused_user", "stopped"):
            if st.get("status") == "stopped": break
            time.sleep(3.0); continue
        if is_worker_busy():
            update_proc_state(PROC_ID, status="yielding", task_title="Уступает ресурсы активному воркеру книг")
            time.sleep(10.0); continue
        bud = get_effective_budget(PROC_ID)
        if not bud["allowed"]:
            update_proc_state(PROC_ID, status="paused_budget", task_title="Пауза: исчерпан суточный лимит бюджета")
            time.sleep(15.0); continue
        try:
            cfg = load_budget_cfg()
            cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=30.0)
            draft_cnt = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft'").fetchone()[0]
            act_cnt = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='active'").fetchone()[0]
            cx.close()
            api_key = load_deepseek_api_key()
            if api_key and draft_cnt > 0:
                update_proc_state(PROC_ID, status="running", task_title=f"Консилиум гипотез (в очереди {draft_cnt})", done=act_cnt, total=max(1, act_cnt + draft_cnt), eta_min=round(draft_cnt * 0.12, 1), est_rem_usd=round(draft_cnt * 0.0008, 4))
                u0 = _get_ledger_usd()
                try: _step_review_hypotheses(api_key)
                except Exception as _eh: update_proc_state(PROC_ID, task_title=f'Гипотезы API: {str(_eh)[:70]}')
                record_process_spend(PROC_ID, max(0.0, _get_ledger_usd() - u0))
                _auto_promote_verified_hyps(float(cfg.get("auto_promote_threshold", 0.90)))
            try: _step_rebuild_alternatives(api_key)
            except Exception: pass
            _refresh_profile_health()
            cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=30.0)
            rem_d = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft'").fetchone()[0]
            now_a = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='active'").fetchone()[0]
            cx.close()
            if api_key:
                u1 = _get_ledger_usd()
                try:
                    _ca, _ma, _tlbl, _pd, _pt = step_extract_table_matrix(api_key)
                    record_process_spend(PROC_ID, max(0.0, _get_ledger_usd() - u1))
                    update_proc_state(PROC_ID, status="running", task_title=_tlbl, done=_pd, total=max(1, _pt), eta_min=round(max(0, _pt - _pd) * 0.25, 1), est_rem_usd=round(max(0, _pt - _pd) * 0.0012, 4))
                except Exception as _et:
                    update_proc_state(PROC_ID, status="running", task_title=f"Таблицы PDF (повтор шага): {str(_et)[:55]}")
            else:
                update_proc_state(PROC_ID, status="running", task_title=f"В очереди гипотез: {rem_d}", done=now_a, total=max(1, now_a + rem_d), eta_min=round(rem_d * 0.12, 1), est_rem_usd=round(rem_d * 0.0008, 4))
        except Exception as e:
            update_proc_state(PROC_ID, task_title=f"Ошибка синтезатора: {str(e)[:90]}")
        time.sleep(8.0)

if __name__ == "__main__":
    main()
