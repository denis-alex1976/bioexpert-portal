# auto_pipeline.py
import subprocess
import sys
from pathlib import Path

def run_step(name, script):
    print(f"\n{'='*60}")
    print(f"  ШАГ: {name}")
    print(f"{'='*60}")
    result = subprocess.run([sys.executable, script], cwd=str(Path(__file__).parent))
    if result.returncode != 0:
        print(f"❌ Ошибка на шаге: {name}")
        return False
    return True

def main():
    print("🚀 АВТОМАТИЧЕСКИЙ ЦИКЛ ОБРАБОТКИ M1")
    print("=========================================")
    
    # Цикл: прогон → анализ → калибровка
    for iteration in range(1, 4):
        print(f"\n🔄 ИТЕРАЦИЯ {iteration}")
        
        # Шаг 1: Прогон конвейера
        if not run_step("Прогон M1", "run_json_through_modules.py"):
            break
        
        # Шаг 2: Авто-анализ карантина
        if not run_step("Анализ карантина", "analyze_quarantine.py"):
            break
        
        # Шаг 3: Калибровка
        if not run_step("Калибровка", "run_calibration.py"):
            break
        
        print(f"\n✅ Итерация {iteration} завершена")
    
    print(f"\n{'='*60}")
    print("  ЦИКЛ ЗАВЕРШЁН")
    print(f"{'='*60}")

if __name__ == "__main__":
    main()