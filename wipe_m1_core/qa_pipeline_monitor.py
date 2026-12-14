# qa_pipeline_monitor.py (v1.2 без эмодзи)
import json
import os
import random
import sys
import io
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

# Защита от UnicodeEncodeError в Windows
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

def clean_name(name):
    import re
    return " ".join(str(name).lower().strip().split())

def ai_evaluate_sample(client, stage_name, sample_data, context_info=""):
    """Экспертный ИИ-аудит случайной выборки артефактов модуля."""
    prompt = f"""
    Ты — Главный инженер качества (QA Director) в проекте построения графа знаний "Цифровая печень КРС".
    Твоя задача — провести жесткий аудит выходящего продукта на этапе [{stage_name}].
    
    Дополнительный контекст этапа: {context_info}
    
    Выборка случайных объектов для визуально-смысловой оценки:
    {json.dumps(sample_data, ensure_ascii=False, indent=2)}
    
    ЗАДАНИЕ:
    1. Визуально и логически оцени качество предоставленной выборки.
    2. Выяви скрытые системные ошибки, аномалии, шумы, инверсии или логические несоответствия ветеринарной биохимии.
    3. Определи фундаментальные причины (Root Cause) этих отклонений.
    4. Дай точные инженерные рекомендации по их автоматической корректировке в коде или промптах.
    
    Ответь СТРОГО в формате JSON:
    {{
      "stage_status": "EXCELLENT" | "STABLE" | "CRITICAL_REVISION_REQUIRED",
      "sample_accuracy_pct": число от 0 до 100,
      "detected_anomalies": [
         {{"object_id": "ID или имя объекта", "anomaly_description": "что именно не так"}}
      ],
      "root_causes": ["почему эта ошибка возникает"],
      "engineering_recommendations": ["конкретные шаги по исправлению"]
    }}
    """
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        content = response.choices[0].message.content
        return json.loads(content)
    except Exception as e:
        return {"stage_status": "ERROR", "error": str(e)}

def load_jsonl(path):
    items = []
    if not path.exists():
        return items
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    items.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return items

