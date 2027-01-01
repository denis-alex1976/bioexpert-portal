import json, os, sqlite3, time
from pathlib import Path
from kb_engine.autopilot_core import db_write_with_retry, get_effective_budget, replay_pending_commits, load_all_proc_states, record_process_spend, update_proc_state
from kb_maintenance_daemon import _get_ledger_usd, _step_hygiene, is_worker_busy
from pilot_kb_lab import backfill_quotes_from_local_pdf, load_deepseek_api_key

PROC_ID = "daemon_1"

def _count_queue() -> int:
    cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=30.0)
    q_cnt = cx.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND COALESCE(quote_backfill_tried,0)=0 AND LENGTH(TRIM(COALESCE(exact_quote,''))) < 15").fetchone()[0]
    cx.close()
    return int(q_cnt)

def main():
    replay_pending_commits(PROC_ID)
    update_proc_state(PROC_ID, status="running", pid=os.getpid(), task_title="Инициализация Санитара БД", force_start=True)
    _last_sync_ts = time.time(); _base_tot = 0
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
            tot = _count_queue(); _base_tot = max(_base_tot, tot)
            update_proc_state(PROC_ID, task_title="Гигиена индексов и синхронизация метрик", done=0, total=max(tot, 1), eta_min=round(tot * 0.02, 1), est_rem_usd=round(tot * 0.00015, 4))
            if (time.time() - _last_sync_ts) > 1800: _step_hygiene(); _last_sync_ts = time.time()
            db_write_with_retry(PROC_ID, [("UPDATE metrics SET status=(SELECT c.status FROM cards c WHERE c.mf_id=metrics.mf_id) WHERE status != COALESCE((SELECT c.status FROM cards c WHERE c.mf_id=metrics.mf_id), status), source_tier=(SELECT c.source_tier FROM cards c WHERE c.mf_id=metrics.mf_id) WHERE mf_id IN (SELECT mf_id FROM cards WHERE status != metrics.status)", ())])
            api_key = load_deepseek_api_key()
            if api_key and tot > 0 and not is_worker_busy():
                cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=30.0)
                rows = cx.execute("SELECT DISTINCT json_extract(sources_json,'$[0].source_name'), json_extract(sources_json,'$[0].file_name') FROM cards WHERE status != 'deprecated' AND COALESCE(quote_backfill_tried,0)=0 AND LENGTH(TRIM(COALESCE(exact_quote,''))) < 15 LIMIT 2").fetchall()
                cx.close()
                for s_name, f_name in rows:
                    if not s_name or not f_name: continue
                    update_proc_state(PROC_ID, task_title=f"Добор цитат: {str(s_name)[:42]}", done=max(0, _base_tot - _count_queue()), total=max(_base_tot, 1), eta_min=round(tot * 0.02, 1), est_rem_usd=round(tot * 0.00015, 4))
                    u0 = _get_ledger_usd()
                    res = backfill_quotes_from_local_pdf(api_key, str(s_name), str(f_name), max_pages_batch=6)
                    record_process_spend(PROC_ID, max(0.0, _get_ledger_usd() - u0))
                    if int((res or {}).get("remaining_cards", 0)) == 0 or (res or {}).get("error") == "PDF не найден":
                        db_write_with_retry(PROC_ID, [("UPDATE cards SET quote_backfill_tried=1 WHERE sources_json LIKE ?", (f"%{str(s_name)[:40]}%",))])
            rem = _count_queue()
            update_proc_state(PROC_ID, task_title="Ожидание новых карточек" if rem == 0 else f"В очереди цитат: {rem}", done=max(0, tot - rem), total=max(tot, rem), eta_min=round(rem * 0.02, 1), est_rem_usd=round(rem * 0.00015, 4))
        except Exception as e:
            update_proc_state(PROC_ID, task_title=f"Ошибка цикла: {str(e)[:90]}")
        time.sleep(8.0)

if __name__ == "__main__":
    main()
