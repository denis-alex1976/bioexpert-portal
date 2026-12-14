# m4_weight_calculator.py (v6.2_ONTOLOGY_GATE)
import json
import math
import os
import re
from pathlib import Path
from collections import defaultdict

# v6.1: Интеграция FilterManager + детальные rejection_reason
# v6.2: Онтологический затвор — is_known_entity() перед расчётом весов
from filter_manager import get_filter_manager

MIN_WEIGHT_THRESHOLD = 0.3

PREDICATE_WEIGHTS = {
    "synthesizes": 0.95,
    "produces": 0.85,
    "activates": 0.80,
    "inhibits": 0.80,
    "transports": 0.75,
    "substrate_for": 0.70,
    "marker_of": 0.65,
    "causes": 0.65,
    "part_of": 0.50
}

ORIGIN_MODIFIERS = {
    "M1_EXTRACTED": 1.0,
    "M3_CALIBRATION": 0.9,
    "M3_DETERMINISTIC_COMPLEX": 0.9,
    "M3_DETERMINISTIC_INVERTED": 0.85,
    "M3_LLM_EVIDENCE_PROVED": 0.80,
    "M3_AI_REFINED": 0.75,
    "M3_AI_RESTORED": 0.70
}

FILTERED_PREDICATES = {"contains", "regulates"}


def clean_name(name):
    n = str(name).lower().strip()
    n = re.sub(r'[^\w\sа-яё0-9]', ' ', n, flags=re.IGNORECASE)
    return " ".join(n.split())


def filter_symmetric_contradictions(raw_edges):
    edge_map = {}
    for edge in raw_edges:
        src = clean_name(edge.get("source", ""))
        tgt = clean_name(edge.get("target", ""))
        pred = str(edge.get("relationship_type", "")).lower().strip()
        pair_key = tuple(sorted([src, tgt])) + (pred,)
        if pair_key not in edge_map:
            edge_map[pair_key] = []
        edge_map[pair_key].append(edge)
    
    cleaned = []
    rejected = []
    for pair_key, edges in edge_map.items():
        if len(edges) == 1:
            cleaned.append(edges[0])
        else:
            sorted_edges = sorted(edges, key=lambda x: (
                ORIGIN_MODIFIERS.get(x.get("origin", ""), 0.5),
                x.get("source", "")
            ), reverse=True)
            survived = sorted_edges[0]
            cleaned.append(survived)
            for killed in sorted_edges[1:]:
                killed["rejection_reason"] = (
                    f"SYMMETRIC_CONTRADICTION: Уничтожено встречное ребро для "
                    f"[{survived['source']} -> {survived['target']}]"
                )
                rejected.append(killed)
    return cleaned, rejected


