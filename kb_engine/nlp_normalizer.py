# kb_engine/nlp_normalizer.py
import re
from typing import Dict, Set

RU_ENDINGS = (
    "иями", "ями", "ами", "ией", "иям", "иях", "ого", "ему", "ыми", "ими",
    "его", "ому", "ах", "ях", "ов", "ев", "ам", "ям", "ой", "ей", "ый", "ий",
    "ая", "яя", "ое", "ее", "ые", "ие", "ую", "юю", "ым", "им", "ом", "ем",
    "а", "я", "о", "е", "ы", "и", "у", "ю", "ь", "й",
)
EN_ENDINGS = (
    "ization", "ational", "fulness", "ousness", "iveness", "tional",
    "ingly", "edly", "ition", "ases", "ates", "izes", "tion", "ment",
    "ness", "able", "ible", "ing", "ous", "ive", "ful", "ic", "al", "ed", "es", "ly", "s",
)

SYNONYM_CANON = {
    "карбамид": "мочевина", "urea": "мочевина", "bun": "мочевина",
    "glucose": "глюкоза", "d-глюкоза": "глюкоза",
    "bilirubin": "билирубин", "albumin": "альбумин", "cholesterol": "холестерин",
    "bhb": "бета-гидроксибутират", "богб": "бета-гидроксибутират",
    "nefa": "нэжк", "нэжк": "нэжк", "ast": "аст", "alt": "алт", "ggt": "ггт",
    "calves": "телята", "calf": "телята", "cattle": "крс", "bovine": "крс",
    "swine": "свиньи", "porcine": "свиньи", "piglets": "поросята",
    "poultry": "птица", "broiler": "бройлеры", "broilers": "бройлеры",
}

CATTLE_STEMS = ("крс", "коров", "телен", "телят", "бычк", "нетел", "первотел", "молочн", "сухосто", "cattle", "bovine", "dairy", "calf", "calves", "heifer")
OTHER_SPECIES_STEMS = ("свин", "порос", "птиц", "бройлер", "кур", "несуш", "овец", "овц", "ягнят", "коз", "мрс", "лошад", "жереб", "рыб", "собак", "кош", "swine", "porcine", "pig", "poultry", "broiler", "sheep", "goat", "equine", "horse")


def norm_ru_yo(text: str) -> str:
    return str(text or "").lower().replace("ё", "е").strip()


def stem_word(word: str) -> str:
    w = re.sub(r"[^\wа-яa-z0-9-]", "", norm_ru_yo(word))
    if len(w) <= 3:
        return w
    if w in SYNONYM_CANON:
        w = SYNONYM_CANON[w]
    endings = RU_ENDINGS if re.search(r"[а-я]", w) else EN_ENDINGS
    for end in endings:
        if w.endswith(end) and len(w) - len(end) >= 3:
            return w[: -len(end)]
    return w


def stem_token_set(text: str) -> Set[str]:
    tokens = re.findall(r"[а-яa-z0-9-]{3,}", norm_ru_yo(text))
    return {stem_word(t) for t in tokens if len(stem_word(t)) >= 3}


def route_card_filename(card: Dict) -> str:
    """Точная маршрутизация карточки в слой knowledge_core/kb_*.jsonl."""
    sp = norm_ru_yo(card.get("species", ""))
    dom = norm_ru_yo(" ".join(card.get("domains", [])))
    role = norm_ru_yo(card.get("chain_role", ""))
    fact = norm_ru_yo(card.get("fact_summary", ""))
    all_txt = f"{sp} {dom} {role}"

    has_cattle = any(k in sp or k in dom for k in CATTLE_STEMS)
    has_other = any(k in sp for k in OTHER_SPECIES_STEMS)
    if has_other and not has_cattle:
        return "kb_other_species.jsonl"
    if any(k in all_txt for k in ("инфекц", "бактери", "вирус", "пцр", "ифа", "малди", "антибиотик", "мпк", "резистент", "вакцин", "amr", "pcr", "elisa")):
        return "kb_infectious_amr.jsonl"
    if any(k in all_txt for k in ("кормлен", "рацион", "питательн", "зцм", "молозив", "комбикорм", "силос", "премикс", "микроклимат", "содержан", "nutrition", "ration")):
        return "kb_nutrition_tech.jsonl"
    if has_cattle and any(k in f"{all_txt} {fact[:120]}" for k in ("патолог", "кетоз", "ацидоз", "мастит", "эндометрит", "дистроф", "лечен", "диагност", "болезн", "патогенез", "токсик")):
        return "kb_cattle_pathology.jsonl"
    return "kb_physiology_biochem.jsonl"
