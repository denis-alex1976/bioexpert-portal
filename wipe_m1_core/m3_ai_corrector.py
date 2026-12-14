# m3_ai_corrector.py (v2.5_EN_NORMALIZATION)
import json
import os
import hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / '.env')

from openai import OpenAI

PREDICATES_LIST = "causes, inhibits, activates, synthesizes, part_of, marker_of, substrate_for, produces, transports, catalyzes, binds, contains"

# Нормализация EN-предикатов
EN_PREDICATE_NORMALIZATION = {
    "makes": "synthesizes",
    "creates": "synthesizes",
    "blocks": "inhibits",
    "speeds_up": "activates",
    "slows_down": "inhibits"
}

def normalize_predicate(pred, language="RU"):
    """Нормализует предикат. Для EN применяет карту синонимов."""
    pred = pred.lower().strip()
    if language == "EN" and pred in EN_PREDICATE_NORMALIZATION:
        return EN_PREDICATE_NORMALIZATION[pred]
    return pred

def generate_edge_id(source, target, rel_type):
    h = hashlib.md5(f"{source.lower().strip()}_{target.lower().strip()}_{rel_type}".encode("utf-8")).hexdigest()[:8]
    return f"E3-{rel_type.upper()[:3]}-{h}"

def clean_name(name):
    import re
    n = str(name).lower().strip()
    n = re.sub(r'[^\w\sа-яё0-9]', ' ', n, flags=re.IGNORECASE)
    return " ".join(n.split())

def ai_restore_rejected_edge(client, edge, context_text, allowed_sample_list):
    src_id = edge.get("source_id", edge.get("source", ""))
    tgt_id = edge.get("target_id", edge.get("target", ""))
    raw_type = edge.get("type", edge.get("relationship_type", "causes"))
    
    prompt = f"""
    Ты — биоинформатик-онтолог. Мы восстанавливаем потерянные связи в графе метаболизма печени КРС.
    У нас есть ребро, отклонённое из-за хэшированных ID. Нам удалось поднять исходный текстовый контекст из базы.
    
    Сырой тип связи: {raw_type}
    Найденный контекст документа: 
    \"\"\"{context_text}\"\"\"
    
    ЗАДАНИЕ:
    1. Прочитай контекст. Определи, какие два биохимических узла связаны этим контекстом.
    2. Ты ОБЯЗАН выбрать имена для Source и Target СТРОГО из этого белого списка разрешенных узлов нашей базы:
    {json.dumps(allowed_sample_list, ensure_ascii=False)}
    Никаких синонимов, форм или аббревиатур, которых нет в списке!
    3. Выбери наиболее точный предикат из списка: [{PREDICATES_LIST}].
    
    Ответь СТРОГО в формате JSON:
    {{
      "justified": true,
      "source": "Имя СТРОГО из списка выше",
      "target": "Имя СТРОГО из списка выше",
      "relationship_type": "валидный предикат",
      "reason": "краткое биохимическое обоснование на 1 предложение"
    }}
    """
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        result = json.loads(response.choices[0].message.content)
        # Нормализация EN-предиката
        if "relationship_type" in result:
            result["relationship_type"] = normalize_predicate(result["relationship_type"], "EN")
        return result
    except Exception:
        return {"justified": False}

def ai_correct_layer_b_predicate(client, edge, allowed_sample_list):
    language = edge.get("language", "RU")
    
    prompt = f"""
    Ты — эксперт по ветеринарной биохимии. Исправь ошибку семантического сита в предикате ребра графа.
    Текущее ребро: [{edge['source']}] --{edge['relationship_type']}--> [{edge['target']}]
    Контекст цитаты-доказательства: {edge['justification']}
    
    Задание:
    1. Выбери идеальный предикат из списка: [{PREDICATES_LIST}].
    2. Убедись, что направление верно. Если цитата указывает, что Объект влияет на Субъект, поменяй их местами.
    3. Выходные имена source и target должны быть СТРОГО выбраны из этого списка разрешенных имен:
    {json.dumps(allowed_sample_list, ensure_ascii=False)}
    
    Ответь СТРОГО в формате JSON:
    {{
      "source": "выбранный source из списка",
      "target": "выбранный target из списка",
      "relationship_type": "новый точный предикат",
      "reason": "обоснование изменения"
    }}
    """
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        result = json.loads(response.choices[0].message.content)
        # Нормализация EN-предиката
        if "relationship_type" in result:
            result["relationship_type"] = normalize_predicate(result["relationship_type"], language)
        return result
    except Exception:
        return None