def load_m2_hub_counts(liver_dir, base_dir):
    counts = {}
    
    packets_path = liver_dir / "пакеты_сущностей_печень.jsonl"
    if packets_path.exists():
        with open(packets_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    hub = json.loads(line)
                    name = hub.get("entity_subject", "").lower().strip()
                    if name:
                        counts[name] = len(hub.get("meta_calibration", {}).get("evidence_pool", []))
    
    calib_path = base_dir / "pipeline_calibration_standard.json"
    if calib_path.exists():
        with open(calib_path, "r", encoding="utf-8") as f:
            calib = json.load(f)
        for mf in calib.get("M2_STAGE_INPUT", {}).get("microfiles", []):
            name = mf.get("entity_subject", "").lower().strip()
            if name and name not in counts:
                counts[name] = mf.get("evidence_count", 2)
    
    return counts


def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
    LIVER_DIR = LIVER_DIR.resolve()
    
    fm = get_filter_manager()
    
    input_edges_path = LIVER_DIR / "рёбра_графа_печени_sterile.jsonl"
    output_graph_path = LIVER_DIR / "взвешенный_граф_печени.json"
    output_audit_path = BASE_DIR / "аудит_m4.json"
    
    if not input_edges_path.exists():
        print(f"[ERROR] Входной файл не найден: {input_edges_path.name}")
        return
    
    m2_hub_counts = load_m2_hub_counts(LIVER_DIR, BASE_DIR)
    
    print("Шаг 1/4: Загрузка рёбер...")
    raw_edges = []
    with open(input_edges_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                raw_edges.append(json.loads(line))
    print(f"  Загружено: {len(raw_edges)}")
    
    print("Шаг 2/4: Фильтрация симметричных противоречий...")
    cleaned_edges, symmetric_rejections = filter_symmetric_contradictions(raw_edges)
    print(f"  После фильтрации: {len(cleaned_edges)}")
    print(f"  Отфильтровано: {len(symmetric_rejections)}")
    
    print("Шаг 3/4: Расчёт весов...")
    scored_edges = []
    rejected_log = list(symmetric_rejections)
    weak_edge_count = 0
    ontology_gate_count = 0
    
    for edge in cleaned_edges:
        src = edge.get("source", "").lower().strip()
        tgt = edge.get("target", "").lower().strip()
        pred = str(edge.get("relationship_type", "")).lower().strip()
        origin = edge.get("origin", "M1_EXTRACTED")
        
        if clean_name(src) == clean_name(tgt):
            edge["rejection_reason"] = f"SELF_LOOP: {src} -> {tgt}"
            rejected_log.append(edge)
            continue
        
        if pred in FILTERED_PREDICATES:
            edge["rejection_reason"] = f"FILTERED_PREDICATE: {pred}"
            rejected_log.append(edge)
            continue
        
        # v6.2: Онтологический затвор — обе вершины должны быть в онтологии
        if not fm.is_known_entity(src) or not fm.is_known_entity(tgt):
            edge["rejection_reason"] = f"ONTOLOGY_GATE: Неизвестная вершина [{src} -> {tgt}]"
            rejected_log.append(edge)
            ontology_gate_count += 1
            continue
        
        if fm.check_weak_edge(src, tgt, pred):
            edge["rejection_reason"] = f"LEARNED_WEAK_EDGE: {src} -> {tgt} ({pred})"
            rejected_log.append(edge)
            continue
        
        p_w = PREDICATE_WEIGHTS.get(pred, 0.50)
        o_m = ORIGIN_MODIFIERS.get(origin, 0.50)
        
        t_pool = edge.get("traceability_pool", [edge])
        evidence_count = len(t_pool)
        evidence_bonus = 1.0 + 0.05 * min(math.log(max(evidence_count, 1)), 5.0)
        
        calculated_weight = p_w * o_m * evidence_bonus
        
        src_density = m2_hub_counts.get(src, 3)
        tgt_density = m2_hub_counts.get(tgt, 3)
        if src_density == 1 or tgt_density == 1:
            calculated_weight *= 0.80
        elif src_density == 2 or tgt_density == 2:
            calculated_weight *= 0.90
        
        edge["calculated_raw_weight"] = calculated_weight
        scored_edges.append(edge)
    
    if not scored_edges:
        print("[WARN] Нет рёбер для взвешивания.")
        return
    
    max_weight = max(e["calculated_raw_weight"] for e in scored_edges)
    
    accepted_edges = []
    weight_distribution = defaultdict(int)
    node_degrees = defaultdict(int)
    in_degrees = defaultdict(int)
    out_degrees = defaultdict(int)
    unique_nodes = set()
    
    for edge in scored_edges:
        raw_w = edge["calculated_raw_weight"]
        final_w = round(raw_w / max_weight, 2) if max_weight > 1.0 else round(raw_w, 2)
        del edge["calculated_raw_weight"]
        edge["weight"] = final_w
        
        src = clean_name(edge["source"])
        tgt = clean_name(edge["target"])
        pred = str(edge.get("relationship_type", "")).lower().strip()
        
        if final_w < MIN_WEIGHT_THRESHOLD:
            edge["rejection_reason"] = f"REJECT_W5: Вес {final_w} ниже порога {MIN_WEIGHT_THRESHOLD} [{src} -> {tgt}]"
            rejected_log.append(edge)
            fm.log_rejection("M4", (src, tgt, pred), "weak_edge")
            weak_edge_count += 1
            continue
        
        accepted_edges.append(edge)
        
        if 0.9 <= final_w <= 1.0:
            weight_distribution["0.9-1.0 (W1)"] += 1
        elif 0.7 <= final_w < 0.9:
            weight_distribution["0.7-0.9 (W2)"] += 1
        elif 0.5 <= final_w < 0.7:
            weight_distribution["0.5-0.7 (W3)"] += 1
        elif 0.3 <= final_w < 0.5:
            weight_distribution["0.3-0.5 (W4)"] += 1
        
        node_degrees[src] += 1
        node_degrees[tgt] += 1
        out_degrees[src] += 1
        in_degrees[tgt] += 1
        unique_nodes.update([src, tgt])
    
    top_hubs = sorted(node_degrees.items(), key=lambda x: x[1], reverse=True)[:10]
    top_edges = sorted(accepted_edges, key=lambda x: x["weight"], reverse=True)[:10]
    
    v_count = len(unique_nodes)
    e_count = len(accepted_edges)
    graph_density = round(e_count / v_count, 2) if v_count else 0
    
    fm.save()
    
    print("Шаг 4/4: Экспорт...")
    with open(output_graph_path, "w", encoding="utf-8") as f_out:
        json.dump(accepted_edges, f_out, ensure_ascii=False, indent=2)
    
    audit_report = {
        "summary": {
            "total_input_edges": len(raw_edges),
            "total_accepted_edges": e_count,
            "total_rejected_edges": len(rejected_log),
            "symmetric_contradictions_filtered": len(symmetric_rejections),
            "rejected_low_weight_edges": weak_edge_count,
            "rejected_ontology_gate": ontology_gate_count,
            "unique_nodes_count": v_count,
            "graph_density_ratio": graph_density
        },
        "weight_distribution": dict(weight_distribution),
        "top_10_highest_weighted_edges": [
            {"source": e["source"], "target": e["target"], "type": e["relationship_type"], "weight": e["weight"]}
            for e in top_edges
        ],
        "top_10_topology_hubs": [
            {"node_name": name, "total_connections": deg} for name, deg in top_hubs
        ],
        "rejected_edges_details": rejected_log[:50]
    }
    
    with open(output_audit_path, "w", encoding="utf-8") as f_aud:
        json.dump(audit_report, f_aud, ensure_ascii=False, indent=2)
    
    print(f"\n{'─' * 60}")
    print(f"МАТЕМАТИЧЕСКИЙ ОТК М4 v6.2_ONTOLOGY_GATE")
    print(f"{'─' * 60}")
    print(f"  ПРИНЯТО: {e_count}")
    print(f"  ОТСЕЯНО: {len(rejected_log)}")
    print(f"  Онтологическим затвором: {ontology_gate_count}")
    print(f"  Слабых рёбер обучено: {weak_edge_count}")
    print(f"  ПЛОТНОСТЬ: {graph_density}")
    print(f"{'─' * 60}")


if __name__ == "__main__":
    main()
