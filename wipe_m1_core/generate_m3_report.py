# generate_m3_report.py
import json
from pathlib import Path
from collections import Counter
from datetime import datetime

def generate_m3_report():
    BASE_DIR = Path(__file__).parent
    LIVER_DIR = BASE_DIR / "../../LIVER"
    
    # Приоритет: исправленный граф, если есть
    corrected_path = LIVER_DIR / "рёбра_графа_печени_исправленные.jsonl"
    if corrected_path.exists():
        edges_path = corrected_path
    else:
        edges_path = LIVER_DIR / "рёбра_графа_печени.jsonl"
    rejected_path = LIVER_DIR / "отклонённые_рёбра_м3.jsonl"
    microfiles_path = LIVER_DIR / "пакеты_сущностей_печень.jsonl"
    raw_facts_path = LIVER_DIR / "одиночные_факты_м1.jsonl"
    
    report = {
        "timestamp": datetime.now().isoformat(),
        "module": "M3",
        "metrics": {}
    }
    
    # 1. Загрузка рёбер
    edges = []
    if edges_path.exists():
        with open(edges_path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    edges.append(json.loads(line))
    
    # 2. Загрузка узлов
    nodes = set()
    if microfiles_path.exists():
        with open(microfiles_path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    nodes.add(json.loads(line)["entity_subject"].lower().strip())
    if raw_facts_path.exists():
        with open(raw_facts_path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        fact = json.loads(line)
                        if isinstance(fact, dict):
                            nodes.add(fact.get("subject", "").lower().strip())
                    except Exception:
                        continue
    
    # 3. Качественные метрики
    predicate_dist = Counter(e["relationship_type"] for e in edges)
    origin_dist = Counter(e["origin"] for e in edges)
    
    # Связность узлов
    node_degree = Counter()
    for e in edges:
        node_degree[e["source"].lower().strip()] += 1
        node_degree[e["target"].lower().strip()] += 1
    
    isolated_nodes = len(nodes) - len(node_degree)
    
    # Топ-10 хабов
    top_hubs = node_degree.most_common(10)
    
    # Self-loops
    self_loops = sum(1 for e in edges if e["source"].lower() == e["target"].lower())
    
    # Дубли
    edge_ids = [e["edge_id"] for e in edges]
    duplicate_edges = len(edge_ids) - len(set(edge_ids))
    
    # Средняя длина justification
    just_lengths = [len(e.get("justification", "")) for e in edges]
    avg_just = round(sum(just_lengths) / len(just_lengths), 1) if just_lengths else 0
    
    # 4. Отклонённые
    rejected_count = 0
    if rejected_path.exists():
        rejected_count = sum(1 for _ in open(rejected_path, encoding="utf-8"))
    
    # 5. Сборка отчёта
    report["metrics"] = {
        "всего_рёбер": len(edges),
        "всего_узлов": len(nodes),
        "плотность_графа": round(len(edges) / len(nodes), 3) if nodes else 0,
        "распределение_предикатов": dict(predicate_dist.most_common()),
        "распределение_по_происхождению": dict(origin_dist.most_common()),
        "топ_10_хабов": [(n, d) for n, d in top_hubs],
        "изолированных_узлов": isolated_nodes,
        "self_loops": self_loops,
        "дублей_рёбер": duplicate_edges,
        "средняя_длина_обоснования": avg_just,
        "отклонённых_рёбер": rejected_count,
        "процент_отклонённых": round(rejected_count / (len(edges) + rejected_count) * 100, 1) if (len(edges) + rejected_count) > 0 else 0
    }
    
    # Метрики по слоям
    layer_metrics = {}
    for origin in ["M1_EXTRACTED", "M3_DETERMINISTIC_COMPLEX", "M3_LLM_EVIDENCE_PROVED", "M3_AI_REFINED", "M3_AI_RESTORED"]:
        layer_edges = [e for e in edges if e.get("origin") == origin]
        if layer_edges:
            pred_dist = Counter(e["relationship_type"] for e in layer_edges)
            self_loops = sum(1 for e in layer_edges if e["source"].lower() == e["target"].lower())
            avg_just = round(sum(len(e.get("justification", "")) for e in layer_edges) / len(layer_edges), 1)
            layer_metrics[origin] = {
                "всего": len(layer_edges),
                "предикаты": dict(pred_dist.most_common()),
                "self_loops": self_loops,
                "средняя_длина_обоснования": avg_just
            }
    
    report["metrics"]["по_слоям"] = layer_metrics
    
    # Сохранение
    report_path = LIVER_DIR / f"отчёт_m3_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    
    # Вывод
    print(f"\n{'='*50}")
    print(f"  ОТЧЁТ M3")
    print(f"{'='*50}")
    print(f"  Всего рёбер: {len(edges)}")
    print(f"  Всего узлов: {len(nodes)}")
    print(f"  Плотность: {report['metrics']['плотность_графа']}")
    print(f"  Изолированных узлов: {isolated_nodes}")
    print(f"  Self-loops: {self_loops}")
    print(f"  Дублей: {duplicate_edges}")
    print(f"  Отклонено: {rejected_count} ({report['metrics']['процент_отклонённых']}%)")
    print(f"\n  Предикаты:")
    for p, c in predicate_dist.most_common():
        print(f"    {p}: {c}")
    print(f"\n  Топ-5 хабов:")
    for n, d in top_hubs[:5]:
        print(f"    {n}: {d} связей")
    print(f"\n  МЕТРИКИ ПО СЛОЯМ:")
    for origin, metrics in layer_metrics.items():
        print(f"    {origin}: {metrics['всего']} рёбер, self-loops: {metrics['self_loops']}, ср. обоснование: {metrics['средняя_длина_обоснования']}")
    print(f"\n  Отчёт сохранён: {report_path.name}")
    print(f"{'='*50}")

if __name__ == "__main__":
    generate_m3_report()