def main():
    BASE_DIR = Path(__file__).parent.resolve()
    
    input_edges_path = BASE_DIR / "../../LIVER/рёбра_графа_печени.jsonl"
    input_rejected_path = BASE_DIR / "../../LIVER/отклонённые_рёбра_м3.jsonl"
    input_microfiles_path = BASE_DIR / "../../LIVER/пакеты_сущностей_печень.jsonl"
    input_raw_facts_path = BASE_DIR / "../../LIVER/одиночные_факты_м1.jsonl"
    
    output_corrected_edges_path = BASE_DIR / "../../LIVER/рёбра_графа_печени_исправленные.jsonl"
    corrector_cache_path = BASE_DIR / "m3_corrector_cache.json"
    
    if not all(p.exists() for p in [input_edges_path, input_rejected_path, input_microfiles_path]):
        print("Ошибка: Отсутствуют необходимые файлы М3 для сборки v2.5!")
        return
        
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        print("Ошибка: DEEPSEEK_API_KEY не задан!")
        return
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    
    if corrector_cache_path.exists():
        os.remove(corrector_cache_path)
    corrector_cache = {}

    print("Шаг А: Сбор Белого Списка разрешенных имен...")
    allowed_nodes_registry = {}
    microfiles_pool = []
    
    with open(input_microfiles_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                node = json.loads(line)
                microfiles_pool.append(node)
                allowed_nodes_registry[clean_name(node["entity_subject"])] = node["entity_subject"]

    with open(input_raw_facts_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    fact = json.loads(line)
                    if isinstance(fact, dict):
                        allowed_nodes_registry[clean_name(fact["subject"])] = fact["subject"]
                except Exception:
                    continue

    allowed_sample_list = list(allowed_nodes_registry.values())
    print(f"  Белый список: {len(allowed_sample_list)} имён")

    # ШАГ 1: Восстановление отклонённых (8 потоков)
    rejected_edges = []
    with open(input_rejected_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rejected_edges.append(json.loads(line))
            
    print(f"\nШаг 1/2: AI-Реставрация ({len(rejected_edges)} рёбер)...")
    restored_edges = []
    rejected_to_submit = []
    edge_to_context_map = {}

    for edge in rejected_edges:
        src_id = edge.get("source_id", edge.get("source", ""))
        tgt_id = edge.get("target_id", edge.get("target", ""))
        
        local_context_pieces = []
        for mf in microfiles_pool:
            mf_text = " ".join([q["quote"] for q in mf["meta_calibration"]["evidence_pool"]])
            if src_id in mf["microfile_id"] or tgt_id in mf["microfile_id"] or src_id in mf_text or tgt_id in mf_text:
                local_context_pieces.append(f"Сущность {mf['entity_subject']}: {mf_text}")
        
        full_ctx = " | ".join(local_context_pieces)[:2000]
        
        if len(full_ctx.strip()) > 20:
            rejected_to_submit.append(edge)
            edge_to_context_map[f"{src_id}__{tgt_id}"] = full_ctx

    if rejected_to_submit:
        print(f"  Контекст найден для {len(rejected_to_submit)} рёбер. Отправка в 8 потоков...")
        with ThreadPoolExecutor(max_workers=8) as executor:
            future_to_edge = {
                executor.submit(
                    ai_restore_rejected_edge, 
                    client, 
                    edge, 
                    edge_to_context_map[f"{edge.get('source_id', edge.get('source', ''))}__{edge.get('target_id', edge.get('target', ''))}"], 
                    allowed_sample_list
                ): edge for edge in rejected_to_submit
            }
            for future in as_completed(future_to_edge):
                edge = future_to_edge[future]
                res = future.result()
                cache_key = f"rej_{edge.get('source_id', edge.get('source', ''))}_{edge.get('target_id', edge.get('target', ''))}"
                corrector_cache[cache_key] = res

    for edge in rejected_to_submit:
        cache_key = f"rej_{edge.get('source_id', edge.get('source', ''))}_{edge.get('target_id', edge.get('target', ''))}"
        res = corrector_cache.get(cache_key, {})
        if res.get("justified") and "source" in res and "target" in res:
            src_clean = clean_name(res["source"])
            tgt_clean = clean_name(res["target"])
            
            if src_clean in allowed_nodes_registry and tgt_clean in allowed_nodes_registry:
                real_src = allowed_nodes_registry[src_clean]
                real_tgt = allowed_nodes_registry[tgt_clean]
                normalized_pred = normalize_predicate(res["relationship_type"], "EN")
                e_id = generate_edge_id(real_src, real_tgt, normalized_pred)
                restored_edges.append({
                    "edge_id": e_id, "source": real_src, "target": real_tgt,
                    "relationship_type": normalized_pred,
                    "justification": f"AI_RESTORED: {res.get('reason', '')}",
                    "origin": "M3_AI_RESTORED"
                })

    print(f"  Восстановлено: {len(restored_edges)}")

    # ШАГ 2: Коррекция Слоя B (8 потоков)
    base_edges = []
    with open(input_edges_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                base_edges.append(json.loads(line))
            
    print(f"\nШаг 2/2: AI-Коррекция Слоя B...")
    corrected_edges = []
    
    edges_to_correct = [e for e in base_edges if e.get("origin") in ["M3_DETERMINISTIC_DYNAMIC", "M3_DETERMINISTIC_COMPLEX"]]
    unchanged_edges = [e for e in base_edges if e.get("origin") not in ["M3_DETERMINISTIC_DYNAMIC", "M3_DETERMINISTIC_COMPLEX"]]
    
    layer_b_stats = {"total_processed": len(edges_to_correct), "predicates_changed": 0, "directions_inverted": 0}
    
    if edges_to_correct:
        with ThreadPoolExecutor(max_workers=8) as executor:
            future_to_cor = {executor.submit(ai_correct_layer_b_predicate, client, edge, allowed_sample_list): edge for edge in edges_to_correct}
            for future in as_completed(future_to_cor):
                edge = future_to_cor[future]
                res = future.result()
                cache_key = f"cor_{edge['edge_id']}"
                corrector_cache[cache_key] = res

    for edge in edges_to_correct:
        cache_key = f"cor_{edge['edge_id']}"
        res = corrector_cache.get(cache_key)
        if res and "relationship_type" in res:
            src_clean = clean_name(res["source"])
            tgt_clean = clean_name(res["target"])
            if src_clean in allowed_nodes_registry and tgt_clean in allowed_nodes_registry:
                real_src = allowed_nodes_registry[src_clean]
                real_tgt = allowed_nodes_registry[tgt_clean]
                normalized_pred = normalize_predicate(res["relationship_type"], edge.get("language", "RU"))
                if normalized_pred != edge["relationship_type"]:
                    layer_b_stats["predicates_changed"] += 1
                if clean_name(edge["source"]) == clean_name(res["target"]) and clean_name(edge["target"]) == clean_name(res["source"]):
                    layer_b_stats["directions_inverted"] += 1
                e_id = generate_edge_id(real_src, real_tgt, normalized_pred)
                corrected_edges.append({
                    "edge_id": e_id, "source": real_src, "target": real_tgt,
                    "relationship_type": normalized_pred,
                    "justification": f"AI_REFINED: {res.get('reason', '')}",
                    "origin": "M3_AI_REFINED"
                })
            else:
                corrected_edges.append(edge)
        else:
            corrected_edges.append(edge)

    final_monolith_edges = unchanged_edges + corrected_edges + restored_edges
    
    # ДЕДУПЛИКАЦИЯ по edge_id
    seen_ids = set()
    deduplicated_edges = []
    for edge in final_monolith_edges:
        if edge["edge_id"] not in seen_ids:
            seen_ids.add(edge["edge_id"])
            deduplicated_edges.append(edge)
    
    print(f"  Дедупликация: {len(final_monolith_edges)} → {len(deduplicated_edges)}")

    with open(output_corrected_edges_path, "w", encoding="utf-8") as f_out:
        for edge_obj in deduplicated_edges:
            f_out.write(json.dumps(edge_obj, ensure_ascii=False) + "\n")

    with open(corrector_cache_path, "w", encoding="utf-8") as cf:
        json.dump(corrector_cache, cf, ensure_ascii=False, indent=2)

    print(f"\n────────────────────────────────────────────────────")
    print(f"ИТОГ AI-КОРРЕКЦИИ v2.5 (с EN-нормализацией):")
    print(f"  Исходно рёбер: {len(base_edges)}")
    print(f"  Восстановлено из отходов: +{len(restored_edges)}")
    print(f"  После дедупликации: {len(deduplicated_edges)}")
    print(f"  Слой B обработано: {layer_b_stats['total_processed']}")
    print(f"  Предикатов изменено: {layer_b_stats['predicates_changed']}")
    print(f"  Направлений развернуто: {layer_b_stats['directions_inverted']}")
    print(f"  Сохранено: {output_corrected_edges_path.name}")
    print(f"────────────────────────────────────────────────────")

if __name__ == "__main__":
    main()