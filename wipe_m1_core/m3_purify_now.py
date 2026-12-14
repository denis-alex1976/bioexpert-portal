# m3_purify_now.py
"""Применяет новый purifier к существующим рёбрам без перепрогона M3."""
import sys
import shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from m3_edge_processor import run_emergency_edge_purifier

BASE_DIR = Path(__file__).parent.resolve()
LIVER_DIR = (BASE_DIR / ".." / ".." / "LIVER").resolve()

# Копируем рёбра_графа_печени.jsonl → _sterile
src = LIVER_DIR / "рёбра_графа_печени.jsonl"
dst = LIVER_DIR / "рёбра_графа_печени_sterile.jsonl"

if src.exists():
    shutil.copy2(src, dst)
    with open(src, encoding='utf-8') as f:
        count = len([l for l in f if l.strip()])
    print(f"[COPY] {src.name} → {dst.name}")
    print(f"[COPY] Строк: {count}")
else:
    print(f"[ERROR] {src.name} не найден")
    sys.exit(1)

run_emergency_edge_purifier(LIVER_DIR)
print("[DONE] Purifier применён")