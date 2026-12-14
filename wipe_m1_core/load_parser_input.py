# load_parser_input.py (v5.0_SELF_LEARNING)
import json
import re
import os
import hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from openai import OpenAI
from dotenv import load_dotenv

# v5.0: Интеграция FilterManager
from filter_manager import get_filter_manager

CACHE_PATH = Path(__file__).parent.resolve() / "load_corrector_cache.json"

# Автономность: Пути через ENV
PARSER_OUTPUT_DIR = Path(os.environ.get("PARSER_OUTPUT_DIR", "D:/АЛЬГИМЕД/RAG/PARSER.WIPE/output"))
CALIBRATION_FILE = Path(os.environ.get("CALIBRATION_FILE", "D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/calibration_etalon.jsonl"))
LIVER_DIR = Path(os.environ.get("LIVER_DIR", "D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER"))
OUTPUT_FILE = Path(os.environ.get("M0_OUTPUT_FILE", LIVER_DIR / "одиночные_факты_м1.jsonl"))
MODE = os.environ.get("M0_MODE", "calibration")

FILE_BLACKLIST_MARKERS = ["anatomy", "atlas", "morphology"]

CAPTION_PATTERNS = [
    r'^(figure|fig|рис|рисунок)\s+\d+[\d\s.-]*',
]


def load_cache():
    if CACHE_PATH.exists():
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_cache(cache_data):
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache_data, f, ensure_ascii=False, indent=2)


def ai_adaptive_triage(client, text_block):
    prompt = f"""
    Ты — эксперт-биохимик КРС. Проанализируй текст и определи, относится ли он к печени или крови КРС.
    Текст: "{text_block}"
    Если это чистая зоотехния других органов (лактация в вымени, маститы, пищеварение в кишечнике) — is_relevant = false.
    Если это показатели крови, орнитиновый цикл, ферменты печени, метаболизм аминокислот/углеводов — is_relevant = true.
    
    Ответь СТРОГО в формате JSON:
    {{
      "is_relevant": true или false,
      "domain": "биохимия" | "токсикология" | "фармакология" | "none"
    }}
    """
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"},
            max_tokens=80
        )
        return json.loads(response.choices[0].message.content)
    except:
        return {"is_relevant": True, "domain": "unknown"}


def get_input_files():
    if MODE == "calibration":
        if CALIBRATION_FILE.exists():
            return [CALIBRATION_FILE]
        else:
            print(f"[ERROR] Калибровочный файл не найден: {CALIBRATION_FILE}")
            return []
    else:
        if PARSER_OUTPUT_DIR.exists():
            return [f for f in PARSER_OUTPUT_DIR.glob("*.jsonl") if f.name != "archive"]
        else:
            print(f"[ERROR] Директория парсера не найдена: {PARSER_OUTPUT_DIR}")
            return []


def is_transit_record(fact_chunk):
    method = fact_chunk.get("extraction_method", "text_parse")
    if method in ["table_parse", "jsonl_embedded_parse"] and fact_chunk.get("subject"):
        return True
    return False


def is_blacklisted_file(source_file: str) -> bool:
    source_lower = source_file.lower()
    return any(marker in source_lower for marker in FILE_BLACKLIST_MARKERS)


def is_caption(text: str) -> bool:
    for pattern in CAPTION_PATTERNS:
        if re.match(pattern, text.strip(), re.IGNORECASE):
            return True
    return False


