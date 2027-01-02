import os, subprocess, sys
import json, sqlite3, time
from datetime import datetime
from pathlib import Path

KC_DIR = Path("knowledge_core")
BUDGET_CFG_PATH = KC_DIR / "daemons_budget_cfg.json"
BUDGET_USAGE_PATH = KC_DIR / "daemons_budget_usage.json"
PENDING_DIR = KC_DIR / "pending_commits"
PRIORITY_ORDER = ["worker", "daemon_1", "daemon_2", "daemon_3"]
DEFAULT_LIMITS = {"worker": 5.0, "daemon_1": 1.0, "daemon_2": 2.5, "daemon_3": 1.5}

def load_budget_cfg() -> dict:
    base = {"total_daily_cap_usd": 10.0, "worker_daily_usd": 5.0, "daemon_1_daily_usd": 1.0, "daemon_2_daily_usd": 2.5, "daemon_3_daily_usd": 1.5, "auto_promote_threshold": 0.90}
    if BUDGET_CFG_PATH.exists():
        try: base.update(json.loads(BUDGET_CFG_PATH.read_text(encoding="utf-8-sig")))
        except Exception: pass
    return base

def save_budget_cfg(cfg: dict):
    BUDGET_CFG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

def _load_today_usage() -> dict:
    today = datetime.now().strftime("%Y-%m-%d")
    u = {"date": today, "spent": {k: 0.0 for k in PRIORITY_ORDER}}
    if BUDGET_USAGE_PATH.exists():
        try:
            raw = json.loads(BUDGET_USAGE_PATH.read_text(encoding="utf-8-sig"))
            if raw.get("date") == today:
                for k in PRIORITY_ORDER: u["spent"][k] = float(raw.get("spent", {}).get(k, 0.0))
        except Exception: pass
    return u

def get_effective_budget(proc_id: str) -> dict:
    cfg = load_budget_cfg()
    u = _load_today_usage()
    total_cap = float(cfg.get("total_daily_cap_usd", 10.0))
    spent_map = u["spent"]
    total_spent = sum(spent_map.values())
    total_rem = max(0.0, round(total_cap - total_spent, 6))
    my_base = float(cfg.get(f"{proc_id}_daily_usd", DEFAULT_LIMITS.get(proc_id, 1.0)))
    my_spent = spent_map.get(proc_id, 0.0)
    my_idx = PRIORITY_ORDER.index(proc_id) if proc_id in PRIORITY_ORDER else 3
    higher_reserved = sum(max(0.0, float(cfg.get(f"{p}_daily_usd", 0.0)) - spent_map.get(p, 0.0)) for p in PRIORITY_ORDER[:my_idx])
    borrowable = max(0.0, total_rem - higher_reserved)
    eff_rem = borrowable if my_idx == 0 else min(max(0.0, my_base - my_spent), borrowable)
    if my_idx > 0 and my_spent >= my_base and borrowable > 0.05:
        lower_free = sum(max(0.0, float(cfg.get(f"{p}_daily_usd", 0.0)) - spent_map.get(p, 0.0)) for p in PRIORITY_ORDER[my_idx+1:])
        eff_rem = min(borrowable, lower_free)
    return {"allowed": eff_rem > 0.002 and total_rem > 0.002, "base_usd": my_base, "spent_usd": round(my_spent, 4), "eff_rem_usd": round(eff_rem, 4), "total_spent_usd": round(total_spent, 4), "total_cap_usd": total_cap}

def record_process_spend(proc_id: str, delta_usd: float):
    if delta_usd <= 0: return
    u = _load_today_usage()
    u["spent"][proc_id] = round(u["spent"].get(proc_id, 0.0) + float(delta_usd), 6)
    BUDGET_USAGE_PATH.write_text(json.dumps(u, indent=2), encoding="utf-8")

STATE_PATH = KC_DIR / "daemons_state.json"
DAEMON_SCRIPTS = {"daemon_1": "daemon_hygiene_quotes.py", "daemon_2": "daemon_card_verifier.py", "daemon_3": "daemon_knowledge_synthesizer.py"}

def db_write_with_retry(proc_id: str, sql_ops: list):
    for attempt in range(12):
        cx = None
        try:
            cx = sqlite3.connect(str(KC_DIR / "kb.sqlite"), timeout=60.0)
            cx.execute("PRAGMA busy_timeout=60000;")
            cx.execute("BEGIN IMMEDIATE;")
            for q, params in sql_ops:
                cx.execute(q, params)
            cx.commit()
            return True
        except Exception as e:
            if cx:
                try: cx.rollback()
                except Exception: pass
            if attempt == 11:
                PENDING_DIR.mkdir(parents=True, exist_ok=True)
                with (PENDING_DIR / f"{proc_id}.jsonl").open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"ts": datetime.now().isoformat(), "err": str(e), "ops": [[q, list(pr)] for q, pr in sql_ops]}, ensure_ascii=False) + "\n")
                return False
            time.sleep(min(3.0, 0.05 * (2 ** attempt)))
        finally:
            if cx:
                try: cx.close()
                except Exception: pass
    return False

