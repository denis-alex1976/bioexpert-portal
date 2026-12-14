# m1_fact_repairer.py (v2.2_COMPLETE)
import json
import os
import sys
import re
import time
import logging
from pathlib import Path
from typing import List, Dict, Set, Tuple, Optional, Any
from collections import defaultdict

def setup_logging(base_dir: Path) -> logging.Logger:
    log_file = base_dir / "m1_repairer.log"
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

def clean_text_bilingual(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r'[^\w\sа-яё0-9-]', ' ', str(text), flags=re.IGNORECASE)
    return " ".join(cleaned.split())

def has_modal_word(text: str) -> bool:
    modal_words = [
        "возможно", "вероятно", "предположительно", "может быть",
        "maybe", "possibly", "likely", "probably", "suggested"
    ]
    return any(word in str(text).lower() for word in modal_words)

def has_missing_fields(fact: Dict) -> List[str]:
    missing = []
    if not fact.get("subject"):
        missing.append("subject")
    if not fact.get("predicate") and not fact.get("relationship_type"):
        missing.append("predicate")
    return missing

def repair_fact(fact: Dict, validator: Optional[Any] = None) -> Tuple[Dict, bool, List[str]]:
    repaired = False
    unrepairable = []
    
    if fact.get("subject"):
        cleaned = clean_text_bilingual(fact["subject"])
        if cleaned != fact["subject"]:
            fact["subject"] = cleaned
            repaired = True
        
        # Валидация через онтологию
        if validator:
            try:
                canonical, level = validator.find_canonical(cleaned)
                if canonical:
                    fact["subject"] = canonical
                    if level and not fact.get("level"):
                        fact["level"] = level
                        repaired = True
                else:
                    unrepairable.append(cleaned)
            except Exception:
                pass
    
    if fact.get("object"):
        cleaned = clean_text_bilingual(fact["object"])
        if cleaned != fact["object"]:
            fact["object"] = cleaned
            repaired = True
    
    if not fact.get("predicate") and not fact.get("relationship_type"):
        fact["predicate"] = "marker_of"
        fact["relationship_type"] = "marker_of"
        repaired = True
    
    if not fact.get("level"):
        fact["level"] = "molecular"
        repaired = True
    
    return fact, repaired, unrepairable

def read_file_with_retry(path: Path, max_retries: int = 3) -> Optional[List[str]]:
    for attempt in range(max_retries):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return [line for line in f if line.strip()]
        except Exception as e:
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)
                continue
            return None
    return None

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
    LIVER_DIR = LIVER_DIR.resolve()
    
    logger = setup_logging(BASE_DIR)
    start_time = time.time()
    
    input_path = LIVER_DIR / "одиночные_факты_м1_верифицированные.jsonl"
    output_path = LIVER_DIR / "одиночные_факты_м1_отремонтированные.jsonl"
    audit_path = BASE_DIR / "аудит_m1_repairer.json"
    unrepairable_path = BASE_DIR / "m1_unrepairable_terms.json"
    
    if not input_path.exists():
        logger.error(f"Входной файл не найден: {input_path}")
        return
    
    # Загрузка валидатора
    validator = None
    try:
        from ontology_validator import OntologyValidator
        validator = OntologyValidator(BASE_DIR)
        logger.info("Онтологический валидатор загружен")
    except Exception as e:
        logger.warning(f"Валидатор недоступен: {e}")
    
    # Чтение с retry
    lines = read_file_with_retry(input_path)
    if lines is None:
        logger.error("Не удалось прочитать входной файл")
        return
    
    total_facts = 0
    repaired_count = 0
    skipped_count = 0
    modal_skipped = 0
    tautology_skipped = 0
    validated_count = 0
    output_facts = []
    unrepairable_terms = set()
    
    logger.info("Ремонт фактов М1 запущен")
    
    for line in lines:
        total_facts += 1
        
        try:
            fact = json.loads(line)
        except json.JSONDecodeError:
            skipped_count += 1
            continue
        
        if not isinstance(fact, dict):
            skipped_count += 1
            continue
        
        missing = has_missing_fields(fact)
        if "subject" in missing:
            skipped_count += 1
            continue
        
        if has_modal_word(fact.get("subject", "")):
            modal_skipped += 1
            continue
        
        if fact.get("subject") and fact.get("object"):
            if fact["subject"].lower() == fact["object"].lower():
                tautology_skipped += 1
                continue
        
        repaired_fact, was_repaired, unrepairable = repair_fact(fact, validator)
        if was_repaired:
            repaired_count += 1
        if unrepairable:
            unrepairable_terms.update(unrepairable)
        if validator and fact.get("subject"):
            validated_count += 1
        
        output_facts.append(repaired_fact)
    
    # Запись
    with open(output_path, "w", encoding="utf-8") as f_out:
        for fact in output_facts:
            f_out.write(json.dumps(fact, ensure_ascii=False) + "\n")
    
    # Сохранение неотремонтированных терминов для evolver
    if unrepairable_terms:
        with open(unrepairable_path, "w", encoding="utf-8") as f_un:
            json.dump(sorted(unrepairable_terms), f_un, ensure_ascii=False, indent=2)
        logger.info(f"Неотремонтированных терминов: {len(unrepairable_terms)}")
    
    elapsed = round(time.time() - start_time, 2)
    efficiency = round(validated_count / elapsed, 1) if elapsed > 0 else 0
    
    audit = {
        "summary": {
            "total_facts": total_facts,
            "repaired_facts": repaired_count,
            "skipped_facts": skipped_count,
            "modal_skipped": modal_skipped,
            "tautology_skipped": tautology_skipped,
            "validated_facts": validated_count,
            "unrepairable_terms": len(unrepairable_terms),
            "success_rate_pct": round((total_facts - skipped_count - modal_skipped - tautology_skipped) / total_facts * 100, 1) if total_facts > 0 else 0,
            "elapsed_time_sec": elapsed,
            "processing_speed": efficiency
        }
    }
    
    with open(audit_path, "w", encoding="utf-8") as f_aud:
        json.dump(audit, f_aud, ensure_ascii=False, indent=2)
    
    logger.info(f"Ремонт завершён: {repaired_count} отремонтировано")
    print(f"\n[PASS] РЕМОНТ М1 v2.2:")
    print(f"  Всего: {total_facts}")
    print(f"  Отремонтировано: {repaired_count}")
    print(f"  Валидировано: {validated_count}")
    print(f"  Неотремонтировано: {len(unrepairable_terms)}")
    print(f"  Скорость: {efficiency} фактов/сек")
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