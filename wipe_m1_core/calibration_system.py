# calibration_system.py (v1.3_PREDICATE_SYMMETRY)
"""
Единая система калибровки модулей.
Спецификация: Calibration Loop v1.3

Константы:
- F1_THRESHOLD = 0.82
- FREQUENCY_THRESHOLD = 5
- CONFIDENCE_THRESHOLD = 0.90
- Такт: после M3

Компоненты:
- Calibration Pool: 22 текста
- M1_Etalon: канонизированные триплеты
- Quarantine: накопительный буфер
- History: версионирование с метриками
- Fuzzy Matching через тезаурус + стемминг + иерархия
- Предикатная симметрия: produces ↔ substrate_for
"""

import json
import hashlib
import shutil
from pathlib import Path
from datetime import datetime, UTC
from typing import List, Dict, Tuple, Optional, Any

from filter_manager import get_filter_manager
from stemmer_light import stem


# Предикатный тезаурус
PREDICATE_SYNONYMS = {
    # Производство
    "synthesizes": "produces",
    "converts": "produces",
    "превращает": "produces",
    "образует": "produces",
    "производит": "produces",
    "синтезирует": "produces",
    "вырабатывает": "produces",
    "генерирует": "produces",
    "produces": "produces",
    "generates": "produces",
    "forms": "produces",
    
    # Регуляция
    "увеличивает": "regulates",
    "повышает": "regulates",
    "стимулирует": "regulates",
    "усиливает": "regulates",
    "активирует": "activates",
    "активизирует": "activates",
    "regulates": "regulates",
    "increases": "regulates",
    "stimulates": "regulates",
    "enhances": "regulates",
    "upregulates": "regulates",
    "activates": "activates",
    
    # Ингибирование
    "снижает": "inhibits",
    "подавляет": "inhibits",
    "угнетает": "inhibits",
    "блокирует": "inhibits",
    "ингибирует": "inhibits",
    "тормозит": "inhibits",
    "inhibits": "inhibits",
    "decreases": "inhibits",
    "suppresses": "inhibits",
    "blocks": "inhibits",
    "downregulates": "inhibits",
    
    # Часть целого
    "входит в состав": "part_of",
    "является частью": "part_of",
    "содержится в": "part_of",
    "находится в": "part_of",
    "локализован в": "part_of",
    "локализована в": "part_of",
    "part_of": "part_of",
    "is part of": "part_of",
    "contained in": "part_of",
    "located in": "part_of",
    
    # Субстрат
    "участвует в": "substrate_for",
    "является субстратом": "substrate_for",
    "используется в": "substrate_for",
    "substrate_for": "substrate_for",
    "is substrate for": "substrate_for",
    "used in": "substrate_for",
    
    # Содержит
    "содержит": "contains",
    "включает": "contains",
    "имеет в составе": "contains",
    "contains": "contains",
    "includes": "contains",
    
    # Транспорт
    "транспортирует": "transports",
    "переносит": "transports",
    "перемещает": "transports",
    "transports": "transports",
    "carries": "transports",
    
    # Связывание
    "связывает": "binds",
    "связывается с": "binds",
    "binds": "binds",
    "binds to": "binds",
    
    # Маркер
    "является маркером": "marker_of",
    "маркер": "marker_of",
    "показатель": "marker_of",
    "marker_of": "marker_of",
    "is marker of": "marker_of",
    "indicates": "marker_of",
    
    # Вызывает
    "вызывает": "causes",
    "приводит к": "causes",
    "causes": "causes",
    "leads to": "causes",
    
    # Катализ
    "катализирует": "catalyzes",
    "catalyzes": "catalyzes",
    "catalyses": "catalyzes",
}

# Предикатная симметрия — зеркальные пары биохимических каскадов
PREDICATE_EQUIVALENCE = {
    ("produces", "substrate_for"),
    ("substrate_for", "produces"),
    ("regulates", "activates"),
    ("activates", "regulates"),
    ("regulates", "inhibits"),
    ("inhibits", "regulates"),
}


