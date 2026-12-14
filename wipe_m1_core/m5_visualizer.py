# m5_visualizer.py (v1.1)
import json
from pathlib import Path
from datetime import datetime

def load_gap_report(report_path):
    with open(report_path, "r", encoding="utf-8") as f:
        return json.load(f)

def print_quality_matrix(report):
    """Выводит матрицу качества GAP в виде ASCII-таблицы"""
    
    gaps = report["gaps_audit"]
    
    print("\n" + "=" * 100)
    print("📊 МАТРИЦА КАЧЕСТВА GAP-ПОКРЫТИЯ")
    print("=" * 100)
    
    # Заголовок таблицы
    header = f"{'GAP':<8} {'Название':<40} {'Рёбра':<8} {'Вес':<6} {'Уверен.':<8} {'Предик.':<8} {'Связн.':<7} {'Прот.':<6} {'Статус':<8}"
    print(header)
    print("-" * 100)
    
    # Сортировка по качеству (композитный индекс)
    def quality_score(gap):
        q = gap["metrics"]["quality"]
        m = gap["metrics"]
        score = (
            0.4 * q["average_weight"] +
            0.3 * q["high_confidence_ratio"] +
            0.2 * q["connected_nodes_ratio"] +
            0.1 * min(q["predicate_diversity"] / 10, 1.0) -
            0.05 * min(q["contradiction_count"] / 10, 1.0)
        )
        return score
    
    sorted_gaps = sorted(gaps, key=quality_score, reverse=True)
    
    for gap in sorted_gaps:
        gap_id = gap["gap_id"]
        name = gap["name"][:38]
        m = gap["metrics"]
        q = m["quality"]
        
        # Цветовые индикаторы
        weight_indicator = "🟢" if m["average_knowledge_weight"] >= 0.75 else ("🟡" if m["average_knowledge_weight"] >= 0.6 else "🔴")
        confidence_indicator = "🟢" if q["high_confidence_ratio"] >= 0.5 else ("🟡" if q["high_confidence_ratio"] >= 0.3 else "🔴")
        connectivity_indicator = "🟢" if q["connected_nodes_ratio"] >= 0.5 else ("🟡" if q["connected_nodes_ratio"] >= 0.3 else "🔴")
        
        status = gap["status"]
        status_icon = "✅" if status == "CLOSED" else "❌"
        
        line = f"{gap_id:<8} {name:<40} {m['relevant_edges_found']:<8} {weight_indicator}{m['average_knowledge_weight']:<5} {confidence_indicator}{q['high_confidence_ratio']*100:>5.0f}% {q['predicate_diversity']:<8} {connectivity_indicator}{q['connected_nodes_ratio']*100:>4.0f}% {q['contradiction_count']:<6} {status_icon} {status}"
        print(line)
    
    print("-" * 100)
    
    # Сводка
    total_gaps = len(gaps)
    closed_gaps = sum(1 for g in gaps if g["status"] == "CLOSED")
    avg_weight = sum(g["metrics"]["average_knowledge_weight"] for g in gaps) / total_gaps
    avg_confidence = sum(g["metrics"]["quality"]["high_confidence_ratio"] for g in gaps) / total_gaps
    avg_connectivity = sum(g["metrics"]["quality"]["connected_nodes_ratio"] for g in gaps) / total_gaps
    total_contradictions = sum(g["metrics"]["quality"]["contradiction_count"] for g in gaps)
    
    print(f"\n📈 СВОДКА:")
    print(f"   Закрыто: {closed_gaps}/{total_gaps} ({closed_gaps/total_gaps*100:.0f}%)")
    print(f"   Средний вес: {avg_weight:.2f}")
    print(f"   Средняя уверенность: {avg_confidence*100:.0f}%")
    print(f"   Средняя связность: {avg_connectivity*100:.0f}%")
    print(f"   Всего противоречий: {total_contradictions}")

def print_gap_radar(report):
    """Выводит радар качества по категориям GAP"""
    
    gaps = report["gaps_audit"]
    
    print("\n" + "=" * 100)
    print("🎯 РАДАР КАЧЕСТВА ПО КАТЕГОРИЯМ")
    print("=" * 100)
    
    # Группировка по приоритету
    priorities = {}
    for gap in gaps:
        severity = gap["severity"]
        if severity not in priorities:
            priorities[severity] = []
        priorities[severity].append(gap)
    
    for priority in ["CRITICAL", "HIGH", "MEDIUM"]:
        if priority not in priorities:
            continue
        
        priority_gaps = priorities[priority]
        avg_weight = sum(g["metrics"]["average_knowledge_weight"] for g in priority_gaps) / len(priority_gaps)
        avg_confidence = sum(g["metrics"]["quality"]["high_confidence_ratio"] for g in priority_gaps) / len(priority_gaps)
        avg_connectivity = sum(g["metrics"]["quality"]["connected_nodes_ratio"] for g in priority_gaps) / len(priority_gaps)
        avg_edges = sum(g["metrics"]["relevant_edges_found"] for g in priority_gaps) / len(priority_gaps)
        avg_contradictions = sum(g["metrics"]["quality"]["contradiction_count"] for g in priority_gaps) / len(priority_gaps)
        
        print(f"\n{priority}:")
        print(f"   Среднее рёбер: {avg_edges:.0f}")
        print(f"   Средний вес: {avg_weight:.2f}")
        print(f"   Уверенность: {avg_confidence*100:.0f}%")
        print(f"   Связность: {avg_connectivity*100:.0f}%")
        print(f"   Противоречий на GAP: {avg_contradictions:.1f}")

