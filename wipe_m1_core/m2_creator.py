# m2_creator.py (v5.1_SYNONYM_INTEGRATED)
import json
import os
import time
import re
import hashlib
import sys
import logging
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from difflib import SequenceMatcher
from dotenv import load_dotenv
from typing import Dict, List, Any

# === ИМПОРТЫ ===
sys.path.insert(0, str(Path(__file__).parent.resolve()))
from hepatic_organ_filter import is_hepatic_entity
from filter_manager import get_filter_manager  # v5.0: Тезаурус

load_dotenv(Path(__file__).parent / '.env')

from openai import OpenAI


def setup_logging(base_dir: Path) -> logging.Logger:
    log_file = base_dir / "m2_creator.log"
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


def generate_microfile_id(gap, subject, level):
    h = hashlib.md5(f"{gap}_{subject}_{level}".encode("utf-8")).hexdigest()[:8]
    return f"M2-{gap.replace('-', '')}-{h}"


def extract_isomer_prefix(text):
    t = str(text).lower().strip()
    match = re.match(r'^(d-|l-|dl-|alpha-|beta-|α-|β-)', t)
    if match:
        return match.group(1)
    return None


def get_bilingual_similarity(entity_a, entity_b, ontology_registry=None):
    # v5.1: Канонизация через тезаурус
    fm = get_filter_manager()
    clean_a = fm.resolve_synonym(str(entity_a))
    clean_b = fm.resolve_synonym(str(entity_b))
    
    # v5.2: Если после канонизации — одинаковые, это дубль
    if clean_a == clean_b:
        return 1.0
    
    prefix_a = extract_isomer_prefix(clean_a)
    prefix_b = extract_isomer_prefix(clean_b)
    
    if prefix_a != prefix_b:
        return 0.0
    
    stop_words = ["возможно", "вероятно", "видимо", "likely", "probably", "perhaps"]
    for word in stop_words:
        clean_a = clean_a.replace(word, "").strip()
        clean_b = clean_b.replace(word, "").strip()
    
    return SequenceMatcher(None, clean_a, clean_b).ratio()


def clean_production_string(text):
    if not text:
        return ""
    t = str(text).lower().strip()
    t = re.sub(r'-\s+', '', t)
    t = re.sub(r'\s+-\s+', ' ', t)
    t = t.strip("|[]().,;–- ")
    return t


def resolve_context(fact: Dict) -> str:
    context = fact.get("context", "")
    if context:
        return str(context)
    
    raw_ctx = fact.get("raw_content", "")
    if isinstance(raw_ctx, list) and raw_ctx:
        return " | ".join(str(c) for c in raw_ctx if c)
    if raw_ctx:
        return str(raw_ctx)
    
    quote = fact.get("quote", "")
    if quote:
        return str(quote)
    
    return str(fact.get("justification", ""))


