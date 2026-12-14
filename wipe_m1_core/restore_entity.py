# restore_entity.py (v2.0_FULL_RESTORE_LOCKED)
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
import fnmatch
import signal
from pathlib import Path
from typing import Dict, List, Optional, Any

# Filelock: Windows / Linux
try:
    import msvcrt
    def acquire_file_lock(file_handle):
        """Блокировка для Windows."""
        file_handle.seek(0)
        msvcrt.locking(file_handle.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    def release_file_lock(file_handle):
        file_handle.seek(0)
        msvcrt.locking(file_handle.fileno(), msvcrt.LK_UNLCK, 1)
except ImportError:
    import fcntl
    def acquire_file_lock(file_handle):
        """Блокировка для Linux."""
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
    log_file = base_dir / "restore_entity.log"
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
    if not isinstance(archive_data["metadata"], dict):
        return False
    return True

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

def save_json_gz_atomic(path: Path, data: Dict) -> bool:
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

def save_json_atomic(path: Path, data: Dict) -> bool:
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

def backup_ontology_gz(ontology_path: Path) -> Optional[Path]:
    if not ontology_path.exists():
        return None
    backup_path = ontology_path.with_suffix(".json.bak_restore.gz")
    try:
        with open(ontology_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        with gzip.open(backup_path, "wt", encoding="utf-8") as gz:
            json.dump(data, gz, ensure_ascii=False, indent=2)
        return backup_path
    except Exception:
        return None

def restore_from_backup(ontology_path: Path, backup_path: Path) -> bool:
    if not backup_path.exists():
        return False
    try:
        with gzip.open(backup_path, "rt", encoding="utf-8") as gz:
            data = json.load(gz)
        save_json_atomic(ontology_path, data)
        return True
    except Exception:
        return False

def validate_ontology(path: Path) -> bool:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if "entities" not in data:
            return False
        if not isinstance(data["entities"], dict):
            return False
        return True
    except Exception:
        return False

def check_disk_space(path: Path, required_bytes: int) -> bool:
    try:
        stat = os.statvfs(path.parent)
        free_bytes = stat.f_bavail * stat.f_frsize
        return free_bytes > required_bytes
    except Exception:
        return True

def update_index(ontology: Dict) -> None:
    entities = ontology.get("entities", {})
    for i, canonical in enumerate(sorted(entities.keys()), 1):
        entities[canonical]["_index"] = i

def clean_name(name: str) -> str:
    return name.lower().strip()

def find_matches(archived_entities: Dict, pattern: str) -> List[str]:
    if "*" in pattern or "?" in pattern:
        return [name for name in archived_entities.keys() if fnmatch.fnmatch(clean_name(name), clean_name(pattern))]
    else:
        return [name for name in archived_entities.keys() if clean_name(name) == clean_name(pattern)]

def main():
    global SHUTDOWN_REQUESTED
    start_time = time.time()
    
    BASE_DIR = Path(__file__).parent.resolve()
    logger = setup_logging(BASE_DIR)
    
    ontology_path = BASE_DIR / "ontology_entities.json"
    archive_path_gz = BASE_DIR / "entities_archive.json.gz"
    audit_path = BASE_DIR / "аудит_restore_entity.json"
    lock_path = BASE_DIR / "restore_entity.lock"
    
    if len(sys.argv) < 2:
        print("[USAGE] python restore_entity.py <имя_сущности> [--dry-run] [--interactive]")
        print("[USAGE] python restore_entity.py --list")
        print("[USAGE] python restore_entity.py --all [--dry-run] [--interactive]")
        print("[USAGE] python restore_entity.py --restore \"глюк*\" [--dry-run]")
        return
    
    arg = sys.argv[1].strip()
    dry_run = "--dry-run" in sys.argv
    interactive = "--interactive" in sys.argv
    
    if not ontology_path.exists():
        logger.error("Онтология не найдена")
        print("[FAIL] Онтология не найдена")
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
        # Загрузка архива
        archive_data = load_archive(BASE_DIR)
        archived_entities = archive_data.get("archived_entities", {})
        
        if not archived_entities:
            print("[INFO] Архив пуст")
            return
        
        if arg == "--list":
            print(f"\n[ARCHIVE] Сущностей в архиве: {len(archived_entities)}")
            print(f"[ARCHIVE] Всего восстановлено: {archive_data.get('metadata', {}).get('total_restored', 0)}")
            for name, meta in sorted(archived_entities.items()):
                archived_at = meta.get("archived_at", "неизвестно")
                reason = meta.get("archive_reason", "неизвестно")
                print(f"  - {name} | {archived_at} | {reason}")
            return
        
        # Загрузка онтологии
        try:
            with open(ontology_path, "r", encoding="utf-8") as f:
                ontology = json.load(f)
        except json.JSONDecodeError as e:
            logger.error(f"Онтология повреждена: {e}")
            return
        
        entities = ontology.get("entities", {})
        
        # Определяем сущности к восстановлению
        to_restore = []
        duplicates_count = 0
        
        if arg == "--all":
            for name in archived_entities.keys():
                if name in entities:
                    duplicates_count += 1
                    logger.warning(f"Дубликат: {name} уже существует в онтологии")
                else:
                    to_restore.append(name)
        elif arg == "--restore":
            if len(sys.argv) < 3:
                print("[USAGE] --restore <pattern>")
                return
            pattern = sys.argv[2]
            matches = find_matches(archived_entities, pattern)
            for name in matches:
                if name in entities:
                    duplicates_count += 1
                    logger.warning(f"Дубликат: {name} уже существует в онтологии")
                else:
                    to_restore.append(name)
        else:
            matches = find_matches(archived_entities, arg)
            for name in matches:
                if name in entities:
                    duplicates_count += 1
                    logger.warning(f"Дубликат: {name} уже существует в онтологии")
                else:
                    to_restore.append(name)
        
        if not to_restore:
            print("[INFO] Нечего восстанавливать")
            if duplicates_count > 0:
                print(f"[INFO] Пропущено дубликатов: {duplicates_count}")
            return
        
        print(f"\n[RESTORE] К восстановлению: {len(to_restore)}")
        print(f"[RESTORE] Дубликатов пропущено: {duplicates_count}")
        for name in to_restore[:20]:
            print(f"  - {name}")
        if len(to_restore) > 20:
            print(f"  ... и ещё {len(to_restore) - 20}")
        
        if dry_run:
            print("\n[DRY-RUN] Изменения не применяются")
            audit = {
                "summary": {
                    "mode": "DRY_RUN",
                    "to_restore": len(to_restore),
                    "restored": 0,
                    "duplicates_skipped": duplicates_count,
                    "elapsed_time_sec": round(time.time() - start_time, 2)
                },
                "to_restore_list": to_restore,
                "timestamp": datetime.datetime.now().isoformat()
            }
            save_json_atomic(audit_path, audit)
            return
        
        if interactive:
            response = input("Продолжить? (y/n): ").strip().lower()
            if response != "y":
                logger.info("Операция отменена пользователем")
                return
        
        required_bytes = sum(len(json.dumps(archived_entities.get(name, {})).encode("utf-8")) for name in to_restore)
        if not check_disk_space(ontology_path, required_bytes * 2):
            logger.error("Недостаточно места на диске")
            return
        
        backup_path = backup_ontology_gz(ontology_path)
        if not backup_path:
            logger.error("Не удалось создать backup")
            return
        logger.info(f"[BACKUP] Создан: {backup_path.name}")
        
        restored_count = 0
        restored_list = []
        renamed_list = []
        now_iso = datetime.datetime.now().isoformat()
        now_stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        
        for name in to_restore:
            if SHUTDOWN_REQUESTED:
                logger.info("Graceful shutdown: прерываю восстановление")
                break
            
            if name not in archived_entities:
                continue
            
            meta = archived_entities[name]
            
            # Проверка на конфликт имени (повторная, на случай параллельного изменения)
            final_name = name
            if name in entities:
                # Восстановление с новым ID
                final_name = f"{name}_restored_{now_stamp}"
                logger.warning(f"Конфликт: {name} существует. Восстанавливаю как {final_name}")
                renamed_list.append({"original": name, "restored_as": final_name})
            
            meta["quarantine"] = True
            meta["approved"] = False
            meta["usage_count"] = 0
            meta["total_uses"] = 0
            meta["last_used"] = None
            meta["restored_at"] = now_iso
            meta["restored_from"] = "archive"
            
            # Восстановление related_entities
            related = meta.get("related_entities", [])
            if isinstance(related, list):
                for rel in related:
                    if rel in entities:
                        rel_meta = entities[rel]
                        rel_related = rel_meta.get("related_entities", [])
                        if isinstance(rel_related, list) and final_name not in rel_related:
                            rel_related.append(final_name)
            
            entities[final_name] = meta
            del archived_entities[name]
            restored_count += 1
            restored_list.append(final_name)
            logger.info(f"Восстановлена: {final_name}")
        
        # Обновление _index
        update_index(ontology)
        
        # Атомарная запись
        if not save_json_atomic(ontology_path, ontology):
            logger.error("Ошибка записи, откат из backup...")
            restore_from_backup(ontology_path, backup_path)
            return
        
        # Валидация после записи
        if not validate_ontology(ontology_path):
            logger.error("Онтология повреждена после записи, откат из backup...")
            restore_from_backup(ontology_path, backup_path)
            return
        
        # Обновление архива
        archive_data["archived_entities"] = archived_entities
        metadata = archive_data.get("metadata", {})
        metadata["total_archived"] = len(archived_entities)
        metadata["total_restored"] = metadata.get("total_restored", 0) + restored_count
        metadata["last_restored_at"] = now_iso
        archive_data["metadata"] = metadata
        
        if not save_json_gz_atomic(archive_path_gz, archive_data):
            logger.warning("Ошибка сохранения архива")
        
        # Аудит
        elapsed = round(time.time() - start_time, 2)
        audit = {
            "summary": {
                "mode": "REAL",
                "restored": restored_count,
                "to_restore": len(to_restore),
                "duplicates_skipped": duplicates_count,
                "renamed": len(renamed_list),
                "elapsed_time_sec": elapsed,
                "backup_path": str(backup_path)
            },
            "restored_entities": restored_list,
            "renamed_entities": renamed_list,
            "timestamp": now_iso
        }
        save_json_atomic(audit_path, audit)
        
        print(f"\n{'=' * 60}")
        print(f"[PASS] ВОССТАНОВЛЕНИЕ v2.0:")
        print(f"  Восстановлено: {restored_count}")
        print(f"  Дубликатов пропущено: {duplicates_count}")
        print(f"  Переименовано: {len(renamed_list)}")
        print(f"  Время: {elapsed} сек")
        print(f"  Backup: {backup_path.name}")
        print(f"{'=' * 60}")
    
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