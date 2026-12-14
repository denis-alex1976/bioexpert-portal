# auto_pipeline_m3.py
import subprocess
import sys
from pathlib import Path

def run_step(script):
    """Запускает скрипт. Вывод идёт напрямую в консоль."""
    result = subprocess.run([sys.executable, script], cwd=str(Path(__file__).parent))
    return result.returncode == 0

def main():
    print("🚀 АВТО-ПАЙПЛАЙН M3")
    print("=========================================")
    
    print("\n📋 ШАГ 1/4: Калибровка M3")
    if not run_step("run_m3_calibration.py"):
        print("❌ Калибровка провалена. Останавливаем.")
        return
    
    print("\n📋 ШАГ 2/4: Построение рёбер")
    if not run_step("m3_edge_builder.py"):
        print("❌ Построение рёбер провалено.")
        return
    
    print("\n📋 ШАГ 3/4: AI-коррекция")
    if not run_step("m3_ai_corrector.py"):
        print("❌ AI-коррекция провалена.")
        return
    
    print("\n📋 ШАГ 4/4: Отчёт")
    run_step("generate_m3_report.py")
    
    print("\n✅ АВТО-ПАЙПЛАЙН M3 ЗАВЕРШЁН")

if __name__ == "__main__":
    main()