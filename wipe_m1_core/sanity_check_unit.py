# sanity_check_unit.py (v2.0_BILINGUAL)
"""
Тестовый полигон для валидации ИИ-правил перед внедрением.
Двуязычный эталон: 10 RU + 10 EN легитимных, 10 RU + 10 EN мусорных.

Правило принимается ТОЛЬКО если:
- НЕ срабатывает ни на одной легитимной строке
- Срабатывает хотя бы на одной мусорной строке
"""

import re
from typing import Callable, List, Dict, Any


# ========== ЭТАЛОННЫЕ СТРОКИ (РУССКИЕ) ==========

LEGITIMATE_HEPATIC_RU = [
    "Печень синтезирует глюкозу в процессе глюконеогенеза",
    "Аммиак превращается в мочевину в орнитиновом цикле",
    "Гемоглобин расщепляется с образованием билирубина",
    "Гепатоциты метаболизируют жирные кислоты",
    "Цитохром P450 детоксицирует ксенобиотики",
    "Гликоген депонируется в печени",
    "Альбумин синтезируется в печени",
    "Желчные кислоты синтезируются из холестерина",
    "Ферменты цикла мочевины локализованы в гепатоцитах",
    "Кетоновые тела образуются в печени при кетозе",
]

MUSOR_STRINGS_RU = [
    "Комбикорм для свиней содержит 15% протеина",
    "Аорта и легочная артерия выходят из сердца",
    "Сено люцерны содержит 18% клетчатки",
    "Вымя коровы продуцирует молоко",
    "Рубец жвачных содержит микроорганизмы",
    "Поросенок 8 кг потребляет 0,5 кг комбикорма",
    "Свиноматка лактирует 21 день",
    "Силос кукурузный имеет влажность 70%",
    "Бык 1 год имеет прирост 800 г/сутки",
    "Премикс для телят содержит витамины и минералы",
]

# ========== ЭТАЛОННЫЕ СТРОКИ (АНГЛИЙСКИЕ) ==========

LEGITIMATE_HEPATIC_EN = [
    "The liver synthesizes glucose during gluconeogenesis",
    "Ammonia is converted to urea in the ornithine cycle",
    "Hemoglobin is broken down to form bilirubin",
    "Hepatocytes metabolize fatty acids",
    "Cytochrome P450 detoxifies xenobiotics",
    "Glycogen is stored in the liver",
    "Albumin is synthesized in the liver",
    "Bile acids are synthesized from cholesterol",
    "Urea cycle enzymes are localized in hepatocytes",
    "Ketone bodies are produced in the liver during ketosis",
]

MUSOR_STRINGS_EN = [
    "The aorta and pulmonary artery exit from the heart",
    "The rumen of ruminants contains microorganisms",
    "Alfalfa hay contains 18% fiber",
    "The udder of the cow produces milk",
    "A piglet of 8 kg consumes 0.5 kg of feed",
    "A sow lactates for 21 days",
    "Corn silage has a moisture content of 70%",
    "A bull of 1 year has a gain of 800 g/day",
    "Premix for calves contains vitamins and minerals",
    "The ventricle pumps blood through the aorta",
]


# ========== ВАЛИДАЦИЯ ==========

def validate_rule(rule: Callable[[str], bool]) -> Dict[str, Any]:
    """
    Проверяет правило на ВСЕХ эталонных строках (RU + EN).
    
    rule: функция, принимающая строку, возвращающая True (отклонить) / False (пропустить)
    """
    false_positives = []
    false_negatives = []
    
    # Русские легитимные
    for line in LEGITIMATE_HEPATIC_RU:
        if rule(line):
            false_positives.append(f"RU: {line}")
    
    # Английские легитимные
    for line in LEGITIMATE_HEPATIC_EN:
        if rule(line):
            false_positives.append(f"EN: {line}")
    
    # Русские мусорные
    all_musor = MUSOR_STRINGS_RU + MUSOR_STRINGS_EN
    for line in all_musor:
        if not rule(line):
            false_negatives.append(line)
    
    total_legit = len(LEGITIMATE_HEPATIC_RU) + len(LEGITIMATE_HEPATIC_EN)
    total_musor = len(all_musor)
    
    valid = len(false_positives) == 0 and len(false_negatives) < total_musor
    
    return {
        "valid": valid,
        "false_positive_on_legitimate": false_positives,
        "false_negative_on_musor": false_negatives,
        "details": f"FP={len(false_positives)}/{total_legit}, FN={len(false_negatives)}/{total_musor}"
    }


def validate_regex_rule(pattern: str) -> Dict[str, Any]:
    """Проверяет regex-правило на эталонных строках (RU + EN)."""
    regex = re.compile(pattern, re.IGNORECASE)
    return validate_rule(lambda text: bool(regex.search(text)))


def validate_stem_rule(stem_word: str) -> Dict[str, Any]:
    """Проверяет стем-правило на эталонных строках (RU + EN)."""
    from stemmer_light import stem, stem_phrase_set
    
    def rule(text: str) -> bool:
        stems = stem_phrase_set(text)
        return stem_word in stems
    
    return validate_rule(rule)


if __name__ == "__main__":
    print("=== SANITY CHECK UNIT v2.0 (BILINGUAL) ===\n")
    
    # Тест 1: Хорошее русское правило
    print("Тест 1: 'комбикорм' — мусор (RU)")
    result = validate_stem_rule("комбикорм")
    print(f"  Валидно: {result['valid']} | {result['details']}")
    print()
    
    # Тест 2: Хорошее английское правило
    print("Тест 2: 'aort' — мусор (EN)")
    result = validate_stem_rule("aort")
    print(f"  Валидно: {result['valid']} | {result['details']}")
    print()
    
    # Тест 3: Плохое правило (глюкоз — мусор)
    print("Тест 3: 'глюкоз' — мусор (ПЛОХОЕ!)")
    result = validate_stem_rule("глюкоз")
    print(f"  Валидно: {result['valid']} | {result['details']}")
    if result["false_positive_on_legitimate"]:
        print(f"  ЛОЖНЫЕ: {result['false_positive_on_legitimate']}")
    print()
    
    # Тест 4: Regex двуязычный
    print("Тест 4: Regex 'aort|аорт|сердц|heart'")
    result = validate_regex_rule(r'aort|аорт|сердц|heart')
    print(f"  Валидно: {result['valid']} | {result['details']}")
    print()
    
    # Тест 5: Абсолютно плохое правило
    print("Тест 5: 'всё — мусор' (всегда True)")
    result = validate_rule(lambda text: True)
    print(f"  Валидно: {result['valid']} | {result['details']}")