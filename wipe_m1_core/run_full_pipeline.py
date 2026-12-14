# run_full_pipeline.py
import subprocess
import sys
import os
from pathlib import Path

BASE_DIR = Path(__file__).parent.resolve()
PARSER_DIR = Path(r"D:\АЛЬГИМЕД\RAG\PARSER.WIPE")
OUTPUT_DIR = PARSER_DIR / "output"

STEPS = [
    ("PARSER", f"cd /d {PARSER_DIR} && run_parser.bat"),
    ("FORMAT_ADAPTER", f"cd /d {BASE_DIR} && python format_adapter.py -i \"{OUTPUT_DIR}\" -o \"{OUTPUT_DIR}\""),
    ("M0", f"cd /d {BASE_DIR} && set M0_MODE=production && python load_parser_input.py"),
    ("M1", f"cd /d {BASE_DIR} && python m1_calibration_runner.py"),
    ("M1.5", f"cd /d {BASE_DIR} && python m1_post_deduplicator.py"),
    ("M1_EVOLVER", f"cd /d {BASE_DIR} && python m1_knowledge_evolver.py"),
    ("M2", f"cd /d {BASE_DIR} && set GLOBAL_FACTORY_MODE=PRODUCTION && python m2_creator.py"),
    ("M3", f"cd /d {BASE_DIR} && python m3_edge_processor.py"),
    ("PREDICATE_EVOLVER", f"cd /d {BASE_DIR} && python predicates_evolver.py"),
    ("M4", f"cd /d {BASE_DIR} && python m4_weight_calculator.py"),
    ("CALIBRATION", f"cd /d {BASE_DIR} && python calibration_system.py"),
    ("M5", f"cd /d {BASE_DIR} && python m5_gap_analyzer.py"),
]

def main():
    for step_name, command in STEPS:
        print(f"\n{'='*70}")
        print(f"[PIPELINE] Шаг: {step_name}")
        print(f"{'='*70}")
        
        result = subprocess.run(command, shell=True, capture_output=False)
        
        if result.returncode != 0:
            print(f"[ERROR] Шаг {step_name} завершился с кодом {result.returncode}")
    
    print(f"\n{'='*70}")
    print("[PIPELINE] ВСЕ ШАГИ ЗАВЕРШЕНЫ")
    print(f"{'='*70}")

if __name__ == "__main__":
    main()
