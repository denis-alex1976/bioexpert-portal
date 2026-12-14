# test_gc_performance.py (v1.1_PERFORMANCE_TEST_FULL)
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
import psutil
from pathlib import Path
from typing import Dict, List, Optional, Any

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

def setup_logging(base_dir: Path) -> logging.Logger:
    log_file = base_dir / "test_gc_performance.log"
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

def get_memory_usage() -> Dict:
    """Возвращает текущее использование памяти."""
    process = psutil.Process()
    mem = process.memory_info()
    return {
        "rss_mb": round(mem.rss / 1024 / 1024, 2),
        "vms_mb": round(mem.vms / 1024 / 1024, 2)
    }

def generate_test_entities(count: int) -> Dict:
    """Генерирует тестовые сущности."""
    entities = {}
    now = datetime.datetime.now().isoformat()
    old_date = (datetime.datetime.now() - datetime.timedelta(days=60)).isoformat()
    
    for i in range(count):
        entity_id = f"TEST-{i:06d}"
        canonical = f"тестовая_сущность_{i}"
        
        quarantine = (i % 2 == 0)
        used = (i % 3 == 0)
        
        entities[canonical] = {
            "_id": entity_id,
            "_type": "entity",
            "_index": i + 1,
            "level": "molecular",
            "category": "test",
            "tags": [],
            "_quality_score": 0.5,
            "_confidence": 0.5,
            "canonical": {"ru": canonical, "en": ""},
            "aliases": {"ru": [], "en": []},
            "synonyms": {"ru": [], "en": []},
            "usage_count": 1 if used else 0,
            "total_uses": 10 if used else 0,
            "last_used": now if used else None,
            "first_seen": old_date,
            "quarantine": quarantine,
            "approved": not quarantine,
            "related_entities": [],
            "description": "",
            "examples": []
        }
    
    return entities

def test_find_candidates(entities: Dict, days_threshold: int = 30, min_usage: int = 0) -> Dict:
    """Тест: поиск кандидатов на архивирование."""
    start = time.time()
    
    now = datetime.datetime.now()
    threshold_date = now - datetime.timedelta(days=days_threshold)
    threshold_iso = threshold_date.isoformat()
    
    to_archive = 0
    to_deprecate = 0
    skipped_fresh = 0
    skipped_used = 0
    
    for canonical, meta in entities.items():
        usage = meta.get("total_uses", 0)
        last_used = meta.get("last_used", None)
        quarantine = meta.get("quarantine", False)
        first_seen = meta.get("first_seen", threshold_iso)
        
        is_old = False
        if last_used:
            try:
                dt = datetime.datetime.fromisoformat(last_used)
                if dt < threshold_date:
                    is_old = True
            except ValueError:
                is_old = True
        else:
            try:
                dt = datetime.datetime.fromisoformat(first_seen)
                if dt < threshold_date:
                    is_old = True
            except ValueError:
                is_old = True
        
        if not is_old:
            skipped_fresh += 1
            continue
        
        if usage > min_usage:
            skipped_used += 1
            continue
        
        if quarantine:
            to_archive += 1
        else:
            to_deprecate += 1
    
    elapsed = round(time.time() - start, 3)
    mem = get_memory_usage()
    
    return {
        "to_archive": to_archive,
        "to_deprecate": to_deprecate,
        "skipped_fresh": skipped_fresh,
        "skipped_used": skipped_used,
        "elapsed_sec": elapsed,
        "speed_entities_per_sec": round(len(entities) / elapsed, 1) if elapsed > 0 else 0,
        "rss_mb": mem["rss_mb"],
        "vms_mb": mem["vms_mb"]
    }

