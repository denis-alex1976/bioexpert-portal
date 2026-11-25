# -*- coding: utf-8 -*-
r"""M17 Admin v1 (backup/restore/list, stdlib zipfile/shutil). D-010: offline, без зависимостей.
backups/bio-expert_YYYY-MM-DD.zip; идемпотентно по дате; restore -> target_dir (не в data/ без явного выбора)."""
import json, shutil, zipfile
from datetime import date as _date, datetime, timezone
from pathlib import Path

def _admin_dir(cfg):
    if cfg.get("admin_dir"):
        return Path(cfg["admin_dir"])
    if cfg.get("paths", {}).get("admin"):
        return Path(cfg["paths"]["admin"])
    return Path("data/admin")

def _backups_dir(cfg):
    if cfg.get("backups_dir"):
        return Path(cfg["backups_dir"])
    if cfg.get("paths", {}).get("backups"):
        return Path(cfg["paths"]["backups"])
    return Path("backups")

def _data_dir(cfg):
    if cfg.get("data_dir"):
        return Path(cfg["data_dir"])
    return Path("data")

def _schedule_path(cfg):
    return _admin_dir(cfg) / "backup_schedule.json"

def _last_path(cfg):
    return _admin_dir(cfg) / "last_backup.json"

def _read_json(p, default):
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))

def _write_json(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

def _now():
    return datetime.now(timezone.utc).isoformat()

# D-010: бэкап = конфиги + артефакты (воспроизводимое сырьё НЕ бэкапим).
_DEFAULT_DIRS = ["references", "prognosis", "auth", "audit", "admin", "sync", "reports"]
_DEFAULT_FILES = ["patterns_rules_engine.json", "pathogenesis_graph.json"]
_DEFAULT_KB_GLOBS = ["kb_manifest*.json"]  # kb/ — только манифесты, не 01_deviations* (54МБ×6)

def _default_includes():
    return {"dirs": list(_DEFAULT_DIRS), "files": list(_DEFAULT_FILES), "kb_globs": list(_DEFAULT_KB_GLOBS)}

def _ensure_last(cfg, out):
    last = _read_json(_last_path(cfg), None)
    today = _date.today().isoformat()
    if not last or last.get("date") != today:
        _write_json(_last_path(cfg), {"date": today, "path": str(out), "created_at": _now()})

def backup_now(cfg):
    data = _data_dir(cfg)
    bdir = _backups_dir(cfg)
    bdir.mkdir(parents=True, exist_ok=True)
    today = _date.today().isoformat()
    out = bdir / f"bio-expert_{today}.zip"
    if out.exists():
        _ensure_last(cfg, out)  # ФИКС: не терять _last при идемпотентном return
        return str(out)
    data.mkdir(parents=True, exist_ok=True)
    inc = cfg.get("include") or _default_includes()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for d in inc.get("dirs", []):
            root = data / d
            if not root.exists():
                continue
            for f in root.rglob("*"):
                if f.is_file():
                    z.write(f, f.relative_to(data))
        for fname in inc.get("files", []):
            f = data / fname
            if f.exists():
                z.write(f, f.relative_to(data))
        # kb/ — только манифесты (kb_globs)
        kb = data / "kb"
        if kb.exists():
            for g in inc.get("kb_globs", []):
                for f in kb.glob(g):
                    if f.is_file():
                        z.write(f, f.relative_to(data))
    _ensure_last(cfg, out)
    return str(out)

def list_backups(cfg):
    bdir = _backups_dir(cfg)
    if not bdir.exists():
        return []
    items = []
    for p in sorted(bdir.glob("*.zip"), key=lambda x: x.stat().st_mtime, reverse=True):
        items.append({"id": p.name, "path": str(p), "size": p.stat().st_size,
                      "created_at": datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat()})
    return items

def restore(backup_id, target_dir, cfg):
    bdir = _backups_dir(cfg)
    src = bdir / backup_id
    if not src.exists():
        return {"ok": False, "reason": "not_found", "backup_id": backup_id}
    tgt = Path(target_dir)
    tgt.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(src, "r") as z:
        z.extractall(tgt)
    return {"ok": True, "backup_id": backup_id, "target_dir": str(tgt)}

def should_backup_now(cfg):
    last = _read_json(_last_path(cfg), None)
    if not last:
        return True
    return last.get("date") != _date.today().isoformat()

def ensure_backup_schedule(cfg):
    p = _schedule_path(cfg)
    if not p.exists():
        _write_json(p, {"enabled": True, "time": "03:00", "keep_days": 30,
                        "backup_dir": str(_backups_dir(cfg))})
    return _read_json(p, {})