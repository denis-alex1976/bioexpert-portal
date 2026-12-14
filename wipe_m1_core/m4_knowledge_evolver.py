# m4_knowledge_evolver.py (v5.4_SELF_LEARNING)
import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

def load_weight_rules(base_dir):
    """Загружает правила весов М4."""
    rules_path = base_dir / "m4_weight_rules.json"
    
    if not rules_path.exists():
        default_rules = {
            "version": "1.0",
            "min_weight_threshold": 0.3,
            "predicate_weights": {
                "synthesizes": 0.95,
                "produces": 0.85,
                "activates": 0.80,
                "inhibits": 0.80,
                "transports": 0.75,
                "substrate_for": 0.70,
                "causes": 0.65,
                "part_of": 0.50
            },
            "origin_modifiers": {
                "M1_EXTRACTED": 1.0,
                "M3_DETERMINISTIC_COMPLEX": 0.9,
                "M3_DETERMINISTIC_INVERTED": 0.85,
                "M3_LLM_EVIDENCE_PROVED": 0.80,
                "M3_AI_REFINED": 0.75,
                "M3_AI_RESTORED": 0.70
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
    """Загружает отклонённые рёбра из аудита М4."""
    audit_path = base_dir / "аудит_m4.json"
    if not audit_path.exists():
        return []
    
    with open(audit_path, "r", encoding="utf-8") as f:
        audit = json.load(f)
    
    rejected = []
    for edge in audit.get("rejected_low_weight_details", []):
        rejected.append(edge)
    
    return rejected

def query_deepseek(prompt):
    """Запрашивает DeepSeek API для верификации важности ребра."""
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("[WARN] DEEPSEEK_API_KEY не найден.")
        return None
    
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {
                    "role": "system",
                    "content": "Вы — эксперт по биохимии КРС. Оцените важность метаболической связи."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.1,
            max_tokens=200
        )
        return response.choices[0].message.content
    except Exception as e:
        print(f"[ERROR] Ошибка DeepSeek: {e}")
        return None

def parse_ai_response(response):
    """Парсит вердикт и уверенность."""
    if not response:
        return None, 0.0
    
    import re
    response_lower = response.lower()
    
    confidence = 0.0
    match = re.search(r'(\d+(?:\.\d+)?)\s*%', response)
    if match:
        confidence = float(match.group(1)) / 100.0
    
    verdict = None
    if "важн" in response_lower or "important" in response_lower or "значим" in response_lower or "коррект" in response_lower or "correct" in response_lower:
        verdict = "IMPORTANT"
    elif "слаб" in response_lower or "weak" in response_lower or "незначим" in response_lower or "ошибоч" in response_lower:
        verdict = "WEAK"
    
    return verdict, confidence

def evolve_rules(rules, rejected_edges):
    """Анализирует отклонённые рёбра через ИИ."""
    new_exceptions = []
    confirmed_rejects = []
    
    for edge in rejected_edges:
        src = str(edge.get("source", "")).strip()
        tgt = str(edge.get("target", "")).strip()
        pred = str(edge.get("relationship_type", "")).strip()
        weight = edge.get("weight", 0)
        
        already_exception = False
        for exc in rules.get("exceptions", []):
            if (str(exc.get("source", "")).lower() == src.lower() and
                str(exc.get("target", "")).lower() == tgt.lower() and
                str(exc.get("allowed_predicate", "")).lower() == pred.lower()):
                already_exception = True
                break
        
        if already_exception:
            continue
        
        prompt = f"""
Оцените БИОХИМИЧЕСКУЮ КОРРЕКТНОСТЬ метаболической связи для КРС:

Источник: {src}
Цель: {tgt}
Предикат: {pred}
Рассчитанный вес: {weight} (ниже порога 0.3)

Проверьте СТРОГО:
1. Соответствие системных уровней (орган/клетка/молекула)
2. Направление вектора (кто на кого действует)
3. Изомерную специфичность (D-форма ≠ L-форма)
4. Реальную биохимическую роль в метаболизме КРС

Является ли эта связь БИОХИМИЧЕСКИ КОРРЕКТНОЙ?
Если связь НЕКОРРЕКТНА или АБСУРДНА — вердикт WEAK.
Ответьте: ВЕРДИКТ: [IMPORTANT/WEAK], УВЕРЕННОСТЬ: [X%]
"""
        
        response = query_deepseek(prompt)
        verdict, confidence = parse_ai_response(response)
        
        if verdict == "IMPORTANT" and confidence >= 0.85:
            clean_src = src.encode('utf-8').decode('utf-8').strip()
            clean_tgt = tgt.encode('utf-8').decode('utf-8').strip()
            clean_pred = pred.encode('utf-8').decode('utf-8').strip()
            
            new_exceptions.append({
                "source": clean_src,
                "target": clean_tgt,
                "allowed_predicate": clean_pred,
                "justification": f"ИИ-верификация: IMPORTANT, confidence={confidence:.0%}",
                "confidence": confidence
            })
        else:
            confirmed_rejects.append({
                "edge": edge,
                "verdict": verdict,
                "confidence": confidence
            })
    
    if new_exceptions:
        rules["exceptions"] = rules.get("exceptions", []) + new_exceptions
        rules["version"] = str(round(float(rules.get("version", "1.0")) + 0.1, 1))
    
    return rules, new_exceptions, confirmed_rejects

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    load_dotenv(BASE_DIR / '.env')
    
    print("=" * 70)
    print("САМООБУЧЕНИЕ М4: ЭВОЛЮЦИЯ ВЕСОВЫХ ПРАВИЛ")
    print("=" * 70)
    
    rules = load_weight_rules(BASE_DIR)
    print(f"[INFO] Загружены правила: {len(rules.get('exceptions', []))} исключений")
    
    rejected_edges = load_rejected_edges(BASE_DIR)
    print(f"[INFO] Отклонённых рёбер для анализа: {len(rejected_edges)}")
    
    if not rejected_edges:
        print("[INFO] Нет отклонённых рёбер для самообучения.")
        return
    
    rules, new_exceptions, confirmed_rejects = evolve_rules(rules, rejected_edges)
    
    print(f"\n[RESULT] Добавлено исключений: {len(new_exceptions)}")
    print(f"[RESULT] Подтверждено отклонений: {len(confirmed_rejects)}")
    
    if new_exceptions:
        print("\n[НОВЫЕ ИСКЛЮЧЕНИЯ]")
        for exc in new_exceptions:
            print(f"  {exc['source']} --{exc['allowed_predicate']}--> {exc['target']}")
    
    rules_path = BASE_DIR / "m4_weight_rules.json"
    with open(rules_path, "w", encoding="utf-8") as f:
        json.dump(rules, f, ensure_ascii=False, indent=2)
        f.flush()
    
    print(f"\n[INFO] Правила сохранены: {rules_path.name}")
    
    report = {
        "total_rejected_analyzed": len(rejected_edges),
        "new_exceptions_added": len(new_exceptions),
        "confirmed_rejects": len(confirmed_rejects),
        "new_exceptions": new_exceptions,
        "confirmed_rejects": confirmed_rejects
    }
    
    report_path = BASE_DIR / "m4_evolver_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.flush()
    
    print(f"[INFO] Отчёт самообучения сохранён: {report_path.name}")

if __name__ == "__main__":
    main()