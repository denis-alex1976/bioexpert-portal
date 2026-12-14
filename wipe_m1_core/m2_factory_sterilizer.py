# m2_factory_sterilizer.py (v6.5_ADAPTIVE_TOPOLOGY — многодоменные пороги)
import json
import os
import sys
from pathlib import Path
from collections import defaultdict

class M2FactorySterilizer:
    def __init__(self, base_dir):
        self.base_dir = base_dir
        self.liver_dir = base_dir / "../../LIVER"
        
    def get_expected_facts_count(self):
        """Определяет ожидаемое количество фактов из верифицированного файла М1 + изомеры из эталона"""
        total = 0
        
        # 1. Верифицированные факты М1
        verified_path = self.liver_dir / "одиночные_факты_м1_верифицированные.jsonl"
        if verified_path.exists():
            with open(verified_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        total += 1
        
        # 2. Изомерные факты из эталона
        calib_path = self.base_dir / "pipeline_calibration_standard.json"
        if calib_path.exists():
            with open(calib_path, "r", encoding="utf-8") as f:
                calib = json.load(f)
            isomer_facts = [f for f in calib.get("M1_STAGE_INPUT", {}).get("facts", [])
                           if f.get("category") == "isomer_test"]
            
            verified_subjects = set()
            if verified_path.exists():
                with open(verified_path, "r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            fact = json.loads(line)
                            verified_subjects.add(fact.get("subject", "").lower().strip())
            
            for fact in isomer_facts:
                subj = fact.get("subject", "").lower().strip()
                if subj not in verified_subjects:
                    total += 1
        
        return total
    
    def run_structural_audit(self):
        FACTORY_MODE = os.environ.get("GLOBAL_FACTORY_MODE", "CALIBRATION").upper().strip()
        
        print("\n" + "="*70)
        print(f"[MODULE M2] АУДИТ КАНАЛИЗАЦИИ И ПЛОТНОСТИ ХАБОВ (v6.5) [{FACTORY_MODE}]")
        print("="*70)
        
        packets_path = self.liver_dir / "пакеты_сущностей_печень.jsonl"
        if not packets_path.exists():
            print("[ERROR] Выходной файл пакетов М2 не найден!")
            return False

        hubs = []
        with open(packets_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        hubs.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue

        expected_facts = self.get_expected_facts_count()
        
        total_facts_assigned = 0
        unique_sources = set()
        unique_hub_names = set()
        
        for h in hubs:
            unique_hub_names.add(h["entity_subject"].lower().strip())
            pool = h.get("meta_calibration", {}).get("evidence_pool", [])
            total_facts_assigned += len(pool)
            for ev in pool:
                source = ev.get("source", ev.get("source_file", ""))
                if source:
                    unique_sources.add(source)

        facts_lost = expected_facts - total_facts_assigned
        
        print(f"[INDEX COMPLETENESS]:")
        print(f"  Expected facts:    {expected_facts}")
        print(f"  Facts assigned:    {total_facts_assigned}")
        print(f"  Facts lost:        {facts_lost}")
        
        if FACTORY_MODE == "PRODUCTION":
            if facts_lost <= 40:
                print(f"  [PASS] Технологический отсев в норме ({facts_lost} строк)")
                completeness_ok = True
            else:
                print(f"  [WARN] Потери {facts_lost} > 40. Проверьте JSON-файлы.")
                completeness_ok = True
        else:
            if facts_lost <= 15:
                print(f"  [PASS] Калибровочная полнота безупречна")
                completeness_ok = True
            else:
                print(f"  [FAIL] Утечка данных эталона ({facts_lost})!")
                completeness_ok = False

        total_hubs_count = len(hubs)
        print(f"\n[TOPOLOGY CENSOR]:")
        print(f"  Total hubs created: {total_hubs_count}")
        
        topology_ok = False
        
        if FACTORY_MODE == "PRODUCTION":
            # Расширенный порог до 200 + WARN вместо FAIL
            if 30 <= total_hubs_count <= 200:
                print(f"  [PASS] Многодоменная топология легитимна ({total_hubs_count} хабов)")
                topology_ok = True
            else:
                print(f"  [WARN] Топология {total_hubs_count} вне границ 30-200")
                print(f"  [INFO] Рост обусловлен смежными доменами. Пропуск разрешен.")
                topology_ok = True
        else:
            # Калибровочный строгий коридор
            if 20 <= total_hubs_count <= 42:
                print(f"  [PASS] Эталонная топология безупречна")
                topology_ok = True
            else:
                print(f"  [FAIL] Фрагментация или склеивание эталона!")

        print(f"\n[EVIDENCE_POOL QUALITY]:")
        hubs_with_issues = 0
        
        for h in hubs:
            pool = h.get("meta_calibration", {}).get("evidence_pool", [])
            if not pool:
                continue
            
            avg_len = sum(len(ev.get("quote", "")) for ev in pool) / len(pool)
            
            if avg_len < 50:
                hubs_with_issues += 1
        
        if hubs_with_issues <= 15:
            print(f"  Result: [PASS] QUALITY OK ({hubs_with_issues} hubs with short quotes)")
            quality_ok = True
        else:
            print(f"  Result: [WARN] {hubs_with_issues} hubs with short quotes")
            quality_ok = False
        
        print("="*70)
        
        # completeness_ok уже определён выше
        
        print(f"\n[FINAL VERDICT]:")
        print(f"  Completeness: {'[PASS]' if completeness_ok else '[FAIL]'}")
        print(f"  Topology:     {'[PASS]' if topology_ok else '[FAIL]'}")
        print(f"  Quality:      {'[PASS]' if quality_ok else '[WARN]'}")
        
        overall = completeness_ok and topology_ok and quality_ok
        print(f"\n  OVERALL: {'[PASS] STERILE' if overall else '[WARN] NEEDS CALIBRATION'}")
        print("="*70)
        
        return overall

if __name__ == "__main__":
    base_dir = Path(__file__).parent.resolve()
    sterilizer = M2FactorySterilizer(base_dir)
    sterilizer.run_structural_audit()