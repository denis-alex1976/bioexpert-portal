# ontology_auto_fixer.py (v2.3_CALIBRATION_WITH_TRANSLATION)
"""
Автоматический самовосстановитель онтологии.
Читает pipeline_calibration_standard.json (CALIBRATION) или аудит (PRODUCTION).
Добавляет недостающие сущности из категорий AUTO_ADD / AUTO_ADD_EN.
Для EN-терминов использует AI-перевод (deepseek-chat) с fallback на EN-синоним.
"""

import json
import os
import re
import sys
import io
from pathlib import Path
from collections import defaultdict
from datetime import datetime, UTC
from openai import OpenAI
from dotenv import load_dotenv

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')


def clean_name(name):
    n = str(name).lower().strip()
    n = re.sub(r'[^\w\sа-яё0-9-]', ' ', n, flags=re.IGNORECASE)
    return " ".join(n.split())


def clean_modal_words(text):
    modal_words = ["возможно", "вероятно", "предположительно", "может быть", "по-видимому"]
    result = text
    for word in modal_words:
        result = result.replace(f" {word}", "").replace(word, "")
    return result.strip()


def is_english(text):
    return bool(re.search(r'[a-zA-Z]', text)) and not bool(re.search(r'[а-яё]', text))


def guess_level(entity_name):
    name_lower = entity_name.lower()

    pathology_words = ["ацидоз", "кето", "гепатит", "стеатоз", "некроз", "токсикоз", "дефицит", "анемия", "желтуха"]
    if any(w in name_lower for w in pathology_words):
        return "pathology"

    cellular_words = ["цикл", "генез", "лиз", "синтез", "путь", "метаболизм"]
    if any(w in name_lower for w in cellular_words):
        return "cellular"

    organ_words = ["печень", "почк", "мозг", "сердц", "мышц", "кишечник", "liver", "kidney"]
    if any(w in name_lower for w in organ_words):
        return "organ"

    tissue_words = ["ткань", "эпителий", "паренхима", "слизист"]
    if any(w in name_lower for w in tissue_words):
        return "tissue"

    return "molecular"


def ai_translate_entity(client, raw_name):
    """ИИ-перевод английского термина на русский и определение уровня."""
    if not client:
        return {"russian_name": raw_name, "level": "molecular"}

    prompt = f"""
    Ты — ИИ-профессор ветеринарной биохимии. Переведи английский термин на русский.
    
    Английский термин: "{raw_name}"
    
    ЗАДАНИЕ:
    1. Переведи на русский (каноническое имя в именительном падеже, ед. числе).
    2. Определи уровень из списка: [molecular, cellular, tissue, organ, pathology].
    
    Ответь СТРОГО в формате JSON:
    {{
      "russian_name": "русское имя",
      "level": "molecular"
    }}
    """
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        return json.loads(response.choices[0].message.content)
    except Exception:
        return {"russian_name": raw_name, "level": "molecular"}


