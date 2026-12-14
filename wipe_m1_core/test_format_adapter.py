"""
Юнит-тесты для format_adapter.py v5.0
Проверяют все 19 критериев (15 базовых + 4 дополнительных)
"""

import sys
import json
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(SCRIPT_DIR))

from format_adapter import (
    detect_language,
    generate_hash_id,
    clean_section_prefix,
    determine_predicate,
    parse_markdown_table,
    process_chunk,
    is_valid_token,
    validate_jsonl_line,
    build_base_record,
    estimate_ocr_quality
)


# =================================================================
# ТЕСТ 1: ДЕТЕКЦИЯ ЯЗЫКА (Критерий 4)
# =================================================================

def test_detect_language_ru():
    lang, detected, conf = detect_language("Печень синтезирует глюкозу")
    assert lang == "ru"
    assert detected == "ru"
    assert conf == 0.98
    print("✅ Тест 1.1: detect_language (RU) — пройден")


def test_detect_language_en():
    lang, detected, conf = detect_language("Liver synthesizes glucose")
    assert lang == "en"
    assert detected == "en"
    assert conf == 0.99
    print("✅ Тест 1.2: detect_language (EN) — пройден")


def test_detect_language_mixed_ru():
    """Смешанный текст с преобладанием кириллицы."""
    lang, detected, conf = detect_language("Печень liver glucose синтезирует")
    assert lang == "ru"
    assert detected == "ru"
    print("✅ Тест 1.3: detect_language (смешанный RU) — пройден")


def test_detect_language_mixed_en():
    """Смешанный текст с преобладанием латиницы."""
    lang, detected, conf = detect_language("Liver печень synthesizes glucose")
    assert lang == "en"
    assert detected == "en"
    print("✅ Тест 1.4: detect_language (смешанный EN) — пройден")


def test_detect_language_empty():
    lang, detected, conf = detect_language("")
    assert lang == "ru"
    assert conf == 0.5
    print("✅ Тест 1.5: detect_language (пустой) — пройден")


# =================================================================
# ТЕСТ 2: ОЧИСТКА ПРЕФИКСА
# =================================================================

def test_clean_section_prefix():
    content = "[Section: ROOT > Глава 3] Печень синтезирует глюкозу"
    cleaned = clean_section_prefix(content)
    assert cleaned == "Печень синтезирует глюкозу"
    print("✅ Тест 2: clean_section_prefix — пройден")


def test_clean_section_prefix_no_prefix():
    content = "Печень синтезирует глюкозу"
    cleaned = clean_section_prefix(content)
    assert cleaned == content
    print("✅ Тест 2.1: clean_section_prefix (без префикса) — пройден")


# =================================================================
# ТЕСТ 3: ОПРЕДЕЛЕНИЕ ПРЕДИКАТОВ
# =================================================================

def test_predicate_synthesizes():
    assert determine_predicate("Печень синтезирует глюкозу") == "synthesizes"
    assert determine_predicate("Liver produces albumin") == "synthesizes"
    print("✅ Тест 3.1: predicate synthesizes — пройден")


def test_predicate_substrate():
    assert determine_predicate("Аммиак превращается в мочевину") == "substrate_for"
    assert determine_predicate("Ammonia converts to urea") == "substrate_for"
    print("✅ Тест 3.2: predicate substrate_for — пройден")


def test_predicate_regulates():
    assert determine_predicate("Инсулин регулирует глюкозу") == "regulates"
    print("✅ Тест 3.3: predicate regulates — пройден")


def test_predicate_inhibits():
    assert determine_predicate("Лекарство ингибирует фермент") == "inhibits"
    print("✅ Тест 3.4: predicate inhibits — пройден")


def test_predicate_default():
    assert determine_predicate("Печень — орган") == "marker_of"
    print("✅ Тест 3.5: predicate marker_of (default) — пройден")


