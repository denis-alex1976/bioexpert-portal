# m3_edge_processor.py (v6.3_SELF_LEARNING_INTEGRATED)
import json
import os
import sys
import subprocess
import datetime
from pathlib import Path
from typing import Dict, Set, Tuple, List, Optional, Any

# Fallback-словари
EN_PREDICATE_NORMALIZATION = {
    "makes": "synthesizes",
    "creates": "synthesizes",
    "blocks": "inhibits",
    "speeds_up": "activates",
    "slows_down": "inhibits"
}

MODAL_WORDS = [
    "возможно", "предположительно", "вероятно", "может быть",
    "maybe", "possibly", "likely", "probably"
]

NON_HEPATIC_STOP_LIST = {
    'трипсин', 'пепсин', 'липаза', 'нуклеазы', 'дипептидазы',
    'ячмень', 'рост', 'лактация', 'гр',
    'сухой остаток', 'сухой остаток, %', 'идеальный белок', 'корм',
    'карбоксипептидаза', 'карбоксипептидаза а', 'карбоксипептидаза в',
    'лиазы', 'лигазы', 'изомеразы', 'гидролазы', 'оксидоредуктазы',
    'трансферазы', 'ферменты', 'ежа сборная', 'силос', 'премикс',
    'хром', 'этанол', 'хлорид', 'азот'
}

FORBIDDEN_PAIRS_ABSOLUTE = {
    ('жиры', 'жир'), ('холестерин', 'пируват'),
    ('лизин', 'лейцин'), ('лизин', 'аланин'), ('аланин', 'тирозин'),
    ('глицин', 'серин'),
    ('жиры', 'азот'), ('мочевина', 'глюкоза'),
    ('витамин е', 'железо'), ('витамин е', 'цинк'), ('витамин е', 'витамин с'),
    ('метионин', 'хлорид'), ('глюкоза', 'этанол'), ('глюкоза', 'хром'),
    ('глюкоза', 'гр'), ('глюкоза', 'сухой остаток'), ('глюкоза', 'сухой остаток, %'),
    ('аминокислоты', 'идеальный белок'), ('аминокислоты', 'ячмень'),
    ('аминокислоты', 'лактация'), ('липиды', 'рост'),
    ('липиды', 'эйкозаноиды'),
    ('лиазы', 'лигазы'), ('белки', 'трипсин'), ('белки', 'пепсин'),
    ('липаза', 'триглицериды'), ('нуклеазы', 'фосфор'),
    ('аминокислоты', 'дипептидазы'),
    ('глутаминовая кислота', 'глютаминовая кислота')
}

PREDICATE_REGISTRY = {}
PREDICATE_SYNONYMS = {}
PREDICATE_INVERSES = {}
USED_PREDICATES = set()

ENTITY_USAGE_STATS = {
    "entities_used_count": 0,
    "quarantined_rejected_count": 0,
    "source_usage_count": 0,
    "target_usage_count": 0,
    "used_entities": set()
}


def load_predicate_registry(base_dir: Path) -> None:
    global PREDICATE_REGISTRY, PREDICATE_SYNONYMS, PREDICATE_INVERSES
    
    reg_path = base_dir / "predicates_registry.json"
    if not reg_path.exists():
        print("[WARN] Реестр предикатов не найден. Использую fallback.")
        return
    
    try:
        with open(reg_path, "r", encoding="utf-8") as f:
            registry = json.load(f)
    except json.JSONDecodeError:
        print("[WARN] Реестр повреждён. Использую fallback.")
        return
    
    for group in ["core_predicates", "extended_predicates", "auto_discovered"]:
        for canonical, meta in registry.get(group, {}).items():
            PREDICATE_REGISTRY[canonical] = meta
            PREDICATE_SYNONYMS[canonical.lower()] = canonical
            
            for syn in meta.get("synonyms", []):
                PREDICATE_SYNONYMS[syn.lower()] = canonical
            
            inverse = meta.get("inverse", "")
            if inverse:
                if inverse in PREDICATE_REGISTRY or inverse in PREDICATE_SYNONYMS:
                    PREDICATE_INVERSES[canonical] = inverse
                else:
                    print(f"[WARN] Inverse [{inverse}] для [{canonical}] не найден")
    
    print(f"[REGISTRY] Предикатов: {len(PREDICATE_REGISTRY)}, Inverse: {len(PREDICATE_INVERSES)}")