class CalibrationSystem:
    """Единая система калибровки модулей."""
    
    F1_THRESHOLD = 0.82
    FREQUENCY_THRESHOLD = 5
    CONFIDENCE_THRESHOLD = 0.90
    
    def __init__(self, base_dir: Optional[Path] = None):
        if base_dir is None:
            base_dir = Path(__file__).parent.parent.parent / "LIVER" / "learned" / "calibration"
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        
        self.etalon_file = self.base_dir / "m1_etalon.jsonl"
        self.history_file = self.base_dir / "history.json"
        self.active_link_file = self.base_dir / "active_link.json"
        self.quarantine_file = self.base_dir / "quarantine.jsonl"
        
        self.fm = get_filter_manager()
        
        self.etalon_triplets = self._load_etalon()
        self.history = self._load_history()
        self.quarantine = self._load_quarantine()
        self.active_version = self._load_active_version()
        
        # Calibration Pool
        self.pool = self._load_calibration_pool()
        
        # Если эталон пуст — заполнить из калибровочного пула
        if not self.etalon_triplets and self.pool:
            self._init_etalon_from_pool()
        
        # Иерархия сущностей
        self.hierarchy = self._load_hierarchy()
    
    # ========== ЗАГРУЗКА ==========
    
    def _load_etalon(self) -> List[Dict]:
        """Загружает канонизированные триплеты эталона."""
        if not self.etalon_file.exists():
            return []
        triplets = []
        with open(self.etalon_file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        triplets.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return triplets
    
    def _load_history(self) -> List[Dict]:
        """Загружает журнал версий."""
        if not self.history_file.exists():
            return []
        try:
            with open(self.history_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    
    def _load_quarantine(self) -> List[Dict]:
        """Загружает карантинный буфер."""
        if not self.quarantine_file.exists():
            return []
        triplets = []
        with open(self.quarantine_file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        triplets.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return triplets
    
    def _load_active_version(self) -> int:
        """Загружает активную версию."""
        if self.active_link_file.exists():
            try:
                with open(self.active_link_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return int(data.get("active_version", 0))
            except Exception:
                pass
        return len(self.history)
    
    def _load_calibration_pool(self) -> List[Dict]:
        """Загружает калибровочный пул из эталонных файлов."""
        pool = []
        
        etalon1_path = Path(__file__).parent.parent.parent / "LIVER" / "calibration_etalon.jsonl"
        if etalon1_path.exists():
            with open(etalon1_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        try:
                            pool.append(json.loads(line))
                        except json.JSONDecodeError:
                            continue
        
        etalon2_path = Path(__file__).parent.parent.parent / "LIVER" / "calibration_etalon_2.jsonl"
        if etalon2_path.exists():
            with open(etalon2_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        try:
                            pool.append(json.loads(line))
                        except json.JSONDecodeError:
                            continue
        
        return pool
    
    def _init_etalon_from_pool(self):
        """Заполняет эталон из калибровочного пула."""
        for item in self.pool:
            subject = item.get("subject") or item.get("expected_subject")
            predicate = item.get("predicate") or item.get("expected_predicate")
            object_ = item.get("object") or item.get("expected_object")
            
            if subject and predicate and object_:
                self.etalon_triplets.append({
                    "subject": str(subject).lower().strip(),
                    "predicate": self.canonicalize_predicate(str(predicate)),
                    "object": str(object_).lower().strip(),
                    "confidence": 1.0,
                    "source_file": item.get("source_file", "calibration_etalon")
                })
        
        self._save_etalon()
    
    def _load_hierarchy(self) -> List[Dict]:
        """Загружает иерархические связи из m2_etalon.jsonl."""
        hierarchy_file = self.base_dir / "m2_etalon.jsonl"
        if not hierarchy_file.exists():
            return []
        hierarchy = []
        with open(hierarchy_file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        hierarchy.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return hierarchy
    
    def _is_child_of(self, entity: str, parent: str) -> bool:
        """Проверяет, является ли entity дочерним parent в иерархии."""
        entity_canon = self.fm.resolve_synonym(entity.lower().strip())
        parent_canon = self.fm.resolve_synonym(parent.lower().strip())
        
        for h in self.hierarchy:
            h_entity = self.fm.resolve_synonym(h.get("entity", "").lower())
            h_parent = self.fm.resolve_synonym(h.get("parent", "").lower())
            
            if entity_canon == h_entity and parent_canon == h_parent:
                return True
            if entity_canon == h_parent and parent_canon == h_entity:
                return True
        
        return False
    
    # ========== КАНОНИЗАЦИЯ ==========
    
    def canonicalize_predicate(self, pred: str) -> str:
        """Приводит предикат к канонической форме."""
        pred_lower = pred.lower().strip()
        return PREDICATE_SYNONYMS.get(pred_lower, pred_lower)
    
    def match_predicate(self, e_pred: str, a_pred: str) -> bool:
        """Проверяет совпадение предикатов с учётом симметрии."""
        e_canon = self.canonicalize_predicate(e_pred)
        a_canon = self.canonicalize_predicate(a_pred)
        
        if e_canon == a_canon:
            return True
        
        return (e_canon, a_canon) in PREDICATE_EQUIVALENCE
    
    def canonicalize_triplet(self, triplet: Dict) -> Tuple[str, str, str]:
        """Канонизирует триплет: subject, predicate, object."""
        src = self.fm.resolve_synonym(str(triplet.get("subject", "")).lower().strip())
        pred = self.canonicalize_predicate(str(triplet.get("predicate", "")))
        tgt = self.fm.resolve_synonym(str(triplet.get("object", "")).lower().strip())
        return (src, pred, tgt)
    
    # ========== FUZZY MATCHING ==========
    
    def match_triplet(self, extracted: Dict, etalon: Dict) -> bool:
        """Сравнивает триплеты через тезаурус, стемминг, иерархию и симметрию."""
        e_src = extracted.get("subject", "").lower().strip()
        e_pred = self.canonicalize_predicate(extracted.get("predicate", ""))
        e_tgt = extracted.get("object", "").lower().strip()
        
        a_src = etalon.get("subject", "").lower().strip()
        a_pred = self.canonicalize_predicate(etalon.get("predicate", ""))
        a_tgt = etalon.get("object", "").lower().strip()
        
        # Предикаты — с учётом симметрии
        if not self.match_predicate(e_pred, a_pred):
            return False
        
        # Субъекты — через тезаурус или стем
        e_src_canon = self.fm.resolve_synonym(e_src)
        a_src_canon = self.fm.resolve_synonym(a_src)
        src_match = (e_src_canon == a_src_canon) or (stem(e_src_canon) == stem(a_src_canon))
        
        # Объекты — через тезаурус, стем или иерархию
        e_tgt_canon = self.fm.resolve_synonym(e_tgt)
        a_tgt_canon = self.fm.resolve_synonym(a_tgt)
        tgt_match = (
            (e_tgt_canon == a_tgt_canon) or 
            (stem(e_tgt_canon) == stem(a_tgt_canon)) or
            self._is_child_of(e_tgt_canon, a_tgt_canon)
        )
        
        return src_match and tgt_match
    
    # ========== МЕТРИКИ ==========
    
    def calculate_metrics(self, extracted_triplets: List[Dict]) -> Dict[str, float]:
        """Precision, Recall, F1."""
        if not extracted_triplets or not self.etalon_triplets:
            return {"precision": 0.0, "recall": 0.0, "f1": 0.0}
        
        tp = 0
        for ext in extracted_triplets:
            for et in self.etalon_triplets:
                if self.match_triplet(ext, et):
                    tp += 1
                    break
        
        fp = len(extracted_triplets) - tp
        fn = len(self.etalon_triplets) - tp
        
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        
        return {"precision": precision, "recall": recall, "f1": f1}
    
    # ========== КАЛИБРОВКА ==========
    
    def run_calibration(self, extracted_triplets: List[Dict]) -> Dict[str, Any]:
        """Запускает калибровку после M3."""
        metrics = self.calculate_metrics(extracted_triplets)
        
        if metrics["f1"] >= self.F1_THRESHOLD:
            status = "PASS"
            self._commit_version(metrics)
        else:
            status = "ROLLBACK"
            self._rollback()
        
        return {
            "status": status,
            "metrics": metrics,
            "active_version": self.active_version
        }
    
    # ========== КАРАНТИН ==========
    
    def add_to_quarantine(self, triplet: Dict) -> bool:
        """Добавляет триплет в карантин."""
        src = triplet.get("subject", "").lower().strip()
        pred = self.canonicalize_predicate(triplet.get("predicate", ""))
        tgt = triplet.get("object", "").lower().strip()
        
        for et in self.etalon_triplets:
            if self.match_triplet(triplet, et):
                return False
        
        for q in self.quarantine:
            if self.match_triplet(triplet, q):
                q["frequency_counter"] = int(q.get("frequency_counter", 0)) + 1
                self._save_quarantine()
                self.promote_from_quarantine(q)
                return True
        
        quarantine_entry = {
            "subject": src,
            "predicate": pred,
            "object": tgt,
            "confidence": float(triplet.get("confidence", 0.0)),
            "frequency_counter": 1,
            "source_file": triplet.get("source_file", "unknown"),
            "first_seen": datetime.now(UTC).isoformat()
        }
        self.quarantine.append(quarantine_entry)
        self._save_quarantine()
        return True
    
    def promote_from_quarantine(self, quarantine_entry: Dict) -> bool:
        """Переносит триплет из карантина в эталон при пороге."""
        frequency = int(quarantine_entry.get("frequency_counter", 0))
        confidence = float(quarantine_entry.get("confidence", 0.0))
        
        if frequency < self.FREQUENCY_THRESHOLD:
            return False
        if confidence < self.CONFIDENCE_THRESHOLD:
            return False
        
        src = quarantine_entry.get("subject", "")
        tgt = quarantine_entry.get("object", "")
        if not self.fm.is_known_entity(src) or not self.fm.is_known_entity(tgt):
            return False
        
        etalon_entry = {
            "subject": self.fm.resolve_synonym(src),
            "predicate": quarantine_entry.get("predicate", ""),
            "object": self.fm.resolve_synonym(tgt),
            "confidence": confidence,
            "source_file": quarantine_entry.get("source_file", "unknown"),
            "added_at": datetime.now(UTC).isoformat()
        }
        
        self.etalon_triplets.append(etalon_entry)
        self._save_etalon()
        
        self.quarantine = [q for q in self.quarantine if not self.match_triplet(q, quarantine_entry)]
        self._save_quarantine()
        
        return True
    
    # ========== ВЕРСИОНИРОВАНИЕ ==========
    
    def _commit_version(self, metrics: Dict):
        """Фиксирует новую версию с метриками."""
        new_version = self.active_version + 1
        
        version_record = {
            "version_id": f"v_{new_version:03d}",
            "timestamp": datetime.now(UTC).isoformat(),
            "trigger": "calibration_pass",
            "metrics_snapshot": metrics,
            "parent_version": f"v_{self.active_version:03d}" if self.active_version > 0 else None
        }
        
        self.history.append(version_record)
        self.active_version = new_version
        
        self._save_history()
        self._save_active_link()
    
    def _rollback(self):
        """Откат к предыдущей версии."""
        if self.active_version > 0:
            self.active_version -= 1
            self._save_active_link()
    
    # ========== СОХРАНЕНИЕ ==========
    
    def _save_etalon(self):
        """Атомарное сохранение эталона."""
        tmp_file = self.etalon_file.with_suffix(".tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            for t in self.etalon_triplets:
                f.write(json.dumps(t, ensure_ascii=False) + "\n")
        tmp_file.replace(self.etalon_file)
    
    def _save_quarantine(self):
        """Сохранение карантина."""
        tmp_file = self.quarantine_file.with_suffix(".tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            for q in self.quarantine:
                f.write(json.dumps(q, ensure_ascii=False) + "\n")
        tmp_file.replace(self.quarantine_file)
    
    def _save_history(self):
        """Сохранение журнала версий."""
        tmp_file = self.history_file.with_suffix(".tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(self.history, f, ensure_ascii=False, indent=2)
        tmp_file.replace(self.history_file)
    
    def _save_active_link(self):
        """Сохранение указателя на активную версию."""
        data = {
            "active_version": self.active_version,
            "updated_at": datetime.now(UTC).isoformat()
        }
        tmp_file = self.active_link_file.with_suffix(".tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp_file.replace(self.active_link_file)
    
    def get_status(self) -> Dict:
        """Возвращает статус системы калибровки."""
        return {
            "active_version": self.active_version,
            "etalon_triplets": len(self.etalon_triplets),
            "quarantine_triplets": len(self.quarantine),
            "calibration_pool": len(self.pool),
            "hierarchy_relations": len(self.hierarchy),
            "history_versions": len(self.history)
        }


if __name__ == "__main__":
    cs = CalibrationSystem()
    status = cs.get_status()
    
    print("=== CALIBRATION SYSTEM v1.3 ===")
    print(f"  Активная версия: v{status['active_version']:03d}")
    print(f"  Триплетов в эталоне: {status['etalon_triplets']}")
    print(f"  В карантине: {status['quarantine_triplets']}")
    print(f"  Калибровочный пул: {status['calibration_pool']}")
    print(f"  Иерархических связей: {status['hierarchy_relations']}")
    print(f"  Версий в истории: {status['history_versions']}")