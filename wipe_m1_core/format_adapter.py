# format_adapter.py v5.8_END_MATTER_ERASER
import os
import re
import json
import argparse
import hashlib
from datetime import datetime, UTC
from pathlib import Path

STOP_WORDS = {
    "в", "на", "для", "из", "как", "при", "по", "и", "или",
    "the", "a", "an", "of", "in", "on", "for", "with", "at"
}

# v5.8: End-Matter паттерны
END_MATTER_PATTERNS = [
    r'\n(Литература|Рекомендуемая литература|Вопросы для|Контрольные вопросы|Вопросы и задания)\b',
    r'\n(Проверочные вопросы)\s*:',
]

# v5.6: Запрещённые единицы измерения
FORBIDDEN_UNITS_SET = {
    "г", "мг", "мкг", "кг", "л", "мл", "м.е.", "ме", "кое",
    "мдж", "ккал", "%", "+", "-", "сут", "мес", "нед", "дн", "день", "час"
}

# v5.7: Паттерны подписей к рисункам
CAPTION_PATTERNS = [
    r'^(Figure|Fig|Рис|Рисунок)\s+\d+[\d\s.-]*',
    r'^(Table|Таблица|Табл)\s+\d+[\d\s.-]*',
    r'^(Plate|Scheme|Diagram)\s+\d+',
]

ZOOTECHNICAL_SUBJECTS_RU = {
    "свиноматка", "свиноматки", "поросенок", "поросёнок", "овца", "овцы",
    "коза", "козы", "курица", "куры", "бройлер", "петух", "петушки",
    "бык", "быки", "теленок", "телёнок", "телка", "тёлка", "корова", "коровы",
    "лошадь", "лошади", "кролик", "кролики", "собака", "собаки",
    "кошка", "кошки", "цыпленок", "цыплёнок", "цыплята",
    "животные", "животное", "ранняя лактация", "поздняя лактация",
    "сухостой", "сухостойный", "сухостойные", "лактация", "лактирующие"
}

ZOOTECHNICAL_SUBJECTS_EN = {
    "sow", "sows", "piglet", "piglets", "ewe", "ewes", "goat", "goats",
    "chicken", "chickens", "broiler", "broilers", "rooster", "roosters",
    "bull", "bulls", "calf", "calves", "heifer", "heifers",
    "cow", "cows", "horse", "horses", "rabbit", "rabbits",
    "dog", "dogs", "cat", "cats", "chick", "chicks"
}

INVALID_OBJECTS_RU = {"мг", "г", "кг", "л", "мл", "%", "+", "-", "±", "+/-", "мкг", "нет", "none", "null"}
INVALID_OBJECTS_EN = {"mg", "g", "kg", "l", "ml", "ug", "mcg", "no", "none", "null", "+/-"}

SECTION_BREAK_PATTERNS = [
    r'^\d+\s*до\s*\d+',
    r'^\d+\s*мдж',
    r'^\d+\s*%',
    r'^\d+\s*кг',
    r'^\d+\s*мдж\s*в\s*1\s*кг',
    r'^\d+\s*мкм',
    r'^[А-ЯЁ]\s+[А-ЯЁ]$',
]

TABLE_HEADER_WORDS = {
    "глава", "показатели", "показатель", "наименование", "состав", "компоненты",
    "ингредиенты", "вид", "виды", "тип", "группа", "класс", "элемент", "продукт",
    "наименования", "объект", "параметр", "значение", "ед.", "единица",
    "№ п/п", "содержится в", "содержится", "содержание в", "содержание"
}

PREDICATE_MAP = [
    ({"синтезирует", "образует", "synthesizes", "produces"}, "synthesizes"),
    ({"превращается", "конвертирует", "converts", "turns into"}, "substrate_for"),
    ({"регулирует", "контролирует", "regulates", "controls"}, "regulates"),
    ({"ингибирует", "подавляет", "inhibits", "suppresses"}, "inhibits"),
    ({"активирует", "стимулирует", "activates", "stimulates"}, "activates")
]

SKIP_SECTIONS = [
    "references", "литература", "bibliography", "источники",
    "оглавление", "contents", "table of contents"
]

