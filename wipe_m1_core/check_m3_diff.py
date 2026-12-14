# check_m3_diff.py
import json
from pathlib import Path

BASE_DIR = Path(__file__).parent.resolve()
LIVER_DIR = BASE_DIR / ".." / ".." / "LIVER"
LIVER_DIR = LIVER_DIR.resolve()

with open(BASE_DIR / "pipeline_calibration_standard.json", "r", encoding="utf-8") as f:
    calib = json.load(f)

actual = []
with open(LIVER_DIR / "рёбра_графа_печени_sterile.jsonl", "r", encoding="utf-8") as f:
    for line in f:
        if line.strip():
            actual.append(json.loads(line))

inversion_table = {"produces": "part_of", "synthesizes": "substrate_for"}
calib_set = set()

for edge in calib.get("M3_STAGE_INPUT", {}).get("edges", []):
    cat = edge.get("expected_category", "")
    if cat in ["DUP", "T1", "I2"]:
        continue
    src = edge.get("source", "").lower().strip()
    tgt = edge.get("target", "").lower().strip()
    pred = edge.get("relationship_type", "").lower().strip()
    if cat == "I1":
        if pred in inversion_table:
            src, tgt = tgt, src
            pred = inversion_table[pred]
    calib_set.add((src, tgt, pred))

actual_set = set()
for edge in actual:
    key = (
        edge.get("source", "").lower().strip(),
        edge.get("target", "").lower().strip(),
        edge.get("relationship_type", "").lower().strip()
    )
    actual_set.add(key)

missing = calib_set - actual_set
extra = actual_set - calib_set

print("ОТСУТСТВУЮЩИЕ (False Negatives):")
for src, tgt, pred in sorted(missing):
    print(f"  {src} --{pred}--> {tgt}")

print()
print("ЛИШНИЕ (False Positives):")
for src, tgt, pred in sorted(extra):
    print(f"  {src} --{pred}--> {tgt}")