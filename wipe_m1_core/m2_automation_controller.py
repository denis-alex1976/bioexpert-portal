# m2_automation_controller.py (v4.7_AUTOMATION)
import json
import os
import subprocess
import sys
from pathlib import Path

def run_step(script_name, args=[]):
    """Безопасный запуск дочернего скрипта с поддержкой локали UTF-8."""
    print(f"[LAUNCH] Запуск цеха М2: {script_name} {' '.join(args)}...")
    try:
        cmd = [sys.executable, script_name] + args
        current_env = os.environ.copy()
        current_env["PYTHONIOENCODING"] = "utf-8"
        
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=current_env)
        if result.returncode != 0:
            print(f"[ERROR] Сбой в цехе М2 при выполнении {script_name}:\n{result.stderr}")
            return False, result.stdout
        return True, result.stdout
    except Exception as e:
        print(f"[FATAL] Критический отказ скрипта {script_name}: {e}")
        return False, ""

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    
    print("=" * 70)
    print("[LAUNCH] ДИСПЕТЧЕР АВТОМАТИЗАЦИИ М2: ЦИКЛ СЛОЯ B")
    print("=" * 70)

    # ШАГ 1: Кластеризация хабов
    success, _ = run_step("m2_creator.py")
    if not success:
        return

    # ШАГ 2: Математический ОТК
    success, sterilizer_out = run_step("m2_factory_sterilizer.py")
    print(sterilizer_out)

    # ШАГ 3: Триаж сирот
    success, _ = run_step("m2_ontology_fixer.py")

    # ШАГ 4: Самообучение (ИИ-разрешение синонимии)
    print("\n[САМООБУЧЕНИЕ] ИИ-анализ сирот и слияние синонимов...")
    success, _ = run_step("m2_knowledge_evolver.py")

    # ШАГ 5: Повторная стабилизация
    print("\n[ЦИКЛ 2] Повторная кластеризация...")
    success, _ = run_step("m2_creator.py")
    if not success:
        return

    # ШАГ 6: Повторный ОТК
    success, sterilizer_out = run_step("m2_factory_sterilizer.py")
    print(sterilizer_out)

    # ШАГ 7: ИИ-аудит
    print("\n[ЭКСПЕРТИЗА] ИИ-мониторинг качества...")
    success, monitor_out = run_step("qa_pipeline_monitor.py")
    print(monitor_out)

    print("\n" + "=" * 70)
    print("[PASS] ЦИКЛ СЛОЯ B ЗАВЕРШЁН")
    print("=" * 70)

if __name__ == "__main__":
    main()