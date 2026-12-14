import subprocess
import sys
from pathlib import Path

def run_step(script):
    result = subprocess.run([sys.executable, script], cwd=str(Path(__file__).parent))
    return result.returncode == 0

def main():
    print("🚀 ПОЛНЫЙ ПАЙПЛАЙН M1-M5")
    
    print("\n📋 M1: Извлечение фактов")
    if not run_step("run_json_through_modules.py"):
        print("❌ M1 провален")
        return
    
    print("\n📋 M2: Синтез микрофайлов")
    if not run_step("m2_creator.py"):
        print("❌ M2 провален")
        return
    
    print("\n📋 M3: Калибровка + Рёбра + AI-коррекция")
    if not run_step("auto_pipeline_m3.py"):
        print("❌ M3 провален")
        return
    
    print("\n📋 M4: Валидация и веса")
    if not run_step("m4_weight_calculator.py"):
        print("❌ M4 провален")
        return
    
    print("\n📋 M4: Проверка калибровки")
    if not run_step("check_m4_calibration.py"):
        print("❌ Калибровка M4 провалена")
        return
    
    print("\n📋 M5: Агрегация и GAP-анализ")
    if not run_step("m5_aggregator.py"):
        print("❌ M5 провален")
        return
    
    print("\n📋 M5: Проверка калибровки")
    if not run_step("m5_calibration.py"):
        print("❌ Калибровка M5 провалена")
        return
    
    print("\n📋 M5: Визуализация качества")
    if not run_step("m5_visualizer.py"):
        print("❌ Визуализация M5 провалена")
        return
    
    print("\n✅ ПОЛНЫЙ ПАЙПЛАЙН ЗАВЕРШЁН")

if __name__ == "__main__":
    main()