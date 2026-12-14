# clean_factory_sandbox.py (v1.0_PRE_PRODUCTION_CLEAN)
import os
from pathlib import Path

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
    LIVER_DIR = LIVER_DIR.resolve()

    print("=" * 70)
    print("БЕЗОПАСНАЯ ОЧИСТКА ВЕРФИ ПЕРЕД БОЕВЫМ СТАРТОМ ЗАВОДА КРС")
    print("=" * 70)

    # Список файлов на удаление в папке LIVER
    liver_trash = [
        "одиночные_факты_м1_верифицированные.jsonl",
        "одиночные_факты_м1.jsonl",
        "пакеты_сущностей_печень.jsonl",
        "накопитель_смежные_органы.jsonl",
        "рёбра_графа_печени.jsonl",
        "рёбра_графа_печени_sterile.jsonl",
        "рёбра_графа_печени_исправленные.jsonl",
        "взвешенный_граф_печени.json",
        "отчёт_покрытия_gaps.json",
        "rag_context_monolith.jsonl",
        "отклонённые_рёбра_м3.jsonl"
    ]

    # Список файлов на удаление в папке АВТОМАТИЧЕСКАЯ МОДУЛЬНАЯ СИСТЕМА
    command_trash = [
        "m3_cycle_summary.json",
        "m3_otc_report.json",
        "m3_evolver_report.json",
        "аудит_m4.json",
        "m4_evolver_report.json",
        "m5_active_learning_tasks.json",
        "глобальный_отчет_качества_проекта.json"
    ]

    deleted_count = 0

    # 1. Зачистка папки LIVER
    print(f"\n[CLEAN] Очистка директории LIVER:")
    if LIVER_DIR.exists():
        for filename in liver_trash:
            f_path = LIVER_DIR / filename
            if f_path.exists():
                f_path.unlink()
                print(f"  Удален: {filename}")
                deleted_count += 1
    else:
        print(f"  Папка LIVER не найдена: {LIVER_DIR}")

    # 2. Зачистка папки COMMAND
    print(f"\n[CLEAN] Очистка отчётов в АВТОМАТИЧЕСКАЯ МОДУЛЬНАЯ СИСТЕМА:")
    for filename in command_trash:
        f_path = BASE_DIR / filename
        if f_path.exists():
            f_path.unlink()
            print(f"  Удален: {filename}")
            deleted_count += 1

    # 3. Финальный аудит критических конфигов
    print(f"\n[GUARD] Верификация сохранности конфигурационного ядра:")
    critical_configs = [
        "pipeline_calibration_standard.json",
        "predicate_direction_rules.json",
        "gaps_config.json",
        "ontology_entities.json"
    ]
    
    for cfg in critical_configs:
        cfg_path = BASE_DIR / cfg
        if cfg_path.exists():
            print(f"  [СБЕРЕЖЕНО]: {cfg}")
        else:
            if cfg == "ontology_entities.json":
                print(f"  [ВНИМАНИЕ]: {cfg} НЕ НАЙДЕН! Проверьте локализацию!")
            else:
                print(f"  [ПРЕДУПРЕЖДЕНИЕ]: {cfg} отсутствует")

    print("\n" + "=" * 70)
    print(f"ОЧИСТКА ЗАВЕРШЕНА! Уничтожено {deleted_count} временных файлов.")
    print("=" * 70)
    
    return 0

if __name__ == "__main__":
    exit(main())