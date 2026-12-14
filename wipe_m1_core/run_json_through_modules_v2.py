# run_json_through_modules_v2.py
"""
M1-B Shadow-деплой: новый оркестратор M1 с M1Extractor, GAP-валидацией,
level, quote-валидацией, дедупликацией и маршрутизацией.
"""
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

LOG_DIR = Path(__file__).parent / "../../LIVER/logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)s | %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / f"m1_v2_run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log", encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

from openai import OpenAI
from m1_extractor import M1Extractor
from input_validator import InputJsonValidator

file_write_lock = Lock()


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


def process_single_chunk(chunk, extractor, compiled_prompt_template, llm_cfg, client, source_file):
    """
    Новый 7-арг контракт M1-B.
    Вызывает LLM с полным промптом, передаёт ответ в M1Extractor.
    """
    text_context = chunk.get("text", "")
    chunk_idx = chunk.get("chunk_index", 0)

    if not text_context.strip():
        return {"microfiles": [], "links": [], "quarantine": [], "staging_organs": []}

    compiled_prompt = (
        f"{compiled_prompt_template['prompt_m1']}\n\n"
        f"### GAPS_CONFIG\n{compiled_prompt_template['gaps_json']}\n\n"
        f"### FEW_SHOT_EXAMPLES\n{compiled_prompt_template['few_shots']}\n\n"
        f"### TARGET_CHUNK (ОБРАБОТАЙ ЭТОТ ТЕКСТ)\n{text_context}\n\n"
        f"JSON:"
    )

    try:
        response = client.chat.completions.create(
            model=llm_cfg["model_name"],
            messages=[{"role": "user", "content": compiled_prompt}],
            temperature=llm_cfg["temperature"],
            max_tokens=llm_cfg["max_tokens"],
            response_format={"type": "json_object"}
        )
        raw_output = response.choices[0].message.content
    except Exception as e:
        logger.warning(f"Ошибка LLM для chunk {chunk_idx} ({source_file}): {e}")
        return {
            "microfiles": [],
            "links": [],
            "quarantine": [{
                "id": hashlib.sha256(f"{source_file}_{chunk_idx}_llm_fail".encode()).hexdigest(),
                "organ": "LLM_FAIL",
                "quote": text_context[:100] + "...",
                "reason": f"LLM API error: {str(e)[:100]}",
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ")
            }],
            "staging_organs": []
        }

    mock_chunk = {
        "chunk_index": chunk_idx,
        "text": text_context,
        "page_numbers": chunk.get("page_numbers", [])
    }
    routing = extractor.process_llm_response(raw_output, mock_chunk, source_file)
    return routing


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
        print("🛑 КРИТИЧЕСКАЯ ОШИБКА: DEEPSEEK_API_KEY не найден!")
        return

    client = OpenAI(api_key=api_key, base_url=llm_cfg["api_base"])

    # Загрузка контекста для M1Extractor
    prompt_m1 = (BASE_DIR / paths["prompt_m1"]).read_text(encoding='utf-8')
    gaps_json = (BASE_DIR / paths["gaps_config"]).read_text(encoding='utf-8')
    few_shots = (BASE_DIR / paths["few_shots"]).read_text(encoding='utf-8')

    compiled_prompt_template = {
        "prompt_m1": prompt_m1,
        "gaps_json": gaps_json,
        "few_shots": few_shots
    }

    # M1Extractor + InputJsonValidator
    extractor = M1Extractor(
        str(BASE_DIR / paths["gaps_config"]),
        str(BASE_DIR / paths["few_shots"])
    )
    validator = InputJsonValidator(str(BASE_DIR / paths["gaps_config"]))

    jsonl_files = [f for f in input_dir.glob("*.jsonl") if f.is_file()]
    json_files = [f for f in input_dir.glob("*.json") if f.is_file()]
    all_files = jsonl_files + json_files
    if not all_files:
        print(f"🛑 Ошибка: Входная директория пуста: {input_dir}")
        return

    print(f"📂 Найдено: {len(jsonl_files)} JSONL + {len(json_files)} JSON")
    print(f"🚀 Запуск M1-B (M1Extractor). Файлов: {len(json_files)}")
    logger.info(f"Запуск M1-B. Файлов: {len(json_files)}")
    start_total_time = time.time()

    for json_file in all_files:
        print(f"\n🔍 [ПРЕДПРОЦЕССИНГ] {json_file.name}")
        is_passed, validation_report = validator.validate_file(json_file)

        if not is_passed:
            print(f"❌ НЕ ПРОШЁЛ ВАЛИДАЦИЮ. В карантин.")
            report_file_path = input_quarantine_dir / f"report_{json_file.stem}.txt"
            with open(report_file_path, 'w', encoding='utf-8') as rf:
                rf.write(validation_report)
            shutil.move(str(json_file), str(input_quarantine_dir / json_file.name))
            continue

        print(f"✅ Файл прошёл валидацию.")

        # Чтение: JSONL или JSON
        if json_file.suffix == ".jsonl":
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
        else:  # .json
            with open(json_file, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            chunks_list = []
            if "chunks" in raw and isinstance(raw["chunks"], list):
                for c in raw["chunks"]:
                    chunks_list.append({
                        "chunk_index": c.get("chunk_index", 0),
                        "text": c.get("content", c.get("text", "")),
                        "format": c.get("format", "text"),
                        "page_numbers": c.get("page_numbers", []),
                        "section_path": c.get("section_path", "ROOT"),
                        "source_file": json_file.name
                    })
            else:
                for key, value in raw.items():
                    if key.startswith("chunk_") and isinstance(value, dict):
                        idx_parts = key.split("_")
                        idx = int(idx_parts[1]) if len(idx_parts) > 1 and idx_parts[1].isdigit() else 0
                        chunks_list.append({
                            "chunk_index": idx,
                            "text": value.get("content", value.get("text", "")),
                            "format": value.get("format", "text"),
                            "page_numbers": value.get("page_numbers", []),
                            "section_path": value.get("section_path", "ROOT"),
                            "source_file": json_file.name
                        })
                chunks_list.sort(key=lambda x: x["chunk_index"])
            doc_data = {"chunks": chunks_list}

        chunks = extract_chunks(doc_data)
        if not chunks:
            print(f"   ⚠️ Чанки пусты.")
            continue

        print(f"   ⚡ {config['concurrency']['max_workers']} потоков для {len(chunks)} чанков...")

        with ThreadPoolExecutor(max_workers=config["concurrency"]["max_workers"]) as executor:
            futures = {
                executor.submit(
                    process_single_chunk,
                    chunk,
                    extractor,
                    compiled_prompt_template,
                    llm_cfg,
                    client,
                    chunk.get("source_file", json_file.name)
                ): chunk
                for chunk in chunks
            }

            processed_count = 0
            total_microfiles = 0
            total_links = 0
            total_quarantine = 0
            total_staging = 0

            for future in as_completed(futures):
                chunk = futures[future]
                try:
                    routing = future.result()
                except Exception as e:
                    logger.error(f"Поток упал для chunk {chunk.get('chunk_index')}: {e}")
                    continue

                if routing.get("microfiles"):
                    append_to_jsonl(microfiles_path, routing["microfiles"])
                    total_microfiles += len(routing["microfiles"])
                if routing.get("links"):
                    append_to_jsonl(links_path, routing["links"])
                    total_links += len(routing["links"])
                if routing.get("quarantine"):
                    append_to_jsonl(quarantine_path, routing["quarantine"])
                    total_quarantine += len(routing["quarantine"])
                if routing.get("staging_organs"):
                    append_to_jsonl(staging_organs_path, routing["staging_organs"])
                    total_staging += len(routing["staging_organs"])

                processed_count += 1
                if processed_count % 20 == 0 or processed_count == len(chunks):
                    print(f"   📊 {processed_count}/{len(chunks)} | MF:{total_microfiles} L:{total_links} Q:{total_quarantine} S:{total_staging}")

    elapsed = time.time() - start_total_time
    print(f"\n🎉 M1-B завершён за {elapsed:.2f} сек.")
    print(f"📁 Артефакты в: {out_dir}")


if __name__ == "__main__":
    run_pipeline()