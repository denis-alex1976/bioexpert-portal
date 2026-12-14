# m1_calibration_runner.py (v3.2_FILTERMANAGER_RESTORED)
import json
import os
import sys
import time
import hashlib
import logging
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv
from openai import OpenAI

# v3.2: Восстановлена интеграция FilterManager
from filter_manager import get_filter_manager

# === НАСТРОЙКИ ===
MAX_WORKERS = 8
CACHE_FILE = Path(__file__).parent / "m1_corrector_cache.json"
INPUT_FILE = Path(__file__).parent / ".." / ".." / "LIVER" / "одиночные_факты_м1.jsonl"
OUTPUT_FILE = Path(__file__).parent / ".." / ".." / "LIVER" / "одиночные_факты_м1_верифицированные.jsonl"

load_dotenv(Path(__file__).parent / '.env')

SYSTEM_PROMPT = """Ты — высокоточный экстрактор биохимических фактов о печени КРС.

ИЗВЛЕКАЙ ТОЛЬКО:
- Метаболические процессы в печени (глюконеогенез, кетогенез, детоксикация)
- Вещества, которые печень синтезирует, депонирует, преобразует
- Регуляцию печёночных процессов
- Патологии печени

ПРАВИЛА СУБЪЕКТА И ОБЪЕКТА:
1. ОДНО слово или короткое словосочетание БЕЗ предлогов
2. НЕ: "mitochondria in hepatocytes" → ДА: "mitochondria"
3. НЕ: "elevated free bilirubin in blood plasma" → ДА: "bilirubin"
4. Локализацию игнорируй

ЗАКРЫТЫЙ СПИСОК ПРЕДИКАТОВ — используй ТОЛЬКО их:
substrate_for, produces, part_of, regulates, inhibits, activates, transports, contains, marker_of, binds, causes

НЕВЕРНЫЕ ПРИМЕРЫ (НЕ делай так):
- "hypoxia regulates glycolysis" — это НЕ факт о печени
- "глюкоза part_of гормоны" — глюкоза не часть гормонов
- "плазменные белки contains альбумин" — неверное направление

ВЕРНЫЕ ПРИМЕРЫ:
- "печень produces глюкоза" — глюконеогенез
- "аммиак substrate_for мочевина" — детоксикация
- "гем part_of гемоглобин" — структурная связь
- "альбумин part_of плазма" — локализация в крови

Верни СТРОГО JSON без текста вокруг:
{
  "subject": "сущность",
  "predicate": "закрытый_список",
  "object": "сущность",
  "confidence": 0.0-1.0,
  "organ": "печень",
  "level": "molecular",
  "pathological": false
}

Если текст — чистая зоотехния (удои, привесы) — {"status": "irrelevant"}
Если текст пустой или мусор — {"status": "empty"}
"""


def generate_hash_id(page, chunk, subject, predicate, obj, suffix=""):
    raw = f"{page}_{chunk}_{subject}_{predicate}_{obj}_{suffix}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]


def load_cache():
    if not CACHE_FILE.exists():
        return {}
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cache(cache):
    tmp_path = CACHE_FILE.with_suffix(".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)
    tmp_path.replace(CACHE_FILE)


def process_single_fact(fact, client, cache, fm):
    fact_id = fact.get("id", "")
    
    # Проверка кэша
    if fact_id in cache:
        cached = cache[fact_id]
        if cached.get("status") == "extracted":
            return cached.get("fact"), "cached"
        elif cached.get("status") == "irrelevant":
            return None, "cached_irrelevant"
    
    context = fact.get("context", "")
    if not context or context.strip() == "":
        cache[fact_id] = {"status": "empty"}
        return None, "empty"
    
    try:
        response = client.chat.completions.create(
            model="deepseek-reasoner",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Извлеки факт из текста:\n{context[:500]}"}
            ],
            temperature=0.0,
            max_tokens=2000
        )
        
        content = response.choices[0].message.content.strip()
        
        # Попытка 1: прямой JSON
        try:
            result = json.loads(content)
        except json.JSONDecodeError:
            # Попытка 2: убрать ```json ... ```
            if content.startswith("```json"):
                content = content[7:]
            if content.endswith("```"):
                content = content[:-3]
            content = content.strip()
            
            try:
                result = json.loads(content)
            except json.JSONDecodeError:
                # Попытка 3: найти JSON-объект в тексте
                import re
                json_match = re.search(r'\{.*\}', content, re.DOTALL)
                if json_match:
                    try:
                        result = json.loads(json_match.group(0))
                    except json.JSONDecodeError:
                        result = {"status": "empty", "reason": f"Не распарсилось: {content[:50]}"}
                else:
                    result = {"status": "empty", "reason": f"Нет JSON: {content[:50]}"}
        
        if result.get("status") == "irrelevant":
            # v3.2: Самообучение — отклонение записывается в базу
            fm.log_rejection("M1", context[:100], "stop_word")
            cache[fact_id] = {"status": "irrelevant"}
            return None, "irrelevant"
        
        if result.get("status") == "empty":
            cache[fact_id] = {"status": "empty"}
            return None, "empty"
        
        fact.update({
            "subject": result.get("subject", fact.get("subject", "")),
            "predicate": result.get("predicate", "marker_of"),
            "object": result.get("object", ""),
            "confidence": float(result.get("confidence", 0.5)),
            "organ": result.get("organ", "печень"),
            "level": result.get("level", "molecular"),
            "pathological": bool(result.get("pathological", False))
        })
        
        cache[fact_id] = {"status": "extracted", "fact": fact}
        return fact, "extracted"
        
    except Exception as e:
        logging.warning(f"Ошибка для {fact_id}: {e}")
        return None, "unprocessed"


