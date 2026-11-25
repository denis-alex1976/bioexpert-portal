# -*- coding: utf-8 -*-
r"""М10 Prognosis. get_prognosis(pattern_codes, cfg) -> список сработавших рисков.
D-010: если паттерн не покрыт prognosis_links -> не срабатывает (prognosis null на engine).
D-017: min_match из prognosis_rules, не подгоняем пороги.
Путь: cfg["paths"]["prognosis"] (архитектурно правильно) ИЛИ cfg["prognosis_dir"] (обратная совместимость с тестами).
Модуль не мутирует вход, только читает prognosis_rules.json."""
import json
from pathlib import Path


def _prognosis_dir(cfg):
    r"""Вернуть Path к data/prognosis. Приоритет: cfg["paths"]["prognosis"], затем cfg["prognosis_dir"], затем дефолт."""
    if isinstance(cfg, dict):
        paths = cfg.get("paths") or {}
        if isinstance(paths, dict) and paths.get("prognosis"):
            return Path(paths["prognosis"])
        if cfg.get("prognosis_dir"):
            return Path(cfg["prognosis_dir"])
    return Path("data/prognosis")


def _load_rules(cfg):
    f = _prognosis_dir(cfg) / "prognosis_rules.json"
    if not f.exists():
        return []
    return json.loads(f.read_text(encoding="utf-8")).get("risks", [])


def get_prognosis(pattern_codes, cfg):
    r"""pattern_codes: список сработавших pattern_code (CONFIRMED/HIGH_RISK).
    Возвращает список рисков, где len(set(patterns) & set(trigger_patterns)) >= min_match.
    Пустой список -> prognosis null (D-010: нет данных, не выдумывать)."""
    if not pattern_codes:
        return []
    codes = set(pattern_codes)
    rules = _load_rules(cfg)
    result = []
    for r in rules:
        triggers = set(r.get("trigger_patterns", []))
        matched = codes & triggers
        if len(matched) >= r.get("min_match", 1):
            result.append({
                "risk_id": r["risk_id"],
                "name": r["name"],
                "matched_patterns": sorted(matched),
                "timeframe": r.get("timeframe", ""),
                "consequences": r.get("consequences", []),
                "correction_outcome": r.get("correction_outcome", ""),
            })
    return result