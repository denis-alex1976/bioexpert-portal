# quality_audit_full.py (v2.0)
import json
import re
from pathlib import Path
from collections import defaultdict
from datetime import datetime

def clean_name(name):
    n = str(name).lower().strip()
    n = re.sub(r'[^\w\sа-яё0-9]', ' ', n, flags=re.IGNORECASE)
    return " ".join(n.split())

def load_jsonl(path):
    items = []
    if not path.exists():
        return items
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    items.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return items

def load_json(path):
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None

def detect_structure(items):
    """Определяет тип данных по структуре первой записи"""
    if not items:
        return "EMPTY"
    
    sample = items[0]
    keys = set(sample.keys())
    keys_lower = {k.lower() for k in keys}
    
    # Рёбра
    if "relationship_type" in keys_lower and "source" in keys_lower and "target" in keys_lower:
        return "EDGES"
    
    # Микрофайлы (есть сущности или функции)
    if any(k in keys_lower for k in ["entities", "functions", "processes", "markers", "description"]):
        return "MICROFILES"
    
    # Факты (есть цитата или текст)
    if any(k in keys_lower for k in ["citation", "quote", "text", "fact", "chunk_id"]):
        return "FACTS"
    
    # GAP-конфигурация
    if "gap_id" in keys_lower and "priority" in keys_lower:
        return "GAP_CONFIG"
    
    return "UNKNOWN"

def audit_m1(liver_base):
    """Аудит M1 — факты из всех источников"""
    
    print("  📂 Сканирование файлов M1...")
    
    # Все возможные файлы с фактами
    candidate_files = [
        liver_base / "микрофайлы.jsonl",
        liver_base / "пакеты_сущностей_печень.jsonl",
        liver_base / "одиночные_факты_м1.jsonl",
        liver_base / "связи.jsonl"
    ]
    
    facts = []
    file_sources = {}
    
    for file_path in candidate_files:
        if file_path.exists():
            items = load_jsonl(file_path)
            structure = detect_structure(items)
            
            if structure == "FACTS":
                facts.extend(items)
                file_sources[file_path.name] = len(items)
                print(f"    ✅ {file_path.name}: {len(items)} фактов")
            elif structure == "MICROFILES":
                # Микрофайлы — это агрегированные факты M2
                file_sources[file_path.name] = f"{len(items)} (микрофайлы M2)"
                print(f"    ℹ️ {file_path.name}: {len(items)} (микрофайлы M2)")
            elif structure == "EDGES":
                file_sources[file_path.name] = f"{len(items)} (рёбра M3)"
                print(f"    ℹ️ {file_path.name}: {len(items)} (рёбра M3)")
            else:
                file_sources[file_path.name] = f"{len(items)} ({structure})"
                print(f"    ⚠️ {file_path.name}: {len(items)} ({structure})")
    
    if not facts:
        return {"status": "EMPTY", "message": "Факты M1 не найдены"}
    
    total = len(facts)
    
    # Метрики качества
    valid_count = sum(1 for f in facts if f.get("valid", True))
    
    # Средняя длина цитаты
    citations = []
    for f in facts:
        citation = f.get("citation", f.get("quote", f.get("text", "")))
        if citation:
            citations.append(len(citation))
    avg_citation = sum(citations) / len(citations) if citations else 0
    
    # Распределение по GAP
    gap_dist = defaultdict(int)
    for f in facts:
        gap_id = f.get("gap_id", f.get("GAP_ID", "UNASSIGNED"))
        gap_dist[gap_id] += 1
    
    # Распределение по органам
    organ_dist = defaultdict(int)
    for f in facts:
        organ = f.get("organ", f.get("ORGAN", "печень"))
        organ_dist[organ] += 1
    
    return {
        "status": "OK",
        "total_facts": total,
        "valid_facts": valid_count,
        "validity_rate": round(valid_count / total * 100, 1) if total > 0 else 0,
        "avg_citation_length": round(avg_citation, 1),
        "gap_coverage": len(gap_dist),
        "organ_distribution": dict(organ_dist),
        "file_sources": file_sources
    }

