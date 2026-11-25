# -*- coding: utf-8 -*-
"""Обновление kb_manifest.json -> v1.14 (Спринт 1.4-1.5: inherit + пересборка слоёв 1-4)."""
import json
from pathlib import Path

MANIFEST = Path("data/kb/kb_manifest.json")
d = json.load(open(MANIFEST, encoding="utf-8"))

# Обновляем счётчики
d["version"] = "v1.14"
d["date"] = "2026-11-06"
d["previous_version"] = "v1.13"

d["layers"]["01_deviations"] = {
    "rows": 237791,
    "no_ref": 35773,
    "no_ref_pct": 15.0,
    "significant": 60759,
    "normal": 141259,
    "severity": {
        "none": 141259,
        "moderate": 21580,
        "severe": 16208,
        "critical": 22971
    },
    "note": "Спринт 1.4: build_deviations.py пропатчен - использует inherit (D-034). no_ref 72.9% -> 15.0% (173310 -> 35773). Причина: inherit v1.3 (DRY, LACT, COWS_ALL, FRESH_1_14D, LACT_HIGH_YIELD, LACT_GENERAL). Остаток no_ref - GLO (нет COWS_ALL для GLO), HST (только CALVES), единичные. D-010: не выдумывать."
}

d["layers"]["02_complexes"] = {
    "animals": 8775,
    "significant_rows": 60759,
    "unique": 5375,
    "avg_deviations": 6.92,
    "top_complexes": [
        {"complex": ["CAPO4P_low"], "n": 173},
        {"complex": ["ALBGQ_low", "AMYL_high", "BILD_low", "CAPO4P_low", "KORI_high"], "n": 41},
        {"complex": ["AMYL_high", "BILD_low", "CAPO4P_low", "KORI_high"], "n": 36}
    ],
    "note": "Спринт 1.5: пересборка. unique 1110 -> 5375 (×4.8), avg_deviations 2.53 -> 6.92 (×2.7). Новые аналиты в комплексах: ALBGQ, AMYL, BILD, KORI, LIPA (были no_ref)."
}

d["layers"]["03_complex_to_pattern"] = {
    "file": "03_complex_to_pattern.jsonl",
    "rows": 5372,
    "prev_rows": 1093,
    "input_n_ge_2": 8583,
    "unique_complexes": 5372,
    "avg_confidence_top": 0.957,
    "prev_avg_confidence": 0.934,
    "note": "Спринт 1.5: пересборка. rows 1093 -> 5372 (×4.9), unique 359 -> 5372 (×15), conf 0.934 -> 0.957. Топ-комплексы с новыми аналитами: ALBGQ, AMYL, BILD, KORI."
}

d["layers"]["04_analyte_to_pattern"] = {
    "file": "04_analyte_to_pattern.jsonl",
    "rows": 190,
    "prev_rows": 170,
    "significant_rows_input": 60759,
    "unique_rules": 190,
    "avg_confidence_top": 0.737,
    "prev_avg_confidence": 0.794,
    "note": "Спринт 1.5: пересборка. rows 170 -> 190 (+20), conf 0.794 -> 0.737 (снизился, потому что новые аналиты ALBGQ/AMYL/BILD/KORI имеют меньше данных). D-017: не подгонять."
}

d["layers"]["08_group_patterns"] = {
    "groups": 10,
    "animals_total": 8811,
    "animals_with_llm": 7200,
    "top_groups": {
        "FRESH": {"n_animals": 2124, "n_protocols": 241, "top": [
            {"code": "PANCREOPATHY_SUSPECTED", "share": 0.679},
            {"code": "OSTEODYSTROPHY_ACIDOSIS_SUBCLINICAL", "share": 0.637},
            {"code": "ANEMIA_IRON_DEFICIENCY", "share": 0.607}
        ]},
        "DRY": {"n_animals": 2100, "n_protocols": 221, "top": [
            {"code": "OSTEODYSTROPHY_ACIDOSIS_SUBCLINICAL", "share": 0.719},
            {"code": "PANCREOPATHY_SUSPECTED", "share": 0.691},
            {"code": "ANEMIA_IRON_DEFICIENCY", "share": 0.568}
        ]},
        "LACT": {"n_animals": 1983, "n_protocols": 179, "top": [
            {"code": "PANCREOPATHY_SUSPECTED", "share": 0.676},
            {"code": "OSTEODYSTROPHY_ACIDOSIS_SUBCLINICAL", "share": 0.614},
            {"code": "ANEMIA_IRON_DEFICIENCY", "share": 0.575}
        ]}
    },
    "note": "Спринт 1.5: пересборка. 10 групп (те же). DRY OSTEODYSTROPHY 0.637 -> 0.719 (из-за inherit DRY->COWS_ALL)."
}

# Anomalies: добавить про остаток no_ref
anomalies = d.get("anomalies", [])
anomalies = [a for a in anomalies if "no_ref 89.2%" not in a and "no_ref 73.8%" not in a]
anomalies.append("Спринт 1.4: no_ref 72.9% -> 15.0%. Остаток: GLO (нет COWS_ALL для GLO), HST (только CALVES в LB), единичные. D-010: не выдумывать.")
anomalies.append("Спринт 1.5: avg_conf 04 снизился 0.794 -> 0.737. Причина: новые аналиты ALBGQ/AMYL/BILD/KORI - меньше данных, выше шум. D-017: не подгонять.")
d["anomalies"] = anomalies

# Notes: добавить запись
notes = d.get("notes", [])
notes.append("v1.14 (2026-11-06): Спринт 1.4-1.5. inherit v1.3 + патч build_deviations.py + пересборка 01-04, 08. no_ref 72.9% -> 15.0%. 02 unique 1110 -> 5375. 03 rows 1093 -> 5372, conf 0.934 -> 0.957.")
d["notes"] = notes

# Next
d["next"] = "Спринт 1.5: нормализация 29 паттернов v4.4 (middle->intermediate, between, flag, reference_range). Или Спринт 2: иммунная система М5 (preanalytics). Или Спринт 3: справочник аналитов М6."

json.dump(d, open(MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"[OK] kb_manifest.json -> v1.14")
print(f"     version: {d['version']}")
print(f"     date: {d['date']}")
print(f"     01 no_ref: {d['layers']['01_deviations']['no_ref']} ({d['layers']['01_deviations']['no_ref_pct']}%)")
print(f"     02 unique: {d['layers']['02_complexes']['unique']}")
print(f"     03 rows: {d['layers']['03_complex_to_pattern']['rows']} (conf {d['layers']['03_complex_to_pattern']['avg_confidence_top']})")
print(f"     04 rows: {d['layers']['04_analyte_to_pattern']['rows']} (conf {d['layers']['04_analyte_to_pattern']['avg_confidence_top']})")