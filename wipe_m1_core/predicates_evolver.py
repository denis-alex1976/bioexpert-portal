# predicates_evolver.py (v2.1_RETRY_CACHE)
import json
import os
import sys
import io
import time
import logging
import shutil
import tempfile
import datetime
from pathlib import Path
from typing import Dict, Optional, Any
from openai import OpenAI
from dotenv import load_dotenv

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

VALID_LEVELS = ["molecular", "cellular", "tissue", "organ", "pathology", "system", "general_homeostasis"]

def setup_logging(base_dir: Path) -> logging.Logger:
    log_file = base_dir / "predicates_evolver.log"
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

def save_checkpoint_atomic(path: Path, data: Dict) -> None:
    fd, tmp = tempfile.mkstemp(suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)

def ai_validate_predicate(client, predicate_word: str, samples: list, confidence_threshold: float = 0.85) -> Optional[Dict]:
    prompt = f"""
    Ты — главный онтолог ветеринарной биохимии КРС.
    Изучи новый предикат отношений.

    Предикат: "{predicate_word}"
    Контексты: {json.dumps(samples, ensure_ascii=False)}

    Задача:
    1. Канонизируй предикат.
    2. Определи тип: produces, structural, metabolic_pathway, regulatory, clinical_diagnostic.
    3. Определи допустимые уровни источника и цели.
    4. Определи категорию: biological, chemical, clinical, structural.
    5. Определи теги.
    6. Определи обратный предикат (inverse).
    7. Определи связанные предикаты (related_to).
    8. Оцени уверенность 0.0-1.0.

    Ответ СТРОГО JSON:
    {{"canonical_form": "...", "type": "...", "allowed_source_levels": [], "allowed_target_levels": [], "confidence": 0.95, "scientific_reason": "...", "category": "...", "tags": [], "inverse": "...", "related_to": []}}
    """
    
    for attempt in range(3):
        try:
            response = client.chat.completions.create(
                model="deepseek-chat",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=800,
                response_format={"type": "json_object"}
            )
            result = json.loads(response.choices[0].message.content)
            
            confidence = result.get("confidence", 0.0)
            if confidence < confidence_threshold:
                return None
            
            return result
        except Exception as e:
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            return None
    
    return None

def clear_cache_files(base_dir: Path) -> None:
    cache_names = ["m2_id_map.json", "m3_corrector_cache.json", "m3_cache.json"]
    for cache_name in cache_names:
        cache_file = base_dir / cache_name
        if cache_file.exists():
            cache_file.unlink()
            print(f"  [CACHE] Уничтожен: {cache_name}")

def load_ai_cache(cache_path: Path) -> Dict:
    if cache_path.exists():
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_ai_cache(cache_path: Path, cache: Dict) -> None:
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)

