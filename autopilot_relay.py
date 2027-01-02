import json, os, sqlite3, time
from pathlib import Path
from kb_engine.autopilot_core import control_daemon_proc, load_all_proc_states, get_effective_budget

RELAY_PID_FILE = Path("knowledge_core/relay_pid.txt")
PDF_ROOT = Path(r"D:\BIOEXPERT_PORTABLE\PBPK\!ОБРАБОТАНО")

def _ro_conn():
    return sqlite3.connect("file:knowledge_core/kb.sqlite?mode=ro", uri=True, timeout=15.0)

def _has_work(proc_id: str) -> bool:
    bud = get_effective_budget(proc_id)
    if not bud.get("allowed", False) or float(bud.get("eff_rem_usd", 0.0)) < 0.02:
        return False
    cx = _ro_conn()
    try:
        if proc_id == "daemon_2":
            n = cx.execute("SELECT COUNT(*) FROM cards WHERE status='partially_confirmed' AND LENGTH(TRIM(COALESCE(exact_quote,'')))>=15 AND COALESCE(quality_notes,'') NOT LIKE 'reasoner_keep%'").fetchone()[0]
            return n > 0
        if proc_id == "daemon_3":
            d = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft' AND COALESCE(ai_review_json,'')=''").fetchone()[0]
            if d > 0:
                return True
            tm_p = Path("knowledge_core/table_matrix_state.json")
            done_cnt = len(json.loads(tm_p.read_text(encoding="utf-8-sig")).get("done_hashes", [])) if tm_p.exists() else 0
            tot_pdf = len(list(PDF_ROOT.rglob("*.pdf"))) if PDF_ROOT.exists() else 114
            return done_cnt < max(1, tot_pdf)
        if proc_id == "daemon_1":
            sk_p = Path("knowledge_core/scanned_pdfs_skip.json")
            sk_cnt = len(json.loads(sk_p.read_text(encoding="utf-8"))) if sk_p.exists() else 0
            tot_pdf = len(list(PDF_ROOT.rglob("*.pdf"))) if PDF_ROOT.exists() else 114
            if sk_cnt >= tot_pdf:
                return False
            q = cx.execute("SELECT COUNT(*) FROM cards WHERE status='partially_confirmed' AND LENGTH(TRIM(COALESCE(exact_quote,'')))<15").fetchone()[0]
            return q > 0
    finally:
        cx.close()
    return False

def main():
    RELAY_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    order = ["daemon_2", "daemon_3", "daemon_1"]
    while True:
        try:
            st = load_all_proc_states()
            statuses = [st.get(k, {}).get("status", "stopped") for k in order]
            if all(s in ("stopped", "paused_user") for s in statuses) and "running" not in statuses and "paused_budget" not in statuses:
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
        except Exception:
            pass
        time.sleep(15.0)

if __name__ == "__main__":
    main()
