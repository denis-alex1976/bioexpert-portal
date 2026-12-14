#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
FILL_MF_FIELDS.PY
Заполняет пустые поля MF через DeepSeek API.
Версия 1.0
"""

import json
import os
import sys
import time
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / '.env')

from openai import OpenAI

client = OpenAI(
    api_key=os.getenv('DEEPSEEK_API_KEY'),
    base_url='https://api.deepseek.com/v1'
)

MF_FILE = Path(r'D:\АЛЬГИМЕД\RAG\DIGITAL COW\ПЕЧЕНЬ\микрофайлы.jsonl')


def fill_mf(mf: dict) -> dict:
    """Заполняет пустые поля MF через API."""
    
    prompt = f"""Заполни пустые поля микрофайла (MF) о печени.

MF:
{json.dumps(mf, ensure_ascii=False, indent=2)}

Заполни ТОЛЬКО пустые поля:
- structure: где это происходит (орган, ткань, клетка, органелла)
- regulation: как регулируется (гормоны, ферменты, субстраты)
- development: как развивается (в онтогенезе, при патологии)

Верни ТОЛЬКО JSON с заполненными полями.
"""
    
    try:
        response = client.chat.completions.create(
            model='deepseek-chat',
            messages=[
                {'role': 'system', 'content': 'Ты — эксперт по биохимии печени. Заполняешь поля MF.'},
                {'role': 'user', 'content': prompt}
            ],
            temperature=0.1,
            max_tokens=500
        )
        
        content = response.choices[0].message.content
        
        # Ищем JSON
        first_brace = content.find('{')
        last_brace = content.rfind('}')
        if first_brace >= 0 and last_brace > first_brace:
            content = content[first_brace:last_brace+1]
        
        result = json.loads(content)
        
        # Обновляем только пустые поля
        if not mf.get('structure') and result.get('structure'):
            mf['structure'] = result['structure']
        if not mf.get('regulation') and result.get('regulation'):
            mf['regulation'] = result['regulation']
        if not mf.get('development') and result.get('development'):
            mf['development'] = result['development']
        
        return mf
    
    except Exception as e:
        print(f"  [WARN] Ошибка: {e}")
        return mf


def main():
    # Читаем MF
    mfs = []
    with open(MF_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                mfs.append(json.loads(line))
    
    print(f"Всего MF: {len(mfs)}")
    
    # Находим MF с пустыми полями
    to_fill = []
    for mf in mfs:
        if not mf.get('structure') or not mf.get('regulation') or not mf.get('development'):
            to_fill.append(mf)
    
    print(f"Нужно заполнить: {len(to_fill)}")
    
    if not to_fill:
        print("[OK] Все поля заполнены")
        return
    
    # Заполняем
    filled = 0
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    def process_mf(mf):
        return fill_mf(mf)
    
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(process_mf, mf) for mf in to_fill]
        for i, future in enumerate(as_completed(futures)):
            mf_filled = future.result()
            
            for j, original in enumerate(mfs):
                if original['id'] == mf_filled['id']:
                    mfs[j] = mf_filled
                    break
            
            filled += 1
            print(f"  [{filled}/{len(to_fill)}] {mf_filled['id']} готов")
    
    # Сохраняем
    with open(MF_FILE, 'w', encoding='utf-8') as f:
        for mf in mfs:
            f.write(json.dumps(mf, ensure_ascii=False) + '\n')
    
    print(f"\n[OK] Заполнено: {filled}")
    
    # Проверяем
    empty_struct = sum(1 for mf in mfs if not mf.get('structure'))
    empty_reg = sum(1 for mf in mfs if not mf.get('regulation'))
    empty_dev = sum(1 for mf in mfs if not mf.get('development'))
    
    print(f"Осталось пустых:")
    print(f"  structure: {empty_struct}")
    print(f"  regulation: {empty_reg}")
    print(f"  development: {empty_dev}")


if __name__ == '__main__':
    main()