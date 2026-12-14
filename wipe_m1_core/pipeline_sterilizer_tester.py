# pipeline_sterilizer_tester.py
import json
from pathlib import Path

class PipelineSterilizerTester:
    def __init__(self, base_dir):
        self.base_dir = base_dir
        with open(base_dir / "pipeline_calibration_standard.json", "r", encoding="utf-8") as f:
            self.standard = json.load(f)

    def test_m1_gate(self, m1_output_facts_path):
        print("\n🧪 Тестирование Стерилизации М1...")
        if not m1_output_facts_path.exists():
            print("  ❌ Файл результатов М1 не найден")
            return
        
        with open(m1_output_facts_path, "r", encoding="utf-8") as f:
            clean_facts = [json.loads(line) for line in f if line.strip()]
            
        passed_ids = {fact.get("id") for fact in clean_facts}
        
        clean_passed = sum(1 for fid in passed_ids if fid.startswith("clean_"))
        trash_leaked = [fid for fid in passed_ids if fid.startswith("trash_")]
        inversions_leaked = [fid for fid in passed_ids if fid.startswith("inversion_") and fid.endswith("_B")]
        loops_leaked = [fid for fid in passed_ids if fid.startswith("loop_")]
        
        print(f"  ├─ Принято фактов: {len(clean_facts)}")
        print(f"  ├─ Чистых прошло: {clean_passed}/80")
        print(f"  ├─ Мусор: {'✅ 100% отсечён' if not trash_leaked else f'❌ Утечка: {trash_leaked}'}")
        print(f"  ├─ Инверсии: {'✅ 100% отсечены' if not inversions_leaked else f'❌ Утечка: {inversions_leaked}'}")
        print(f"  └─ Тавтологии: {'✅ 100% отсечены' if not loops_leaked else f'❌ Утечка: {loops_leaked}'}")

    def test_m2_hubs(self, m2_output_path):
        print("\n🧪 Тестирование М2 (Хабы)...")
        if not m2_output_path.exists():
            print("  ❌ Файл М2 не найден")
            return
        
        hubs = []
        with open(m2_output_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    hubs.append(json.loads(line))
        
        expected = self.standard.get("M2_STAGE_EXPECTED", {}).get("expected_hubs", {})
        found_names = {h["entity_subject"].lower() for h in hubs}
        
        print(f"  ├─ Создано хабов: {len(hubs)}")
        for name, meta in expected.items():
            found = name.lower() in found_names
            icon = "✅" if found else "❌"
            print(f"  ├─ {icon} Хаб [{name}]: {'найден' if found else 'ПОТЕРЯН'}")

    def test_m4_weights(self, m4_monolith_path):
        print("\n🧪 Тестирование Весов М4...")
        if not m4_monolith_path.exists():
            print("  ❌ Файл М4 не найден")
            return
        
        with open(m4_monolith_path, "r", encoding="utf-8") as f:
            graph = json.load(f)
        
        expected = self.standard.get("M4_STAGE_EXPECTED", {}).get("expected_weight_distribution", {})
        
        for name, edge_spec in expected.items():
            src = edge_spec["source"]
            tgt = edge_spec["target"]
            min_weight = edge_spec["min_expected_weight"]
            
            found = None
            for edge in graph:
                if edge["source"].lower() == src.lower() and edge["target"].lower() == tgt.lower():
                    found = edge
                    break
            
            if found:
                weight = found.get("weight", 0)
                ok = weight >= min_weight
                icon = "✅" if ok else "⚠️"
                print(f"  ├─ {icon} [{src} → {tgt}]: вес {weight} (мин {min_weight})")
            else:
                print(f"  ├─ ❌ [{src} → {tgt}]: ребро ПОТЕРЯНО")

def main():
    base_dir = Path(__file__).parent.resolve()
    LIVER_DIR = base_dir / "../../LIVER"
    
    tester = PipelineSterilizerTester(base_dir)
    
    print("=" * 60)
    print("🧪 СТЕРИЛИЗАЦИОННЫЙ ТЕСТЕР ЗАВОДА")
    print("=" * 60)
    
    tester.test_m1_gate(LIVER_DIR / "одиночные_факты_м1_верифицированные.jsonl")
    tester.test_m2_hubs(LIVER_DIR / "пакеты_сущностей_печень.jsonl")
    tester.test_m4_weights(LIVER_DIR / "взвешенный_граф_печени.json")
    
    print("\n" + "=" * 60)
    print("✅ Тестирование завершено")
    print("=" * 60)

if __name__ == "__main__":
    main()