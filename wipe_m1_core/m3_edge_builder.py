# m3_edge_builder.py (v4.5_AUTO_COPY)
import json
import os
import hashlib
import re
import shutil
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / '.env')

from openai import OpenAI
from ontology_validator import OntologyValidator

def load_ontology(base_dir):
    registry_path = base_dir / "predicates_registry.json"
    if registry_path.exists():
        with open(registry_path, "r", encoding="utf-8") as f:
            reg = json.load(f)
        weights = {}
        weights.update(reg.get("core_predicates", {}))
        weights.update(reg.get("extended_predicates", {}))
        weights.update(reg.get("auto_discovered", {}))
        return set(weights.keys()), weights
    else:
        default_set = {"causes", "inhibits", "activates", "transports", "produces", "synthesizes", "substrate_for", "marker_of", "part_of"}
        return default_set, {k: 0.7 for k in default_set}

def generate_edge_id(source, target, rel_type):
    h = hashlib.md5(f"{source.lower().strip()}_{target.lower().strip()}_{rel_type}".encode("utf-8")).hexdigest()[:8]
    return f"E3-{rel_type.upper()[:3]}-{h}"

def clean_name(name):
    n = str(name).lower().strip()
    n = re.sub(r'[^\w\sа-яё0-9]', ' ', n, flags=re.IGNORECASE)
    return " ".join(n.split())

def analyze_directed_context(mf_subject, fact_subject, context_text, is_classifier=False):
    """Направленное синтаксическое сито."""
    if is_classifier:
        return "part_of", mf_subject, fact_subject

    text = context_text.lower()
    sub_mf = mf_subject.lower()
    sub_fc = fact_subject.lower()

    idx_mf = text.find(sub_mf)
    idx_fc = text.find(sub_fc)

    if idx_mf == -1 or idx_fc == -1:
        return "part_of", mf_subject, fact_subject

    first_idx = min(idx_mf, idx_fc)
    last_idx = max(idx_mf, idx_fc) + max(len(sub_mf), len(sub_fc))

    window_start = max(0, first_idx - 40)
    window_end = min(len(text), last_idx + 40)
    local_window = text[window_start:window_end]

    inhibits_words = ["ингибир", "блокир", "подавля", "снижа", "угнета", "замедл"]
    activates_words = ["активир", "стимулир", "ускоря", "повыша", "индуцир", "усилив"]
    metabolic_words = ["превращ", "образу", "синтез", "распад", "гидролиз", "окислен", "продуц", "субстрат"]

    if any(w in local_window for w in inhibits_words):
        return "inhibits", mf_subject, fact_subject
    if any(w in local_window for w in activates_words):
        return "activates", mf_subject, fact_subject

    if any(w in local_window for w in metabolic_words):
        if idx_mf < idx_fc:
            return "substrate_for", mf_subject, fact_subject
        else:
            return "substrate_for", fact_subject, mf_subject

    if idx_mf < idx_fc:
        return "part_of", mf_subject, fact_subject
    else:
        return "part_of", fact_subject, mf_subject