def main():
    load_dotenv(Path(__file__).parent / '.env')
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / "../../LIVER"
    
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("[ERROR] DEEPSEEK_API_KEY не найден в .env")
        return
    
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    global_report = {}
    print("[LAUNCH] Запуск сквозного ИИ-мониторинга качества...")
    print("=" * 80)

    # =====================================================================
    # ЭТАП M1
    # =====================================================================
    print("\n[STAGE M1] Аудит фактов")
    print("-" * 60)
    
    m1_files = {
        "одиночные_факты_м1_верифицированные.jsonl": "Верифицированные факты М1"
    }
    
    m1_samples = []
    m1_total = 0
    
    for fname, label in m1_files.items():
        fpath = LIVER_DIR / fname
        if fpath.exists():
            items = load_jsonl(fpath)
            m1_total += len(items)
            print(f"  [OK] {fname}: {len(items)} {label}")
            if items and len(m1_samples) < 5:
                sample_size = min(5 - len(m1_samples), len(items))
                m1_samples.extend(random.sample(items, sample_size))
    
    if m1_samples:
        print(f"  [INFO] Выборка: {len(m1_samples)} фактов")
        global_report["M1_FACT_EXTRACTION"] = ai_evaluate_sample(
            client, "M1_FACT_EXTRACTION", m1_samples,
            f"Всего фактов: {m1_total}. Проверка чистоты и атомарности. "
            f"ВАЖНО: Внедрён новый стандарт метаданных. Если запись содержит ключ "
            f"'reference_range' с числовыми границами нормы (например, '0,67 | 0,74'), "
            f"этот факт является 100% ВАЛИДНЫМ — это паспорт нормального гомеостаза коровы. "
            f"Не считать его ошибкой или мусором."
        )
        status = global_report["M1_FACT_EXTRACTION"].get("stage_status", "N/A")
        accuracy = global_report["M1_FACT_EXTRACTION"].get("sample_accuracy_pct", "N/A")
        print(f"  [RESULT] {status} | Точность: {accuracy}%")

    # =====================================================================
    # ЭТАП M2
    # =====================================================================
    print("\n[STAGE M2] Аудит микрофайлов")
    print("-" * 60)
    
    m2_path = LIVER_DIR / "пакеты_сущностей_печень.jsonl"
    if m2_path.exists():
        items = load_jsonl(m2_path)
        print(f"  [OK] пакеты_сущностей_печень.jsonl: {len(items)} записей")
        
        if items:
            sample = random.sample(items, min(3, len(items)))
            clean_sample = []
            for mf in sample:
                clean_mf = {}
                for key, value in mf.items():
                    if isinstance(value, list):
                        clean_mf[key] = f"[{len(value)} элементов]"
                    elif isinstance(value, dict):
                        clean_mf[key] = f"[{len(value)} ключей]"
                    elif isinstance(value, str) and len(value) > 200:
                        clean_mf[key] = value[:200] + "..."
                    else:
                        clean_mf[key] = value
                clean_sample.append(clean_mf)
            
            print(f"  [INFO] Выборка: {len(clean_sample)} микрофайлов")
            global_report["M2_ENTITY_CLUSTERING"] = ai_evaluate_sample(
                client, "M2_ENTITY_CLUSTERING", clean_sample,
                f"Всего микрофайлов: {len(items)}. Проверка группировки."
            )
            status = global_report["M2_ENTITY_CLUSTERING"].get("stage_status", "N/A")
            accuracy = global_report["M2_ENTITY_CLUSTERING"].get("sample_accuracy_pct", "N/A")
            print(f"  [RESULT] {status} | Точность: {accuracy}%")
    else:
        print("  [WARN] Файл не найден")

    # =====================================================================
    # ЭТАП M3
    # =====================================================================
    print("\n[STAGE M3] Аудит рёбер")
    print("-" * 60)
    
    m3_path = LIVER_DIR / "рёбра_графа_печени_исправленные.jsonl"
    if m3_path.exists():
        items = load_jsonl(m3_path)
        print(f"  [OK] рёбра: {len(items)}")
        
        if items:
            sample = random.sample(items, min(5, len(items)))
            print(f"  [INFO] Выборка: {len(sample)} рёбер")
            global_report["M3_EDGE_BUILDER_AI_REFINEMENT"] = ai_evaluate_sample(
                client, "M3_EDGE_BUILDER_AND_AI_REFINEMENT", sample,
                "Проверка предикатов и инверсий."
            )
            status = global_report["M3_EDGE_BUILDER_AI_REFINEMENT"].get("stage_status", "N/A")
            accuracy = global_report["M3_EDGE_BUILDER_AI_REFINEMENT"].get("sample_accuracy_pct", "N/A")
            print(f"  [RESULT] {status} | Точность: {accuracy}%")

    # =====================================================================
    # ЭТАП M4
    # =====================================================================
    print("\n[STAGE M4] Аудит взвешивания")
    print("-" * 60)
    
    m4_path = LIVER_DIR / "взвешенный_граф_печени.json"
    if m4_path.exists():
        with open(m4_path, "r", encoding="utf-8") as f:
            edges = json.load(f)
        print(f"  [OK] взвешенный граф: {len(edges)} рёбер")
        
        if edges:
            sample = random.sample(edges, min(5, len(edges)))
            print(f"  [INFO] Выборка: {len(sample)} рёбер")
            global_report["M4_MATHEMATICAL_WEIGHTS_ANTI_LOOP"] = ai_evaluate_sample(
                client, "M4_MATHEMATICAL_WEIGHTS_AND_ANTI_LOOP", sample,
                f"Всего рёбер: {len(edges)}. Проверка весов."
            )
            status = global_report["M4_MATHEMATICAL_WEIGHTS_ANTI_LOOP"].get("stage_status", "N/A")
            accuracy = global_report["M4_MATHEMATICAL_WEIGHTS_ANTI_LOOP"].get("sample_accuracy_pct", "N/A")
            print(f"  [RESULT] {status} | Точность: {accuracy}%")

    # =====================================================================
    # ЭТАП M5
    # =====================================================================
    print("\n[STAGE M5] Аудит GAP-матрицы")
    print("-" * 60)
    
    m5_path = LIVER_DIR / "отчёт_покрытия_gaps.json"
    if m5_path.exists():
        with open(m5_path, "r", encoding="utf-8") as f:
            gaps_report = json.load(f)
        
        audit_list = gaps_report.get("gaps_audit", [])
        print(f"  [OK] GAP: {len(audit_list)}")
        
        if audit_list:
            sample = random.sample(audit_list, min(3, len(audit_list)))
            clean_sample = []
            for gap in sample:
                clean_gap = {
                    "gap_id": gap.get("gap_id"),
                    "name": gap.get("name"),
                    "severity": gap.get("severity"),
                    "status": gap.get("status"),
                    "metrics": gap.get("metrics")
                }
                clean_sample.append(clean_gap)
            
            print(f"  [INFO] Выборка: {len(clean_sample)} GAP")
            global_report["M5_GAP_ANALYSIS_MATRIX"] = ai_evaluate_sample(
                client, "M5_GAP_ANALYSIS_MATRIX", clean_sample,
                "Проверка порогов закрытия GAP."
            )
            status = global_report["M5_GAP_ANALYSIS_MATRIX"].get("stage_status", "N/A")
            accuracy = global_report["M5_GAP_ANALYSIS_MATRIX"].get("sample_accuracy_pct", "N/A")
            print(f"  [RESULT] {status} | Точность: {accuracy}%")

    # =====================================================================
    # СОХРАНЕНИЕ
    # =====================================================================
    output_report_path = LIVER_DIR / "глобальный_отчет_качества_проекта.json"
    with open(output_report_path, "w", encoding="utf-8") as f_out:
        json.dump(global_report, f_out, ensure_ascii=False, indent=2)

    # =====================================================================
    # ФИНАЛЬНЫЙ ВЫВОД
    # =====================================================================
    print("\n" + "=" * 80)
    print("[SUMMARY] ФИНАЛЬНЫЙ ОТЧЁТ QA-МОНИТОРИНГА")
    print("=" * 80)
    
    for stage, data in global_report.items():
        if "error" in data:
            print(f"\n[ERROR] {stage}: {data['error']}")
            continue
        
        status = data.get("stage_status", "N/A")
        accuracy = data.get("sample_accuracy_pct", "N/A")
        anomalies = data.get("detected_anomalies", [])
        recommendations = data.get("engineering_recommendations", [])
        
        status_text = "[EXCELLENT]" if status == "EXCELLENT" else ("[STABLE]" if status == "STABLE" else "[CRITICAL]")
        
        print(f"\n{status_text} Этап: {stage}")
        print(f"   Статус: {status}")
        print(f"   Точность: {accuracy}%")
        print(f"   Аномалий: {len(anomalies)}")
        if anomalies:
            for anomaly in anomalies[:3]:
                print(f"   - {anomaly.get('object_id', 'N/A')}: {anomaly.get('anomaly_description', '')[:80]}")
        if recommendations:
            print(f"   Рекомендация: {recommendations[0][:80]}")
    
    print(f"\n[INFO] Отчёт: {output_report_path.name}")
    print("=" * 80)

if __name__ == "__main__":
    main()