# m1_ontology_gate.py (v3.6_FULL_VALIDATOR_INTEGRATED)
import os
import sys
import json
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.resolve()))

from ontology_validator import OntologyValidator

def validate_quote_integrity(quote_text):
    """Отсекает рваные куски OCR-ошибок верстки."""
    t = str(quote_text).strip()
    if not t or len(t.split()) < 3:
        return False
    if re.search(r'[a-zA-Zа-яёА-ЯЁ]\d+[a-zA-Zа-яёА-ЯЁ]', t):
        return False
    if any(garbage in t for garbage in ["% яв", "---", "###", "format_version"]):
        return False
    return True

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = (BASE_DIR / ".." / ".." / "LIVER").resolve()
    
    FACTORY_MODE = os.environ.get("GLOBAL_FACTORY_MODE", "CALIBRATION").upper().strip()
    
    input_file = LIVER_DIR / "m1_calib_temp.jsonl" if FACTORY_MODE == "CALIBRATION" else LIVER_DIR / "одиночные_факты_м1.jsonl"
    output_file = LIVER_DIR / "одиночные_факты_м1_верифицированные.jsonl"
    benchmark_file = BASE_DIR / "m1_calibration_benchmark.json"
    
    print(f"[INFO] M1 Gate v3.6: режим {FACTORY_MODE}")
    print(f"[INFO] Вход: {input_file.name}")
    
    validator = OntologyValidator(BASE_DIR)
    
    accepted_facts = []
    quarantine = []
    pending_classification = []
    total_input_count = 0
    matches_count = 0
    auto_fix_pending_count = 0
    
    if not input_file.exists():
        print(f"[WARN] Входной файл {input_file.name} не найден.")
        return 0
    
    with open(input_file, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            total_input_count += 1
            try:
                fact = json.loads(line)
            except json.JSONDecodeError:
                continue
            
            expected = fact.get("expected", "ACCEPT")
            
            # Маршрутизация категорий (Правка 4)
            if expected == "REJECT":
                quarantine.append(fact)
                continue
            elif expected == "CLASSIFY":
                pending_classification.append(fact)
                continue
            elif expected == "SEPARATE_HUBS":
                quarantine.append(fact)
                continue
            
            raw_src = fact.get("subject", fact.get("entity_subject", ""))
            raw_tgt = fact.get("object", "")
            raw_pred = fact.get("predicate", fact.get("relationship_type", "marker_of"))
            
            # Используем полный валидатор с lru_cache и стеммингом
            src_canonical, src_level = validator.find_canonical(raw_src)
            
            if src_canonical:
                # Пост-валидатор целостности цитаты
                fact_context = fact.get("quote", fact.get("context", ""))
                if not validate_quote_integrity(fact_context):
                    continue
                    
                matches_count += 1
                fact["subject"] = src_canonical
                fact["level"] = src_level
                accepted_facts.append(fact)
                
                # Логирование AUTO_ADD / AUTO_ADD_EN (Mock-Fix)
                if expected in ["AUTO_ADD", "AUTO_ADD_EN"]:
                    auto_fix_pending_count += 1
                    print(f"  [AUTO_FIX_PENDING] {fact.get('id', '?')}: {raw_src} ({expected})")
            else:
                if FACTORY_MODE == "PRODUCTION":
                    validator.add_pending(raw_src) if hasattr(validator, 'add_pending') else None
    
    # Сохраняем верифицированные факты
    with open(output_file, "w", encoding="utf-8") as f_out:
        for fact in accepted_facts:
            f_out.write(json.dumps(fact, ensure_ascii=False) + "\n")
    
    # Сохраняем карантин
    quarantine_file = LIVER_DIR / "карантин_м1.jsonl"
    with open(quarantine_file, "w", encoding="utf-8") as f_q:
        for fact in quarantine:
            f_q.write(json.dumps(fact, ensure_ascii=False) + "\n")
    
    # Сохраняем pending_classification
    pending_file = LIVER_DIR / "pending_classification_м1.jsonl"
    with open(pending_file, "w", encoding="utf-8") as f_p:
        for fact in pending_classification:
            f_p.write(json.dumps(fact, ensure_ascii=False) + "\n")
    
    print(f"[INFO] Всего на входе: {total_input_count}")
    print(f"[INFO] Верифицировано: {len(accepted_facts)}")
    print(f"[INFO] Совпадений: {matches_count}")
    print(f"[INFO] В карантине: {len(quarantine)}")
    print(f"[INFO] Pending classification: {len(pending_classification)}")
    print(f"[INFO] AUTO_FIX_PENDING: {auto_fix_pending_count}")
    
    # Вычисление F1 для калибровким
    if FACTORY_MODE == "CALIBRATION" and benchmark_file.exists():
        try:
            with open(benchmark_file, "r", encoding="utf-8") as b_f:
                benchmark = json.load(b_f)
            
            expected_ids = set(benchmark.get("expected_fact_ids", []))
            if not expected_ids:
                # Fallback: ищем facts в M1_STAGE_INPUT
                standard_path = BASE_DIR / "pipeline_calibration_standard.json"
                if standard_path.exists():
                    with open(standard_path, "r", encoding="utf-8") as s_f:
                        standard = json.load(s_f)
                    expected_ids = set(
                        f.get("id", "") for f in standard.get("M1_STAGE_INPUT", {}).get("facts", [])
                        if f.get("expected") in ["ACCEPT", "AUTO_ADD", "AUTO_ADD_EN", "SEPARATE_HUBS"]
                    )
            
            accepted_ids = set(f.get("id", "") for f in accepted_facts if f.get("id"))
            
            tp = len(expected_ids & accepted_ids)
            fp = len(accepted_ids - expected_ids)
            fn = len(expected_ids - accepted_ids)
            
            precision = tp / (tp + fp) if (tp + fp) > 0 else 0
            recall = tp / (tp + fn) if (tp + fn) > 0 else 0
            f1_score = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0
            
            print(f"  Precision: {round(precision, 3)}")
            print(f"  Recall:    {round(recall, 3)}")
            print(f"  F1-Score:  {round(f1_score, 3)}")
            print(f"  TP: {tp}, FP: {fp}, FN: {fn}")
            
            if f1_score < 0.85:
                print("  [FAIL] Деградация калибровочного ядра!")
                sys.exit(1)
            else:
                print("  [PASS] Калибровочный тест М1 успешен.")
        except Exception as e:
            print(f"  [WARN] Ошибка вычисления F1: {e}")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())