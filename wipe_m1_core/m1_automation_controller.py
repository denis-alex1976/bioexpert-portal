# m1_automation_controller.py (Финальный Инжектор Тестового Русла v3.2)
import os
import sys
import json
import subprocess
from pathlib import Path

def run_script(script_name):
    try:
        BASE_DIR = Path(__file__).parent.resolve()
        script_path = BASE_DIR / script_name
        cmd = [sys.executable, str(script_path)]
        current_env = os.environ.copy()
        current_env["PYTHONIOENCODING"] = "utf-8"
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=current_env,
            cwd=str(BASE_DIR)
        )
        combined = (result.stdout or "") + "\n--- STDERR ---\n" + (result.stderr or "")
        return result.returncode == 0, combined
    except Exception as e:
        return False, str(e)

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = (BASE_DIR / ".." / ".." / "LIVER").resolve()
    
    FACTORY_MODE = os.environ.get("GLOBAL_FACTORY_MODE", "CALIBRATION").upper().strip()
    
    print("=" * 70)
    print(f"КОНТРОЛЛЕР М1: УПРАВЛЕНИЕ ПОТОКАМИ ЗНАНИЙ [{FACTORY_MODE}]")
    print("=" * 70)

    if FACTORY_MODE == "CALIBRATION":
        print("[INFO] Режим калибровки. Проверка и инжекция тестового русла...")
        
        standard_path = BASE_DIR / "pipeline_calibration_standard.json"
        calib_temp_path = LIVER_DIR / "m1_calib_temp.jsonl"
        
        # ПРЯМАЯ ДЕТЕРМИНИРОВАННАЯ СБОРКА ТЕСТОВОГО РУСЛА
        if standard_path.exists():
            try:
                if not LIVER_DIR.exists():
                    LIVER_DIR.mkdir(parents=True, exist_ok=True)
                    
                with open(standard_path, "r", encoding="utf-8") as f_in:
                    standard_data = json.load(f_in)
                
                facts_pool = standard_data.get("M1_STAGE_INPUT", {}).get("facts", [])
                
                with open(calib_temp_path, "w", encoding="utf-8") as f_out:
                    for fact in facts_pool:
                        f_out.write(json.dumps(fact, ensure_ascii=False) + "\n")
                        
                print(f"  [ИНЖЕКЦИЯ УСПЕШНА]: Создан {calib_temp_path.name} из {standard_path.name} ({len(facts_pool)} строк).")
            except Exception as e:
                print(f"  [ERROR] Не удалось распаковать эталон: {e}")
                return 1
        else:
            print(f"  [WARN] Исходный эталон {standard_path.name} не найден в Command! Запуск легаси-сборщика...")
            success, _ = run_script("build_calibration_monolith.py")
            if not success: 
                print("[ERROR] Легаси-сборщик провален")
                return 1

        # Запуск M1 Gate (калибровочный режим)
        print("[INFO] Запуск M1 Gate (калибровка)...")
        success, out = run_script("m1_ontology_gate.py")
        if not success:
            print(f"[ERROR] M1 Gate провален. Вывод:\n{out}")
            return 1
        
        print(out)
        
        # Запуск ontology_auto_fixer
        print("[INFO] Запуск ontology_auto_fixer...")
        success, out = run_script("ontology_auto_fixer.py")
        if not success:
            print(f"[ERROR] ontology_auto_fixer провален. Вывод:\n{out}")
            return 1
        
        print(out)
        
        # Повторный запуск M1 Gate для финального F1
        print("[INFO] Повторный запуск M1 Gate...")
        success, gate_out = run_script("m1_ontology_gate.py")
        print(gate_out)
        
        if success:
            return 0
        else:
            return 1
    else:
        # БОЕВОЙ РЕЖИМ
        print("[INFO] Боевой режим. Запуск M1 Gate...")
        success, out = run_script("m1_ontology_gate.py")
        if not success:
            print(f"[ERROR] M1 Gate провален. Вывод:\n{out}")
            return 1
        
        print(out)
        
        success, out = run_script("ontology_auto_fixer.py")
        if not success:
            print(f"[ERROR] ontology_auto_fixer провален. Вывод:\n{out}")
            return 1
        
        print(out)
        
        success, gate_out = run_script("m1_ontology_gate.py")
        print(gate_out)
        
        return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())