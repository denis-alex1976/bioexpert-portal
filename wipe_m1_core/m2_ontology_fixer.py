# m2_ontology_fixer.py (v1.2_BILINGUAL_TRIAGE)
import json
import re
from pathlib import Path

def get_stem(text):
    w = str(text).lower().strip()
    if len(w) < 4:
        return w
    # Русские окончания
    w = re.sub(r'(ами|ями|ом|ем|ах|ях|ов|ев|еи|ии|ою|ею|а|я|о|е|у|ю|ы|и|ь)$', '', w)
    # Английские окончания
    if re.search(r'[a-z]', w):
        w = re.sub(r'(ing|tion|sion|ment|ness|ed|es|ies|s)$', '', w)
    return w.strip()

def clean_modal_words(text):
    """Убирает модальные слова (двуязычная версия)"""
    modal_words = ["возможно", "вероятно", "предположительно", "может быть", "по-видимому", "likely", "probably", "perhaps"]
    result = text
    for word in modal_words:
        result = result.replace(f" {word}", "").replace(word, "")
    return result.strip()

def find_best_hub_match(entity, existing_hubs, ontology=None):
    """Двуязычное нечеткое сравнение сущности с хабами"""
    entity = clean_modal_words(entity)
    entity_stem = get_stem(entity)
    best_match = None
    max_score = 0.0
    
    for hub_name in existing_hubs:
        hub_clean = clean_modal_words(hub_name)
        hub_stem = get_stem(hub_clean)
        
        # Точное совпадение
        if entity_stem == hub_stem:
            return hub_name, 1.0
        
        # Частичное совпадение
        if entity_stem in hub_stem or hub_stem in entity_stem:
            score = 0.85
            if score > max_score:
                max_score = score
                best_match = hub_name
        
        # Совпадение первых 4 символов
        if len(entity_stem) >= 4 and len(hub_stem) >= 4:
            if entity_stem[:4] == hub_stem[:4]:
                score = 0.7
                if score > max_score:
                    max_score = score
                    best_match = hub_name
    
    # Двуязычная проверка через синонимы онтологии
    if ontology:
        entity_lower = entity.lower().strip()
        for canonical, meta in ontology.get("entities", {}).items():
            synonyms = [canonical] + meta.get("synonyms", [])
            for syn in synonyms:
                if entity_lower == syn.lower().strip():
                    return canonical, 1.0
                if entity_stem == get_stem(syn):
                    return canonical, 0.9
    
    return best_match, max_score

def triage_orphan_entity(entity, existing_hubs, ontology):
    """Триаж сирот: MERGE / CREATE_NEW_HUB / QUARANTINE"""
    
    best_match, max_score = find_best_hub_match(entity, existing_hubs, ontology)
    
    # Сценарий 1: Синоним
    if max_score >= 0.85:
        return "MERGE", best_match, f"Слияние синонима (score {max_score:.2f})"
    
    # Сценарий 2: Новое знание (проверяем и русское имя, и синонимы)
    entity_clean = clean_modal_words(entity).lower().strip()
    for canonical, meta in ontology.get("entities", {}).items():
        if entity_clean == canonical.lower():
            return "CREATE_NEW_HUB", entity, "Создание нового хаба (подтверждено онтологией)"
        for syn in meta.get("synonyms", []):
            if entity_clean == syn.lower():
                return "MERGE", canonical, f"Найден через синоним [{syn}]"
    
    # Сценарий 3: Шум
    return "QUARANTINE", None, "Изоляция: не прошло онтологический ценз"

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / "../../LIVER"
    
    ontology_path = BASE_DIR / "ontology_entities.json"
    storage_path = LIVER_DIR / "накопитель_смежные_органы.jsonl"
    hubs_path = LIVER_DIR / "пакеты_сущностей_печень.jsonl"
    
    if not all(p.exists() for p in [ontology_path, storage_path, hubs_path]):
        print("[INFO] Нет данных для триажа")
        return
    
    with open(ontology_path, "r", encoding="utf-8") as f:
        ontology = json.load(f)
    
    existing_hubs = set()
    with open(hubs_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                hub = json.loads(line)
                existing_hubs.add(hub["entity_subject"])
    
    orphans = []
    with open(storage_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    orphans.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    
    print(f"[TRIAGE] Обнаружено сирот: {len(orphans)}")
    print(f"[INFO] Существующих хабов: {len(existing_hubs)}")
    
    merged = 0
    created = 0
    quarantined = 0
    
    for orphan in orphans:
        entity = orphan.get("entity_subject", orphan.get("subject", ""))
        if not entity:
            continue
        
        action, target, reason = triage_orphan_entity(entity, existing_hubs, ontology)
        
        if action == "MERGE":
            print(f"  [MERGE] {entity} -> {target} ({reason})")
            merged += 1
        elif action == "CREATE_NEW_HUB":
            print(f"  [CREATE] {entity} ({reason})")
            created += 1
        else:
            print(f"  [QUARANTINE] {entity} ({reason})")
            quarantined += 1
    
    print(f"\n[TRIAGE RESULT]: MERGE={merged}, CREATE={created}, QUARANTINE={quarantined}")

if __name__ == "__main__":
    main()