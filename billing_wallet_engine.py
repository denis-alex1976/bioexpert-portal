import sqlite3, uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_AUDIT_DB = Path("portal_audit.db")

def _connect_wallet_db(db_path: Path = DEFAULT_AUDIT_DB) -> sqlite3.Connection:
    cx = sqlite3.connect(str(db_path), timeout=15.0, isolation_level=None, check_same_thread=False)
    cx.row_factory = sqlite3.Row
    cx.execute("PRAGMA journal_mode=WAL;")
    cx.execute("PRAGMA busy_timeout=15000;")
    cx.execute("""CREATE TABLE IF NOT EXISTS wallet_accounts (
        wallet_key TEXT PRIMARY KEY, account_type TEXT NOT NULL DEFAULT 'b2c',
        owner_username TEXT NOT NULL, unp TEXT DEFAULT '',
        balance_byn REAL NOT NULL DEFAULT 0.0, credit_limit_byn REAL NOT NULL DEFAULT 0.0,
        offer_accepted_at TEXT DEFAULT '', phone TEXT DEFAULT '', updated_at TEXT NOT NULL)""")
    cx.execute("""CREATE TABLE IF NOT EXISTS wallet_ledger (
        tx_id TEXT PRIMARY KEY, wallet_key TEXT NOT NULL, username TEXT NOT NULL,
        ts TEXT NOT NULL, period_ym TEXT NOT NULL, op_type TEXT NOT NULL,
        amount_byn REAL NOT NULL, balance_after REAL NOT NULL,
        module_code TEXT DEFAULT '', report_id TEXT DEFAULT '',
        idempotency_key TEXT UNIQUE, note TEXT DEFAULT '')""")
    cx.execute("CREATE INDEX IF NOT EXISTS idx_wl_key_ym ON wallet_ledger(wallet_key, period_ym);")
    return cx

def resolve_wallet_key(username: str, db_path: Path = DEFAULT_AUDIT_DB) -> Dict[str, str]:
    uname = str(username or "").strip()
    cx = _connect_wallet_db(db_path)
    try:
        if cx.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='client_profiles'").fetchone():
            row = cx.execute("SELECT unp FROM client_profiles WHERE username=?", (uname,)).fetchone()
            unp = str(row["unp"] or "").strip() if row else ""
            if len(unp) == 9 and unp.isdigit():
                return {"wallet_key": f"UNP:{unp}", "account_type": "b2b", "unp": unp}
        return {"wallet_key": f"USER:{uname}", "account_type": "b2c", "unp": ""}
    finally:
        cx.close()

def get_wallet_account(username: str, db_path: Path = DEFAULT_AUDIT_DB) -> Dict[str, Any]:
    meta = resolve_wallet_key(username, db_path)
    wkey = meta["wallet_key"]
    cx = _connect_wallet_db(db_path)
    try:
        row = cx.execute("SELECT * FROM wallet_accounts WHERE wallet_key=?", (wkey,)).fetchone()
        if not row:
            now_s = datetime.now().isoformat(timespec="seconds")
            cx.execute("INSERT OR IGNORE INTO wallet_accounts (wallet_key, account_type, owner_username, unp, balance_byn, credit_limit_byn, updated_at) VALUES (?,?,?,?,0.0,0.0,?)",
                       (wkey, meta["account_type"], str(username or "").strip(), meta["unp"], now_s))
            row = cx.execute("SELECT * FROM wallet_accounts WHERE wallet_key=?", (wkey,)).fetchone()
        d = dict(row)
        d["available_byn"] = round(float(d["balance_byn"]) + float(d["credit_limit_byn"]), 2)
        return d
    finally:
        cx.close()

