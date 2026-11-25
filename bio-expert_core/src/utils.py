# -*- coding: utf-8 -*-
"""
utils.py — общие функции ядра «БИО-ЭКСПЕРТ» v3.0.

Содержит:
  - load_config()           — читает system_config.json
  - resolve_path(cfg, key)  — резолвит относительный путь или ключ
  - load_json(path)         — читает JSON
  - load_jsonl(path)        — читает JSONL (построчно)
  - log(msg, level)         — простое логирование в stdout
  - op_compare(a, op, b)    — сравнение двух чисел по оператору
"""
import json
import sys
from pathlib import Path

# Кодировка: PowerShell по умолчанию cp866, кириллица в log() ломается.
# reconfigure — один раз на импорте, для всех модулей.
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "system_config.json"


# ---------- Логирование ----------
def log(msg, level="INFO"):
    """Простое логирование в stdout. Уровни: DEBUG, INFO, WARN, ERR."""
    prefix = f"[{level}]"
    print(f"{prefix} {msg}")


# ---------- Конфиг ----------
def load_config(path=None):
    p = Path(path) if path else CONFIG_PATH
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve_path(cfg, key_or_rel):
    """Принимает ключ из cfg['files'] / cfg['paths'], либо относительный путь."""
    if key_or_rel in cfg.get("files", {}):
        rel = cfg["files"][key_or_rel]
    elif key_or_rel in cfg.get("paths", {}):
        rel = cfg["paths"][key_or_rel]
    else:
        rel = key_or_rel
    p = Path(rel)
    if p.is_absolute():
        return p
    return (ROOT / rel).resolve()


# ---------- Чтение данных ----------
def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                log(f"{Path(path).name}:{i} — невалидный JSON: {e}", "WARN")
    return rows


# ---------- Сравнение ----------
_OP_MAP = {
    "<":  lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">":  lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
}


def op_compare(a, op, b):
    """
    Сравнить a и b по оператору op.
    Возвращает True/False, либо None если op неизвестен или a/b не числа.
    'normal' — особая логика (между low и high), обрабатывается отдельно в модуле.
    """
    if op == "normal":
        return None
    fn = _OP_MAP.get(op)
    if fn is None:
        return None
    try:
        return fn(float(a), float(b))
    except (TypeError, ValueError):
        return None


# ---------- CLI ----------
if __name__ == "__main__":
    cfg = load_config()
    log(f"project={cfg['project']} version={cfg['version']}")
    for k in cfg["files"]:
        p = resolve_path(cfg, k)
        exists = "OK" if p.exists() else "MISSING"
        log(f"  {k:30s} -> {p}  [{exists}]")