def generate_recommendations(report):
    """Генерирует рекомендации по PDF для закрытия/улучшения GAP"""
    
    gaps = report["gaps_audit"]
    
    print("\n" + "=" * 100)
    print("📚 РЕКОМЕНДАЦИИ ПО ДОЗАГРУЗКЕ PDF")
    print("=" * 100)
    
    # 1. Открытые GAP (0-1 ребро)
    open_gaps = [g for g in gaps if g["status"] == "OPEN"]
    if open_gaps:
        print("\n🔴 ПРИОРИТЕТ 1: ЗАКРЫТИЕ ОТКРЫТЫХ GAP")
        print("-" * 80)
        for gap in open_gaps:
            gap_id = gap["gap_id"]
            name = gap["name"]
            edges = gap["metrics"]["relevant_edges_found"]
            
            print(f"\n  {gap_id}: {name} (рёбер: {edges})")
            
            # Специфические рекомендации
            if gap_id == "GAP-16":
                print("  📄 Искать PDF по темам:")
                print("     - Регенерация печени (HGF, TGF-α, EGF)")
                print("     - Стволовые клетки печени (овальные клетки)")
                print("     - Патологическая регенерация при гепатозах КРС")
                print("  🔍 Поисковые запросы:")
                print("     PubMed: \"liver regeneration\" AND \"cattle\"")
                print("     eLibrary: \"регенерация печени\" AND \"КРС\"")
            elif gap_id == "GAP-20":
                print("  📄 Искать PDF по темам:")
                print("     - Глутатионовая конъюгация (GST, GSH)")
                print("     - Глюкуронизация (UGT, UDP-глюкуроновая кислота)")
                print("     - Сульфатация (SULT, PAPS)")
                print("     - Детоксикация микотоксинов (Т-2, зеараленон)")
                print("  🔍 Поисковые запросы:")
                print("     PubMed: \"phase II metabolism\" AND \"bovine liver\"")
                print("     PubMed: \"glutathione S-transferase\" AND \"cattle\"")
    
    # 2. Закрытые GAP с низким качеством
    low_quality_gaps = []
    for gap in gaps:
        if gap["status"] == "CLOSED":
            q = gap["metrics"]["quality"]
            # Низкое качество: уверенность < 30% или связность < 20%
            if q["high_confidence_ratio"] < 0.3 or q["connected_nodes_ratio"] < 0.2:
                low_quality_gaps.append(gap)
    
    if low_quality_gaps:
        print(f"\n🟡 ПРИОРИТЕТ 2: УЛУЧШЕНИЕ КАЧЕСТВА ЗАКРЫТЫХ GAP")
        print("-" * 80)
        for gap in low_quality_gaps:
            gap_id = gap["gap_id"]
            name = gap["name"]
            q = gap["metrics"]["quality"]
            
            issues = []
            if q["high_confidence_ratio"] < 0.3:
                issues.append(f"низкая уверенность ({q['high_confidence_ratio']*100:.0f}%)")
            if q["connected_nodes_ratio"] < 0.2:
                issues.append(f"низкая связность ({q['connected_nodes_ratio']*100:.0f}%)")
            if q["contradiction_count"] > 10:
                issues.append(f"много противоречий ({q['contradiction_count']})")
            
            print(f"\n  {gap_id}: {name}")
            print(f"  ⚠️ Проблемы: {', '.join(issues)}")
            
            # Рекомендации по улучшению
            if q["high_confidence_ratio"] < 0.3:
                print("  📄 Добавить PDF с доказательными фактами (метаанализы, обзоры)")
            if q["connected_nodes_ratio"] < 0.2:
                print("  📄 Добавить PDF с более широким охватом темы")
            if q["contradiction_count"] > 10:
                print("  📄 Требуется ручная валидация противоречивых рёбер")
    
    # 3. Общие рекомендации
    print(f"\n🟢 ОБЩИЕ РЕКОМЕНДАЦИИ")
    print("-" * 80)
    print("  📄 Разместить PDF в: D:\\АЛЬГИМЕД\\RAG\\PARSER.WIPE\\input\\")
    print("  🚀 Запустить полный цикл: python auto_pipeline_full.py")
    print("  📊 После прогона проверить: отчёт_покрытия_gaps.json")
    
    # 4. Статистика по противоречиям
    total_contradictions = sum(g["metrics"]["quality"]["contradiction_count"] for g in gaps)
    if total_contradictions > 50:
        print(f"\n🔴 ВНИМАНИЕ: Обнаружено {total_contradictions} противоречий в графе")
        print("  Рекомендуется запустить аудит обратных рёбер")
        print("  Команда: python audit_contradictions.py")

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    report_path = BASE_DIR / "../../LIVER/отчёт_покрытия_gaps.json"
    
    print("⏳ M5: Визуализация качества GAP-покрытия")
    
    report = load_gap_report(report_path)
    
    print_quality_matrix(report)
    print_gap_radar(report)
    generate_recommendations(report)
    
    print("\n✅ Визуализация и рекомендации завершены")

if __name__ == "__main__":
    main()