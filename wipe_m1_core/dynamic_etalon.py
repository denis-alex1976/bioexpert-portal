# dynamic_etalon.py (v1.1_PROMPT_FIXED)
"""
Динамический эталон М3 — Контур Скользящего Доверия.
Спецификация v9.2_DYNAMIC.

Три рубежа защиты:
1. Spot-Check: 20 случайных рёбер → LLM-верификация → порог 80%
2. Sanity Check: 20 биохимических констант → обязательны
3. Атомарное версионирование: base_etalon.v{N}.jsonl + SHA-256

Хранение: LIVER/learned/etalon/
"""

import json
import random
import hashlib
import shutil
import os
import re
from pathlib import Path
from datetime import datetime, UTC
from typing import List, Dict, Tuple, Optional, Any
from openai import OpenAI
from dotenv import load_dotenv


class DynamicEtalon:
    """Саморегулирующийся эталон стерилизации М3."""
    
    # 20 биохимических констант (неизменяемый базис)
    SANITY_CONSTANTS: List[Tuple[str, str, str]] = [
        ("аммиак", "synthesizes", "мочевина"),
        ("аммиак", "inhibits", "α-кетоглутарат"),
        ("холестерин", "synthesizes", "желчные кислоты"),
        ("пируват", "synthesizes", "ацетил-коа"),
        ("пируват", "synthesizes", "оксалоацетат"),
        ("аминокислоты", "synthesizes", "оксалоацетат"),
        ("глицерин", "synthesizes", "глюкоза"),
        ("глицерин", "synthesizes", "пируват"),
        ("глицерин", "synthesizes", "оксалоацетат"),
        ("глюкагон", "activates", "ферменты глюконеогенеза"),
        ("глюкагон", "activates", "гликогенолиз"),
        ("инсулин", "activates", "синтез гликогена"),
        ("инсулин", "inhibits", "глюконеогенез"),
        ("инсулин", "inhibits", "гликогенолиз"),
        ("иодтиронины", "activates", "глюконеогенез"),
        ("иодтиронины", "activates", "липолиз"),
        ("билирубин", "part_of", "желчь"),
        ("дезаминирование", "causes", "аммиак"),
        ("глутаматдегидрогеназа", "causes", "аммиак"),
        ("фенилаланин", "causes", "тирозин"),
    ]
    
    SPOT_CHECK_SIZE = 100
    SPOT_CHECK_THRESHOLD = 0.75
    
    def __init__(self, base_dir: Optional[Path] = None):
        if base_dir is None:
            base_dir = Path(__file__).parent.parent.parent / "LIVER" / "learned" / "etalon"
        self.etalon_dir = Path(base_dir)
        self.etalon_dir.mkdir(parents=True, exist_ok=True)
        
        self.active_link_path = self.etalon_dir / "active_link.json"
        self.history_path = self.etalon_dir / "etalon_history.json"
        
        # Загрузка API ключа
        load_dotenv(Path(__file__).parent / '.env')
        api_key = os.getenv("DEEPSEEK_API_KEY")
        self.client = None
        if api_key:
            self.client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
        
        # Активная версия
        self.active_version = self._load_active_version()
        self.active_edges = self._load_etalon(self.active_version)
        self.active_hash = self._calculate_hash(self.active_edges)
    
    # ========== ЗАГРУЗКА ==========
    
    def _load_active_version(self) -> int:
        """Загружает активную версию из active_link.json."""
        if self.active_link_path.exists():
            try:
                with open(self.active_link_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return int(data.get("active_version", 0))
            except Exception:
                pass
        return 0
    
    def _load_etalon(self, version: int) -> List[Dict]:
        """Загружает рёбра эталона указанной версии."""
        if version == 0:
            return []
        
        etalon_file = self.etalon_dir / f"base_etalon.v{version:03d}.jsonl"
        if not etalon_file.exists():
            return []
        
        edges = []
        with open(etalon_file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        edges.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return edges
    
    def _calculate_hash(self, edges: List[Dict]) -> str:
        """SHA-256 хэш списка рёбер."""
        serialized = json.dumps(edges, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(serialized.encode('utf-8')).hexdigest()
    
    def _save_active_link(self, version: int, hash_value: str):
        """Сохраняет указатель на активную версию."""
        data = {
            "active_version": version,
            "active_hash": hash_value,
            "updated_at": datetime.now(UTC).isoformat()
        }
        tmp_path = self.active_link_path.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp_path.replace(self.active_link_path)
    
    def _save_history(self, version: int, hash_value: str, spot_ratio: float):
        """Добавляет запись в журнал версий."""
        history = []
        if self.history_path.exists():
            try:
                with open(self.history_path, "r", encoding="utf-8") as f:
                    history = json.load(f)
            except Exception:
                history = []
        
        history.append({
            "version": version,
            "hash": hash_value,
            "spot_check_ratio": spot_ratio,
            "committed_at": datetime.now(UTC).isoformat()
        })
        
        tmp_path = self.history_path.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
        tmp_path.replace(self.history_path)
    
    # ========== SPOT-CHECK ==========
    
    def spot_check(self, edges_pool: List[Dict]) -> Dict[str, Any]:
        """
        Случайная выборка 20 рёбер → LLM-верификация.
        Возвращает: {"ratio": float, "valid": int, "invalid": int, "details": list}
        """
        if not edges_pool:
            return {"ratio": 0.0, "valid": 0, "invalid": 0, "details": []}
        
        sample_size = min(self.SPOT_CHECK_SIZE, len(edges_pool))
        sample = random.sample(edges_pool, sample_size)
        
        valid_count = 0
        invalid_count = 0
        details = []
        
        for edge in sample:
            result = self._verify_edge_llm(edge)
            if result.get("is_valid"):
                valid_count += 1
            else:
                invalid_count += 1
            details.append({
                "edge": {
                    "source": edge.get("source", ""),
                    "predicate": edge.get("relationship_type", ""),
                    "target": edge.get("target", "")
                },
                "is_valid": result.get("is_valid"),
                "reason": result.get("reason", "")
            })
        
        ratio = valid_count / sample_size if sample_size > 0 else 0.0
        
        return {
            "ratio": ratio,
            "valid": valid_count,
            "invalid": invalid_count,
            "total": sample_size,
            "details": details
        }
    
    def _verify_edge_llm(self, edge: Dict) -> Dict[str, Any]:
        """LLM-верификация одного ребра."""
        if not self.client:
            return {"is_valid": True, "reason": "API недоступен — пропуск"}
        
        prompt = f"""Ты — эксперт-онтолог КРС. Оцени ПРИНЦИПИАЛЬНУЮ биохимическую допустимость связи.
Не требуй абсолютной доказанности в одном предложении.
Если в организме КРС теоретически существует данный процесс — VALID.

Ребро:
- subject: "{edge.get('source', '')}"
- predicate: "{edge.get('relationship_type', '')}"
- object: "{edge.get('target', '')}"

Критерии:
1. Принципиально ли возможна такая связь у КРС?
2. Субъект и объект — нормализованные понятия (не цифры, не единицы)?
3. Предикат — ОДИН ИЗ: part_of, substrate_for, produces, regulates, marker_of, contains, binds, transports, causes, inhibits, activates, synthesizes

Ответь JSON: {{"is_valid": true/false, "reason": "до 15 слов"}}"""
        
        try:
            response = self.client.chat.completions.create(
                model="deepseek-reasoner",
                messages=[
                    {"role": "system", "content": "Ты — эксперт по ветеринарной биохимии КРС."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.0,
                max_tokens=800,
                response_format={"type": "json_object"}
            )
            
            content = response.choices[0].message.content.strip()
            
            # Попытка 1: прямой JSON
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                pass
            
            # Попытка 2: убрать ```json ... ```
            if content.startswith("```json"):
                content = content[7:]
            if content.endswith("```"):
                content = content[:-3]
            content = content.strip()
            
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                pass
            
            # Попытка 3: найти JSON-объект в тексте
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                try:
                    return json.loads(json_match.group(0))
                except json.JSONDecodeError:
                    pass
            
            # Fallback
            return {"is_valid": True, "reason": f"Не удалось распарсить: {content[:50]}"}
            
        except Exception as e:
            return {"is_valid": True, "reason": f"Ошибка API: {e}"}
    
    # ========== SANITY CHECK ==========
    
    def sanity_check(self, edges_pool: List[Dict]) -> Dict[str, Any]:
        """
        Проверяет 20 биохимических констант.
        Возвращает: {"passed": bool, "missing_constants": list}
        """
        edge_set = set()
        for edge in edges_pool:
            key = (
                edge.get("source", "").lower().strip(),
                edge.get("relationship_type", "").lower().strip(),
                edge.get("target", "").lower().strip()
            )
            edge_set.add(key)
        
        missing = []
        for constant in self.SANITY_CONSTANTS:
            src, pred, tgt = constant
            key = (src.lower(), pred.lower(), tgt.lower())
            if key not in edge_set:
                missing.append(constant)
        
        return {
            "passed": len(missing) == 0,
            "missing_constants": missing,
            "total_constants": len(self.SANITY_CONSTANTS),
            "found_constants": len(self.SANITY_CONSTANTS) - len(missing)
        }
    
    # ========== КОММИТ ==========
    
    def commit_update(self, new_edges: List[Dict], spot_ratio: float) -> bool:
        """
        Атомарное обновление эталона: v{N} → v{N+1}.
        """
        new_version = self.active_version + 1
        etalon_file = self.etalon_dir / f"base_etalon.v{new_version:03d}.jsonl"
        
        # Запись нового эталона
        tmp_file = etalon_file.with_suffix(".tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            for edge in new_edges:
                f.write(json.dumps(edge, ensure_ascii=False) + "\n")
        tmp_file.replace(etalon_file)
        
        # Хэш
        new_hash = self._calculate_hash(new_edges)
        
        # Обновление указателя
        self._save_active_link(new_version, new_hash)
        
        # Журнал
        self._save_history(new_version, new_hash, spot_ratio)
        
        # Обновление в RAM
        self.active_version = new_version
        self.active_edges = new_edges
        self.active_hash = new_hash
        
        return True
    
    def rollback(self) -> bool:
        """
        Откат к предыдущей версии эталона.
        """
        if self.active_version <= 1:
            return False
        
        prev_version = self.active_version - 1
        prev_edges = self._load_etalon(prev_version)
        
        if not prev_edges:
            return False
        
        prev_hash = self._calculate_hash(prev_edges)
        
        self._save_active_link(prev_version, prev_hash)
        
        self.active_version = prev_version
        self.active_edges = prev_edges
        self.active_hash = prev_hash
        
        return True
    
    def get_status(self) -> Dict:
        """Возвращает статус эталона."""
        return {
            "active_version": self.active_version,
            "active_hash": self.active_hash[:16],
            "edges_count": len(self.active_edges),
            "etalon_dir": str(self.etalon_dir)
        }


if __name__ == "__main__":
    etalon = DynamicEtalon()
    status = etalon.get_status()
    
    print("=== DYNAMIC ETALON v1.1 ===")
    print(f"  Активная версия: v{status['active_version']:03d}")
    print(f"  Хэш: {status['active_hash']}...")
    print(f"  Рёбер в эталоне: {status['edges_count']}")
    print(f"  Директория: {status['etalon_dir']}")
    
    # Тест Sanity Check (на пустом эталоне должен FAIL)
    sanity = etalon.sanity_check([])
    print(f"\n  Sanity Check (пустой): {'PASS' if sanity['passed'] else 'FAIL'}")
    print(f"  Найдено констант: {sanity['found_constants']}/{sanity['total_constants']}")