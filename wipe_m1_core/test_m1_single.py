# test_m1_single.py
import sys
import os
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / '.env')

from run_json_through_modules import extract_chunks, process_single_chunk
from m1_extractor import M1Extractor
from openai import OpenAI

BASE_DIR = Path(__file__).parent
config = json.load(open(BASE_DIR / 'orchestrator_config_v1.0.json', encoding='utf-8'))
paths = config['paths']
llm_cfg = config['llm_config']

input_dir = (BASE_DIR / paths['relative_input_dir']).resolve()
out_dir = (BASE_DIR / paths['relative_output_dir']).resolve()

client = OpenAI(api_key=os.getenv('DEEPSEEK_API_KEY'), base_url=llm_cfg['api_base'])
extractor = M1Extractor(str(BASE_DIR / paths['gaps_config']), str(BASE_DIR / paths['few_shots']))

prompt_m1 = (BASE_DIR / paths['prompt_m1']).read_text(encoding='utf-8')
gaps_json = (BASE_DIR / paths['gaps_config']).read_text(encoding='utf-8')
few_shots = (BASE_DIR / paths['few_shots']).read_text(encoding='utf-8')
full_prompt = f"{prompt_m1}\n\nGAPS_CONFIG:\n{gaps_json}\n\nFEW_SHOT_EXAMPLES:\n{few_shots}"

test_file = input_dir / '!-Биохимия, Дмитриев А.Д., Амбросьева Е.Д._output.json'
print(f"Тестовый файл: {test_file.name}")

data = json.load(open(test_file, encoding='utf-8'))
chunks = extract_chunks(data)
print(f"Всего чанков: {len(chunks)}")

test_chunks = chunks  # Полный прогон всех 126 чанков
print(f"Обрабатываем: {len(test_chunks)} чанков (ПОЛНЫЙ ПРОГОН)")

results = []
with ThreadPoolExecutor(max_workers=3) as executor:
    futures = [executor.submit(process_single_chunk, chunk, extractor, full_prompt, llm_cfg, client, test_file.name) for chunk in test_chunks]
    for future in futures:
        results.append(future.result())

for i, res in enumerate(results):
    print(f"\n--- Чанк {i} ---")
    print(f"  Фактов: {len(res['microfiles'])}")
    print(f"  Связей: {len(res['links'])}")
    print(f"  Карантин: {len(res['quarantine'])}")
    for mf in res['microfiles']:
        print(f"  ФАКТ ПОЛНОСТЬЮ:")
        print(f"    ID: {mf['id'][:20]}...")
        print(f"    Organ: {mf['organ']}")
        print(f"    Subject: {mf['subject']}")
        print(f"    GAP: {mf['gap']}")
        print(f"    Level: {mf['level']}")
        print(f"    Confidence: {mf['confidence']}")
        print(f"    Quote: {mf['quote']}")
        print(f"    Source: {mf['source_file']} chunk {mf['source_chunk']}")
        print(f"    Species: {mf['species']}")
        print(f"    Context: {mf['context']}")
        print(f"    Pathological: {mf['pathological']}")
        print()
    for q in res['quarantine']:
        print(f"  КАРАНТИН: {q.get('reason', '')[:60]}")

print("\n=== ТЕСТ ЗАВЕРШЁН ===")