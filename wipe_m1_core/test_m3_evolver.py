# test_m3_evolver.py — проверка самообучения M3
import json
from pathlib import Path

BASE_DIR = Path(__file__).parent.resolve()
LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
LIVER_DIR = LIVER_DIR.resolve()

# Тестовое ребро: биохимически корректное, но нарушающее правила уровней
# глюкоза (molecular) --synthesizes--> гликоген (molecular) — это V1, уже в графе
# Возьмём: кетоновые тела (molecular) --synthesizes--> глюкоза (molecular)
# По правилам: synthesizes source_levels = ["organ", "cellular", "molecular"] — molecular подходит
# target_levels = ["molecular", "cellular"] — molecular подходит
# Значит это ребро НЕ будет отклонено по уровням

# Лучше: аммиак (molecular) --causes--> метаболический ацидоз (pathology)
# По правилам: causes source_levels = ["pathology", "molecular"] — molecular подходит
# target_levels = ["pathology"] — pathology подходит
# Тоже пройдёт

# Возьмём: печень (organ) --activates--> глюкоза (molecular)
# activates source_levels = ["molecular", "cellular"] — organ НЕ подходит
# Это будет отклонено по уровням
# Но биохимически: печень активирует глюкозу? Нет, это некорректно

# Самое лучшее: инсулин (molecular) --causes--> гликоген (molecular)
# causes target_levels = ["pathology"] — molecular НЕ подходит
# Будет отклонено
# Но биохимически: инсулин вызывает синтез гликогена — это КОРРЕКТНО!
# ИИ должен подтвердить и добавить exception

test_edge = {
    "edge_id": "E3-TEST-EVOLVER-001",
    "source": "инсулин",
    "target": "гликоген",
    "relationship_type": "causes",
    "justification": "Инсулин стимулирует синтез гликогена в печени КРС",
    "origin": "M3_TEST_SELF_LEARNING",
    "expected_category": "V2",
    "expected_action": "ACCEPT"
}

# Записываем в файл рёбер (как будто оно не отсеялось стерилизатором)
edges_path = LIVER_DIR / "рёбра_графа_печени.jsonl"
with open(edges_path, "a", encoding="utf-8") as f:
    f.write(json.dumps(test_edge, ensure_ascii=False) + "\n")

print(f"[TEST] Тестовое ребро добавлено: {test_edge['edge_id']}")
print(f"[TEST] Ожидание: evolver запросит DeepSeek, ИИ подтвердит корректность")
print(f"[TEST] Ожидание: exception добавлен в predicate_direction_rules.json")
print(f"[TEST] Запустите: python m3_knowledge_evolver.py")