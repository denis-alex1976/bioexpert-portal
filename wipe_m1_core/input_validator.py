# input_validator.py (v2.2_BILINGUAL)
import re
import json
import time
import random
from pathlib import Path
from typing import Dict, Any, Tuple, List

class InputJsonValidator:
    def __init__(self, gaps_config_path: str):
        try:
            with open(gaps_config_path, 'r', encoding='utf-8') as f:
                gaps_data = json.load(f)
            
            self.all_markers = set()
            self.liver_markers = {
                "печень", "гепатоцит", "liver", "hepatocyte", "hepatic",
                "кровь", "blood", "плазма", "plasma",
                "метаболизм", "обмен веществ", "ammonia", "аммиак", "мочевина", "urea"
            }
            
            for gap in gaps_data.get("gaps", []):
                markers_dict = gap.get("markers", {})
                combined_markers = markers_dict.get("ru", []) + markers_dict.get("en", [])
                
                for marker in combined_markers:
                    marker_clean = str(marker).lower().strip()
                    self.all_markers.add(marker_clean)
                    if any(x in marker_clean for x in ["печен", "liver", "hepat", "гепат"]):
                        self.liver_markers.add(marker_clean)
        except Exception:
            self.all_markers = {"лизин", "аминокислоты", "метаболизм", "белок", "корма"}
            self.liver_markers = {"печень", "liver", "гепатоцит"}
        
        # Русские зоотехнические субъекты
        self.zootechnical_subjects_ru = {
            "свиноматка", "свиноматки", "поросенок", "поросёнок", "овца", "овцы",
            "коза", "козы", "курица", "куры", "бройлер", "петух", "петушки",
            "бык", "быки", "теленок", "телёнок", "телка", "тёлка", "корова", "коровы",
            "лошадь", "лошади", "кролик", "кролики", "собака", "собаки",
            "кошка", "кошки", "цыпленок", "цыплёнок", "цыплята"
        }
        
        # Английские зоотехнические субъекты
        self.zootechnical_subjects_en = {
            "sow", "sows", "piglet", "piglets", "ewe", "ewes", "goat", "goats",
            "chicken", "chickens", "broiler", "broilers", "rooster", "roosters",
            "bull", "bulls", "calf", "calves", "heifer", "heifers",
            "cow", "cows", "horse", "horses", "rabbit", "rabbits",
            "dog", "dogs", "cat", "cats", "chick", "chicks"
        }
        
        # Русские невалидные object
        self.invalid_objects_ru = {"мг", "г", "кг", "л", "мл", "%", "+", "-", "мкг"}
        
        # Английские невалидные object
        self.invalid_objects_en = {"mg", "g", "kg", "l", "ml", "ug", "mcg"}
        
        self.section_break_patterns = [
            r'^\d+\s*до\s*\d+',
            r'^\d+\s*мдж',
            r'^\d+\s*%',
            r'^\d+\s*кг',
        ]

    def _extract_flat_contents(self, doc_data: dict) -> List[str]:
        contents = []
        if "chunks" in doc_data and isinstance(doc_data["chunks"], list):
            for c in doc_data["chunks"]:
                if isinstance(c, dict) and "text" in c:
                    contents.append(c["text"])
                elif isinstance(c, dict) and "content" in c:
                    contents.append(c["content"])
        else:
            for key, value in doc_data.items():
                if key.startswith("chunk_") and isinstance(value, dict):
                    contents.append(value.get("content", value.get("text", "")))
        return [text.strip() for text in contents if text.strip()]

    def validate_file(self, file_path: Path) -> Tuple[bool, str]:
        report_lines = [
            f"=== ВХОДНОЙ ТЕСТ ВАЛИДАЦИИ ФАЙЛА ===",
            f"Файл: {file_path.name}",
            f"Время проверки: {time.strftime('%Y-%m-%d %H:%M:%S')}",
            "-----------------------------------"
        ]
        
        tests_status = {i: "NOT_RUN" for i in range(1, 11)}
        doc_data = {}
        self._all_records = []
        
        # ТЕСТ 6: Кодировка
        try:
            with open(file_path, 'rb') as rb:
                raw_bytes = rb.read()
            raw_bytes.decode('utf-8')
            tests_status[6] = "PASS"
        except UnicodeDecodeError:
            tests_status[6] = "FAIL"
            report_lines.append(f"❌ Тест 6 [Кодировка]: Обнаружены битые символы. Файл не в UTF-8.")
            return False, "\n".join(report_lines)

        # ТЕСТ 1: Структура JSON
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                first_line = f.readline().strip()
                if first_line.startswith('{'):
                    # JSONL
                    f.seek(0)
                    doc_data = {"chunks": []}
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                            doc_data["chunks"].append({
                                "text": rec.get("context", ""),
                                "format": rec.get("source_format", "text"),
                                "page_numbers": [rec.get("source_page", 0)],
                                "section_path": rec.get("section", "ROOT"),
                                "subject": rec.get("subject"),
                                "object": rec.get("object"),
                                "extraction_method": rec.get("extraction_method", "text_parse")
                            })
                            self._all_records.append(rec)
                        except json.JSONDecodeError:
                            continue
                else:
                    # Обычный JSON
                    f.seek(0)
                    doc_data = json.load(f)
                    if "chunks" in doc_data and isinstance(doc_data["chunks"], list):
                        for c in doc_data["chunks"]:
                            if isinstance(c, dict):
                                rec = {
                                    "context": c.get("text", c.get("content", "")),
                                    "source_page": c.get("page_numbers", [0])[0] if isinstance(c.get("page_numbers"), list) and c.get("page_numbers") else 0,
                                    "section": c.get("section_path", "ROOT"),
                                    "subject": c.get("subject"),
                                    "object": c.get("object"),
                                    "extraction_method": c.get("format", "text_parse")
                                }
                                self._all_records.append(rec)
            
            has_chunks = "chunks" in doc_data and isinstance(doc_data["chunks"], list)
            has_dict_chunks = any(k.startswith("chunk_") for k in doc_data.keys())
            
            if has_chunks or has_dict_chunks:
                tests_status[1] = "PASS"
            else:
                tests_status[1] = "FAIL"
                report_lines.append("❌ Тест 1 [Структура]: Отсутствует массив chunks или структура chunk_XXXX.")
        except Exception as e:
            tests_status[1] = "FAIL"
            report_lines.append(f"❌ Тест 1 [Структура]: Ошибка парсинга JSON: {str(e)}")
            return False, "\n".join(report_lines)

        texts = self._extract_flat_contents(doc_data)
        total_chunks = len(texts)

        # ТЕСТ 2: Количество чанков
        if total_chunks >= 5:
            tests_status[2] = "PASS"
        else:
            tests_status[2] = "FAIL"
            report_lines.append(f"❌ Тест 2 [Объем]: Найдено всего {total_chunks} чанков. Порог: ≥ 5.")

        # ТЕСТ 3: Размер чанков
        avg_len = sum(len(t) for t in texts) / max(total_chunks, 1)
        if avg_len >= 50:
            tests_status[3] = "PASS"
        else:
            tests_status[3] = "FAIL"
            report_lines.append(f"❌ Тест 3 [Размер]: Средняя длина чанка {avg_len:.1f} симв. Порог: ≥ 50 симв.")

        # ТЕСТ 5: Язык
        full_blob = " ".join(texts).lower()
        if re.search(r'[а-яё]', full_blob) or re.search(r'[a-z]', full_blob):
            tests_status[5] = "PASS"
        else:
            tests_status[5] = "FAIL"
            report_lines.append("❌ Тест 5 [Язык]: Текст не содержит символов кириллицы или латиницы.")

        # ТЕСТ 4 и 7: Скан маркеров
        gap_matching_chunks = 0
        liver_matching_chunks = 0
        
        for text in texts:
            text_lower = text.lower()
            if any(marker in text_lower for marker in self.all_markers):
                gap_matching_chunks += 1
            if any(l_marker in text_lower for l_marker in self.liver_markers):
                liver_matching_chunks += 1

        if gap_matching_chunks >= 3:
            tests_status[4] = "PASS"
        else:
            tests_status[4] = "FAIL"
            report_lines.append(f"❌ Тест 4 [Плотность GAP]: Только {gap_matching_chunks} чанков содержат маркеры. Порог: ≥ 3.")

        if liver_matching_chunks >= 1:
            tests_status[7] = "PASS"
        else:
            tests_status[7] = "FAIL"
            report_lines.append(f"❌ Тест 7 [Релевантность печени]: Не найдено маркеров печени/метаболизма. Порог: ≥ 1.")

        # ТЕСТ 8: Качество контекста (обрывки)
        broken_contexts = 0
        for rec in self._all_records:
            context = rec.get("context", "")
            for pattern in self.section_break_patterns:
                if re.search(pattern, context[:50], re.IGNORECASE):
                    broken_contexts += 1
                    break
        
        broken_pct = (broken_contexts / total_chunks * 100) if total_chunks > 0 else 0
        if broken_pct <= 2.0:
            tests_status[8] = "PASS"
        else:
            tests_status[8] = "FAIL"
            report_lines.append(f"❌ Тест 8 [Качество контекста]: {broken_contexts} обрывков ({broken_pct:.1f}%). Порог: ≤ 2%.")

        # ТЕСТ 9: Зоотехнические субъекты (двуязычный)
        zootechnical_count = 0
        table_parse_count = 0
        for rec in self._all_records:
            if rec.get("extraction_method") == "table_parse":
                table_parse_count += 1
                subject = str(rec.get("subject", "")).lower().strip()
                if subject in self.zootechnical_subjects_ru or subject in self.zootechnical_subjects_en:
                    zootechnical_count += 1
        
        zootechnical_pct = (zootechnical_count / table_parse_count * 100) if table_parse_count > 0 else 0
        if zootechnical_pct <= 3.0:
            tests_status[9] = "PASS"
        else:
            tests_status[9] = "FAIL"
            report_lines.append(f"❌ Тест 9 [Зоотехнические субъекты]: {zootechnical_count}/{table_parse_count} ({zootechnical_pct:.1f}%). Порог: ≤ 3%.")

        # ТЕСТ 10: Валидность object (двуязычный)
        invalid_objects_count = 0
        records_with_object = 0
        for rec in self._all_records:
            if rec.get("object") is not None:
                records_with_object += 1
                obj = str(rec.get("object", "")).lower().strip()
                if obj in self.invalid_objects_ru or obj in self.invalid_objects_en:
                    invalid_objects_count += 1
        
        invalid_objects_pct = (invalid_objects_count / records_with_object * 100) if records_with_object > 0 else 0
        if invalid_objects_pct <= 2.0:
            tests_status[10] = "PASS"
        else:
            tests_status[10] = "FAIL"
            report_lines.append(f"❌ Тест 10 [Валидность object]: {invalid_objects_count}/{records_with_object} ({invalid_objects_pct:.1f}%). Порог: ≤ 2%.")

        is_all_passed = all(status == "PASS" for status in tests_status.values())
        
        test_names = {
            1: "Структура JSON",
            2: "Количество чанков",
            3: "Размер чанков",
            4: "Плотность GAP-маркеров",
            5: "Язык",
            6: "Кодировка UTF-8",
            7: "Релевантность печени",
            8: "Качество контекста",
            9: "Зоотехнические субъекты",
            10: "Валидность object"
        }
        
        report_lines.append("\n=== СВОДКА ПО ТЕСТАМ ===")
        for t_id, status in tests_status.items():
            icon = "✅" if status == "PASS" else "❌"
            test_name = test_names.get(t_id, f"Тест {t_id}")
            report_lines.append(f" Тест {t_id} [{test_name}]: {status} {icon}")
            
        report_lines.append("-----------------------------------")
        report_lines.append(f"ИТОГОВЫЙ ВЕРДИКТ: {'ПРОЙДЕН (PASS)' if is_all_passed else 'ОТКЛОНЕН (FAIL)'}")
        
        # ВИЗУАЛЬНАЯ ВЫБОРКА (случайный seed)
        if self._all_records:
            report_lines.append("\n=== ВИЗУАЛЬНАЯ ВЫБОРКА (10 случайных строк) ===")
            random.seed(int(time.time()))
            sample = random.sample(self._all_records, min(10, len(self._all_records)))
            
            for i, rec in enumerate(sample, 1):
                method = rec.get("extraction_method", "?")
                page = rec.get("source_page", 0)
                context = rec.get("context", "")[:100]
                subject = rec.get("subject")
                obj = rec.get("object")
                
                report_lines.append(f"{i}. [{method}] p{page}")
                report_lines.append(f"   context: {context}{'...' if len(rec.get('context','')) > 100 else ''}")
                report_lines.append(f"   subj={subject} | obj={obj}")
                report_lines.append("")
        
        return is_all_passed, "\n".join(report_lines)


def main():
    """Запуск валидатора на файле."""
    import sys
    
    gaps_config = Path(__file__).parent / "gaps_config.json"
    validator = InputJsonValidator(str(gaps_config))
    
    if len(sys.argv) > 1:
        file_path = Path(sys.argv[1])
    else:
        file_path = Path(r"D:\АЛЬГИМЕД\RAG\PARSER.WIPE\output\!-Основы питания и кормления с-х животных, Рядчиков В.Г._output.jsonl")
    
    if not file_path.exists():
        print(f"[ERROR] Файл не найден: {file_path}")
        return 1
    
    is_passed, report = validator.validate_file(file_path)
    print(report)
    
    return 0 if is_passed else 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
