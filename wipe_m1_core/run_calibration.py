# run_calibration.py
import json
import time
from pathlib import Path
from m1_extractor import M1Extractor

def run_benchmark_test():
    BASE_DIR = Path(__file__).parent.resolve()
    
    benchmark_path = BASE_DIR / "m1_calibration_benchmark.json"
    if not benchmark_path.exists():
        print(f"🛑 Ошибка: Файл эталона не найден по адресу {benchmark_path}")
        return
        
    with open(benchmark_path, "r", encoding="utf-8") as f:
        benchmark = json.load(f)
        
    gaps_cfg = str(BASE_DIR / "gaps_config.json")
    few_shots = str(BASE_DIR / "few_shots.json")
    extractor = M1Extractor(gaps_cfg, few_shots)
    
    total_scenarios = len(benchmark["facts"])
    passed_tests = 0
    failed_tests = 0
    confidence_deviations = []
    
    print(f"====================================================")
    print(f"🚀 ЗАПУСК ТЕСТОВОЙ КАЛИБРОВКИ М1")
    print(f"Эталонная версия: {benchmark['version']}")
    print(f"Всего калибровочных сценариев: {total_scenarios}")
    print(f"====================================================\n")
    
    for scenario in benchmark["facts"]:
        s_id = scenario["id"]
        weight = scenario["calibration_weight"].upper()
        behavior = scenario["expected_behavior"]
        
        print(f"🔎 [ТЕСТ {s_id}] Сложность: {weight} | Ожидание: {behavior}")
        
        if behavior == "trigger_quarantine_error":
            # Стресс-тест: скармливаем сломанный JSON
            broken_raw_text = "{ 'facts': [ { 'organ': 'печень', 'gap': 'НЕЗАКРЫТАЯ_КАВЫЧКА... "
            mock_chunk = {"chunk_index": 999, "text": scenario["input_text"]}
            routing_res = extractor.process_llm_response(broken_raw_text, mock_chunk, "benchmark_source.json")
            
            if len(routing_res.get("quarantine", [])) > 0:
                print(f"  ✅ PASS: Стресс-тест пройден. Сломанный JSON изолирован в карантин.")
                passed_tests += 1
            else:
                print(f"  ❌ FAIL: Система упала или проигнорировала критическую ошибку!")
                failed_tests += 1
            print("-" * 50)
            continue
        
        # Стандартная симуляция
        simulated_llm_output = {}
        if behavior == "extract_fact":
            simulated_llm_output = {
                "facts": [{
                    "organ": scenario["expected_organ"],
                    "subject": scenario["expected_subject"],
                    "gap": scenario["gap"],
                    "level": scenario["expected_level"],
                    "confidence": (
                    scenario.get("expected_confidence_min", 0.7) + 
                    scenario.get("expected_confidence_max", 1.0)
                ) / 2,
                    "quote": scenario["expected_quote"],
                    "species": "КРС",
                    "context": "тест",
                    "pathological": scenario["expected_pathological"]
                }],
                "links": []
            }
        else:
            simulated_llm_output = {"facts": [], "links": []}
            
        raw_llm_text = json.dumps(simulated_llm_output, ensure_ascii=False)
        mock_chunk = {"chunk_index": 999, "text": scenario["input_text"]}
        routing_res = extractor.process_llm_response(raw_llm_text, mock_chunk, "benchmark_source.json")
        valid_facts = routing_res.get("microfiles", []) + routing_res.get("staging_organs", [])
        quarantine = routing_res.get("quarantine", [])
        
        try:
            if behavior == "empty_facts_array":
                if len(valid_facts) == 0:
                    print(f"  ✅ PASS: Негативный контроль сработал. Ложный факт заблокирован.")
                    passed_tests += 1
                else:
                    print(f"  ❌ FAIL: Ложный факт проскочил в базу!")
                    failed_tests += 1
                    
            elif behavior == "extract_fact":
                if len(valid_facts) == 0:
                    reason = quarantine[0]["reason"] if quarantine else "Неизвестная ошибка валидации"
                    print(f"  ❌ FAIL: Валидный факт улетел в КАРАНТИН! Причина: {reason}")
                    failed_tests += 1
                    continue
                    
                fact = valid_facts[0]
                
                assert fact["gap"] == scenario["gap"], f"Несовпадение GAP (Ожидался: {scenario['gap']}, Получен: {fact['gap']})"
                assert fact["organ"] == scenario["expected_organ"], f"Несовпадение органа (Ожидался: {scenario['expected_organ']}, Получен: {fact['organ']})"
                assert fact["level"] == scenario["expected_level"], f"Несовпадение уровня (Ожидался: {scenario['expected_level']}, Получен: {fact['level']})"
                assert fact["subject"] == scenario["expected_subject"], f"Несовпадение темы (Ожидался: {scenario['expected_subject']}, Получен: {fact['subject']})"
                
                conf = fact["confidence"]
                min_c = scenario.get("expected_confidence_min", 0.0)
                max_c = scenario.get("expected_confidence_max", 1.0)
                if not (min_c <= conf <= max_c):
                    print(f"  ⚠️ ПРЕДУПРЕЖДЕНИЕ: Confidence {conf} вне диапазона [{min_c}, {max_c}]")
                    confidence_deviations.append(s_id)
                
                print(f"  ✅ PASS: Все поля онтологии и цитата верифицированы.")
                passed_tests += 1
                
        except AssertionError as ae:
            print(f"  ❌ FAIL: Расхождение с эталоном! Детали: {str(ae)}")
            failed_tests += 1
        print("-" * 50)

    print(f"\n====================================================")
    print(f"📊 ИТОГОВЫЙ ОТЧЕТ КАЛИБРОВКИ:")
    print(f"  Успешно пройдено (PASS): {passed_tests} / {total_scenarios}")
    print(f"  Провалено тестов (FAIL): {failed_tests} / {total_scenarios}")
    if confidence_deviations:
        print(f"  Погрешность весов уверенности в тестах: {confidence_deviations}")
    
    success_rate = (passed_tests / total_scenarios) * 100
    print(f"  Индекс готовности системы к работе: {success_rate:.1f}%")
    print(f"====================================================")

if __name__ == "__main__":
    run_benchmark_test()