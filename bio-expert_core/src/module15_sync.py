# -*- coding: utf-8 -*-
r"""M15 Sync v1 (offline-заглушка). D-010: облако — перспектива; offline-first, без сети."""
import json
from pathlib import Path

def _sync_dir(cfg):
    if cfg.get("sync_dir"):
        return Path(cfg["sync_dir"])
    if cfg.get("paths", {}).get("sync"):
        return Path(cfg["paths"]["sync"])
    return Path("data/sync")

def _cfg_path(cfg):
    return _sync_dir(cfg) / "sync_config.json"

def _read(cfg):
    p = _cfg_path(cfg)
    if not p.exists():
        return {"mode": "offline", "server_url": None, "last_sync": None}
    return json.loads(p.read_text(encoding="utf-8"))

def sync_status(cfg):
    c = _read(cfg)
    return {"mode": c.get("mode", "offline"), "server_url": c.get("server_url"),
            "last_sync": c.get("last_sync")}

def sync_now(cfg):
    # D-010: offline — без сетевых вызовов, честная заглушка
    return {"status": "offline_mode", "message": "Синхронизация отключена",
            "last_sync": _read(cfg).get("last_sync")}