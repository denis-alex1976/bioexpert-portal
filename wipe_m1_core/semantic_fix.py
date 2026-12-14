#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SEMANTIC_FIX.PY
Автоматическое исправление содержательных (семантических) проблем в MF
Версия: 3.1 (8 ПОТОКОВ)

Исправляет:
1. Общие фразы → конкретные описания
2. Пустые поля (Regulation, Development)
3. Опечатки (контрация → концентрация)
4. Неверные уровни
5. Добавляет недостающие детали (ферменты, гормоны, структуры)

Особенности:
- Параллельная обработка (8 потоков)
- Быстрое исправление проблемных MF
"""

import json
import os
import time
import re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

# ============================================================
# КОНФИГУРАЦИЯ
# ============================================================

LIVER_DIR = Path("D:/АЛЬГИМЕД/RAG/DIGITAL COW/ПЕЧЕНЬ")
MF_FILE = LIVER_DIR / "микрофайлы.jsonl"
BACKUP_FILE = LIVER_DIR / "микрофайлы_до_семантических_исправлений.jsonl"
OUTPUT_FILE = LIVER_DIR / "микрофайлы_семантически_исправленные.jsonl"
REPORT_FILE = LIVER_DIR / "semantic_fix_report.jsonl"

WORKERS = 8  # Параллельных потоков (было 5)

# ============================================================
# СИСТЕМНЫЙ ПРОМТ ДЛЯ AI
# ============================================================

SYSTEM_PROMPT_FIX = """Ты — эксперт по физиологии печени крупного рогатого скота (КРС).

Исправь следующий микрофайл (MF). Добавь конкретные детали:

1. STRUCTURE — добавь конкретные структуры:
   - Если это клетка: укажи органеллы (митохондрии, ЭПР, лизосомы, пероксисомы, ядро)
   - Если это ткань: укажи типы клеток, волокна, матрикс
   - Если это орган: укажи доли, оболочки, кровоснабжение

2. FUNCTION — добавь конкретные механизмы:
   - Укажи ферменты (с названиями, например, глюкокиназа, PEPCK, карбамоилфосфатсинтетаза)
   - Укажи гормоны (инсулин, глюкагон, кортизол, адреналин)
   - Укажи субстраты и продукты реакций
   - Убери общие фразы («выполняет функции», «играет роль», «участвует в обмене»)

3. REGULATION — добавь:
   - Гормональную регуляцию (инсулин, глюкагон, кортизол)
   - Аллостерическую регуляцию (АТФ, АМФ, НАДФН, цитрат)
   - Нервную регуляцию (симпатическая, парасимпатическая)

4. DEVELOPMENT — добавь:
   - Эмбриональное развитие (из энтодермы, гепатобласты)
   - Постнатальное развитие (изменения функций в процессе роста)
   - Возрастные изменения

5. ИСПРАВЬ ОПЕЧАТКИ:
   - «контрация» → «концентрация»
   - «ем» → «место»
   - Другие очевидные опечатки

Верни ИСПРАВЛЕННЫЙ микрофайл в том же формате JSON.
Сохрани все поля (id, name, level, gap_reference, tags, connections, source, verification_status, version).
Не добавляй пояснений вне JSON.
"""

# ============================================================
# ЗАГРУЗКА API КЛЮЧА
# ============================================================

try:
    from dotenv import load_dotenv
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)
except ImportError:
    pass

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
if not DEEPSEEK_API_KEY:
    print("⚠️ DEEPSEEK_API_KEY не найден в .env")

API_URL = "https://api.deepseek.com/v1/chat/completions"
MODEL = "deepseek-chat"

# ============================================================
# ФУНКЦИИ
# ============================================================

def load_microfiles() -> list:
    if not MF_FILE.exists():
        print(f"❌ Файл не найден: {MF_FILE}")
        return []
    mfs = []
    with open(MF_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                try:
                    mfs.append(json.loads(line))
                except:
                    pass
    return mfs

def save_microfiles(filepath: Path, mfs: list):
    with open(filepath, 'w', encoding='utf-8') as f:
        for mf in mfs:
            f.write(json.dumps(mf, ensure_ascii=False) + '\n')
    print(f"✅ Сохранено {len(mfs)} MF в {filepath}")

def call_api(prompt: str) -> dict:
    if not DEEPSEEK_API_KEY:
        return {}

    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT_FIX},
            {"role": "user", "content": prompt}
        ],
        "max_tokens": 4096,
        "temperature": 0.2,
        "response_format": {"type": "json_object"}
    }

    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json"
    }

    try:
        import requests
        response = requests.post(API_URL, json=payload, headers=headers, timeout=180)

        if response.status_code != 200:
            print(f"   ⚠️ API ошибка {response.status_code}")
            return {}

        data = response.json()
        content = data.get('choices', [{}])[0].get('message', {}).get('content', '')

        if not content:
            return {}

        try:
            return json.loads(content)
        except json.JSONDecodeError:
            import re
            match = re.search(r'\{.*\}', content, re.DOTALL)
            if match:
                return json.loads(match.group())
            return {}

    except Exception as e:
        print(f"   ⚠️ Ошибка вызова API: {e}")
        return {}

def fix_mf(mf: dict, issues: list) -> dict:
    mf_id = mf.get('id', '')
    name = mf.get('name', '')

    prompt = f"""
