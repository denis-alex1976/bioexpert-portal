# filter_manager.py (v1.6_ONTOLOGY_FIXED)
"""
Единая точка управления самообучаемыми фильтрами.
RAM-резидентность, Thread-Safety, Тезаурус (русский канон), Онтология.
Автозапуск Эволюционера при evolution_score >= 150.

Исправления v1.6:
- _load_ontology() — загрузка из ключа "entities" (dict или list)
- Чистка служебных ключей (_audit, _meta и т.д.)
- is_known_entity() — через тезаурус + стем-фолбэк

Используется: M0, M1, M1.5, M2, M3, M4, M5, knowledge_evolver_core
"""

import json
import re
import shutil
import threading
from pathlib import Path
from datetime import datetime, UTC
from typing import Set, Dict, List, Tuple, Optional, Any

from stemmer_light import stem, stem_phrase_set


class FilterManager:
    """
    Единый диспетчер памяти (Global In-Memory Gate).
    
    Принципы:
    - RAM-резидентность: база загружается один раз в память
    - Thread-Safety: все операции под Lock
    - Тезаурус: синонимы стягиваются к русскому каноническому ID
    - Онтология: проверка известных сущностей
    - Самообучение: отклонения записываются в базу
    - Версионирование: атомарный бэкап
    - Автоэволюция: LLM-правила при пороге 150
    - Защита от рекурсии: _is_evolving флаг
    - Валидация: только чистые слова
    - Мониторинг: health_check()
    """

    EVOLUTION_THRESHOLD = 150.0
    MAX_LEARNED_STOP_WORDS = 30000
    MAX_FORBIDDEN_PAIRS = 500
    VALID_WORD_PATTERN = re.compile(r'^[а-яёa-z\-]+$', re.IGNORECASE)

    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = base_dir or Path(__file__).parent.resolve()
        self.hub_path = self.base_dir / "knowledge_hub.json"
        self.backup_dir = self.base_dir / "learned" / "backup"
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.error_log_path = self.base_dir / "evolver_errors.log"
        
        self.lock = threading.Lock()
        self._is_evolving = False
        
        # База знаний
        self.learned_stop_words: Set[str] = set()
        self.forbidden_pairs: Set[Tuple[str, str]] = set()
        self.table_masks: Set[str] = set()
        self.weak_edges: Set[Tuple[str, str, str]] = set()
        self.unmatched_edges: Set[Tuple[str, str]] = set()
        
        # Тезаурус синонимов
        self.synonyms: Dict[str, str] = {}
        
        # Онтология
        self.ontology_entities: Set[str] = set()
        
        # Статистика
        self.stats = {
            "total_rejections": 0,
            "evolution_score": 0.0,
            "evolution_runs": 0,
            "last_updated": None
        }
        
        # Загрузка
        self._load_hub()
        self._load_synonyms()
        self._load_ontology()
    
    # ========== ВАЛИДАЦИЯ ==========
    
    def _is_valid_word(self, word: str) -> bool:
        """Проверяет, что слово содержит только буквы и дефис, длина >= 4."""
        if not word or len(word) < 4:
            return False
        return bool(self.VALID_WORD_PATTERN.match(word))
    
    def _clean_stop_words(self):
        """Удаляет мусорные слова из learned_stop_words."""
        self.learned_stop_words = {
            w for w in self.learned_stop_words 
            if self._is_valid_word(w)
        }
    
    # ========== ЗАГРУЗКА ==========
    
    def _load_hub(self):
        """Загружает knowledge_hub.json в RAM с валидацией структуры."""
        if not self.hub_path.exists():
            return
        
        try:
            with open(self.hub_path, "r", encoding="utf-8") as f:
                hub = json.load(f)
            
            # Валидация типов
            raw_stop_words = hub.get("learned_stop_words", [])
            if isinstance(raw_stop_words, list):
                self.learned_stop_words = set(raw_stop_words)
            else:
                self.learned_stop_words = set()
            
            raw_pairs = hub.get("forbidden_pairs", [])
            if isinstance(raw_pairs, list):
                self.forbidden_pairs = set()
                for p in raw_pairs:
                    if isinstance(p, (list, tuple)) and len(p) == 2:
                        self.forbidden_pairs.add((str(p[0]), str(p[1])))
            else:
                self.forbidden_pairs = set()
            
            raw_masks = hub.get("table_masks", [])
            if isinstance(raw_masks, list):
                self.table_masks = set(raw_masks)
            else:
                self.table_masks = set()
            
            raw_weak = hub.get("weak_edges", [])
            if isinstance(raw_weak, list):
                self.weak_edges = set()
                for e in raw_weak:
                    if isinstance(e, (list, tuple)) and len(e) == 3:
                        self.weak_edges.add((str(e[0]), str(e[1]), str(e[2])))
            else:
                self.weak_edges = set()
            
            raw_unmatched = hub.get("unmatched_edges", [])
            if isinstance(raw_unmatched, list):
                self.unmatched_edges = set()
                for e in raw_unmatched:
                    if isinstance(e, (list, tuple)) and len(e) == 2:
                        self.unmatched_edges.add((str(e[0]), str(e[1])))
            else:
                self.unmatched_edges = set()
            
            # Статистика — с .get() и сбросом score
            raw_stats = hub.get("stats", {})
            if isinstance(raw_stats, dict):
                self.stats["total_rejections"] = raw_stats.get("total_rejections", 0)
                self.stats["evolution_score"] = 0.0  # ВСЕГДА сбрасываем при загрузке
                self.stats["evolution_runs"] = raw_stats.get("evolution_runs", 0)
                self.stats["last_updated"] = raw_stats.get("last_updated")
            
            # Чистка после загрузки
            self._clean_stop_words()
            
        except Exception as e:
            print(f"[FilterManager] Ошибка загрузки: {e}")
    
    def _load_synonyms(self):
        """Загружает тезаурус синонимов (двуязычный, канон — русский)."""
        self.synonyms = {
            # Мочевина
            "карбамид": "мочевина",
            "urea": "мочевина",
            "carbamide": "мочевина",
            # Аминотрансферазы
            "аст": "аминотрансфераза",
            "ast": "аминотрансфераза",
            "aminotransferase": "аминотрансфераза",
            "трансаминаза": "аминотрансфераза",
            "transaminase": "аминотрансфераза",
            "алт": "аланинаминотрансфераза",
            "alt": "аланинаминотрансфераза",
            "alanine aminotransferase": "аланинаминотрансфераза",
            "аспартатаминотрансфераза": "аспартатаминотрансфераза",
            "aspartate aminotransferase": "аспартатаминотрансфераза",
            # Липиды
            "триглицерид": "триацилглицерол",
            "таг": "триацилглицерол",
            "триацилглицерин": "триацилглицерол",
            "triglyceride": "триацилглицерол",
            "triacylglycerol": "триацилглицерол",
            # Витамины
            "токоферол": "витамин е",
            "tocopherol": "витамин е",
            "витамин e": "витамин е",
            "vitamin e": "витамин е",
            "ретинол": "витамин а",
            "retinol": "витамин а",
            "витамин a": "витамин а",
            "vitamin a": "витамин а",
            "кобаламин": "витамин b12",
            "cobalamin": "витамин b12",
            "vitamin b12": "витамин b12",
            # Углеводы
            "декстроза": "глюкоза",
            "dextrose": "глюкоза",
            "glucose": "глюкоза",
            # Гем
            "гем": "гемм",
            "heme": "гемм",
            "heam": "гемм",
            # Белки крови
            "гемоглобин": "гемоглобин",
            "haemoglobin": "гемоглобин",
            "hemoglobin": "гемоглобин",
            # Гормоны
            "гидрокортизон": "кортизол",
            "hydrocortisone": "кортизол",
            "cortisol": "кортизол",
            "адреналин": "адреналин",
            "эпинефрин": "адреналин",
            "adrenaline": "адреналин",
            "epinephrine": "адреналин",
            "норадреналин": "норадреналин",
            "noradrenaline": "норадреналин",
            "norepinephrine": "норадреналин",
        }
        
        syn_path = self.base_dir / "synonyms.json"
        if syn_path.exists():
            try:
                with open(syn_path, "r", encoding="utf-8") as f:
                    extra = json.load(f)
                if isinstance(extra, dict):
                    self.synonyms.update(extra)
            except Exception:
                pass
    
    def _load_ontology(self):
        """Загружает онтологию сущностей из ключа 'entities'."""
        ont_path = self.base_dir / "ontology_entities.json"
        if ont_path.exists():
            try:
                with open(ont_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                if isinstance(data, dict):
                    entities_dict = data.get("entities", {})
                    if isinstance(entities_dict, dict):
                        self.ontology_entities = {
                            str(k).lower().strip() 
                            for k in entities_dict.keys()
                        }
                    elif isinstance(entities_dict, list):
                        self.ontology_entities = {
                            str(e).lower().strip() 
                            for e in entities_dict
                        }
                    else:
                        self.ontology_entities = set()
                elif isinstance(data, list):
                    self.ontology_entities = {
                        str(e).lower().strip() 
                        for e in data
                    }
                
                # Чистка от служебных ключей
                self.ontology_entities = {
                    e for e in self.ontology_entities 
                    if e and not e.startswith("_") and len(e) >= 2
                }
                
            except Exception:
                pass
    
    # ========== МЕТОДЫ ПРОВЕРКИ ==========
    
    def check_stop_word(self, text: str) -> bool:
        with self.lock:
            if text.lower().strip() in self.learned_stop_words:
                return True
            stemmed = stem(text)
            if stemmed in self.learned_stop_words:
                return True
            return False
    
    def check_forbidden_pair(self, src: str, tgt: str) -> bool:
        with self.lock:
            pair = (src.lower().strip(), tgt.lower().strip())
            rev_pair = (tgt.lower().strip(), src.lower().strip())
            return pair in self.forbidden_pairs or rev_pair in self.forbidden_pairs
    
    def check_table_mask(self, text: str) -> bool:
        with self.lock:
            for mask in self.table_masks:
                if mask in text:
                    return True
            return False
    
    def check_weak_edge(self, src: str, tgt: str, pred: str) -> bool:
        with self.lock:
            edge = (src.lower().strip(), tgt.lower().strip(), pred.lower().strip())
            return edge in self.weak_edges
    
    # ========== МЕТОДЫ ОБУЧЕНИЯ ==========
    
    def log_rejection(self, module: str, item: Any, reason: str):
        with self.lock:
            if reason == "stop_word":
                text = str(item).lower().strip()
                # Валидация: только чистые слова
                if self._is_valid_word(text):
                    self.learned_stop_words.add(text)
                
                stems = stem_phrase_set(text)
                for s in stems:
                    if self._is_valid_word(s):
                        self.learned_stop_words.add(s)
                
                # Лимит
                if len(self.learned_stop_words) >= self.MAX_LEARNED_STOP_WORDS:
                    self.learned_stop_words.clear()
                
                self.stats["evolution_score"] += 1.0
                
            elif reason == "forbidden_pair":
                if isinstance(item, (tuple, list)) and len(item) == 2:
                    src = str(item[0]).lower().strip()
                    tgt = str(item[1]).lower().strip()
                    self.forbidden_pairs.add((src, tgt))
                    
                    # Лимит
                    if len(self.forbidden_pairs) >= self.MAX_FORBIDDEN_PAIRS:
                        self.forbidden_pairs.clear()
                    
                    self.stats["evolution_score"] += 2.0
                    
            elif reason == "table_mask":
                self.table_masks.add(str(item))
                self.stats["evolution_score"] += 1.5
                
            elif reason == "weak_edge":
                if isinstance(item, (tuple, list)) and len(item) == 3:
                    src = str(item[0]).lower().strip()
                    tgt = str(item[1]).lower().strip()
                    pred = str(item[2]).lower().strip()
                    self.weak_edges.add((src, tgt, pred))
                    self.stats["evolution_score"] += 3.0
                    
            elif reason == "unmatched":
                if isinstance(item, (tuple, list)) and len(item) == 2:
                    src = str(item[0]).lower().strip()
                    tgt = str(item[1]).lower().strip()
                    self.unmatched_edges.add((src, tgt))
                    self.stats["evolution_score"] += 1.0
            
            self.stats["total_rejections"] += 1
            self.stats["last_updated"] = datetime.now(UTC).isoformat()
    
    # ========== ТЕЗАУРУС ==========
    
    def resolve_synonym(self, name: str) -> str:
        key = name.lower().strip()
        return self.synonyms.get(key, name)
    
    def add_synonym(self, alias: str, canonical: str):
        with self.lock:
            self.synonyms[alias.lower().strip()] = canonical.lower().strip()
    
    # ========== ОНТОЛОГИЯ ==========
    
    def is_known_entity(self, name: str) -> bool:
        if not name:
            return False
        # Канонизация через тезаурус
        name_canon = self.resolve_synonym(name.lower().strip())
        if name_canon in self.ontology_entities:
            return True
        # Fallback: проверка по стемму
        name_stem = stem(name_canon)
        for entity in self.ontology_entities:
            if stem(entity) == name_stem:
                return True
        return False
    
    # ========== МОНИТОРИНГ ==========
    
    def health_check(self) -> Dict:
        """Проверяет здоровье базы."""
        with self.lock:
            total_words = len(self.learned_stop_words)
            avg_length = (
                sum(len(w) for w in self.learned_stop_words) / total_words 
                if total_words > 0 else 0
            )
            invalid_words = sum(
                1 for w in self.learned_stop_words 
                if not self._is_valid_word(w)
            )
            
            return {
                "learned_stop_words": total_words,
                "forbidden_pairs": len(self.forbidden_pairs),
                "table_masks": len(self.table_masks),
                "weak_edges": len(self.weak_edges),
                "unmatched_edges": len(self.unmatched_edges),
                "avg_word_length": round(avg_length, 2),
                "invalid_words": invalid_words,
                "total_rejections": self.stats.get("total_rejections", 0),
                "evolution_score": self.stats.get("evolution_score", 0),
                "evolution_runs": self.stats.get("evolution_runs", 0),
                "should_evolve": (
                    not self._is_evolving and
                    self.stats.get("evolution_score", 0) >= self.EVOLUTION_THRESHOLD
                )
            }
    
    # ========== ЛОГИРОВАНИЕ ==========
    
    def _log_evolver_error(self, error: str):
        """Записывает ошибку эволюционера в лог."""
        try:
            with open(self.error_log_path, "a", encoding="utf-8") as f:
                f.write(f"{datetime.now(UTC).isoformat()}: {error}\n")
        except Exception:
            pass
    
    # ========== СОХРАНЕНИЕ + АВТОЭВОЛЮЦИЯ ==========
    
    def _write_hub_to_disk(self):
        """Внутренний метод: атомарная запись hub на диск (после чистки)."""
        self._clean_stop_words()  # Авто-чистка перед сохранением
        
        hub = {
            "learned_stop_words": sorted(self.learned_stop_words),
            "forbidden_pairs": [list(p) for p in self.forbidden_pairs],
            "table_masks": sorted(self.table_masks),
            "weak_edges": [list(e) for e in self.weak_edges],
            "unmatched_edges": [list(e) for e in self.unmatched_edges],
            "stats": self.stats
        }
        tmp_path = self.hub_path.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(hub, f, ensure_ascii=False, indent=2)
        tmp_path.replace(self.hub_path)
    
    def save(self):
        """Атомарное сохранение + автозапуск Эволюционера при пороге (с защитой от рекурсии)."""
        with self.lock:
            if self.hub_path.exists():
                version = len(list(self.backup_dir.glob("knowledge_hub.v*.json"))) + 1
                backup_path = self.backup_dir / f"knowledge_hub.v{version:03d}.json"
                try:
                    shutil.copy2(self.hub_path, backup_path)
                except Exception:
                    pass
            
            self._write_hub_to_disk()
            
            should_evolve = (
                not self._is_evolving and
                self.stats.get("evolution_score", 0) >= self.EVOLUTION_THRESHOLD
            )
            
            if should_evolve:
                self._is_evolving = True
        
        # Запуск вне lock
        if should_evolve:
            print(f"\n[EVOLVER] Порог {self.EVOLUTION_THRESHOLD} достигнут (score={self.stats['evolution_score']:.1f}). Запуск...")
            try:
                from knowledge_evolver_core import KnowledgeEvolver
                evolver = KnowledgeEvolver()
                result = evolver.analyze_and_evolve()
                
                if result.get("status") == "EVOLVED":
                    accepted = len(result.get("accepted_rules", []))
                    rejected = len(result.get("rejected_rules", []))
                    print(f"[EVOLVER] Принято: {accepted}, отклонено: {rejected}")
                    
                    with self.lock:
                        self.stats["evolution_score"] = 0.0
                        self.stats["evolution_runs"] = self.stats.get("evolution_runs", 0) + 1
                        self.stats["last_updated"] = datetime.now(UTC).isoformat()
                        self._write_hub_to_disk()
                    print("[EVOLVER] Счётчик сброшен. База обновлена.")
                elif result.get("status") == "SKIPPED":
                    print(f"[EVOLVER] Пропущен: {result.get('reason')}")
                else:
                    print(f"[EVOLVER] Ошибка: {result.get('reason')}")
            except Exception as e:
                error_msg = f"Критическая ошибка: {e}"
                print(f"[EVOLVER] {error_msg}")
                self._log_evolver_error(error_msg)
            finally:
                with self.lock:
                    self._is_evolving = False
    
    # ========== СТАТИСТИКА ==========
    
    def get_stats(self) -> Dict:
        with self.lock:
            return {
                "learned_stop_words": len(self.learned_stop_words),
                "forbidden_pairs": len(self.forbidden_pairs),
                "table_masks": len(self.table_masks),
                "weak_edges": len(self.weak_edges),
                "unmatched_edges": len(self.unmatched_edges),
                "total_rejections": self.stats.get("total_rejections", 0),
                "evolution_score": self.stats.get("evolution_score", 0),
                "evolution_runs": self.stats.get("evolution_runs", 0),
                "evolution_threshold": self.EVOLUTION_THRESHOLD,
                "should_evolve": (
                    not self._is_evolving and
                    self.stats.get("evolution_score", 0) >= self.EVOLUTION_THRESHOLD
                )
            }


# ========== СИНГЛТОН ==========

_instance = None
_instance_lock = threading.Lock()


def get_filter_manager() -> FilterManager:
    global _instance
    with _instance_lock:
        if _instance is None:
            _instance = FilterManager()
        return _instance


if __name__ == "__main__":
    fm = get_filter_manager()
    stats = fm.get_stats()
    health = fm.health_check()
    
    print("=== FILTER MANAGER v1.6 (ONTOLOGY FIXED) ===")
    print(f"  Стоп-слов: {stats['learned_stop_words']}")
    print(f"  Запрещённых пар: {stats['forbidden_pairs']}")
    print(f"  Табличных масок: {stats['table_masks']}")
    print(f"  Слабых рёбер: {stats['weak_edges']}")
    print(f"  Онтология: {stats.get('ontology_size', len(fm.ontology_entities))}")
    print(f"  Эволюционный счёт: {stats['evolution_score']}/{stats['evolution_threshold']}")
    print(f"  Запусков эволюционера: {stats['evolution_runs']}")
    print(f"  Нужен запуск Эволюционера: {stats['should_evolve']}")
    
    print(f"\n  Здоровье базы:")
    print(f"    Средняя длина слова: {health['avg_word_length']}")
    print(f"    Невалидных слов: {health['invalid_words']}")
    
    print(f"\n  resolve_synonym('карбамид') = {fm.resolve_synonym('карбамид')}")
    print(f"  resolve_synonym('urea') = {fm.resolve_synonym('urea')}")
    print(f"  resolve_synonym('аст') = {fm.resolve_synonym('аст')}")
    print(f"  resolve_synonym('ast') = {fm.resolve_synonym('ast')}")
    print(f"  resolve_synonym('glucose') = {fm.resolve_synonym('glucose')}")
    print(f"  resolve_synonym('гемоглобин') = {fm.resolve_synonym('гемоглобин')}")
    
    print(f"\n  is_known_entity('глюкоза') = {fm.is_known_entity('глюкоза')}")
    print(f"  is_known_entity('карбамид') = {fm.is_known_entity('карбамид')}")
    print(f"  is_known_entity('сенаж') = {fm.is_known_entity('сенаж')}")