# =================================================================
# ТЕСТ 4: ПАРСИНГ MARKDOWN-ТАБЛИЦ (Критерий 7)
# =================================================================

def test_parse_markdown_with_header():
    content = "| Показатель | Норма |\n|---|---|\n| Глюкоза | 3.5-5.5 |"
    rows = parse_markdown_table(content)
    assert len(rows) == 1
    assert rows[0][1] == "| Глюкоза | 3.5-5.5 |"
    print("✅ Тест 4.1: parse_markdown_table (с заголовком) — пройден")


def test_parse_markdown_without_header():
    content = "| Глюкоза | 3.5-5.5 |\n| Билирубин | 5-20 |"
    rows = parse_markdown_table(content)
    assert len(rows) == 2
    print("✅ Тест 4.2: parse_markdown_table (без заголовка) — пройден")


def test_parse_markdown_skip_figure():
    content = "| Figure 1 | Description |\n| Рисунок 2 | Описание |"
    rows = parse_markdown_table(content)
    assert len(rows) == 0
    print("✅ Тест 4.3: parse_markdown_table (пропуск Figure) — пройден")


# =================================================================
# ТЕСТ 5: ГЕНЕРАЦИЯ HASH-ID (Критерий 2)
# =================================================================

def test_generate_hash_id_unique_by_row():
    id1 = generate_hash_id(42, "chunk_0012", "печень", "synthesizes", "глюкоза", "row_1")
    id2 = generate_hash_id(42, "chunk_0012", "печень", "synthesizes", "глюкоза", "row_2")
    assert id1 != id2
    print("✅ Тест 5.1: hash-ID уникальность (row) — пройден")


def test_generate_hash_id_deterministic():
    id1 = generate_hash_id(42, "chunk_0012", "печень", "synthesizes", "глюкоза", "row_1")
    id2 = generate_hash_id(42, "chunk_0012", "печень", "synthesizes", "глюкоза", "row_1")
    assert id1 == id2
    print("✅ Тест 5.2: hash-ID детерминированность — пройден")


def test_generate_hash_id_unique_by_chunk():
    id1 = generate_hash_id(42, "chunk_0001", None, None, None, "text0")
    id2 = generate_hash_id(42, "chunk_0002", None, None, None, "text0")
    assert id1 != id2
    print("✅ Тест 5.3: hash-ID уникальность (chunk) — пройден")


# =================================================================
# ТЕСТ 6: ОБРАБОТКА ТЕКСТОВОГО ЧАНКА (Критерий 1)
# =================================================================

def test_process_text_chunk():
    chunk_data = {
        "content": "[Section: ROOT] Печень синтезирует глюкозу",
        "format": "text",
        "page_numbers": [42],
        "section_path": "Глава 3"
    }
    records = list(process_chunk("chunk_0012", chunk_data, "test.json"))

    assert len(records) == 1
    rec = records[0]
    assert rec["subject"] is None
    assert rec["predicate"] is None
    assert rec["object"] is None
    assert rec["source_page"] == 42
    assert rec["source_file"] == "test.json"
    assert rec["language"] == "ru"
    assert rec["extraction_method"] == "text_parse"
    assert rec["source_format"] == "text"
    print("✅ Тест 6: process_chunk (текст → null) — пройден")


# =================================================================
# ТЕСТ 7: ОБРАБОТКА ТАБЛИЧНОГО ЧАНКА (Критерий 11)
# =================================================================

def test_process_table_chunk():
    chunk_data = {
        "content": "| Показатель | Норма | Ед. |\n|---|---|---|\n| Глюкоза | 3.5-5.5 | ммоль/л |",
        "format": "markdown",
        "page_numbers": [42],
        "section_path": "Глава 3"
    }
    records = list(process_chunk("chunk_0001", chunk_data, "test.json"))

    assert len(records) == 1
    rec = records[0]
    assert rec["subject"] == "глюкоза"
    assert rec["reference_range"] == "3.5-5.5"
    assert rec["units"] == "ммоль/л"
    assert rec["predicate"] == "marker_of"
    assert rec["extraction_method"] == "table_parse"
    print("✅ Тест 7: process_chunk (таблица) — пройден")


