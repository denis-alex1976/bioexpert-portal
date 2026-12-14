# migrate_ontology_v4.py (v3.0_FINAL_ALL_35)
import json
import sys
import io
import os
import gzip
import time
import logging
import shutil
import datetime
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# ENV-конфигурация
MIGRATION_BATCH_SIZE = int(os.environ.get("MIGRATION_BATCH_SIZE", "100"))
MIGRATION_MAX_WORKERS = int(os.environ.get("MIGRATION_MAX_WORKERS", "4"))
MIGRATION_COMPRESS_BACKUP = os.environ.get("MIGRATION_COMPRESS_BACKUP", "1") == "1"
MIGRATION_INTERACTIVE = os.environ.get("MIGRATION_INTERACTIVE", "0") == "1"

def setup_logging(base_dir: Path) -> logging.Logger:
    log_file = base_dir / "migrate_v4.log"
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

def check_disk_space(path: Path, required_mb: int = 100) -> bool:
    if os.name == 'nt':
        import ctypes
        free_bytes = ctypes.c_ulonglong(0)
        ctypes.windll.kernel32.GetDiskFreeSpaceExW(str(path.anchor), None, None, ctypes.byref(free_bytes))
        free_mb = free_bytes.value / (1024 * 1024)
    else:
        stat = os.statvfs(path)
        free_mb = (stat.f_bavail * stat.f_frsize) / (1024 * 1024)
    return free_mb > required_mb

