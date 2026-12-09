import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import streamlit as st

AUDIT_DB_PATH = Path("portal_audit.db")


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(AUDIT_DB_PATH), check_same_thread=False)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_sessions (
            session_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            full_name TEXT,
            role TEXT,
            ip_address TEXT,
            login_time TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            duration_min REAL DEFAULT 0.0,
            modules_used TEXT DEFAULT '[]',
            options_used TEXT DEFAULT '[]',
            actions_used TEXT DEFAULT '[]'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS client_reports (
            report_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            created_at TEXT NOT NULL,
            module_name TEXT NOT NULL,
            farm_name TEXT,
            report_title TEXT NOT NULL,
            adg_before REAL DEFAULT 0.0,
            adg_after REAL DEFAULT 0.0,
            risk_before REAL DEFAULT 0.0,
            risk_after REAL DEFAULT 0.0,
            econ_effect_byn REAL DEFAULT 0.0,
            html_content TEXT,
            summary_json TEXT DEFAULT '{}'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS client_contracts (
            contract_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            org_name TEXT,
            unp TEXT,
            contract_num TEXT NOT NULL,
            contract_date TEXT NOT NULL,
            valid_until TEXT NOT NULL,
            tariff_name TEXT,
            amount_byn REAL DEFAULT 0.0,
            paid_status TEXT DEFAULT 'Оплачен',
            act_info TEXT DEFAULT '',
            doc_file_path TEXT DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS module_requests (
            req_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            org_name TEXT,
            created_at TEXT NOT NULL,
            requested_item TEXT NOT NULL,
            comment TEXT DEFAULT '',
            status TEXT DEFAULT 'Новая заявка'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS client_profiles (
            username TEXT PRIMARY KEY,
            org_name TEXT DEFAULT '',
            unp TEXT DEFAULT '',
            legal_address TEXT DEFAULT '',
            iban TEXT DEFAULT '',
            bic TEXT DEFAULT '',
            bank_name TEXT DEFAULT '',
            director_name TEXT DEFAULT '',
            director_basis TEXT DEFAULT 'Устава',
            contacts_info TEXT DEFAULT '',
            emails TEXT DEFAULT '',
            kpi_prefs TEXT DEFAULT '["reports_30d","econ_30d","adg_gain","sessions_30d","docs_status"]'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS contract_revisions (
            rev_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            contract_num TEXT NOT NULL,
            version_num INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            author_side TEXT NOT NULL,
            status TEXT DEFAULT 'На согласовании',
            contract_text TEXT NOT NULL,
            diff_html TEXT DEFAULT '',
            risk_comments TEXT DEFAULT '',
            admin_reply TEXT DEFAULT '',
            file_path TEXT DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS monthly_packages (
            pkg_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            period_ym TEXT NOT NULL,
            contract_num TEXT DEFAULT '',
            invoice_num TEXT DEFAULT '',
            invoice_amount REAL DEFAULT 0.0,
            invoice_sent_at TEXT DEFAULT '',
            paid_confirmed INTEGER DEFAULT 0,
            payment_note TEXT DEFAULT '',
            act_num TEXT DEFAULT '',
            act_sent_at TEXT DEFAULT '',
            act_signed_scan_path TEXT DEFAULT '',
            paper_requested INTEGER DEFAULT 0,
            paper_sent_note TEXT DEFAULT '',
            reminder_count INTEGER DEFAULT 0,
            escalated_admin INTEGER DEFAULT 0,
            usage_report_path TEXT DEFAULT '',
            invoice_file_path TEXT DEFAULT '',
            act_file_path TEXT DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS crm_tasks (
            task_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            org_name TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            due_date TEXT NOT NULL,
            priority TEXT DEFAULT 'Обычный',
            title TEXT NOT NULL,
            details TEXT DEFAULT '',
            status TEXT DEFAULT 'Открыта'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS price_list_items (
            item_key TEXT PRIMARY KEY,
            item_type TEXT NOT NULL,
            title TEXT NOT NULL,
            base_price_byn REAL DEFAULT 0.0,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS client_discounts (
            disc_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            item_key TEXT NOT NULL,
            discount_pct REAL DEFAULT 0.0,
            valid_from TEXT NOT NULL,
            valid_to TEXT NOT NULL,
            doc_mode TEXT DEFAULT 'Доп. соглашение',
            agreement_num TEXT DEFAULT '',
            note TEXT DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS company_documents (
            doc_id TEXT PRIMARY KEY,
            doc_category TEXT NOT NULL,
            doc_title TEXT NOT NULL,
            uploaded_at TEXT NOT NULL,
            file_path TEXT NOT NULL,
            detected_type TEXT DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS document_registry (
            reg_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            org_name TEXT DEFAULT '',
            unp TEXT DEFAULT '',
            doc_type TEXT NOT NULL,
            doc_num TEXT NOT NULL,
            doc_date TEXT NOT NULL,
            sent_at TEXT DEFAULT '',
            sent_emails TEXT DEFAULT '',
            edo_status TEXT DEFAULT 'Сформирован',
            paper_status TEXT DEFAULT 'Не требуется',
            copies_count INTEGER DEFAULT 2,
            postal_track TEXT DEFAULT '',
            file_path TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            amount_byn REAL DEFAULT 0.0
        )
        """
    )
    try:
        conn.execute("ALTER TABLE document_registry ADD COLUMN amount_byn REAL DEFAULT 0.0")
    except Exception:
        pass
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS staff_payroll (
            emp_id TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            emp_type TEXT DEFAULT 'Штат',
            rate_share REAL DEFAULT 1.0,
            base_net_byn REAL DEFAULT 0.0,
            bonus_net_byn REAL DEFAULT 0.0,
            penalty_net_byn REAL DEFAULT 0.0,
            hire_date TEXT DEFAULT '',
            vacation_days_left INTEGER DEFAULT 24,
            sick_days_month INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS archived_items (
            arch_id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            archived_at TEXT NOT NULL,
            reason TEXT DEFAULT '',
            content_text TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def save_client_report(
    username: str,
    module_name: str,
    report_title: str,
    farm_name: str = "",
    adg_before: float = 0.0,
    adg_after: float = 0.0,
    risk_before: float = 0.0,
    risk_after: float = 0.0,
    econ_effect_byn: float = 0.0,
    html_content: str = "",
    summary_dict: Optional[Dict[str, Any]] = None,
) -> str:
    """Сохраняет сформированный отчёт/протокол в архив Личного кабинета клиента."""
    rid = uuid.uuid4().hex[:14]
    now_iso = datetime.now().isoformat(timespec="seconds")
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO client_reports
            (report_id, username, created_at, module_name, farm_name, report_title,
             adg_before, adg_after, risk_before, risk_after, econ_effect_byn, html_content, summary_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rid, username, now_iso, module_name, farm_name, report_title,
                float(adg_before), float(adg_after), float(risk_before), float(risk_after),
                float(econ_effect_byn), html_content, json.dumps(summary_dict or {}, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return rid


def fetch_client_reports(username: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        if username:
            cur = conn.execute(
                """
                SELECT report_id, username, created_at, module_name, farm_name, report_title,
                       adg_before, adg_after, risk_before, risk_after, econ_effect_byn, html_content, summary_json
                FROM client_reports WHERE username = ? ORDER BY created_at DESC LIMIT ?
                """,
                (username, limit),
            )
        else:
            cur = conn.execute(
                """
                SELECT report_id, username, created_at, module_name, farm_name, report_title,
                       adg_before, adg_after, risk_before, risk_after, econ_effect_byn, html_content, summary_json
                FROM client_reports ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            )
        out = []
        for r in cur.fetchall():
            out.append({
                "report_id": r[0], "username": r[1], "created_at": r[2].replace("T", " "),
                "module_name": r[3], "farm_name": r[4] or "—", "report_title": r[5],
                "adg_before": r[6], "adg_after": r[7], "risk_before": r[8], "risk_after": r[9],
                "econ_effect_byn": r[10], "html_content": r[11] or "",
                "summary": json.loads(r[12] or "{}"),
            })
        return out
    finally:
        conn.close()


def fetch_user_sessions(username: str, limit: int = 100) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        cur = conn.execute(
            """
            SELECT login_time, last_seen, duration_min, modules_used, actions_used, ip_address
            FROM user_sessions WHERE username = ? ORDER BY login_time DESC LIMIT ?
            """,
            (username, limit),
        )
        return [
            {
                "login_time": r[0], "last_seen": r[1], "duration_min": r[2],
                "modules_used": json.loads(r[3] or "[]"),
                "actions_used": json.loads(r[4] or "[]"),
                "ip_address": r[5],
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def add_client_contract(
    username: str, org_name: str, unp: str, contract_num: str,
    contract_date: str, valid_until: str, tariff_name: str,
    amount_byn: float, paid_status: str, act_info: str = "", doc_file_path: str = "",
) -> str:
    cid = uuid.uuid4().hex[:12]
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO client_contracts
            (contract_id, username, org_name, unp, contract_num, contract_date, valid_until,
             tariff_name, amount_byn, paid_status, act_info, doc_file_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (cid, username, org_name, unp, contract_num, contract_date, valid_until,
             tariff_name, float(amount_byn), paid_status, act_info, doc_file_path),
        )
        conn.commit()
    finally:
        conn.close()
    return cid


def fetch_client_contracts(username: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        if username:
            cur = conn.execute(
                "SELECT contract_id, username, org_name, unp, contract_num, contract_date, valid_until, tariff_name, amount_byn, paid_status, act_info, doc_file_path FROM client_contracts WHERE username = ? ORDER BY contract_date DESC",
                (username,),
            )
        else:
            cur = conn.execute(
                "SELECT contract_id, username, org_name, unp, contract_num, contract_date, valid_until, tariff_name, amount_byn, paid_status, act_info, doc_file_path FROM client_contracts ORDER BY contract_date DESC"
            )
        return [
            {
                "contract_id": r[0], "username": r[1], "org_name": r[2], "unp": r[3],
                "contract_num": r[4], "contract_date": r[5], "valid_until": r[6],
                "tariff_name": r[7], "amount_byn": r[8], "paid_status": r[9],
                "act_info": r[10], "doc_file_path": r[11],
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def create_module_request(username: str, org_name: str, requested_item: str, comment: str = "") -> str:
    rq_id = uuid.uuid4().hex[:10]
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M")
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO module_requests (req_id, username, org_name, created_at, requested_item, comment, status) VALUES (?, ?, ?, ?, ?, ?, 'Новая заявка')",
            (rq_id, username, org_name, now_iso, requested_item, comment),
        )
        conn.commit()
    finally:
        conn.close()
    return rq_id


def fetch_module_requests() -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        cur = conn.execute(
            "SELECT req_id, username, org_name, created_at, requested_item, comment, status FROM module_requests ORDER BY created_at DESC"
        )
        return [
            {"req_id": r[0], "username": r[1], "org_name": r[2], "created_at": r[3], "requested_item": r[4], "comment": r[5], "status": r[6]}
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def update_module_request_status(req_id: str, new_status: str) -> None:
    conn = _get_conn()
    try:
        conn.execute("UPDATE module_requests SET status = ? WHERE req_id = ?", (new_status, req_id))
        conn.commit()
    finally:
        conn.close()


def _detect_client_ip() -> str:
    try:
        hdrs = getattr(st.context, "headers", {}) or {}
        xff = hdrs.get("X-Forwarded-For") or hdrs.get("x-forwarded-for")
        if xff:
            return str(xff).split(",")[0].strip()
        real_ip = hdrs.get("X-Real-Ip") or hdrs.get("x-real-ip")
        if real_ip:
            return str(real_ip).strip()
        ip_attr = getattr(st.context, "ip_address", None)
        if ip_attr:
            return str(ip_attr)
    except Exception:
        pass
    return "127.0.0.1 / LAN"


def ensure_session_started(username: str, full_name: str = "", role: str = "user") -> str:
    """Создаёт запись сессии при входе или обновляет время последней активности."""
    now = datetime.now()
    now_iso = now.isoformat(timespec="seconds")
    sid = st.session_state.get("audit_session_id")
    saved_user = st.session_state.get("audit_username")

    conn = _get_conn()
    try:
        if not sid or saved_user != username:
            sid = uuid.uuid4().hex[:16]
            st.session_state["audit_session_id"] = sid
            st.session_state["audit_username"] = username
            st.session_state["audit_login_dt"] = now
            ip_addr = _detect_client_ip()
            conn.execute(
                """
                INSERT INTO user_sessions
                (session_id, username, full_name, role, ip_address, login_time, last_seen, duration_min)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0.1)
                """,
                (sid, username, full_name, role, ip_addr, now_iso, now_iso),
            )
            conn.commit()
        else:
            login_dt = st.session_state.get("audit_login_dt") or now
            dur_min = round(max(0.1, (now - login_dt).total_seconds() / 60.0), 1)
            conn.execute(
                "UPDATE user_sessions SET last_seen = ?, duration_min = ? WHERE session_id = ?",
                (now_iso, dur_min, sid),
            )
            conn.commit()
    finally:
        conn.close()
    return sid


def log_activity(
    module_name: Optional[str] = None,
    option_name: Optional[str] = None,
    action_name: Optional[str] = None,
) -> None:
    """Фиксирует открытый модуль, включённую опцию или выполненную функцию в текущей сессии."""
    sid = st.session_state.get("audit_session_id")
    if not sid:
        return
    now = datetime.now()
    now_iso = now.isoformat(timespec="seconds")
    login_dt = st.session_state.get("audit_login_dt") or now
    dur_min = round(max(0.1, (now - login_dt).total_seconds() / 60.0), 1)

    conn = _get_conn()
    try:
        cur = conn.execute(
            "SELECT modules_used, options_used, actions_used FROM user_sessions WHERE session_id = ?",
            (sid,),
        )
        row = cur.fetchone()
        if not row:
            return
        mods = json.loads(row[0] or "[]")
        opts = json.loads(row[1] or "[]")
        acts = json.loads(row[2] or "[]")

        if module_name and module_name not in mods:
            mods.append(module_name)
        if option_name and option_name not in opts:
            opts.append(option_name)
        if action_name:
            tag = f"{action_name} ({now.strftime('%H:%M')})"
            if not acts or not acts[-1].startswith(action_name):
                acts.append(tag)

        conn.execute(
            """
            UPDATE user_sessions
            SET last_seen = ?, duration_min = ?, modules_used = ?, options_used = ?, actions_used = ?
            WHERE session_id = ?
            """,
            (
                now_iso,
                dur_min,
                json.dumps(mods, ensure_ascii=False),
                json.dumps(opts, ensure_ascii=False),
                json.dumps(acts[-25:], ensure_ascii=False),
                sid,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def fetch_recent_sessions(limit: int = 30) -> List[Dict[str, Any]]:
    """Возвращает последние N сессий пользователей из SQLite."""
    conn = _get_conn()
    try:
        cur = conn.execute(
            """
            SELECT username, full_name, role, ip_address, login_time, last_seen,
                   duration_min, modules_used, options_used, actions_used
            FROM user_sessions
            ORDER BY login_time DESC
            LIMIT ?
            """,
            (limit,),
        )
        out: List[Dict[str, Any]] = []
        for r in cur.fetchall():
            out.append(
                {
                    "Логин": r[0],
                    "ФИО / Организация": r[1] or r[0],
                    "Роль": r[2],
                    "IP-адрес": r[3],
                    "Время входа": r[4].replace("T", " "),
                    "Последнее действие": r[5].replace("T", " "),
                    "Длительность (мин)": r[6],
                    "Использованные модули": ", ".join(json.loads(r[7] or "[]")) or "—",
                    "Включённые опции": ", ".join(json.loads(r[8] or "[]")) or "—",
                    "Выполненные функции": "; ".join(json.loads(r[9] or "[]")) or "—",
                }
            )
        return out
    finally:
        conn.close()


def upsert_client_profile(username: str, prof: Dict[str, Any]) -> None:
    conn = _get_conn()
    try:
        contacts_raw = prof.get("contacts_list")
        contacts_str = json.dumps(contacts_raw, ensure_ascii=False) if isinstance(contacts_raw, list) else str(prof.get("contacts_info", "[]"))
        unp_clean = str(prof.get("unp", "")).strip()
        target_users = [username]
        if unp_clean:
            cur = conn.execute("SELECT username FROM client_profiles WHERE unp = ?", (unp_clean,))
            found = [r[0] for r in cur.fetchall()]
            if found:
                target_users = list(dict.fromkeys([username] + found))
        for u_item in target_users:
            conn.execute(
                """
                INSERT INTO client_profiles
                (username, org_name, unp, legal_address, iban, bic, bank_name, director_name, director_basis, contacts_info, emails, kpi_prefs)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(username) DO UPDATE SET
                    org_name=excluded.org_name, unp=excluded.unp, legal_address=excluded.legal_address,
                    iban=excluded.iban, bic=excluded.bic, bank_name=excluded.bank_name,
                    director_name=excluded.director_name, director_basis=excluded.director_basis,
                    contacts_info=excluded.contacts_info, emails=excluded.emails, kpi_prefs=excluded.kpi_prefs
                """,
                (
                    u_item, prof.get("org_name", ""), unp_clean, prof.get("legal_address", ""),
                    prof.get("iban", ""), prof.get("bic", ""), prof.get("bank_name", ""),
                    prof.get("director_name", ""), prof.get("director_basis", "Устава"),
                    contacts_str, prof.get("emails", ""),
                    json.dumps(prof.get("kpi_prefs", ["reports_30d", "econ_30d", "adg_gain", "sessions_30d", "docs_status"]), ensure_ascii=False),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def fetch_org_usernames(username: str) -> List[str]:
    """Возвращает все логины одного юридического лица (объединённые по УНП)."""
    conn = _get_conn()
    try:
        cur = conn.execute("SELECT unp FROM client_profiles WHERE username = ?", (username,))
        r = cur.fetchone()
        unp_val = str(r[0]).strip() if (r and r[0]) else ""
        if not unp_val:
            return [username]
        cur2 = conn.execute("SELECT username FROM client_profiles WHERE unp = ?", (unp_val,))
        res = [x[0] for x in cur2.fetchall()]
        return res if res else [username]
    finally:
        conn.close()


def generate_next_contract_code(unp: str, username: str) -> str:
    """Формирует уникальный код договора РБ: БЭ-<ГГГГ>/<УНП>-<Порядковый №>."""
    yr = datetime.now().strftime("%Y")
    org_code = str(unp).strip() if str(unp).strip() else ("000000000" if username == "superadmin" else username.upper())
    conn = _get_conn()
    try:
        cur = conn.execute("SELECT COUNT(*) FROM client_contracts")
        cnt = int(cur.fetchone()[0]) + 1
        return f"БЭ-{yr}/{org_code}-{cnt:03d}"
    finally:
        conn.close()


def fetch_client_profile(username: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        cur = conn.execute("SELECT * FROM client_profiles WHERE username = ?", (username,))
        r = cur.fetchone()
        if not r:
            return {
                "username": username, "org_name": "", "unp": "", "legal_address": "",
                "iban": "", "bic": "", "bank_name": "", "director_name": "",
                "director_basis": "Устава", "contacts_info": "", "emails": "",
                "kpi_prefs": ["reports_30d", "econ_30d", "adg_gain", "sessions_30d", "docs_status"],
            }
        try:
            c_list = json.loads(r[9]) if (r[9] and str(r[9]).strip().startswith("[")) else []
        except Exception:
            c_list = []
        return {
            "username": r[0], "org_name": r[1], "unp": r[2], "legal_address": r[3],
            "iban": r[4], "bic": r[5], "bank_name": r[6], "director_name": r[7],
            "director_basis": r[8], "contacts_info": r[9], "contacts_list": c_list, "emails": r[10],
            "kpi_prefs": json.loads(r[11] or '["reports_30d","econ_30d","adg_gain","sessions_30d","docs_status"]'),
        }
    finally:
        conn.close()


def save_price_list_item(item_key: str, item_type: str, title: str, base_price_byn: float) -> None:
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO price_list_items VALUES (?, ?, ?, ?, ?) ON CONFLICT(item_key) DO UPDATE SET title=excluded.title, base_price_byn=excluded.base_price_byn, updated_at=excluded.updated_at",
            (item_key, item_type, title, float(base_price_byn), datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
        conn.commit()
    finally:
        conn.close()


def fetch_price_list() -> Dict[str, Dict[str, Any]]:
    conn = _get_conn()
    try:
        cur = conn.execute("SELECT item_key, item_type, title, base_price_byn, updated_at FROM price_list_items")
        return {r[0]: {"item_type": r[1], "title": r[2], "base_price_byn": r[3], "updated_at": r[4]} for r in cur.fetchall()}
    finally:
        conn.close()


def save_client_discount(username: str, item_key: str, discount_pct: float, valid_from: str, valid_to: str, doc_mode: str, agreement_num: str = "", note: str = "") -> str:
    did = uuid.uuid4().hex[:10]
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO client_discounts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (did, username, item_key, float(discount_pct), valid_from, valid_to, doc_mode, agreement_num, note),
        )
        conn.commit()
    finally:
        conn.close()
    return did


def fetch_client_discounts(username: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        sql = "SELECT * FROM client_discounts " + ("WHERE username = ? OR username = '__ALL__' " if username else "") + "ORDER BY valid_to DESC"
        cur = conn.execute(sql, (username,) if username else ())
        return [
            {
                "disc_id": r[0], "username": r[1], "item_key": r[2], "discount_pct": r[3],
                "valid_from": r[4], "valid_to": r[5], "doc_mode": r[6], "agreement_num": r[7], "note": r[8],
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def add_contract_revision(username: str, contract_num: str, version_num: int, author_side: str, status: str, contract_text: str, diff_html: str = "", risk_comments: str = "", admin_reply: str = "", file_path: str = "") -> str:
    rid = uuid.uuid4().hex[:12]
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO contract_revisions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (rid, username, contract_num, int(version_num), datetime.now().strftime("%Y-%m-%d %H:%M"), author_side, status, contract_text, diff_html, risk_comments, admin_reply, file_path),
        )
        conn.commit()
    finally:
        conn.close()
    return rid


def fetch_contract_revisions(username: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        sql = "SELECT * FROM contract_revisions " + ("WHERE username = ? " if username else "") + "ORDER BY created_at DESC"
        cur = conn.execute(sql, (username,) if username else ())
        return [
            {
                "rev_id": r[0], "username": r[1], "contract_num": r[2], "version_num": r[3],
                "created_at": r[4], "author_side": r[5], "status": r[6], "contract_text": r[7],
                "diff_html": r[8], "risk_comments": r[9], "admin_reply": r[10], "file_path": r[11],
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def update_contract_revision(rev_id: str, status: str, admin_reply: str = "") -> None:
    conn = _get_conn()
    try:
        conn.execute("UPDATE contract_revisions SET status = ?, admin_reply = ? WHERE rev_id = ?", (status, admin_reply, rev_id))
        conn.commit()
    finally:
        conn.close()


def upsert_monthly_package(pkg: Dict[str, Any]) -> str:
    pid = pkg.get("pkg_id") or f"{pkg['username']}_{pkg['period_ym']}"
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO monthly_packages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(pkg_id) DO UPDATE SET
                contract_num=excluded.contract_num, invoice_num=excluded.invoice_num, invoice_amount=excluded.invoice_amount,
                invoice_sent_at=excluded.invoice_sent_at, paid_confirmed=excluded.paid_confirmed, payment_note=excluded.payment_note,
                act_num=excluded.act_num, act_sent_at=excluded.act_sent_at, act_signed_scan_path=excluded.act_signed_scan_path,
                paper_requested=excluded.paper_requested, paper_sent_note=excluded.paper_sent_note,
                reminder_count=excluded.reminder_count, escalated_admin=excluded.escalated_admin,
                usage_report_path=excluded.usage_report_path, invoice_file_path=excluded.invoice_file_path, act_file_path=excluded.act_file_path
            """,
            (
                pid, pkg["username"], pkg["period_ym"], pkg.get("contract_num", ""), pkg.get("invoice_num", ""),
                float(pkg.get("invoice_amount", 0.0)), pkg.get("invoice_sent_at", ""), int(pkg.get("paid_confirmed", 0)),
                pkg.get("payment_note", ""), pkg.get("act_num", ""), pkg.get("act_sent_at", ""),
                pkg.get("act_signed_scan_path", ""), int(pkg.get("paper_requested", 0)), pkg.get("paper_sent_note", ""),
                int(pkg.get("reminder_count", 0)), int(pkg.get("escalated_admin", 0)),
                pkg.get("usage_report_path", ""), pkg.get("invoice_file_path", ""), pkg.get("act_file_path", ""),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return pid


def fetch_monthly_packages(username: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        sql = "SELECT * FROM monthly_packages " + ("WHERE username = ? " if username else "") + "ORDER BY period_ym DESC"
        cur = conn.execute(sql, (username,) if username else ())
        return [
            {
                "pkg_id": r[0], "username": r[1], "period_ym": r[2], "contract_num": r[3], "invoice_num": r[4],
                "invoice_amount": r[5], "invoice_sent_at": r[6], "paid_confirmed": r[7], "payment_note": r[8],
                "act_num": r[9], "act_sent_at": r[10], "act_signed_scan_path": r[11], "paper_requested": r[12],
                "paper_sent_note": r[13], "reminder_count": r[14], "escalated_admin": r[15],
                "usage_report_path": r[16], "invoice_file_path": r[17], "act_file_path": r[18],
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def add_crm_task(username: str, org_name: str, due_date: str, priority: str, title: str, details: str = "") -> str:
    tid = uuid.uuid4().hex[:10]
    conn = _get_conn()
    try:
        conn.execute("INSERT INTO crm_tasks VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Открыта')", (tid, username, org_name, datetime.now().strftime("%Y-%m-%d %H:%M"), due_date, priority, title, details))
        conn.commit()
    finally:
        conn.close()
    return tid


def fetch_crm_tasks(username: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        sql = "SELECT * FROM crm_tasks " + ("WHERE username = ? " if username else "") + "ORDER BY due_date ASC"
        cur = conn.execute(sql, (username,) if username else ())
        return [{"task_id": r[0], "username": r[1], "org_name": r[2], "created_at": r[3], "due_date": r[4], "priority": r[5], "title": r[6], "details": r[7], "status": r[8]} for r in cur.fetchall()]
    finally:
        conn.close()


def close_crm_task(task_id: str) -> None:
    conn = _get_conn()
    try:
        conn.execute("UPDATE crm_tasks SET status = 'Выполнена' WHERE task_id = ?", (task_id,))
        conn.commit()
    finally:
        conn.close()


def save_company_document(doc_category: str, doc_title: str, file_path: str, detected_type: str = "") -> str:
    did = uuid.uuid4().hex[:10]
    conn = _get_conn()
    try:
        conn.execute("INSERT INTO company_documents VALUES (?, ?, ?, ?, ?, ?)", (did, doc_category, doc_title, datetime.now().strftime("%Y-%m-%d %H:%M"), file_path, detected_type))
        conn.commit()
    finally:
        conn.close()
    return did


def fetch_company_documents() -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        cur = conn.execute("SELECT * FROM company_documents ORDER BY uploaded_at DESC")
        return [{"doc_id": r[0], "doc_category": r[1], "doc_title": r[2], "uploaded_at": r[3], "file_path": r[4], "detected_type": r[5]} for r in cur.fetchall()]
    finally:
        conn.close()


def upsert_doc_registry(rec: Dict[str, Any]) -> str:
    rid = rec.get("reg_id") or uuid.uuid4().hex[:12]
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO document_registry
            (reg_id, username, org_name, unp, doc_type, doc_num, doc_date, sent_at, sent_emails, edo_status, paper_status, copies_count, postal_track, file_path, notes, amount_byn)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(reg_id) DO UPDATE SET
                sent_at=excluded.sent_at, sent_emails=excluded.sent_emails, edo_status=excluded.edo_status,
                paper_status=excluded.paper_status, copies_count=excluded.copies_count,
                postal_track=excluded.postal_track, file_path=excluded.file_path, notes=excluded.notes,
                amount_byn=excluded.amount_byn
            """,
            (
                rid, rec["username"], rec.get("org_name", ""), rec.get("unp", ""),
                rec["doc_type"], rec["doc_num"], rec["doc_date"], rec.get("sent_at", ""),
                rec.get("sent_emails", ""), rec.get("edo_status", "Сформирован"),
                rec.get("paper_status", "Ожидается оригинал почтой"), int(rec.get("copies_count", 2)),
                rec.get("postal_track", ""), rec.get("file_path", ""), rec.get("notes", ""),
                float(rec.get("amount_byn", 0.0)),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return rid


def fetch_doc_registry(username: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        sql = "SELECT * FROM document_registry " + ("WHERE username = ? " if username else "") + "ORDER BY doc_date DESC"
        cur = conn.execute(sql, (username,) if username else ())
        return [
            {
                "reg_id": r[0], "username": r[1], "org_name": r[2], "unp": r[3],
                "doc_type": r[4], "doc_num": r[5], "doc_date": r[6], "sent_at": r[7],
                "sent_emails": r[8], "edo_status": r[9], "paper_status": r[10],
                "copies_count": r[11], "postal_track": r[12], "file_path": r[13], "notes": r[14],
                "amount_byn": float(r[15]) if len(r) > 15 and r[15] is not None else 0.0,
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def has_signed_contract_for_invoice(username: str) -> Tuple[bool, str, str]:
    """Проверяет ворота: есть ли подписанный скан договора (или разрешение руководителя на счёт без договора). Возвращает (можно_выставлять_счёт, дата_основания, причина)."""
    docs = fetch_doc_registry(username)
    signed_c = [d for d in docs if d["doc_type"] == "Договор" and "Подписан" in d["edo_status"]]
    if signed_c:
        return True, signed_c[0]["doc_date"], f"Подписан скан договора № {signed_c[0]['doc_num']} от {signed_c[0]['doc_date']}"
    approved_no_c = [d for d in docs if d["doc_type"] == "Договор" and "Согласовано без договора" in d["edo_status"]]
    if approved_no_c:
        return True, approved_no_c[0]["doc_date"], f"Исключение согласовано руководителем ({approved_no_c[0]['notes']})"
    sent_c = [d for d in docs if d["doc_type"] == "Договор"]
    if sent_c:
        return False, sent_c[0]["doc_date"], f"Счёт не может быть выставлен без подписанного договора. Договор № {sent_c[0]['doc_num']} отправлен {sent_c[0]['sent_at'] or sent_c[0]['doc_date']} на адрес: {sent_c[0]['sent_emails'] or 'не указан'}."
    return False, "", "Счёт не может быть выставлен: Договор ещё не сформирован и не отправлен клиенту."


def upsert_staff_member(rec: Dict[str, Any]) -> None:
    eid = rec.get("emp_id") or uuid.uuid4().hex[:10]
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO staff_payroll (emp_id, full_name, role_title, emp_type, rate_share, base_net_byn, bonus_net_byn, penalty_net_byn, hire_date, vacation_days_left, sick_days_month, active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(emp_id) DO UPDATE SET
                full_name=excluded.full_name, role_title=excluded.role_title, emp_type=excluded.emp_type,
                rate_share=excluded.rate_share, base_net_byn=excluded.base_net_byn, bonus_net_byn=excluded.bonus_net_byn,
                penalty_net_byn=excluded.penalty_net_byn, vacation_days_left=excluded.vacation_days_left,
                sick_days_month=excluded.sick_days_month, active=excluded.active
            """,
            (
                eid, rec["full_name"], rec["role_title"], rec.get("emp_type", "Штат"),
                float(rec.get("rate_share", 1.0)), float(rec.get("base_net_byn", 0.0)),
                float(rec.get("bonus_net_byn", 0.0)), float(rec.get("penalty_net_byn", 0.0)),
                rec.get("hire_date", ""), int(rec.get("vacation_days_left", 24)),
                int(rec.get("sick_days_month", 0)), int(rec.get("active", 1)),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def fetch_staff_members(only_active: bool = True) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        sql = "SELECT * FROM staff_payroll " + ("WHERE active = 1 " if only_active else "") + "ORDER BY emp_type, full_name"
        cur = conn.execute(sql)
        return [
            {
                "emp_id": r[0], "full_name": r[1], "role_title": r[2], "emp_type": r[3],
                "rate_share": float(r[4]), "base_net_byn": float(r[5]), "bonus_net_byn": float(r[6]),
                "penalty_net_byn": float(r[7]), "hire_date": r[8], "vacation_days_left": int(r[9]),
                "sick_days_month": int(r[10]), "active": int(r[11]),
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def archive_document_item(category: str, title: str, content_text: str, reason: str = "") -> None:
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO archived_items (arch_id, category, title, archived_at, reason, content_text) VALUES (?, ?, ?, ?, ?, ?)",
            (uuid.uuid4().hex[:12], category, title, datetime.now().strftime("%Y-%m-%d %H:%M"), reason, content_text),
        )
        conn.commit()
    finally:
        conn.close()


def fetch_archived_items() -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        cur = conn.execute("SELECT arch_id, category, title, archived_at, reason, content_text FROM archived_items ORDER BY archived_at DESC")
        return [{"arch_id": r[0], "category": r[1], "title": r[2], "archived_at": r[3], "reason": r[4], "content_text": r[5]} for r in cur.fetchall()]
    finally:
        conn.close()