def load_facts_from_standard(standard_path):
    with open(standard_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("M1_STAGE_INPUT", {}).get("facts", [])


def build_known_names(ontology):
    known_names = set()
    for canonical, meta in ontology.get("entities", {}).items():
        known_names.add(clean_name(canonical))
        synonyms = meta.get("synonyms", {})
        if isinstance(synonyms, dict):
            for lang in ["ru", "en"]:
                for syn in synonyms.get(lang, []):
                    syn_value = syn.get("value", "") if isinstance(syn, dict) else str(syn)
                    known_names.add(clean_name(syn_value))
        elif isinstance(synonyms, list):
            for syn in synonyms:
                known_names.add(clean_name(str(syn)))
    return known_names


def create_entity_entry(canonical_key, level, synonyms_ru=None, synonyms_en=None):
    now = datetime.now(UTC).isoformat()
    return {
        "_id": f"ENT-AUTOFIX-{canonical_key[:8]}",
        "_type": "entity",
        "level": level,
        "category": "auto_fixer",
        "tags": [],
        "_quality_score": 0.8,
        "_confidence": 0.8,
        "_audit": {
            "created": now,
            "last_updated": now,
            "validated": False,
            "validation_count": 0,
            "last_validation_date": None
        },
        "_learning": {
            "source": "auto_fixer",
            "learned_at": now,
            "confidence": 0.8
        },
        "canonical": {"ru": canonical_key, "en": ""},
        "aliases": {"ru": [], "en": []},
        "synonyms": {
            "ru": [{"value": s, "lang": "ru", "type": "synonym"} for s in (synonyms_ru or [])],
            "en": [{"value": s, "lang": "en", "type": "synonym"} for s in (synonyms_en or [])]
        },
        "abbreviations": {"ru": [], "en": []},
        "formula": None,
        "molecular_weight": None,
        "cas_number": None,
        "kegg_id": None,
        "pubchem_cid": None,
        "chebi_id": None,
        "_definition": {"ru": "", "en": ""},
        "_relations": {},
        "_inverse_relations": {},
        "usage_count": 0,
        "total_uses": 0,
        "last_used": None,
        "first_seen": now,
        "quarantine": False,
        "approved": True,
        "success_rate": 0.0,
        "related_entities": [],
        "deprecated": False,
        "replaced_by": None,
        "description": "",
        "examples": []
    }


def main():
    load_dotenv(Path(__file__).parent / '.env')
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = (BASE_DIR / ".." / ".." / "LIVER").resolve()

    ontology_path = BASE_DIR / "ontology_entities.json"
    standard_path = BASE_DIR / "pipeline_calibration_standard.json"

    if not ontology_path.exists():
        print("[ERROR] ontology_entities.json не найден")
        return 1

    if not standard_path.exists():
        print("[ERROR] pipeline_calibration_standard.json не найден")
        return 1

    api_key = os.getenv("DEEPSEEK_API_KEY")
    client = None
    if api_key:
        client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")

    with open(ontology_path, "r", encoding="utf-8") as f:
        ontology = json.load(f)

    facts = load_facts_from_standard(standard_path)
    print(f"[FIXER] Фактов в стандарте: {len(facts)}")

    # Собираем сущности из AUTO_ADD / AUTO_ADD_EN
    candidates = defaultdict(list)
    for fact in facts:
        expected = fact.get("expected", "")
        if expected not in ["AUTO_ADD", "AUTO_ADD_EN"]:
            continue

        subject = clean_modal_words(str(fact.get("subject", "")).strip())
        obj = clean_modal_words(str(fact.get("object", "")).strip())

        if subject:
            candidates[subject].append({"role": "subject", "fact_id": fact.get("id", "?")})
        if obj:
            candidates[obj].append({"role": "object", "fact_id": fact.get("id", "?")})

    print(f"[FIXER] Кандидатов: {len(candidates)}")

    known_names = build_known_names(ontology)

    truly_missing = {
        name: occ for name, occ in candidates.items()
        if clean_name(name) not in known_names and len(name) > 1
    }

    if not truly_missing:
        print("[INFO] Все сущности уже в онтологии.")
        return 0

    print(f"[FIXER] Недостающих сущностей: {len(truly_missing)}")

    # Backup
    backup_path = ontology_path.with_suffix(".json.bak_fixer")
    with open(ontology_path, "r", encoding="utf-8") as src:
        with open(backup_path, "w", encoding="utf-8") as dst:
            dst.write(src.read())
    print(f"[FIXER] Backup: {backup_path.name}")

    added_count = 0
    syn_added_count = 0
    api_calls = 0

    for entity_name, occurrences in truly_missing.items():
        level = guess_level(entity_name)

        if is_english(entity_name) and client:
            api_calls += 1
            print(f"  [EN] Перевод: [{entity_name}]...")
            translation = ai_translate_entity(client, entity_name)
            russian_name = translation.get("russian_name", entity_name)
            level = translation.get("level", level)
            canonical_key = clean_name(russian_name)

            if canonical_key in ontology["entities"]:
                # Добавить EN-термин как синоним к существующей сущности
                existing = ontology["entities"][canonical_key]
                existing.setdefault("synonyms", {}).setdefault("en", [])
                if not any(
                    (s.get("value", "") if isinstance(s, dict) else str(s)) == entity_name.lower()
                    for s in existing["synonyms"]["en"]
                ):
                    existing["synonyms"]["en"].append({
                        "value": entity_name.lower(),
                        "lang": "en",
                        "type": "synonym"
                    })
                    syn_added_count += 1
                    print(f"    [SYN] {entity_name} -> синоним к {canonical_key}")
            else:
                ontology["entities"][canonical_key] = create_entity_entry(
                    canonical_key, level,
                    synonyms_ru=[],
                    synonyms_en=[entity_name.lower()]
                )
                added_count += 1
                print(f"    [NEW] {entity_name} -> {canonical_key} ({level})")
        else:
            canonical_key = clean_name(entity_name)
            if canonical_key in ontology["entities"]:
                continue
            ontology["entities"][canonical_key] = create_entity_entry(
                canonical_key, level,
                synonyms_ru=[entity_name.lower()],
                synonyms_en=[]
            )
            added_count += 1
            print(f"  [RU] {canonical_key} ({level}) — {len(occurrences)} упоминаний")

    # Атомарная запись
    tmp_path = ontology_path.with_suffix(".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(ontology, f, ensure_ascii=False, indent=2)
    tmp_path.replace(ontology_path)

    print(f"\n[PASS] ontology_auto_fixer завершён:")
    print(f"  + Добавлено сущностей: {added_count}")
    print(f"  + Добавлено синонимов: {syn_added_count}")
    print(f"  API-вызовов: {api_calls}")
    print(f"  Обновлён: {ontology_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())