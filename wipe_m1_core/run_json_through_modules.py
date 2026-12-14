# run_json_through_modules.py
import os
import json
import time
import shutil
import logging
import hashlib
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / '.env')

from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

# Настройка логирования
LOG_DIR = Path(__file__).parent / "../../LIVER/logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)s | %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / f"m1_run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log", encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

from openai import OpenAI 
from m1_extractor import M1Extractor
from input_validator import InputJsonValidator

file_write_lock = Lock()

def load_text_file(path: Path) -> str:
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()

def append_to_jsonl(file_path: Path, data_list: list):
    if not data_list:
        return
    with file_write_lock:
        with open(file_path, 'a', encoding='utf-8') as f:
            for item in data_list:
                f.write(json.dumps(item, ensure_ascii=False) + '\n')

def extract_chunks(doc_data: dict) -> list:
    """Нормализует оба формата: словарь chunk_XXXX и массив chunks."""
    if "chunks" in doc_data and isinstance(doc_data["chunks"], list):
        return doc_data["chunks"]
    
    chunks = []
    for key, value in doc_data.items():
        if key.startswith("chunk_") and isinstance(value, dict):
            idx_parts = key.split("_")
            chunk_idx = int(idx_parts[1]) if len(idx_parts) > 1 and idx_parts[1].isdigit() else 0
            
            chunk = {
                "chunk_index": chunk_idx,
                "text": value.get("content", value.get("text", "")),
                "format": value.get("format", "text"),
                "page_numbers": value.get("page_numbers", []),
                "section_path": value.get("section_path", "ROOT")
            }
            chunks.append(chunk)
    
    chunks.sort(key=lambda x: x["chunk_index"])
    return chunks

def process_single_chunk(client, text_context):
    """Вызывается для каждого чанка. Извлекает ПОЛНЫЙ триплет v5.0 через DeepSeek."""
    
    prompt = f"""
    Ты — главный онтолог и биохимик ветеринарной медицины КРС. 
    Изучи текст клинической физиологии печени КРС и извлеки из него ПОЛНЫЙ метаболический или структурный триплет отношений.
    
    Текст для анализа: "{text_context}"
    
    ПРАВИЛА ИЗВЛЕЧЕНИЯ:
    1. subject (Субъект) — действующее вещество, молекула, фермент, органелла (строго в именительном падеже, ед. числе, например: "аммиак", "глюкоза", "митохондрии").
    2. predicate (Предикат) — строго один из канонических типов связей:
       - part_of (если субъект структурно входит во что-то)
       - substrate_for (если субъект превращается в другое вещество в ходе реакции)
       - produces (если субъект синтезирует/выделяет продукт)
       - regulates (если субъект активирует или ингибирует процесс/фермент)
       - marker_of (если субъект указывает на клиническую норму/патологию)
    3. object (Объект) — конечное вещество, продукт, орган или патология, с которой связан субъект (строго в именительном падеже, ед. числе, например: "мочевина", "пируват", "гликоген").
    
    Определи целевую GAP-зону (GAP-01...GAP-20) и системный уровень (молекулярный, субклеточный, клеточный, органный).

    Ответь СТРОГО в формате JSON:
    {{
      "is_relevant": true,
      "subject": "канонический субъект",
      "predicate": "part_of" | "substrate_for" | "produces" | "regulates" | "marker_of",
      "object": "канонический объект",
      "gap": "GAP-XX",
      "level": "молекулярный" | "субклеточный" | "клеточный" | "органный",
      "confidence": float от 0.0 до 1.0,
      "domain": "биохимия" | "токсикология" | "фармакология"
    }}
    """
    
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"},
            max_tokens=200
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        return None

