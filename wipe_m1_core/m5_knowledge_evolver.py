# m5_knowledge_evolver.py (v5.5_ACTIVE_LEARNING)
import json
from pathlib import Path
from datetime import datetime

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
    LIVER_DIR = LIVER_DIR.resolve()
    
    gap_report_path = LIVER_DIR / "отчёт_покрытия_gaps.json"
    
    if not gap_report_path.exists():
        print("[ERROR] Отчёт GAP не найден!")
        return
    
    with open(gap_report_path, "r", encoding="utf-8") as f:
        report = json.load(f)
    
    # Находим OPEN GAP
    open_gaps = [g for g in report.get("gaps_audit", []) if g.get("status") == "OPEN"]
    
    print("=" * 70)
    print("САМООБУЧЕНИЕ М5: ГЕНЕРАТОР ТЗ НА ДОГРУЗКУ PDF")
    print("=" * 70)
    
    if not open_gaps:
        print("[INFO] Все GAP закрыты. Догрузка не требуется.")
        return
    
    print(f"\n[НАЙДЕНО] Открытых GAP: {len(open_gaps)}")
    
    # Генерируем ТЗ для каждого OPEN GAP
    tasks = []
    
    for gap in open_gaps:
        gap_id = gap.get("gap_id", "")
        gap_name = gap.get("name", "")
        severity = gap.get("severity", "MEDIUM")
        metrics = gap.get("metrics", {})
        
        current = metrics.get("relevant_edges_found", 0)
        required = metrics.get("required_edges_threshold", 2)
        deficit = required - current
        
        task = {
            "gap_id": gap_id,
            "gap_name": gap_name,
            "severity": severity,
            "deficit_edges": deficit if deficit > 0 else 0,
            "recommended_search_tags_ru": [
                f"{gap_name} КРС",
                f"метаболизм {gap_name.lower()} печень коровы",
                f"биохимия {gap_name.lower()} жвачных"
            ],
            "recommended_search_tags_en": [
                f"{gap_name} cattle",
                f"bovine liver {gap_name.lower()}",
                f"ruminant {gap_name.lower()} metabolism"
            ],
            "recommended_sources": [
                "PubMed", "Scopus", "eLibrary", "Google Scholar"
            ],
            "priority": "CRITICAL" if severity == "CRITICAL" else "HIGH"
        }
        
        tasks.append(task)
        
        print(f"\n  [{severity}] {gap_id}: {gap_name}")
        print(f"     Дефицит рёбер: {deficit}")
        print(f"     Поисковые теги RU: {', '.join(task['recommended_search_tags_ru'])}")
        print(f"     Поисковые теги EN: {', '.join(task['recommended_search_tags_en'])}")
    
    # Сохраняем ТЗ
    output_path = BASE_DIR / "m5_active_learning_tasks.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({
            "module": "M5",
            "type": "ACTIVE_LEARNING_TASKS",
            "timestamp": datetime.now().isoformat(),
            "open_gaps_count": len(open_gaps),
            "tasks": tasks
        }, f, ensure_ascii=False, indent=2)
    
    print(f"\n[INFO] ТЗ сохранено: {output_path.name}")

if __name__ == "__main__":
    main()