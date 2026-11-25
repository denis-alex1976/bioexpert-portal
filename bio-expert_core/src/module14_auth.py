# -*- coding: utf-8 -*-
r"""M14 AuthRBAC v1 (offline, stdlib pbkdf2_hmac, no bcrypt).
D-010: нет bcrypt -> pbkdf2_hmac (100k, sha256, salt 16b hex).
Файлы: data/auth/users_db.json, data/auth/roles_matrix.json.
Не мутирует вход (копия dict). Offline: 1 локальный админ + N пользователей."""
import json, hashlib, secrets
from datetime import datetime, timezone
from pathlib import Path

_DEFAULT_ROLES = {
    "roles": {
        "superadmin": ["*"],
        "admin": ["run_engine", "export_pdf", "read", "manage_users"],
        "user": ["run_engine", "export_pdf", "read"],
    },
    "offline_default": "admin",
}

def _dir(cfg):
    if cfg.get("auth_dir"):
        return Path(cfg["auth_dir"])
    if cfg.get("paths", {}).get("auth"):
        return Path(cfg["paths"]["auth"])
    return Path("data/auth")

def _users_path(cfg):
    return _dir(cfg) / "users_db.json"

def _roles_path(cfg):
    return _dir(cfg) / "roles_matrix.json"

def _read_json(p, default):
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))

def _write_json(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

def _hash(password, salt_hex=None):
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return h.hex(), salt.hex()

def _roles(cfg):
    d = _read_json(_roles_path(cfg), None)
    return d if d else _DEFAULT_ROLES

def _now():
    return datetime.now(timezone.utc).isoformat()

def list_users(cfg):
    return _read_json(_users_path(cfg), {"users": []}).get("users", [])

def create_user(username, password, role="user", cfg=None, cluster_id=None):
    cfg = cfg or {}
    db = _read_json(_users_path(cfg), {"users": []})
    users = list(db.get("users", []))  # копия (не мутируем вход)
    if any(u.get("username") == username for u in users):
        raise ValueError(f"user exists: {username}")
    h, salt = _hash(password)
    u = {"user_id": f"u{len(users)+1}", "username": username,
         "password_hash": h, "salt": salt, "role": role,
         "cluster_id": cluster_id, "active": True, "created_at": _now()}
    users.append(u)
    db["users"] = users
    _write_json(_users_path(cfg), db)
    return {k: u[k] for k in ("user_id", "username", "role", "active")}

def login(username, password, cfg):
    users = list_users(cfg)
    u = next((x for x in users if x.get("username") == username and x.get("active")), None)
    if not u:
        return {"ok": False, "reason": "unknown_user"}
    h, _ = _hash(password, u.get("salt"))
    if not secrets.compare_digest(h, u.get("password_hash", "")):
        return {"ok": False, "reason": "bad_password"}
    return {"ok": True, "user_id": u["user_id"], "role": u["role"], "username": u["username"]}

def logout(user_id, cfg=None):
    # stateless: просто возвращаем ok (сессии не хранятся в v1; audit — снаружи)
    return {"ok": True, "user_id": user_id}

def check_permission(role, action, cfg):
    roles = _roles(cfg).get("roles", {})
    allowed = roles.get(role, [])
    if "*" in allowed:
        return True
    return action in allowed

def reset_password(user_id, new_password, cfg):
    db = _read_json(_users_path(cfg), {"users": []})
    users = list(db.get("users", []))
    for u in users:
        if u.get("user_id") == user_id:
            h, salt = _hash(new_password)
            u["password_hash"] = h; u["salt"] = salt
            db["users"] = users
            _write_json(_users_path(cfg), db)
            return {"ok": True, "user_id": user_id}
    return {"ok": False, "reason": "not_found"}

def offline_default_admin(cfg):
    users = list_users(cfg)
    a = next((u for u in users if u.get("role") == "superadmin"), None)
    if a:
        return {k: a[k] for k in ("user_id", "username", "role", "active")}
    return create_user("admin", "admin", role="superadmin", cfg=cfg)