def run_pipeline():
    BASE_DIR = Path(__file__).parent.resolve()
    
    config_path = BASE_DIR / "orchestrator_config_v1.0.json"
    with open(config_path, 'r', encoding='utf-8') as f:
        config = json.load(f)
        
    paths = config["paths"]
    llm_cfg = config["llm_config"]
    
    input_dir = (BASE_DIR / paths["relative_input_dir"]).resolve()
    out_dir = (BASE_DIR / paths["relative_output_dir"]).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    
    input_quarantine_dir = input_dir / "_quarantine"
    input_quarantine_dir.mkdir(parents=True, exist_ok=True)
    
    microfiles_path = out_dir / "микрофайлы.jsonl"
    links_path = out_dir / "связи.jsonl"
    quarantine_path = out_dir / "карантин.jsonl"
    staging_organs_path = out_dir / "смежные_органы_накопитель.jsonl"
    
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("🛑 КРИТИЧЕСКАЯ ОШИБКА: Переменная окружения DEEPSEEK_API_KEY не найдена!")
        return

    client = OpenAI(api_key=api_key, base_url=llm_cfg["api_base"])
    
    validator = InputJsonValidator(str(BASE_DIR / paths["gaps_config"]))
    
    json_files = [f for f in input_dir.glob("*.jsonl") if f.is_file()]
    if not json_files:
        print(f"🛑 Ошибка: Входная директория пуста или не найдена: {input_dir}")
        return

    print(f"🚀 Запуск M1 (DeepSeek-V3). Найдено файлов: {len(json_files)}")
    logger.info(f"Запуск M1. Файлов: {len(json_files)}")
    start_total_time = time.time()
    
    for json_file in json_files:
        print(f"\n🔍 [ПРЕДПРОЦЕССИНГ] Проверка файла: {json_file.name}")
        is_passed, validation_report = validator.validate_file(json_file)
        
        if not is_passed:
            print(f"❌ ФАЙЛ НЕ ПРОШЕЛ ВАЛИДАЦИЮ! Перенос в карантин.")
            report_file_path = input_quarantine_dir / f"report_{json_file.stem}.txt"
            with open(report_file_path, 'w', encoding='utf-8') as rf:
                rf.write(validation_report)
                
            shutil.move(str(json_file), str(input_quarantine_dir / json_file.name))
            continue
            
        print(f"✅ Файл успешно прошёл все 7 тестов (PASS). Передача в М1.")
        
        with open(json_file, 'r', encoding='utf-8') as f:
            doc_data = {"chunks": []}
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    doc_data["chunks"].append({
                        "chunk_index": int(str(rec.get("source_chunk", "0")).replace("chunk_", "")) if rec.get("source_chunk") else 0,
                        "text": rec.get("context", ""),
                        "format": rec.get("source_format", "text"),
                        "page_numbers": [rec.get("source_page", 0)],
                        "section_path": rec.get("section", "ROOT"),
                        "source_file": rec.get("source_file", json_file.name)
                    })
                except json.JSONDecodeError:
                    continue

        chunks = extract_chunks(doc_data)
        if not chunks:
            print(f"   ⚠️ Чанки пусты после нормализации. Пропуск.")
            continue
            
        print(f"   ⚡ Запуск 8 параллельных потоков DeepSeek для {len(chunks)} чанков...")
        
        with ThreadPoolExecutor(max_workers=config["concurrency"]["max_workers"]) as executor:
            futures = [
                executor.submit(process_single_chunk, client, chunk.get("text", ""))
                for chunk in chunks
            ]
            
            processed_count = 0
            for future, chunk in zip(as_completed(futures), chunks):
                res_json = future.result()
                
                if res_json and res_json.get("is_relevant"):
                    fact_out = {
                        "id": hashlib.sha256(f"{chunk.get('source_file', json_file.name)}_{chunk.get('chunk_index', 0)}".encode()).hexdigest(),
                        "format_version": "1.0",
                        "category": "raw_production_stream",
                        "source_file": chunk.get("source_file", json_file.name),
                        "source_page": chunk.get("page_numbers", [0])[0] if chunk.get("page_numbers") else 0,
                        "source_chunk": chunk.get("chunk_index", 0),
                        "context": chunk.get("text", ""),
                        "subject": res_json.get("subject"),
                        "predicate": res_json.get("predicate"),
                        "object": res_json.get("object"),
                        "gap": res_json.get("gap", "GAP-01"),
                        "level": res_json.get("level", "молекулярный"),
                        "confidence": res_json.get("confidence", 0.9),
                        "domain": res_json.get("domain", "биохимия"),
                        "organ": "печень",
                        "quote": chunk.get("text", "")[:300],
                        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "_provenance": {"parser_version": "v5.0_full_triplet"}
                    }
                    append_to_jsonl(microfiles_path, [fact_out])
                else:
                    append_to_jsonl(quarantine_path, [{
                        "id": hashlib.sha256(f"{chunk.get('source_file', json_file.name)}_{chunk.get('chunk_index', 0)}_not_relevant".encode()).hexdigest(),
                        "organ": "NOT_RELEVANT",
                        "quote": chunk.get("text", "")[:100] + "...",
                        "reason": "ИИ определил как нерелевантный",
                        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ")
                    }])
                
                processed_count += 1
                if processed_count % 20 == 0 or processed_count == len(chunks):
                    print(f"   📊 Прогресс по файлу: {processed_count}/{len(chunks)} чанков обработано.")

    elapsed = time.time() - start_total_time
    print(f"\n🎉 Прогон М1 успешно завершен за {elapsed:.2f} сек.")
    logger.info(f"Прогон завершён за {elapsed:.2f} сек")
    print(f"📁 Валидные результаты сохранены в: {paths['relative_output_dir']}")

if __name__ == "__main__":
    run_pipeline()