import json
import sys
from pathlib import Path

pending_path = Path(__file__).parent / "predicates_pending.json"

if not pending_path.exists():
    sys.exit(1)

try:
    with open(pending_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    if len(data) >= 10:
        sys.exit(0)
    else:
        sys.exit(1)
except Exception:
    sys.exit(1)