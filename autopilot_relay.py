import json, os, sqlite3, time
from pathlib import Path
from kb_engine.autopilot_core import control_daemon_proc, load_all_proc_states, get_effective_budget
import daemon_classifier

RELAY_PID_FILE = Path("knowledge_core/relay_pid.txt")
PDF_ROOT = Path(r"D:\BIOEXPERT_PORTABLE\БИБЛИОТЕКА\!ОБРАБОТАНО")

def _ro(): return sqlite3.connect("file:knowledge_core/kb.sqlite?mode=ro", uri=True, timeout=15.0)

def _has_work(pid: str) -> bool:
    b = get_effective_budget(pid)
    if not b.get("allowed") or float(b.get("eff_rem_usd", 0.0)) < 0.02: return False
    cx = _ro()
    try:
        if pid == "daemon_2":
            return cx.execute("SELECT COUNT(*) FROM cards WHERE status='partially_confirmed' AND LENGTH(TRIM(COALESCE(exact_quote,'')))>=15 AND COALESCE(quality_notes,'') NOT LIKE 'reasoner_keep_final:%'").fetchone()[0] > 0
        if pid == "daemon_3":
            if cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft' AND COALESCE(ai_review_json,'')=''").fetchone()[0] > 0: return True
            tm = Path("knowledge_core/table_matrix_state.json")
            done_c = len(json.loads(tm.read_text(encoding="utf-8-sig")).get("done_hashes", [])) if tm.exists() else 0
            tot_p = len(list(PDF_ROOT.rglob("*.pdf"))) if PDF_ROOT.exists() else 114
            return done_c < max(1, tot_p)
        if pid == "daemon_1":
            return cx.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND (LENGTH(TRIM(COALESCE(exact_quote,''))) < 15 OR (LENGTH(TRIM(COALESCE(exact_quote,''))) < 90 AND COALESCE(quality_notes,'') LIKE 'reasoner_keep%')) AND COALESCE(quality_notes,'') NOT LIKE '%quote_not_found%'").fetchone()[0] > 0
    finally: cx.close()
    return False

def main():
    RELAY_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    daemon_classifier.run_classification()
    order, prev_target = ["daemon_2", "daemon_3", "daemon_1"], None
    while True:
        try:
            st = load_all_proc_states()
            sts = [st.get(k, {}).get("status", "stopped") for k in order]
            if all(s in ("stopped", "paused_user") for s in sts) and "running" not in sts and "paused_budget" not in sts:
                time.sleep(5.0); continue
            target = next((k for k in order if _has_work(k)), None)
            if prev_target and target != prev_target:
                daemon_classifier.run_classification()
            prev_target = target
            for k in order:
                cs = st.get(k, {}).get("status", "stopped")
                if k == target and cs != "running": control_daemon_proc(k, "start")
                elif k != target and cs == "running": control_daemon_proc(k, "pause")
        except Exception: pass
        time.sleep(15.0)

if __name__ == "__main__": main()
