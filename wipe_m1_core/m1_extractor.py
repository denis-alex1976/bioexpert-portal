# m1_extractor.py
import re
import json
import hashlib
from datetime import datetime
from typing import Dict, Any, List, Set

class M1Extractor:
    VALID_LEVELS: Set[str] = {"органный", "тканевой", "клеточный", "субклеточный", "молекулярный"}
    VALID_ORGANS: Set[str] = {
        "печень", "рубец", "почки", "сердце", "мышцы", "надпочечники",
        "вымя", "желудок", "кишечник", "сычуг", "сетка", "книжка", 
        "легкие", "селезенка", "кровь", "мозг", "поджелудочная железа", "нет"
    }

    def __init__(self, gaps_config_path: str, few_shots_path: str):
        with open(gaps_config_path, 'r', encoding='utf-8') as f:
            self.gaps_config = json.load(f)
        with open(few_shots_path, 'r', encoding='utf-8') as f:
            self.few_shots = json.load(f)
        
        self.valid_gap_ids = {g["gap_id"] for g in self.gaps_config.get("gaps", [])}
        self.VALID_LINK_TYPES = {"causes", "inhibits", "activates", "synthesizes", "part_of", "marker_of"}

    def _clean_text_for_matching(self, text: str) -> str:
        """Глубокая очистка текста для гарантированного сопоставления при OCR-ошибках."""
        if not text:
            return ""
        t = text.lower()
        t = t.replace("-", " ").replace("–", " ").replace("—", " ").replace("\n", " ").replace("\r", " ")
        t = re.sub(r'[^\w\s]', '', t, flags=re.UNICODE)
        t = "".join(t.split())
        return t

    def validate_quote_integrity(self, quote: str, original_chunk_text: str) -> bool:
        if not quote or len(quote) > 500:
            return False
        clean_quote = self._clean_text_for_matching(quote)
        clean_chunk = self._clean_text_for_matching(original_chunk_text)
        return clean_quote in clean_chunk

    def generate_fact_id(self, source_file: str, chunk_idx: int, gap: str, quote: str, subject: str = "") -> str:
        clean_quote = self._clean_text_for_matching(quote)
        clean_subject = self._clean_text_for_matching(subject)
        payload = f"{source_file}_{chunk_idx}_{gap}_{clean_subject}_{clean_quote}"
        return hashlib.sha256(payload.encode('utf-8')).hexdigest()

    def process_llm_response(self, llm_output: str, original_chunk: Dict[str, Any], source_file: str) -> Dict[str, List[Dict[str, Any]]]:
        timestamp = datetime.utcnow().isoformat()
        chunk_idx = original_chunk.get("chunk_index", 0)
        chunk_text = original_chunk.get("text", "")
        page_numbers = original_chunk.get("page_numbers", [])
        
        result_routing = {
            "microfiles": [],
            "links": [],
            "quarantine": [],
            "staging_organs": []
        }
        
        try:
            cleaned_output = llm_output.strip()
            if "```json" in cleaned_output:
                cleaned_output = cleaned_output.split("```json")[-1].split("```")[0].strip()
            elif "```" in cleaned_output:
                cleaned_output = cleaned_output.split("```")[-1].split("```")[0].strip()
                
            data = json.loads(cleaned_output)
            extracted_facts = data.get("facts", [])
            extracted_links = data.get("links", [])
            
            fact_index_to_id = {}
            seen_in_chunk = set()
            
            for idx, fact in enumerate(extracted_facts):
                quote = fact.get("quote", "")
                gap = fact.get("gap", "")
                organ = fact.get("organ", "").lower().strip() if fact.get("organ") else ""
                level = fact.get("level", "")
                
                subject = fact.get("subject", "").lower().strip() if fact.get("subject") else ""
                
                # СЕМАНТИЧЕСКАЯ ДЕДУПЛИКАЦИЯ: замок на subject + gap
                intra_chunk_key = f"{self._clean_text_for_matching(subject)}_{gap}"
                if intra_chunk_key in seen_in_chunk and intra_chunk_key != "_":
                    continue
                seen_in_chunk.add(intra_chunk_key)
                
                # =====================================================================
                # НАДЕЖНАЯ ПОСЛОВНАЯ GAP-ВАЛИДАЦИЯ ЦИТАТЫ (ЗАЩИТА RECALL ОТ ПАДЕЖЕЙ)
                # =====================================================================
                current_gap_config = next((g for g in self.gaps_config.get("gaps", []) if g["gap_id"] == gap), None)
                
                if current_gap_config:
                    m_dict = current_gap_config.get("markers", {})
                    gap_allowed_markers = [str(m).lower().strip() for m in (m_dict.get("ru", []) + m_dict.get("en", []))]
                    
                    clean_quote = self._clean_text_for_matching(quote)
                    quote_has_gap_marker = False
                    
                    for marker in gap_allowed_markers:
                        marker_words = [w.strip() for w in marker.replace("-", " ").split() if len(w.strip()) > 2]
                        if not marker_words:
                            continue
                            
                        match_count = 0
                        for word in marker_words:
                            word_stem = word[:-2] if len(word) > 4 else word[:-1] if len(word) > 2 else word
                            if word_stem in clean_quote:
                                match_count += 1
                                
                        if match_count == len(marker_words):
                            quote_has_gap_marker = True
                            break
                else:
                    quote_has_gap_marker = (gap == "нет")
                # =====================================================================

                is_valid_quote = self.validate_quote_integrity(quote, chunk_text)
                has_required_fields = all(fact.get(f) is not None for f in ["organ", "subject", "gap", "level"])
                is_confident = fact.get("confidence", 0.0) >= 0.7
                
                is_valid_gap = (gap in self.valid_gap_ids) or (gap == "нет")
                is_valid_level = level in self.VALID_LEVELS
                is_valid_organ = organ in self.VALID_ORGANS
                
                fact_id = self.generate_fact_id(source_file, chunk_idx, gap, quote, fact.get("subject", ""))
                
                if (is_valid_quote and has_required_fields and is_confident and 
                    is_valid_gap and is_valid_level and is_valid_organ and quote_has_gap_marker):
                    
                    # Обрезаем сверхдлинные цитаты (таблицы) при записи для сохранения атомарности
                    final_quote = quote.strip()
                    if len(final_quote) > 500:
                        final_quote = final_quote[:497] + "..."
                        
                    full_fact = {
                        "id": fact_id,
                        "organ": organ,
                        "quote": final_quote,
                        "subject": fact["subject"],
                        "gap": gap,
                        "level": level,
                        "confidence": fact["confidence"],
                        "source_file": source_file,
                        "source_chunk": chunk_idx,
                        "source_page": page_numbers[0] if page_numbers else None,
                        "timestamp": timestamp,
                        "related_facts": None,
                        "processed_by_m2": False,
                        "species": fact.get("species"),
                        "context": fact.get("context"),
                        "pathological": fact.get("pathological")
                    }
                    # МАРШРУТИЗАЦИЯ ПО ОРГАНАМ (СТРАТЕГИЯ НАКОПЛЕНИЯ)
                    if organ in ["печень", "нет", "кровь", "плазма"]:
                        # Целевой поток для текущего проекта
                        result_routing["microfiles"].append(full_fact)
                    else:
                        # Накопительный поток для будущих органов
                        result_routing["staging_organs"].append(full_fact)
                    
                    fact_index_to_id[idx] = fact_id
                else:
                    reasons = []
                    if not is_valid_quote: reasons.append("цитата не найдена в исходном тексте или > 500 симв")
                    if not has_required_fields: reasons.append("отсутствуют обязательные поля")
                    if not is_confident: reasons.append(f"низкий confidence ({fact.get('confidence')})")
                    if not is_valid_gap: reasons.append(f"неизвестный GAP ID ({gap})")
                    if not is_valid_level: reasons.append(f"недопустимый системный уровень ({level})")
                    if not is_valid_organ: reasons.append(f"неизвестный анатомический орган ({organ})")
                    if not quote_has_gap_marker: reasons.append(f"цитата не содержит валидных маркеров для назначенного {gap}")
                    
                    quarantine_record = {
                        "id": fact_id,
                        "organ": organ if organ else "UNKNOWN",
                        "quote": quote if quote else "EMPTY",
                        "reason": "; ".join(reasons) if reasons else "ошибка структуры словаря",
                        "timestamp": timestamp
                    }
                    result_routing["quarantine"].append(quarantine_record)
            
            for link in extracted_links:
                src_idx = link.get("source_index")
                tgt_idx = link.get("target_index")
                link_type = link.get("type", "").strip().lower()

                if link_type not in self.VALID_LINK_TYPES:
                    continue

                # HARD DELETE: self-loop
                if src_idx == tgt_idx:
                    continue

                if src_idx in fact_index_to_id and tgt_idx in fact_index_to_id:
                    src_id = fact_index_to_id[src_idx]
                    tgt_id = fact_index_to_id[tgt_idx]

                    # HARD DELETE: tautology по subject + object
                    all_facts = result_routing["microfiles"] + result_routing["staging_organs"]
                    src_fact = next((f for f in all_facts if f.get("id") == src_id), None)
                    tgt_fact = next((f for f in all_facts if f.get("id") == tgt_id), None)

                    if src_fact and tgt_fact:
                        src_subj = str(src_fact.get("subject", "")).lower().strip()
                        tgt_subj = str(tgt_fact.get("subject", "")).lower().strip()
                        src_obj = str(src_fact.get("object", "")).lower().strip()
                        tgt_obj = str(tgt_fact.get("object", "")).lower().strip()

                        if src_subj == tgt_subj and src_obj == tgt_obj:
                            continue

                    graph_edge = {
                        "source_id": src_id,
                        "target_id": tgt_id,
                        "type": link_type,
                        "source_chunk": chunk_idx
                    }
                    result_routing["links"].append(graph_edge)
                    
        except Exception as e:
            quarantine_record = {
                "id": hashlib.sha256(f"{source_file}_{chunk_idx}_critical_fail".encode('utf-8')).hexdigest(),
                "organ": "CRITICAL_PARSE_ERROR",
                "quote": chunk_text[:100] + "...",
                "reason": f"Критический сбой структуры JSON ответа LLM: {str(e)}",
                "timestamp": timestamp
            }
            result_routing["quarantine"].append(quarantine_record)
            
        return result_routing