# =================================================================
# ТЕСТ 8: ОБРАБОТКА JSON-L (Критерий 5)
# =================================================================

def test_process_jsonl_embedded():
    inner = '{"mo_name": "Achromobacter", "guideline": "EUCAST 2026"}'
    chunk_data = {
        "content": inner,
        "format": "json_l",
        "page_numbers": [1],
        "section_path": "ROOT"
    }
    records = list(process_chunk("chunk_0005", chunk_data, "test.json"))

    assert len(records) == 1
    rec = records[0]
    assert rec["subject"] == "achromobacter"
    assert rec["object"] is None
    assert rec["extraction_method"] == "jsonl_embedded_parse"
    assert rec["source_format"] == "text"  # json_l → text
    print("✅ Тест 8: process_chunk (JSON-L) — пройден")


# =================================================================
# ТЕСТ 9: ПУСТОЙ ЧАНК
# =================================================================

def test_process_empty_chunk():
    chunk_data = {"content": "", "format": "text", "page_numbers": [1], "section_path": "ROOT"}
    records = list(process_chunk("chunk_0099", chunk_data, "test.json"))
    assert len(records) == 0
    print("✅ Тест 9: process_chunk (пустой) — пройден")


# =================================================================
# ТЕСТ 10: ВАЛИДАЦИЯ ТОКЕНОВ (Критерий 1)
# =================================================================

def test_is_valid_token():
    assert is_valid_token("Печень") is True
    assert is_valid_token("1.2") is False
    assert is_valid_token(".") is False
    assert is_valid_token("---") is False
    assert is_valid_token("") is False
    assert is_valid_token("the") is False  # стоп-слово
    print("✅ Тест 10: is_valid_token — пройден")


# =================================================================
# ТЕСТ 11: ФИЛЬТРАЦИЯ ЦИФРОВЫХ СТРОК (Критерий 7)
# =================================================================

def test_ignore_numeric_and_punctuation_rows():
    chunk_data = {
        "content": "| 1.2 | . | Глава 1 |\n| Глюкоза | 3.5-5.5 | ммоль/л |",
        "format": "markdown",
        "page_numbers": [42],
        "section_path": "Глава 3"
    }
    records = list(process_chunk("chunk_0001", chunk_data, "test.json"))
    assert len(records) == 1
    assert records[0]["subject"] == "глюкоза"
    print("✅ Тест 11: фильтрация цифровых строк — пройден")


# =================================================================
# ТЕСТ 12: ПРОПУСК СЕКЦИЙ (Критерий 7)
# =================================================================

def test_skip_references_section():
    chunk_data = {
        "content": "Mushtaq, S.; Shah, A. Bovine Mastitis...",
        "format": "text",
        "page_numbers": [14],
        "section_path": "ROOT > References"
    }
    records = list(process_chunk("chunk_0100", chunk_data, "test.json"))
    assert len(records) == 0
    print("✅ Тест 12: пропуск References — пройден")


def test_skip_figure_caption():
    chunk_data = {
        "content": "Figure 1. The structure of liver",
        "format": "text",
        "page_numbers": [10],
        "section_path": "ROOT > Chapter 1"
    }
    records = list(process_chunk("chunk_0200", chunk_data, "test.json"))
    assert len(records) == 0
    print("✅ Тест 12.1: пропуск Figure — пройден")


# =================================================================
# ТЕСТ 13: ДЕДУПЛИКАЦИЯ CONTEXT (Критерий 12)
# =================================================================

