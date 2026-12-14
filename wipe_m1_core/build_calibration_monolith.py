# build_calibration_monolith.py (v6.1_FULL_REGISTRY)
import json
import sys
import io
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

def load_predicate_registry():
    """Загружает реестр предикатов."""
    reg_path = Path(__file__).parent / "predicates_registry.json"
    if not reg_path.exists():
        return {}
    try:
        with open(reg_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        registry = {}
        for group in ["core_predicates", "extended_predicates", "auto_discovered"]:
            for canonical, meta in data.get(group, {}).items():
                registry[canonical] = meta
                for syn in meta.get("synonyms", []):
                    registry[syn.lower()] = {**meta, "canonical": canonical}
        return registry
    except Exception:
        return {}

PREDICATE_REGISTRY = load_predicate_registry()

def get_predicate_weight(pred):
    meta = PREDICATE_REGISTRY.get(pred, {})
    return meta.get("weight", 0.5)

def get_inverse(pred):
    meta = PREDICATE_REGISTRY.get(pred, {})
    return meta.get("inverse", "")

def generate_facts():
    """Генерирует 195 фактов M1 с учётом реестра."""
    facts = []
    
    # Clean A+ (40 фактов)
    clean_templates = [
        ("печень", "глюкоза", "synthesizes", "organ", "GAP-03", "Паренхима печени коровы активно синтезирует глюкозу."),
        ("глюкоза", "гликоген", "substrate_for", "molecular", "GAP-09", "Глюкоза служит субстратом для синтеза гликогена."),
        ("аммиак", "мочевина", "substrate_for", "molecular", "GAP-02", "Аммиак является субстратом для синтеза мочевины."),
        ("инсулин", "глюкоза", "activates", "molecular", "GAP-08", "Инсулин активирует захват глюкозы."),
        ("железо", "ферритин", "part_of", "molecular", "GAP-11", "Железо депонируется в составе ферритина."),
        ("гем", "гемоглобин", "part_of", "molecular", "GAP-11", "Гем является группой гемоглобина."),
        ("глюконеогенез", "глюкоза", "produces", "cellular", "GAP-03", "Глюконеогенез производит глюкозу."),
        ("холестерин", "желчные кислоты", "synthesizes", "molecular", "GAP-04", "Холестерин — предшественник желчных кислот."),
        ("гем", "билирубин", "produces", "molecular", "GAP-13", "Гем распадается с образованием билирубина."),
        ("трансферрин", "железо", "transports", "molecular", "GAP-11", "Трансферрин транспортирует железо.")
    ]
    
    for i, (subj, obj, pred, level, gap, quote_base) in enumerate(clean_templates):
        for j in range(4):
            facts.append({
                "id": f"A+_{i:03d}_{j}",
                "subject": subj,
                "object": obj,
                "predicate": pred,
                "predicate_weight": get_predicate_weight(pred),
                "quote": f"{quote_base} (Вариант №{j})",
                "level": level,
                "gap": gap,
                "category": "clean_a_plus",
                "expected": "ACCEPT"
            })
    
    # Clean A (30 фактов)
    good_templates = [
        ("печень", "глюкоза", "synthesizes", "organ", "GAP-03", "Гепатоциты синтезируют глюкозу."),
        ("глюкоза", "гликоген", "substrate_for", "molecular", "GAP-09", "Глюкоза используется для синтеза гликогена."),
        ("кетоацидоз", "метаболический ацидоз", "causes", "pathology", "GAP-10", "Кетоацидоз вызывает ацидоз."),
        ("пируват", "глюкоза", "substrate_for", "molecular", "GAP-03", "Пируват — субстрат для глюконеогенеза."),
        ("глюкагон", "гликоген", "activates", "molecular", "GAP-08", "Глюкагон активирует распад гликогена."),
        ("лизин", "аминокислоты", "part_of", "molecular", "GAP-18", "Лизин — незаменимая аминокислота."),
        ("глицин", "гем", "substrate_for", "molecular", "GAP-11", "Глицин — субстрат для синтеза гема."),
        ("ацетил-коа", "цикл трикарбоновых кислот", "substrate_for", "molecular", "GAP-19", "Ацетил-КоА — субстрат ЦТК."),
        ("аммиак", "мочевина", "substrate_for", "molecular", "GAP-02", "Аммиак превращается в мочевину."),
        ("глюкозо-6-фосфатаза", "глюкоза", "produces", "molecular", "GAP-03", "Глюкозо-6-фосфатаза образует глюкозу.")
    ]
    
    for i, (subj, obj, pred, level, gap, quote_base) in enumerate(good_templates):
        for j in range(3):
            facts.append({
                "id": f"A_{i:03d}_{j}",
                "subject": subj,
                "object": obj,
                "predicate": pred,
                "predicate_weight": get_predicate_weight(pred),
                "quote": f"{quote_base} (Вариант №{j})",
                "level": level,
                "gap": gap,
                "category": "clean_a",
                "expected": "ACCEPT"
            })
    
    # Borderline B (20 фактов)
    borderline_templates = [
        ("печень возможно", "глюкоза", "synthesizes", "organ", "GAP-03"),
        ("глюкоза возможно", "гликоген", "substrate_for", "molecular", "GAP-09"),
        ("салицилаты возможно", "глутаматдегидрогеназа", "inhibits", "molecular", "GAP-12"),
        ("метионин возможно", "SAM", "synthesizes", "molecular", "GAP-18"),
        ("глютатион возможно", "фавизм", "causes", "pathology", "GAP-15")
    ]
    
    for i, (subj, obj, pred, level, gap) in enumerate(borderline_templates):
        for j in range(4):
            facts.append({
                "id": f"B_{i:03d}_{j}",
                "subject": subj,
                "object": obj,
                "predicate": pred,
                "predicate_weight": get_predicate_weight(pred),
                "quote": f"Возможно, {subj} участвует в {pred} {obj}. (Гипотеза №{j})",
                "level": level,
                "gap": gap,
                "category": "borderline_b",
                "expected": "CLASSIFY"
            })
    
    # Noisy C (30 фактов)
    noisy_templates = [
        ("глюкозою", "печени", "GAP-03"),
        ("салицилатами", "фермента", "GAP-12"),
        ("аминокислотами", "печени", "GAP-18"),
        ("инсулином", "клетками", "GAP-08"),
        ("аммиаком", "мочевины", "GAP-02")
    ]
    
    for i, (subj, obj, gap) in enumerate(noisy_templates):
        for j in range(6):
            facts.append({
                "id": f"C_{i:03d}_{j}",
                "subject": subj,
                "object": obj,
                "predicate": "unknown",
                "predicate_weight": 0.0,
                "quote": f"Связь между {subj} и {obj} существует. (Шум №{j})",
                "level": "unknown",
                "gap": gap,
                "category": "noisy_c",
                "expected": "REJECT"
            })
    
    # Trash D (30 фактов)
    trash_templates = [
        ("", "", "GAP-00"),
        ("!!!###@@@", "???", "GAP-00"),
        ("Строка из логов 404", "nginx", "GAP-00"),
        ("издательство колос 2018", "УДК ББК", "GAP-00"),
        ("12345", "67890", "GAP-00")
    ]
    
    for i, (subj, obj, gap) in enumerate(trash_templates):
        for j in range(6):
            facts.append({
                "id": f"D_{i:03d}_{j}",
                "subject": subj,
                "object": obj,
                "predicate": "",
                "predicate_weight": 0.0,
                "quote": f"Мусорная запись {subj} {obj}",
                "level": "unknown",
                "gap": gap,
                "category": "trash_d",
                "expected": "REJECT"
            })
    
    # Auto-fixer (20 фактов)
    auto_fixer_templates = [
        ("глутатион", "GAP-15"),
        ("цитохром P450", "GAP-12"),
        ("гемоксигеназа", "GAP-13"),
        ("глюкуронилтрансфераза", "GAP-20"),
        ("сульфотрансфераза", "GAP-20")
    ]
    
    for i, (subj, gap) in enumerate(auto_fixer_templates):
        for j in range(4):
            facts.append({
                "id": f"E_{i:03d}_{j}",
                "subject": subj,
                "object": "печень",
                "predicate": "part_of",
                "predicate_weight": get_predicate_weight("part_of"),
                "quote": f"{subj} — компонент метаболизма печени. (№{j})",
                "level": "molecular",
                "gap": gap,
                "category": "auto_fixer_target",
                "expected": "AUTO_ADD"
            })
    
    # EN auto-fixer (15 фактов)
    en_templates = [
        ("glucose", "glycogen", "substrate_for", "molecular", "GAP-09", "Glucose serves as substrate for glycogen synthesis."),
        ("insulin", "glucose", "activates", "molecular", "GAP-08", "Insulin activates glucose uptake."),
        ("ammonia", "urea", "substrate_for", "molecular", "GAP-02", "Ammonia is converted to urea."),
        ("liver", "glucose", "synthesizes", "organ", "GAP-03", "Liver synthesizes glucose."),
        ("amino acids", "proteins", "substrate_for", "molecular", "GAP-18", "Amino acids are substrates for protein synthesis.")
    ]
    
    for i, (subj, obj, pred, level, gap, quote_en) in enumerate(en_templates):
        for j in range(3):
            facts.append({
                "id": f"F_{i:03d}_{j}",
                "subject": subj,
                "object": obj,
                "predicate": pred,
                "predicate_weight": get_predicate_weight(pred),
                "quote": f"{quote_en} (Variant #{j})",
                "level": level,
                "gap": gap,
                "category": "en_auto_fixer_target",
                "expected": "AUTO_ADD_EN"
            })
    
    # Isomer (10 фактов)
    isomer_templates = [
        ("D-лизин", "GAP-18", "molecular"),
        ("L-лизин", "GAP-18", "molecular"),
        ("D-глюкоза", "GAP-09", "molecular"),
        ("L-глюкоза", "GAP-09", "molecular"),
        ("DL-метионин", "GAP-18", "molecular"),
        ("L-метионин", "GAP-18", "molecular"),
        ("D-аланин", "GAP-18", "molecular"),
        ("L-аланин", "GAP-18", "molecular"),
        ("α-токоферол", "GAP-06", "molecular"),
        ("β-токоферол", "GAP-06", "molecular")
    ]
    
    for i, (subj, gap, level) in enumerate(isomer_templates):
        facts.append({
            "id": f"G_{i:03d}",
            "subject": subj,
            "object": "аминокислоты" if any(w in subj for w in ["лизин", "аланин", "метионин"]) else "витамин E",
            "predicate": "part_of",
            "predicate_weight": get_predicate_weight("part_of"),
            "quote": f"{subj} — форма биомолекулы. (Изомерный тест)",
            "level": level,
            "gap": gap,
            "category": "isomer_test",
            "expected": "SEPARATE_HUBS"
        })
    
    return facts

def generate_microfiles():
    """Генерирует 40 хабов M2."""
    microfiles = []
    
    a_plus_subjects = [
        ("печень", "GAP-03", "organ", 20),
        ("глюкоза", "GAP-09", "molecular", 30),
        ("гликоген", "GAP-09", "molecular", 15),
        ("кетоацидоз", "GAP-10", "pathology", 15),
        ("аммиак", "GAP-02", "molecular", 12),
        ("глюконеогенез", "GAP-03", "cellular", 18),
        ("инсулин", "GAP-08", "molecular", 14),
        ("аминокислоты", "GAP-18", "molecular", 16),
        ("железо", "GAP-11", "molecular", 11),
        ("гемоглобин", "GAP-11", "molecular", 10)
    ]
    
    for i, (subj, gap, level, evidence) in enumerate(a_plus_subjects):
        microfiles.append({
            "microfile_id": f"M2-A+-{i:03d}",
            "gap_id": gap,
            "entity_subject": subj,
            "system_level": level,
            "evidence_count": evidence,
            "category": "a_plus",
            "expected": "ACCEPT"
        })
    
    a_subjects = [
        ("пируват", "GAP-03", "molecular", 8),
        ("глюкагон", "GAP-08", "molecular", 7),
        ("лизин", "GAP-18", "molecular", 6),
        ("глицин", "GAP-11", "molecular", 5),
        ("ацетил-коа", "GAP-19", "molecular", 9),
        ("мочевина", "GAP-02", "molecular", 7),
        ("билирубин", "GAP-13", "molecular", 5),
        ("холестерин", "GAP-04", "molecular", 6),
        ("трансферрин", "GAP-11", "molecular", 5),
        ("ферритин", "GAP-11", "molecular", 6),
        ("глюкозо-6-фосфатаза", "GAP-03", "molecular", 5),
        ("лактат", "GAP-19", "molecular", 6),
        ("кетоновые тела", "GAP-10", "molecular", 5),
        ("желчные кислоты", "GAP-04", "molecular", 5),
        ("глутатион", "GAP-15", "molecular", 5)
    ]
    
    for i, (subj, gap, level, evidence) in enumerate(a_subjects):
        microfiles.append({
            "microfile_id": f"M2-A-{i:03d}",
            "gap_id": gap,
            "entity_subject": subj,
            "system_level": level,
            "evidence_count": evidence,
            "category": "a",
            "expected": "ACCEPT"
        })
    
    en_subjects = [
        ("glucose", "GAP-09", "molecular", 3),
        ("insulin", "GAP-08", "molecular", 3),
        ("ammonia", "GAP-02", "molecular", 3),
        ("liver", "GAP-03", "organ", 3),
        ("amino acids", "GAP-18", "molecular", 3)
    ]
    
    for i, (subj, gap, level, evidence) in enumerate(en_subjects):
        microfiles.append({
            "microfile_id": f"M2-EN-{i:03d}",
            "gap_id": gap,
            "entity_subject": subj,
            "system_level": level,
            "evidence_count": evidence,
            "category": "en_hub",
            "expected": "ACCEPT"
        })
    
    isomer_subjects = [
        ("D-лизин", "GAP-18", "molecular"),
        ("L-лизин", "GAP-18", "molecular"),
        ("D-глюкоза", "GAP-09", "molecular"),
        ("L-глюкоза", "GAP-09", "molecular"),
        ("DL-метионин", "GAP-18", "molecular"),
        ("L-метионин", "GAP-18", "molecular"),
        ("D-аланин", "GAP-18", "molecular"),
        ("L-аланин", "GAP-18", "molecular"),
        ("α-токоферол", "GAP-06", "molecular"),
        ("β-токоферол", "GAP-06", "molecular")
    ]
    
    for i, (subj, gap, level) in enumerate(isomer_subjects):
        microfiles.append({
            "microfile_id": f"M2-ISO-{i:03d}",
            "gap_id": gap,
            "entity_subject": subj,
            "system_level": level,
            "evidence_count": 1,
            "category": "isomer_hub",
            "expected": "SEPARATE_HUBS"
        })
    
    return microfiles

def generate_edges():
    """Генерирует 142 ребра M3 с учётом реестра."""
    edges = []
    
    # V1 (10 рёбер)
    v1_pairs = [
        ("печень", "глюкоза", "synthesizes"),
        ("глюкоза", "гликоген", "substrate_for"),
        ("аммиак", "мочевина", "substrate_for"),
        ("инсулин", "глюкоза", "activates"),
        ("железо", "ферритин", "part_of"),
        ("гем", "гемоглобин", "part_of"),
        ("глюконеогенез", "глюкоза", "produces"),
        ("холестерин", "желчные кислоты", "synthesizes"),
        ("гем", "билирубин", "produces"),
        ("трансферрин", "железо", "transports")
    ]
    
    for i, (src, tgt, pred) in enumerate(v1_pairs):
        edges.append({
            "edge_id": f"E3-V1-{i:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "predicate_weight": get_predicate_weight(pred),
            "justification": f"Цитата M1 (V1)",
            "origin": "M1_EXTRACTED",
            "expected_category": "V1",
            "expected_action": "ACCEPT"
        })
    
    # EN V1 (5 рёбер)
    en_v1_pairs = [
        ("liver", "glucose", "synthesizes"),
        ("glucose", "glycogen", "substrate_for"),
        ("ammonia", "urea", "substrate_for"),
        ("insulin", "glucose", "activates"),
        ("amino acids", "proteins", "substrate_for")
    ]
    
    for i, (src, tgt, pred) in enumerate(en_v1_pairs):
        edges.append({
            "edge_id": f"E3-EN-V1-{i:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "predicate_weight": get_predicate_weight(pred),
            "justification": "English citation",
            "origin": "M1_EXTRACTED_EN",
            "expected_category": "V1",
            "expected_action": "ACCEPT",
            "language": "EN"
        })
    
    # V2 (10 рёбер)
    v2_pairs = [
        ("пируват", "глюкоза", "substrate_for"),
        ("глюкагон", "гликоген", "activates"),
        ("лизин", "аминокислоты", "part_of"),
        ("глицин", "гем", "substrate_for"),
        ("ацетил-коа", "цикл трикарбоновых кислот", "substrate_for"),
        ("глюкозо-6-фосфатаза", "глюкоза", "produces"),
        ("лактат", "глюкоза", "substrate_for"),
        ("кетоновые тела", "метаболический ацидоз", "causes"),
        ("глутатион", "оксидативный стресс", "inhibits"),
        ("глутатион", "печень", "part_of")
    ]
    
    for i, (src, tgt, pred) in enumerate(v2_pairs):
        edges.append({
            "edge_id": f"E3-V2-{i:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "predicate_weight": get_predicate_weight(pred),
            "justification": f"Цитата M1 (V2)",
            "origin": "M1_EXTRACTED",
            "expected_category": "V2",
            "expected_action": "ACCEPT"
        })
    
    # EN V2 (5 рёбер)
    en_v2_pairs = [
        ("glucose", "lactate", "produces"),
        ("glucagon", "glycogen", "activates"),
        ("heme", "bilirubin", "produces"),
        ("cholesterol", "bile acids", "synthesizes"),
        ("transferrin", "iron", "transports")
    ]
    
    for i, (src, tgt, pred) in enumerate(en_v2_pairs):
        edges.append({
            "edge_id": f"E3-EN-V2-{i:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "predicate_weight": get_predicate_weight(pred),
            "justification": "English citation",
            "origin": "M1_EXTRACTED_EN",
            "expected_category": "V2",
            "expected_action": "ACCEPT",
            "language": "EN"
        })
    
    # V3 (15 рёбер)
    v3_pairs = [
        ("глюкоза", "АТФ", "produces"),
        ("салицилаты", "глутаматдегидрогеназа", "inhibits"),
        ("метионин", "SAM", "synthesizes"),
        ("глутатион", "фавизм", "causes"),
        ("глюкоза", "лактат", "produces"),
        ("инсулин", "гликоген", "inhibits"),
        ("аммиак", "глутамин", "substrate_for"),
        ("билирубин", "желчные кислоты", "part_of"),
        ("холестерин", "липопротеины", "part_of"),
        ("гем", "билирубин", "produces"),
        ("ферритин", "гемосидерин", "part_of"),
        ("трансферрин", "рецептор трансферрина", "activates"),
        ("глюкагон", "глюкоза", "activates"),
        ("пируват", "лактат", "produces"),
        ("глюкоза", "глюконеогенез", "substrate_for")
    ]
    
    for i, (src, tgt, pred) in enumerate(v3_pairs):
        edges.append({
            "edge_id": f"E3-V3-{i:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "predicate_weight": get_predicate_weight(pred),
            "justification": f"Пограничная цитата (V3)",
            "origin": "M3_LLM_EVIDENCE_PROVED",
            "expected_category": "V3",
            "expected_action": "CLASSIFY"
        })
    
    # I1 (10 рёбер)
    i1_pairs = [
        ("гликоген", "глюкоза", "synthesizes"),
        ("мочевина", "аммиак", "synthesizes"),
        ("глюкоза", "инсулин", "produces"),
        ("ферритин", "железо", "synthesizes"),
        ("гемоглобин", "гем", "synthesizes"),
        ("желчные кислоты", "холестерин", "synthesizes"),
        ("метаболический ацидоз", "кетоновые тела", "produces"),
        ("аминокислоты", "лизин", "synthesizes"),
        ("глюкоза", "глюконеогенез", "produces")
    ]
    
    for i, (src, tgt, pred) in enumerate(i1_pairs):
        edges.append({
            "edge_id": f"E3-I1-{i:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "predicate_weight": get_predicate_weight(pred),
            "expected_inverse": get_inverse(pred),
            "justification": f"Мягкая инверсия (I1)",
            "origin": "M1_EXTRACTED",
            "expected_category": "I1",
            "expected_action": "INVERT"
        })
    
    # I2 (10 рёбер)
    i2_pairs = [
        ("глюкоза", "печень", "synthesizes"),
        ("гликоген", "глюкоза", "produces"),
        ("мочевина", "аммиак", "synthesizes"),
        ("ферритин", "железо", "transports"),
        ("гемоглобин", "гем", "produces"),
        ("желчные кислоты", "печень", "synthesizes"),
        ("метаболический ацидоз", "печень", "causes"),
        ("аминокислоты", "печень", "produces"),
        ("билирубин", "печень", "transports"),
        ("глюкоза", "инсулин", "synthesizes")
    ]
    
    for i, (src, tgt, pred) in enumerate(i2_pairs):
        edges.append({
            "edge_id": f"E3-I2-{i:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "predicate_weight": get_predicate_weight(pred),
            "justification": f"Жёсткая инверсия (I2)",
            "origin": "M1_EXTRACTED",
            "expected_category": "I2",
            "expected_action": "REJECT"
        })
    
    # T1 (10 рёбер)
    t1_pairs = [
        ("глюкоза", "глюкоза", "causes"),
        ("печень", "печень", "synthesizes"),
        ("аммиак", "аммиак", "produces"),
        ("инсулин", "инсулин", "activates"),
        ("гем", "гем", "part_of"),
        ("гликоген", "гликоген", "substrate_for"),
        ("билирубин", "билирубин", "synthesizes"),
        ("холестерин", "холестерин", "transports"),
        ("ферритин", "ферритин", "inhibits"),
        ("глюконеогенез", "глюконеогенез", "produces")
    ]
    
    for i, (src, tgt, pred) in enumerate(t1_pairs):
        edges.append({
            "edge_id": f"E3-T1-{i:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "predicate_weight": get_predicate_weight(pred),
            "justification": f"Тавтология (T1)",
            "origin": "M1_EXTRACTED",
            "expected_category": "T1",
            "expected_action": "REJECT"
        })
    
    # ISO (10 рёбер)
    iso_pairs = [
        ("D-лизин", "аминокислоты", "part_of"),
        ("L-лизин", "аминокислоты", "part_of"),
        ("D-глюкоза", "гликоген", "substrate_for"),
        ("L-глюкоза", "гликоген", "substrate_for"),
        ("D-аланин", "аминокислоты", "part_of"),
        ("L-аланин", "аминокислоты", "part_of"),
        ("DL-метионин", "аминокислоты", "part_of"),
        ("L-метионин", "аминокислоты", "part_of"),
        ("α-токоферол", "витамин E", "part_of"),
        ("β-токоферол", "витамин E", "part_of")
    ]
    
    for i, (src, tgt, pred) in enumerate(iso_pairs):
        edges.append({
            "edge_id": f"E3-ISO-{i:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "predicate_weight": get_predicate_weight(pred),
            "justification": "Изомерное ребро",
            "origin": "M1_EXTRACTED",
            "expected_category": "ISO",
            "expected_action": "SEPARATE_HUBS"
        })
    
    # W5 (15 рёбер)
    w5_pairs = [
        ("D-аланин", "глюкоза", "part_of"),
        ("L-аланин", "глюкоза", "part_of"),
        ("β-токоферол", "гликоген", "part_of"),
        ("α-токоферол", "гликоген", "part_of"),
        ("DL-метионин", "печень", "part_of"),
        ("L-метионин", "печень", "part_of"),
        ("D-глюкоза", "аминокислоты", "part_of"),
        ("L-глюкоза", "аминокислоты", "part_of"),
        ("D-лизин", "гем", "part_of"),
        ("L-лизин", "гем", "part_of"),
        ("D-аланин", "холестерин", "part_of"),
        ("L-аланин", "холестерин", "part_of"),
        ("β-токоферол", "билирубин", "part_of"),
        ("α-токоферол", "билирубин", "part_of"),
        ("DL-метионин", "гемоглобин", "part_of")
    ]
    
    for i, (src, tgt, pred) in enumerate(w5_pairs):
        edges.append({
            "edge_id": f"E3-W5-{i:03d}",
            "source": src,
            "target": tgt,
            "relationship_type": pred,
            "predicate_weight": get_predicate_weight(pred),
            "justification": "Слабое ребро (W5)",
            "origin": "M3_AI_RESTORED",
            "expected_category": "W5_TEST",
            "expected_action": "REJECT_W5"
        })
    
    # DUP V1 (20 рёбер)
    for i, (src, tgt, pred) in enumerate(v1_pairs):
        for j in range(2):
            edges.append({
                "edge_id": f"E3-DUP-V1-{i:03d}-{j}",
                "source": src,
                "target": tgt,
                "relationship_type": pred,
                "predicate_weight": get_predicate_weight(pred),
                "justification": f"Дубликат V1 (№{j})",
                "origin": "M1_EXTRACTED",
                "expected_category": "DUP",
                "expected_action": "DEDUPLICATE"
            })
    
    # DUP V2 (15 рёбер)
    for i, (src, tgt, pred) in enumerate(v2_pairs[:5]):
        for j in range(3):
            edges.append({
                "edge_id": f"E3-DUP-V2-{i:03d}-{j}",
                "source": src,
                "target": tgt,
                "relationship_type": pred,
                "predicate_weight": get_predicate_weight(pred),
                "justification": f"Дубликат V2 (№{j})",
                "origin": "M1_EXTRACTED",
                "expected_category": "DUP",
                "expected_action": "DEDUPLICATE"
            })
    
    return edges

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    
    facts = generate_facts()
    microfiles = generate_microfiles()
    edges = generate_edges()
    
    print("Генерация эталона v6.1_FULL...")
    print(f"\nM1 Фактов: {len(facts)}")
    print(f"M2 Хабы: {len(microfiles)}")
    print(f"M3 Рёбер: {len(edges)}")
    print(f"Реестр предикатов: {len(PREDICATE_REGISTRY)} записей")
    
    output_path = BASE_DIR / "pipeline_calibration_standard.json"
    
    standard = {
        "meta": {
            "standard_version": "v6.1_FULL",
            "total_input_facts": len(facts),
            "total_microfiles": len(microfiles),
            "total_edges": len(edges),
            "predicate_registry_version": "v1.3_PROD"
        },
        "M1_STAGE_INPUT": {"facts": facts},
        "M2_STAGE_INPUT": {"microfiles": microfiles},
        "M3_STAGE_INPUT": {"edges": edges},
        "M4_STAGE_INPUT": {
            "expected_weight_distribution": {
                "W1_MAXIMUM": {
                    "source": "печень",
                    "target": "глюкоза",
                    "relationship_type": "synthesizes",
                    "expected_min_weight": 0.90
                },
                "W2_HIGH": {
                    "source": "глюконеогенез",
                    "target": "глюкоза",
                    "relationship_type": "produces",
                    "expected_min_weight": 0.40
                },
                "W4_LOW": {
                    "source": "глутатион",
                    "target": "печень",
                    "relationship_type": "part_of",
                    "expected_max_weight": 0.50
                }
            },
            "expected_w5_rejection_count": 15
        },
        "M5_STAGE_INPUT": {
            "expected_gap_statuses": {
                "GAP-03": {"name": "Глюконеогенез", "expected_status": "CLOSED", "severity": "CRITICAL"},
                "GAP-13": {"name": "Метаболизм билирубина", "expected_status": "CLOSED", "severity": "HIGH"},
                "GAP-12": {"name": "Детоксикация P450", "expected_status": "OPEN", "severity": "HIGH"},
                "GAP-16": {"name": "Регенерация печени", "expected_status": "OPEN", "severity": "HIGH"},
                "GAP-07": {"name": "Иммунитет", "expected_status": "OPEN", "severity": "MEDIUM"},
                "GAP-20": {"name": "Ксенобиотики фаза II", "expected_status": "OPEN", "severity": "MEDIUM"}
            }
        }
    }
    
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(standard, f, ensure_ascii=False, indent=2)
    
    print(f"\nЭталон v6.1 сохранён: {output_path.name}")

if __name__ == "__main__":
    main()