SKIP_TABLE_PATTERNS = [
    r"^\|\s*Figure\s+\d*",
    r"^\|\s*Рисунок\s+\d*",
    r"^\|\s*Рис\.\s+\d*",
    r"^\|\s*Table\s+\d*",
    r"^\|\s*Таблица\s+\d*",
    r"^\|\s*Табл\.\s+\d*"
]

TOTAL_CHUNKS = 0
SKIPPED_BY_SECTION = 0
SKIPPED_BY_FIGURE = 0
SKIPPED_ZOOTECHNICAL = 0
SKIPPED_COLUMN_KEYS = 0
DUPLICATES_FOUND = 0
VALIDATION_ERRORS = 0
SEEN_CONTEXTS = set()


def detect_language(text):
    cyrillic_chars = len(re.findall(r'[а-яА-ЯёЁ]', text))
    latin_chars = len(re.findall(r'[a-zA-Z]', text))
    total_chars = cyrillic_chars + latin_chars

    if total_chars == 0:
        return "ru", "ru", 0.5

    cyrillic_ratio = cyrillic_chars / total_chars

    if cyrillic_ratio > 0.7:
        return "ru", "ru", 0.98
    elif cyrillic_ratio < 0.3:
        return "en", "en", 0.99
    else:
        if cyrillic_chars > latin_chars:
            return "ru", "ru", 0.6
        else:
            return "en", "en", 0.6


def clean_production_string(text):
    if not text:
        return ""
    t = str(text).lower().strip()
    t = re.sub(r'(\w+)-\s+(\w+)', r'\1\2', t)
    t = re.sub(r'-\s*$', '', t)
    t = re.sub(r'([a-zA-Zа-яёА-ЯЁ]+),\s*([a-zA-Zа-яёА-ЯЁ]+)', r'\1, \2', t)
    t = re.sub(r'\((\w+)$', r'(\1)', t)
    t = t.strip("|[]().,;–- ")
    return t


def is_valid_token(text):
    if not text:
        return False
    cleaned = text.strip(".,;:!?-\"()[]| ")
    if not cleaned:
        return False
    if re.match(r'^[\d\W_]+$', cleaned):
        return False
    if cleaned.lower() in STOP_WORDS:
        return False
    if cleaned.lower() in {"мг", "г", "кг", "л", "мл", "%", "мкг"}:
        return False
    if re.match(r'^[\w]+,\s*%$', cleaned.lower()):
        return False
    if re.match(r'^(мг|г|кг|мкг)/(кг|г|л|мл|св)$', cleaned.lower()):
        return False
    if re.match(r'^в\s+\d+', cleaned.lower()):
        return False
    return True


def is_forbidden_unit(text: str) -> bool:
    return text.lower().strip() in FORBIDDEN_UNITS_SET


def is_caption(text: str) -> bool:
    for pattern in CAPTION_PATTERNS:
        if re.match(pattern, text.strip(), re.IGNORECASE):
            return True
    return False


def generate_hash_id(page, chunk, subject, predicate, obj, row_or_idx=None):
    s = str(subject).lower().strip() if subject is not None else "none"
    p = str(predicate).lower().strip() if predicate is not None else "none"
    o = str(obj).lower().strip() if obj is not None else "none"

    data_str = f"{chunk}_{s}_{p}_{o}_{row_or_idx or ''}".strip()
    short_hash = hashlib.md5(data_str.encode('utf-8')).hexdigest()[:16]

    page_str = f"{page:03d}" if isinstance(page, int) else "000"
    chunk_clean = re.sub(r'\D', '', str(chunk)) if chunk else "0000"
    return f"fact_physio_p{page_str}_c{chunk_clean}_{short_hash}"


def clean_section_prefix(content):
    clean = re.sub(r'^\[Section:\s*.*?\]\s*', '', content, flags=re.IGNORECASE)
    return " ".join(clean.split())


def determine_predicate(text):
    text_lower = text.lower()
    for keywords, predicate in PREDICATE_MAP:
        if any(kw in text_lower for kw in keywords):
            return predicate
    return "marker_of"


