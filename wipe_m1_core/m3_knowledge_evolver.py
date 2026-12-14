# m3_knowledge_evolver.py (v5.5_EVOLVING_ORACLE)
import json
import os
import re
import sys
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

def load_predicate_rules(base_dir):
    """Загружает текущие правила направления предикатов."""
    rules_path = base_dir / "predicate_direction_rules.json"
    
    if not rules_path.exists():
        default_rules = {
            "version": "1.0",
            "allowed_source_levels": {
                "organ": ["molecular", "cellular", "pathology"],
                "cellular": ["molecular", "pathology"],
                "molecular": ["molecular", "cellular"],
                "pathology": ["pathology"]
            },
            "predicate_directions": {
                "synthesizes": {"source_levels": ["organ", "cellular", "molecular"], "target_levels": ["molecular", "cellular"]},
                "substrate_for": {"source_levels": ["molecular", "cellular"], "target_levels": ["molecular", "cellular"]},
                "activates": {"source_levels": ["molecular", "cellular"], "target_levels": ["molecular", "cellular", "pathology"]},
                "inhibits": {"source_levels": ["molecular", "cellular"], "target_levels": ["molecular", "cellular"]},
                "transports": {"source_levels": ["molecular", "cellular"], "target_levels": ["molecular"]},
                "produces": {"source_levels": ["cellular", "molecular"], "target_levels": ["molecular"]},
                "part_of": {"source_levels": ["molecular", "cellular"], "target_levels": ["molecular", "cellular", "organ"]},
                "causes": {"source_levels": ["pathology", "molecular"], "target_levels": ["pathology"]}
            },
            "exceptions": []
        }
        with open(rules_path, "w", encoding="utf-8") as f:
            json.dump(default_rules, f, ensure_ascii=False, indent=2)
            f.flush()
        return default_rules
    
    with open(rules_path, "r", encoding="utf-8") as f:
        return json.load(f)

