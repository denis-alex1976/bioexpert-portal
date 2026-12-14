# check_m4_calibration.py
import json
from pathlib import Path

BASE_DIR = Path(__file__).parent
bench = json.load(open(BASE_DIR / 'm4_calibration_benchmark.json', encoding='utf-8'))
registry = json.load(open(BASE_DIR / 'predicates_registry.json', encoding='utf-8'))

weights = {}
weights.update(registry.get('core_predicates', {}))
weights.update(registry.get('extended_predicates', {}))
weights.update(registry.get('auto_discovered', {}))

ORIGIN_MODIFIERS = {
    'M1_EXTRACTED': 1.0,
    'M3_LLM_EVIDENCE_PROVED': 0.9,
    'M3_AI_REFINED': 0.8,
    'M3_AI_RESTORED': 0.7,
    'M3_DETERMINISTIC_COMPLEX': 0.6,
    'M3_DETERMINISTIC_DYNAMIC': 0.6
}

for s in bench['scenarios']:
    e = s['input_edge']
    p = str(e['relationship_type']).lower().strip()
    src = str(e['source']).lower().strip()
    tgt = str(e['target']).lower().strip()
    origin = e['origin']
    
    if src == tgt or p not in weights:
        action = 'REJECT'
        weight = 0.0
    else:
        action = 'ACCEPT'
        weight = round(weights.get(p, 0.5) * ORIGIN_MODIFIERS.get(origin, 0.5), 2)
    
    expected = s['expected_action']
    exp_w = s.get('expected_weight')
    
    status = 'PASS' if (action == expected and (action == 'REJECT' or exp_w == weight)) else 'FAIL'
    print(f"{s['id']}: action={action}, weight={weight} | expected: {expected}, {exp_w} → {status}")
