# m1_knowledge_evolver.py (v4.0_QUARANTINE_SYNC)
import json
import os
import re
import sys
import io
import time
import logging
import shutil
import tempfile
import datetime
from pathlib import Path
from typing import List, Dict, Set, Tuple, Optional, Any
from concurrent.futures import ThreadPoolExecutor, as_completed
from openai import OpenAI
from dotenv import load_dotenv

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

VALID_LEVELS = ["molecular", "cellular", "tissue", "organ", "pathology"]

def setup_logging(base_dir: Path) -> logging.Logger:
    log_file = base_dir / "m1_evolver.log"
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

def clean_name(name: str) -> str:
    n = str(name).lower().strip()
    n = re.sub(r'[^\w\sа-яё0-9-]', ' ', n, flags=re.IGNORECASE)
    return " ".join(n.split())

def is_noise_term(term: str) -> bool:
    if len(term) < 3:
        return True
    digits = sum(c.isdigit() for c in term)
    if digits / len(term) > 0.5:
        return True
    return False

def ai_learn_new_entity(client, raw_name: str, context_quote: str, confidence_threshold: float) -> Dict:
    prompt = f"""
    Ты — ИИ-профессор ветеринарной биохимии. Обнаружен неизвестный термин.
    
    Термин: "{raw_name}"
    Контекст: "{context_quote}"
    
    ЗАДАЧА:
    1. Определи язык (RU/EN).
    2. Приведи к каноническому русскому имени.
    3. Уровень: {VALID_LEVELS}.
    4. Синонимы (RU + EN).
    5. Уверенность 0.0-1.0.
    
    Ответ строго JSON:
    {{"is_valid_biochemistry": true, "canonical_name": "...", "level": "molecular", "synonyms": [], "confidence": 0.95}}
    """
    
    for attempt in range(3):
        try:
            response = client.chat.completions.create(
                model="deepseek-chat",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=500,
                response_format={"type": "json_object"}
            )
            result = json.loads(response.choices[0].message.content)
            
            if not result.get("is_valid_biochemistry"):
                return {"is_valid_biochemistry": False}
            
            confidence = result.get("confidence", 0.0)
            if confidence < confidence_threshold:
                return {"is_valid_biochemistry": False}
            
            return result
        except Exception:
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            return {"is_valid_biochemistry": False}
    
    return {"is_valid_biochemistry": False}

def save_checkpoint_atomic(path: Path, data: Dict) -> None:
    fd, tmp = tempfile.mkstemp(suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)

def load_checkpoint(path: Path) -> Optional[Dict]:
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return None

