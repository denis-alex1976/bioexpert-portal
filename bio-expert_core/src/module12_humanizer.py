# -*- coding: utf-8 -*-
r"""M12 Humanizer v1. Template-режим, offline (без LLM).
Источники (факт, D-010):
  terms 340 (10_style_profile.json) -> глоссарий;
  recommendations 925 -> "что делать" (топ по freq);
  prognosis_rules.json -> consequences/timeframe;
  06_pattern_causes.v2.jsonl -> pattern -> cause (топ по n_protocols, cause_theme);
  patterns_templates_dictionary.json -> text_short (fallback = код);
  phrases 100 -> НЕ использовать v1 (все df 119-120, boilerplate; D-010).
no_ref -> "нет нормы" (честно). Пустой input -> "".
"""
import json
from pathlib import Path
from collections import Counter

# --- ленивые загрузчики (кэш в модуле) ---
_CACHE = {}

def _load_json(path):
    p = Path(path)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))

def _load_jsonl(path):
    p = Path(path)
    if not p.exists():
        return []
    rows = []
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows

def _style(cfg):
    key = ("style", cfg.get("style_profile_path"))
    if key not in _CACHE:
        d = _load_json(cfg.get("style_profile_path", "data/kb/10_style_profile.json")) or {}
        _CACHE[key] = d
    return _CACHE[key]

def _causes(cfg):
    key = ("causes", cfg.get("causes_path"))
    if key not in _CACHE:
        _CACHE[key] = _load_jsonl(cfg.get("causes_path", "data/kb/06_pattern_causes.v2.jsonl"))
    return _CACHE[key]

def _prognosis_rules(cfg):
    key = ("prog", cfg.get("prognosis_rules_path"))
    if key not in _CACHE:
        _CACHE[key] = _load_json(cfg.get("prognosis_rules_path", "data/prognosis/prognosis_rules.json")) or {}
    return _CACHE[key]

def _templates(cfg):
    key = ("tpl", cfg.get("templates_path"))
    if key not in _CACHE:
        d = _load_json(cfg.get("templates_path", "../bio-expert 2.0/patterns_templates_dictionary.json")) or {}
        _CACHE[key] = {t.get("pattern_code"): t for t in d.get("templates", []) if isinstance(t, dict)}
    return _CACHE[key]

# --- утилиты ---
def _short_name(code, cfg):
    t = _templates(cfg).get(code) or {}
    return t.get("text_short") or code

def _top_terms(cfg, n=5):
    terms = _style(cfg).get("terms", []) or []
    terms = sorted(terms, key=lambda x: x.get("freq", 0), reverse=True)
    return terms[:n]

def _top_recs(cfg, n=3):
    recs = _style(cfg).get("recommendations", []) or []
    recs = sorted(recs, key=lambda x: x.get("freq", 0), reverse=True)
    return recs[:n]

def _causes_for(pattern, cfg, top_k=2):
    rows = [r for r in _causes(cfg) if r.get("pattern") == pattern]
    rows.sort(key=lambda r: r.get("n_protocols") or 0, reverse=True)
    return rows[:top_k]

def _clinical_rules(cfg):
    key = cfg.get("clinical_rules_path", "data/reports/13_clinical_rules.jsonl")
    if key in _CACHE: return _CACHE[key]
    _CACHE[key] = _load_jsonl(key)
    return _CACHE[key]

def _clinical_quotes(pattern, cfg, top_k=2):
    """D-010: цитаты Latimer по conflict_group паттерна. Нет группы/цитат — пусто."""
    try:
        eng = _load_json(cfg.get("patterns_rules_engine_path", "data/patterns/patterns_rules_engine.json")) or {}
        rules = eng.get("rules") or eng.get("pattern_rules") or []
        grp = next((r.get("conflict_group") for r in rules if r.get("pattern_code")==pattern), None)
    except Exception:
        return []
    if not grp: return []
    rows = [x for x in _clinical_rules(cfg) if x.get("status")=="active" and x.get("conflict_group")==grp and x.get("quote")]
    rows.sort(key=lambda x: (x.get("confidence")!="high", x.get("page") or 0))
    return [{"quote": x["quote"], "source_id": x.get("source_id"), "page": x.get("page")} for x in rows[:top_k]]

def _prognosis_for_pattern(pattern, cfg):
    """Факт: prognosis_rules.json -> top-level 'risks' (7). Триггер по trigger_patterns, min_match."""
    d = _prognosis_rules(cfg) or {}
    risks = d.get("risks") or d.get("rules") or d.get("prognoses") or []
    for r in risks:
        tp = r.get("trigger_patterns") or []
        if pattern in tp:
            return r
    return None

def _pattern_counts(engine_out):
    c = Counter()
    for a in engine_out.get("animals", []) or []:
        for key in ("confirmed", "high_risk"):
            for item in a.get(key, []) or []:
                if isinstance(item, dict):
                    code = item.get("pattern_code")
                else:
                    code = item
                if code:
                    c[code] += 1
    return c

