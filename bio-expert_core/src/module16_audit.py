# -*- coding: utf-8 -*-
r"""M16 Audit v1 (append-only jsonl, rotate by bytes, stdlib).
D-010: append-only (open 'a'), не перезаписывает. rotate: архив + новый пустой.
Файлы: data/audit/audit_log.jsonl, data/audit/log_rotation.json."""
import json
from datetime import datetime, timezone
from pathlib import Path

def _dir(cfg):
    if cfg.get("audit_dir"):
        return Path(cfg["audit_dir"])
    if cfg.get("paths", {}).get("audit"):
        return Path(cfg["paths"]["audit"])
    return Path("data/audit")

def _log_path(cfg):
    return _dir(cfg) / "audit_log.jsonl"

def _rot_path(cfg):
    return _dir(cfg) / "log_rotation.json"

def _rot_cfg(cfg):
    p = _rot_path(cfg)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"max_bytes": 100_000_000, "max_days": 30}

def _now():
    return datetime.now(timezone.utc).isoformat()

def log_action(user, role, action, target=None, status="ok", note="", cfg=None):
    cfg = cfg or {}
    p = _log_path(cfg)
    p.parent.mkdir(parents=True, exist_ok=True)
    ev = {"timestamp": _now(), "user": user, "role": role, "action": action,
          "target": target, "status": status, "note": note}
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return ev

def read_log(cfg, limit=100):
    p = _log_path(cfg)
    if not p.exists():
        return []
    lines = p.read_text(encoding="utf-8").splitlines()
    return [json.loads(l) for l in lines[-limit:] if l.strip()]

def rotate_logs(cfg):
    p = _log_path(cfg)
    if not p.exists():
        return None
    rc = _rot_cfg(cfg)
    max_bytes = rc.get("max_bytes", 100_000_000)
    size = p.stat().st_size
    if size <= max_bytes:
        return None
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    archive = _dir(cfg) / f"audit_log.{ts}.jsonl"
    p.rename(archive)
    p.write_text("", encoding="utf-8")
    return archive