def main():
    start_time = time.time()
    load_dotenv(Path(__file__).parent / '.env')
    
    BASE_DIR = Path(__file__).parent.resolve()
    logger = setup_logging(BASE_DIR)
    
    MIN_EVIDENCE = int(os.environ.get("PREDICATE_MIN_EVIDENCE", "3"))
    CONFIDENCE_THRESHOLD = float(os.environ.get("PREDICATE_CONFIDENCE", "0.85"))
    
    pending_path = BASE_DIR / "predicates_pending.json"
    registry_path = BASE_DIR / "predicates_registry.json"
    checkpoint_path = BASE_DIR / "predicates_evolver_checkpoint.json"
    audit_path = BASE_DIR / "аудит_predicates_evolver.json"
    rejected_path = BASE_DIR / "predicates_rejected.json"
    ai_cache_path = BASE_DIR / "predicates_ai_cache.json"
    
    if not pending_path.exists():
        logger.info("Буфер предикатов пуст")
        return
    
    try:
        with open(pending_path, "r", encoding="utf-8") as f:
            pending_data = json.load(f)
    except Exception as e:
        logger.error(f"Ошибка чтения буфера: {e}")
        return
    
    if not pending_data:
        logger.info("Нет предикатов для анализа")
        return
    
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        logger.error("DEEPSEEK_API_KEY не найден")
        return
    
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    try:
        with open(registry_path, "r", encoding="utf-8") as f:
            registry = json.load(f)
    except Exception as e:
        logger.error(f"Ошибка чтения реестра: {e}")
        return
    
    backup_path = registry_path.with_suffix(".json.bak")
    shutil.copy2(registry_path, backup_path)
    
    processed = set()
    cp = load_checkpoint(checkpoint_path)
    if cp:
        processed = set(cp.get("processed_predicates", []))
    
    ai_cache = load_ai_cache(ai_cache_path)
    
    integrated_count = 0
    rejected_count = 0
    cache_hits = 0
    rejected_log = {}
    pending_to_process = {k: v for k, v in pending_data.items() if k not in processed}
    
    existing_synonyms = set()
    for group in ["core_predicates", "extended_predicates", "auto_discovered"]:
        for pred, meta in registry.get(group, {}).items():
            existing_synonyms.add(pred.lower())
            existing_synonyms.update(s.lower() for s in meta.get("synonyms", []))
    
    logger.info(f"Анализ {len(pending_to_process)} кандидатов...")
    
    for pred_word, meta in list(pending_to_process.items()):
        evidence = meta.get("evidence_count", 0)
        if evidence < MIN_EVIDENCE:
            continue
        
        if pred_word.lower() in existing_synonyms:
            rejected_count += 1
            rejected_log[pred_word] = "Дубликат синонима"
            processed.add(pred_word)
            del pending_data[pred_word]
            continue
        
        # Кеширование
        if pred_word in ai_cache:
            result = ai_cache[pred_word]
            cache_hits += 1
            print(f"  [CACHE] {pred_word}")
        else:
            print(f"  [ИИ-ЭКСПЕРТИЗА] {pred_word}...")
            result = ai_validate_predicate(client, pred_word, meta.get("sample_context", []), CONFIDENCE_THRESHOLD)
            if result:
                ai_cache[pred_word] = result
        
        if not result:
            rejected_count += 1
            rejected_log[pred_word] = "Низкая уверенность"
            processed.add(pred_word)
            del pending_data[pred_word]
            continue
        
        canonical = result.get("canonical_form", "").lower().strip()
        pred_type = result.get("type", "unknown")
        src_levels = [l for l in result.get("allowed_source_levels", []) if l in VALID_LEVELS]
        tgt_levels = [l for l in result.get("allowed_target_levels", []) if l in VALID_LEVELS]
        
        if not canonical or pred_type == "unknown" or not src_levels or not tgt_levels:
            rejected_count += 1
            rejected_log[pred_word] = "Некорректные данные"
            processed.add(pred_word)
            del pending_data[pred_word]
            continue
        
        group = "auto_discovered"
        if group not in registry:
            registry[group] = {}
        
        now = datetime.datetime.now().isoformat()
        confidence = result.get("confidence", CONFIDENCE_THRESHOLD)
        
        if canonical not in registry[group]:
            registry[group][canonical] = {
                "weight": confidence,
                "usage_count": 0,
                "quarantine": True,
                "scientific_reason": result.get("scientific_reason", ""),
                "synonyms": [pred_word],
                "examples": [],
                "confidence": confidence,
                "source": "ai",
                "first_seen": now,
                "last_used": None,
                "total_uses": 0,
                "success_rate": 0.0,
                "context": ["M3"],
                "approved": False,
                "category": result.get("category", "unknown"),
                "tags": result.get("tags", []),
                "related_to": result.get("related_to", []),
                "inverse": result.get("inverse", "")
            }
        else:
            if pred_word not in registry[group][canonical].get("synonyms", []):
                registry[group][canonical]["synonyms"].append(pred_word)
        
        existing_synonyms.add(canonical)
        existing_synonyms.add(pred_word.lower())
        
        integrated_count += 1
        processed.add(pred_word)
        del pending_data[pred_word]
        
        save_checkpoint_atomic(checkpoint_path, {
            "processed_predicates": list(processed),
            "integrated_count": integrated_count
        })
    
    # Сохранение
    with open(registry_path, "w", encoding="utf-8") as f:
        json.dump(registry, f, ensure_ascii=False, indent=2)
    
    try:
        with open(registry_path, "r", encoding="utf-8") as f:
            json.load(f)
    except json.JSONDecodeError:
        shutil.copy2(backup_path, registry_path)
        logger.error("Ошибка валидации. Восстановлен backup")
        return
    
    with open(pending_path, "w", encoding="utf-8") as f:
        json.dump(pending_data, f, ensure_ascii=False, indent=2)
    
    if rejected_log:
        with open(rejected_path, "w", encoding="utf-8") as f:
            json.dump(rejected_log, f, ensure_ascii=False, indent=2)
    
    save_ai_cache(ai_cache_path, ai_cache)
    
    if integrated_count > 0:
        print("  [САНИТАРИЯ] Сброс кешей...")
        clear_cache_files(BASE_DIR)
    
    if checkpoint_path.exists():
        checkpoint_path.unlink()
    
    elapsed = round(time.time() - start_time, 2)
    
    audit = {
        "summary": {
            "total_candidates": len(pending_to_process),
            "integrated": integrated_count,
            "rejected": rejected_count,
            "cache_hits": cache_hits,
            "success_rate_pct": round(integrated_count / len(pending_to_process) * 100, 1) if pending_to_process else 0,
            "elapsed_time_sec": elapsed
        },
        "rejected_predicates": rejected_log
    }
    
    with open(audit_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    
    logger.info(f"Интеграция: {integrated_count}, отклонено: {rejected_count}, из кеша: {cache_hits}")
    print(f"\n[PASS] ПРЕДИКАТНЫЙ ЭВОЛЮЦИОНЕР v2.1:")
    print(f"  Кандидатов: {len(pending_to_process)}")
    print(f"  Интегрировано: {integrated_count}")
    print(f"  Отклонено: {rejected_count}")
    print(f"  Из кеша: {cache_hits}")
    print(f"  Успешность: {round(integrated_count / len(pending_to_process) * 100, 1) if pending_to_process else 0}%")
    print(f"  Время: {elapsed} сек")

def load_checkpoint(path: Path) -> Optional[Dict]:
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return None

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[INTERRUPT] Graceful shutdown...")
        sys.exit(0)
    except Exception as e:
        print(f"\n[FATAL] {e}")
        sys.exit(1)