def parse_markdown_table(content):
    lines = content.split('\n')
    valid_rows = []

    for idx, line in enumerate(lines):
        line_stripped = line.strip()
        if line_stripped.startswith('|') and line_stripped.endswith('|'):
            if any(re.match(pattern, line_stripped, re.IGNORECASE) for pattern in SKIP_TABLE_PATTERNS):
                continue

            cols = [c.strip() for c in line_stripped.split('|')[1:-1]]

            if all(re.match(r'^[-:\s]+$', c) for c in cols if c):
                continue

            cols_lower = [c.lower() for c in cols]
            if any(kw in cols_lower for kw in ["показатель", "норма", "ед.", "parameter", "range", "value"]):
                continue

            valid_rows.append((idx + 1, line_stripped, cols))
    return valid_rows


def estimate_ocr_quality(content):
    special_chars = len(re.findall(r'[□■◆●○•\u25A0-\u25FF\u2605\u2606\u2022\u00A6\u00B6]', content))

    if special_chars > 5:
        return "low"
    elif special_chars >= 2:
        return "medium"
    return "high"


def validate_jsonl_line(line: dict) -> bool:
    required = ["id", "format_version", "source_file", "context", "extraction_method"]
    return all(field in line for field in required)


def is_zootechnical_subject(subject: str) -> bool:
    subj_lower = subject.lower().strip()
    return subj_lower in ZOOTECHNICAL_SUBJECTS_RU or subj_lower in ZOOTECHNICAL_SUBJECTS_EN


def is_invalid_object(obj: str) -> bool:
    obj_lower = str(obj).lower().strip()
    return obj_lower in INVALID_OBJECTS_RU or obj_lower in INVALID_OBJECTS_EN


def is_table_header(subject: str) -> bool:
    subj_lower = subject.lower().strip()
    if any(x in subj_lower for x in ["%", "г/", "кг/", "мг/", "мкг/"]):
        return True
    if subj_lower.endswith(":"):
        return True
    if subj_lower in TABLE_HEADER_WORDS:
        return True
    if subj_lower.startswith("состав"):
        return True
    if re.match(r'^[а-яёa-z]{1,3},\s*(г|кг|мг|%|мг/кг|г/кг|мдж|коед)$', subj_lower):
        return True
    return False


def is_column_key(key: str) -> bool:
    return bool(re.match(r'^column_\d+$', key, re.IGNORECASE))


def validate_section(section: str) -> str:
    if not section or section == "ROOT":
        return "ROOT"
    
    for pattern in SECTION_BREAK_PATTERNS:
        if re.search(pattern, section, re.IGNORECASE):
            return "ROOT"
    
    return section


def build_base_record(chunk_id, chunk_data, source_filename, content_sample):
    pages = chunk_data.get("page_numbers", [0])
    page = pages[0] if pages else 0

    lang, lang_det, confidence = detect_language(content_sample)

    raw_format = chunk_data.get("format", "pdf_ocr")
    if raw_format == "markdown":
        normalized_format = "markdown"
    else:
        normalized_format = "text"

    ocr_quality = estimate_ocr_quality(content_sample)

    raw_section = chunk_data.get("section_path", "ROOT")
    valid_section = validate_section(raw_section)

    return {
        "format_version": "1.0",
        "source_file": source_filename,
        "source_format": normalized_format,
        "source_page": page,
        "source_chunk": chunk_id,
        "source_table": None,
        "source_row": None,
        "language": lang,
        "language_detected": lang_det,
        "language_confidence": confidence,
        "section": valid_section,
        "reference_range": None,
        "units": None,
        "extraction_confidence": 0.9,
        "semantic_confidence": None,
        "is_negation": False,
        "temporal_scope": "adult_cattle",
        "ocr_quality": ocr_quality,
        "_provenance": {
            "parser_version": "v5.8",
            "parsed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "parser_config": "default"
        }
    }