def audit_m2(liver_base):
    """Аудит M2 — микрофайлы"""
    
    print("  📂 Сканирование файлов M2...")
    
    microfiles_path = liver_base / "пакеты_сущностей_печень.jsonl"
    
    if not microfiles_path.exists():
        return {"status": "EMPTY", "message": "Микрофайлы M2 не найдены"}
    
    microfiles = load_jsonl(microfiles_path)
    structure = detect_structure(microfiles)
    
    if structure != "MICROFILES":
        print(f"    ⚠️ Файл {microfiles_path.name} содержит {structure}, а не MICROFILES")
        return {"status": "EMPTY", "message": f"Неверная структура: {structure}"}
    
    total = len(microfiles)
    print(f"    ✅ {microfiles_path.name}: {total} микрофайлов")
    
    # Ключевые поля для проверки
    key_fields = ["name", "description", "functions", "processes", "markers", "entities"]
    
    # Полнота полей
    field_completeness = {}
    for field in key_fields:
        filled = sum(1 for m in microfiles if m.get(field))
        field_completeness[field] = round(filled / total * 100, 1) if total > 0 else 0
    
    # Количество сущностей
    entities_counts = []
    for m in microfiles:
        entities = m.get("entities", [])
        if isinstance(entities, list):
            entities_counts.append(len(entities))
        elif isinstance(entities, dict):
            entities_counts.append(len(entities))
        else:
            entities_counts.append(0)
    
    avg_entities = sum(entities_counts) / total if total > 0 else 0
    empty_entities = sum(1 for c in entities_counts if c == 0)
    
    # Распределение по GAP
    gap_dist = defaultdict(int)
    for m in microfiles:
        gap_id = m.get("gap_id", m.get("GAP_ID", "UNASSIGNED"))
        gap_dist[gap_id] += 1
    
    return {
        "status": "OK",
        "total_microfiles": total,
        "avg_entities_per_microfile": round(avg_entities, 1),
        "empty_entities_count": empty_entities,
        "field_completeness": field_completeness,
        "gap_distribution": dict(gap_dist)
    }

def audit_m3(liver_base):
    """Аудит M3 — рёбра"""
    
    print("  📂 Сканирование файлов M3...")
    
    edges_original_path = liver_base / "рёбра_графа_печени.jsonl"
    edges_corrected_path = liver_base / "рёбра_графа_печени_исправленные.jsonl"
    rejected_path = liver_base / "отклонённые_рёбра_м3.jsonl"
    
    edges_original = load_jsonl(edges_original_path) if edges_original_path.exists() else []
    edges_corrected = load_jsonl(edges_corrected_path) if edges_corrected_path.exists() else []
    rejected = load_jsonl(rejected_path) if rejected_path.exists() else []
    
    print(f"    ✅ {edges_original_path.name}: {len(edges_original)} рёбер (до AI-коррекции)")
    print(f"    ✅ {edges_corrected_path.name}: {len(edges_corrected)} рёбер (после AI-коррекции)")
    print(f"    ✅ {rejected_path.name}: {len(rejected)} отклонённых")
    
    if not edges_corrected:
        return {"status": "EMPTY", "message": "Рёбра M3 не найдены"}
    
    total = len(edges_corrected)
    
    # Метрики
    origins = defaultdict(int)
    predicates = defaultdict(int)
    self_loops = 0
    duplicates = 0
    seen_pairs = set()
    
    for e in edges_corrected:
        origin = e.get("origin", "UNKNOWN")
        origins[origin] += 1
        predicates[e.get("relationship_type", "UNKNOWN")] += 1
        
        src = clean_name(e.get("source", ""))
        tgt = clean_name(e.get("target", ""))
        
        if src == tgt:
            self_loops += 1
        
        pair = (src, tgt)
        if pair in seen_pairs:
            duplicates += 1
        seen_pairs.add(pair)
    
    # Анализ отклонённых
    rejection_reasons = defaultdict(int)
    for r in rejected:
        reason = r.get("rejection_reason", "UNKNOWN")
        # Обрезаем длинные причины
        if len(reason) > 80:
            reason = reason[:77] + "..."
        rejection_reasons[reason] += 1
    
    return {
        "status": "OK",
        "total_edges_original": len(edges_original),
        "total_edges_corrected": total,
        "rejected_edges": len(rejected),
        "self_loops": self_loops,
        "duplicates": duplicates,
        "origin_distribution": dict(origins),
        "predicate_distribution": dict(predicates),
        "top_rejection_reasons": dict(sorted(rejection_reasons.items(), key=lambda x: x[1], reverse=True)[:10])
    }

