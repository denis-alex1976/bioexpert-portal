import os, sqlite3, subprocess, sys, time
from pathlib import Path
from kb_engine.autopilot_core import control_daemon_proc, load_all_proc_states, get_effective_budget

RELAY_PID_FILE = Path("knowledge_core/relay_pid.txt")

def _has_work(proc_id: str) -> bool:
    bud = get_effective_budget(proc_id)
    if not bud.get("allowed", False):
        return False
    cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=30.0)
    try:
        if proc_id == "daemon_2":
            n = cx.execute("SELECT COUNT(*) FROM cards WHERE status='partially_confirmed' AND LENGTH(TRIM(COALESCE(exact_quote,'')))>=15 AND COALESCE(quality_notes,'') NOT LIKE 'reasoner_keep%'").fetchone()[0]
            if n == 0:
                n = cx.execute("SELECT COUNT(*) FROM cards WHERE status='partially_confirmed' AND LENGTH(TRIM(COALESCE(exact_quote,'')))>=15 AND COALESCE(quality_notes,'') NOT LIKE 'reasoner_keep_final:%'").fetchone()[0]
            return n > 0
        if proc_id == "daemon_3":
            d = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft' AND COALESCE(ai_review_json,'')=''").fetchone()[0]
            return d > 0 or bud.get("eff_rem_usd", 0) > 0.05
        if proc_id == "daemon_1":
            q = cx.execute("SELECT COUNT(*) FROM cards WHERE status='partially_confirmed' AND LENGTH(TRIM(COALESCE(exact_quote,'')))<15").fetchone()[0]
            return q > 0
    finally:
        cx.close()
    return False

def main():
    RELAY_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    order = ["daemon_2", "daemon_3", "daemon_1"]
    while True:
        st = load_all_proc_states()
        if any(st.get(k, {}).get("status") == "stopped" for k in order) and all(st.get(k, {}).get("status") == "stopped" for k in order):
            time.sleep(5.0); continue
        target = next((k for k in order if _has_work(k)), None)
        for k in order:
            cur_s = st.get(k, {}).get("status", "stopped")
            if k == target:
                if cur_s != "running":
                    control_daemon_proc(k, "start")
            else:
                if cur_s == "running":
                    control_daemon_proc(k, "pause")
        time.sleep(15.0)

if __name__ == "__main__":
    main()
