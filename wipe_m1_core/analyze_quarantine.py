# analyze_quarantine.py
import json
import os
import shutil
import time
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / '.env')

from openai import OpenAI

def extract_new_markers_via_llm(client, gap_id, quotes, existing_markers):
    """Шаг 3: Обращение к LLM для извлечения чистых основ новых маркеров."""
    prompt = f"""
У нас есть модуль медицинского графа знаний для GAP: {gap_id}.
Текущие зарегистрированные маркеры для этого GAP: {json.dumps(existing_markers, ensure_ascii=False)}

Следующие цитаты были ошибочно заблокированы, потому что в них нет ни одного маркера из списка выше, хотя семантически они относятся к {gap_id}:
{json.dumps(quotes, ensure_ascii=False)}

ЗАДАЧА:
Проанализируй цитаты. Найди ключевые биохимические или ветеринарные термины (субстраты, ферменты, патологии), которые обуславливают принадлежность к {gap_id}.
Выдели их ОСНОВЫ (корни слов без падежных окончаний, во множественном или единственном числе, в нижнем регистре), чтобы мы могли искать их по частичному совпадению подстроки.

ПРАВИЛА:
1. Возвращай ТОЛЬКО новые маркеры, которых НЕТ в текущем списке.
2. Маркеры должны быть короткими (обычно 1 слово-корень, например: "мочевин", "глюконеоген", "кетоз").
3. НЕ возвращай общие слова (например: "клетка", "ткань", "обмен", "синтез", "процесс").
4. Ответь строго в формате JSON: {{"new_markers": ["маркер1", "маркер2"]}}. Никакого лишнего текста!
"""
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": "You are a precise biomedical data engineer. Output strictly valid JSON."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1,
            response_format={"type": "json_object"}
        )
        res_data = json.loads(response.choices[0].message.content)
        return res_data.get("new_markers", [])
    except Exception as e:
        print(f"  ⚠️ Ошибка API при анализе {gap_id}: {e}")
        return []

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    
    quarantine_path = BASE_DIR / "../../LIVER/карантин.jsonl"
    config_path = BASE_DIR / "gaps_config.json"
    
    if not quarantine_path.exists():
        print(f"📋 Карантин пуст или файл не найден по пути: {quarantine_path}")
        return
    if not config_path.exists():
        print(f"🛑 Ошибка: Конфиг gaps_config.json не найден по пути: {config_path}")
        return

    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("🛑 Ошибка: Переменная окружения DEEPSEEK_API_KEY не задана!")
        return
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")

    gap_to_quotes = {}
    print("⏳ Чтение и группировка записей из карантина...")
    with open(quarantine_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                reason = record.get("reason", "")
                if "не содержит валидных маркеров" in reason:
                    parts = reason.split("назначенного ")
                    if len(parts) > 1:
                        gap_id = parts[1].strip()
                        quote = record.get("quote", "")
                        if gap_id and quote and quote != "EMPTY":
                            gap_to_quotes.setdefault(gap_id, []).append(quote)
            except Exception:
                continue

    if not gap_to_quotes:
        print("✅ В карантине нет записей с ошибками нехватки маркеров. Обновление не требуется.")
        return

    with open(config_path, "r", encoding="utf-8") as f:
        config_data = json.load(f)

    backup_path = config_path.with_suffix(".json.bak")
    shutil.copy(config_path, backup_path)
    print(f"💾 Создана резервная копия конфигурации: {backup_path.name}")

    # СТОП-СЛОВА — общие термины, которые не должны быть маркерами
    stop_words = {
        "клетк", "ткань", "кислот", "обмен", "веществ", "синтез",
        "процесс", "реакци", "уровень", "систем", "орган", "кров",
        "белок", "животн", "корм", "свинь", "птиц", "бройлер",
        "продуктивность", "концентрация", "активность", "функци",
        "рост", "развитие", "молоко", "железа", "период", "день",
        "уровень", "дефицит", "энергия", "вода", "объем", "давление"
    }

    updated = False
    for gap_id, quotes in gap_to_quotes.items():
        print(f"\n──────────────────────────────────────────────────")
        print(f"📦 Анализ {gap_id}: Найдено {len(quotes)} заблокированных цитат.")
        
        gap_entry = next((g for g in config_data.get("gaps", []) if g["gap_id"] == gap_id), None)
        if not gap_entry:
            print(f"  ⚠️ GAP {gap_id} не найден в gaps_config.json. Пропуск.")
            continue

        existing_ru = gap_entry.get("markers", {}).get("ru", [])
        
        new_markers = extract_new_markers_via_llm(client, gap_id, quotes, existing_ru)
        
        if new_markers:
            # Фильтрация: не короче 3 символов, не стоп-слово, не дубль
            filtered_markers = []
            for marker in new_markers:
                m_clean = marker.strip().lower()
                if len(m_clean) >= 3 and m_clean not in stop_words:
                    if m_clean not in [m.lower() for m in existing_ru]:
                        if m_clean not in filtered_markers:
                            filtered_markers.append(m_clean)
            
            if filtered_markers:
                print(f"  🔥 Найдено новых маркеров для добавления: {filtered_markers}")
                gap_entry["markers"]["ru"].extend(filtered_markers)
                updated = True
            else:
                print(f"  ℹ️ Все маркеры отфильтрованы как общие или дубли.")
        else:
            print(f"  ℹ️ Новых уникальных маркеров для {gap_id} не обнаружено.")

    if updated:
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config_data, f, ensure_ascii=False, indent=2)
        print(f"\n📊 [УСПЕХ] Файл gaps_config.json успешно обновлен новыми маркерами!")
    else:
        print(f"\n📊 Конфигурационный файл не изменился.")

if __name__ == "__main__":
    main()