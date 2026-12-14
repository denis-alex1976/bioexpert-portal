# m1_post_deduplicator.py (v2.0_TABLE_MASKS)
import json
import hashlib
from pathlib import Path
from collections import defaultdict

# v2.0: Интеграция FilterManager
from filter_manager import get_filter_manager

TABLE_MASK_THRESHOLD = 5  # После 5 повторений — генерируем маску


def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = (BASE_DIR / ".." / ".." / "LIVER").resolve()
    
    # v2.0: Инициализация FilterManager
    fm = get_filter_manager()
    
    input_file = LIVER_DIR / "одиночные_факты_м1_верифицированные.jsonl"
    
    if not input_file.exists():
        print("[DEDUP] [INFO] Нет верифицированных фактов для дедупликации.")
        return 0
        
    unique_facts = []
    seen_hashes = set()
    dup_count = 0
    
    # v2.0: Счётчик табличных паттернов
    table_patterns = defaultdict(int)
    learned_masks = 0

    with open(input_file, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            fact = json.loads(line)
            
            src = str(fact.get("subject", "")).lower().strip()
            tgt = str(fact.get("object", "")).lower().strip()
            pred = str(fact.get("predicate", "")).lower().strip()
            
            page_val = fact.get("source_page", fact.get("page_numbers", "0"))
            page = str(page_val)
            
            file_name = str(fact.get("source_file", "unknown"))
            
            fact_hash = hashlib.md5(f"{src}_{pred}_{tgt}_{page}_{file_name}".encode('utf-8')).hexdigest()
            
            if fact_hash in seen_hashes:
                dup_count += 1
                
                # v2.0: Табличные маски — отслеживаем повторяющиеся шапки
                if src.startswith("|") or "|" in src:
                    pattern_key = src[:80]  # Первые 80 символов субъекта
                    table_patterns[pattern_key] += 1
                    
                    if table_patterns[pattern_key] >= TABLE_MASK_THRESHOLD:
                        # Генерируем маску и отправляем в базу
                        fm.log_rejection("M1.5", pattern_key, "table_mask")
                        learned_masks += 1
                        table_patterns[pattern_key] = 0  # Сброс — маска уже в базе
                
                continue
                
            seen_hashes.add(fact_hash)
            unique_facts.append(fact)
    
    # v2.0: Сохранение обученной базы
    fm.save()

    with open(input_file, "w", encoding="utf-8") as f_out:
        for fact in unique_facts:
            f_out.write(json.dumps(fact, ensure_ascii=False) + "\n")
            
    print(f"\n⚡ [МЕЖМОДУЛЬНЫЙ ДЕДУПЛИКАТОР v2.0]: Санация контура завершена.")
    print(f"  ├─ Допущено уникальных фактов в Цех М2: {len(unique_facts)}")
    print(f"  ├─ Срезано избыточных дубликатов строк: {dup_count}")
    print(f"  └─ Обучено табличных масок: {learned_masks}")
    return 0


if __name__ == "__main__":
    main()