def process_chunk(chunk_id, chunk_data, source_filename):
    global SKIPPED_BY_SECTION, SKIPPED_BY_FIGURE, SKIPPED_ZOOTECHNICAL, SKIPPED_COLUMN_KEYS, DUPLICATES_FOUND, TOTAL_CHUNKS

    content = chunk_data.get("content", "").strip()
    if not content:
        return

    content = clean_section_prefix(content)
    if not content:
        return

    content = content.replace('\u00ad', '')
    content = content.replace('&shy;', '')

    # v5.8: End-Matter Eraser — обрезаем хвосты
    for pattern in END_MATTER_PATTERNS:
        content = re.sub(pattern, '', content, flags=re.IGNORECASE)
    content = content.strip()
    
    if not content:
        return

    TOTAL_CHUNKS += 1

    section_path_lower = str(chunk_data.get("section_path", "")).lower()
    if any(skip in section_path_lower for skip in SKIP_SECTIONS):
        SKIPPED_BY_SECTION += 1
        return

    if re.match(r'^(Figure|Рисунок|Fig\.|Рис\.)\s', content, re.IGNORECASE):
        SKIPPED_BY_FIGURE += 1
        return

    if is_caption(content):
        SKIPPED_BY_FIGURE += 1
        return

    context_hash = hashlib.md5(content[:500].encode('utf-8')).hexdigest()
    if context_hash in SEEN_CONTEXTS:
        DUPLICATES_FOUND += 1
        return
    SEEN_CONTEXTS.add(context_hash)

    # Сценарий 1: Вложенный JSON-L
    if content.startswith('{') and content.endswith('}'):
        try:
            inner_data = json.loads(content)
            
            for key, value in inner_data.items():
                if is_column_key(str(key)):
                    SKIPPED_COLUMN_KEYS += 1
                    continue
                
                record = build_base_record(chunk_id, chunk_data, source_filename, content)
                
                raw_subject = clean_production_string(str(key))
                raw_object = clean_production_string(str(value)) if value is not None else None
                
                if not is_valid_token(raw_subject):
                    continue
                
                if is_table_header(raw_subject):
                    continue
                
                if raw_object is None or raw_object == "" or raw_object == "-":
                    continue
                
                if is_forbidden_unit(raw_object):
                    continue
                
                record.update({
                    "context": content,
                    "subject": raw_subject,
                    "predicate": "marker_of",
                    "object": raw_object,
                    "extraction_method": "jsonl_embedded_parse"
                })
                record["id"] = generate_hash_id(
                    record["source_page"], chunk_id, record["subject"],
                    record["predicate"], record["object"], f"jsonl_{key}"
                )
                yield record
            return
        except json.JSONDecodeError:
            pass

    # Сценарий 2: Markdown Таблица
    if "|" in content:
        table_rows = parse_markdown_table(content)
        for row_num, raw_line, cols in table_rows:
            if not cols:
                continue

            subject_raw = clean_production_string(cols[0])
            if not is_valid_token(subject_raw):
                continue
            
            subject = subject_raw
            
            if is_zootechnical_subject(subject):
                SKIPPED_ZOOTECHNICAL += 1
                continue
            
            if is_table_header(subject):
                continue

            record = build_base_record(chunk_id, chunk_data, source_filename, raw_line)

            ref_range = None
            obj = None
            if len(cols) > 1:
                if "-" in cols[1]:
                    ref_range = cols[1]
                else:
                    obj = clean_production_string(cols[1])

            if len(cols) > 2 and ref_range is not None:
                obj = clean_production_string(cols[2]) if cols[2] else None

            if obj is None or obj == "" or obj == "-":
                continue

            if is_forbidden_unit(obj):
                continue

            units = cols[2] if len(cols) > 2 and ref_range is not None else (
                cols[1] if len(cols) > 1 and obj is None else None
            )

            record.update({
                "source_table": f"table_{chunk_id}",
                "source_row": row_num,
                "context": raw_line,
                "subject": subject,
                "predicate": "marker_of",
                "object": obj,
                "reference_range": ref_range,
                "units": units,
                "extraction_method": "table_parse"
            })
            record["id"] = generate_hash_id(
                record["source_page"], chunk_id, record["subject"],
                record["predicate"], record["object"], f"row_{row_num}"
            )
            yield record

    # Сценарий 3: Обычный текст
    else:
        record = build_base_record(chunk_id, chunk_data, source_filename, content)
        record.update({
            "context": content,
            "subject": None,
            "predicate": None,
            "object": None,
            "extraction_method": "text_parse"
        })
        record["id"] = generate_hash_id(
            record["source_page"], chunk_id, None, None, None, "text0"
        )
        yield record


