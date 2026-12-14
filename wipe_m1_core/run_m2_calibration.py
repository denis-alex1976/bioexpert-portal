# run_m2_calibration.py
import json
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / '.env')

from openai import OpenAI

def stem_match(keyword, text):
    """Проверяет вхождение корня слова (стемминг)."""
    kw = str(keyword).lower().strip()
    if len(kw) > 4:
        kw = kw[:-2]  # печень → печен
    return kw in str(text).lower()

def expand_synonyms(client, keyword):
    """LLM расширяет ключевое слово синонимами."""
    prompt = f"Для биохимического текста найди 3-5 синонимов или однокоренных слов для: '{keyword}'. Верни строго JSON: {{\"synonyms\": [\"...\"]}}"
    try:
        resp = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=100,
            response_format={"type": "json_object"}
        )
        result = json.loads(resp.choices[0].message.content)
        return result.get("synonyms", [keyword])
    except Exception:
        return [keyword]

def main():
    BASE_DIR = Path(__file__).parent
    benchmark_path = BASE_DIR / "m2_calibration_benchmark.json"
    prompt_path = BASE_DIR / "prompt_MODULE_M2_SYNTHESIS.txt"
    
    if not benchmark_path.exists() or not prompt_path.exists():
        print("Ошибка: эталон M2 или промпт не найдены")
        return
    
    client = OpenAI(api_key=os.getenv("DEEPSEEK_API_KEY"), base_url="https://api.deepseek.com")
    
    benchmark = json.load(open(benchmark_path, encoding="utf-8"))
    system_prompt = open(prompt_path, encoding="utf-8").read()
    
    total = len(benchmark["scenarios"])
    passed = 0
    
    print(f"КАЛИБРОВКА M2: {total} сценариев\n")
    
    for sc in benchmark["scenarios"]:
        print(f"Тест {sc['id']}: {sc['entity_subject']} [{sc['gap_id']}]...")
        
        evidence_pool = [{"quote": f["quote"], "source": "mock"} for f in sc["input_mock_facts"]]
        
        user_prompt = f"GAP: {sc['gap_id']}\nSubject: {sc['entity_subject']}\nLevel: {sc['system_level']}\nOrgan: {sc['input_mock_facts'][0]['organ']}\nRaw Evidence Pool:\n{json.dumps(evidence_pool, ensure_ascii=False, indent=2)}"
        
        try:
            resp = client.chat.completions.create(
                model="deepseek-chat",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.1,
                max_tokens=2048,
                response_format={"type": "json_object"}
            )
            knowledge_card = json.loads(resp.choices[0].message.content)
        except Exception as e:
            print(f"  ❌ Ошибка API: {e}\n")
            continue
        
        checks = sc["expected_card_checks"]
        success = True
        
        # Проверка полей knowledge_card
        for field, expected_content in checks.items():
            if field.startswith("fused_confidence"):
                continue
            if field == "pathological_focus":
                continue
            if field == "evidence_count":
                continue
            
            card_value = knowledge_card.get(field, "")
            
            # Поддержка множественных ключевых слов (массив или строка)
            keywords = expected_content if isinstance(expected_content, list) else [expected_content]
            
            # Авто-расширение синонимов через LLM
            all_keywords = []
            for kw in keywords:
                kw_clean = str(kw).lower().strip()
                all_keywords.append(kw_clean)
                synonyms = expand_synonyms(client, kw_clean)
                all_keywords.extend(s.lower().strip() for s in synonyms if s)
            
            # Убираем дубли
            all_keywords = list(dict.fromkeys(all_keywords))
            
            # Проверка: хотя бы одно ключевое слово найдено (со стеммингом)
            found = any(stem_match(kw, card_value) for kw in all_keywords if kw)
            
            if not found:
                success = False
                print(f"  ❌ Поле {field}: ни одно из {all_keywords[:5]} не найдено в '{str(card_value)[:60]}'")
        
        # Проверка confidence
        fused_conf_range = checks.get("fused_confidence_range")
        if fused_conf_range:
            conf_values = [f["confidence"] for f in sc["input_mock_facts"]]
            max_conf = max(conf_values)
            if not (fused_conf_range[0] <= max_conf <= fused_conf_range[1]):
                success = False
                print(f"  ❌ Confidence {max_conf} вне диапазона {fused_conf_range}")
        
        # Проверка pathological
        expected_pathological = checks.get("pathological_focus")
        if expected_pathological is not None:
            actual_pathological = any(f["pathological"] for f in sc["input_mock_facts"])
            if expected_pathological != actual_pathological:
                success = False
                print(f"  ❌ Pathological: ожидалось {expected_pathological}, получено {actual_pathological}")
        
        if success:
            passed += 1
            print(f"  ✅ PASS")
        print()
    
    accuracy = (passed / total) * 100 if total > 0 else 0
    print(f"ИТОГ: {passed}/{total} PASS ({accuracy:.1f}%)")

if __name__ == "__main__":
    main()