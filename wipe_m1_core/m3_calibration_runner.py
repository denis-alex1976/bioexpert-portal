# m3_calibration_runner.py (v1.0_CALIBRATION_EDGE_BUILDER)
"""
Калибровочный раннер M3 для JSONL v5.0.
Читает факты с триплетами (subject/predicate/object) из M1.5,
строит рёбра (source=subject, target=object),
проверяет FORBIDDEN_PAIRS_ABSOLUTE и NON_HEPATIC_STOP_LIST.
Сохраняет результат в рёбра_графа_печени_sterile.jsonl
"""
import json
import os
import sys
import hashlib
from pathlib import Path
from typing import Dict, List, Tuple, Set

# Пути
BASE_DIR = Path(__file__).parent.resolve()
LIVER_DIR = (BASE_DIR / ".." / ".." / "LIVER").resolve()
INPUT_FILE = Path(os.environ.get("M3_INPUT_FILE", LIVER_DIR / "одиночные_факты_м1_верифицированные.jsonl"))
OUTPUT_FILE = Path(os.environ.get("M3_OUTPUT_FILE", LIVER_DIR / "рёбра_графа_печени_sterile.jsonl"))
RAW_OUTPUT_FILE = Path(os.environ.get("M3_RAW_OUTPUT", LIVER_DIR / "рёбра_графа_печени.jsonl"))

# Непечёночные сущности (стоп-лист)
NON_HEPATIC_STOP_LIST = {
    'трипсин', 'пепсин', 'липаза', 'нуклеазы', 'дипептидазы',
    'ячмень', 'рост', 'лактация', 'гр',
    'сухой остаток', 'идеальный белок', 'корм',
    'карбоксипептидаза', 'лиазы', 'лигазы', 'изомеразы',
    'гидролазы', 'оксидоредуктазы', 'трансферазы',
    'ежа сборная', 'силос', 'премикс', 'хром', 'этанол',
    'хлорид', 'азот'
}

# Запрещённые пары (ULTRA_GUARD)
FORBIDDEN_PAIRS_ABSOLUTE = {
    ('жиры', 'жир'), ('холестерин', 'пируват'),
    ('лизин', 'лейцин'), ('лизин', 'аланин'), ('аланин', 'тирозин'),
    ('глицин', 'серин'),
    ('жиры', 'азот'), ('мочевина', 'глюкоза'),
    ('витамин е', 'железо'), ('витамин е', 'цинк'), ('витамин е', 'витамин с'),
    ('метионин', 'хлорид'), ('глюкоза', 'этанол'), ('глюкоза', 'хром'),
    ('глюкоза', 'гр'), ('глюкоза', 'сухой остаток'),
    ('аминокислоты', 'идеальный белок'), ('аминокислоты', 'ячмень'),
    ('аминокислоты', 'лактация'), ('липиды', 'рост'),
    ('липиды', 'эйкозаноиды'),
    ('лиазы', 'лигазы'), ('белки', 'трипсин'), ('белки', 'пепсин'),
    ('липаза', 'триглицериды'), ('нуклеазы', 'фосфор'),
    ('аминокислоты', 'дипептидазы'),
    ('глутаминовая кислота', 'глютаминовая кислота')
}


def generate_edge_id(source: str, target: str, predicate: str) -> str:
    """Генерирует детерминированный ID ребра."""
    hash_input = f"{source}_{target}_{predicate}".encode('utf-8')
    return f"edge_{hashlib.md5(hash_input).hexdigest()[:12]}"


def normalize_entity(entity: str) -> str:
    """Нормализует сущность (нижний регистр, очистка)."""
    return str(entity).lower().strip()