def normalize_predicate(pred, language="RU"):
    pred = pred.lower().strip()
    
    if pred in PREDICATE_SYNONYMS:
        return PREDICATE_SYNONYMS[pred]
    
    if language == "EN" and pred in EN_PREDICATE_NORMALIZATION:
        return EN_PREDICATE_NORMALIZATION[pred]
    
    return pred


def get_predicate_weight(predicate):
    return PREDICATE_REGISTRY.get(predicate, {}).get("weight", 0.5)


def is_quarantined(predicate):
    meta = PREDICATE_REGISTRY.get(predicate, {})
    return meta.get("quarantine", False)


def update_predicate_usage(base_dir: Path, predicate: str) -> None:
    if not predicate or predicate not in PREDICATE_REGISTRY:
        return
    
    reg_path = base_dir / "predicates_registry.json"
    if not reg_path.exists():
        return
    
    try:
        with open(reg_path, "r", encoding="utf-8") as f:
            registry = json.load(f)
        
        updated = False
        for group in ["core_predicates", "extended_predicates", "auto_discovered"]:
            if predicate in registry.get(group, {}):
                meta = registry[group][predicate]
                meta["usage_count"] = meta.get("usage_count", 0) + 1
                meta["total_uses"] = meta.get("total_uses", 0) + 1
                meta["last_used"] = datetime.datetime.now().isoformat()
                updated = True
                break
        
        if updated:
            with open(reg_path, "w", encoding="utf-8") as f:
                json.dump(registry, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def has_modal_word(text):
    if not text:
        return False
    return any(word in text.lower() for word in MODAL_WORDS)


def run_submodule(script_name, base_dir):
    print(f"[LAUNCH] {script_name}...")
    script_path = base_dir / script_name
    if not script_path.exists():
        print(f"[ERROR] {script_name} не найден")
        return False
    cmd = [sys.executable, str(script_path)]
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
    if res.stdout:
        print(res.stdout)
    if res.stderr:
        print(res.stderr)
    return res.returncode == 0


def load_m2_id_map(liver_dir, factory_mode="PRODUCTION"):
    id_map = {}
    packets_path = liver_dir / "пакеты_сущностей_печень.jsonl"
    if packets_path.exists():
        with open(packets_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    hub = json.loads(line)
                    name = hub.get("entity_subject", "").lower().strip()
                    if name:
                        id_map[name] = hub.get("microfile_id", "")
    
    if factory_mode == "CALIBRATION":
        calib_path = Path(__file__).parent / "pipeline_calibration_standard.json"
        if calib_path.exists():
            with open(calib_path, "r", encoding="utf-8") as f:
                calib = json.load(f)
            for mf in calib.get("M2_STAGE_INPUT", {}).get("microfiles", []):
                name = mf.get("entity_subject", "").lower().strip()
                mid = mf.get("microfile_id", "")
                if name and mid and name not in id_map:
                    id_map[name] = mid
    
    return id_map


def run_emergency_edge_purifier(liver_dir, validator=None, is_calibration=False):
    input_file = liver_dir / "рёбра_графа_печени_sterile.jsonl"
    if not input_file.exists():
        print("[PURIFIER] Файл не найден")
        return
    
    purified = []
    rejected = []
    seen = set()
    
    with open(input_file, 'r', encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            edge = json.loads(line)
            src = edge.get('source', '').lower().strip()
            tgt = edge.get('target', '').lower().strip()
            pred = edge.get('relationship_type', edge.get('predicate', '')).lower().strip()
            
            key = (src, tgt)
            if key in seen:
                rejected.append({'source': src, 'target': tgt, 'reason': 'DUPLICATE'})
                continue
            
            if src[:4] == tgt[:4] or src in tgt or tgt in src:
                rejected.append({'source': src, 'target': tgt, 'reason': 'TAUTOLOGY'})
                continue
            
            if src in NON_HEPATIC_STOP_LIST or tgt in NON_HEPATIC_STOP_LIST:
                rejected.append({'source': src, 'target': tgt, 'reason': 'NON_HEPATIC'})
                continue
            
            if (src, tgt) in FORBIDDEN_PAIRS_ABSOLUTE or (tgt, src) in FORBIDDEN_PAIRS_ABSOLUTE:
                rejected.append({'source': src, 'target': tgt, 'reason': 'FORBIDDEN'})
                continue
            
            if src == tgt:
                rejected.append({'source': src, 'target': tgt, 'reason': 'SELF_LOOP'})
                continue
            
            # ========== НОВОЕ: контрастные правила v3.6.5 ==========

            # Расширенные маркеры процессов и субстратов
            PROCESS_MARKERS = (
                "генез", "лиз", "синтез", "обмен", "цикл", "окисление",
                "распад", "транспорт", "регуляция", "превращение",
                "фосфорилирование", "гликолиз", "дезаминирование", "трансаминирование",
                "утилизация", "элиминация", "экскреция", "секреция", "абсорбция"
            )
            SUBSTRATE_MARKERS = (
                "ацетил-коа", "аминокислот", "глюкоз", "жирн", "пируват",
                "лактат", "кетон", "холестерин", "белок", "витамин",
                "фумарат", "аспартат", "медь", "цинк", "железо", "аммиак",
                "мочевина", "альбумин", "фибриноген", "цистеин", "липид"
            )

            is_src_process = any(m in src for m in PROCESS_MARKERS)
            is_tgt_process = any(m in tgt for m in PROCESS_MARKERS)
            is_src_substrate = any(m in src for m in SUBSTRATE_MARKERS)
            is_tgt_substrate = any(m in tgt for m in SUBSTRATE_MARKERS)

            pred_key = 'relationship_type' if 'relationship_type' in edge else 'predicate'

            # ПРАВИЛО 1: Полный разворот [Процесс -> substrate_for -> Субстрат]
            if pred == "substrate_for" and is_src_process and is_tgt_substrate:
                edge['source'], edge['target'] = edge['target'], edge['source']
                src, tgt = edge['source'].lower().strip(), edge['target'].lower().strip()
                is_src_process, is_tgt_process = any(m in src for m in PROCESS_MARKERS), any(m in tgt for m in PROCESS_MARKERS)
                is_src_substrate, is_tgt_substrate = any(m in src for m in SUBSTRATE_MARKERS), any(m in tgt for m in SUBSTRATE_MARKERS)
                edge['origin'] = 'M3_PURIFIER_INVERTED'
                continue

            # ПРАВИЛО 2: Полный разворот [Процесс -> synthesizes/produces -> Субстрат]
            if pred in ("synthesizes", "produces") and is_src_process and is_tgt_substrate:
                edge['source'], edge['target'] = edge['target'], edge['source']
                edge[pred_key] = "substrate_for"
                pred = "substrate_for"
                src, tgt = edge['source'].lower().strip(), edge['target'].lower().strip()
                is_src_process, is_tgt_process = any(m in src for m in PROCESS_MARKERS), any(m in tgt for m in PROCESS_MARKERS)
                is_src_substrate, is_tgt_substrate = any(m in src for m in SUBSTRATE_MARKERS), any(m in tgt for m in SUBSTRATE_MARKERS)
                edge['origin'] = 'M3_PURIFIER_INVERTED'
                continue

            # ПРАВИЛО 3: Только смена предиката [Субстрат -> synthesizes/produces -> Процесс]
            if pred in ("synthesizes", "produces") and is_src_substrate and is_tgt_process:
                edge[pred_key] = "substrate_for"
                pred = "substrate_for"
                edge['origin'] = 'M3_PURIFIER_NORMALIZED'
                continue

            # ========== v3.9.0: Системный онтологический щит Слоя 3 ==========
            
            origin = edge.get('origin', 'M1_EXTRACTED')
            
            # Расширенные маркеры
            PROCESS_MARKERS = (
                "генез", "лиз", "синтез", "обмен", "цикл", "окисление",
                "распад", "транспорт", "регуляция", "превращение",
                "фосфорилирование", "гликолиз", "дезаминирование", "трансаминирование",
                "утилизация", "элиминация", "экскреция", "секреция", "абсорбция"
            )
            SUBSTRATE_MARKERS = (
                "ацетил-коа", "аминокислот", "глюкоз", "жирн", "пируват",
                "лактат", "кетон", "холестерин", "белок", "витамин",
                "фумарат", "аспартат", "медь", "цинк", "железо", "аммиак",
                "мочевина", "альбумин", "фибриноген", "цистеин", "липид",
                "пировиноград", "глобулин", "иммуноглобулин", "плазм", "ретинол"
            )
            
            is_src_process = any(m in src for m in PROCESS_MARKERS)
            is_tgt_process = any(m in tgt for m in PROCESS_MARKERS)
            is_src_substrate = any(m in src for m in SUBSTRATE_MARKERS)
            is_tgt_substrate = any(m in tgt for m in SUBSTRATE_MARKERS)
            
            pred_key = 'relationship_type' if 'relationship_type' in edge else 'predicate'
            
            # 1. Авто-разворот: Процесс -> substrate_for -> Субстрат
            if pred == "substrate_for" and is_src_process and is_tgt_substrate:
                edge['source'], edge['target'] = edge['target'], edge['source']
                src, tgt = edge['source'].lower().strip(), edge['target'].lower().strip()
                is_src_process, is_tgt_process = any(m in src for m in PROCESS_MARKERS), any(m in tgt for m in PROCESS_MARKERS)
                is_src_substrate, is_tgt_substrate = any(m in src for m in SUBSTRATE_MARKERS), any(m in tgt for m in SUBSTRATE_MARKERS)
                edge['origin'] = 'M3_PURIFIER_INVERTED'
                continue
            
            # 2. Авто-разворот: Процесс -> synthesizes/produces -> Субстрат
            if pred in ("synthesizes", "produces") and is_src_process and is_tgt_substrate:
                edge['source'], edge['target'] = edge['target'], edge['source']
                edge[pred_key] = "substrate_for"
                pred = "substrate_for"
                src, tgt = edge['source'].lower().strip(), edge['target'].lower().strip()
                is_src_process, is_tgt_process = any(m in src for m in PROCESS_MARKERS), any(m in tgt for m in PROCESS_MARKERS)
                is_src_substrate, is_tgt_substrate = any(m in src for m in SUBSTRATE_MARKERS), any(m in tgt for m in SUBSTRATE_MARKERS)
                edge['origin'] = 'M3_PURIFIER_INVERTED'
                continue
            
            # 3. Смена предиката: Субстрат -> synthesizes/produces -> Процесс
            if pred in ("synthesizes", "produces") and is_src_substrate and is_tgt_process:
                edge[pred_key] = "substrate_for"
                pred = "substrate_for"
                edge['origin'] = 'M3_PURIFIER_NORMALIZED'
                continue
            
            # 4. Щиты для LLM
            ENERGY_MARKERS = ("атф", "atp", "над", "надф", "nad", "nadp", "фад", "fad", "коэнзим а", "ацетил-коа")
            ENZYME_MARKERS = ("аза", "оксидаза", "трансфераза", "гидролаза", "синтаза", "изомераза", "лигаза", "пепсин", "трипсин")
            
            if pred == "substrate_for":
                if is_src_process and is_tgt_process:
                    rejected.append({'source': src, 'target': tgt, 'reason': 'PROCESS_TO_PROCESS_SUBSTRATE_FOR'})
                    continue
                if any(m in src for m in ENZYME_MARKERS) or any(m in tgt for m in ENZYME_MARKERS):
                    rejected.append({'source': src, 'target': tgt, 'reason': 'ENZYME_CANT_BE_SUBSTRATE'})
                    continue
                if "печень" in src or "печень" in tgt or "liver" in src or "liver" in tgt:
                    rejected.append({'source': src, 'target': tgt, 'reason': 'ORGAN_CANT_BE_CHEMICAL_SUBSTRATE'})
                    continue
                if any(m in src for m in ENERGY_MARKERS):
                    rejected.append({'source': src, 'target': tgt, 'reason': 'ENERGY_COFACTOR_CANT_BE_SUBSTRATE'})
                    continue
            
            # 5. v3.9.0: Жёсткий запрет метаболических предикатов для LLM
            if origin == 'M3_LLM_EVIDENCE_PROVED' and pred in ('synthesizes', 'produces', 'substrate_for'):
                rejected.append({'source': src, 'target': tgt, 'reason': 'LLM_METABOLIC_PREDICATE_FORBIDDEN'})
                continue
            
            # 6. v3.8.5: Умный барьер part_of
            if pred == "part_of":
                VALID_CONTAINERS = ("клетк", "орган", "ткань", "кровь", "плазма", "желчь", "система", "мембран", "митохондр", "гепатоцит", "лимфоцит",
                                    "фосфорилирование", "цикл", "гликолиз", "окисление", "генез", "каскад")
                CLASS_MARKERS = ("аминокислот", "витамин", "гормон", "липид", "белок", "фермент", "гликоген")
                
                if not (any(c in tgt for c in VALID_CONTAINERS) or any(c in tgt for c in CLASS_MARKERS)):
                    rejected.append({'source': src, 'target': tgt, 'reason': 'CROSS_CLASS_PART_OF_BLOCKED'})
                    continue
                
                if is_src_process and is_tgt_process:
                    common_roots = ["окисл", "глюкоз", "фосфор", "генез", "лиз", "цикл"]
                    if any(r in src and r in tgt for r in common_roots):
                        rejected.append({'source': src, 'target': tgt, 'reason': 'PROCESS_TAUTOLOGY_PART_OF'})
                        continue
            
            # 7. v3.9.5-fixed: Таргетированная зачистка дефектов Слоя 1 (M1-B)
            if origin == 'M1_EXTRACTED':
                METABOLITE_STOP_SUBSTR = ("аммиак", "глицин", "аминокислот")
                METABOLITE_STOP_EXACT = ("ацетат",)
                
                if pred in ('synthesizes', 'produces'):
                    if tgt in METABOLITE_STOP_EXACT or any(m in tgt for m in METABOLITE_STOP_SUBSTR):
                        rejected.append({'source': src, 'target': tgt, 'reason': 'M1_STREAM_METABOLITE_SYNTHESIS_BLOCKED'})
                        continue
                
                if "альбумин" in src and pred == "substrate_for":
                    rejected.append({'source': src, 'target': tgt, 'reason': 'M1_ALBUMIN_CANT_BE_SUBSTRATE'})
                    continue
            
            # 8. Каузальный щит — глобально
            if pred == "causes":
                if src in tgt or tgt in src:
                    rejected.append({'source': src, 'target': tgt, 'reason': 'CAUSAL_TAUTOLOGY_BLOCKED'})
                    continue

            # 9. v3.9.6: Щит А — фермент не активирует субстрат
            if pred == "activates":
                if any(m in src for m in ENZYME_MARKERS) and any(m in tgt for m in SUBSTRATE_MARKERS):
                    rejected.append({'source': src, 'target': tgt, 'reason': 'ENZYME_CANT_ACTIVATE_SUBSTRATE'})
                    continue

            # ========== КОНЕЦ НОВЫХ ПРАВИЛ ==========
            
            if validator and not is_calibration:
                src_canonical, _ = validator.find_canonical(src)
                tgt_canonical, _ = validator.find_canonical(tgt)
                
                if not src_canonical:
                    rejected.append({'source': src, 'target': tgt, 'reason': 'ENTITY_NOT_FOUND: source'})
                    continue
                if not tgt_canonical:
                    rejected.append({'source': src, 'target': tgt, 'reason': 'ENTITY_NOT_FOUND: target'})
                    continue
                
                if validator.is_quarantined(src_canonical):
                    ENTITY_USAGE_STATS["quarantined_rejected_count"] += 1
                    rejected.append({'source': src, 'target': tgt, 'reason': 'QUARANTINE: source'})
                    continue
                if validator.is_quarantined(tgt_canonical):
                    ENTITY_USAGE_STATS["quarantined_rejected_count"] += 1
                    rejected.append({'source': src, 'target': tgt, 'reason': 'QUARANTINE: target'})
                    continue
                
                validator.increment_usage(src_canonical)
                validator.increment_usage(tgt_canonical)
                ENTITY_USAGE_STATS["entities_used_count"] += 2
                ENTITY_USAGE_STATS["source_usage_count"] += 1
                ENTITY_USAGE_STATS["target_usage_count"] += 1
                ENTITY_USAGE_STATS["used_entities"].add(src_canonical)
                ENTITY_USAGE_STATS["used_entities"].add(tgt_canonical)
                
                edge["source_usage_count"] = ENTITY_USAGE_STATS["source_usage_count"]
                edge["target_usage_count"] = ENTITY_USAGE_STATS["target_usage_count"]
            
            seen.add(key)
            purified.append(edge)
    
    with open(input_file, 'w', encoding='utf-8') as f:
        for edge in purified:
            f.write(json.dumps(edge, ensure_ascii=False) + '\n')
    
    print(f"\n[PURIFIER] Принято: {len(purified)}, Отклонено: {len(rejected)}")
    for r in rejected[:10]:
        print(f"  Срезано: {r['source']} -> {r['target']} ({r['reason']})")
    
    if rejected:
        rejected_log_path = Path(__file__).parent / "m3_entities_rejected.json"
        with open(rejected_log_path, "w", encoding="utf-8") as f:
            json.dump(rejected, f, ensure_ascii=False, indent=2)


def run_calibration_mode(base_dir, m2_id_map):
    calib_path = base_dir / "pipeline_calibration_standard.json"
    if not calib_path.exists():
        return [], []
    
    with open(calib_path, "r", encoding="utf-8") as f:
        calib = json.load(f)
    
    edges = calib.get("M3_STAGE_INPUT", {}).get("edges", [])
    processed = []
    v3_edges = []
    
    for edge in edges:
        src = edge.get("source", "").lower().strip()
        tgt = edge.get("target", "").lower().strip()
        pred = edge.get("relationship_type", "").lower().strip()
        cat = edge.get("expected_category", "")
        lang = edge.get("language", "RU")
        
        pred = normalize_predicate(pred, lang)
        edge["relationship_type"] = pred
        edge["predicate_weight"] = get_predicate_weight(pred)
        
        if src == tgt or cat == "T1":
            continue
        if cat == "I2":
            continue
        
        if src in m2_id_map:
            edge["source_hub_id"] = m2_id_map[src]
        if tgt in m2_id_map:
            edge["target_hub_id"] = m2_id_map[tgt]
        
        if pred in PREDICATE_INVERSES and cat == "I1":
            edge["source"], edge["target"] = edge["target"], edge["source"]
            edge["relationship_type"] = PREDICATE_INVERSES[pred]
            edge["origin"] = "M3_REGISTRY_INVERTED"
            processed.append(edge)
            continue
        
        if cat == "V3":
            v3_edges.append(edge)
        else:
            processed.append(edge)
    
    return processed, v3_edges


def process_raw_edges(raw_edges_path, m2_id_map, base_dir, validator=None, is_calibration=False):
    processed = []
    v3_edges = []
    
    with open(raw_edges_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            edge = json.loads(line)
            
            src = edge.get("source", "").lower().strip()
            tgt = edge.get("target", "").lower().strip()
            pred = edge.get("relationship_type", "").lower().strip()
            cat = edge.get("expected_category", "")
            lang = edge.get("language", "RU")
            
            pred = normalize_predicate(pred, lang)
            edge["relationship_type"] = pred
            edge["predicate_weight"] = get_predicate_weight(pred)
            
            if is_quarantined(pred):
                continue
            
            USED_PREDICATES.add(pred)
            update_predicate_usage(base_dir, pred)
            
            if src == tgt or cat == "T1":
                continue
            
            if src in NON_HEPATIC_STOP_LIST or tgt in NON_HEPATIC_STOP_LIST:
                continue
            
            if (src, tgt) in FORBIDDEN_PAIRS_ABSOLUTE or (tgt, src) in FORBIDDEN_PAIRS_ABSOLUTE:
                continue
            
            enzyme_markers = ("аза", "син", "трипсин", "пепсин", "химотрипсин", "эластаза")
            is_src_enzyme = src.endswith(enzyme_markers) or any(m in src for m in ["киназа", "трансфераза", "гидролаза", "лиаза", "лигаза"])
            is_tgt_enzyme = tgt.endswith(enzyme_markers) or any(m in tgt for m in ["киназа", "трансфераза", "гидролаза", "лиаза", "лигаза"])
            
            if pred == "part_of" and is_src_enzyme and is_tgt_enzyme:
                continue
            if pred == "part_of" and is_src_enzyme and not tgt.endswith(("печень", "гепатоцит", "паренхима", "мембрана", "орган")):
                continue
            
            if src == "гликоген" and tgt == "аминокислоты" and pred == "part_of":
                edge["source"] = "аминокислоты"
                edge["target"] = "гликоген"
                edge["relationship_type"] = "substrate_for"
                edge["origin"] = "M3_DETERMINISTIC_INVERTED"
                src, tgt, pred = edge["source"], edge["target"], edge["relationship_type"]
            
            if (src == "корм" or tgt == "корм") and pred == "part_of":
                continue
            
            if has_modal_word(edge.get("justification", "")) or has_modal_word(src) or has_modal_word(tgt):
                edge["expected_category"] = "V3"
                v3_edges.append(edge)
                continue
            
            if src in m2_id_map:
                edge["source_hub_id"] = m2_id_map[src]
            if tgt in m2_id_map:
                edge["target_hub_id"] = m2_id_map[tgt]
            
            if pred in PREDICATE_INVERSES and cat == "I1":
                edge["source"], edge["target"] = edge["target"], edge["source"]
                edge["relationship_type"] = PREDICATE_INVERSES[pred]
                edge["origin"] = "M3_REGISTRY_INVERTED"
                processed.append(edge)
                continue
            
            if cat == "V3" or pred == "produces":
                v3_edges.append(edge)
            else:
                processed.append(edge)
    
    return processed, v3_edges


def main():
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
    LIVER_DIR = LIVER_DIR.resolve()
    
    load_predicate_registry(BASE_DIR)
    
    mode = os.environ.get("GLOBAL_FACTORY_MODE", os.environ.get("M3_MODE", "PRODUCTION"))
    is_calibration = (mode == "CALIBRATION")
    
    validator = None
    if not is_calibration:
        try:
            from ontology_validator import OntologyValidator
            validator = OntologyValidator(BASE_DIR)
            print("[INFO] Онтологический валидатор загружен.")
        except Exception as e:
            print(f"[WARN] Валидатор недоступен: {e}")
    
    try:
        if is_calibration:
            print("=" * 70)
            print("M3: КАЛИБРОВКА (v6.3)")
            print("=" * 70)
            
            m2_id_map = load_m2_id_map(LIVER_DIR, "CALIBRATION")
            print(f"[INFO] Карта ID: {len(m2_id_map)}")
            
            processed, v3 = run_calibration_mode(BASE_DIR, m2_id_map)
            print(f"[INFO] Рёбер: {len(processed)} + {len(v3)} V3")
            
            raw_path = LIVER_DIR / "рёбра_графа_печени.jsonl"
            with open(raw_path, "w", encoding="utf-8") as f:
                for e in processed + v3:
                    f.write(json.dumps(e, ensure_ascii=False) + "\n")
            
            print("[SUCCESS] Калибровка завершена.")
            return
        
        print("=" * 70)
        print("M3: СБОРКА (v6.3)")
        print("=" * 70)
        print(f"[INFO] Реестр: {len(PREDICATE_REGISTRY)} предикатов, {len(PREDICATE_INVERSES)} inverse")
        
        if not run_submodule("m3_edge_builder.py", BASE_DIR):
            print("[ERROR] Сборка провалена")
            return
        
        m2_id_map = load_m2_id_map(LIVER_DIR, mode)
        print(f"[INFO] Карта ID: {len(m2_id_map)}")
        
        raw_path = LIVER_DIR / "рёбра_графа_печени.jsonl"
        if not raw_path.exists():
            print("[ERROR] Файл не найден")
            return
        
        processed, v3 = process_raw_edges(raw_path, m2_id_map, BASE_DIR, validator, is_calibration)
        print(f"[INFO] Рёбер: {len(processed)} + {len(v3)} V3")
        
        with open(raw_path, "w", encoding="utf-8") as f:
            for e in processed + v3:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        
        if v3:
            print(f"[INFO] V3: {len(v3)}. ИИ-коррекция...")
            if not run_submodule("m3_ai_corrector.py", BASE_DIR):
                print("[ERROR] Коррекция провалена")
                return
        else:
            print("[INFO] V3 нет.")
        
        print(f"\n[PREDICATES] Использовано: {len(USED_PREDICATES)}")
        for p in sorted(USED_PREDICATES):
            print(f"  - {p}")
        
        print("\n[PURIFIER] Санация...")
        run_emergency_edge_purifier(LIVER_DIR, validator, is_calibration)
        
        # v6.3: Дополнительный стерилизатор с самообучением
        print("\n[STERILIZER] Самообучающийся стерилизатор...")
        run_submodule("m3_factory_sterilizer.py", BASE_DIR)
        
        if validator:
            stats_path = BASE_DIR / "m3_entity_usage.json"
            stats_data = {
                "entities_used_count": ENTITY_USAGE_STATS["entities_used_count"],
                "quarantined_rejected_count": ENTITY_USAGE_STATS["quarantined_rejected_count"],
                "source_usage_count": ENTITY_USAGE_STATS["source_usage_count"],
                "target_usage_count": ENTITY_USAGE_STATS["target_usage_count"],
                "used_entities": sorted(ENTITY_USAGE_STATS["used_entities"]),
                "timestamp": datetime.datetime.now().isoformat()
            }
            with open(stats_path, "w", encoding="utf-8") as f:
                json.dump(stats_data, f, ensure_ascii=False, indent=2)
            print(f"\n[ENTITIES] Использовано: {ENTITY_USAGE_STATS['entities_used_count']}")
            print(f"[ENTITIES] Отклонено карантином: {ENTITY_USAGE_STATS['quarantined_rejected_count']}")
        
        print("[SUCCESS] M3 завершён.")
    
    finally:
        if validator:
            try:
                validator.save_pending()
                print("[INFO] pending_updates сохранены")
            except Exception as e:
                print(f"[WARN] Ошибка сохранения pending_updates: {e}")


if __name__ == "__main__":
    main()