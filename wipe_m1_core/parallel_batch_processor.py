#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
PARALLEL_BATCH_PROCESSOR.PY
Параллельная обработка JSON через все 20 GAP.
Версия 1.0

Алгоритм:
1. Берёт JSON из РЕЗУЛЬТАТЫ
2. Разбивает текст на чанки
3. Запускает 8 параллельных каналов (по одному GAP на канал)
4. Каждый канал: M1-M5 для своего GAP
5. Агрегирует результаты в базу
"""

import json
import os
import sys
import time
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / '.env')
os.environ['OPENAI_API_KEY'] = os.getenv('DEEPSEEK_API_KEY', '')

sys.path.insert(0, str(Path(__file__).parent))
from orchestrator_main import Orchestrator, FLOW

# 20 GAP
GAPS = FLOW['gaps']

# Размер чанка
CHUNK_SIZE = 12000

# Количество параллельных каналов
MAX_WORKERS = 8


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE) -> list:
    """Разбивает текст на чанки."""
    chunks = []
    for i in range(0, len(text), chunk_size):
        chunks.append(text[i:i+chunk_size])
    return chunks


def process_gap_chunk(gap: str, chunk: str, chunk_idx: int, orchestrator: Orchestrator) -> dict:
    """Обрабатывает один чанк через один GAP."""
    print(f"  [GAP {gap}] Чанк {chunk_idx} — обработка...")
    
    try:
        result = orchestrator.process_pdf(chunk, f'chunk_{chunk_idx}_{gap}')
        return {
            'gap': gap,
            'chunk': chunk_idx,
            'status': result.get('status', 'error'),
            'new_mf': result.get('new_mf_count', 0),
            'errors': result.get('errors', [])
        }
    except Exception as e:
        return {
            'gap': gap,
            'chunk': chunk_idx,
            'status': 'error',
            'new_mf': 0,
            'errors': [str(e)]
        }


def main():
    print("=" * 60)
    print("  ПАРАЛЛЕЛЬНАЯ ОБРАБОТКА JSON ЧЕРЕЗ ВСЕ GAP")
    print("=" * 60)
    
    # Находим JSON
    results_dir = Path(r'D:\АЛЬГИМЕД\RAG\PARSER\ФАЙЛЫ\РЕЗУЛЬТАТЫ')
    comp_results = Path(r'C:\Users\d.plomodjalov\Desktop\ЗАГРУЖЕНО\ФАЙЛЫ\РЕЗУЛЬТАТЫ')
    
    json_files = []
    for d in [results_dir, comp_results]:
        if d.exists():
            json_files.extend(d.glob('*_final.json'))
            json_files.extend(d.glob('*_ocr.json'))
    
    if not json_files:
        print("[ERROR] Нет JSON в РЕЗУЛЬТАТЫ")
        return
    
    print(f"[INFO] Найдено JSON: {len(json_files)}")
    
    # Обрабатываем каждый JSON
    total_mf = 0
    start_time = time.time()
    
    for json_path in json_files:
        print(f"\n{'='*60}")
        print(f"  ОБРАБОТКА: {json_path.name}")
        print(f"{'='*60}")
        
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            full_text = data.get('full_text', '')
            if not full_text:
                print(f"  [SKIP] Пустой текст")
                continue
            
            print(f"  Текст: {len(full_text)} символов")
            
            # Чанкирование
            chunks = chunk_text(full_text)
            print(f"  Чанков: {len(chunks)}")
            
            # Ограничиваем для теста — максимум 10 чанков
            chunks = chunks[:10]
            print(f"  Обрабатываем: {len(chunks)} чанков")
            
            # Параллельная обработка
            orchestrator = Orchestrator()
            
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                futures = []
                for chunk_idx, chunk in enumerate(chunks):
                    # Выбираем GAP для этого чанка
                    gap = GAPS[chunk_idx % len(GAPS)]
                    future = executor.submit(process_gap_chunk, gap, chunk, chunk_idx, orchestrator)
                    futures.append(future)
                
                for future in as_completed(futures):
                    result = future.result()
                    if result['new_mf'] > 0:
                        print(f"  [OK] GAP {result['gap']}: +{result['new_mf']} MF")
                        total_mf += result['new_mf']
                    elif result['errors']:
                        print(f"  [WARN] GAP {result['gap']}: {result['errors'][0][:50]}")
        
        except Exception as e:
            print(f"  [ERROR] {e}")
    
    elapsed = time.time() - start_time
    print(f"\n{'='*60}")
    print(f"  ИТОГИ")
    print(f"{'='*60}")
    print(f"  Всего MF: {total_mf}")
    print(f"  Время: {elapsed:.1f}с")
    print(f"{'='*60}")


if __name__ == '__main__':
    main()