Исправь следующий микрофайл печени КРС:

ID: {mf_id}
Название: {name}

ВЫЯВЛЕННЫЕ ПРОБЛЕМЫ:
{json.dumps(issues, ensure_ascii=False, indent=2) if issues else "нет"}

МИКРОФАЙЛ ДЛЯ ИСПРАВЛЕНИЯ:
{json.dumps(mf, ensure_ascii=False, indent=2)}

Устрани все проблемы. Добавь конкретику: ферменты, гормоны, структуры, механизмы.
Заполни пустые поля (structure, regulation, development).
Исправь опечатки.

Верни исправленный MF в формате JSON.
"""

    result = call_api(prompt)
    if result and 'id' in result:
        return result
    return mf

def get_problematic_mfs(report_file: Path) -> list:
    if not report_file.exists():
        print(f"⚠️ Файл отчёта не найден: {report_file}")
        return []

    problematic = []
    with open(report_file, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                try:
                    report = json.loads(line)
                    if not report.get('valid', False):
                        problematic.append({
                            'id': report.get('_id'),
                            'name': report.get('_name'),
                            'issues': report.get('issues', [])
                        })
                except:
                    pass

    return problematic

def fix_single_mf(args: tuple) -> dict:
    """Обёртка для параллельного исправления"""
    item, mfs_dict = args
    mf_id = item['id']
    issues = item['issues']
    name = item['name']

    mf = mfs_dict.get(mf_id)
    if not mf:
        return None

    fixed_mf = fix_mf(mf, issues)
    if fixed_mf and fixed_mf.get('id') == mf_id:
        return fixed_mf
    return None

def main():
    print("=" * 60)
    print("СЕМАНТИЧЕСКОЕ ИСПРАВЛЕНИЕ MF (v3.1 — 8 ПОТОКОВ)")
    print("=" * 60)

    mfs = load_microfiles()
    if not mfs:
        print("❌ Нет данных")
        return

    print(f"📊 Всего MF: {len(mfs)}")

    save_microfiles(BACKUP_FILE, mfs)
    print(f"💾 Резервная копия: {BACKUP_FILE}")

    problematic = get_problematic_mfs(LIVER_DIR / "semantic_audit_report.jsonl")
    print(f"📊 Проблемных MF: {len(problematic)}")

    if not problematic:
        print("✅ Нет проблемных MF для исправления")
        return

    # Строим словарь для быстрого доступа
    mfs_dict = {mf.get('id'): mf for mf in mfs}

    print(f"⚙️ Исправление в {WORKERS} потоков...")

    fixed_mfs = []
    fixed_ids = set()
    fixed_count = 0

    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        futures = []
        for item in problematic:
            futures.append(executor.submit(fix_single_mf, (item, mfs_dict)))

        for i, future in enumerate(as_completed(futures), 1):
            mf_id = problematic[i-1]['id']
            name = problematic[i-1]['name']

            try:
                fixed_mf = future.result(timeout=180)
                if fixed_mf:
                    fixed_mfs.append(fixed_mf)
                    fixed_ids.add(mf_id)
                    fixed_count += 1
                    print(f"   [{i}/{len(problematic)}] ✅ Исправлен: {mf_id} ({name})")
                else:
                    print(f"   [{i}/{len(problematic)}] ❌ Ошибка: {mf_id} ({name})")
            except Exception as e:
                print(f"   [{i}/{len(problematic)}] ❌ Исключение: {mf_id} ({name}) — {e}")

    # Обновляем базу
    for i, mf in enumerate(mfs):
        if mf.get('id') in fixed_ids:
            fixed_mf = next((f for f in fixed_mfs if f.get('id') == mf.get('id')), None)
            if fixed_mf:
                mfs[i] = fixed_mf

    save_microfiles(OUTPUT_FILE, mfs)

    print("\n" + "=" * 60)
    print("📊 СТАТИСТИКА")
    print("=" * 60)
    print(f"   Исправлено MF: {fixed_count}")
    print(f"   Всего MF: {len(mfs)}")
    print(f"   Файл: {OUTPUT_FILE}")

    print("\n⚠️ Чтобы заменить основной файл, выполни:")
    print(f"   copy {OUTPUT_FILE} {MF_FILE}")

if __name__ == "__main__":
    main()