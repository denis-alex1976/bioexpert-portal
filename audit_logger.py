import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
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
    conn.commit()
    return conn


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