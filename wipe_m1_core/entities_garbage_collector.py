# entities_garbage_collector.py (v1.0_FULL_GC_LOCKED)
import json
import os
import sys
import io
import time
import gzip
import shutil
import logging
import tempfile
import datetime
import signal
from pathlib import Path
from typing import Dict, List, Set, Tuple, Optional, Any

# Filelock: Windows / Linux
try:
    import msvcrt
    def acquire_file_lock(file_handle):
        file_handle.seek(0)
        msvcrt.locking(file_handle.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    def release_file_lock(file_handle):
        file_handle.seek(0)
        msvcrt.locking(file_handle.fileno(), msvcrt.LK_UNLCK, 1)
except ImportError:
    import fcntl
    def acquire_file_lock(file_handle):
        fcntl.flock(file_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    def release_file_lock(file_handle):
        fcntl.flock(file_handle.fileno(), fcntl.LOCK_UN)

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# Graceful shutdown
SHUTDOWN_REQUESTED = False

def signal_handler(signum, frame):
    global SHUTDOWN_REQUESTED
    SHUTDOWN_REQUESTED = True
    print("\n[SHUTDOWN] Получен сигнал завершения, завершаю...")

signal.signal(signal.SIGTERM, signal_handler)
signal.signal(signal.SIGINT, signal_handler)

def setup_logging(base_dir: Path) -> logging.Logger:
    log_file = base_dir / "entities_gc.log"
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

def load_json(path: Path) -> Optional[Dict]:
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None

def load_json_gz(path: Path) -> Optional[Dict]:
    if not path.exists():
        return None
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None

def validate_archive_structure(archive_data: Dict) -> bool:
    """Проверяет целостность архива."""
    if not isinstance(archive_data, dict):
        return False
    if "archived_entities" not in archive_data:
        return False
    if not isinstance(archive_data["archived_entities"], dict):
        return False
    if "metadata" not in archive_data:
        return False
    return True

def save_json_gz_atomic(path: Path, data: Any) -> bool:
    fd, tmp_path = tempfile.mkstemp(suffix=".tmp.gz", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            with gzip.GzipFile(fileobj=f, mode="wb") as gz:
                gz.write(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
        os.replace(tmp_path, path)
        return True
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        return False

def save_json_atomic(path: Path, data: Any) -> bool:
    fd, tmp_path = tempfile.mkstemp(suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
        return True
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        return False

def load_archive(base_dir: Path) -> Dict:
    gz_path = base_dir / "entities_archive.json.gz"
    if gz_path.exists():
        data = load_json_gz(gz_path)
        if data is not None and validate_archive_structure(data):
            return data
        print("[WARN] Архив повреждён или невалиден")
    
    json_path = base_dir / "entities_archive.json"
    if json_path.exists():
        data = load_json(json_path)
        if data is not None and validate_archive_structure(data):
            return data
        print("[WARN] JSON-архив повреждён или невалиден")
    
    return {"archived_entities": {}, "metadata": {"version": "1.0", "total_archived": 0, "total_restored": 0}}

def save_archive(base_dir: Path, archive_data: Dict) -> bool:
    gz_path = base_dir / "entities_archive.json.gz"
    return save_json_gz_atomic(gz_path, archive_data)

def backup_ontology(ontology_path: Path) -> Optional[Path]:
    if not ontology_path.exists():
        return None
    backup_path = ontology_path.with_suffix(".json.bak_gc")
    shutil.copy2(ontology_path, backup_path)
    return backup_path

def restore_ontology_from_backup(ontology_path: Path, backup_path: Path) -> bool:
    if not backup_path.exists():
        return False
    shutil.copy2(backup_path, ontology_path)
    return True

def validate_ontology_after_write(ontology_path: Path) -> bool:
    try:
        with open(ontology_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if "entities" not in data:
            return False
        if not isinstance(data["entities"], dict):
            return False
        return True
    except Exception:
        return False

def update_index(ontology: Dict) -> None:
    entities = ontology.get("entities", {})
    for i, canonical in enumerate(sorted(entities.keys()), 1):
        entities[canonical]["_index"] = i

def cleanup_related_entities(ontology: Dict, archived_canonical: str) -> int:
    cleaned = 0
    for canonical, meta in ontology.get("entities", {}).items():
        related = meta.get("related_entities", [])
        if isinstance(related, list) and archived_canonical in related:
            meta["related_entities"] = [r for r in related if r != archived_canonical]
            cleaned += 1
    return cleaned

def load_edges_usage(liver_dir: Path) -> Set[str]:
    """Загружает имена сущностей, используемых в рёбрах M3."""
    used_in_edges = set()
    edges_path = liver_dir / "рёбра_графа_печени_sterile.jsonl"
    if not edges_path.exists():
        return used_in_edges
    
    try:
        with open(edges_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    edge = json.loads(line)
                    src = edge.get("source", "").lower().strip()
                    tgt = edge.get("target", "").lower().strip()
                    if src:
                        used_in_edges.add(src)
                    if tgt:
                        used_in_edges.add(tgt)
    except Exception:
        pass
    
    return used_in_edges

def main():
    global SHUTDOWN_REQUESTED
    start_time = time.time()
    
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
    LIVER_DIR = LIVER_DIR.resolve()
    logger = setup_logging(BASE_DIR)
    
    # ENV-параметры
    GC_DAYS_THRESHOLD = int(os.environ.get("GC_DAYS_THRESHOLD", "30"))
    GC_DRY_RUN = os.environ.get("GC_DRY_RUN", "true").lower() == "true"
    GC_INTERACTIVE = os.environ.get("GC_INTERACTIVE", "0") == "1"
    GC_MIN_USAGE = int(os.environ.get("GC_MIN_USAGE", "0"))
    GC_NOTIFY_THRESHOLD = int(os.environ.get("GC_NOTIFY_THRESHOLD", "10"))
    GC_BATCH_SIZE = int(os.environ.get("GC_BATCH_SIZE", "100"))
    
    ontology_path = BASE_DIR / "ontology_entities.json"
    archive_path_gz = BASE_DIR / "entities_archive.json.gz"
    audit_path = BASE_DIR / "аудит_entities_gc.json"
    lock_path = BASE_DIR / "entities_gc.lock"
    
    if not ontology_path.exists():
        logger.error("Онтология не найдена")
        return
    
    # Filelock
    lock_file = open(lock_path, "w", encoding="utf-8")
    try:
        acquire_file_lock(lock_file)
        lock_file.write(str(os.getpid()))
        lock_file.flush()
    except Exception:
        print("[FAIL] Другой процесс уже работает с онтологией")
        lock_file.close()
        return
    
    try:
        # Загрузка онтологии
        try:
            with open(ontology_path, "r", encoding="utf-8") as f:
                ontology = json.load(f)
        except json.JSONDecodeError as e:
            logger.error(f"Онтология повреждена: {e}")
            return
        
        entities = ontology.get("entities", {})
        if not entities:
            logger.info("Онтология пуста")
            return
        
        # Загрузка архива
        archive_data = load_archive(BASE_DIR)
        archived_entities = archive_data.get("archived_entities", {})
        
        # Загрузка сущностей из рёбер M3
        used_in_edges = load_edges_usage(LIVER_DIR)
        logger.info(f"[GC] Сущностей в рёбрах M3: {len(used_in_edges)}")
        
        # Текущая дата
        now = datetime.datetime.now()
        now_iso = now.isoformat()
        threshold_date = now - datetime.timedelta(days=GC_DAYS_THRESHOLD)
        threshold_iso = threshold_date.isoformat()
        
        logger.info(f"[GC] Порог: {GC_DAYS_THRESHOLD} дней (до {threshold_iso})")
        logger.info(f"[GC] Dry-Run: {GC_DRY_RUN}")
        logger.info(f"[GC] Интерактив: {GC_INTERACTIVE}")
        logger.info(f"[GC] Мин. использований: {GC_MIN_USAGE}")
        
        to_archive = []
        to_deprecate = []
        kept_due_to_edges = 0
        skipped_fresh = 0
        skipped_used = 0
        
        # Анализ сущностей
        for canonical, meta in sorted(entities.items()):
            if SHUTDOWN_REQUESTED:
                break
            
            usage_count = meta.get("usage_count", 0)
            total_uses = meta.get("total_uses", 0)
            last_used = meta.get("last_used", None)
            quarantine = meta.get("quarantine", False)
            first_seen = meta.get("first_seen", now_iso)
            deprecated = meta.get("deprecated", False)
            
            if deprecated:
                continue
            
            if not canonical or not isinstance(meta, dict):
                continue
            
            # Проверка использования в рёбрах M3
            if canonical.lower() in used_in_edges:
                kept_due_to_edges += 1
                meta["kept_due_to_edges"] = True
                continue
            
            is_old = False
            if last_used:
                try:
                    last_used_dt = datetime.datetime.fromisoformat(last_used)
                    if last_used_dt < threshold_date:
                        is_old = True
                except ValueError:
                    is_old = True
            else:
                try:
                    first_seen_dt = datetime.datetime.fromisoformat(first_seen)
                    if first_seen_dt < threshold_date:
                        is_old = True
                except ValueError:
                    is_old = True
            
            if not is_old:
                skipped_fresh += 1
                continue
            
            if total_uses > GC_MIN_USAGE:
                skipped_used += 1
                continue
            
            if quarantine:
                to_archive.append(canonical)
            else:
                to_deprecate.append(canonical)
        
        logger.info(f"[GC] К архивированию (карантин): {len(to_archive)}")
        logger.info(f"[GC] К deprecated: {len(to_deprecate)}")
        logger.info(f"[GC] Пропущено (используются в рёбрах): {kept_due_to_edges}")
        logger.info(f"[GC] Пропущено (свежие): {skipped_fresh}")
        logger.info(f"[GC] Пропущено (используемые): {skipped_used}")
        
        if GC_INTERACTIVE and (to_archive or to_deprecate):
            print(f"\n[GC] Будут затронуты {len(to_archive)} + {len(to_deprecate)} сущностей.")
            response = input("Продолжить? (y/n): ").strip().lower()
            if response != "y":
                logger.info("Операция отменена пользователем")
                return
        
        if GC_DRY_RUN:
            logger.info("[GC] DRY-RUN: изменения не применяются")
            print(f"\n[GC] DRY-RUN отчёт:")
            print(f"  Архивировать: {len(to_archive)}")
            print(f"  Deprecated: {len(to_deprecate)}")
            print(f"  Пропущено (в рёбрах): {kept_due_to_edges}")
            print(f"  Пропущено (свежие): {skipped_fresh}")
            print(f"  Пропущено (используемые): {skipped_used}")
            
            audit = {
                "summary": {
                    "mode": "DRY_RUN",
                    "to_archive": len(to_archive),
                    "to_deprecate": len(to_deprecate),
                    "kept_due_to_edges": kept_due_to_edges,
                    "skipped_fresh": skipped_fresh,
                    "skipped_used": skipped_used,
                    "days_threshold": GC_DAYS_THRESHOLD,
                    "min_usage": GC_MIN_USAGE,
                    "elapsed_time_sec": round(time.time() - start_time, 2)
                },
                "to_archive_list": to_archive,
                "to_deprecate_list": to_deprecate,
                "timestamp": now_iso
            }
            save_json_atomic(audit_path, audit)
            return
        
        if not to_archive and not to_deprecate:
            logger.info("Нет сущностей для очистки")
            return
        
        # Backup
        backup_path = backup_ontology(ontology_path)
        if not backup_path:
            logger.error("Не удалось создать backup")
            return
        logger.info(f"[GC] Backup создан: {backup_path.name}")
        
        archived_count = 0
        deprecated_count = 0
        cleaned_relations = 0
        archived_list = []
        
        all_to_process = to_archive + to_deprecate
        for batch_start in range(0, len(all_to_process), GC_BATCH_SIZE):
            if SHUTDOWN_REQUESTED:
                break
            
            batch = all_to_process[batch_start:batch_start + GC_BATCH_SIZE]
            
            for canonical in batch:
                if canonical not in entities:
                    continue
                
                meta = entities[canonical]
                
                if canonical in to_archive:
                    if canonical in archived_entities:
                        logger.warning(f"Дубликат архива: {canonical}, пропускаю")
                        continue
                    
                    # Архивация с restored_at
                    archived_entities[canonical] = {
                        **meta,
                        "archived_at": now_iso,
                        "archive_reason": "quarantine_expired",
                        "days_without_use": GC_DAYS_THRESHOLD,
                        "restored_at": None
                    }
                    
                    cleaned = cleanup_related_entities(ontology, canonical)
                    cleaned_relations += cleaned
                    
                    del entities[canonical]
                    archived_count += 1
                    archived_list.append(canonical)
                else:
                    meta["deprecated"] = True
                    meta["replaced_by"] = None
                    meta["deprecated_at"] = now_iso
                    meta["deprecated_reason"] = "unused_30_days"
                    deprecated_count += 1
            
            pct = round((batch_start + len(batch)) / len(all_to_process) * 100, 1)
            print(f"[PROGRESS] {batch_start + len(batch)}/{len(all_to_process)} ({pct}%)")
        
        # Обновление _index
        update_index(ontology)
        
        if not save_json_atomic(ontology_path, ontology):
            logger.error("Ошибка записи онтологии, восстанавливаю из backup...")
            restore_ontology_from_backup(ontology_path, backup_path)
            return
        
        if not validate_ontology_after_write(ontology_path):
            logger.error("Онтология повреждена после записи, восстанавливаю из backup...")
            restore_ontology_from_backup(ontology_path, backup_path)
            return
        
        archive_data["archived_entities"] = archived_entities
        archive_data["metadata"] = {
            "version": "1.0",
            "total_archived": len(archived_entities),
            "total_restored": archive_data.get("metadata", {}).get("total_restored", 0),
            "last_archived_at": now_iso
        }
        
        if not save_archive(BASE_DIR, archive_data):
            logger.error("Ошибка сохранения архива")
        
        # Очистка кеша валидатора (если доступен)
        try:
            from ontology_validator import OntologyValidator
            validator = OntologyValidator(BASE_DIR)
            validator.invalidate_cache()
            logger.info("[GC] Кеш валидатора очищен")
        except Exception:
            logger.info("[GC] Валидатор недоступен, кеш не очищен")
        
        update_index(ontology)
        save_json_atomic(ontology_path, ontology)
        
        if archived_count >= GC_NOTIFY_THRESHOLD:
            logger.warning(f"[NOTIFY] Массовая очистка: {archived_count} сущностей архивировано")
            print(f"\n[NOTIFY] ВНИМАНИЕ: {archived_count} сущностей архивировано!")
        
        elapsed = round(time.time() - start_time, 2)
        audit = {
            "summary": {
                "mode": "REAL",
                "archived": archived_count,
                "deprecated": deprecated_count,
                "kept_due_to_edges": kept_due_to_edges,
                "skipped_fresh": skipped_fresh,
                "skipped_used": skipped_used,
                "cleaned_relations": cleaned_relations,
                "days_threshold": GC_DAYS_THRESHOLD,
                "min_usage": GC_MIN_USAGE,
                "elapsed_time_sec": elapsed,
                "backup_path": str(backup_path),
                "archive_size": os.path.getsize(archive_path_gz) if archive_path_gz.exists() else 0
            },
            "archived_entities": archived_list,
            "deprecated_entities": to_deprecate,
            "timestamp": now_iso
        }
        save_json_atomic(audit_path, audit)
        
        print(f"\n{'=' * 60}")
        print(f"[PASS] GARBAGE COLLECTOR v1.0 (LOCKED):")
        print(f"  Архивировано: {archived_count}")
        print(f"  Deprecated: {deprecated_count}")
        print(f"  Пропущено (в рёбрах): {kept_due_to_edges}")
        print(f"  Пропущено (свежие): {skipped_fresh}")
        print(f"  Пропущено (используемые): {skipped_used}")
        print(f"  Очищено связей: {cleaned_relations}")
        print(f"  Время: {elapsed} сек")
        print(f"  Backup: {backup_path.name}")
        print(f"{'=' * 60}")
        
        logger.info(f"[GC] Завершено. Время: {elapsed} сек")
    
    finally:
        release_file_lock(lock_file)
        lock_file.close()
        if lock_path.exists():
            lock_path.unlink()
        
        if SHUTDOWN_REQUESTED:
            print("[SHUTDOWN] Завершено корректно")
            sys.exit(0)

if __name__ == "__main__":
    main()