# --- основной контракт ---
def humanize(engine_out, cfg):
    """engine_out -> {"summary": str, "full_report": str}. Пустой input -> ""."""
    animals = engine_out.get("animals", []) or []
    if not animals:
        return {"summary": "", "full_report": ""}

    protocol_id = engine_out.get("protocol_id") or "—"
    groups = Counter(a.get("group") for a in animals if a.get("group"))
    groups_str = ", ".join(f"{g} (n={n})" for g, n in groups.most_common()) or "—"

    pat_counts = _pattern_counts(engine_out)
    top_pats = pat_counts.most_common(3)

    # --- summary (1 абзац) ---
    parts = []
    parts.append(f"Протокол {protocol_id}: {len(animals)} животных, группы: {groups_str}.")
    if top_pats:
        names = ", ".join(f"{_short_name(code, cfg)} ({n})" for code, n in top_pats)
        parts.append(f"Топ-паттерны: {names}.")
        # топ-1 причина по топ-паттерну
        first_code = top_pats[0][0]
        causes = _causes_for(first_code, cfg, top_k=1)
        if causes:
            c0 = causes[0]
            parts.append(f"Ведущая причина для «{_short_name(first_code, cfg)}»: {c0.get('cause')} (n_protocols={c0.get('n_protocols')}, тема {c0.get('cause_theme') or '—'}).")
        # D-010: цитаты Latimer по conflict_group паттерна (13_clinical_rules)
        quotes = _clinical_quotes(first_code, cfg, top_k=1)
        if quotes:
            q0 = quotes[0]
            parts.append(f"Механизм (Latimer2011, p.{q0.get('page')}): {q0.get('quote')}")
    recs = _top_recs(cfg, n=1)
    if recs:
        parts.append(f"Рекомендация: {recs[0].get('text')}.")
    # прогноз (если есть у кого-то)
    prog_any = None
    for a in animals:
        for pr in a.get("prognosis", []) or []:
            prog_any = pr
            break
        if prog_any:
            break
    if prog_any:
        tf = prog_any.get("timeframe") or "—"
        cons = prog_any.get("consequences") or []
        parts.append(f"Прогноз: {prog_any.get('name')} — {tf}; последствия: {', '.join(cons) if cons else '—'}.")
    summary = " ".join(parts)

    # --- full_report (секции по топ-паттернам) ---
    blocks = []
    blocks.append(f"# Полный отчёт: протокол {protocol_id}")
    blocks.append(f"Животных: {len(animals)}. Группы: {groups_str}.")
    blocks.append("")
    for code, n in top_pats:
        short = _short_name(code, cfg)
        blocks.append(f"## {short} ({code}) — {n} жив.")
        causes = _causes_for(code, cfg, top_k=2)
        if causes:
            blocks.append("Почему:")
            for c in causes:
                theme = c.get("cause_theme") or "—"
                blocks.append(f"- {c.get('cause')} (тема: {theme}; n_protocols={c.get('n_protocols')})")
        else:
            blocks.append("Почему: нет данных в LB (D-010).")
        pr = _prognosis_for_pattern(code, cfg)
        if pr:
            tf = pr.get("timeframe") or "—"
            cons = pr.get("consequences") or []
            blocks.append(f"Прогноз: {tf}; последствия: {', '.join(cons) if cons else '—'}.")
        else:
            blocks.append("Прогноз: нет данных (D-010).")
        recs = _top_recs(cfg, n=3)
        if recs:
            blocks.append("Рекомендации:")
            for r in recs:
                blocks.append(f"- {r.get('text')}")
        blocks.append("")
    # no_ref честность (если в animals есть deviations с no_ref)
    no_ref_lines = []
    for a in animals:
        for d in a.get("deviations", []) or []:
            if isinstance(d, dict) and d.get("status") == "no_ref":
                no_ref_lines.append(f"- {a.get('animal_id')}: {d.get('analyte')} = {d.get('value')} — нет нормы")
    if no_ref_lines:
        blocks.append("## Отклонения без нормы (no_ref)")
        blocks.extend(no_ref_lines)
        blocks.append("")

    # преаналитика (quality_notes из M5, проброшено engine_out; D-010: только факт)
    qn_lines = []
    qn_by_code = {}
    for a in animals:
        for note in a.get("quality_notes", []) or []:
            if not isinstance(note, str) or not note:
                continue
            qn_lines.append(f"- {a.get('animal_id')}: {note}")
            qn_by_code[note] = qn_by_code.get(note, 0) + 1
    if qn_lines:
        blocks.append("## Преаналитика (M5 quality_notes)")
        blocks.extend(qn_lines)
        blocks.append("")
        top_qn = sorted(qn_by_code.items(), key=lambda x: -x[1])[:2]
        qn_str = ", ".join(f"{k} ({v})" for k, v in top_qn)
        summary = summary + f" Преаналитика: {qn_str}."
    full_report = "\n".join(blocks)
    return {"summary": summary, "full_report": full_report}