def process_file(input_path, output_dir):
    global TOTAL_CHUNKS, SKIPPED_BY_SECTION, SKIPPED_BY_FIGURE, SKIPPED_ZOOTECHNICAL, SKIPPED_COLUMN_KEYS, DUPLICATES_FOUND, VALIDATION_ERRORS, SEEN_CONTEXTS

    TOTAL_CHUNKS = 0
    SKIPPED_BY_SECTION = 0
    SKIPPED_BY_FIGURE = 0
    SKIPPED_ZOOTECHNICAL = 0
    SKIPPED_COLUMN_KEYS = 0
    DUPLICATES_FOUND = 0
    VALIDATION_ERRORS = 0
    SEEN_CONTEXTS = set()

    filename = os.path.basename(input_path)
    output_filename = os.path.splitext(filename)[0] + ".jsonl"
    output_path = os.path.join(output_dir, output_filename)

    print(f"Обработка: {filename} -> {output_filename}")

    try:
        with open(input_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception as e:
        print(f"Ошибка чтения файла {filename}: {e}")
        return

    records_buffer = []

    chunks = data.items() if isinstance(data, dict) else enumerate(data)
    chunks = sorted(
        chunks,
        key=lambda x: (x[1].get("page_numbers", [0])[0] if x[1].get("page_numbers") else 0)
    )

    for chunk_id, chunk_data in chunks:
        for record in process_chunk(str(chunk_id), chunk_data, filename):
            if validate_jsonl_line(record):
                records_buffer.append(record)
            else:
                VALIDATION_ERRORS += 1

    final_metrics = {
        "total_chunks": TOTAL_CHUNKS,
        "skipped_sections": SKIPPED_BY_SECTION,
        "skipped_figures": SKIPPED_BY_FIGURE,
        "skipped_zootechnical": SKIPPED_ZOOTECHNICAL,
        "skipped_column_keys": SKIPPED_COLUMN_KEYS,
        "duplicates_found": DUPLICATES_FOUND,
        "validation_errors": VALIDATION_ERRORS
    }

    with open(output_path, 'w', encoding='utf-8') as out_f:
        for record in records_buffer:
            record["_provenance"].update(final_metrics)
            out_f.write(json.dumps(record, ensure_ascii=False) + "\n")

    invalid_lines = 0
    with open(output_path, 'r', encoding='utf-8') as check_f:
        for line_num, line in enumerate(check_f, 1):
            try:
                json.loads(line)
            except json.JSONDecodeError:
                invalid_lines += 1
                print(f"  ⚠️ Ошибка JSONL в строке {line_num}")

    if invalid_lines:
        print(f"  ❌ Найдено битых строк: {invalid_lines}")
    else:
        print(f"  ✅ JSONL валиден: {len(records_buffer)} строк")

    print(f"  📊 Метрики: total={TOTAL_CHUNKS}, skipped_sections={SKIPPED_BY_SECTION}, "
          f"skipped_figures={SKIPPED_BY_FIGURE}, skipped_zootechnical={SKIPPED_ZOOTECHNICAL}, "
          f"skipped_column_keys={SKIPPED_COLUMN_KEYS}, duplicates={DUPLICATES_FOUND}, "
          f"validation_errors={VALIDATION_ERRORS}")

    archive_dir = Path(input_path).parent / "archive"
    archive_dir.mkdir(exist_ok=True)
    archive_path = archive_dir / filename
    if archive_path.exists():
        archive_path.unlink()
    Path(input_path).rename(archive_path)
    print(f"  JSON заархивирован: output\\archive\\{filename}")


def main():
    parser = argparse.ArgumentParser(
        description="Format Adapter v5.8: JSON to Standard JSONL Converter"
    )
    parser.add_argument("-i", "--input", required=True, help="Путь к исходному файлу или папке")
    parser.add_argument("-o", "--output", required=True, help="Путь к целевой папке")

    args = parser.parse_args()

    if not os.path.exists(args.output):
        os.makedirs(args.output)

    if os.path.isdir(args.input):
        for file in sorted(os.listdir(args.input)):
            if file.endswith(".json"):
                process_file(os.path.join(args.input, file), args.output)
    else:
        if args.input.endswith(".json"):
            process_file(args.input, args.output)
        else:
            print("Указан некорректный формат файла. Требуется .json")


if __name__ == "__main__":
    main()