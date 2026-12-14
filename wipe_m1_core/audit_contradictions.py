# audit_contradictions.py (v1.0)
import json
import re
from pathlib import Path
from collections import defaultdict
from datetime import datetime

def clean_name(name):
    n = str(name).lower().strip()
    n = re.sub(r'[^\w\sа-яё0-9]', ' ', n, flags=re.IGNORECASE)
    return " ".join(n.split())

def find_contradictions(graph_edges):
    """Находит противоречивые рёбра (A→B и B→A одновременно)"""
    
    # Словарь: пара (source, target) -> список рёбер
    edge_pairs = defaultdict(list)
    
    for edge in graph_edges:
        src = clean_name(edge["source"])
        tgt = clean_name(edge["target"])
        pair = (src, tgt)
        edge_pairs[pair].append(edge)
    
    contradictions = []
    
    # Проверяем обратные пары
    checked_pairs = set()
    
    for pair, edges in edge_pairs.items():
        src, tgt = pair
        reverse_pair = (tgt, src)
        
        # Пропускаем уже проверенные
        if pair in checked_pairs or reverse_pair in checked_pairs:
            continue
        
        checked_pairs.add(pair)
        checked_pairs.add(reverse_pair)
        
        # Если есть обратное ребро — это противоречие
        if reverse_pair in edge_pairs:
            reverse_edges = edge_pairs[reverse_pair]
            
            # Анализируем типы предикатов
            for e1 in edges:
                for e2 in reverse_edges:
                    # Противоречие, если оба ребра имеют одинаковый тип (causes→causes, inhibits→inhibits)
                    # Или если одно causes, а другое inhibits
                    type1 = e1.get("relationship_type", "")
                    type2 = e2.get("relationship_type", "")
                    
                    # Определяем уровень конфликта
                    if type1 == type2:
                        conflict_level = "CRITICAL"
                    elif (type1 == "causes" and type2 == "inhibits") or \
                         (type1 == "inhibits" and type2 == "causes"):
                        conflict_level = "SEMANTIC"
                    else:
                        conflict_level = "WARNING"
                    
                    contradictions.append({
                        "edge_1": {
                            "source": e1["source"],
                            "target": e1["target"],
                            "type": type1,
                            "weight": e1.get("weight", 0),
                            "origin": e1.get("origin", "UNKNOWN")
                        },
                        "edge_2": {
                            "source": e2["source"],
                            "target": e2["target"],
                            "type": type2,
                            "weight": e2.get("weight", 0),
                            "origin": e2.get("origin", "UNKNOWN")
                        },
                        "conflict_level": conflict_level
                    })
    
    return contradictions

def analyze_contradictions(contradictions):
    """Анализирует противоречия и выдаёт статистику"""
    
    stats = {
        "total": len(contradictions),
        "by_level": defaultdict(int),
        "by_type": defaultdict(int),
        "high_weight_conflicts": 0,
        "top_conflicts": []
    }
    
    for c in contradictions:
        stats["by_level"][c["conflict_level"]] += 1
        
        type_pair = f"{c['edge_1']['type']} ↔ {c['edge_2']['type']}"
        stats["by_type"][type_pair] += 1
        
        # Конфликты с высоким весом (оба >= 0.8)
        if c["edge_1"]["weight"] >= 0.8 and c["edge_2"]["weight"] >= 0.8:
            stats["high_weight_conflicts"] += 1
    
    # Топ-10 конфликтов по весу
    sorted_conflicts = sorted(
        contradictions,
        key=lambda c: c["edge_1"]["weight"] + c["edge_2"]["weight"],
        reverse=True
    )
    stats["top_conflicts"] = sorted_conflicts[:10]
    
    return stats

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    graph_path = BASE_DIR / "../../LIVER/взвешенный_граф_печени.json"
    output_path = BASE_DIR / "аудит_противоречий.json"
    
    print("⏳ Аудит противоречий графа")
    print("=" * 80)
    
    # Загружаем граф
    with open(graph_path, "r", encoding="utf-8") as f:
        graph_edges = json.load(f)
    
    print(f"📊 Загружено рёбер: {len(graph_edges)}")
    
    # Находим противоречия
    contradictions = find_contradictions(graph_edges)
    
    print(f"🔍 Найдено противоречий: {len(contradictions)}")
    
    # Анализируем
    stats = analyze_contradictions(contradictions)
    
    # Выводим статистику
    print(f"\n📈 СТАТИСТИКА ПРОТИВОРЕЧИЙ:")
    print(f"   Всего: {stats['total']}")
    print(f"\n   По уровню:")
    for level, count in sorted(stats["by_level"].items()):
        icon = "🔴" if level == "CRITICAL" else ("🟡" if level == "SEMANTIC" else "🟢")
        print(f"     {icon} {level}: {count}")
    
    print(f"\n   По типам предикатов:")
    for type_pair, count in sorted(stats["by_type"].items(), key=lambda x: x[1], reverse=True):
        print(f"     {type_pair}: {count}")
    
    print(f"\n   Высокоуверенные конфликты (вес ≥ 0.8): {stats['high_weight_conflicts']}")
    
    # Топ-10 конфликтов
    print(f"\n🔝 ТОП-10 КОНФЛИКТОВ ПО ВЕСУ:")
    for i, c in enumerate(stats["top_conflicts"], 1):
        e1 = c["edge_1"]
        e2 = c["edge_2"]
        level_icon = "🔴" if c["conflict_level"] == "CRITICAL" else ("🟡" if c["conflict_level"] == "SEMANTIC" else "🟢")
        print(f"\n   {i}. {level_icon} [{c['conflict_level']}]")
        print(f"      {e1['source']} → {e1['target']} ({e1['type']}, вес {e1['weight']}, {e1['origin']})")
        print(f"      {e2['source']} → {e2['target']} ({e2['type']}, вес {e2['weight']}, {e2['origin']})")
    
    # Сохраняем отчёт
    report = {
        "module": "Audit",
        "version": "1.0",
        "timestamp": datetime.now().isoformat(),
        "summary": {
            "total_edges": len(graph_edges),
            "total_contradictions": stats["total"],
            "critical_contradictions": stats["by_level"].get("CRITICAL", 0),
            "semantic_contradictions": stats["by_level"].get("SEMANTIC", 0),
            "warning_contradictions": stats["by_level"].get("WARNING", 0),
            "high_weight_conflicts": stats["high_weight_conflicts"]
        },
        "by_type": dict(stats["by_type"]),
        "top_conflicts": stats["top_conflicts"],
        "all_contradictions": contradictions
    }
    
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    
    print(f"\n✅ Аудит завершён. Отчёт сохранён: {output_path.name}")
    
    # Рекомендации
    if stats["total"] > 50:
        print(f"\n🔴 ВНИМАНИЕ: Большое количество противоречий ({stats['total']})")
        print("   Рекомендации:")
        print("   1. Проверить AI-коррекцию M3 — возможно, нужен более строгий фильтр")
        print("   2. Добавить правила валидации в M4 для обратных рёбер")
        print("   3. Рассмотреть ручную экспертизу топ-конфликтов")
    
    return report

if __name__ == "__main__":
    main()