def test_deduplicate_context():
    import format_adapter
    format_adapter.SEEN_CONTEXTS = set()  # сброс

    chunk_data_1 = {
        "content": "Печень синтезирует глюкозу",
        "format": "text",
        "page_numbers": [42],
        "section_path": "Глава 3"
    }
    chunk_data_2 = {
        "content": "Печень синтезирует глюкозу",
        "format": "text",
        "page_numbers": [42],
        "section_path": "Глава 3"
    }

    records_1 = list(process_chunk("chunk_0001", chunk_data_1, "test.json"))
    records_2 = list(process_chunk("chunk_0002", chunk_data_2, "test.json"))

    assert len(records_1) == 1
    assert len(records_2) == 0  # дубликат пропущен
    print("✅ Тест 13: дедупликация context — пройден")


# =================================================================
# ТЕСТ 14: ВАЛИДАЦИЯ JSONL (Критерий 8)
# =================================================================

def test_validate_jsonl_line():
    valid_record = {
        "id": "fact_test",
        "format_version": "1.0",
        "source_file": "test.json",
        "context": "test",
        "extraction_method": "text_parse"
    }
    assert validate_jsonl_line(valid_record) is True

    invalid_record = {"id": "fact_test", "format_version": "1.0"}
    assert validate_jsonl_line(invalid_record) is False
    print("✅ Тест 14: validate_jsonl_line — пройден")


# =================================================================
# ТЕСТ 15: OCR QUALITY (Критерий 13)
# =================================================================

def test_estimate_ocr_quality():
    assert estimate_ocr_quality("Normal text without artifacts") == "high"
    assert estimate_ocr_quality("Text with □ and ■ symbols") == "medium"
    assert estimate_ocr_quality("Bad □□□□□□□ text") == "low"
    print("✅ Тест 15: estimate_ocr_quality — пройден")


# =================================================================
# ЗАПУСК ВСЕХ ТЕСТОВ
# =================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("🧪 ЗАПУСК ЮНИТ-ТЕСТОВ format_adapter.py v5.0")
    print("=" * 60)

    tests = [
        # Язык
        test_detect_language_ru,
        test_detect_language_en,
        test_detect_language_mixed_ru,
        test_detect_language_mixed_en,
        test_detect_language_empty,
        # Префиксы
        test_clean_section_prefix,
        test_clean_section_prefix_no_prefix,
        # Предикаты
        test_predicate_synthesizes,
        test_predicate_substrate,
        test_predicate_regulates,
        test_predicate_inhibits,
        test_predicate_default,
        # Таблицы
        test_parse_markdown_with_header,
        test_parse_markdown_without_header,
        test_parse_markdown_skip_figure,
        # Hash-ID
        test_generate_hash_id_unique_by_row,
        test_generate_hash_id_deterministic,
        test_generate_hash_id_unique_by_chunk,
        # Обработка чанков
        test_process_text_chunk,
        test_process_table_chunk,
        test_process_jsonl_embedded,
        test_process_empty_chunk,
        # Валидация
        test_is_valid_token,
        test_ignore_numeric_and_punctuation_rows,
        # Пропуск мусора
        test_skip_references_section,
        test_skip_figure_caption,
        # Дедупликация
        test_deduplicate_context,
        # Валидация JSONL
        test_validate_jsonl_line,
        # OCR
        test_estimate_ocr_quality
    ]

    passed = 0
    failed = 0

    for test in tests:
        try:
            test()
            passed += 1
        except AssertionError as e:
            failed += 1
            print(f"❌ {test.__name__}: {e}")
        except Exception as e:
            failed += 1
            print(f"💥 {test.__name__}: неожиданная ошибка: {e}")

    print("=" * 60)
    print(f"📊 ИТОГО: {passed} пройдено, {failed} провалено")
    print("=" * 60)

    if failed == 0:
        print("🎉 ВСЕ ТЕСТЫ ПРОЙДЕНЫ УСПЕШНО!")
    else:
        print("⚠️ ЕСТЬ ПРОВАЛЕННЫЕ ТЕСТЫ — требуется исправление")