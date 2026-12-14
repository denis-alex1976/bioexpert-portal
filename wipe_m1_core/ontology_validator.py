# ontology_validator.py (v4.2_ATOMIC_RETRY)
import json
import re
import sys
import io
import os
import time
import logging
from pathlib import Path
from functools import lru_cache
from typing import Optional, Tuple, Dict, Any, List
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

def setup_logging(base_dir: Path) -> logging.Logger:
    logger = logging.getLogger()
    
    # Если handler уже добавлен — не дублировать
    if logger.handlers:
        return logger
    
    log_file = base_dir / "ontology_validator.log"
    logging.basicConfig(
        filename=str(log_file),
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(message)s',
        encoding='utf-8'
    )
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    logger.addHandler(console_handler)
    return logger

def clean_name(name: str) -> str:
    n = str(name).lower().strip()
    n = re.sub(r'[^\w\sа-яё0-9-]', ' ', n, flags=re.IGNORECASE)
    return " ".join(n.split())

class OntologyValidator:
    def __init__(self, base_dir: Path, pending_threshold: int = 20):
        self.base_dir = base_dir
        self.ontology_path = base_dir / "ontology_entities.json"
        self.pending_threshold = pending_threshold
        self.logger = setup_logging(base_dir)
        self.ontology = self.load_ontology()
        self.ontology_mtime = self.get_file_mtime()
        self.predicate_registry = self.load_predicate_registry()
        self.direction_rules = self.load_direction_rules()
        self.cache_hits = 0
        self.cache_misses = 0
        self.pending_updates = {}
        self.warm_up_cache()
    
    def get_file_mtime(self) -> Optional[float]:
        try:
            if self.ontology_path.exists():
                return self.ontology_path.stat().st_mtime
        except Exception:
            pass
        return None

    def warm_up_cache(self, common_terms: List[str] = None) -> None:
        """Прогрев кеша частыми терминами."""
        if common_terms is None:
            common_terms = [
                "глюкоза", "печень", "билирубин", "альбумин", "мочевина",
                "аммиак", "инсулин", "гликоген", "холестерин", "триглицериды",
                "glucose", "liver", "bilirubin", "albumin", "urea"
            ]
        for term in common_terms:
            self.find_canonical(term)
        self.logger.info(f"Кеш прогрет: {len(common_terms)} терминов")
    
    def check_ontology_changed(self) -> bool:
        current_mtime = self.get_file_mtime()
        if current_mtime is not None and self.ontology_mtime is not None:
            if current_mtime > self.ontology_mtime:
                return True
        return False
    
    def load_ontology(self) -> Dict:
        path = self.ontology_path
        if not path.exists():
            self.logger.error(f"Онтология не найдена: {path.name}")
            return {"entities": {}}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.logger.info(f"Онтология загружена: {len(data.get('entities', {}))} сущностей")
            return data
        except json.JSONDecodeError as e:
            self.logger.error(f"Онтология повреждена: {e}")
            return {"entities": {}}
    
    def load_predicate_registry(self) -> Dict:
        path = self.base_dir / "predicates_registry.json"
        if not path.exists():
            self.logger.warning("Реестр предикатов не найден")
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            all_predicates = {}
            for group in ["core_predicates", "extended_predicates", "auto_discovered"]:
                for canonical, meta in data.get(group, {}).items():
                    all_predicates[canonical] = meta
                    for syn in meta.get("synonyms", []):
                        all_predicates[syn.lower()] = {**meta, "canonical": canonical}
            self.logger.info(f"Реестр предикатов загружен: {len(all_predicates)} записей")
            return all_predicates
        except json.JSONDecodeError:
            self.logger.error("Реестр предикатов повреждён")
            return {}
    
    def load_direction_rules(self) -> Dict:
        if self.predicate_registry:
            rules = {}
            for pred, meta in self.predicate_registry.items():
                if "allowed_source_levels" in meta or "allowed_target_levels" in meta:
                    rules[pred] = {
                        "allowed_source_levels": meta.get("allowed_source_levels", []),
                        "allowed_target_levels": meta.get("allowed_target_levels", [])
                    }
            if rules:
                self.logger.info(f"Правила из реестра: {len(rules)} предикатов")
                return {"rules": rules}
        path = self.base_dir / "predicate_direction_rules.json"
        if not path.exists():
            self.logger.warning("Правила направления не найдены")
            return {"rules": {}}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.logger.info(f"Правила из файла: {len(data.get('rules', {}))} предикатов")
            return data
        except json.JSONDecodeError:
            self.logger.error("Правила направления повреждены")
            return {"rules": {}}
    
    def reload_ontology(self) -> None:
        self.save_pending()
        self.ontology = self.load_ontology()
        self.ontology_mtime = self.get_file_mtime()
        self.predicate_registry = self.load_predicate_registry()
        self.direction_rules = self.load_direction_rules()
        self.invalidate_cache()
        self.logger.info("Онтология и реестр перезагружены, кеш очищен")
    
    def invalidate_cache(self) -> None:
        self.save_pending()
        self.get_stem.cache_clear()
        self.find_canonical.cache_clear()
        self.validate_subject.cache_clear()
        self.validate_edge.cache_clear()
        self.logger.info("Кеш валидатора очищен")
    
    def reload_cache(self) -> None:
        self.invalidate_cache()
    
    @lru_cache(maxsize=10000)
    def get_stem(self, text: str) -> str:
        w = str(text).lower().strip()
        if len(w) < 4:
            return w
        w = re.sub(r'(ами|ями|ом|ем|ах|ях|ов|ев|еи|ии|ою|ею|а|я|о|е|у|ю|ы|и|ь)$', '', w)
        if re.search(r'[a-z]', w):
            w = re.sub(r'(ing|tion|sion|ment|ness|ed|es|ies|s)$', '', w)
        return w.strip()
    
    @lru_cache(maxsize=10000)
    def find_canonical(self, name: str) -> Tuple[Optional[str], Optional[str]]:
        name_clean = clean_name(name)
        name_stem = self.get_stem(name_clean)
        if len(name_stem) < 2:
            return None, None
        entities = self.ontology.get("entities", {})
        for canonical, meta in entities.items():
            canonical_clean = clean_name(canonical)
            if name_clean == canonical_clean:
                self.cache_hits += 1
                return canonical, meta.get("level", "molecular")
        for canonical, meta in entities.items():
            canonical_clean = clean_name(canonical)
            canonical_stem = self.get_stem(canonical_clean)
            if len(canonical_stem) < 2:
                continue
            if name_stem in canonical_stem or canonical_stem in name_stem:
                self.cache_hits += 1
                return canonical, meta.get("level", "molecular")
        for canonical, meta in entities.items():
            synonyms = meta.get("synonyms", {})
            if isinstance(synonyms, dict):
                for lang in ["ru", "en"]:
                    for synonym in synonyms.get(lang, []):
                        syn_value = synonym.get("value", "") if isinstance(synonym, dict) else str(synonym)
                        syn_clean = clean_name(syn_value)
                        syn_stem = self.get_stem(syn_clean)
                        if len(syn_stem) < 2:
                            continue
                        if name_stem in syn_stem or syn_stem in name_stem:
                            self.cache_hits += 1
                            return canonical, meta.get("level", "molecular")
            elif isinstance(synonyms, list):
                for synonym in synonyms:
                    syn_value = str(synonym)
                    syn_clean = clean_name(syn_value)
                    syn_stem = self.get_stem(syn_clean)
                    if len(syn_stem) < 2:
                        continue
                    if name_stem in syn_stem or syn_stem in name_stem:
                        self.cache_hits += 1
                        return canonical, meta.get("level", "molecular")
        self.cache_misses += 1
        return None, None
    
    @lru_cache(maxsize=10000)
    def validate_subject(self, name: str) -> Tuple[bool, Optional[str], Optional[str]]:
        canonical, level = self.find_canonical(name)
        if canonical:
            return True, canonical, level
        return False, None, None
    
    @lru_cache(maxsize=10000)
    def validate_edge(self, source: str, target: str, predicate: str) -> Tuple[bool, str]:
        src_clean = clean_name(source)
        tgt_clean = clean_name(target)
        pred = clean_name(predicate)
        if src_clean == tgt_clean:
            return False, "Тавтология (self-loop)"
        canonical_src, src_level = self.find_canonical(source)
        canonical_tgt, tgt_level = self.find_canonical(target)
        if not canonical_src:
            return False, f"Источник [{source}] отсутствует в онтологии"
        if not canonical_tgt:
            return False, f"Цель [{target}] отсутствует в онтологии"
        if pred in self.predicate_registry:
            meta = self.predicate_registry[pred]
            allowed_src = meta.get("allowed_source_levels", [])
            allowed_tgt = meta.get("allowed_target_levels", [])
            if allowed_src and src_level not in allowed_src:
                return False, f"Предикат [{pred}] запрещает источник уровня [{src_level}]"
            if allowed_tgt and tgt_level not in allowed_tgt:
                return False, f"Предикат [{pred}] запрещает цель уровня [{tgt_level}]"
            return True, (canonical_src, canonical_tgt, pred)
        rules = self.direction_rules.get("rules", {})
        if pred in rules:
            rule = rules[pred]
            allowed_src = rule.get("allowed_source_levels", [])
            allowed_tgt = rule.get("allowed_target_levels", [])
            if allowed_src and src_level not in allowed_src:
                return False, f"Предикат [{pred}] запрещает источник уровня [{src_level}]"
            if allowed_tgt and tgt_level not in allowed_tgt:
                return False, f"Предикат [{pred}] запрещает цель уровня [{tgt_level}]"
        return True, (canonical_src, canonical_tgt, pred)
    
    def increment_usage(self, entity_name: str) -> None:
        if not entity_name:
            return
        canonical, _ = self.find_canonical(entity_name)
        if not canonical:
            self.logger.warning(f"Сущность не найдена для increment_usage: {entity_name}")
            return
        if canonical not in self.pending_updates:
            self.pending_updates[canonical] = {
                "usage_count": 0,
                "last_used": datetime.now().isoformat()
            }
        self.pending_updates[canonical]["usage_count"] += 1
        self.pending_updates[canonical]["last_used"] = datetime.now().isoformat()
        if len(self.pending_updates) >= self.pending_threshold:
            self.save_pending()
    
    def save_pending(self) -> None:
        """Сохраняет накопленные обновления через атомарный Retry без Filelock."""
        if not self.pending_updates:
            return
        
        tmp_path = self.ontology_path.with_suffix(".tmp")
        
        for attempt in range(5):
            try:
                # 1. Читаем актуальную онтологию
                with open(self.ontology_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                entities = data.get("entities", {})
                updated = 0
                
                # 2. Применяем накопленные обновления
                for canonical, update in self.pending_updates.items():
                    if canonical in entities:
                        meta = entities[canonical]
                        meta["usage_count"] = meta.get("usage_count", 0) + update["usage_count"]
                        meta["total_uses"] = meta.get("total_uses", 0) + update["usage_count"]
                        meta["last_used"] = update["last_used"]
                        updated += 1
                
                # 3. Пишем во временный файл
                with open(tmp_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                
                # 4. Атомарно заменяем
                tmp_path.replace(self.ontology_path)
                
                self.ontology_mtime = self.get_file_mtime()
                self.logger.info(f"Сохранено обновлений: {updated} сущностей")
                self.pending_updates.clear()
                break
                
            except (PermissionError, IOError) as e:
                self.logger.warning(f"Файл занят, попытка {attempt + 1}/5: {e}")
                time.sleep(0.3 * (attempt + 1))
                continue
            except Exception as e:
                self.logger.error(f"Ошибка сохранения: {e}")
                break
            finally:
                if tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except:
                        pass
    
    def get_entity_stats(self, verbose: bool = False) -> Dict[str, Any]:
        entities = self.ontology.get("entities", {})
        total = len(entities)
        used = sum(1 for meta in entities.values() if meta.get("usage_count", 0) > 0)
        quarantined = sum(1 for meta in entities.values() if meta.get("quarantine", False))
        approved = sum(1 for meta in entities.values() if meta.get("approved", True))
        sorted_entities = sorted(
            entities.items(),
            key=lambda x: x[1].get("usage_count", 0),
            reverse=True
        )[:10]
        top_10 = [
            {"canonical": name, "usage_count": meta.get("usage_count", 0)}
            for name, meta in sorted_entities
        ]
        stats = {
            "total_entities": total,
            "used_entities": used,
            "unused_entities": total - used,
            "quarantined": quarantined,
            "approved": approved,
            "usage_rate": round(used / total, 3) if total > 0 else 0,
            "top_10": top_10
        }
        if verbose:
            print("\n[STATS] Статистика сущностей:")
            print(f"  Всего: {stats['total_entities']}")
            print(f"  Использовано: {stats['used_entities']} ({stats['usage_rate']*100:.1f}%)")
            print(f"  В карантине: {stats['quarantined']}")
            print(f"  Одобрено: {stats['approved']}")
            if top_10:
                print("\n  Топ-10 по использованию:")
                for i, item in enumerate(top_10, 1):
                    print(f"    {i}. {item['canonical']} — {item['usage_count']}")
        return stats
    
    def is_quarantined(self, name: str) -> bool:
        canonical, _ = self.find_canonical(name)
        if not canonical:
            return False
        entities = self.ontology.get("entities", {})
        meta = entities.get(canonical, {})
        if meta.get("quarantine", False):
            return True
        if not meta.get("approved", True):
            return True
        return False
    
    def get_related_entities(self, name: str) -> List[str]:
        canonical, _ = self.find_canonical(name)
        if not canonical:
            return []
        entities = self.ontology.get("entities", {})
        meta = entities.get(canonical, {})
        related = meta.get("related_entities", [])
        return related if isinstance(related, list) else []
    
    def get_cache_stats(self) -> Dict[str, Any]:
        total = self.cache_hits + self.cache_misses
        return {
            "hits": self.cache_hits,
            "misses": self.cache_misses,
            "hit_rate": round(self.cache_hits / total, 3) if total > 0 else 0,
            "predicates_loaded": len(self.predicate_registry),
            "pending_updates": len(self.pending_updates)
        }
    
    def __del__(self):
        try:
            if hasattr(self, 'pending_updates') and self.pending_updates:
                self.save_pending()
        except:
            pass

def main():
    base_dir = Path(__file__).parent.resolve()
    validator = OntologyValidator(base_dir)
    
    print("[TEST] Онтологический валидатор v4.2")
    print("=" * 60)
    
    print(f"\n[REGISTRY] Предикатов загружено: {len(validator.predicate_registry)}")
    
    print("\n[RU] Русские падежи:")
    ru_test_names = [
        "глюкозу", "глюкозой", "инсулином", "печени", "аммиака",
        "билирубин", "альбумин", "мочевина"
    ]
    for name in ru_test_names:
        canonical, level = validator.find_canonical(name)
        if canonical:
            print(f"  [PASS] {name} -> {canonical} ({level})")
        else:
            print(f"  [FAIL] {name} -> не найдено")
    
    print("\n[EN] Английские формы:")
    en_test_names = [
        "glucose", "insulin", "bilirubin", "albumin", "urea"
    ]
    for name in en_test_names:
        canonical, level = validator.find_canonical(name)
        if canonical:
            print(f"  [PASS] {name} -> {canonical} ({level})")
        else:
            print(f"  [FAIL] {name} -> не найдено")
    
    print("\n[STATS] Тест статистики:")
    stats = validator.get_entity_stats(verbose=True)
    
    cache_stats = validator.get_cache_stats()
    print(f"\n[CACHE] Hits: {cache_stats['hits']}, Misses: {cache_stats['misses']}, Hit Rate: {cache_stats['hit_rate']}")
    print(f"[CACHE] Предикатов в реестре: {cache_stats['predicates_loaded']}")
    print(f"[CACHE] Накопленных обновлений: {cache_stats['pending_updates']}")
    
    validator.save_pending()
    
    print("=" * 60)

if __name__ == "__main__":
    main()