def save_ontology_atomic(ontology_path: Path, ontology: Dict, backup_path: Path, logger: logging.Logger) -> bool:
    """Атомарно сохраняет онтологию с валидацией."""
    fd, tmp_path = tempfile.mkstemp(suffix=".tmp", dir=ontology_path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(ontology, f, ensure_ascii=False, indent=2)
        
        # Валидация JSON перед заменой
        with open(tmp_path, "r", encoding="utf-8") as f:
            json.load(f)
        
        os.replace(tmp_path, ontology_path)
        logger.info("Онтология сохранена атомарно")
        return True
    except Exception as e:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        logger.error(f"Ошибка записи онтологии: {e}")
        if backup_path.exists():
            shutil.copy2(backup_path, ontology_path)
            logger.error("Восстановлено из backup")
        return False

def find_duplicate_synonym(ontology: Dict, synonym: str) -> Optional[str]:
    """Проверяет, существует ли синоним у другой сущности."""
    syn_clean = clean_name(synonym)
    for canonical, meta in ontology.get("entities", {}).items():
        if clean_name(canonical) == syn_clean:
            return canonical
        synonyms = meta.get("synonyms", {})
        if isinstance(synonyms, dict):
            for lang in ["ru", "en"]:
                for syn in synonyms.get(lang, []):
                    syn_value = syn.get("value", "") if isinstance(syn, dict) else str(syn)
                    if clean_name(syn_value) == syn_clean:
                        return canonical
        elif isinstance(synonyms, list):
            for syn in synonyms:
                if clean_name(str(syn)) == syn_clean:
                    return canonical
    return None

def main():
    start_time = time.time()
    load_dotenv(Path(__file__).parent / '.env')
    
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / "../../LIVER"
    
    logger = setup_logging(BASE_DIR)
    
    MAX_TERMS = int(os.environ.get("M1_EVOLVER_MAX_TERMS", "20"))
    CONFIDENCE = float(os.environ.get("M1_EVOLVER_CONFIDENCE", "0.7"))
    MAX_WORKERS = int(os.environ.get("M1_EVOLVER_MAX_WORKERS", "2"))
    
    ontology_path = BASE_DIR / "ontology_entities.json"
    gate_audit_path = BASE_DIR / "аудит_m1_gate.json"
    input_raw_facts_path = LIVER_DIR / "одиночные_факты_м1.jsonl"
    checkpoint_path = BASE_DIR / "m1_evolver_checkpoint.json"
    rejected_log_path = BASE_DIR / "entities_rejected.json"
    audit_log_path = BASE_DIR / "аудит_m1_evolver.json"
    cache_path = BASE_DIR / "m1_evolver_cache.json"
    
    if not all(p.exists() for p in [ontology_path, gate_audit_path, input_raw_facts_path]):
        logger.info("Нет необходимых файлов для самообучения")
        return
    
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        logger.error("DEEPSEEK_API_KEY не найден")
        return
    
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    # Загрузка онтологии с валидацией
    try:
        with open(ontology_path, "r", encoding="utf-8") as f:
            ontology = json.load(f)
    except json.JSONDecodeError as e:
        logger.error(f"Онтология повреждена: {e}")
        return
    except Exception as e:
        logger.error(f"Ошибка чтения онтологии: {e}")
        return
    
    # Резервное копирование ДО изменений
    backup_path = ontology_path.with_suffix(".json.bak")
    shutil.copy2(ontology_path, backup_path)
    logger.info("Backup создан")
    
    with open(gate_audit_path, "r", encoding="utf-8") as f:
        audit_data = json.load(f)
    
    rejected_stats = audit_data.get("rejection_statistics", {})
    
    unknown_entities = set()
    for reason in rejected_stats.keys():
        if "отсутствует" in reason.lower() or "skip" in reason.lower():
            match = re.search(r'\[(.*?)\]', reason)
            if match:
                term = match.group(1)
                if not is_noise_term(term):
                    unknown_entities.add(term)
    
    # Собираем все известные термины (канонические + синонимы)
    known_terms = set()
    for canonical, meta in ontology.get("entities", {}).items():
        known_terms.add(clean_name(canonical))
        synonyms = meta.get("synonyms", {})
        if isinstance(synonyms, dict):
            for lang in ["ru", "en"]:
                for syn in synonyms.get(lang, []):
                    syn_value = syn.get("value", "") if isinstance(syn, dict) else str(syn)
                    known_terms.add(clean_name(syn_value))
        elif isinstance(synonyms, list):
            for syn in synonyms:
                known_terms.add(clean_name(str(syn)))
        # Старый формат aliases
        aliases = meta.get("aliases", {})
        if isinstance(aliases, dict):
            for lang in ["ru", "en"]:
                for alias in aliases.get(lang, []):
                    known_terms.add(clean_name(alias))
    
    unknown_entities = {t for t in unknown_entities if clean_name(t) not in known_terms}
    
    if not unknown_entities:
        logger.info("Новых терминов не обнаружено")
        return
    
    if len(unknown_entities) > MAX_TERMS:
        unknown_entities = set(list(unknown_entities)[:MAX_TERMS])
    
    logger.info(f"Обнаружено {len(unknown_entities)} новых терминов")
    
    processed_terms = set()
    cp = load_checkpoint(checkpoint_path)
    if cp:
        processed_terms = set(cp.get("processed_terms", []))
    
    entity_to_quote = {}
    with open(input_raw_facts_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    fact = json.loads(line)
                    sub = fact.get("subject", "")
                    if sub in unknown_entities:
                        entity_to_quote[sub] = fact.get("quote", "")
                except json.JSONDecodeError:
                    continue
    
    cache = {}
    if cache_path.exists():
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            pass
    
    learned_count = 0
    synonym_added_count = 0
    rejected_terms = {}
    pending = [t for t in unknown_entities if t not in processed_terms]
    api_calls = 0
    
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {}
        for term in pending:
            if term in cache:
                futures[term] = cache[term]
            else:
                futures[executor.submit(ai_learn_new_entity, client, term, entity_to_quote.get(term, ""), CONFIDENCE)] = term
                api_calls += 1
        
        for i, future in enumerate(as_completed(futures), 1):
            term = futures[future]
            processed_terms.add(term)
            
            pct = round(i / len(futures) * 100, 1)
            print(f"[PROGRESS] {i}/{len(futures)} ({pct}%) — {term}")
            
            try:
                result = future.result() if hasattr(future, 'result') else future
            except Exception as e:
                rejected_terms[term] = str(e)
                continue
            
            if result.get("is_valid_biochemistry") and "canonical_name" in result:
                canonical_key = clean_name(result["canonical_name"])
                level = result.get("level", "molecular")
                confidence = result.get("confidence", CONFIDENCE)
                
                if canonical_key and level in VALID_LEVELS:
                    synonyms = [s.lower().strip() for s in result.get("synonyms", [])]
                    synonyms = [s for s in synonyms if 2 <= len(s) <= 50]
                    
                    if term.lower() not in synonyms:
                        synonyms.append(term.lower())
                    
                    cache[term] = result
                    
                    # Проверка дубликатов синонимов
                    valid_synonyms = []
                    duplicate_synonyms = []
                    for syn in synonyms:
                        duplicate_of = find_duplicate_synonym(ontology, syn)
                        if duplicate_of and duplicate_of != canonical_key:
                            duplicate_synonyms.append({
                                "synonym": syn,
                                "duplicate_of": duplicate_of
                            })
                        else:
                            valid_synonyms.append(syn)
                    
                    if duplicate_synonyms:
                        rejected_terms[term] = {
                            "reason": "Дубликаты синонимов",
                            "duplicates": duplicate_synonyms
                        }
                    
                    if canonical_key not in ontology["entities"]:
                        now = datetime.datetime.now().isoformat()
                        entity_id = f"ENT-{len(ontology['entities']) + 1:06d}"
                        
                        ontology["entities"][canonical_key] = {
                            "_id": entity_id,
                            "_type": "entity",
                            "level": level,
                            "category": "auto_learned",
                            "tags": [],
                            "_quality_score": confidence,
                            "_confidence": confidence,
                            "_audit": {
                                "created": now,
                                "last_updated": now,
                                "validated": False,
                                "validation_count": 0,
                                "last_validation_date": None
                            },
                            "_learning": {
                                "source": "ai",
                                "learned_at": now,
                                "confidence": confidence
                            },
                            "canonical": {"ru": canonical_key, "en": ""},
                            "aliases": {"ru": valid_synonyms, "en": []},
                            "synonyms": {
                                "ru": [{"value": s, "lang": "ru", "type": "synonym"} for s in valid_synonyms],
                                "en": []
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
                            "_inverse_relations": {},
                            # Новые поля v4.0
                            "usage_count": 0,
                            "total_uses": 0,
                            "last_used": None,
                            "first_seen": now,
                            "quarantine": True,
                            "approved": False,
                            "success_rate": 0.0,
                            "related_entities": [],
                            "deprecated": False,
                            "replaced_by": None,
                            "description": "",
                            "examples": []
                        }
                        learned_count += 1
                        print(f"  [NEW] {canonical_key} ({level}) [quarantine]")
                    else:
                        # Существующая сущность — добавляем валидные синонимы
                        existing_meta = ontology["entities"][canonical_key]
                        added = False
                        for syn in valid_synonyms:
                            current_synonyms = existing_meta.get("synonyms", {}).get("ru", [])
                            syn_values = [s.get("value", "") if isinstance(s, dict) else str(s) for s in current_synonyms]
                            if syn not in syn_values:
                                existing_meta.setdefault("synonyms", {}).setdefault("ru", []).append(
                                    {"value": syn, "lang": "ru", "type": "synonym"}
                                )
                                added = True
                        
                        if added:
                            synonym_added_count += 1
                            # Инкремент usage_count при добавлении синонима
                            existing_meta["usage_count"] = existing_meta.get("usage_count", 0) + 1
                            existing_meta["total_uses"] = existing_meta.get("total_uses", 0) + 1
                            existing_meta["last_used"] = datetime.datetime.now().isoformat()
                            
                            # Автоматическое снятие карантина при использовании
                            if existing_meta.get("quarantine", False) and existing_meta.get("usage_count", 0) > 0:
                                existing_meta["quarantine"] = False
                                existing_meta["approved"] = True
                                logger.info(f"Карантин снят: {canonical_key} (usage_count > 0)")
                        
                        print(f"  [SYN] {canonical_key} (+{len(valid_synonyms)} синонимов)")
                else:
                    rejected_terms[term] = "Некорректный canonical_name или level"
            else:
                rejected_terms[term] = "Отклонено ИИ"
            
            save_checkpoint_atomic(checkpoint_path, {
                "processed_terms": list(processed_terms),
                "learned_count": learned_count
            })
    
    # Сохранение кеша
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)
    
    # Лог отклонённых
    if rejected_terms:
        with open(rejected_log_path, "w", encoding="utf-8") as f:
            json.dump(rejected_terms, f, ensure_ascii=False, indent=2)
    
    # Атомарное сохранение онтологии
    if learned_count > 0 or synonym_added_count > 0:
        save_ontology_atomic(ontology_path, ontology, backup_path, logger)
    
    if checkpoint_path.exists():
        checkpoint_path.unlink()
    
    trigger_path = BASE_DIR / "trigger_evolution.tmp"
    if trigger_path.exists():
        trigger_path.unlink()
    
    elapsed = round(time.time() - start_time, 2)
    success_rate = round(learned_count / len(pending) * 100, 1) if pending else 0
    
    # Статистика карантина
    total_entities = len(ontology.get("entities", {}))
    quarantined = sum(1 for meta in ontology.get("entities", {}).values() if meta.get("quarantine", False))
    quarantine_rate = round(quarantined / total_entities * 100, 1) if total_entities > 0 else 0
    
    audit = {
        "summary": {
            "total_found": len(unknown_entities),
            "total_processed": len(pending),
            "learned": learned_count,
            "synonyms_added": synonym_added_count,
            "rejected": len(rejected_terms),
            "api_calls": api_calls,
            "cache_hits": len(pending) - api_calls,
            "success_rate_pct": success_rate,
            "quarantine_rate_pct": quarantine_rate,
            "elapsed_time_sec": elapsed
        },
        "rejected_terms": rejected_terms
    }
    
    with open(audit_log_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    
    print(f"\n[PASS] САМООБУЧЕНИЕ М1 v4.0:")
    print(f"  Обнаружено: {len(unknown_entities)}")
    print(f"  Обработано: {len(pending)}")
    print(f"  Изучено новых: {learned_count}")
    print(f"  Добавлено синонимов: {synonym_added_count}")
    print(f"  Отклонено: {len(rejected_terms)}")
    print(f"  API-вызовов: {api_calls}")
    print(f"  Из кеша: {len(pending) - api_calls}")
    print(f"  Успешность: {success_rate}%")
    print(f"  Карантин: {quarantine_rate}%")
    print(f"  Время: {elapsed} сек")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[INTERRUPT] Graceful shutdown...")
        sys.exit(0)
    except Exception as e:
        print(f"\n[FATAL] {e}")
        sys.exit(1)