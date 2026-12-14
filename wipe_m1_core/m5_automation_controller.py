# m5_automation_controller.py (v5.5_FULL_CYCLE)
import os
import subprocess
import sys
from pathlib import Path

def run_step(script_name, base_dir):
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
    print("АВТОМАТИЗАЦИЯ ЦЕХА М5: ПОЛНЫЙ ЦИКЛ (v5.5)")
    print("=" * 70)
    
    # 1. GAP-анализ
    if not run_step("m5_gap_analyzer.py", BASE_DIR):
        print("\n[FATAL] GAP-анализ провален.")
        return
    
    # 2. ОТК GAP
    if not run_step("m5_factory_sterilizer.py", BASE_DIR):
        print("\n[FATAL] ОТК GAP провален.")
        return
    
    # 3. Генератор ТЗ на догрузку
    if not run_step("m5_knowledge_evolver.py", BASE_DIR):
        print("\n[WARN] Генератор ТЗ завершился с ошибкой.")
    
    # 4. Экспорт RAG-монолита
    if not run_step("m5_rag_generator.py", BASE_DIR):
        print("\n[WARN] Экспорт RAG завершился с ошибкой.")
    
    print("\n" + "=" * 70)
    print("ЦИКЛ М5 ЗАВЕРШЁН")
    print("=" * 70)

if __name__ == "__main__":
    main()