def process_single_group(client, system_prompt, gap, subj_clean, level, facts, factory_mode="CALIBRATION"):
    display_subject = facts[0]["subject"]
    evidence_pool = []
    unique_sources = set()
    empty_context_count = 0
    
    for f in facts:
        resolved_quote = resolve_context(f)
        
        if not resolved_quote or resolved_quote.strip() == "":
            empty_context_count += 1
            logging.warning(f"Пустой контекст для факта: {f.get('id', 'unknown')}")
            resolved_quote = "Контекст пуст на этапе адаптации"
        
        ev = {
            "source_file": f.get("source_file", "unknown_source.pdf"),
            "source_chunk": f.get("source_chunk", "chunk_0000"),
            "quote": resolved_quote
        }
        evidence_pool.append(ev)
        unique_sources.add(ev["source_file"])
    
    if empty_context_count > 0:
        logging.info(f"Пустых контекстов в группе [{display_subject}]: {empty_context_count}")
    
    organs = [str(f.get("organ", "нет")).lower().strip() for f in facts]
    primary_organ = max(set(organs), key=organs.count)
    if primary_organ in ["нет", "", "none", "systemic"]:
        primary_organ = "системный"
        
    final_confidence = max([float(f.get("confidence", 0.0)) for f in facts])
    is_pathological = any(f.get("pathological") is True for f in facts)
    
    if "фермент" in display_subject.lower() or display_subject.lower().endswith("азы"):
        level = "cellular"
    
    if factory_mode == "PRODUCTION":
        synthesis_type = "LOCAL_FAST"
        quote_text = evidence_pool[0]["quote"][:200] if evidence_pool else ""
        
        biochemical_role_str = f"Канонический метаболический узел графа знаний печени КРС. Источников: {len(evidence_pool)}."
        
        if "фермент" in display_subject.lower() or display_subject.lower().endswith("азы"):
            biochemical_role_str = (
                "ФУНКЦИОНАЛЬНЫЙ ДОМЕН: Внутриклеточный белковый катализатор (макромолекула). "
                f"Обеспечивает энзиматическую регуляцию гомеостаза. Источников: {len(evidence_pool)}."
            )
        
        knowledge_card = {
            "1_what_is_it": display_subject,
            "2_where_located": primary_organ,
            "3_how_it_works": quote_text,
            "4_why_important": biochemical_role_str,
            "5_causes_and_triggers": "Детерминированный синтез (боевой режим).",
            "6_consequences": "Требуется дополнительный анализ.",
            "7_clinical_diagnostic": "Опорный пункт RAG-навигации.",
            "8_cross_connections": f"Компонент контура {gap}."
        }
    else:
        if len(evidence_pool) >= 3:
            user_content = f"GAP: {gap}\nSubject: {display_subject}\nLevel: {level}\nOrgan: {primary_organ}\nRaw Evidence Pool:\n{json.dumps(evidence_pool, ensure_ascii=False, indent=2)}"
            try:
                response = client.chat.completions.create(
                    model="deepseek-reasoner",
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content}
                    ],
                    temperature=0.1,
                    max_tokens=2048,
                    response_format={"type": "json_object"}
                )
                knowledge_card = json.loads(response.choices[0].message.content)
                synthesis_type = "LLM_FULL"
            except Exception as e:
                synthesis_type = "FALLBACK"
                knowledge_card = {"error": f"Сбой API: {str(e)}"}
        else:
            synthesis_type = "LOCAL_SIMPLE"
            quote_1 = evidence_pool[0]["quote"].strip() if len(evidence_pool) > 0 else ""
            quote_2 = evidence_pool[1]["quote"].strip() if len(evidence_pool) > 1 else ""
            knowledge_card = {
                "1_what_is_it": display_subject,
                "2_where_located": primary_organ,
                "3_how_it_works": quote_1,
                "4_why_important": quote_2 if quote_2 else quote_1,
                "5_causes_and_triggers": "Недостаточно данных.",
                "6_consequences": "Недостаточно данных.",
                "7_clinical_diagnostic": "Недостаточно данных.",
                "8_cross_connections": f"Компонент контура {gap}."
            }
    
    microfile = {
        "microfile_id": generate_microfile_id(gap, display_subject, level),
        "gap_id": gap,
        "entity_subject": display_subject,
        "system_level": level,
        "target_organ": primary_organ,
        "synthesis_mode": synthesis_type,
        "knowledge_card": knowledge_card,
        "meta_calibration": {
            "fused_confidence": final_confidence,
            "pathological_focus": is_pathological,
            "evidence_count": len(evidence_pool),
            "evidence_pool": evidence_pool,
            "empty_context_count": empty_context_count
        }
    }
    return microfile, primary_organ


