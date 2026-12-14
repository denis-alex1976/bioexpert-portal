# pipeline_factory_sterilizer.py (v3.3 с двуязычным аудитом)
import json
import shutil
import sys
import io
from pathlib import Path
from collections import defaultdict

# Защита от UnicodeEncodeError в Windows
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

class PipelineFactorySterilizer:
    def __init__(self, base_dir):
        self.base_dir = base_dir
        self.liver_dir = base_dir / "../../LIVER"
        self.ontology_path = base_dir / "ontology_entities.json"
        self.backup_path = base_dir / "ontology_entities.json.bak"
        
        standard_path = base_dir / "pipeline_calibration_standard.json"
        if not standard_path.exists():
            raise FileNotFoundError("[ERROR] Сначала запустите build_calibration_monolith.py!")
            
        with open(standard_path, "r", encoding="utf-8") as f:
            self.standard = json.load(f)
        
        self.clean_base_ontology = {
            "ontology_meta": "БАЗОВЫЙ ЭТАЛОН ДЛЯ ТЕСТИРОВАНИЯ v3.0",
            "allowed_levels": ["molecular", "cellular", "tissue", "organ", "pathology"],
            "entities": {
                "печень": { "level": "organ", "synonyms": ["печени", "печенью"] },
                "глюкоза": { "level": "molecular", "synonyms": ["d-глюкоза", "глюкозы"] },
                "гликоген": { "level": "molecular", "synonyms": ["гликогена"] },
                "кетоацидоз": { "level": "pathology", "synonyms": ["кетоацидоза"] },
                "метаболический ацидоз": { "level": "pathology", "synonyms": ["системный ацидоз"] },
                "цикл трикарбоновых кислот": { "level": "cellular", "synonyms": ["цтк"] },
                "аммиак": { "level": "molecular", "synonyms": ["аммиака", "nh3"] },
                "мочевина": { "level": "molecular", "synonyms": ["мочевины", "карбамид"] },
                "инсулин": { "level": "molecular", "synonyms": ["инсулина"] },
                "глюкагон": { "level": "molecular", "synonyms": ["глюкагона"] },
                "железо": { "level": "molecular", "synonyms": ["fe", "ионы железа"] },
                "ферритин": { "level": "molecular", "synonyms": ["ферритина"] },
                "гем": { "level": "molecular", "synonyms": ["гема"] },
                "гемоглобин": { "level": "molecular", "synonyms": ["гемоглобина"] },
                "билирубин": { "level": "molecular", "synonyms": ["билирубина"] },
                "трансферрин": { "level": "molecular", "synonyms": ["трансферрина"] },
                "глюконеогенез": { "level": "cellular", "synonyms": ["путь глюконеогенеза"] },
                "холестерин": { "level": "molecular", "synonyms": ["холестерол"] },
                "желчные кислоты": { "level": "molecular", "synonyms": ["желчных кислот"] },
                "пируват": { "level": "molecular", "synonyms": ["пирувата"] },
                "лизин": { "level": "molecular", "synonyms": ["l-лизин"] },
                "глицин": { "level": "molecular", "synonyms": ["аминоуксусная кислота"] },
                "ацетил-коа": { "level": "molecular", "synonyms": ["ацетил-кофермент а"] },
                "аминокислоты": { "level": "molecular", "synonyms": ["аминокислот"] },
                "глюкозо-6-фосфатаза": { "level": "molecular", "synonyms": [] }
            }
        }

    def prepare_test_environment(self):
        print("[INFO] Запуск изоляции среды...")
        
        if self.ontology_path.exists():
            shutil.copy(self.ontology_path, self.backup_path)
            print(f"  [OK] Боевая онтология сохранена: {self.backup_path.name}")
        
        with open(self.ontology_path, "w", encoding="utf-8") as f:
            json.dump(self.clean_base_ontology, f, ensure_ascii=False, indent=2)
        print("  [OK] Тестовая песочница готова")

    def restore_production_environment(self):
        print("\n[INFO] Восстановление боевой инфраструктуры...")
        if self.backup_path.exists():
            shutil.move(self.backup_path, self.ontology_path)
            print("  [OK] Боевая онтология возвращена")
        else:
            print("  [WARN] Бэкап не найден!")

    def audit_auto_fixer(self):
        print("\n[AUTO_FIXER] АУДИТ САМОВОССТАНОВЛЕНИЯ:")
        
        with open(self.ontology_path, "r", encoding="utf-8") as f:
            current = json.load(f)
        
        target_entities = ["глутатион", "цитохром p450", "гемоксигеназа", "сульфотрансфераза"]
        
        current_entities_lower = {}
        for key, value in current["entities"].items():
            current_entities_lower[key.lower()] = value
        
        found_count = 0
        
        for entity in target_entities:
            if entity in current_entities_lower:
                level = current_entities_lower[entity].get("level", "unknown")
                print(f"  [OK] {entity} — ВОССТАНОВЛЕНА ({level})")
                found_count += 1
            else:
                print(f"  [FAIL] {entity} — ПОТЕРЯНА")
        
        efficiency = (found_count / len(target_entities)) * 100
        print(f"  Итог: {found_count}/{len(target_entities)} ({efficiency:.0f}%)")
        return efficiency

    def run_m1_audit(self):
        print("\n" + "="*70)
        print("[MODULE M1] АУДИТ ФИЛЬТРАЦИИ (двуязычный)")
        print("="*70)
        
        verified_file = self.liver_dir / "одиночные_факты_м1_верифицированные.jsonl"
        if not verified_file.exists():
            print("[ERROR] Выходной файл М1 не найден")
            return
        
        with open(verified_file, "r", encoding="utf-8") as f:
            passed = [json.loads(line) for line in f if line.strip()]
        
        stats = defaultdict(int)
        for fact in passed:
            cat = fact.get("category", "")
            if cat == "clean_a_plus": stats["A+"] += 1
            elif cat == "clean_a": stats["A"] += 1
            elif cat == "borderline_b": stats["B"] += 1
            elif cat == "noisy_c": stats["C"] += 1
            elif cat == "trash_d": stats["D"] += 1
            elif cat == "auto_fixer_target": stats["E"] += 1
            elif cat == "en_auto_fixer_target": stats["F"] += 1
        
        print(f"\n[INFO] Всего допущено: {len(passed)} из 185")
        print(f"  A+ (идеальные русские, ожидалось 40): {stats['A+']}")
        print(f"  A  (хорошие русские, ожидалось 30): {stats['A']}")
        print(f"  B  (пограничные, ожидалось 20): {stats['B']}")
        print(f"  C  (шум, ожидалось 0): {stats['C']}")
        print(f"  D  (мусор, ожидалось 0): {stats['D']}")
        print(f"  E  (русские авто-фиксер, ожидалось 20): {stats['E']}")
        print(f"  F  (английские, ожидалось 15): {stats['F']}")
        print("="*70)

def main():
    base_dir = Path(__file__).parent.resolve()
    sterilizer = PipelineFactorySterilizer(base_dir)
    
    if "--run-calibration" in sys.argv:
        print("="*70)
        print("[LAUNCH] ПОЛНЫЙ ИЗОЛИРОВАННЫЙ КАЛИБРОВОЧНЫЙ ПРОГОН")
        print("="*70)
        
        sterilizer.prepare_test_environment()
        
        print("\n[INFO] Прогон М1...")
        import subprocess
        subprocess.run([sys.executable, "m1_ontology_gate.py"], cwd=str(base_dir))
        subprocess.run([sys.executable, "ontology_auto_fixer.py"], cwd=str(base_dir))
        subprocess.run([sys.executable, "m1_ontology_gate.py"], cwd=str(base_dir))
        
        sterilizer.run_m1_audit()
        sterilizer.audit_auto_fixer()
        
        sterilizer.restore_production_environment()
    else:
        sterilizer.run_m1_audit()

if __name__ == "__main__":
    main()