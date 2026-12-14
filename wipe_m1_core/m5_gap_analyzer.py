# m5_gap_analyzer.py (v6.0_SELF_LEARNING)
import json
import re
from pathlib import Path
from datetime import datetime

# v6.0: Интеграция FilterManager
from filter_manager import get_filter_manager

# Стоп-лист: широкие хабы
STOP_LIST_BROAD_HUBS = {
    "печень", "liver", "корова", "крс", "cattle", "bovine",
    "организм", "организм", "метаболизм", "metabolism",
    "кровь", "blood", "плазма", "plasma"
}


def clean_name(name):
    n = str(name).lower().strip()
    n = re.sub(r'[^\w\sа-яё0-9]', ' ', n, flags=re.IGNORECASE)
    return " ".join(n.split())


def is_broad_hub(name):
    return clean_name(name) in STOP_LIST_BROAD_HUBS


def analyze_gaps_v6_0(edges_monolith_path, gaps_config_path, output_report_path):
    # v6.0: Инициализация FilterManager
    fm = get_filter_manager()
    
    with open(edges_monolith_path, "r", encoding="utf-8") as f:
        graph_edges = json.load(f)
        
    with open(gaps_config_path, "r", encoding="utf-8") as f:
        gaps_config = json.load(f)

    SEVERITY_THRESHOLDS = {
        "CRITICAL": 5,
        "HIGH": 3,
        "MEDIUM": 2
    }
    
    MIN_AVG_WEIGHT_TO_CLOSE = 0.45

    gap_report_details = []
    closed_gaps_count = 0
    total_gaps_count = 0
    unmatched_edges_count = 0

    # v6.0: Собираем все маркеры GAP для проверки unmatched
    all_gap_markers = set()
    for gap in gaps_config.get("gaps", []):
        if gap.get("active", False):
            markers = gap.get("markers", {})
            all_gap_markers.update({clean_name(m) for m in markers.get("ru", []) + markers.get("en", []) if m})

    print(f"Шаг 1/2: Анализ пересечений графа с онтологией разрывов...")
    
    for gap in gaps_config.get("gaps", []):
        if not gap.get("active", False):
            continue
            
        total_gaps_count += 1
        gap_id = gap["gap_id"]
        gap_name = gap["name_ru"]
        severity = gap.get("priority", "MEDIUM").upper()
        
        markers_ru = gap.get("markers", {}).get("ru", [])
        markers_en = gap.get("markers", {}).get("en", [])
        gap_markers = {clean_name(m) for m in markers_ru + markers_en if m}
        
        relevant_edges = []
        filtered_broad_count = 0
        
        for edge in graph_edges:
            src = clean_name(edge["source"])
            tgt = clean_name(edge["target"])
            
            if is_broad_hub(src) and is_broad_hub(tgt):
                continue
            
            if src in gap_markers and is_broad_hub(src):
                continue
            if tgt in gap_markers and is_broad_hub(tgt):
                continue
            
            if src in gap_markers or tgt in gap_markers:
                relevant_edges.append(edge)
        
        edge_count = len(relevant_edges)
        required_edges = SEVERITY_THRESHOLDS.get(severity, 2)
        
        accumulated_weight = sum(e.get("weight", 0.5) for e in relevant_edges)
        avg_gap_weight = round(accumulated_weight / edge_count, 2) if edge_count > 0 else 0.0
        
        is_closed = (edge_count >= required_edges) and (avg_gap_weight >= MIN_AVG_WEIGHT_TO_CLOSE)
        
        if is_closed:
            closed_gaps_count += 1

        gap_report_details.append({
            "gap_id": gap_id,
            "name": gap_name,
            "severity": severity,
            "metrics": {
                "relevant_edges_found": edge_count,
                "required_edges_threshold": required_edges,
                "average_knowledge_weight": avg_gap_weight,
                "weight_gate_threshold": MIN_AVG_WEIGHT_TO_CLOSE,
                "weight_gate_passed": avg_gap_weight >= MIN_AVG_WEIGHT_TO_CLOSE,
                "broad_hubs_filtered": filtered_broad_count
            },
            "status": "CLOSED" if is_closed else "OPEN",
            "top_supporting_edges": [
                {"source": e["source"], "target": e["target"], "type": e["relationship_type"], "weight": e["weight"]}
                for e in sorted(relevant_edges, key=lambda x: x.get("weight", 0), reverse=True)[:5]
            ]
        })

    # v6.0: Поиск unmatched рёбер (не совпали ни с одним GAP)
    for edge in graph_edges:
        src = clean_name(edge["source"])
        tgt = clean_name(edge["target"])
        
        if src not in all_gap_markers and tgt not in all_gap_markers:
            if not is_broad_hub(src) and not is_broad_hub(tgt):
                fm.log_rejection("M5", (src, tgt), "unmatched")
                unmatched_edges_count += 1

    # v6.0: Сохранение обученной базы
    fm.save()

    m5_final_report = {
        "module": "M5",
        "version": "6.0_SELF_LEARNING",
        "timestamp": datetime.now().isoformat(),
        "summary": {
            "total_gaps_analyzed": total_gaps_count,
            "closed_gaps": closed_gaps_count,
            "open_gaps_remaining": total_gaps_count - closed_gaps_count,
            "global_coverage_ratio": f"{round((closed_gaps_count / total_gaps_count) * 100, 1)}%" if total_gaps_count > 0 else "0.0%",
            "unmatched_edges_learned": unmatched_edges_count
        },
        "gaps_audit": gap_report_details
    }

    with open(output_report_path, "w", encoding="utf-8") as f_out:
        json.dump(m5_final_report, f_out, ensure_ascii=False, indent=2)

    print(f"\n{'─' * 60}")
    print(f"ОТЧЁТ ПОКРЫТИЯ GAP v6.0 (стоп-лист + весовой зажим + самообучение)")
    print(f"{'─' * 60}")
    print(f"  ВСЕГО GAP: {total_gaps_count}")
    print(f"  ЗАКРЫТО: {closed_gaps_count}")
    print(f"  ОТКРЫТО: {total_gaps_count - closed_gaps_count}")
    print(f"  ПОКРЫТИЕ: {m5_final_report['summary']['global_coverage_ratio']}")
    print(f"  UNMATCHED ОБУЧЕНО: {unmatched_edges_count}")
    print(f"{'─' * 60}")
    
    print(f"\nДЕТАЛИЗАЦИЯ:")
    for gap_detail in gap_report_details:
        status_icon = "CLOSED" if gap_detail["status"] == "CLOSED" else "OPEN"
        m = gap_detail["metrics"]
        print(f"  [{status_icon}] {gap_detail['gap_id']}: {gap_detail['name']}")
        print(f"     Рёбер: {m['relevant_edges_found']}/{m['required_edges_threshold']} | Вес: {m['average_knowledge_weight']} | Gate: {m['weight_gate_passed']}")
    
    return m5_final_report


def main():
    BASE_DIR = Path(__file__).parent.resolve()
    
    edges_path = BASE_DIR / "../../LIVER/взвешенный_граф_печени.json"
    gaps_path = BASE_DIR / "gaps_config.json"
    output_path = BASE_DIR / "../../LIVER/отчёт_покрытия_gaps.json"
    
    print("M5: Агрегация и принятие решений (v6.0_SELF_LEARNING)")
    print("=" * 60)
    
    analyze_gaps_v6_0(edges_path, gaps_path, output_path)


if __name__ == "__main__":
    main()