# en_synonym_enricher.py (v1.1 с retry)
"""Массовое добавление английских синонимов ко всем сущностям онтологии через ИИ."""

import json
import os
import sys
import io
from pathlib import Path
from openai import OpenAI
from dotenv import load_dotenv

# Защита от кодировки
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

def batch_translate(client, entities_batch):
    """ИИ-перевод группы русских терминов на английский с повторами"""
    prompt = f"""
    Ты — эксперт по ветеринарной биохимии. Переведи русские термины на английский.
    
    Термины:
    {json.dumps(entities_batch, ensure_ascii=False, indent=2)}
    
    Ответь СТРОГО в формате JSON:
    {{
      "translations": {{
        "русский термин": ["english synonym1", "english synonym2"]
      }}
    }}
    
    Для каждого термина дай хотя бы один английский перевод.
    Если термин уже латиницей — верни пустой список.
    """
    for attempt in range(3):
        try:
            response = client.chat.completions.create(
                model="deepseek-chat",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=4096,
                response_format={"type": "json_object"}
            )
            content = response.choices[0].message.content
            return json.loads(content).get("translations", {})
        except Exception:
            if attempt == 2:
                return {}
            continue
    return {}

def main():
    load_dotenv(Path(__file__).parent / '.env')
    BASE_DIR = Path(__file__).parent.resolve()
    
    ontology_path = BASE_DIR / "ontology_entities.json"
    
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("[ERROR] DEEPSEEK_API_KEY не найден")
        return
    
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    with open(ontology_path, "r", encoding="utf-8") as f:
        ontology = json.load(f)
    
    entities = ontology["entities"]
    
    # Находим сущности без EN синонимов (проверяем и само имя, и синонимы)
    no_en = {}
    for name, meta in entities.items():
        # Проверяем само название
        name_has_latin = any(c.isascii() and c.isalpha() for c in name)
        
        # Проверяем синонимы
        syn_has_latin = any(
            any(c.isascii() and c.isalpha() for c in s)
            for s in meta.get("synonyms", [])
        )
        
        if not name_has_latin and not syn_has_latin:
            no_en[name] = meta
    
    print(f"[INFO] Сущностей без EN: {len(no_en)}")
    
    if not no_en:
        print("[PASS] Все сущности уже двуязычны")
        return
    
    names = list(no_en.keys())
    batch_size = 20
    batches = [names[i:i+batch_size] for i in range(0, len(names), batch_size)]
    
    added_count = 0
    failed_batches = 0
    
    for idx, batch in enumerate(batches):
        print(f"  [BATCH {idx+1}/{len(batches)}] Перевод {len(batch)} терминов...")
        translations = batch_translate(client, batch)
        
        if not translations:
            failed_batches += 1
            print(f"    [WARN] Пустой ответ")
            continue
        
        for ru_name, en_synonyms in translations.items():
            if ru_name in entities and en_synonyms:
                for syn in en_synonyms:
                    syn_lower = syn.lower().strip()
                    if syn_lower and syn_lower not in entities[ru_name].get("synonyms", []):
                        entities[ru_name].setdefault("synonyms", []).append(syn_lower)
                        added_count += 1
    
    with open(ontology_path, "w", encoding="utf-8") as f:
        json.dump(ontology, f, ensure_ascii=False, indent=2)
    
    print(f"\n[PASS] Добавлено EN синонимов: {added_count}")
    print(f"[WARN] Пустых батчей: {failed_batches}")
    print(f"[INFO] Обновлён: {ontology_path.name}")

if __name__ == "__main__":
    main()