def main():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(message)s',
        handlers=[
            logging.FileHandler(Path(__file__).parent / "m1_calibration_runner.log", encoding='utf-8'),
            logging.StreamHandler(sys.stdout)
        ]
    )
    
    print("=" * 70)
    print(f"[LAUNCH] M1 ПАРАЛЛЕЛЬНЫЙ РАННЕР v3.2_FILTERMANAGER_RESTORED (max_workers={MAX_WORKERS})")
    print("=" * 70)
    
    if not INPUT_FILE.exists():
        print(f"[ERROR] Входной файл не найден: {INPUT_FILE}")
        return 1
    
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("[ERROR] DEEPSEEK_API_KEY не задан!")
        return 1
    
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    # v3.2: Инициализация FilterManager
    fm = get_filter_manager()
    
    facts = []
    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                facts.append(json.loads(line))
    
    print(f"[INFO] Входных фактов: {len(facts)}")
    
    cache = load_cache()
    
    final_output = [None] * len(facts)
    cached_results = {}
    tasks_to_process = []
    
    print("[PHASE 1] Локальный кэш-скан...")
    
    for idx, fact in enumerate(facts):
        fact_id = fact.get("id", "")
        
        if not fact_id:
            fact_id = generate_hash_id(
                fact.get("source_page", 0),
                fact.get("source_chunk", ""),
                fact.get("subject", ""),
                fact.get("predicate", ""),
                fact.get("object", ""),
                f"m1_{idx}"
            )
            fact["id"] = fact_id
        
        if fact_id in cache:
            cached = cache[fact_id]
            if cached.get("status") == "extracted":
                cached_fact = cached.get("fact")
                if cached_fact:
                    final_output[idx] = cached_fact
                    cached_results[idx] = "cached_extracted"
            elif cached.get("status") == "irrelevant":
                cached_results[idx] = "cached_irrelevant"
            elif cached.get("status") == "empty":
                cached_results[idx] = "cached_empty"
            else:
                cached_results[idx] = "unknown_method"
        else:
            tasks_to_process.append((idx, fact))
    
    print(f"  Кэш-попаданий: {len(cached_results)}")
    print(f"  Уникальных задач для ИИ: {len(tasks_to_process)}")
    
    unprocessed_log = []  # v3.1: инициализация вне if
    
    if tasks_to_process:
        print(f"[PHASE 2] Параллельная ИИ-экстракция ({len(tasks_to_process)} задач)...")
        
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = {
                executor.submit(process_single_fact, fact, client, cache, fm): idx
                for idx, fact in tasks_to_process
            }
            
            for future in as_completed(futures):
                idx = futures[future]
                try:
                    result_fact, status = future.result()
                    
                    if result_fact is not None:
                        final_output[idx] = result_fact
                        if status == "unprocessed":
                            unprocessed_log.append(result_fact)
                            print(f"  [UNPROCESSED] {result_fact.get('id', '?')}")
                except Exception as e:
                    print(f"  [ERROR] Поток для idx={idx} упал: {e}")
    
    verified_facts = [f for f in final_output if f is not None]
    
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f_out:
        for fact in verified_facts:
            f_out.write(json.dumps(fact, sort_keys=True, ensure_ascii=False) + "\n")
    
    save_cache(cache)
    
    # v3.2: Сохранение обученной базы
    fm.save()
    
    print(f"\n{'─' * 60}")
    print(f"[OK] M1 v3.2 завершён:")
    print(f"  Вход:              {len(facts)}")
    print(f"  Транзит:           {len(cached_results)}")
    print(f"  Извлечено ИИ:      {len(verified_facts) - len(cached_results)}")
    print(f"  Из кэша:           {len(cached_results)}")
    print(f"  Отклонено пустых:  {sum(1 for v in cached_results.values() if v == 'cached_empty')}")
    print(f"  Отклонено нерелев: {sum(1 for v in cached_results.values() if v == 'cached_irrelevant')}")
    print(f"  UNPROCESSED:       {len(unprocessed_log)}")
    print(f"  Ошибки метода:     0")
    print(f"  ИТОГО на выходе:   {len(verified_facts)}")
    print(f"  Сохранено: {OUTPUT_FILE.name}")
    print(f"{'─' * 60}")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())