def main():
    load_dotenv()
    
    # v5.0: Инициализация FilterManager
    fm = get_filter_manager()
    
    print("=" * 70)
    print(f"[LAUNCH] ЗАГРУЗЧИК v5.0: SELF_LEARNING (MODE={MODE})")
    print("=" * 70)

    api_key = os.getenv("DEEPSEEK_API_KEY")
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com") if api_key else None

    cache = load_cache()
    
    anchor_markers = [
        "печен", "liver", "гепат", "hepat", "билируб", "bilirub", "глюкоз", "glucos",
        "аммиак", "ammonia", "мочевин", "urea", "желч", "bile", "biliary", "паренхим", "parench",
        "глюконео", "gluconeo", "орнитин", "ornith", "ацетил", "acetyl", "гликог", "glycog"
    ]
    
    global_stop_words = [
        "вымя", "udder", "лактаци", "lactat", "кишечн", "intestine", "рубец", "rumen",
        "сычуг", "желудок", "пород", "бычк", "тёлк", "удой", "привес", "мясн",
        "duodenum", "jejunum", "enterocyte", "mastitis", "milk production", "milk fat",
        "heart", "cardiac", "ventricl", "aort", "arter", "atrium",
        "lung", "pulmon", "kidney", "renal", "spleen",
        "сердц", "аорт", "желудочк", "легочн", "легк", "почк", "селезен"
    ]

    precise_hepatic_phrases = [
        "in the liver", "by the liver", "from liver", "hepatic synthesis",
        "fetal liver", "liver cell"
    ]

    input_files = get_input_files()
    if not input_files:
        print("[WARN] Нет входных файлов.")
        return 0

    total_processed_facts = 0
    filtered_records = []
    dropped_by_organ_stop = 0
    dropped_by_blacklist = 0
    dropped_by_caption = 0
    dropped_by_learned = 0
    passed_by_anchor = 0
    passed_by_cache = 0
    passed_as_transit = 0
    tasks_to_check = []
    seen_md5_keys = set()

    for jsonl_file in input_files:
        print(f"\n[FILE] Обработка: {jsonl_file.name}")
        
        with open(jsonl_file, "r", encoding="utf-8") as f:
            for line_num, line_str in enumerate(f, 1):
                if not line_str.strip():
                    continue
                    
                try:
                    fact_chunk = json.loads(line_str)
                except json.JSONDecodeError:
                    print(f"[ERROR] Строка {line_num}: невалидный JSON")
                    continue
                
                chunk_key = fact_chunk.get("id", f"unknown_{line_num}")
                raw_context = fact_chunk.get("context", "")
                extraction_method = fact_chunk.get("extraction_method", "text_parse")
                source_file = fact_chunk.get("source_file", "")
                
                if not raw_context or len(raw_context.strip()) < 15:
                    continue
                
                if is_transit_record(fact_chunk):
                    passed_as_transit += 1
                    total_processed_facts += 1
                    filtered_records.append(fact_chunk)
                    continue
                
                context_lower = raw_context.lower().strip()
                
                if is_caption(raw_context.strip()):
                    dropped_by_caption += 1
                    continue
                
                # v5.0: Learned stop words через FilterManager
                if fm.check_stop_word(context_lower):
                    dropped_by_learned += 1
                    continue
                
                is_blacklisted = is_blacklisted_file(source_file)
                if is_blacklisted:
                    if not any(token in context_lower for token in ["liver", "hepatic", "печен"]):
                        dropped_by_blacklist += 1
                        continue
                
                is_milk_fever = "milk fever" in context_lower

                line_md5 = hashlib.md5(context_lower.encode('utf-8')).hexdigest()

                total_processed_facts += 1

                # v5.1: Сначала якоря — если есть «печень/liver/hepat», пропускаем
                if any(phrase in context_lower for phrase in precise_hepatic_phrases) or \
                   any(anchor in context_lower for anchor in anchor_markers) or is_milk_fever:
                    passed_by_anchor += 1
                    filtered_records.append(fact_chunk)
                    continue

                # v5.1: Потом стоп-слова — только если якорей нет
                if any(stop_w in context_lower for stop_w in global_stop_words) and not is_milk_fever:
                    dropped_by_organ_stop += 1
                    # v5.0: Самообучение
                    fm.log_rejection("M0", context_lower, "stop_word")
                    continue
                
                if line_md5 in cache:
                    passed_by_cache += 1
                    triage = cache[line_md5]
                    if triage.get("is_relevant"):
                        filtered_records.append(fact_chunk)
                    else:
                        dropped_by_organ_stop += 1
                    continue
                
                if client:
                    tasks_to_check.append((line_md5, raw_context[:300], fact_chunk))
                else:
                    filtered_records.append(fact_chunk)

    if tasks_to_check and client:
        print(f"\n[AI] ИИ-триаж: {len(tasks_to_check)} записей...")
        with ThreadPoolExecutor(max_workers=16) as executor:
            future_to_task = {
                executor.submit(ai_adaptive_triage, client, text): (key, rec)
                for key, text, rec in tasks_to_check
            }
            for future in as_completed(future_to_task):
                key, raw_rec = future_to_task[future]
                try:
                    res = future.result()
                    cache[key] = res
                    if res.get("is_relevant"):
                        filtered_records.append(raw_rec)
                    else:
                        dropped_by_organ_stop += 1
                        # v5.0: Самообучение — ИИ отклонил
                        fm.log_rejection("M0", raw_rec.get("context", "").lower().strip(), "stop_word")
                except Exception as e:
                    print(f"[WARN] Ошибка ИИ-триажа: {e}")
                    filtered_records.append(raw_rec)
        save_cache(cache)

    # v5.0: Сохранение обученной базы
    fm.save()

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f_out:
        for rec in filtered_records:
            f_out.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"\n{'─' * 60}")
    print(f"[OK] Пре-фильтрация завершена (MODE={MODE}):")
    print(f"  Всего записей обработано:    {total_processed_facts}")
    print(f"  Транзитом (table/jsonl):      {passed_as_transit}")
    print(f"  По якорям (без ИИ):           {passed_by_anchor}")
    print(f"  По кэшу:                      {passed_by_cache}")
    print(f"  Отсеяно стоп-словами:         {dropped_by_organ_stop}")
    print(f"  Отсеяно Learned:              {dropped_by_learned}")
    print(f"  Отсеяно Blacklist:            {dropped_by_blacklist}")
    print(f"  Отсеяно Caption:              {dropped_by_caption}")
    print(f"  ИТОГО на выходе:              {len(filtered_records)}")
    print(f"  Сохранено: {OUTPUT_FILE.name}")
    print(f"{'─' * 60}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())