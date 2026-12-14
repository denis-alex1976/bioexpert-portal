#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
ASSIGN_GAP.PY
Привязывает MF к GAP через DeepSeek API.
Версия 1.0

20 GAP:
GAP-01: Синтез белков плазмы
GAP-02: Детоксикация аммиака (цикл мочевины)
GAP-03: Глюконеогенез
GAP-04: Желчеобразование
GAP-05: Липидный обмен
GAP-06: Депонирование витаминов
GAP-07: Иммунитет и воспаление
GAP-08: Эндокринная функция
GAP-09: Метаболизм гликогена
GAP-10: Кетогенез
GAP-11: Метаболизм железа
GAP-12: Детоксикация ксенобиотиков (P450)
GAP-13: Метаболизм билирубина
GAP-14: Синтез гема и порфиринов
GAP-15: Метаболизм эстрогенов
GAP-16: Метаболизм меди
GAP-17: Резервный
GAP-25: Метаболизм порфиринов
GAP-26: Метаболизм желчных кислот
GAP-31: Резервный
"""

import json
import os
import time
from pathlib import Path
from dotenv import load_dotenv
from concurrent.futures import ThreadPoolExecutor, as_completed

load_dotenv(Path(__file__).parent / '.env')

from openai import OpenAI

client = OpenAI(
    api_key=os.getenv('DEEPSEEK_API_KEY'),
    base_url='https://api.deepseek.com/v1'
)

MF_FILE = Path(r'D:\АЛЬГИМЕД\RAG\DIGITAL COW\ПЕЧЕНЬ\микрофайлы.jsonl')

GAPS_INFO = """
GAP-01: Синтез белков плазмы
GAP-02: Детоксикация аммиака (цикл мочевины)
GAP-03: Глюконеогенез
GAP-04: Желчеобразование
GAP-05: Липидный обмен
GAP-06: Депонирование витаминов
GAP-07: Иммунитет и воспаление
GAP-08: Эндокринная функция
GAP-09: Метаболизм гликогена
GAP-10: Кетогенез
GAP-11: Метаболизм железа
GAP-12: Детоксикация ксенобиотиков (P450)
GAP-13: Метаболизм билирубина
GAP-14: Синтез гема и порфиринов
GAP-15: Метаболизм эстрогенов
GAP-16: Метаболизм меди
GAP-25: Метаболизм порфиринов
GAP-26: Метаболизм желчных кислот
"""


def assign_gap(mf: dict) -> str:
    """Привязывает MF к GAP через API."""
    
    prompt = f"""Определи, к какому GAP относится микрофайл (MF) о печени.

MF:
- name: {mf.get('name')}
- structure: {mf.get('structure', '')}
- function: {mf.get('function', '')}

Список GAP:
{GAPS_INFO}

Верни ТОЛЬКО код GAP: GAP-XX
"""
    
    try:
        response = client.chat.completions.create(
            model='deepseek-chat',
            messages=[
                {'role': 'system', 'content': 'Ты — эксперт по биохимии печени. Привязываешь MF к GAP.'},
                {'role': 'user', 'content': prompt}
            ],
            temperature=0,
            max_tokens=20
        )
        
        answer = response.choices[0].message.content.strip().upper()
        
        import re
        match = re.search(r'GAP-\d{2}', answer)
        if match:
            return match.group(0)
        
        return 'GAP-00'
    
    except Exception as e:
        print(f"  [WARN] Ошибка: {e}")
        return 'GAP-00'


def main():
    # Читаем MF
    mfs = []
    with open(MF_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                mfs.append(json.loads(line))
    
    print(f"Всего MF: {len(mfs)}")
    
    # Привязываем к GAP параллельно
    assigned = 0
    
    def process_mf(mf):
        gap = assign_gap(mf)
        return mf, gap
    
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(process_mf, mf) for mf in mfs]
        for i, future in enumerate(as_completed(futures)):
            mf, gap = future.result()
            mf['gap'] = gap
            assigned += 1
            print(f"  [{assigned}/{len(mfs)}] {mf['id']}: {gap} | {mf['name'][:50]}")
    
    # Сохраняем
    with open(MF_FILE, 'w', encoding='utf-8') as f:
        for mf in mfs:
            f.write(json.dumps(mf, ensure_ascii=False) + '\n')
    
    # Статистика
    from collections import Counter
    gaps = Counter(mf.get('gap', 'GAP-00') for mf in mfs)
    
    print(f"\n{'='*50}")
    print(f"  ИТОГИ ПРИВЯЗКИ")
    print(f"{'='*50}")
    print(f"  Привязано: {assigned}")
    print(f"  Распределение:")
    for gap, count in gaps.most_common():
        print(f"    {gap}: {count}")


if __name__ == '__main__':
    main()