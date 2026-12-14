# m5_aggregator.py (v5.2)
import json
import re
from pathlib import Path
from datetime import datetime

def clean_name(name):
    n = str(name).lower().strip()
    n = re.sub(r'[^\w\sа-яё0-9]', ' ', n, flags=re.IGNORECASE)
    return " ".join(n.split())

def calculate_quality_metrics(relevant_edges):
    """Рассчитывает метрики качества для GAP"""
    if not relevant_edges:
        return {
            "average_weight": 0.0,
            "high_confidence_ratio": 0.0,
            "predicate_diversity": 0,
            "connected_nodes_ratio": 0.0,
            "contradiction_count": 0
        }
    
    # Средний вес
    avg_weight = sum(e["weight"] for e in relevant_edges) / len(relevant_edges)
    
    # Доля высокоуверенных рёбер (вес >= 0.8)
    high_confidence = sum(1 for e in relevant_edges if e["weight"] >= 0.8)
    high_confidence_ratio = high_confidence / len(relevant_edges)
    
    # Разнообразие предикатов
    predicates = {e["relationship_type"] for e in relevant_edges}
    
    # Связность узлов
    nodes = {}
    for e in relevant_edges:
        nodes[e["source"]] = nodes.get(e["source"], 0) + 1
        nodes[e["target"]] = nodes.get(e["target"], 0) + 1
    connected_nodes = sum(1 for deg in nodes.values() if deg >= 2)
    connected_ratio = connected_nodes / len(nodes) if nodes else 0
    
    # Противоречия (A→B и B→A одновременно)
    edge_pairs = set()
    contradictions = 0
    for e in relevant_edges:
        pair = (e["source"], e["target"])
        reverse_pair = (e["target"], e["source"])
        if reverse_pair in edge_pairs:
            contradictions += 1
        edge_pairs.add(pair)
    
    return {
        "average_weight": round(avg_weight, 2),
        "high_confidence_ratio": round(high_confidence_ratio, 2),
        "predicate_diversity": len(predicates),
        "connected_nodes_ratio": round(connected_ratio, 2),
        "contradiction_count": contradictions
    }

