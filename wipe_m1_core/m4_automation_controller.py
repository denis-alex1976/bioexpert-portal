# m4_automation_controller.py (v5.4_FINAL_NO_SELF_LEARNING)
import os
import subprocess
import sys
from pathlib import Path

def run_step(script_name, base_dir):
    """Запуск подпроцесса М4."""
    print(f"\n{'=' * 70}")
    print(f"[LAUNCH] Запуск: {script_name}")
    print(f"{'=' * 70}")
    
    script_path = base_dir / script_name
    if not script_path.exists():
        print(f"[ERROR] Скрипт {script_name} не найден")
        return False
    
    cmd = [sys.executable, str(script_path)]
    current_env = os.environ.copy()
    current_env["PYTHONIOENCODING"] = "utf-8"
    
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=current_env)
    
    if res.stdout:
        print(res.stdout)
    if res.stderr:
        print(res.stderr)
    
    if res.returncode == 0:
        print(f"[SUCCESS] {script_name} завершён")
        return True
    else:
        print(f"[ERROR] {script_name} завершён с ошибкой (код {res.returncode})")
        return False

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    
    print("=" * 70)
    print("АВТОМАТИЗАЦИЯ ЦЕХА М4: ВЕСА И СЕПАРАЦИЯ (v5.4 FINAL)")
    print("=" * 70)
    
    # Шаг 1: Калькулятор весов
    if not run_step("m4_weight_calculator.py", BASE_DIR):
        print("\n[FATAL] Расчёт весов провален.")
        return
    
    # Шаг 2: ОТК весов
    if not run_step("m4_factory_sterilizer.py", BASE_DIR):
        print("\n[FATAL] ОТК весов провален.")
        return
    
    print("\n" + "=" * 70)
    print("ЦИКЛ М4 ЗАВЕРШЁН (МАТЕМАТИЧЕСКИЙ КОНТУР БЕЗ ИИ-САМООБУЧЕНИЯ)")
    print("=" * 70)

if __name__ == "__main__":
    main()