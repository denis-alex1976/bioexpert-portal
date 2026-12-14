"""
knowledge_evolver_core.py — Центральный Эволюционер (LLM-аудитор)
Версия: v1.2_IMPORT_FIXED
Исправления:
- Класс переименован: FilterManager → KnowledgeEvolver
- Добавлена защита от рекурсии
- Убран вызов self.fm.save() (чтобы не вызывать save() повторно)

Принципы:
- LLM анализирует накопленные отклонения
- Генерирует правила фильтрации
- Sanity Check валидирует правила
- Двуязычный анализ (RU + EN)
"""

import json
import os
from pathlib import Path
from typing import List, Dict, Any, Optional
from openai import OpenAI
from dotenv import load_dotenv

from filter_manager import get_filter_manager
from sanity_check_unit import validate_stem_rule, validate_regex_rule
from stemmer_light import stem


EVOLUTION_THRESHOLD = 150.0


class KnowledgeEvolver:
    """LLM-аудитор для генерации правил фильтрации (двуязычный)."""

    def __init__(self):
        load_dotenv(Path(__file__).parent / '.env')
        self.fm = get_filter_manager()
        self.client = None
        
        api_key = os.getenv("DEEPSEEK_API_KEY")
        if api_key:
            self.client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    def analyze_and_evolve(self) -> Dict[str, Any]:
        """Запускает цикл эволюции."""
        stats = self.fm.get_stats()
        
        if stats["evolution_score"] < EVOLUTION_THRESHOLD:
            return {
                "status": "SKIPPED",
                "reason": f"Evolution score {stats['evolution_score']} < {EVOLUTION_THRESHOLD}",
                "stats": stats
            }
        
        if not self.client:
            return {
                "status": "ERROR",
                "reason": "DEEPSEEK_API_KEY не задан"
            }
        
        stop_words = sorted(self.fm.learned_stop_words)[:100]
        forbidden_pairs = [list(p) for p in sorted(self.fm.forbidden_pairs)[:50]]
        
        prompt = self._build_prompt(stop_words, forbidden_pairs)
        
        try:
            response = self.client.chat.completions.create(
                model="deepseek-chat",
                messages=[
                    {"role": "system", "content": "Ты — эксперт по фильтрации данных ветеринарной биохимии КРС. Работаешь с русским и английским языками."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.0,
                max_tokens=2048,
                response_format={"type": "json_object"}
            )
            
            content = response.choices[0].message.content.strip()
            if content.startswith("```json"):
                content = content[7:]
            if content.endswith("```"):
                content = content[:-3]
            
            rules = json.loads(content)
            
        except Exception as e:
            return {"status": "ERROR", "reason": str(e)}
        
        accepted = []
        rejected = []
        
        for rule in rules.get("stop_word_rules", []):
            stem_word = stem(rule.get("pattern", ""))
            validation = validate_stem_rule(stem_word)
            if validation["valid"]:
                self.fm.log_rejection("EVOLVER", stem_word, "stop_word")
                accepted.append({"rule": stem_word, "type": "stem"})
            else:
                rejected.append({"rule": stem_word, "reason": validation["details"]})
        
        for rule in rules.get("regex_rules", []):
            pattern = rule.get("pattern", "")
            validation = validate_regex_rule(pattern)
            if validation["valid"]:
                self.fm.log_rejection("EVOLVER", pattern, "stop_word")
                accepted.append({"rule": pattern, "type": "regex"})
            else:
                rejected.append({"rule": pattern, "reason": validation["details"]})
        
        # НЕ вызываем self.fm.save() — save() вызовется снаружи (в filter_manager.py)
        
        return {
            "status": "EVOLVED",
            "accepted_rules": accepted,
            "rejected_rules": rejected,
            "stats": self.fm.get_stats()
        }
    
    def _build_prompt(self, stop_words: List[str], forbidden_pairs: List[List[str]]) -> str:
        """Формирует двуязычный промпт для LLM."""
        return f"""
Проанализируй накопленные отклонения и выведи правила фильтрации.
Работай с ОБОИМИ языками: русским и английским.

СТОП-СЛОВА ({len(stop_words)}):
{json.dumps(stop_words[:50], ensure_ascii=False, indent=2)}

ЗАПРЕЩЁННЫЕ ПАРЫ ({len(forbidden_pairs)}):
{json.dumps(forbidden_pairs[:25], ensure_ascii=False, indent=2)}

ЗАДАЧА:
Найди общие паттерны и корни слов (русские И английские), которые объединяют эти отклонения.
Для каждого корня укажи язык (RU или EN).
Выведи 5-10 стем-правил и 2-3 regex-правила.

ОТВЕТЬ СТРОГО В JSON:
{{
  "stop_word_rules": [
    {{"pattern": "комбикорм", "language": "RU"}},
    {{"pattern": "aort", "language": "EN"}}
  ],
  "regex_rules": [
    {{"pattern": "\\\\d+\\\\s*кг"}}
  ]
}}

ПРАВИЛА:
1. Корень должен быть не короче 4 символов
2. Не используй общеупотребительные слова
3. Только ветеринарная биохимия КРС
4. Анализируй оба языка
"""


def main():
    """Запуск эволюционера."""
    print("=" * 70)
    print("[LAUNCH] KNOWLEDGE EVOLVER CORE v1.2 (IMPORT FIXED)")
    print("=" * 70)
    
    evolver = KnowledgeEvolver()
    result = evolver.analyze_and_evolve()
    
    print(f"\n[STATUS] {result.get('status')}")
    
    if result.get("status") == "EVOLVED":
        print(f"  Принято правил: {len(result.get('accepted_rules', []))}")
        for r in result.get("accepted_rules", []):
            print(f"    ✅ {r['rule']} ({r['type']})")
        print(f"  Отклонено правил: {len(result.get('rejected_rules', []))}")
        for r in result.get("rejected_rules", []):
            print(f"    ❌ {r['rule']} — {r['reason']}")
    elif result.get("status") == "SKIPPED":
        print(f"  Причина: {result.get('reason')}")
    elif result.get("status") == "ERROR":
        print(f"  Ошибка: {result.get('reason')}")
    
    print("=" * 70)


if __name__ == "__main__":
    main()