def analyze_gaps_v5_2(edges_monolith_path, gaps_config_path, output_report_path):
    # 1. Загружаем взвешенный граф
    with open(edges_monolith_path, "r", encoding="utf-8") as f:
        graph_edges = json.load(f)
        
    # 2. Загружаем конфигурацию GAP
    with open(gaps_config_path, "r", encoding="utf-8") as f:
        gaps_config = json.load(f)

    # Жесткие пороги закрытия согласно архитектуре v5.1
    SEVERITY_THRESHOLDS = {
        "CRITICAL": 5,
        "HIGH": 3,
        "MEDIUM": 2
    }

    gap_report_details = []
    closed_gaps_count = 0
    total_gaps_count = 0

    print(f"⏳ Шаг 1/2: Анализ пересечений графа с онтологией разрывов...")
    
    for gap in gaps_config.get("gaps", []):
        if not gap.get("active", False):
            continue
            
        total_gaps_count += 1
        gap_id = gap["gap_id"]
        gap_name = gap["name_ru"]
        severity = gap.get("priority", "MEDIUM").upper()
        
        # Собираем все маркеры текущего GAP
        markers_ru = gap.get("markers", {}).get("ru", [])
        markers_en = gap.get("markers", {}).get("en", [])
        gap_markers = {clean_name(m) for m in markers_ru + markers_en if m}
        
        # Ищем рёбра графа, которые релевантны данному GAP
        relevant_edges = []
        for edge in graph_edges:
            src = clean_name(edge["source"])
            tgt = clean_name(edge["target"])
            
            # Ребро релевантно, если хотя бы один узел входит в маркерный пул GAP
            if src in gap_markers or tgt in gap_markers:
                relevant_edges.append(edge)
        
        # Считаем метрики
        edge_count = len(relevant_edges)
        required_edges = SEVERITY_THRESHOLDS.get(severity, 2)
        
        # Условие закрытия разрыва
        is_closed = edge_count >= required_edges
        if is_closed:
            closed_gaps_count += 1

        # Метрики качества
        quality_metrics = calculate_quality_metrics(relevant_edges)

        gap_report_details.append({
            "gap_id": gap_id,
            "name": gap_name,
            "severity": severity,
            "metrics": {
                "relevant_edges_found": edge_count,
                "required_edges_threshold": required_edges,
                "average_knowledge_weight": quality_metrics["average_weight"],
                "quality": quality_metrics
            },
            "status": "CLOSED" if is_closed else "OPEN",
            "top_supporting_edges": [
                {"source": e["source"], "target": e["target"], "type": e["relationship_type"], "weight": e["weight"]}
                for e in sorted(relevant_edges, key=lambda x: x.get("weight", 0), reverse=True)[:5]
            ]
        })

    # Сборка финального отчета М5
    m5_final_report = {
        "module": "M5",
        "version": "5.2",
        "timestamp": datetime.now().isoformat(),
        "summary": {
            "total_gaps_analyzed": total_gaps_count,
            "closed_gaps": closed_gaps_count,
            "open_gaps_remaining": total_gaps_count - closed_gaps_count,
            "global_coverage_ratio": f"{round((closed_gaps_count / total_gaps_count) * 100, 1)}%" if total_gaps_count > 0 else "0.0%"
        },
        "gaps_audit": gap_report_details
    }

    with open(output_report_path, "w", encoding="utf-8") as f_out:
        json.dump(m5_final_report, f_out, ensure_ascii=False, indent=2)

    print(f"\n────────────────────────────────────────────────────")
    print(f"📊 ОБНОВЛЕННЫЙ ОТЧЕТ ПОКРЫТИЯ GAP v5.2:")
    print(f"  🔹 ВСЕГО ИНФОРМАЦИОННЫХ РАЗРЫВОВ ПРОВЕРЕНО: {total_gaps_count}")
    print(f"  ✅ ИЗ НИХ УСПЕШНО ЗАКРЫТО (CLOSED): {closed_gaps_count}")
    print(f"  ⚠️ ОСТАЕТСЯ ОТКРЫТЫМИ: {total_gaps_count - closed_gaps_count}")
    print(f"  📈 ИТОГОВЫЙ КОЭФФИЦИЕНТ ПОКРЫТИЯ: {m5_final_report['summary']['global_coverage_ratio']}")
    print(f"────────────────────────────────────────────────────")
    
    # Детальный вывод с метриками качества
    print(f"\n📋 ДЕТАЛИЗАЦИЯ ПО GAP:")
    for gap_detail in gap_report_details:
        status_icon = "✅" if gap_detail["status"] == "CLOSED" else "❌"
        m = gap_detail["metrics"]
        q = m["quality"]
        print(f"  {status_icon} {gap_detail['gap_id']}: {gap_detail['name']}")
        print(f"     Рёбер: {m['relevant_edges_found']}/{m['required_edges_threshold']} | Ср. вес: {m['average_knowledge_weight']}")
        print(f"     Качество: Высокоуверенных {q['high_confidence_ratio']*100:.0f}% | Предикатов: {q['predicate_diversity']} | Связность: {q['connected_nodes_ratio']*100:.0f}% | Противоречий: {q['contradiction_count']}")
    
    return m5_final_report

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    
    edges_path = BASE_DIR / "../../LIVER/взвешенный_граф_печени.json"
    gaps_path = BASE_DIR / "gaps_config.json"
    output_path = BASE_DIR / "../../LIVER/отчёт_покрытия_gaps.json"
    
    print("⏳ M5: Агрегация и принятие решений (v5.2)")
    print("=" * 60)
    
    analyze_gaps_v5_2(edges_path, gaps_path, output_path)

if __name__ == "__main__":
    main()