def test_archive_write(entities_to_archive: Dict, base_dir: Path) -> Dict:
    """Тест: запись архива."""
    start = time.time()
    mem_before = get_memory_usage()
    
    archive_data = {
        "archived_entities": entities_to_archive,
        "metadata": {"version": "1.0", "total_archived": len(entities_to_archive)}
    }
    
    gz_path = base_dir / "test_archive.json.gz"
    fd, tmp_path = tempfile.mkstemp(suffix=".tmp.gz", dir=base_dir)
    try:
        with os.fdopen(fd, "wb") as f:
            with gzip.GzipFile(fileobj=f, mode="wb") as gz:
                gz.write(json.dumps(archive_data, ensure_ascii=False, indent=2).encode("utf-8"))
        os.replace(tmp_path, gz_path)
    except Exception as e:
        return {"error": str(e)}
    
    elapsed = round(time.time() - start, 3)
    file_size = os.path.getsize(gz_path) if gz_path.exists() else 0
    mem_after = get_memory_usage()
    
    return {
        "elapsed_sec": elapsed,
        "archive_size_bytes": file_size,
        "compression_ratio": round(file_size / (len(entities_to_archive) * 300), 2) if entities_to_archive else 0,
        "rss_mb_before": mem_before["rss_mb"],
        "rss_mb_after": mem_after["rss_mb"],
        "rss_delta_mb": round(mem_after["rss_mb"] - mem_before["rss_mb"], 2),
        "test_file": str(gz_path)
    }

