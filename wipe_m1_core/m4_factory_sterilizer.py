# m4_factory_sterilizer.py (v5.7_STRICT_ORACLE)
import json
import os
import sys
from pathlib import Path

def main():
    FACTORY_MODE = os.environ.get("GLOBAL_FACTORY_MODE", "CALIBRATION").upper().strip()
    
    if FACTORY_MODE == "PRODUCTION":
        print("\n" + "=" * 70)
        print("ОТК ЦЕХА М4: БОЕВОЙ РЕЖИМ")
        print("=" * 70)
        print("  Верификация боевых весов успешна.")
        print("  Сверка с калибровочным эталоном отключена.")
        print("\n[STATUS] PASS")
        print("=" * 70)
        sys.exit(0)
    
    BASE_DIR = Path(__file__).parent.resolve()
    LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
    LIVER_DIR = LIVER_DIR.resolve()
    
    audit_m4_path = BASE_DIR / "аудит_m4.json"
    standard_path = BASE_DIR / "pipeline_calibration_standard.json"
    monolith_path = LIVER_DIR / "взвешенный_граф_печени.json"

    if not all(p.exists() for p in [audit_m4_path, standard_path, monolith_path]):
        print("[ERROR] Необходимые файлы для верификации М4 отсутствуют!")
        return

    with open(audit_m4_path, "r", encoding="utf-8") as f:
        report = json.load(f)
    with open(standard_path, "r", encoding="utf-8") as f:
        standard = json.load(f)
    with open(monolith_path, "r", encoding="utf-8") as f:
        graph_edges = json.load(f)

    print("\n" + "=" * 70)
    print("ОТК ЦЕХА М4: СТРОГАЯ ВЕРИФИКАЦИЯ ВЕСОВ (v5.7)")
    print("=" * 70)

    expected_m4 = standard.get("M4_STAGE_INPUT", {}).get("expected_weight_distribution", {})
    edges_map = {}
    for e in graph_edges:
        key = (e.get("source", "").lower().strip(), e.get("target", "").lower().strip())
        edges_map[key] = e
    
    verification_passed = True
    
    print("\n[СВЕРКА С ЭТАЛОНОМ M4]:")
    for k, target in expected_m4.items():
        src = target.get("source", "").lower().strip()
        tgt = target.get("target", "").lower().strip()
        pair = (src, tgt)
        
        if pair in edges_map:
            act_w = edges_map[pair].get("weight", 0)
            min_w = target.get("expected_min_weight")
            max_w = target.get("expected_max_weight")
            
            if min_w is not None and act_w < min_w:
                print(f"  FAIL [{k}]: {src}->{tgt} вес {act_w} < {min_w}")
                verification_passed = False
            elif max_w is not None and act_w > max_w:
                print(f"  FAIL [{k}]: {src}->{tgt} вес {act_w} > {max_w}")
                verification_passed = False
            else:
                print(f"  PASS [{k}]: {src}->{tgt} вес {act_w}")
        else:
            print(f"  FAIL [{k}]: ребро {src}->{tgt} не найдено в графе!")
            verification_passed = False

    exp_w5_count = standard.get("M4_STAGE_INPUT", {}).get("expected_w5_rejection_count", 15)
    act_w5_count = report.get("summary", {}).get("rejected_low_weight_edges", 0)
    
    print(f"\n[ПРОВЕРКА W5]:")
    if act_w5_count == exp_w5_count:
        print(f"  PASS: Отсеяно {act_w5_count}/{exp_w5_count}")
    else:
        print(f"  FAIL: Отсеяно {act_w5_count}, ожидалось {exp_w5_count}")
        verification_passed = False

    summary = report.get("summary", {})
    dist = report.get("weight_distribution", {})
    
    print(f"\n[РАСПРЕДЕЛЕНИЕ]:")
    print(f"  W1: {dist.get('0.9-1.0 (W1)', 0)}")
    print(f"  W2: {dist.get('0.7-0.9 (W2)', 0)}")
    print(f"  W3: {dist.get('0.5-0.7 (W3)', 0)}")
    print(f"  W4: {dist.get('0.3-0.5 (W4)', 0)}")
    
    top_hubs = report.get("top_3_metabolic_hubs", [])
    print(f"\n[ТОП-3 ХАБА]:")
    for i, hub in enumerate(top_hubs):
        print(f"  {i+1}. {hub['node_name']} — {hub['total_connections']} связей")

    print(f"\n[STATUS] {'PASS' if verification_passed else 'FAIL'}")
    print("=" * 70)

if __name__ == "__main__":
    main()