def load_rejected_edges(base_dir):
    """Загружает отклонённые рёбра из отчёта ОТК."""
    liver_dir = base_dir / ".." / ".." / "LIVER"
    liver_dir = liver_dir.resolve()
    
    otc_report_path = base_dir / "m3_otc_report.json"
    
    if otc_report_path.exists():
        with open(otc_report_path, "r", encoding="utf-8") as f:
            otc_report = json.load(f)
        
        rejected = otc_report.get("rejected", {})
        level_violations = rejected.get("level_violations", [])
        if level_violations:
            return level_violations
    
    # Fallback: сравнение всех и стерилизованных
    edges_path = liver_dir / "рёбра_графа_печени.jsonl"
    sterile_path = liver_dir / "рёбра_графа_печени_sterile.jsonl"
    
    if not edges_path.exists():
        return []
    
    all_edges = []
    with open(edges_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                all_edges.append(json.loads(line))
    
    sterile_edges = []
    if sterile_path.exists():
        with open(sterile_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    sterile_edges.append(json.loads(line))
    
    sterile_keys = set()
    for edge in sterile_edges:
        key = (
            edge.get("source", "").lower().strip(),
            edge.get("target", "").lower().strip(),
            edge.get("relationship_type", "").lower().strip()
        )
        sterile_keys.add(key)
    
    rejected = []
    seen_rejected = set()
    for edge in all_edges:
        key = (
            edge.get("source", "").lower().strip(),
            edge.get("target", "").lower().strip(),
            edge.get("relationship_type", "").lower().strip()
        )
        if key not in sterile_keys and key not in seen_rejected:
            rejected.append(edge)
            seen_rejected.add(key)
    
    return rejected

def query_deepseek(prompt):
    """Запрашивает DeepSeek API."""
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("[WARN] DEEPSEEK_API_KEY не найден.")
        return None
    
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": "Вы — эксперт по биохимии КРС. Оцените корректность связи."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1,
            max_tokens=300,
            response_format={"type": "json_object"}
        )
        return response.choices[0].message.content
    except Exception as e:
        print(f"[ERROR] Ошибка DeepSeek: {e}")
        return None

def ai_verify_exception(client, src, tgt, pred, justification):
    """ИИ-проверка: является ли связь легитимным исключением."""
    prompt = f"""
Оцените биохимическую корректность связи для КРС:

Источник: {src}
Цель: {tgt}
Предикат: {pred}
Контекст: {justification}

Является ли эта связь БИОХИМИЧЕСКИ КОРРЕКТНОЙ?
Ответьте СТРОГО в формате JSON:
{{"is_legitimate_exception": true/false, "reason": "обоснование"}}
"""
    
    content = query_deepseek(prompt)
    if not content:
        return None
    
    try:
        result = json.loads(content)
        return result
    except Exception:
        return None

def update_calibration_standard(base_dir, new_exceptions):
    """Добавляет новые исключения в эталон М3."""
    calib_path = base_dir / "pipeline_calibration_standard.json"
    if not calib_path.exists():
        return 0
    
    with open(calib_path, "r", encoding="utf-8") as f:
        calib = json.load(f)
    
    edges = calib.get("M3_STAGE_INPUT", {}).get("edges", [])
    
    existing_keys = set()
    for edge in edges:
        key = (
            edge.get("source", "").lower().strip(),
            edge.get("target", "").lower().strip(),
            edge.get("relationship_type", "").lower().strip()
        )
        existing_keys.add(key)
    
    added = 0
    for exc in new_exceptions:
        src = str(exc.get("source", "")).strip()
        tgt = str(exc.get("target", "")).strip()
        pred = str(exc.get("allowed_predicate", "")).strip()
        
        key = (src.lower(), tgt.lower(), pred.lower())
        if key in existing_keys:
            continue
        
        edges.append({
            "edge_id": f"E3-EVOLVED-{added:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "justification": exc.get("justification", "ИИ-верифицированное исключение"),
            "origin": "M3_AI_EVOLVED",
            "expected_category": "V3_EXCEPTION",
            "expected_action": "ACCEPT"
        })
        existing_keys.add(key)
        added += 1
    
    if added > 0:
        calib["M3_STAGE_INPUT"]["edges"] = edges
        
        # Обновляем версию
        version_str = calib.get("meta", {}).get("standard_version", "5.6")
        try:
            version_num = float(version_str.split("_")[0].replace("v", ""))
            calib["meta"]["standard_version"] = f"v{version_num + 0.1}_M3_EVOLVED"
        except Exception:
            calib["meta"]["standard_version"] = "v5.7_M3_EVOLVED"
        
        calib["meta"]["total_edges"] = len(edges)
        
        with open(calib_path, "w", encoding="utf-8") as f:
            json.dump(calib, f, ensure_ascii=False, indent=2)
            f.flush()
    
    return added

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    load_dotenv(BASE_DIR / '.env')
    
    print("=" * 70)
    print("САМООБУЧЕНИЕ М3: ЭВОЛЮЦИЯ ПРАВИЛ И ЭТАЛОНА (v5.5)")
    print("=" * 70)
    
    rules = load_predicate_rules(BASE_DIR)
    print(f"[INFO] Правила: {len(rules.get('exceptions', []))} исключений")
    
    rejected_edges = load_rejected_edges(BASE_DIR)
    if not isinstance(rejected_edges, list):
        print("[INFO] Список отклонений пуст или невалиден в боевом режиме.")
        return
    print(f"[INFO] Отклонённых рёбер: {len(rejected_edges)}")
    
    if not rejected_edges:
        print("[INFO] Нет отклонённых рёбер.")
        return
    
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("[WARN] DEEPSEEK_API_KEY не задан.")
        return
    
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    new_exceptions = []
    confirmed_rejects = []
    
    for edge in rejected_edges:
        src = str(edge.get("source", "")).strip()
        tgt = str(edge.get("target", "")).strip()
        pred = str(edge.get("relationship_type", "")).strip()
        just = edge.get("justification", edge.get("rejection_reason", ""))
        
        # Проверка на уже существующее исключение
        already = False
        for exc in rules.get("exceptions", []):
            if (str(exc.get("source", "")).lower() == src.lower() and
                str(exc.get("target", "")).lower() == tgt.lower() and
                str(exc.get("allowed_predicate", "")).lower() == pred.lower()):
                already = True
                break
        
        if already:
            continue
        
        print(f"  ИИ-анализ: {src} --{pred}--> {tgt}...")
        result = ai_verify_exception(client, src, tgt, pred, just)
        
        if result and result.get("is_legitimate_exception"):
            clean_src = src.encode('utf-8').decode('utf-8').strip()
            clean_tgt = tgt.encode('utf-8').decode('utf-8').strip()
            clean_pred = pred.encode('utf-8').decode('utf-8').strip()
            
            new_exceptions.append({
                "source": clean_src,
                "target": clean_tgt,
                "allowed_predicate": clean_pred,
                "justification": result.get("reason", "ИИ-подтверждено"),
                "confidence": 1.0
            })
        else:
            confirmed_rejects.append({
                "edge": edge,
                "verdict": "INCORRECT",
                "confidence": 0.0
            })
    
    # Обновляем правила
    if new_exceptions:
        rules["exceptions"] = rules.get("exceptions", []) + new_exceptions
        rules["version"] = str(round(float(rules.get("version", "1.0")) + 0.1, 1))
        
        rules_path = BASE_DIR / "predicate_direction_rules.json"
        with open(rules_path, "w", encoding="utf-8") as f:
            json.dump(rules, f, ensure_ascii=False, indent=2)
            f.flush()
        
        # Обновляем эталон
        added_to_calib = update_calibration_standard(BASE_DIR, new_exceptions)
        
        print(f"\n[SUCCESS] ПЕТЛЯ ОБРАТНОЙ СВЯЗИ ЗАМКНУТА:")
        print(f"  Правила: +{len(new_exceptions)} исключений")
        print(f"  Эталон: +{added_to_calib} тест-кейсов")
    else:
        print("\n[INFO] Все аномалии подтверждены как брак. Изменений нет.")
    
    # Отчёт
    report = {
        "total_rejected_analyzed": len(rejected_edges),
        "new_exceptions_added": len(new_exceptions),
        "confirmed_rejects": len(confirmed_rejects),
        "new_exceptions": new_exceptions,
        "confirmed_rejects": confirmed_rejects
    }
    
    report_path = BASE_DIR / "m3_evolver_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.flush()
    
    print(f"[INFO] Отчёт: {report_path.name}")

if __name__ == "__main__":
    main()