def audit_m4(liver_base, module_base):
    """Аудит M4 — взвешенный граф"""
    
    print("  📂 Сканирование файлов M4...")
    
    graph_path = liver_base / "взвешенный_граф_печени.json"
    audit_path = module_base / "аудит_m4.json"
    
    graph = load_json(graph_path)
    audit = load_json(audit_path)
    
    if not graph:
        return {"status": "EMPTY", "message": "Взвешенный граф M4 не найден"}
    
    print(f"    ✅ {graph_path.name}: {len(graph)} взвешенных рёбер")
    if audit:
        print(f"    ✅ {audit_path.name}: аудит M4")
    
    total = len(graph)
    weights = [e.get("weight", 0) for e in graph]
    avg_weight = sum(weights) / total if total > 0 else 0
    
    # Распределение весов
    weight_ranges = {
        "0.0-0.3 (критически низкий)": 0,
        "0.3-0.5 (низкий)": 0,
        "0.5-0.7 (средний)": 0,
        "0.7-0.9 (высокий)": 0,
        "0.9-1.0 (очень высокий)": 0
    }
    for w in weights:
        if w < 0.3: weight_ranges["0.0-0.3 (критически низкий)"] += 1
        elif w < 0.5: weight_ranges["0.3-0.5 (низкий)"] += 1
        elif w < 0.7: weight_ranges["0.5-0.7 (средний)"] += 1
        elif w < 0.9: weight_ranges["0.7-0.9 (высокий)"] += 1
        else: weight_ranges["0.9-1.0 (очень высокий)"] += 1
    
    # Уникальные узлы
    nodes = set()
    for e in graph:
        nodes.add(clean_name(e.get("source", "")))
        nodes.add(clean_name(e.get("target", "")))
    
    # Анализ аудита M4
    m4_audit_summary = {}
    if audit:
        summary = audit.get("summary", {})
        m4_audit_summary = {
            "total_input": summary.get("total_input_edges", "N/A"),
            "total_accepted": summary.get("total_accepted_edges", "N/A"),
            "total_rejected": summary.get("total_rejected_edges", "N/A"),
            "symmetric_filtered": summary.get("symmetric_contradictions_filtered", "N/A"),
            "graph_density": summary.get("graph_density_ratio", "N/A"),
            "leaf_nodes": summary.get("leaf_nodes_count", "N/A")
        }
    
    return {
        "status": "OK",
        "total_weighted_edges": total,
        "unique_nodes": len(nodes),
        "avg_weight": round(avg_weight, 2),
        "weight_distribution": weight_ranges,
        "audit_summary": m4_audit_summary
    }

def audit_m5(liver_base):
    """Аудит M5 — GAP-покрытие"""
    
    print("  📂 Сканирование файлов M5...")
    
    gap_report_path = liver_base / "отчёт_покрытия_gaps.json"
    
    report = load_json(gap_report_path)
    
    if not report:
        return {"status": "EMPTY", "message": "Отчёт M5 не найден"}
    
    print(f"    ✅ {gap_report_path.name}: GAP-отчёт")
    
    gaps = report.get("gaps_audit", [])
    closed = sum(1 for g in gaps if g.get("status") == "CLOSED")
    open_gaps = sum(1 for g in gaps if g.get("status") == "OPEN")
    
    # Качество по приоритетам
    priority_quality = {}
    for priority in ["CRITICAL", "HIGH", "MEDIUM"]:
        priority_gaps = [g for g in gaps if g.get("severity") == priority]
        if priority_gaps:
            avg_weight = sum(g["metrics"]["average_knowledge_weight"] for g in priority_gaps) / len(priority_gaps)
            avg_confidence = sum(g["metrics"]["quality"]["high_confidence_ratio"] for g in priority_gaps) / len(priority_gaps)
            avg_connectivity = sum(g["metrics"]["quality"]["connected_nodes_ratio"] for g in priority_gaps) / len(priority_gaps)
            avg_contradictions = sum(g["metrics"]["quality"]["contradiction_count"] for g in priority_gaps) / len(priority_gaps)
            closed_priority = sum(1 for g in priority_gaps if g.get("status") == "CLOSED")
            
            priority_quality[priority] = {
                "total": len(priority_gaps),
                "closed": closed_priority,
                "avg_weight": round(avg_weight, 2),
                "avg_confidence": round(avg_confidence * 100, 1),
                "avg_connectivity": round(avg_connectivity * 100, 1),
                "avg_contradictions": round(avg_contradictions, 1)
            }
    
    # Открытые GAP
    open_gap_list = [
        {"gap_id": g["gap_id"], "name": g["name"], "edges": g["metrics"]["relevant_edges_found"]}
        for g in gaps if g.get("status") == "OPEN"
    ]
    
    return {
        "status": "OK",
        "total_gaps": len(gaps),
        "closed_gaps": closed,
        "open_gaps": open_gaps,
        "coverage_ratio": report.get("summary", {}).get("global_coverage_ratio", "N/A"),
        "priority_quality": priority_quality,
        "open_gap_list": open_gap_list
    }

