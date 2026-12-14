# generate_report.py
import json
from pathlib import Path
from collections import Counter
from datetime import datetime

def generate_report():
    BASE_DIR = Path(__file__).parent
    LIVER_DIR = BASE_DIR / "../../LIVER"
    
    # Файлы
    microfiles_path = LIVER_DIR / "микрофайлы.jsonl"
    staging_path = LIVER_DIR / "смежные_органы_накопитель.jsonl"
    quarantine_path = LIVER_DIR / "карантин.jsonl"
    links_path = LIVER_DIR / "связи.jsonl"
    
    report = {
        "timestamp": datetime.now().isoformat(),
        "module": "M1",
        "files": {}
    }
    
    # 1. Микрофайлы (печень)
    if microfiles_path.exists():
        facts = []
        with open(microfiles_path, 'r', encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    facts.append(json.loads(line))
        
        gaps = Counter(f.get('gap', 'UNKNOWN') for f in facts)
        levels = Counter(f.get('level', 'UNKNOWN') for f in facts)
        organs = Counter(f.get('organ', 'UNKNOWN') for f in facts)
        confidences = [f.get('confidence', 0) for f in facts if f.get('confidence')]
        
        # Распределение confidence по диапазонам
        conf_ranges = {
            "высокий_0.85_плюс": len([c for c in confidences if c >= 0.85]),
            "средний_0.7_0.85": len([c for c in confidences if 0.7 <= c < 0.85]),
            "низкий_менее_0.7": len([c for c in confidences if c < 0.7])
        }
        
        # Распределение pathological
        pathological_dist = Counter(f.get('pathological') for f in facts)
        
        # Проверка «чужих» органов
        valid_organs = {"печень", "нет", "кровь", "плазма"}
        foreign_organs = [f.get('organ') for f in facts if f.get('organ') not in valid_organs]
        
        # Качественные характеристики
        # 1. Длина цитат
        quote_lengths = [len(f.get('quote', '')) for f in facts]
        avg_quote_len = round(sum(quote_lengths) / len(quote_lengths), 1) if quote_lengths else 0
        
        # 2. Уникальность ID
        fact_ids = [f.get('id', '') for f in facts]
        unique_ids = len(set(fact_ids))
        duplicate_ids = len(fact_ids) - unique_ids
        
        # 3. Полнота обязательных полей
        required_fields = ["id", "organ", "quote", "subject", "gap", "level", "confidence", "source_file", "source_chunk"]
        complete_facts = sum(1 for f in facts if all(f.get(field) is not None for field in required_fields))
        incomplete_facts = len(facts) - complete_facts
        
        # 4. Длина субъектов
        subject_lengths = [len(f.get('subject', '')) for f in facts if f.get('subject')]
        avg_subject_len = round(sum(subject_lengths) / len(subject_lengths), 1) if subject_lengths else 0
        
        report["files"]["микрофайлы.jsonl"] = {
            "всего_фактов": len(facts),
            "уникальных_GAP": len(gaps),
            "распределение_по_GAP": dict(gaps.most_common()),
            "распределение_по_уровням": dict(levels.most_common()),
            "распределение_по_органам": dict(organs.most_common()),
            "распределение_confidence": conf_ranges,
            "распределение_pathological": {str(k): v for k, v in pathological_dist.most_common()},
            "чужих_органов_в_базе": len(foreign_organs),
            "средний_confidence": round(sum(confidences) / len(confidences), 3) if confidences else 0,
            "максимальный_confidence": max(confidences) if confidences else 0,
            "минимальный_confidence": min(confidences) if confidences else 0,
            
            "качество_фактов": {
                "средняя_длина_цитаты": avg_quote_len,
                "средняя_длина_субъекта": avg_subject_len,
                "полных_фактов": complete_facts,
                "неполных_фактов": incomplete_facts,
                "уникальных_ID": unique_ids,
                "дублей_ID": duplicate_ids,
                "процент_полноты": round((complete_facts / len(facts) * 100), 1) if facts else 0
            }
        }
    else:
        report["files"]["микрофайлы.jsonl"] = {"всего_фактов": 0}
    
    # 2. Staging (другие органы)
    if staging_path.exists():
        lines = sum(1 for _ in open(staging_path, 'r', encoding='utf-8'))
        report["files"]["смежные_органы_накопитель.jsonl"] = {"всего_фактов": lines}
    else:
        report["files"]["смежные_органы_накопитель.jsonl"] = {"всего_фактов": 0}
    
    # 3. Карантин
    if quarantine_path.exists():
        quarantines = []
        with open(quarantine_path, 'r', encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    quarantines.append(json.loads(line))
        
        reasons = Counter(q.get('reason', 'UNKNOWN')[:80] for q in quarantines)
        report["files"]["карантин.jsonl"] = {
            "всего_фактов": len(quarantines),
            "причины": dict(reasons.most_common())
        }
    else:
        report["files"]["карантин.jsonl"] = {"всего_фактов": 0}
    
    # 4. Связи
    if links_path.exists():
        lines = sum(1 for _ in open(links_path, 'r', encoding='utf-8'))
        report["files"]["связи.jsonl"] = {"всего_связей": lines}
    else:
        report["files"]["связи.jsonl"] = {"всего_связей": 0}
    
    # 5. Итоговая сводка
    total_facts = report["files"].get("микрофайлы.jsonl", {}).get("всего_фактов", 0)
    total_staging = report["files"].get("смежные_органы_накопитель.jsonl", {}).get("всего_фактов", 0)
    total_quarantine = report["files"].get("карантин.jsonl", {}).get("всего_фактов", 0)
    total_all = total_facts + total_staging + total_quarantine
    
    report["summary"] = {
        "всего_извлечено": total_all,
        "в_базе_печени": total_facts,
        "в_накопителе": total_staging,
        "в_карантине": total_quarantine,
        "процент_валидных": round(((total_facts + total_staging) / total_all * 100), 1) if total_all > 0 else 0,
        "процент_карантина": round((total_quarantine / total_all * 100), 1) if total_all > 0 else 0,
        "ошибок_маршрутизации": report["files"].get("микрофайлы.jsonl", {}).get("чужих_органов_в_базе", 0)
    }
    
    # Сохраняем отчёт
    report_path = LIVER_DIR / f"отчёт_прогона_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.json"
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    
    # Выводим в консоль
    quality = report["files"].get("микрофайлы.jsonl", {}).get("качество_фактов", {})
    print(f"\n{'='*50}")
    print(f"  ОТЧЁТ О ПРОГОНЕ M1")
    print(f"{'='*50}")
    print(f"  Всего извлечено: {total_all}")
    print(f"  В базе печени: {total_facts}")
    print(f"  В накопителе: {total_staging}")
    print(f"  В карантине: {total_quarantine}")
    print(f"  Процент валидных: {report['summary']['процент_валидных']}%")
    print(f"  Ошибок маршрутизации: {report['summary']['ошибок_маршрутизации']}")
    print(f"  Полнота фактов: {quality.get('процент_полноты', 0)}%")
    print(f"  Дублей ID: {quality.get('дублей_ID', 0)}")
    print(f"  Средняя длина цитаты: {quality.get('средняя_длина_цитаты', 0)} симв")
    print(f"  Отчёт сохранён: {report_path.name}")
    print(f"{'='*50}")

if __name__ == "__main__":
    generate_report()