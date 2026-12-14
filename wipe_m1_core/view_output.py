# view_output.py — визуальный осмотр выходных файлов
import json

def show_m1():
    print("\n" + "=" * 60)
    print("М1: ВЕРИФИЦИРОВАННЫЕ ФАКТЫ")
    print("=" * 60)
    path = r"D:\АЛЬГИМЕД\RAG\DIGITAL COW\LIVER\одиночные_факты_м1_верифицированные.jsonl"
    with open(path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i >= 3:
                break
            fact = json.loads(line)
            print(f"\nФакт {i+1}:")
            print(f"  Субъект: {fact.get('subject', '')}")
            print(f"  Объект: {fact.get('object', '')}")
            print(f"  Предикат: {fact.get('predicate', '')}")
            print(f"  Домен: {fact.get('domain', '')}")
            print(f"  Цитата: {str(fact.get('raw_content', ''))[:120]}")

def show_m2():
    print("\n" + "=" * 60)
    print("М2: ХАБЫ")
    print("=" * 60)
    path = r"D:\АЛЬГИМЕД\RAG\DIGITAL COW\LIVER\пакеты_сущностей_печень.jsonl"
    with open(path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i >= 3:
                break
            hub = json.loads(line)
            print(f"\nХаб {i+1}:")
            print(f"  Имя: {hub.get('entity_subject', '')}")
            print(f"  Уровень: {hub.get('system_level', '')}")
            print(f"  Орган: {hub.get('target_organ', '')}")
            print(f"  Режим: {hub.get('synthesis_mode', '')}")
            print(f"  Цитат: {hub.get('meta_calibration', {}).get('evidence_count', 0)}")

def show_m3():
    print("\n" + "=" * 60)
    print("М3: СТЕРИЛЬНЫЕ РЁБРА")
    print("=" * 60)
    path = r"D:\АЛЬГИМЕД\RAG\DIGITAL COW\LIVER\рёбра_графа_печени_sterile.jsonl"
    with open(path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i >= 5:
                break
            edge = json.loads(line)
            print(f"\nРебро {i+1}:")
            print(f"  {edge.get('source', '')} --{edge.get('relationship_type', '')}--> {edge.get('target', '')}")
            print(f"  Обоснование: {str(edge.get('justification', ''))[:100]}")

def show_m4():
    print("\n" + "=" * 60)
    print("М4: ВЗВЕШЕННЫЙ ГРАФ")
    print("=" * 60)
    path = r"D:\АЛЬГИМЕД\RAG\DIGITAL COW\LIVER\взвешенный_граф_печени.json"
    with open(path, "r", encoding="utf-8") as f:
        edges = json.load(f)
    for i, edge in enumerate(edges[:5]):
        print(f"\nРебро {i+1}:")
        print(f"  {edge.get('source', '')} --{edge.get('relationship_type', '')}--> {edge.get('target', '')}")
        print(f"  Вес: {edge.get('weight', 0)}")

def show_m5():
    print("\n" + "=" * 60)
    print("М5: GAP-МАТРИЦА")
    print("=" * 60)
    path = r"D:\АЛЬГИМЕД\RAG\DIGITAL COW\LIVER\отчёт_покрытия_gaps.json"
    with open(path, "r", encoding="utf-8") as f:
        report = json.load(f)
    for gap in report.get("gaps_audit", [])[:10]:
        status = gap.get("status", "")
        name = gap.get("name", "")
        metrics = gap.get("metrics", {})
        print(f"  [{status}] {gap.get('gap_id', '')}: {name}")
        print(f"    Рёбер: {metrics.get('relevant_edges_found', 0)}/{metrics.get('required_edges_threshold', 0)}")
        print(f"    Вес: {metrics.get('average_knowledge_weight', 0)}")

show_m1()
show_m2()
show_m3()
show_m4()
show_m5()