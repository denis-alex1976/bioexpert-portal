# m5_calibration.py (v1.0)
import json
from pathlib import Path

def run_calibration():
    BASE_DIR = Path(__file__).parent.resolve()
    benchmark_path = BASE_DIR / "m5_calibration_benchmark.json"
    
    with open(benchmark_path, "r", encoding="utf-8") as f:
        benchmark = json.load(f)
    
    SEVERITY_THRESHOLDS = {
        "CRITICAL": 5,
        "HIGH": 3,
        "MEDIUM": 2
    }
    
    passed = 0
    total = len(benchmark["scenarios"])
    
    print(f"КАЛИБРОВКА M5: {total} сценариев")
    print("=" * 60)
    
    for scenario in benchmark["scenarios"]:
        sid = scenario["id"]
        name = scenario["name"]
        input_data = scenario["input"]
        expected = scenario["expected"]
        
        # Определяем статус
        threshold = SEVERITY_THRESHOLDS.get(input_data["gap_priority"], 2)
        edge_count = input_data["relevant_edges"]
        actual_status = "CLOSED" if edge_count >= threshold else "OPEN"
        
        if actual_status == expected["status"]:
            passed += 1
            print(f"✅ {sid}: PASS | {name} | {edge_count}/{threshold} → {actual_status}")
        else:
            print(f"❌ {sid}: FAIL | {name} | got {actual_status}, expected {expected['status']}")
    
    print(f"\nИТОГ: {passed}/{total} PASS")
    return passed == total

if __name__ == "__main__":
    success = run_calibration()
    exit(0 if success else 1)