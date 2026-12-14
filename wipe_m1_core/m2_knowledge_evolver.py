# m2_knowledge_evolver.py (v1.0_SYNONYM_RESOLUTION)
"""
Самообучение М2: разрешение скрытой синонимии хабов.
Берёт факты-сироты из накопителя, ИИ определяет MERGE или CREATE_NEW_HUB,
обновляет ontology_entities.json и пакеты_сущностей_печень.jsonl.
"""

import json
import os
import re
import sys
import io
from pathlib import Path
from openai import OpenAI
from dotenv import load_dotenv

# Защита от кодировки
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

def ai_merge_decision(client, orphan_name, existing_hubs):
    """ИИ-экспертиза: MERGE или CREATE_NEW_HUB"""
    prompt = f"""
    Ты — онтолог-биохимик. Сравни сущность-сироту с существующими хабами.
    
    Сущность-сирота: "{orphan_name}"
    Существующие хабы: {json.dumps(list(existing_hubs), ensure_ascii=False, indent=2)}
    
    ЗАДАНИЕ:
    1. Определи, является ли сирота синонимом одного из существующих хабов (включая английские варианты).
    2. Если да — действие MERGE, укажи целевой хаб.
    3. Если нет — действие CREATE_NEW_HUB.
    
    Ответь СТРОГО в формате JSON:
    {{
      "action": "MERGE или CREATE_NEW_HUB",
      "target_hub": "имя целевого хаба (если MERGE, иначе null)",
      "reason": "объяснение решения"
    }}
    """
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        content = response.choices[0].message.content
        return json.loads(content)
    except Exception:
        return {"action": "CREATE_NEW_HUB", "target_hub": None, "reason": "Ошибка ИИ"}

def main():
    load_dotenv(Path(__file__).parent / '.env')
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / "../../LIVER"
    
    ontology_path = BASE_DIR / "ontology_entities.json"
    storage_path = LIVER_DIR / "накопитель_смежные_органы.jsonl"
    hubs_path = LIVER_DIR / "пакеты_сущностей_печень.jsonl"
    
    if not all(p.exists() for p in [ontology_path, hubs_path]):
        print("[INFO] Нет данных для самообучения М2")
        return
    
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("[ERROR] DEEPSEEK_API_KEY не найден")
        return
    
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    # Загружаем онтологию
    with open(ontology_path, "r", encoding="utf-8") as f:
        ontology = json.load(f)
    
    # Загружаем существующие хабы
    hubs = []
    existing_hubs = set()
    with open(hubs_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                hub = json.loads(line)
                hubs.append(hub)
                existing_hubs.add(hub["entity_subject"])
    
    # Загружаем сирот из накопителя
    orphans = []
    if storage_path.exists():
        with open(storage_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        orphans.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
    
    if not orphans:
        print("[INFO] Нет сирот для самообучения")
        return
    
    print(f"[EVOLVE] Сирот для анализа: {len(orphans)}")
    print(f"[INFO] Существующих хабов: {len(existing_hubs)}")
    
    merged = 0
    created = 0
    
    for orphan in orphans:
        entity = orphan.get("entity_subject", orphan.get("subject", ""))
        if not entity:
            continue
        
        print(f"  [LEARN] Анализ: [{entity}]...")
        decision = ai_merge_decision(client, entity, existing_hubs)
        
        action = decision.get("action", "CREATE_NEW_HUB")
        target = decision.get("target_hub")
        reason = decision.get("reason", "")
        
        if action == "MERGE" and target:
            # Обновляем онтологию: добавляем синоним
            if target in ontology["entities"]:
                if entity.lower() not in ontology["entities"][target]["synonyms"]:
                    ontology["entities"][target]["synonyms"].append(entity.lower())
                print(f"    [MERGE] {entity} -> {target}: {reason}")
                merged += 1
            else:
                print(f"    [WARN] Целевой хаб [{target}] не найден в онтологии")
        else:
            print(f"    [CREATE] {entity}: {reason}")
            created += 1
    
    # Сохраняем обновлённую онтологию
    with open(ontology_path, "w", encoding="utf-8") as f:
        json.dump(ontology, f, ensure_ascii=False, indent=2)
    
    print(f"\n[RESULT]: MERGE={merged}, CREATE={created}")
    print(f"[SAVED] Онтология обновлена")

if __name__ == "__main__":
    main()