def topup_wallet(username: str, amount_byn: float, note: str = "Пополнение баланса", idempotency_key: Optional[str] = None, db_path: Path = DEFAULT_AUDIT_DB) -> Dict[str, Any]:
    amt = round(float(amount_byn), 2)
    if amt <= 0: return {"ok": False, "error": "Сумма должна быть > 0"}
    wkey = get_wallet_account(username, db_path)["wallet_key"]
    cx = _connect_wallet_db(db_path)
    try:
        cx.execute("BEGIN IMMEDIATE;")
        if idempotency_key:
            dup = cx.execute("SELECT tx_id, balance_after FROM wallet_ledger WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if dup: cx.execute("COMMIT;"); return {"ok": True, "duplicate": True, "tx_id": dup["tx_id"], "balance_after": float(dup["balance_after"])}
        new_bal = round(float(cx.execute("SELECT balance_byn FROM wallet_accounts WHERE wallet_key=?", (wkey,)).fetchone()["balance_byn"]) + amt, 2)
        now = datetime.now()
        tx_id = f"TX-{now.strftime('%y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        cx.execute("UPDATE wallet_accounts SET balance_byn=?, updated_at=? WHERE wallet_key=?", (new_bal, now.isoformat(timespec="seconds"), wkey))
        cx.execute("INSERT INTO wallet_ledger (tx_id, wallet_key, username, ts, period_ym, op_type, amount_byn, balance_after, idempotency_key, note) VALUES (?,?,?,?,?,'topup',?,?,?,?)",
                   (tx_id, wkey, str(username or "").strip(), now.isoformat(timespec="seconds"), now.strftime("%Y-%m"), amt, new_bal, idempotency_key, note))
        cx.execute("COMMIT;")
        return {"ok": True, "tx_id": tx_id, "wallet_key": wkey, "balance_after": new_bal}
    except Exception as exc:
        cx.execute("ROLLBACK;"); return {"ok": False, "error": str(exc)}
    finally: cx.close()

def charge_wallet(username: str, amount_byn: float, module_code: str, note: str = "", report_id: str = "", idempotency_key: Optional[str] = None, db_path: Path = DEFAULT_AUDIT_DB) -> Dict[str, Any]:
    amt = round(float(amount_byn), 2)
    if amt <= 0: return {"ok": True, "skipped_zero": True}
    wkey = get_wallet_account(username, db_path)["wallet_key"]
    cx = _connect_wallet_db(db_path)
    try:
        cx.execute("BEGIN IMMEDIATE;")
        if idempotency_key:
            dup = cx.execute("SELECT tx_id, balance_after FROM wallet_ledger WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if dup: cx.execute("COMMIT;"); return {"ok": True, "duplicate": True, "tx_id": dup["tx_id"], "balance_after": float(dup["balance_after"])}
        row = cx.execute("SELECT balance_byn, credit_limit_byn FROM wallet_accounts WHERE wallet_key=?", (wkey,)).fetchone()
        bal, lim = float(row["balance_byn"]), float(row["credit_limit_byn"])
        if round(bal + lim, 2) < amt:
            cx.execute("ROLLBACK;"); return {"ok": False, "error": "insufficient_funds", "available_byn": round(bal + lim, 2), "required_byn": amt}
        new_bal = round(bal - amt, 2)
        now = datetime.now()
        tx_id = f"TX-{now.strftime('%y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        cx.execute("UPDATE wallet_accounts SET balance_byn=?, updated_at=? WHERE wallet_key=?", (new_bal, now.isoformat(timespec="seconds"), wkey))
        cx.execute("INSERT INTO wallet_ledger (tx_id, wallet_key, username, ts, period_ym, op_type, amount_byn, balance_after, module_code, report_id, idempotency_key, note) VALUES (?,?,?,?,?,'charge',?,?,?,?,?,?)",
                   (tx_id, wkey, str(username or "").strip(), now.isoformat(timespec="seconds"), now.strftime("%Y-%m"), -amt, new_bal, module_code, report_id, idempotency_key, note))
        cx.execute("COMMIT;")
        return {"ok": True, "tx_id": tx_id, "wallet_key": wkey, "balance_after": new_bal}
    except Exception as exc:
        cx.execute("ROLLBACK;"); return {"ok": False, "error": str(exc)}
    finally: cx.close()

def refund_wallet(username: str, amount_byn: float, note: str = "Возврат средств", report_id: str = "", idempotency_key: Optional[str] = None, db_path: Path = DEFAULT_AUDIT_DB) -> Dict[str, Any]:
    amt = round(float(amount_byn), 2)
    if amt <= 0: return {"ok": False, "error": "Сумма возврата должна быть > 0"}
    wkey = get_wallet_account(username, db_path)["wallet_key"]
    cx = _connect_wallet_db(db_path)
    try:
        cx.execute("BEGIN IMMEDIATE;")
        if idempotency_key:
            dup = cx.execute("SELECT tx_id, balance_after FROM wallet_ledger WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if dup: cx.execute("COMMIT;"); return {"ok": True, "duplicate": True, "tx_id": dup["tx_id"], "balance_after": float(dup["balance_after"])}
        new_bal = round(float(cx.execute("SELECT balance_byn FROM wallet_accounts WHERE wallet_key=?", (wkey,)).fetchone()["balance_byn"]) + amt, 2)
        now = datetime.now()
        tx_id = f"TX-{now.strftime('%y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        cx.execute("UPDATE wallet_accounts SET balance_byn=?, updated_at=? WHERE wallet_key=?", (new_bal, now.isoformat(timespec="seconds"), wkey))
        cx.execute("INSERT INTO wallet_ledger (tx_id, wallet_key, username, ts, period_ym, op_type, amount_byn, balance_after, report_id, idempotency_key, note) VALUES (?,?,?,?,?,'refund',?,?,?,?,?)",
                   (tx_id, wkey, str(username or "").strip(), now.isoformat(timespec="seconds"), now.strftime("%Y-%m"), amt, new_bal, report_id, idempotency_key, note))
        cx.execute("COMMIT;")
        return {"ok": True, "tx_id": tx_id, "wallet_key": wkey, "balance_after": new_bal}
    except Exception as exc:
        cx.execute("ROLLBACK;"); return {"ok": False, "error": str(exc)}
    finally: cx.close()

def fetch_wallet_ledger(username: str, limit: int = 100, db_path: Path = DEFAULT_AUDIT_DB) -> List[Dict[str, Any]]:
    wkey = resolve_wallet_key(username, db_path)["wallet_key"]
    cx = _connect_wallet_db(db_path)
    try:
        return [dict(r) for r in cx.execute("SELECT * FROM wallet_ledger WHERE wallet_key=? ORDER BY ts DESC LIMIT ?", (wkey, int(limit))).fetchall()]
    finally: cx.close()

def get_monthly_wallet_summary(username: str, period_ym: str, db_path: Path = DEFAULT_AUDIT_DB) -> Dict[str, Any]:
    wkey = resolve_wallet_key(username, db_path)["wallet_key"]
    cx = _connect_wallet_db(db_path)
    try:
        items = [dict(r) for r in cx.execute("SELECT module_code, COUNT(*) AS ops_cnt, ROUND(SUM(ABS(amount_byn)), 2) AS spent_byn FROM wallet_ledger WHERE wallet_key=? AND period_ym=? AND op_type='charge' GROUP BY module_code ORDER BY spent_byn DESC", (wkey, str(period_ym).strip())).fetchall()]
        return {"wallet_key": wkey, "period_ym": period_ym, "total_spent_byn": round(sum(float(x["spent_byn"] or 0.0) for x in items), 2), "items": items}
    finally: cx.close()
