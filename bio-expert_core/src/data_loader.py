# -*- coding: utf-8 -*-
"""data_loader.py — единый слой доступа к данным (правило миграции архитектуры).
D-010: только факт-ключи из config/system_config.json (paths, files).
Все чтения/записи — через этот модуль (v1). Для v2 (PostgreSQL) — тот же API.
"""
import json
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "system_config.json"
_CACHE = {}

def load_config():
    if "cfg" not in _CACHE:
        _CACHE["cfg"] = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return _CACHE["cfg"]

def resolve_path(key, must_exist=False):
    """key из files (файл) или paths (папка). Возвращает Path от ROOT."""
    cfg = load_config()
    if key in cfg.get("files", {}):
        p = ROOT / cfg["files"][key]
    elif key in cfg.get("paths", {}):
        p = ROOT / cfg["paths"][key]
    else:
        # допускаем прямой относительный путь
        p = ROOT / key
    if must_exist and not p.exists():
        raise FileNotFoundError(f"data_loader: {key} -> {p}")
    return p

def load_json(key_or_path):
    p = resolve_path(key_or_path, must_exist=True)
    return json.loads(p.read_text(encoding="utf-8"))

def load_jsonl(key_or_path):
    p = resolve_path(key_or_path, must_exist=True)
    rows = []
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows

def save_json(key_or_path, data, indent=1):
    p = resolve_path(key_or_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(p.parent), delete=False, newline="\n")
    try:
        json.dump(data, tmp, ensure_ascii=False, indent=indent)
        tmp.close()
        os.replace(tmp.name, p)
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)
    return p

def save_jsonl(key_or_path, rows):
    p = resolve_path(key_or_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return p

def append_jsonl(key_or_path, rows):
    p = resolve_path(key_or_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return p

def kb_path(name):
    return ROOT / "data" / "kb" / name

def reports_path(name):
    return ROOT / "data" / "reports" / name