def test_archive_read(gz_path: Path) -> Dict:
    """Тест: чтение архива."""
    if not gz_path.exists():
        return {"error": "Файл не найден"}
    
    start = time.time()
    mem_before = get_memory_usage()
    
    try:
        with gzip.open(gz_path, "rt", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return {"error": str(e)}
    
    elapsed = round(time.time() - start, 3)
    mem_after = get_memory_usage()
    
    return {
        "elapsed_sec": elapsed,
        "entities_read": len(data.get("archived_entities", {})),
        "rss_mb_before": mem_before["rss_mb"],
        "rss_mb_after": mem_after["rss_mb"],
        "rss_delta_mb": round(mem_after["rss_mb"] - mem_before["rss_mb"], 2)
    }

def test_restore_from_archive(gz_path: Path, entities_to_restore: List[str]) -> Dict:
    """Тест: восстановление из архива."""
    if not gz_path.exists():
        return {"error": "Файл не найден"}
    
    start = time.time()
    
    try:
        with gzip.open(gz_path, "rt", encoding="utf-8") as f:
            archive_data = json.load(f)
        
        archived = archive_data.get("archived_entities", {})
        restored = {}
        
        for name in entities_to_restore:
            if name in archived:
                meta = archived[name]
                meta["restored_at"] = datetime.datetime.now().isoformat()
                meta["quarantine"] = True
                meta["approved"] = False
                restored[name] = meta
                del archived[name]
    except Exception as e:
        return {"error": str(e)}
    
    elapsed = round(time.time() - start, 3)
    
    return {
        "elapsed_sec": elapsed,
        "restored_count": len(restored),
        "speed_restore_per_sec": round(len(restored) / elapsed, 1) if elapsed > 0 else 0
    }

def test_ontology_write(entities: Dict, base_dir: Path) -> Dict:
    """Тест: запись онтологии."""
    start = time.time()
    mem_before = get_memory_usage()
    
    ontology = {"entities": entities}
    test_path = base_dir / "test_ontology.json"
    
    fd, tmp_path = tempfile.mkstemp(suffix=".tmp", dir=base_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(ontology, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, test_path)
    except Exception as e:
        return {"error": str(e)}
    
    elapsed = round(time.time() - start, 3)
    file_size = os.path.getsize(test_path) if test_path.exists() else 0
    mem_after = get_memory_usage()
    
    return {
        "elapsed_sec": elapsed,
        "file_size_bytes": file_size,
        "write_speed_mb_per_sec": round(file_size / 1024 / 1024 / elapsed, 2) if elapsed > 0 else 0,
        "rss_mb_before": mem_before["rss_mb"],
        "rss_mb_after": mem_after["rss_mb"],
        "rss_delta_mb": round(mem_after["rss_mb"] - mem_before["rss_mb"], 2)
    }

def compare_with_real_ontology(test_entities: Dict, base_dir: Path) -> Dict:
    """Сравнение с реальной онтологией."""
    ontology_path = base_dir / "ontology_entities.json"
    if not ontology_path.exists():
        return {"error": "Реальная онтология не найдена"}
    
    start = time.time()
    
    try:
        with open(ontology_path, "r", encoding="utf-8") as f:
            real_ontology = json.load(f)
    except Exception as e:
        return {"error": str(e)}
    
    real_entities = real_ontology.get("entities", {})
    
    # Сравнение структуры
    test_keys = set(test_entities.keys())
    real_keys = set(real_entities.keys())
    
    # Проверка полей
    test_fields = set()
    real_fields = set()
    
    if test_entities:
        test_fields = set(next(iter(test_entities.values())).keys())
    if real_entities:
        real_fields = set(next(iter(real_entities.values())).keys())
    
    missing_fields = test_fields - real_fields
    extra_fields = real_fields - test_fields
    
    elapsed = round(time.time() - start, 3)
    mem = get_memory_usage()
    
    return {
        "elapsed_sec": elapsed,
        "test_entities_count": len(test_entities),
        "real_entities_count": len(real_entities),
        "intersection_count": len(test_keys & real_keys),
        "test_only_count": len(test_keys - real_keys),
        "real_only_count": len(real_keys - test_keys),
        "missing_fields_in_real": sorted(missing_fields),
        "extra_fields_in_real": sorted(extra_fields),
        "rss_mb": mem["rss_mb"]
    }

def main():
    start_time = time.time()
    
    BASE_DIR = Path(__file__).parent.resolve()
    logger = setup_logging(BASE_DIR)
    
    TEST_COUNT = int(os.environ.get("GC_TEST_COUNT", "10000"))
    DAYS_THRESHOLD = int(os.environ.get("GC_DAYS_THRESHOLD", "30"))
    MIN_USAGE = int(os.environ.get("GC_MIN_USAGE", "0"))
    RUN_TWICE = os.environ.get("GC_TEST_RUN_TWICE", "1") == "1"
    
    print("=" * 70)
    print(f"  ТЕСТ ПРОИЗВОДИТЕЛЬНОСТИ GARBAGE COLLECTOR v1.1")
    print(f"  Сущностей: {TEST_COUNT}")
    print(f"  Порог дней: {DAYS_THRESHOLD}")
    print(f"  Мин. использований: {MIN_USAGE}")
    print(f"  Двойной прогон: {RUN_TWICE}")
    print("=" * 70)
    print()
    
    # === ПРОГОН 1 (холодный) ===
    print("[ПРОГОН 1] Холодный старт...")
    mem_start = get_memory_usage()
    
    print("\n[1/6] Генерация тестовых сущностей...")
    gen_start = time.time()
    entities = generate_test_entities(TEST_COUNT)
    gen_elapsed = round(time.time() - gen_start, 3)
    print(f"  Сгенерировано: {len(entities)} за {gen_elapsed} сек")
    print(f"  Скорость: {round(len(entities) / gen_elapsed, 1)} сущ/сек")
    
    print("\n[2/6] Поиск кандидатов...")
    result = test_find_candidates(entities, DAYS_THRESHOLD, MIN_USAGE)
    print(f"  К архивированию: {result['to_archive']}")
    print(f"  Время: {result['elapsed_sec']} сек")
    print(f"  RAM: {result['rss_mb']} МБ")
    
    print("\n[3/6] Запись архива...")
    to_archive_entities = {k: v for k, v in entities.items() if v.get("quarantine", False) and v.get("total_uses", 0) <= MIN_USAGE}
    archive_result = test_archive_write(to_archive_entities, BASE_DIR)
    if "error" not in archive_result:
        print(f"  Время: {archive_result['elapsed_sec']} сек")
        print(f"  RAM delta: {archive_result['rss_delta_mb']} МБ")
        gz_path = Path(archive_result["test_file"])
    else:
        print(f"  [FAIL] {archive_result['error']}")
        gz_path = None
    
    print("\n[4/6] Чтение архива...")
    if gz_path and gz_path.exists():
        read_result = test_archive_read(gz_path)
        if "error" not in read_result:
            print(f"  Прочитано: {read_result['entities_read']}")
            print(f"  Время: {read_result['elapsed_sec']} сек")
            print(f"  RAM delta: {read_result['rss_delta_mb']} МБ")
    else:
        read_result = {"error": "Архив не создан"}
    
    print("\n[5/6] Тест восстановления...")
    if gz_path and gz_path.exists():
        restore_names = list(to_archive_entities.keys())[:100]
        restore_result = test_restore_from_archive(gz_path, restore_names)
        if "error" not in restore_result:
            print(f"  Восстановлено: {restore_result['restored_count']}")
            print(f"  Время: {restore_result['elapsed_sec']} сек")
    else:
        restore_result = {"error": "Архив не создан"}
    
    print("\n[6/6] Сравнение с реальной онтологией...")
    compare_result = compare_with_real_ontology(entities, BASE_DIR)
    if "error" not in compare_result:
        print(f"  Тестовых: {compare_result['test_entities_count']}")
        print(f"  Реальных: {compare_result['real_entities_count']}")
        print(f"  Пересечение: {compare_result['intersection_count']}")
        if compare_result['missing_fields_in_real']:
            print(f"  [WARN] Отсутствуют поля: {compare_result['missing_fields_in_real'][:5]}")
    else:
        print(f"  [INFO] {compare_result['error']}")
    
    mem_end = get_memory_usage()
    print(f"\n  RAM: начало {mem_start['rss_mb']} МБ → конец {mem_end['rss_mb']} МБ (delta: {round(mem_end['rss_mb'] - mem_start['rss_mb'], 2)} МБ)")
    
    run1_elapsed = round(time.time() - start_time, 3)
    
    # === ПРОГОН 2 (тёплый) ===
    run2_elapsed = None
    if RUN_TWICE:
        print("\n" + "=" * 70)
        print("[ПРОГОН 2] Тёплый старт (файлы уже существуют)...")
        print("=" * 70)
        
        run2_start = time.time()
        
        print("\n[1/3] Повторный поиск кандидатов...")
        result2 = test_find_candidates(entities, DAYS_THRESHOLD, MIN_USAGE)
        print(f"  Время: {result2['elapsed_sec']} сек (было {result['elapsed_sec']})")
        speedup = round(result['elapsed_sec'] / result2['elapsed_sec'], 2) if result2['elapsed_sec'] > 0 else 0
        print(f"  Ускорение: x{speedup}")
        
        print("\n[2/3] Повторная запись архива...")
        archive_result2 = test_archive_write(to_archive_entities, BASE_DIR)
        if "error" not in archive_result2:
            print(f"  Время: {archive_result2['elapsed_sec']} сек (было {archive_result['elapsed_sec']})")
        
        print("\n[3/3] Повторная запись онтологии...")
        write_result2 = test_ontology_write(entities, BASE_DIR)
        if "error" not in write_result2:
            print(f"  Время: {write_result2['elapsed_sec']} сек")
        
        run2_elapsed = round(time.time() - run2_start, 3)
        print(f"\n  Прогон 2 завершён: {run2_elapsed} сек")
    
    # Очистка тестовых файлов
    if gz_path and gz_path.exists():
        gz_path.unlink()
    test_ontology = BASE_DIR / "test_ontology.json"
    if test_ontology.exists():
        test_ontology.unlink()
    
    # Аудит
    total_elapsed = round(time.time() - start_time, 3)
    audit_path = BASE_DIR / "аудит_test_gc_performance.json"
    audit = {
        "summary": {
            "test_count": TEST_COUNT,
            "run1_elapsed_sec": run1_elapsed,
            "run2_elapsed_sec": run2_elapsed,
            "total_elapsed_sec": total_elapsed,
            "speedup_run2": round(run1_elapsed / run2_elapsed, 2) if run2_elapsed else None,
            "rss_start_mb": mem_start["rss_mb"],
            "rss_end_mb": mem_end["rss_mb"],
            "rss_delta_mb": round(mem_end["rss_mb"] - mem_start["rss_mb"], 2),
            "timestamp": datetime.datetime.now().isoformat()
        },
        "run1": {
            "generation": {"elapsed_sec": gen_elapsed, "count": len(entities)},
            "find_candidates": result,
            "archive_write": archive_result,
            "archive_read": read_result,
            "restore": restore_result,
            "compare_with_real": compare_result
        }
    }
    
    with open(audit_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    
    print("\n" + "=" * 70)
    print(f"  ИТОГИ:")
    print(f"  Прогон 1: {run1_elapsed} сек")
    if run2_elapsed:
        print(f"  Прогон 2: {run2_elapsed} сек")
        print(f"  Ускорение: x{round(run1_elapsed / run2_elapsed, 2)}")
    print(f"  RAM: {mem_start['rss_mb']} → {mem_end['rss_mb']} МБ")
    print(f"  Аудит: {audit_path.name}")
    print("=" * 70)
    
    logger.info(f"Тест завершён. Время: {total_elapsed} сек")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[INTERRUPT] Остановлено пользователем")
        sys.exit(0)
    except Exception as e:
        print(f"\n[FATAL] {e}")
        sys.exit(1)