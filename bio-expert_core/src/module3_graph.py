# -*- coding: utf-8 -*-
"""
module3_graph.py — Модуль 3: граф патогенеза + propagation.

Логика HIGH_RISK восстановлена как ФАКТ из v1.7.0:
  test_rule_engine_v8.py, строки 97–106 (P2), 1 шаг, без BFS, без is_high_risk.
  D-038: HIGH_RISK = все исходящие edges от CONFIRMED, кроме уже CONFIRMED.
  D-040: вычитание HIGH_RISK из SUSPECTED делает engine.py (стр. 115).
  propagation_rules.json — DEPRECATED, не используется.

Функции:
  load_graph(cfg) -> dict
  load_propagation_rules(cfg) -> []  # deprecated, WARN
  activate_high_risk(cfg, animal_results, graph) -> list[dict]
  propagate(cfg, animal_results, graph, max_depth=1) -> list[dict]
  get_risk_report(cfg, animal_results, graph=None) -> dict
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import load_config, resolve_path, load_json, log


# ---------- Загрузка ----------
def load_graph(cfg):
    path = resolve_path(cfg, "pathogenesis_graph")
    graph = load_json(path)
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    log(f"pathogenesis_graph: nodes={len(nodes)} edges={len(edges)}", "DEBUG")
    return {"nodes": nodes, "edges": edges}


def load_propagation_rules(cfg):
    """DEPRECATED (D-038). Файл propagation_rules.json больше не читается.
    Оставлено для обратной совместимости вызовов; возвращает []."""
    log("propagation_rules.json DEPRECATED (D-038) — не используется", "WARN")
    return []


# ---------- Вспомогательное ----------
def _status_by_pattern(animal_results):
    return {r["pattern_code"]: r.get("status") for r in animal_results}


def _edges_out(edges):
    out = {}
    for e in edges:
        out.setdefault(e.get("source"), []).append(e.get("target"))
    return out


# ---------- Высокий риск (P2, test_rule_engine_v8.py:97–106) ----------
def activate_high_risk(cfg, animal_results, graph):
    """D-038: для каждого CONFIRMED-кода — все исходящие targets по edges
    (любая relation), кроме тех, что уже CONFIRMED у этого животного.
    1 шаг, без BFS. is_high_risk в узлах не используется."""
    if not animal_results:
        return []

    status_map = _status_by_pattern(animal_results)
    confirmed = {code for code, st in status_map.items() if st == "CONFIRMED"}
    edges_out = _edges_out(graph.get("edges", []))

    activated = {}
    for code in sorted(confirmed):
        for tgt in edges_out.get(code, []):
            if tgt in confirmed:
                continue
            entry = activated.setdefault(tgt, {"risk_id": tgt, "triggered_by": set()})
            entry["triggered_by"].add(code)

    result = []
    for v in activated.values():
        v["triggered_by"] = sorted(v["triggered_by"])
        result.append(v)
    return result


# ---------- Распространение (1 шаг, D-038) ----------
def propagate(cfg, animal_results, graph, max_depth=1):
    """1 шаг по умолчанию (как в v1.7.0). max_depth можно поднять явно,
    но по умолчанию — 1."""
    if not animal_results:
        return []
    codes = [r["pattern_code"] for r in animal_results if r.get("status") in ("CONFIRMED", "SUSPECTED")]
    if not codes:
        return []
    edges = graph.get("edges", [])
    chains = []
    visited = set(codes)
    frontier = list(codes)
    depth = 0
    while frontier and depth < max_depth:
        nxt = []
        for src in frontier:
            for e in edges:
                if e.get("source") != src:
                    continue
                tgt = e.get("target")
                chains.append({
                    "source": src,
                    "target": tgt,
                    "relation": e.get("relation", "UNKNOWN"),
                    "depth": depth + 1,
                })
                if tgt not in visited:
                    visited.add(tgt)
                    nxt.append(tgt)
        frontier = nxt
        depth += 1
    return chains


# ---------- Отчет ----------
def get_risk_report(cfg, animal_results, graph=None):
    if graph is None:
        graph = load_graph(cfg)
    confirmed = [r["pattern_code"] for r in animal_results if r.get("status") == "CONFIRMED"]
    high_risk = activate_high_risk(cfg, animal_results, graph)
    chains = propagate(cfg, animal_results, graph, max_depth=1)
    return {"high_risk": high_risk, "chains": chains, "confirmed": confirmed}


# ---------- CLI ----------
if __name__ == "__main__":
    cfg = load_config()
    graph = load_graph(cfg)
    fake = [
        {"pattern_code": "OSTEODYSTROPHY_ACIDOSIS_CLINICAL", "status": "CONFIRMED"},
        {"pattern_code": "KETOSIS", "status": "SUSPECTED"},
    ]
    report = get_risk_report(cfg, fake, graph)
    print("=" * 60)
    print("HIGH_RISK:", report["high_risk"])
    print("CHAINS:")
    for c in report["chains"]:
        print(f"  {c['source']} -[{c['relation']}]-> {c['target']} (d={c['depth']})")