def _is_pid_alive(pid: int) -> bool:
    if not pid or int(pid) <= 0: return False
    try:
        out = subprocess.check_output(["tasklist", "/FI", f"PID eq {int(pid)}"], creationflags=0x08000000, stderr=subprocess.DEVNULL).decode("cp866", errors="ignore")
        return str(int(pid)) in out
    except Exception: return False

def _proc_state_file(proc_id: str) -> Path:
    return STATE_PATH.parent / f"state_{proc_id}.json"

def _atomic_write_json(path: Path, data: dict):
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    txt = json.dumps(data, ensure_ascii=False, indent=2)
    for att in range(6):
        try:
            tmp.write_text(txt, encoding="utf-8")
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.08 * (att + 1))

def load_all_proc_states() -> dict:
    legacy = {}
    if STATE_PATH.exists():
        try: legacy = json.loads(STATE_PATH.read_text(encoding="utf-8-sig"))
        except Exception: legacy = {}
    st = {}
    for k in ["worker", "daemon_classifier", "daemon_1", "daemon_2", "daemon_3"]:
        pf = _proc_state_file(k)
        row = None
        if pf.exists():
            try: row = json.loads(pf.read_text(encoding="utf-8-sig"))
            except Exception: row = None
        if not isinstance(row, dict):
            row = dict(legacy.get(k) or {"status": "stopped", "pid": 0, "task_title": "Ожидание запуска", "done": 0, "total": 0, "eta_min": 0.0, "est_rem_usd": 0.0, "updated_at": ""})
            _atomic_write_json(pf, row)
        if k != "worker" and row.get("status") == "running" and not _is_pid_alive(row.get("pid", 0)):
            row["status"] = "stopped"; row["pid"] = 0
        st[k] = row
    return st

def update_proc_state(proc_id: str, **kwargs):
    cur = load_all_proc_states().get(proc_id, {})
    if cur.get("status") in ("paused_user", "stopped") and kwargs.get("status") == "running" and not kwargs.get("force_start"):
        return cur
    cur.update(kwargs)
    cur["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _atomic_write_json(_proc_state_file(proc_id), cur)
    return cur

def control_daemon_proc(proc_id: str, action: str):
    cur = load_all_proc_states().get(proc_id, {})
    if action == "start":
        if not _is_pid_alive(cur.get("pid", 0)):
            sc = DAEMON_SCRIPTS[proc_id]
            _rd = str(Path(__file__).resolve().parent.parent); _env = dict(os.environ, PYTHONPATH=_rd)
            pr = subprocess.Popen([sys.executable, sc], cwd=_rd, env=_env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x00000008 | 0x00000200, close_fds=True)
            update_proc_state(proc_id, status="running", pid=pr.pid, force_start=True); time.sleep(0.22)
        else:
            update_proc_state(proc_id, status="running", force_start=True)
    elif action == "pause":
        update_proc_state(proc_id, status="paused_user")
    elif action == "stop":
        pid = int(cur.get("pid", 0) or 0)
        if _is_pid_alive(pid):
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], creationflags=0x08000000, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        update_proc_state(proc_id, status="stopped", pid=0, task_title="Остановлен пользователем")

def replay_pending_commits(proc_id: str) -> int:
    pf = PENDING_DIR / f"{proc_id}.jsonl"
    if not pf.exists() or pf.stat().st_size == 0:
        return 0
    lines = [ln for ln in pf.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
    cx = sqlite3.connect(str(STATE_PATH.parent / "kb.sqlite"), timeout=30.0)
    cx.execute("PRAGMA busy_timeout=60000;")
    applied = 0
    for ln in lines:
        rec = json.loads(ln)
        for _att in range(8):
            try:
                cx.execute("BEGIN IMMEDIATE;")
                for q, pr in rec.get("ops", []):
                    if "UPDATE metrics SET status=" in str(q): continue
                    cx.execute(q, pr)
                cx.commit()
                applied += 1; break
            except sqlite3.OperationalError as _oe:
                cx.rollback()
                if "locked" in str(_oe).lower() and _att < 7: time.sleep(0.2 * (_att + 1)); continue
                raise
    cx.close()
    pf.unlink(missing_ok=True)
    return applied