def create_backup(source: Path, backup_dir: Path, version: str, compress: bool = True) -> Optional[Path]:
    backup_dir.mkdir(exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    
    if compress:
        backup_path = backup_dir / f"ontology_{version}_{timestamp}.json.gz"
        with open(source, "rb") as f_in, gzip.open(backup_path, "wb") as f_out:
            f_out.write(f_in.read())
    else:
        backup_path = backup_dir / f"ontology_{version}_{timestamp}.json"
        shutil.copy2(source, backup_path)
    
    return backup_path

def validate_entity(canonical: str, meta: Any, entities: Dict, now: str) -> Tuple[str, Optional[Dict], str]:
    """Валидирует одну сущность. Возвращает (статус, обновлённая_meta, ошибка)."""
    try:
        if not isinstance(meta, dict):
            return "error", None, "не dict"
        
        if "usage_count" in meta and "quarantine" in meta:
            return "skip", meta, ""
        
        existing_usage = meta.get("usage_count", 0)
        if not isinstance(existing_usage, int):
            existing_usage = 0
        
        existing_last_used = meta.get("last_used", None)
        if existing_last_used is not None and not isinstance(existing_last_used, str):
            existing_last_used = None
        
        existing_first_seen = meta.get("first_seen", None)
        if existing_first_seen is None:
            existing_first_seen = now
        
        related = meta.get("related_entities", [])
        if not isinstance(related, list):
            related = []
        related = [r for r in related if r != canonical and r in entities]
        
        replaced_by = meta.get("replaced_by", None)
        if replaced_by is not None and replaced_by not in entities:
            replaced_by = None
        
        examples = meta.get("examples", [])
        if not isinstance(examples, list):
            examples = []
        
        description = meta.get("description", "")
        if not isinstance(description, str):
            description = ""
        if len(description) > 500:
            description = description[:500]
        
        meta["usage_count"] = existing_usage
        meta["total_uses"] = meta.get("total_uses", existing_usage)
        meta["last_used"] = existing_last_used
        meta["first_seen"] = existing_first_seen
        meta["quarantine"] = meta.get("quarantine", False)
        meta["approved"] = meta.get("approved", True)
        meta["success_rate"] = meta.get("success_rate", 0.0)
        meta["related_entities"] = related
        meta["deprecated"] = meta.get("deprecated", False)
        meta["replaced_by"] = replaced_by
        meta["description"] = description
        meta["examples"] = examples
        
        return "migrated", meta, ""
    except Exception as e:
        return "error", None, str(e)

def migrate():
    start_time = time.time()
    BASE_DIR = Path(__file__).parent.resolve()
    logger = setup_logging(BASE_DIR)
    
    ontology_path = BASE_DIR / "ontology_entities.json"
    backup_dir = BASE_DIR / "ontology_backups"
    
    if not ontology_path.exists():
        logger.error(f"Онтология не найдена")
        return
    
    if not check_disk_space(ontology_path):
        logger.error("Недостаточно места")
        return
    
    try:
        with open(ontology_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        logger.error(f"Онтология повреждена: {e}")
        return
    
    if "ontology_meta" not in data:
        logger.error("Нет ontology_meta")
        return
    
    # Обработка старого формата (строка вместо dict)
    if isinstance(data["ontology_meta"], str):
        logger.info("Обнаружен старый формат ontology_meta (строка). Конвертирую...")
        data["ontology_meta"] = {
            "version": "1.0",
            "created": "2024-01-15T10:00:00Z",
            "last_updated": datetime.datetime.now().isoformat(),
            "changelog": []
        }
    
    current_version = data["ontology_meta"].get("version", "0")
    
    # Поддержка миграции из v1 и v2
    if current_version in ["1.0", "2.0"]:
        logger.info(f"Обнаружена v{current_version}, конвертирую в v3.0...")
        entities = data.get("entities", {})
        for canonical, meta in entities.items():
            if not isinstance(meta, dict):
                continue
            # Старый формат: synonyms = list
            old_synonyms = meta.get("synonyms", [])
            if isinstance(old_synonyms, list):
                ru_syns = [s for s in old_synonyms if any(c in s.lower() for c in 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя')]
                en_syns = [s for s in old_synonyms if any(c in s.lower() for c in 'abcdefghijklmnopqrstuvwxyz')]
                if not ru_syns:
                    ru_syns = old_synonyms
                meta["aliases"] = {"ru": ru_syns, "en": en_syns}
            else:
                meta["aliases"] = {"ru": [], "en": []}
            
            if "canonical" not in meta:
                meta["canonical"] = {"ru": canonical, "en": ""}
        current_version = "3.0"
    
    if current_version != "3.0":
        logger.error(f"Ожидалась 3.0, получена {current_version}")
        return
    
    if "changelog" not in data["ontology_meta"]:
        data["ontology_meta"]["changelog"] = []
    elif not isinstance(data["ontology_meta"]["changelog"], list):
        data["ontology_meta"]["changelog"] = []
    
    entities = data.get("entities", {})
    if not entities:
        logger.error("Нет сущностей")
        return
    
    if MIGRATION_INTERACTIVE:
        print(f"Мигрировать {len(entities)} сущностей? [y/N]: ", end="")
        answer = input().lower().strip()
        if answer not in ["y", "yes", "д", "да"]:
            logger.info("Отменено пользователем")
            return
    
    backup_path = create_backup(ontology_path, backup_dir, "v3", MIGRATION_COMPRESS_BACKUP)
    logger.info(f"Backup: {backup_path.name}")
    
    now = datetime.datetime.now().isoformat()
    logger.info(f"Миграция {len(entities)} сущностей...")
    
    migrated = []
    skipped = []
    errors = {}
    
    # Пакетная обработка с прогрессом
    entity_items = list(entities.items())
    total_batches = (len(entity_items) + MIGRATION_BATCH_SIZE - 1) // MIGRATION_BATCH_SIZE
    
    for batch_idx in range(0, len(entity_items), MIGRATION_BATCH_SIZE):
        batch = entity_items[batch_idx:batch_idx + MIGRATION_BATCH_SIZE]
        batch_num = batch_idx // MIGRATION_BATCH_SIZE + 1
        
        # Параллельная валидация внутри батча
        with ThreadPoolExecutor(max_workers=MIGRATION_MAX_WORKERS) as executor:
            futures = {
                executor.submit(validate_entity, canonical, meta, entities, now): canonical
                for canonical, meta in batch
            }
            
            for future in as_completed(futures):
                canonical = futures[future]
                status, updated_meta, error = future.result()
                
                if status == "migrated":
                    entities[canonical] = updated_meta
                    migrated.append(canonical)
                elif status == "skip":
                    skipped.append(canonical)
                else:
                    errors[canonical] = error
        
        # Прогресс
        pct = round(batch_num / total_batches * 100, 1)
        elapsed = time.time() - start_time
        speed = len(migrated) / elapsed if elapsed > 0 else 0
        print(f"[PROGRESS] Батч {batch_num}/{total_batches} ({pct}%) | Мигрировано: {len(migrated)} | Скорость: {speed:.1f} сущ/сек")
    
    # Обновление метаданных
    data["ontology_meta"]["version"] = "4.0"
    data["ontology_meta"]["last_updated"] = now
    data["ontology_meta"]["changelog"].append({
        "version": "4.0",
        "date": now,
        "changes": [
            "Добавлены usage_count, total_uses, last_used",
            "Добавлены quarantine, approved",
            "Добавлены success_rate, related_entities",
            "Добавлены deprecated, replaced_by",
            "Добавлены description, examples",
            "Добавлен _index"
        ]
    })
    
    if "_meta" not in data:
        data["_meta"] = {"migration_history": []}
    data["_meta"]["migration_history"].append({
        "from": "3.0",
        "to": "4.0",
        "date": now,
        "migrated_count": len(migrated),
        "skipped_count": len(skipped),
        "errors_count": len(errors)
    })
    
    # Создание _index
    by_level = {}
    for canonical, meta in entities.items():
        level = meta.get("level", "molecular")
        if level not in by_level:
            by_level[level] = []
        by_level[level].append(canonical)
    
    data["_index"] = {
        "by_level": by_level,
        "synonym_to_canonical": {},
        "total_entities": len(entities)
    }
    
    # Атомарная запись
    fd, tmp_path = tempfile.mkstemp(suffix=".tmp", dir=ontology_path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, ontology_path)
        logger.info("Онтология v4.0 сохранена")
    except Exception as e:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        logger.error(f"Ошибка записи: {e}")
        # Откат
        if backup_path.exists():
            if backup_path.suffix == ".gz":
                with gzip.open(backup_path, "rb") as f_in, open(ontology_path, "wb") as f_out:
                    f_out.write(f_in.read())
            else:
                shutil.copy2(backup_path, ontology_path)
            logger.error("Откат из backup")
        return
    
    # Валидация
    try:
        with open(ontology_path, "r", encoding="utf-8") as f:
            json.load(f)
    except json.JSONDecodeError:
        if backup_path.exists():
            if backup_path.suffix == ".gz":
                with gzip.open(backup_path, "rb") as f_in, open(ontology_path, "wb") as f_out:
                    f_out.write(f_in.read())
            else:
                shutil.copy2(backup_path, ontology_path)
            logger.error("Откат из backup")
        return
    
    elapsed = round(time.time() - start_time, 2)
    quality = round(len(migrated) / len(entities) * 100, 1) if entities else 0
    
    audit = {
        "summary": {
            "total": len(entities),
            "migrated": len(migrated),
            "skipped": len(skipped),
            "errors": len(errors),
            "quality_pct": quality,
            "elapsed_time_sec": elapsed,
            "entities_per_sec": round(len(migrated) / elapsed, 1) if elapsed > 0 else 0,
            "version_from": "3.0",
            "version_to": "4.0",
            "backup_file": backup_path.name
        },
        "migrated_entities": migrated,
        "skipped_entities": skipped,
        "errors": errors
    }
    
    audit_path = BASE_DIR / "аудит_migration_v4.json"
    with open(audit_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    
    logger.info(f"Миграция: {len(migrated)} ок, {len(skipped)} пропущено, {len(errors)} ошибок")
    print(f"\n[PASS] МИГРАЦИЯ v4.0:")
    print(f"  Всего: {len(entities)}")
    print(f"  Мигрировано: {len(migrated)}")
    print(f"  Пропущено: {len(skipped)}")
    print(f"  Ошибок: {len(errors)}")
    print(f"  Качество: {quality}%")
    print(f"  Время: {elapsed} сек")
    print(f"  Скорость: {round(len(migrated)/elapsed, 1) if elapsed > 0 else 0} сущ/сек")

if __name__ == "__main__":
    try:
        migrate()
    except KeyboardInterrupt:
        print("\n[INTERRUPT] Graceful shutdown...")
        sys.exit(0)
    except Exception as e:
        print(f"\n[FATAL] {e}")
        sys.exit(1)