def check_batch_edges_in_quotes(client, system_prompt, batch_pairs):
    payload_batch = []
    for idx, (node_a, node_b) in enumerate(batch_pairs):
        quotes_a = [q["quote"] for q in node_a["meta_calibration"]["evidence_pool"]]
        quotes_b = [q["quote"] for q in node_b["meta_calibration"]["evidence_pool"]]
        payload_batch.append({
            "pair_index": idx,
            "entity_A": node_a["entity_subject"],
            "entity_B": node_b["entity_subject"],
            "quotes_context": quotes_a + quotes_b
        })
    
    user_content = f"🎯 Проверь наличие связей для следующего пакета пар:\n{json.dumps(payload_batch, ensure_ascii=False, indent=2)}"
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_content}],
            temperature=0.0,
            max_tokens=1024,
            response_format={"type": "json_object"}
        )
        res_data = json.loads(response.choices[0].message.content)
        return res_data.get("edges", [])
    except Exception:
        return []

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    
    validator = OntologyValidator(BASE_DIR)
    VALID_PREDICATES, PREDICATE_WEIGHTS = load_ontology(BASE_DIR)
    
    input_microfiles_path = BASE_DIR / "../../LIVER/пакеты_сущностей_печень.jsonl"
    
    FACTORY_MODE = os.environ.get("GLOBAL_FACTORY_MODE", "CALIBRATION").upper().strip()
    if FACTORY_MODE == "PRODUCTION":
        input_raw_facts_path = BASE_DIR / "../../LIVER/микрофайлы.jsonl"
    else:
        input_raw_facts_path = BASE_DIR / "../../LIVER/одиночные_факты_м1_верифицированные.jsonl"
    
    input_m1_edges_path = BASE_DIR / "../../LIVER/связи.jsonl"
    prompt_path = BASE_DIR / "prompt_MODULE_M3_LINKING.txt"
    output_edges_path = BASE_DIR / "../../LIVER/рёбра_графа_печени.jsonl"
    cache_path = BASE_DIR / "m3_cache.json"
    rejected_edges_path = BASE_DIR / "../../LIVER/отклонённые_рёбра_м3.jsonl"
    sterile_path = BASE_DIR / "../../LIVER/рёбра_графа_печени_sterile.jsonl"
    
    if not all(p.exists() for p in [input_microfiles_path, input_raw_facts_path, prompt_path]):
        print("🛑 Ошибка: Нет обязательных входных компонентов для М3!")
        return

    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("🛑 Ошибка: DEEPSEEK_API_KEY не задан!")
        return
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")

    with open(prompt_path, "r", encoding="utf-8") as pf:
        system_prompt = pf.read()

    cache = {}
    if cache_path.exists():
        with open(cache_path, "r", encoding="utf-8") as cf:
            cache = json.load(cf)

    final_graph_edges = {}
    rejected_edges_list = []
    ontology_blocked_count = 0
    
    CLASSIFIERS = {"ферменты", "провитамины", "жирорастворимые витамины", "водорастворимые витамины",
                   "ферменты цтк", "регуляторные ферменты", "ферменты гликолиза и глюконеогенеза",
                   "фосфолипиды", "аминокислоты", "гормоны", "микотоксины"}
    
    stats = {
        "m1_imported": 0, "layer_b_deterministic": 0, "layer_a_llm_discovered": 0,
        "total_pairs_before_filter": 0, "pairs_after_filter": 0, "skipped_by_filter": 0,
        "cache_hits": 0, "llm_calls_batches": 0, "rejected_invalid_nodes": 0,
        "layer_b_predicates": defaultdict(int)
    }

    id_to_name = {}
    allowed_nodes = set()
    display_names_map = {}
    microfiles = []

    staging_buffer_path = BASE_DIR / "../../LIVER/микрофайлы.jsonl"
    if staging_buffer_path.exists():
        with open(staging_buffer_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        old_fact = json.loads(line)
                        if isinstance(old_fact, dict) and "id" in old_fact and "subject" in old_fact:
                            id_to_name[old_fact["id"]] = old_fact["subject"]
                    except Exception:
                        continue
    
    with open(input_microfiles_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                node = json.loads(line)
                microfiles.append(node)
                clean_subj = clean_name(node["entity_subject"])
                allowed_nodes.add(clean_subj)
                display_names_map[clean_subj] = node["entity_subject"]
                id_to_name[node["microfile_id"]] = node["entity_subject"]
                name_hash = hashlib.sha256(node["entity_subject"].encode("utf-8")).hexdigest()
                id_to_name[name_hash] = node["entity_subject"]
                for ev in node["meta_calibration"]["evidence_pool"]:
                    h_text = hashlib.sha256(ev["quote"].encode("utf-8")).hexdigest()
                    id_to_name[h_text] = node["entity_subject"]

    with open(input_raw_facts_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    fact = json.loads(line)
                    if isinstance(fact, dict):
                        clean_subj = clean_name(fact.get("subject", ""))
                        if clean_subj:
                            allowed_nodes.add(clean_subj)
                            display_names_map[clean_subj] = fact["subject"]
                            if "id" in fact:
                                id_to_name[fact["id"]] = fact["subject"]
                            if "quote" in fact:
                                h_text = hashlib.sha256(fact["quote"].encode("utf-8")).hexdigest()
                                id_to_name[h_text] = fact["subject"]
                except Exception:
                    continue

    # Слой C
    print("⏳ Шаг 1/4: [Слой C] Импорт и трансляция базовых рёбер М1...")
    if input_m1_edges_path.exists():
        with open(input_m1_edges_path, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip(): continue
                try:
                    edge = json.loads(line)
                    src_key = edge.get("source_id", edge.get("source", ""))
                    tgt_key = edge.get("target_id", edge.get("target", ""))
                    p_type = str(edge.get("type", edge.get("relationship_type", ""))).lower().strip()
                    
                    if p_type == "substrate": p_type = "substrate_for"
                    if p_type == "leads_to": p_type = "causes"
                    
                    raw_src = id_to_name.get(src_key)
                    raw_tgt = id_to_name.get(tgt_key)
                    
                    if raw_src and raw_tgt:
                        src_clean = clean_name(raw_src)
                        tgt_clean = clean_name(raw_tgt)
                        
                        if src_clean in allowed_nodes and tgt_clean in allowed_nodes and p_type in VALID_PREDICATES:
                            if src_clean == tgt_clean:
                                edge["rejection_reason"] = "Self-loop"
                                rejected_edges_list.append(edge)
                                stats["rejected_invalid_nodes"] += 1
                                continue
                            
                            success, message = validator.validate_edge(raw_src, raw_tgt, p_type)
                            if not success:
                                edge["rejection_reason"] = f"Онтология: {message}"
                                rejected_edges_list.append(edge)
                                ontology_blocked_count += 1
                                continue
                            
                            e_id = generate_edge_id(src_clean, tgt_clean, p_type)
                            final_graph_edges[e_id] = {
                                "edge_id": e_id,
                                "source": display_names_map.get(src_clean, raw_src),
                                "target": display_names_map.get(tgt_clean, raw_tgt),
                                "relationship_type": p_type,
                                "justification": f"Импорт М1. Чанк: {edge.get('source_chunk', 'N/A')}",
                                "origin": "M1_EXTRACTED",
                                "source_file": edge.get("source_file", "unknown")
                            }
                            stats["m1_imported"] += 1
                        else:
                            edge["rejection_reason"] = "Узлы не найдены в allowed_nodes"
                            rejected_edges_list.append(edge)
                            stats["rejected_invalid_nodes"] += 1
                    else:
                        edge["rejection_reason"] = "Не удалось сопоставить хэши"
                        rejected_edges_list.append(edge)
                        stats["rejected_invalid_nodes"] += 1
                except Exception:
                    continue
    print(f"  ✅ Загружено рёбер из М1: {stats['m1_imported']}")

    # Слой B
    print("⏳ Шаг 2/4: [Слой B] Направленное синтаксическое сито...")
    with open(input_raw_facts_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip(): continue
            try:
                fact = json.loads(line)
                if not isinstance(fact, dict):
                    continue
                f_subj_clean = clean_name(fact.get("subject", ""))
                is_fact_classifier = f_subj_clean in CLASSIFIERS
                
                fact_linked = False
                
                for mf in microfiles:
                    if fact_linked:
                        break
                    
                    mf_subj = clean_name(mf["entity_subject"])
                    is_mf_classifier = mf_subj in CLASSIFIERS
                    
                    for ev in mf["meta_calibration"]["evidence_pool"]:
                        quote_text = ev["quote"].lower()
                        
                        if f_subj_clean in quote_text:
                            pred, final_src, final_tgt = analyze_directed_context(
                                mf_subject=mf["entity_subject"],
                                fact_subject=fact["subject"],
                                context_text=quote_text,
                                is_classifier=(is_fact_classifier or is_mf_classifier)
                            )
                            
                            if clean_name(final_src) != clean_name(final_tgt):
                                success, message = validator.validate_edge(final_src, final_tgt, pred)
                                if not success:
                                    fact["rejection_reason"] = f"Онтология: {message}"
                                    rejected_edges_list.append(fact)
                                    ontology_blocked_count += 1
                                else:
                                    e_id = generate_edge_id(final_src, final_tgt, pred)
                                    if e_id not in final_graph_edges:
                                        final_graph_edges[e_id] = {
                                            "edge_id": e_id,
                                            "source": final_src,
                                            "target": final_tgt,
                                            "relationship_type": pred,
                                            "justification": f"Направленный маппинг v3.8. Контекст: '{ev['quote'][:60]}...'",
                                            "origin": "M3_DETERMINISTIC_COMPLEX",
                                            "source_file": fact.get("source_file", ev.get("source_file", "unknown"))
                                        }
                                        stats["layer_b_deterministic"] += 1
                                        stats["layer_b_predicates"][pred] += 1
                            
                            fact_linked = True
                            break
            except Exception:
                continue
    print(f"  ✅ Построено связей Слой B: {stats['layer_b_deterministic']}")

    # Слой A
    print("⏳ Шаг 3/4: [Слой A] Пакетный ИИ-анализ пар...")
    gap_to_mfs = defaultdict(list)
    for mf in microfiles: gap_to_mfs[mf["gap_id"]].append(mf)
        
    pairs_to_check = []
    for gap_id, mfs_in_gap in gap_to_mfs.items():
        for i in range(len(mfs_in_gap)):
            for j in range(i + 1, len(mfs_in_gap)):
                node_a, node_b = mfs_in_gap[i], mfs_in_gap[j]
                stats["total_pairs_before_filter"] += 1
                
                quotes_a = " ".join(q["quote"] for q in node_a["meta_calibration"]["evidence_pool"]).lower()
                quotes_b = " ".join(q["quote"] for q in node_b["meta_calibration"]["evidence_pool"]).lower()
                name_a, name_b = node_a["entity_subject"].lower(), node_b["entity_subject"].lower()
                
                if name_a in quotes_b or name_b in quotes_a:
                    pairs_to_check.append((node_a, node_b))
                    stats["pairs_after_filter"] += 1
                else:
                    stats["skipped_by_filter"] += 1

    uncached_pairs = []
    new_cache_entries = {}
    
    for node_a, node_b in pairs_to_check:
        cache_key = f"{clean_name(node_a['entity_subject'])}:==:{clean_name(node_b['entity_subject'])}"
        if cache_key in cache:
            stats["cache_hits"] += 1
            for cached_edge in cache[cache_key]:
                src_clean = clean_name(cached_edge["source"])
                tgt_clean = clean_name(cached_edge["target"])
                if src_clean in allowed_nodes and tgt_clean in allowed_nodes and src_clean != tgt_clean:
                    e_id = generate_edge_id(cached_edge["source"], cached_edge["target"], cached_edge["relationship_type"])
                    if e_id not in final_graph_edges:
                        final_graph_edges[e_id] = cached_edge
                        stats["layer_a_llm_discovered"] += 1
        else:
            uncached_pairs.append((node_a, node_b))

    if uncached_pairs:
        batch_size = 10
        batches = [uncached_pairs[i:i + batch_size] for i in range(0, len(uncached_pairs), batch_size)]
        stats["llm_calls_batches"] = len(batches)
        
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = {executor.submit(check_batch_edges_in_quotes, client, system_prompt, b): b for b in batches}
            for future in as_completed(futures):
                batch_data = futures[future]
                discovered_edges = future.result()
                
                for na, nb in batch_data:
                    k = f"{clean_name(na['entity_subject'])}:==:{clean_name(nb['entity_subject'])}"
                    new_cache_entries[k] = []
                    
                    src_file = "unknown"
                    if na["meta_calibration"]["evidence_pool"]:
                        src_file = na["meta_calibration"]["evidence_pool"][0].get("source_file", "unknown")
                    
                    for edge in discovered_edges:
                        src_clean = clean_name(edge.get("source", ""))
                        tgt_clean = clean_name(edge.get("target", ""))
                        p_type = str(edge.get("relationship_type", "")).lower().strip()
                        
                        LLM_VALID_PREDICATES = {"causes", "inhibits", "activates", "part_of", "marker_of", "transports"}
                        if src_clean in allowed_nodes and tgt_clean in allowed_nodes and p_type in LLM_VALID_PREDICATES:
                            if src_clean == tgt_clean:
                                continue
                            
                            real_src = display_names_map.get(src_clean, edge["source"])
                            real_tgt = display_names_map.get(tgt_clean, edge["target"])
                            
                            success, message = validator.validate_edge(real_src, real_tgt, p_type)
                            if not success:
                                edge["rejection_reason"] = f"Онтология: {message}"
                                rejected_edges_list.append(edge)
                                ontology_blocked_count += 1
                                continue
                            
                            e_id = generate_edge_id(real_src, real_tgt, p_type)
                            edge_obj = {
                                "edge_id": e_id, "source": real_src, "target": real_tgt,
                                "relationship_type": p_type, "justification": edge.get("reason"),
                                "origin": "M3_LLM_EVIDENCE_PROVED",
                                "source_file": src_file
                            }
                            
                            if e_id not in final_graph_edges:
                                final_graph_edges[e_id] = edge_obj
                                stats["layer_a_llm_discovered"] += 1
                            
                            new_cache_entries[k].append(edge_obj)
                        else:
                            edge["rejection_reason"] = "Имена ИИ отсутствуют в allowed_nodes"
                            rejected_edges_list.append(edge)
                            stats["rejected_invalid_nodes"] += 1

        cache.update(new_cache_entries)
        with open(cache_path, "w", encoding="utf-8") as cf:
            json.dump(cache, cf, ensure_ascii=False, indent=2)

    # Шаг 4: Запись
    with open(output_edges_path, "w", encoding="utf-8") as f_out:
        for edge_obj in final_graph_edges.values():
            f_out.write(json.dumps(edge_obj, ensure_ascii=False) + "\n")
    
    with open(rejected_edges_path, "w", encoding="utf-8") as f_rej:
        for rej_edge in rejected_edges_list:
            f_rej.write(json.dumps(rej_edge, ensure_ascii=False) + "\n")

    # v4.5: Автоматический транспортный мост
    try:
        shutil.copy2(output_edges_path, sterile_path)
        print(f"  🔄 Автокопирование: {sterile_path.name}")
    except Exception as e:
        print(f"  ⚠️ Ошибка автокопирования: {e}")

    print(f"\n────────────────────────────────────────────────────")
    print(f"📊 ФИНАЛЬНЫЙ ОТЧЁТ МОДУЛЯ М3 (v4.5_AUTO_COPY):")
    print(f"  🔹 ВСЕГО РЁБЕР: {len(final_graph_edges)}")
    print(f"    - Слой C (M1): {stats['m1_imported']}")
    print(f"    - Слой B (направленный): {stats['layer_b_deterministic']}")
    print(f"    - Слой A (LLM): {stats['layer_a_llm_discovered']}")
    print(f"  🔹 ФИЛЬТРАЦИЯ:")
    print(f"    - Пар до фильтра: {stats['total_pairs_before_filter']}")
    print(f"    - Допущено: {stats['pairs_after_filter']}")
    print(f"    - Кэш: {stats['cache_hits']}")
    print(f"    - Батчей API: {stats['llm_calls_batches']}")
    print(f"  🔹 БЕЗОПАСНОСТЬ:")
    print(f"    - Отклонено: {stats['rejected_invalid_nodes']}")
    print(f"    - Онтологический барьер: {ontology_blocked_count}")
    print(f"────────────────────────────────────────────────────")
    
    try:
        from generate_m3_report import generate_m3_report
        generate_m3_report()
    except Exception as e:
        print(f"  ⚠️ Ошибка отчёта: {e}")

if __name__ == "__main__":
    main()