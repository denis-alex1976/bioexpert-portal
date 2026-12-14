# run_m3_calibration.py
import json
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / '.env')

from openai import OpenAI

def main():
    BASE_DIR = Path(__file__).parent
    benchmark_path = BASE_DIR / "m3_calibration_benchmark.json"
    prompt_path = BASE_DIR / "prompt_MODULE_M3_LINKING.txt"
    
    if not benchmark_path.exists() or not prompt_path.exists():
        print("Ошибка: эталон или промпт не найдены")
        return
    
    client = OpenAI(api_key=os.getenv("DEEPSEEK_API_KEY"), base_url="https://api.deepseek.com")
    
    benchmark = json.load(open(benchmark_path, encoding="utf-8"))
    system_prompt = open(prompt_path, encoding="utf-8").read()
    
    total = len(benchmark["scenarios"])
    passed = 0
    
    print(f"КАЛИБРОВКА M3: {total} сценариев\n")
    
    for sc in benchmark["scenarios"]:
        print(f"Тест {sc['id']}: {sc['description'][:60]}...")
        
        user_prompt = f"Проверь связи:\n{json.dumps(sc['input_mock_batch'], ensure_ascii=False)}"
        
        try:
            resp = client.chat.completions.create(
                model="deepseek-chat",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.0,
                max_tokens=512,
                response_format={"type": "json_object"}
            )
            discovered = json.loads(resp.choices[0].message.content).get("edges", [])
        except Exception as e:
            print(f"  ❌ Ошибка API: {e}\n")
            continue
        
        norm_disc = [(e.get("source","").lower().strip(), e.get("target","").lower().strip(), e.get("relationship_type","").lower().strip()) for e in discovered]
        norm_exp = [(e["source"].lower(), e["target"].lower(), e["relationship_type"].lower()) for e in sc["expected_edges"]]
        
        success = True
        validation_rule = sc.get("validation_rule", "exact_match")
        
        if validation_rule == "any_match":
            found_any = any(exp in norm_disc for exp in norm_exp)
            if not found_any:
                success = False
                print(f"  ❌ Ни одно ожидаемое ребро не найдено")
        else:
            for exp in norm_exp:
                if exp not in norm_disc:
                    success = False
                    print(f"  ❌ Пропущено: {exp}")
            for disc in norm_disc:
                if disc not in norm_exp:
                    success = False
                    print(f"  ❌ Лишнее: {disc}")
        
        if success:
            passed += 1
            print(f"  ✅ PASS")
        print()
    
    accuracy = (passed / total) * 100 if total > 0 else 0
    print(f"ИТОГ: {passed}/{total} PASS ({accuracy:.1f}%)")

if __name__ == "__main__":
    main()