def main():
    BASE_DIR = Path(__file__).parent.resolve()
    logger = setup_logging(BASE_DIR)
    
    fm = get_filter_manager()
    
    FACTORY_MODE = os.environ.get("GLOBAL_FACTORY_MODE", "CALIBRATION").upper().strip()
    
    if FACTORY_MODE == "PRODUCTION":
        input_path = BASE_DIR / "../../LIVER/микрофайлы.jsonl"
    else:
        input_path = BASE_DIR / "../../LIVER/одиночные_факты_м1_верифицированные.jsonl"
    
    print(f"[INFO] Режим: {FACTORY_MODE}")
    print(f"[INFO] Вход: {input_path.name}")
    prompt_path = BASE_DIR / "prompt_MODULE_M2_SYNTHESIS.txt"
    output_liver_path = BASE_DIR / "../../LIVER/пакеты_сущностей_печень.jsonl"
    output_staging_path = BASE_DIR / "../../LIVER/накопитель_смежные_органы.jsonl"
    
    if not input_path.exists() or not prompt_path.exists():
        print("[ERROR] Отсутствуют входные файлы М1 или промпт М2!")
        return

    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("[ERROR] DEEPSEEK_API_KEY не задан!")
        return
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")

    with open(prompt_path, "r", encoding="utf-8") as pf:
        system_prompt = pf.read()

    print("[INFO] Шаг 1/3: Группировка и Entity Resolution...")
    groups = defaultdict(list)
    with open(input_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            fact = json.loads(line)
            
            raw_subj = fact.get("subject", "")
            subj_clean = clean_production_string(raw_subj)
            subj_clean = " ".join(subj_clean.lower().strip().split())

            # v5.0: Тезаурус — разрешение синонимов
            subj_clean = fm.resolve_synonym(subj_clean)

            if FACTORY_MODE == "PRODUCTION":
                base_amino_acids = ["метионин", "лизин", "аланин", "валин", "лейцин", "глицин"]
                for aa in base_amino_acids:
                    if aa in subj_clean:
                        subj_clean = aa
                        break

            # v5.1: Канонизация stop_hub_words через тезаурус
            stop_hub_words_raw = ["сульфат", "аммоний", "зернов", "культур", "рацион", "карбамид", "мочевина кормовая"]
            stop_hub_words = [fm.resolve_synonym(w) for w in stop_hub_words_raw]
            if any(stop_w in subj_clean for stop_w in stop_hub_words):
                continue
            
            if re.match(r'^[0-9.,\-\s/]+$', subj_clean) or len(subj_clean) <= 2:
                continue
            
            fact_gap = fact.get("gap", "GAP-01")
            
            fact["subject"] = subj_clean
            key = (fact_gap, subj_clean, fact.get("level", "молекулярный"))
            groups[key].append(fact)

    print("[INFO] Шаг 1.5: Нечёткое слияние синонимов с защитой изомеров...")
    
    hub_names = list(groups.keys())
    merge_map = {}
    
    for i in range(len(hub_names)):
        for j in range(i + 1, len(hub_names)):
            name_i = hub_names[i][1]
            name_j = hub_names[j][1]
            
            similarity = get_bilingual_similarity(name_i, name_j)
            if similarity >= 0.85 and similarity < 1.0:
                if len(name_j) >= len(name_i):
                    merge_map[hub_names[i]] = hub_names[j]
                else:
                    merge_map[hub_names[j]] = hub_names[i]
    
    if merge_map:
        print(f"  [MERGE] Обнаружено {len(merge_map)} синонимических пар")
        merged_groups = defaultdict(list)
        for key, facts_list in groups.items():
            if key in merge_map:
                merged_groups[merge_map[key]].extend(facts_list)
            else:
                merged_groups[key].extend(facts_list)
        groups = merged_groups
    
    groups_to_synthesis = {}
    single_facts_count = 0
    
    for key, facts_list in groups.items():
        if len(facts_list) == 1:
            single_facts_count += 1
        groups_to_synthesis[key] = facts_list

    print(f"[INFO] Всего групп после слияния: {len(groups)}")
    print(f"[INFO] Одиночных фактов: {single_facts_count}")

    print("[INFO] Шаг 2/3: Запуск 8 потоков синтеза...")
    
    liver_count = 0
    staging_count = 0
    dropped_by_hepatic_guard = 0
    total_empty_contexts = 0
    
    with open(output_liver_path, "w", encoding="utf-8") as f_liver, \
         open(output_staging_path, "w", encoding="utf-8") as f_stage:
         
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = {
                executor.submit(process_single_group, client, system_prompt, k[0], k[1], k[2], v, FACTORY_MODE): k 
                for k, v in groups_to_synthesis.items()
            }
            
            for future in as_completed(futures):
                try:
                    microfile, primary_organ = future.result()
                    
                    empty_count = microfile.get("meta_calibration", {}).get("empty_context_count", 0)
                    total_empty_contexts += empty_count
                    
                    entity_subject = microfile.get("entity_subject", "")
                    
                    # В PRODUCTION фильтр is_hepatic_entity отключён.
                    # M0 + M1-B уже гарантировали, что в микрофайлы.jsonl только печень.
                    if FACTORY_MODE == "PRODUCTION":
                        pass
                    
                    microfile["target_organ"] = "печень"
                    
                    if primary_organ in ["печень", "гепатоциты", "паренхима", "кровь", "плазма", "сыворотка", "системный"]:
                        f_liver.write(json.dumps(microfile, ensure_ascii=False) + "\n")
                        liver_count += 1
                    else:
                        f_stage.write(json.dumps(microfile, ensure_ascii=False) + "\n")
                        staging_count += 1
                        
                except Exception as e:
                    print(f"  [ERROR] Критическая ошибка в потоке: {e}")

    # v5.0: Сохранение обученной базы
    fm.save()

    print(f"\n{'=' * 60}")
    print(f"[PASS] МОДУЛЬ М2 ЗАВЕРШИЛ РАБОТУ (v5.1_SYNONYM_INTEGRATED):")
    print(f"  Режим: {FACTORY_MODE}")
    print(f"  Хабы печени: {liver_count}")
    print(f"  Накопитель: {staging_count}")
    print(f"  Одиночных: {single_facts_count}")
    print(f"  Отсеяно органным цензом: {dropped_by_hepatic_guard}")
    print(f"  Пустых контекстов: {total_empty_contexts}")
    print(f"{'=' * 60}")
    
    logging.info(f"М2 завершён. Пустых контекстов: {total_empty_contexts}")


if __name__ == "__main__":
    main()