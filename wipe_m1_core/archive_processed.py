# archive_processed.py — архивация обработанных JSON + отчётов
import json
import shutil
from pathlib import Path
from datetime import datetime

def main():
    INPUT_DIR = Path("D:/АЛЬГИМЕД/RAG/PARSER.WIPE/output")
    ARCHIVE_DIR = INPUT_DIR / "archive"
    LIVER_DIR = Path("D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER")
    CMD_DIR = Path("D:/АЛЬГИМЕД/RAG/DIGITAL COW/Command/АВТОМАТИЧЕСКАЯ МОДУЛЬНАЯ СИСТЕМА")
    
    if not INPUT_DIR.exists():
        print("[ERROR] Папка input не найдена!")
        return 1
    
    ARCHIVE_DIR.mkdir(exist_ok=True)
    
    # Собираем JSON-файлы из input (кроме архива)
    json_files = [f for f in INPUT_DIR.glob("*.json") if f.name != "archive"]
    
    if not json_files:
        print("[INFO] Входные JSON не найдены.")
        return 0
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Собираем отчёты
    reports = {}
    
    m3_report = CMD_DIR / "m3_cycle_summary.json"
    m4_report = CMD_DIR / "аудит_m4.json"
    m5_report = LIVER_DIR / "отчёт_покрытия_gaps.json"
    m5_tasks = CMD_DIR / "m5_active_learning_tasks.json"
    
    for name, path in [("m3_cycle_summary", m3_report),
                        ("m4_weight_audit", m4_report),
                        ("m5_gap_report", m5_report),
                        ("m5_active_learning_tasks", m5_tasks)]:
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                try:
                    reports[name] = json.load(f)
                except Exception:
                    reports[name] = None
    
    archived_count = 0
    
    for file in json_files:
        # Создаём подпапку архива для этого файла
        file_archive_dir = ARCHIVE_DIR / f"{timestamp}_{file.stem[:50]}"
        file_archive_dir.mkdir(exist_ok=True)
        
        # 1. Копируем исходный JSON
        processed_copy = file_archive_dir / f"исходный{file.suffix}"
        shutil.copy2(file, processed_copy)
        
        # 2. Сохраняем отчёт, привязанный к этому файлу
        file_report = {
            "source_file": file.name,
            "processed_at": timestamp,
            "factory_reports": reports
        }
        
        report_path = file_archive_dir / "отчёт_завода.json"
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(file_report, f, ensure_ascii=False, indent=2)
        
        # 3. Удаляем исходный файл из input (он теперь в архиве)
        file.unlink()
        
        print(f"  [OK] {file.name} -> архив/{file_archive_dir.name}/")
        archived_count += 1
    
    print(f"\n[OK] Архивация завершена: {archived_count} файлов")
    return 0

if __name__ == "__main__":
    exit(main())