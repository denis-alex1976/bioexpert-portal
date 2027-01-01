import os, sqlite3, time
from kb_engine.autopilot_core import db_write_with_retry, get_effective_budget, replay_pending_commits, load_all_proc_states, record_process_spend, update_proc_state
from kb_maintenance_daemon import _get_ledger_usd, _step_reasoner_cards, is_worker_busy
from pilot_kb_lab import load_deepseek_api_key

PROC_ID = "daemon_2"

def _queue_stats() -> dict:
    cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=30.0)
    c = cx.cursor()
    conf = c.execute("SELECT COUNT(*) FROM cards WHERE status='conflict' AND COALESCE(quality_notes,'') NOT LIKE 'reasoner_keep_%'").fetchone()[0]
    unv = c.execute("SELECT COUNT(*) FROM cards WHERE status='unverified' AND COALESCE(quality_notes,'') NOT LIKE 'reasoner_keep_%'").fetchone()[0]
    part = c.execute("SELECT COUNT(*) FROM cards WHERE status='partially_confirmed' AND LENGTH(TRIM(COALESCE(exact_quote,''))) >= 15").fetchone()[0]
    ok_c = c.execute("SELECT COUNT(*) FROM cards WHERE status='confirmed'").fetchone()[0]
    cx.close()
    rem = int(conf + unv + part)
    return {"conflict": int(conf), "unverified": int(unv), "partial": int(part), "confirmed": int(ok_c), "rem": rem, "total": rem + int(ok_c)}

def _auto_supersede_old_editions():
    cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=30.0)
    pairs = cx.execute("SELECT old_c.mf_id, new_c.mf_id FROM cards old_c JOIN cards new_c ON old_c.species_shard=new_c.species_shard AND old_c.record_type=new_c.record_type WHERE old_c.status='conflict' AND new_c.status='confirmed' AND old_c.sources_json LIKE '%1996%' AND (new_c.sources_json LIKE '%2016%' OR new_c.sources_json LIKE '%2021%') LIMIT 25").fetchall()
    cx.close()
    if pairs:
        db_write_with_retry(PROC_ID, [("UPDATE cards SET status='deprecated', superseded_by_mf_id=?, quality_notes='superseded_by_newer_edition' WHERE mf_id=?", (n_id, o_id)) for o_id, n_id in pairs])

def main():
    replay_pending_commits(PROC_ID)
    update_proc_state(PROC_ID, status="running", pid=os.getpid(), task_title="Инициализация ИИ-Арбитра карточек", force_start=True)
    while True:
        st = load_all_proc_states().get(PROC_ID, {})
        if st.get("status") in ("paused_user", "stopped"):
            if st.get("status") == "stopped": break
            time.sleep(3.0); continue
        bud = get_effective_budget(PROC_ID)
        if not bud["allowed"]:
            update_proc_state(PROC_ID, status="paused_budget", task_title="Пауза: исчерпан суточный лимит бюджета")
            time.sleep(15.0); continue
        try:
            _auto_supersede_old_editions()
            qs = _queue_stats()
            api_key = load_deepseek_api_key()
            if api_key and qs["rem"] > 0:
                busy = is_worker_busy()
                b_lim = 4 if busy else 12
                t_mode = "conflict" if qs["conflict"] > 0 else ("unverified" if qs["unverified"] > 0 else "partially_confirmed")
                update_proc_state(PROC_ID, task_title=f"Reasoner [{t_mode}] (осталось {qs['rem']} карт.)", done=qs["confirmed"], total=max(qs["total"], 1), eta_min=round(qs["rem"] * (0.08 if busy else 0.03), 1), est_rem_usd=round(qs["rem"] * 0.00022, 4))
                u0 = _get_ledger_usd()
                _step_reasoner_cards(api_key, priority_only=(qs['conflict'] + qs['unverified'] > 0))
                record_process_spend(PROC_ID, max(0.0, _get_ledger_usd() - u0))
                db_write_with_retry(PROC_ID, [("UPDATE metrics SET status=(SELECT c.status FROM cards c WHERE c.mf_id=metrics.mf_id), source_tier=(SELECT c.source_tier FROM cards c WHERE c.mf_id=metrics.mf_id) WHERE mf_id IN (SELECT mf_id FROM cards WHERE status != metrics.status)", ())])
            qs2 = _queue_stats()
            update_proc_state(PROC_ID, task_title="Все карточки доведены до стандарта" if qs2["rem"] == 0 else f"Арбитраж Reasoner (очередь {qs2['rem']})", done=qs2["confirmed"], total=max(qs2["total"], 1), eta_min=round(qs22["rem"] * 0.03, 1) if False else round(qs2["rem"] * 0.03, 1), est_rem_usd=round(qs2["rem"] * 0.00022, 4))
        except Exception as e:
            update_proc_state(PROC_ID, task_title=f"Ошибка арбитра: {str(e)[:90]}")
        time.sleep(6.0 if is_worker_busy() else 2.0)

if __name__ == "__main__":
    main()
