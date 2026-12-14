#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
M0_STRUCT_PARSER — ПРЕПРОЦЕССИНГ СТРУКТУРИРОВАННЫХ ДАННЫХ
Версия: 1.0
Назначение: Превращение списков/таблиц из PDF в атомарные факты с контекстом
Вход: Сырой текст из PDF
Выход: Структурированные факты с метками [STRUCT], [LIST], [TABLE]
"""

import re
from typing import List, Dict, Tuple, Optional
from enum import Enum


class StructureType(Enum):
    """Типы структур данных в PDF"""
    NARRATIVE = "NARRATIVE"   # Связный текст
    LIST = "LIST"             # Маркированные/нумерованные списки
    TABLE = "TABLE"           # Таблицы
    MIXED = "MIXED"           # Смешанный тип


class M0StructParser:
    """
    Парсер структурированных данных из PDF.
    Превращает списки и таблицы в атомарные факты.
    """
    
    def __init__(self):
        # Паттерны для детекции маркеров списков
        self.bullet_patterns = [
            r'^[\s]*[•●◦▪▫‣⁃]\s+',           # маркеры
            r'^[\s]*[\-\*]\s+',               # дефис/звездочка
            r'^[\s]*\d+[\.\)]\s+',            # 1. 2) 3.
            r'^[\s]*[a-zA-Z][\.\)]\s+',       # a. b) c.
            r'^[\s]*[ivxlcdm]+[\.\)]\s+',     # i. ii. iii.
            r'^[\s]*[IVXLCDM]+[\.\)]\s+',     # I. II. III.
        ]
        
        # Паттерны для детекции таблиц
        self.table_patterns = [
            r'\|',                            # pipe-таблицы
            r'\t',                            # табуляция
            r'\+[-+]+\+',                     # ascii-таблицы ( +---+ )
            r'[\s]{3,}[А-ЯA-Z]',              # пробельные отступы
            r'^[\s]*[=]+[\s]*$',              # разделители ===
        ]
        
        # Контекстный буфер (для связности между пунктами)
        self.context_buffer = []
        self.max_context = 5  # храним последние 5 фактов
    
    def detect_structure(self, text: str) -> StructureType:
        """
        Определяет тип структуры текста.
        Анализирует первые 30 строк для принятия решения.
        """
        lines = text.split('\n')[:30]
        if not lines:
            return StructureType.NARRATIVE
        
        bullet_count = 0
        table_count = 0
        total_checked = 0
        
        for line in lines:
            line_stripped = line.strip()
            if not line_stripped or len(line_stripped) < 3:
                continue
            total_checked += 1
            
            # Проверяем маркеры списков
            if any(re.search(p, line) for p in self.bullet_patterns):
                bullet_count += 1
            
            # Проверяем признаки таблиц
            if any(re.search(p, line) for p in self.table_patterns):
                table_count += 1
        
        if total_checked == 0:
            return StructureType.NARRATIVE
        
        bullet_ratio = bullet_count / total_checked
        table_ratio = table_count / total_checked
        
        # Определяем тип
        if bullet_ratio > 0.3 and table_ratio > 0.3:
            return StructureType.MIXED
        elif bullet_ratio > 0.3:
            return StructureType.LIST
        elif table_ratio > 0.3:
            return StructureType.TABLE
        
        return StructureType.NARRATIVE
    
    def parse_list(self, text: str, preserve_context: bool = True) -> List[Dict]:
        """
        Разбивает список на атомарные факты.
        Каждый пункт списка → отдельный факт с контекстом.
        
        Возвращает:
        [
            {
                "fact": "содержание факта",
                "context": "контекст из предыдущих пунктов",
                "position": 0,
                "level": 0,
                "structure_type": "LIST"
            }
        ]
        """
        lines = text.split('\n')
        facts = []
        self.context_buffer = []
        
        # Ищем заголовок списка (первая строка без маркера)
        list_title = ""
        for line in lines[:5]:
            stripped = line.strip()
            if stripped and not any(re.search(p, stripped) for p in self.bullet_patterns):
                if len(stripped) < 100 and ':' in stripped:
                    list_title = stripped
                    break
        
        for idx, line in enumerate(lines):
            cleaned = line.strip()
            if not cleaned or len(cleaned) < 3:
                continue
            
            # Проверяем, является ли строка пунктом списка
            is_bullet = False
            for pattern in self.bullet_patterns:
                if re.search(pattern, line):
                    cleaned = re.sub(pattern, '', cleaned, count=1).strip()
                    is_bullet = True
                    break
            
            if not is_bullet:
                # Если это не пункт списка, но может быть контекстом
                if cleaned and not cleaned.endswith(':'):
                    # Сохраняем как контекст, если не слишком длинное
                    if len(cleaned) < 200:
                        self.context_buffer.append(cleaned)
                        if len(self.context_buffer) > self.max_context:
                            self.context_buffer = self.context_buffer[-self.max_context:]
                continue
            
            if not cleaned:
                continue
            
            # Определяем уровень вложенности (по пробелам)
            indent = len(line) - len(line.lstrip())
            level = indent // 2
            
            # Строим контекст
            context_parts = []
            if list_title:
                context_parts.append(list_title)
            if preserve_context and self.context_buffer:
                context_parts.extend(self.context_buffer[-self.max_context:])
            
            # Добавляем структуру пункта (если есть подпункты)
            full_fact = cleaned
            
            fact_obj = {
                "fact": full_fact,
                "context": " | ".join(context_parts) if context_parts else "",
                "position": idx,
                "level": level,
                "structure_type": "LIST",
                "raw_line": line
            }
            
            facts.append(fact_obj)
            
            # Обновляем контекстный буфер
            if preserve_context:
                self.context_buffer.append(cleaned)
                if len(self.context_buffer) > self.max_context:
                    self.context_buffer = self.context_buffer[-self.max_context:]
        
        return facts
    
    def parse_table(self, text: str) -> List[Dict]:
        """
        Конвертирует таблицу в факты вида "Параметр [колонка] = [значение]".
        Поддерживает pipe-таблицы и табулированные.
        """
        lines = text.split('\n')
        facts = []
        
        # Определяем разделитель
        if '\t' in text:
            separator = '\t'
        elif '|' in text:
            separator = '|'
        else:
            # Пробуем определить по пробелам
            for line in lines:
                if line.strip() and len(line.split()) > 3:
                    # Проверяем, есть ли колонки через множественные пробелы
                    parts = re.split(r'\s{2,}', line.strip())
                    if len(parts) >= 2:
                        # Используем пробелы как разделитель
                        separator = 'multi_space'
                        break
            else:
                return []  # Не удалось определить таблицу
        
        # Извлекаем строки таблицы
        table_rows = []
        for line in lines:
            stripped = line.strip()
            if not stripped or len(stripped) < 3:
                continue
            
            # Пропускаем разделители (---+---)
            if re.match(r'^[\s]*[-+|]+[\s]*$', stripped):
                continue
            if re.match(r'^[\s]*[=]+[\s]*$', stripped):
                continue
            
            if separator == 'multi_space':
                parts = re.split(r'\s{2,}', stripped)
                parts = [p.strip() for p in parts if p.strip()]
            elif separator == '\t':
                parts = [p.strip() for p in stripped.split('\t') if p.strip()]
            else:  # '|'
                parts = [p.strip() for p in stripped.split('|') if p.strip()]
            
            if parts:
                table_rows.append(parts)
        
        if len(table_rows) < 2:
            return []
        
        # Определяем заголовки (первая строка, если все части содержат буквы)
        headers = []
        start_row = 0
        if table_rows:
            first_row = table_rows[0]
            # Если все элементы первой строки — буквенные и нет цифр → это заголовок
            is_header = all(
                any(c.isalpha() for c in part) and not re.search(r'\d', part)
                for part in first_row if part
            )
            if is_header and len(first_row) >= 2:
                headers = first_row
                start_row = 1
        
        # Если заголовков нет — генерируем
        if not headers:
            max_cols = max(len(row) for row in table_rows)
            headers = [f"Column_{i+1}" for i in range(max_cols)]
        
        # Генерируем факты из строк
        for row_idx, row in enumerate(table_rows[start_row:], start=1):
            # Нормализуем длину строки
            while len(row) < len(headers):
                row.append("")
            
            for col_idx, value in enumerate(row):
                if value and value.strip() and len(value.strip()) > 2:
                    header = headers[col_idx] if col_idx < len(headers) else f"Column_{col_idx+1}"
                    fact_text = f"Параметр '{header}' = {value.strip()}"
                    
                    fact_obj = {
                        "fact": fact_text,
                        "context": f"Таблица: {', '.join(headers)}",
                        "position": row_idx,
                        "level": 0,
                        "structure_type": "TABLE",
                        "metadata": {
                            "row": row_idx,
                            "column": header,
                            "value": value.strip()
                        }
                    }
                    facts.append(fact_obj)
        
        return facts
    
    def process_mixed(self, text: str) -> List[Dict]:
        """
        Обрабатывает смешанный контент.
        Сначала пробует как таблицу, затем как список.
        """
        table_facts = self.parse_table(text)
        if table_facts:
            return table_facts
        
        list_facts = self.parse_list(text)
        if list_facts:
            return list_facts
        
        # Если ничего не вышло — возвращаем как есть
        return [{
            "fact": text.strip(),
            "context": "",
            "position": 0,
            "level": 0,
            "structure_type": "NARRATIVE"
        }]
    
    def process(self, text: str) -> Tuple[StructureType, List[Dict]]:
        """
        Главный метод обработки.
        Определяет тип структуры и парсит соответственно.
        
        Возвращает:
            (StructureType, List[Dict]) — тип структуры и список фактов
        """
        if not text or not text.strip():
            return StructureType.NARRATIVE, []
        
        struct_type = self.detect_structure(text)
        
        if struct_type == StructureType.LIST:
            facts = self.parse_list(text)
        elif struct_type == StructureType.TABLE:
            facts = self.parse_table(text)
        elif struct_type == StructureType.MIXED:
            facts = self.process_mixed(text)
        else:
            # NARRATIVE — возвращаем как есть
            facts = [{
                "fact": text.strip(),
                "context": "",
                "position": 0,
                "level": 0,
                "structure_type": "NARRATIVE"
            }]
        
        return struct_type, facts


# ============================================================
# УПРОЩЁННЫЙ ИНТЕРФЕЙС (для вызова из processor_liver.py)
# ============================================================

def parse_structured_text(text: str) -> List[str]:
    """
    Упрощённый интерфейс: принимает текст, возвращает список фактов (строк).
    Используется для быстрой интеграции.
    """
    parser = M0StructParser()
    _, facts = parser.process(text)
    return [f["fact"] for f in facts if f["fact"]]


def parse_with_context(text: str) -> List[Dict]:
    """
    Возвращает факты с полным контекстом для M1_CLASSIFY.
    """
    parser = M0StructParser()
    _, facts = parser.process(text)
    return facts


def detect_structure_type(text: str) -> str:
    """
    Определяет тип структуры текста.
    Возвращает: "NARRATIVE", "LIST", "TABLE", "MIXED"
    """
    parser = M0StructParser()
    struct_type = parser.detect_structure(text)
    return struct_type.value


# ============================================================
# ТЕСТОВЫЙ БЛОК (для проверки работы парсера)
# ============================================================

if __name__ == "__main__":
    print("=" * 60)
    print("M0_STRUCT_PARSER — ТЕСТОВЫЙ ЗАПУСК")
    print("=" * 60)
    
    parser = M0StructParser()
    
    # Тест 1: Список
    test_list = """
    Функции печени:
    - Детоксикация аммиака через цикл мочевины
    - Синтез белков плазмы (альбумин, фибриноген)
    - Глюконеогенез из лактата и пропионата
    """
    
    print("\n📋 ТЕСТ 1: СПИСОК")
    struct_type, facts = parser.process(test_list)
    print(f"Тип структуры: {struct_type.value}")
    print(f"Фактов: {len(facts)}")
    for f in facts:
        print(f"   [LIST] {f['fact']}")
        if f['context']:
            print(f"      контекст: {f['context'][:80]}...")
    
    # Тест 2: Таблица
    test_table = """
    Показатель    Норма    Отклонение
    Глюкоза       2.5-4.0  ↓ 2.1
    BHB           0.5-1.2  ↑ 2.8
    NEFA          0.2-0.6  ↑ 1.2
    """
    
    print("\n📋 ТЕСТ 2: ТАБЛИЦА")
    struct_type, facts = parser.process(test_table)
    print(f"Тип структуры: {struct_type.value}")
    print(f"Фактов: {len(facts)}")
    for f in facts:
        print(f"   [TABLE] {f['fact']}")
    
    # Тест 3: Нарратив
    test_narrative = """
    Печень является центральным органом метаболизма у крупного рогатого скота.
    Она осуществляет синтез альбумина и факторов свёртывания крови.
    """
    
    print("\n📋 ТЕСТ 3: НАРРАТИВ")
    struct_type, facts = parser.process(test_narrative)
    print(f"Тип структуры: {struct_type.value}")
    print(f"Фактов: {len(facts)}")
    for f in facts:
        print(f"   [NARRATIVE] {f['fact'][:80]}...")
    
    print("\n✅ Тесты завершены")