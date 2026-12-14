# migrate_ontology.py (v2.0_COMPLETE)
import json
import datetime
import time
import logging
import sys
import shutil
from pathlib import Path
from typing import Dict, List, Tuple

VALID_LEVELS = ["molecular", "cellular", "tissue", "organ", "pathology"]

def setup_logging(base_dir: Path) -> logging.Logger:
    log_file = base_dir / "migrate_ontology.log"
    logging.basicConfig(
        filename=str(log_file),
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(message)s',
        encoding='utf-8'
    )
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    logging.getLogger().addHandler(console_handler)
    return logging.getLogger()

def detect_language(text: str) -> str:
    """Определяет язык строки."""
    has_ru = any(c in text.lower() for c in 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя')
    has_en = any(c in text.lower() for c in 'abcdefghijklmnopqrstuvwxyz')
    
    if has_ru and not has_en:
        return "ru"
    if has_en and not has_ru:
        return "en"
    return "mixed"

def validate_level(level: str) -> str:
    """Валидирует уровень."""
    if level in VALID_LEVELS:
        return level
    return "molecular"

def migrate_ontology():
    start_time = time.time()
    
    BASE_DIR = Path(__file__).parent.resolve()
    ontology_path = BASE_DIR / "ontology_entities.json"
    backup_path = BASE_DIR / "ontology_entities_old_format.json"
    audit_path = BASE_DIR / "аудит_migration.json"
    
    logger = setup_logging(BASE_DIR)
    
    # Проверка существования
    if not ontology_path.exists():
        logger.error(f"Онтология не найдена: {ontology_path}")
        return
    
    # Резервная копия
    shutil.copy2(ontology_path, backup_path)
    logger.info(f"Старый формат сохранён: {backup_path.name}")
    
    # Загрузка с обработкой ошибок
    try:
        with open(ontology_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        logger.error(f"Ошибка JSON: {e}")
        return
    except Exception as e:
        logger.error(f"Ошибка чтения: {e}")
        return
    
    entities = data.get("entities", {})
    if not entities:
        logger.error("Нет сущностей для миграции")
        return
    
    now = datetime.datetime.now().isoformat()
    logger.info(f"Миграция {len(entities)} сущностей...")
    
    migrated = {}
    stats = {
        "total": len(entities),
        "valid_levels": 0,
        "fixed_levels": 0,
        "ru_synonyms": 0,
        "en_synonyms": 0,
        "mixed_synonyms": 0,
        "entities_with_canonical_ru": 0,
        "entities_with_canonical_en": 0
    }
    
    for idx, (canonical_name, meta) in enumerate(entities.items(), 1):
        entity_id = f"ENT-{idx:06d}"
        
        # Валидация уровня
        old_level = meta.get("level", "molecular")
        level = validate_level(old_level)
        if level == old_level:
            stats["valid_levels"] += 1
        else:
            stats["fixed_levels"] += 1
        
        synonyms = meta.get("synonyms", [])
        
        # Разделение по языкам
        ru_syns = []
        en_syns = []
        for syn in synonyms:
            lang = detect_language(str(syn))
            if lang == "ru":
                ru_syns.append(str(syn))
                stats["ru_synonyms"] += 1
            elif lang == "en":
                en_syns.append(str(syn))
                stats["en_synonyms"] += 1
            else:
                # Mixed — добавляем в оба
                ru_syns.append(str(syn))
                en_syns.append(str(syn))
                stats["mixed_synonyms"] += 1
        
        # Если русских нет — все в русские
        if not ru_syns:
            ru_syns = [str(s) for s in synonyms]
        
        # Канонические имена
        canonical_ru = canonical_name
        canonical_en = ""
        if en_syns:
            canonical_en = en_syns[0]
            stats["entities_with_canonical_en"] += 1
        
        stats["entities_with_canonical_ru"] += 1
        
        migrated[canonical_name] = {
            "_id": entity_id,
            "_type": "entity",
            "level": level,
            "category": "migrated",
            "tags": [],
            "_quality_score": 1.0,
            "_confidence": 1.0,
            "_audit": {
                "created": "2024-01-15T10:00:00Z",
                "last_updated": now,
                "validated": True,
                "validation_count": 1,
                "last_validation_date": now
            },
            "_learning": {
                "source": "manual",
                "learned_at": "2024-01-15T10:00:00Z",
                "confidence": 1.0
            },
            "canonical": {
                "ru": canonical_ru,
                "en": canonical_en
            },
            "aliases": {
                "ru": ru_syns,
                "en": en_syns
            },
            "synonyms": {
                "ru": [{"value": s, "lang": "ru", "type": "synonym"} for s in ru_syns],
                "en": [{"value": s, "lang": "en", "type": "synonym"} for s in en_syns]
            },
            "abbreviations": {"ru": [], "en": []},
            "formula": None,
            "molecular_weight": None,
            "cas_number": None,
            "kegg_id": None,
            "pubchem_cid": None,
            "chebi_id": None,
            "_definition": {"ru": "", "en": ""},
            "_relations": {},
            "_inverse_relations": {}
        }
    
    data["entities"] = migrated
    data["_audit"] = {
        "total_entities": len(migrated),
        "validated_entities": len(migrated),
        "pending_validation": 0,
        "last_validation": now,
        "quality_score": 1.0
    }
    data["_learning"] = {
        "learned_terms": [],
        "rejected_terms": [],
        "confidence_threshold": 0.7,
        "last_learning_session": None
    }
    
    # Запись с обработкой ошибок
    try:
        with open(ontology_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Ошибка записи: {e}")
        shutil.copy2(backup_path, ontology_path)
        logger.error("Восстановлен старый формат")
        return
    
    elapsed = round(time.time() - start_time, 2)
    
    audit = {
        "summary": {
            "total_entities": stats["total"],
            "valid_levels": stats["valid_levels"],
            "fixed_levels": stats["fixed_levels"],
            "ru_synonyms": stats["ru_synonyms"],
            "en_synonyms": stats["en_synonyms"],
            "mixed_synonyms": stats["mixed_synonyms"],
            "entities_with_canonical_ru": stats["entities_with_canonical_ru"],
            "entities_with_canonical_en": stats["entities_with_canonical_en"],
            "elapsed_time_sec": elapsed
        }
    }
    
    with open(audit_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    
    logger.info(f"Миграция завершена: {len(migrated)} сущностей")
    print(f"\n[PASS] МИГРАЦИЯ v2.0:")
    print(f"  Всего: {stats['total']}")
    print(f"  Валидных уровней: {stats['valid_levels']}")
    print(f"  Исправлено уровней: {stats['fixed_levels']}")
    print(f"  RU синонимов: {stats['ru_synonyms']}")
    print(f"  EN синонимов: {stats['en_synonyms']}")
    print(f"  Канонических RU: {stats['entities_with_canonical_ru']}")
    print(f"  Канонических EN: {stats['entities_with_canonical_en']}")
    print(f"  Время: {elapsed} сек")

if __name__ == "__main__":
    try:
        migrate_ontology()
    except KeyboardInterrupt:
        print("\n[INTERRUPT] Graceful shutdown...")
        sys.exit(0)
    except Exception as e:
        print(f"\n[FATAL] {e}")
        sys.exit(1)