def print_assessment(results):
    """Расширенная профессиональная оценка"""
    
    print("\n" + "=" * 100)
    print("📊 КОМПЛЕКСНЫЙ АУДИТ КАЧЕСТВА СИСТЕМЫ «ЦИФРОВАЯ ПЕЧЕНЬ КРС»")
    print(f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}")
    print("=" * 100)
    
    # M1
    m1 = results.get("M1", {})
    print(f"\n{'─' * 100}")
    print(f"📋 M1: ЭКСТРАКЦИЯ ФАКТОВ")
    print(f"{'─' * 100}")
    if m1.get("status") == "EMPTY":
        print(f"  ❌ {m1.get('message')}")
    else:
        print(f"  Фактов: {m1['total_facts']}")
        print(f"  Валидность: {m1['validity_rate']}% ({m1['valid_facts']}/{m1['total_facts']})")
        print(f"  Средняя цитата: {m1['avg_citation_length']} симв")
        print(f"  GAP-покрытие: {m1['gap_coverage']} групп")
        print(f"  Органы: {m1.get('organ_distribution', {})}")
        print(f"  Источники файлов:")
        for fname, count in m1.get('file_sources', {}).items():
            print(f"    - {fname}: {count}")
    
    # M2
    m2 = results.get("M2", {})
    print(f"\n{'─' * 100}")
    print(f"📋 M2: СИНТЕЗ МИКРОФАЙЛОВ")
    print(f"{'─' * 100}")
    if m2.get("status") == "EMPTY":
        print(f"  ❌ {m2.get('message')}")
    else:
        print(f"  Микрофайлов: {m2['total_microfiles']}")
        print(f"  Сущностей на файл (среднее): {m2['avg_entities_per_microfile']}")
        print(f"  Пустых файлов (без сущностей): {m2['empty_entities_count']}")
        print(f"  Полнота полей:")
        for field, completeness in m2.get('field_completeness', {}).items():
            print(f"    - {field}: {completeness}%")
        print(f"  GAP-распределение: {m2.get('gap_distribution', {})}")
    
    # M3
    m3 = results.get("M3", {})
    print(f"\n{'─' * 100}")
    print(f"📋 M3: ПОСТРОЕНИЕ РЁБЕР")
    print(f"{'─' * 100}")
    if m3.get("status") == "EMPTY":
        print(f"  ❌ {m3.get('message')}")
    else:
        print(f"  Рёбер (исходных): {m3['total_edges_original']}")
        print(f"  Рёбер (после AI-коррекции): {m3['total_edges_corrected']}")
        print(f"  Отклонено: {m3['rejected_edges']}")
        print(f"  Self-loops: {m3['self_loops']}")
        print(f"  Дубли: {m3['duplicates']}")
        print(f"  Источники (origin):")
        for origin, count in m3.get('origin_distribution', {}).items():
            print(f"    - {origin}: {count}")
        print(f"  Предикаты:")
        for pred, count in sorted(m3.get('predicate_distribution', {}).items(), key=lambda x: x[1], reverse=True):
            print(f"    - {pred}: {count}")
        if m3.get('top_rejection_reasons'):
            print(f"  Причины отклонений:")
            for reason, count in m3['top_rejection_reasons'].items():
                print(f"    - [{count}] {reason}")
    
    # M4
    m4 = results.get("M4", {})
    print(f"\n{'─' * 100}")
    print(f"📋 M4: ВАЛИДАЦИЯ И ВЕСА")
    print(f"{'─' * 100}")
    if m4.get("status") == "EMPTY":
        print(f"  ❌ {m4.get('message')}")
    else:
        print(f"  Взвешенных рёбер: {m4['total_weighted_edges']}")
        print(f"  Уникальных узлов: {m4['unique_nodes']}")
        print(f"  Средний вес: {m4['avg_weight']}")
        print(f"  Распределение весов:")
        for range_name, count in m4.get('weight_distribution', {}).items():
            pct = round(count / m4['total_weighted_edges'] * 100, 1) if m4['total_weighted_edges'] > 0 else 0
            print(f"    - {range_name}: {count} ({pct}%)")
        if m4.get('audit_summary'):
            print(f"  Аудит M4:")
            for key, value in m4['audit_summary'].items():
                print(f"    - {key}: {value}")
    
    # M5
    m5 = results.get("M5", {})
    print(f"\n{'─' * 100}")
    print(f"📋 M5: GAP-АНАЛИЗ")
    print(f"{'─' * 100}")
    if m5.get("status") == "EMPTY":
        print(f"  ❌ {m5.get('message')}")
    else:
        print(f"  Всего GAP: {m5['total_gaps']}")
        print(f"  Закрыто: {m5['closed_gaps']} | Открыто: {m5['open_gaps']}")
        print(f"  Покрытие: {m5['coverage_ratio']}")
        print(f"  Качество по приоритетам:")
        for priority, quality in m5.get('priority_quality', {}).items():
            print(f"    - {priority}: {quality['closed']}/{quality['total']} закрыто, вес {quality['avg_weight']}, уверенность {quality['avg_confidence']}%, связность {quality['avg_connectivity']}%, противоречий {quality['avg_contradictions']}")
        if m5.get('open_gap_list'):
            print(f"  Открытые GAP:")
            for gap in m5['open_gap_list']:
                print(f"    - {gap['gap_id']}: {gap['name']} (рёбер: {gap['edges']})")
    
    # ИТОГОВАЯ ОЦЕНКА
    print(f"\n{'=' * 100}")
    print(f"🎯 ИТОГОВАЯ ОЦЕНКА СИСТЕМЫ")
    print(f"{'=' * 100}")
    
    scores = []
    
    if m1.get("status") == "OK":
        validity_score = m1["validity_rate"] / 100
        count_score = min(m1["total_facts"] / 3000, 1.0)
        m1_final = 0.7 * validity_score + 0.3 * count_score
        scores.append(("M1 Факты", m1_final))
        print(f"  M1: валидность {m1['validity_rate']}% × 0.7 + полнота {m1['total_facts']}/3000 × 0.3 = {m1_final*100:.0f}%")
    
    if m2.get("status") == "OK":
        m2_score = min(m2["total_microfiles"] / 500, 1.0)
        scores.append(("M2 Микрофайлы", m2_score))
        print(f"  M2: {m2['total_microfiles']}/500 = {m2_score*100:.0f}%")
    
    if m3.get("status") == "OK":
        m3_score = 1.0 if (m3["self_loops"] == 0 and m3["duplicates"] == 0) else 0.5
        scores.append(("M3 Рёбра", m3_score))
        print(f"  M3: {'100% (чисто)' if m3_score == 1.0 else '50% (есть дубли)'}")
    
    if m4.get("status") == "OK":
        m4_score = m4["avg_weight"]
        scores.append(("M4 Веса", m4_score))
        print(f"  M4: средний вес {m4['avg_weight']}")
    
    if m5.get("status") == "OK":
        m5_score = m5["closed_gaps"] / 20
        scores.append(("M5 GAP", m5_score))
        print(f"  M5: {m5['closed_gaps']}/20 = {m5_score*100:.0f}%")
    
    avg_score = sum(s[1] for s in scores) / len(scores) if scores else 0
    
    print(f"\n  {'─' * 50}")
    print(f"  ОБЩИЙ ИНДЕКС КАЧЕСТВА: {avg_score*100:.0f}%")
    
    if avg_score >= 0.85:
        print(f"  Статус: 🟢 СИСТЕМА ГОТОВА К PRODUCTION")
    elif avg_score >= 0.7:
        print(f"  Статус: 🟡 СИСТЕМА БЛИЗКА К ГОТОВНОСТИ")
    elif avg_score >= 0.5:
        print(f"  Статус: 🟠 СИСТЕМА ТРЕБУЕТ ДОРАБОТКИ")
    else:
        print(f"  Статус: 🔴 СИСТЕМА НЕ ГОТОВА")

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_BASE = BASE_DIR / "../../LIVER"
    
    print("⏳ Комплексный аудит качества системы v2.0")
    print("=" * 100)
    
    results = {}
    
    print("\n📋 Аудит M1...")
    results["M1"] = audit_m1(LIVER_BASE)
    
    print("\n📋 Аудит M2...")
    results["M2"] = audit_m2(LIVER_BASE)
    
    print("\n📋 Аудит M3...")
    results["M3"] = audit_m3(LIVER_BASE)
    
    print("\n📋 Аудит M4...")
    results["M4"] = audit_m4(LIVER_BASE, BASE_DIR)
    
    print("\n📋 Аудит M5...")
    results["M5"] = audit_m5(LIVER_BASE)
    
    print_assessment(results)
    
    print(f"\n✅ Комплексный аудит завершён")

if __name__ == "__main__":
    main()