def build_edges_from_facts(facts: List[Dict]) -> Tuple[List[Dict], List[Dict]]:
    """Строит рёбра из фактов с триплетами."""
    edges = []
    rejected = []
    seen_edges = set()
    
    for fact in facts:
        source = normalize_entity(fact.get("subject", ""))
        target = normalize_entity(fact.get("object", ""))
        predicate = normalize_entity(fact.get("predicate", ""))
        
        # Пропуск пустых триплетов
        if not source or not target or not predicate:
            rejected.append({
                "source": source,
                "target": target,
                "predicate": predicate,
                "reason": "EMPTY_TRIPLET"
            })
            continue
        
        # Проверка на непечёночные сущности
        if source in NON_HEPATIC_STOP_LIST or target in NON_HEPATIC_STOP_LIST:
            rejected.append({
                "source": source,
                "target": target,
                "predicate": predicate,
                "reason": "NON_HEPATIC"
            })
            continue
        
        # ULTRA_GUARD: Запрещённые пары
        if (source, target) in FORBIDDEN_PAIRS_ABSOLUTE or (target, source) in FORBIDDEN_PAIRS_ABSOLUTE:
            rejected.append({
                "source": source,
                "target": target,
                "predicate": predicate,
                "reason": "FORBIDDEN_PAIR"
            })
            continue
        
        # Проверка на самопетлю
        if source == target:
            rejected.append({
                "source": source,
                "target": target,
                "predicate": predicate,
                "reason": "SELF_LOOP"
            })
            continue
        
        # Дедупликация рёбер
        edge_key = (source, target, predicate)
        if edge_key in seen_edges:
            rejected.append({
                "source": source,
                "target": target,
                "predicate": predicate,
                "reason": "DUPLICATE_EDGE"
            })
            continue
        seen_edges.add(edge_key)
        
        # Создание ребра
        edge = {
            "edge_id": generate_edge_id(source, target, predicate),
            "source": source,
            "target": target,
            "relationship_type": predicate,
            "predicate_weight": 0.5,
            "source_hub_id": "",
            "target_hub_id": "",
            "confidence": fact.get("semantic_confidence", fact.get("extraction_confidence", 0.9)),
            "source_file": fact.get("source_file", "unknown"),
            "source_page": fact.get("source_page", 0),
            "origin": "M3_CALIBRATION",
            "timestamp": "2026-09-05T00:00:00Z"
        }
        edges.append(edge)
    
    return edges, rejected


def main():
    print("=" * 70)
    print("[LAUNCH] M3 КАЛИБРОВОЧНЫЙ РАННЕР v1.0")
    print("=" * 70)
    
    # Проверка входного файла
    if not INPUT_FILE.exists():
        print(f"[ERROR] Входной файл не найден: {INPUT_FILE}")
        print("[INFO] Сначала запустите M1.5 (m1_post_deduplicator.py)")
        return 1
    
    # Чтение фактов
    facts = []
    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    facts.append(json.loads(line))
                except json.JSONDecodeError:
                    print("[WARN] Пропущена невалидная строка")
    
    print(f"\n[INFO] Входных фактов: {len(facts)}")
    
    # Построение рёбер
    edges, rejected = build_edges_from_facts(facts)
    
    # Запись сырых рёбер
    RAW_OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(RAW_OUTPUT_FILE, "w", encoding="utf-8") as f:
        for edge in edges:
            f.write(json.dumps(edge, ensure_ascii=False) + "\n")
    
    # Запись стерильных рёбер (то же самое для калибровки)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for edge in edges:
            f.write(json.dumps(edge, ensure_ascii=False) + "\n")
    
    # Вывод статистики
    print(f"\n{'─' * 60}")
    print(f"[OK] M3 Калибровка завершена:")
    print(f"  Входных фактов:     {len(facts)}")
    print(f"  Рёбер создано:      {len(edges)}")
    print(f"  Отклонено:          {len(rejected)}")
    
    if rejected:
        print(f"\n  Отклонённые:")
        for r in rejected:
            print(f"    {r.get('source', '?')} → {r.get('target', '?')} ({r.get('reason', '?')})")
    
    print(f"\n  Сохранено:")
    print(f"    Сырые: {RAW_OUTPUT_FILE.name}")
    print(f"    Стерильные: {OUTPUT_FILE.name}")
    print(f"{'─' * 60}")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
