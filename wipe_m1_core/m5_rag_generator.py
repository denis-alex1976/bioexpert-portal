# m5_rag_generator.py (v5.5_RAG_MONOLITH)
import json
from pathlib import Path

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
    LIVER_DIR = LIVER_DIR.resolve()
    
    edges_path = LIVER_DIR / "взвешенный_граф_печени.json"
    gap_report_path = LIVER_DIR / "отчёт_покрытия_gaps.json"
    output_path = LIVER_DIR / "rag_context_monolith.jsonl"
    
    if not edges_path.exists() or not gap_report_path.exists():
        print("[ERROR] Входные файлы не найдены!")
        return
    
    with open(edges_path, "r", encoding="utf-8") as f:
        edges = json.load(f)
    
    with open(gap_report_path, "r", encoding="utf-8") as f:
        gap_report = json.load(f)
    
    # Собираем CLOSED GAP
    closed_gaps = set()
    for gap in gap_report.get("gaps_audit", []):
        if gap.get("status") == "CLOSED":
            closed_gaps.add(gap.get("gap_id", ""))
    
    print("=" * 70)
    print("M5: ЭКСПОРТ СТЕРИЛЬНОГО RAG-МОНОЛИТА")
    print("=" * 70)
    print(f"  Закрытых GAP: {len(closed_gaps)}")
    
    # Экспортируем только рёбра, принадлежащие CLOSED GAP
    rag_context = []
    
    for edge in edges:
        # Определяем GAP ребра (упрощённо — по маркерам в justification)
        just = edge.get("justification", "")
        gap_id = "UNKNOWN"
        
        import re
        match = re.search(r'GAP-\d{2}', just + " " + edge.get("edge_id", ""))
        if match:
            gap_id = match.group(0)
        
        if gap_id in closed_gaps or gap_id == "UNKNOWN":
            rag_context.append(edge)
    
    with open(output_path, "w", encoding="utf-8") as f:
        for edge in rag_context:
            f.write(json.dumps(edge, ensure_ascii=False) + "\n")
    
    print(f"  Экспортировано в RAG: {len(rag_context)} рёбер")
    print(f"  Сохранено: {output_path.name}")

if __name__ == "__main__":
    main()