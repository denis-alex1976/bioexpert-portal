# m3_automation_controller.py (v5.1_ULTRA_GUARD_FINAL)
import json
import os
import sys
import subprocess
from pathlib import Path

def run_submodule(script_name, base_dir, env_override=None):
    """Запуск подмодуля М3."""
    print(f"\n{'=' * 70}")
    print(f"[LAUNCH] Запуск: {script_name}")
    print(f"{'=' * 70}")

    script_path = base_dir / script_name
    if not script_path.exists():
        print(f"[ERROR] Скрипт {script_name} не найден в {base_dir}")
        return False

    cmd = [sys.executable, str(script_path)]
    current_env = os.environ.copy()
    current_env["PYTHONIOENCODING"] = "utf-8"

    if env_override:
        current_env.update(env_override)

    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=current_env)

    if res.stdout:
        print(res.stdout)
    if res.stderr:
        print(res.stderr)

    if res.returncode == 0:
        print(f"[SUCCESS] {script_name} завершён успешно")
        return True
    else:
        print(f"[ERROR] {script_name} завершён с ошибкой (код {res.returncode})")
        return False

def load_report(base_dir, report_name):
    """Загружает отчёт из JSON-файла."""
    report_path = base_dir / report_name
    if not report_path.exists():
        return None

    with open(report_path, "r", encoding="utf-8") as f:
        return json.load(f)

def check_otc_status(base_dir):
    """Проверяет статус ОТК из отчёта."""
    report = load_report(base_dir, "m3_otc_report.json")
    if report:
        return report.get("status", "UNKNOWN")
    return "UNKNOWN"

def main():
    BASE_DIR = Path(__file__).parent.resolve()

    print("=" * 70)
    print("АВТОМАТИЗАЦИЯ ЦЕХА М3: ПОЛНЫЙ ЦИКЛ (КАЛИБРОВКА)")
    print("=" * 70)

    # ШАГ 1: Сборка рёбер (m3_edge_processor.py) в режиме калибровки
    if not run_submodule("m3_edge_processor.py", BASE_DIR, {"M3_MODE": "CALIBRATION"}):
        print("\n[FATAL] Сборка рёбер провалена. Цикл остановлен.")
        return

    # ШАГ 2: ОТК (m3_factory_sterilizer.py)
    if not run_submodule("m3_factory_sterilizer.py", BASE_DIR):
        print("\n[FATAL] ОТК провален. Цикл остановлен.")
        return

    otc_status = check_otc_status(BASE_DIR)
    print(f"\n[INFO] Статус ОТК после первого прогона: {otc_status}")

    # ШАГ 3: Самообучение (m3_knowledge_evolver.py)
    if otc_status in ["WARN", "FAIL"]:
        print("\n[INFO] Статус требует самообучения. Запуск эволюции правил...")
        if not run_submodule("m3_knowledge_evolver.py", BASE_DIR):
            print("\n[WARN] Самообучение завершилось с ошибкой, но цикл продолжается.")

        # ШАГ 4: Повторный ОТК после самообучения
        print("\n[INFO] Повторный прогон ОТК после самообучения...")
        if not run_submodule("m3_factory_sterilizer.py", BASE_DIR):
            print("\n[FATAL] Повторный ОТК провален. Цикл остановлен.")
            return

        final_status = check_otc_status(BASE_DIR)
        print(f"\n[INFO] Финальный статус ОТК: {final_status}")
    else:
        final_status = otc_status
        print("\n[INFO] Самообучение не требуется.")

    # ШАГ 4.5: ФИНАЛЬНАЯ САНАЦИЯ ГРАФА (ПУРИФАЙЕР ПОСЛЕ ОТК)
    print("\n" + "=" * 70)
    print("[ШАГ 4.5] ФИНАЛЬНАЯ САНАЦИЯ ГРАФА: АКТИВАЦИЯ ULTRA_GUARD")
    print("=" * 70)

    from m3_edge_processor import run_emergency_edge_purifier
    LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
    LIVER_DIR = LIVER_DIR.resolve()
    run_emergency_edge_purifier(LIVER_DIR)

    # ШАГ 5: Финальный отчёт
    print("\n" + "=" * 70)
    print("ИТОГОВЫЙ ОТЧЁТ ЦИКЛА М3")
    print("=" * 70)

    otc_report = load_report(BASE_DIR, "m3_otc_report.json")
    evolver_report = load_report(BASE_DIR, "m3_evolver_report.json")

    if otc_report:
        print(f"Всего рёбер на входе: {otc_report.get('total_input', 0)}")
        print(f"Принято рёбер: {otc_report.get('accepted', 0)}")
        rejected = otc_report.get('rejected', {})
        print(f"Отклонено рёбер: {sum(rejected.values())}")
        print(f"  - Self-loops: {rejected.get('self_loops', 0)}")
        print(f"  - Дубликаты: {rejected.get('duplicates', 0)}")
        print(f"  - Инверсии: {rejected.get('inversions', 0)}")
        print(f"  - Невалидные предикаты: {rejected.get('invalid_predicates', 0)}")
        print(f"  - Нарушения уровней: {rejected.get('level_violations', 0)}")

        f1 = otc_report.get('f1_metrics', {})
        print(f"\nF1-Score: {f1.get('f1_score', 0):.3f}")
        print(f"Precision: {f1.get('precision', 0):.3f}")
        print(f"Recall: {f1.get('recall', 0):.3f}")

    if evolver_report:
        print(f"\nСамообучение:")
        print(f"  - Добавлено исключений: {evolver_report.get('new_exceptions_added', 0)}")
        print(f"  - Подтверждено отклонений: {evolver_report.get('confirmed_rejects', 0)}")

    print(f"\n[FINAL STATUS] {final_status}")

    # Сохранение сводного отчёта
    summary = {
        "cycle": "M3_FULL_CYCLE_CALIBRATION",
        "final_status": final_status,
        "otc_report": otc_report,
        "evolver_report": evolver_report
    }

    summary_path = BASE_DIR / "m3_cycle_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"\n[INFO] Сводный отчёт сохранён: {summary_path.name}")

if __name__ == "__main__":
    main()