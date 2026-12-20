import json
from typing import Any, Dict

SUBKEY_LABELS: Dict[str, Dict[str, str]] = {
    "ru": {
        "input_gates": "Входные ворота инфекции", "entry_gates": "Входные ворота инфекции",
        "target_organs": "Органы-мишени", "pathogenesis_links": "Звенья патогенеза",
        "age_vulnerability": "Возрастная уязвимость", "recommended_age_and_timing": "Рекомендуемый возраст и сроки",
        "recommended_age": "Рекомендуемый возраст", "primary_series": "Первичная серия иммунизации",
        "revaccination": "Ревакцинация", "mda_consideration": "Учёт колострального иммунитета (MDA)",
        "immune_response_timing": "Сроки формирования иммунитета", "immune_development": "Формирование иммунитета",
        "passive_immunity_note": "Особенность пассивной иммунизации", "pathogen_serotypes": "Серотипы и варианты возбудителя",
        "pathogen_variants": "Варианты возбудителя", "serotypes_and_strains": "Серотипы и штаммы",
        "bacterial_strains_in_product": "Штаммовый состав препарата", "vaccine_strains": "Вакцинные штаммы",
        "cross_protection": "Перекрёстная защита", "transmission_routes": "Пути передачи возбудителя",
        "interruption_measures": "Точки разрыва эпизоотической цепи", "typical_mixed_infections": "Типичные ассоциативные инфекции",
        "diagnostic_markers_of_primary_cause": "Диагностика первопричины (ПЦР / ИФА / бакпосев)",
        "from_instruction": "По официальной инструкции", "from_instruction_text": "По официальной инструкции",
        "from_scientific_reference": "Научно-клиническая справка", "no_verified_data": "Требует уточнения / нет данных в инструкции",
        "not_verified": "Требует уточнения / нет данных в инструкции",
    },
    "en": {
        "input_gates": "Entry portals", "entry_gates": "Entry portals",
        "target_organs": "Target organs", "pathogenesis_links": "Pathogenesis cascade",
        "age_vulnerability": "Age susceptibility window", "recommended_age_and_timing": "Recommended age & timing",
        "mda_consideration": "Maternal antibodies (MDA) window", "immune_response_timing": "Onset of immunity",
        "pathogen_serotypes": "Serotypes & strains", "cross_protection": "Cross-protection profile",
        "transmission_routes": "Transmission routes", "interruption_measures": "Biosecurity & transmission interruption",
        "typical_mixed_infections": "Mixed & secondary infections", "diagnostic_markers_of_primary_cause": "Primary cause diagnostics (PCR / ELISA)",
        "from_instruction": "Official instruction facts", "from_scientific_reference": "Scientific reference",
    }
}

def humanize_value(val: Any, lang: str = "ru", indent: int = 0) -> str:
    l = "en" if lang == "en" else "ru"
    lbls = SUBKEY_LABELS[l]
    if val is None:
        return ""
    if isinstance(val, str):
        s = val.strip()
        if (s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]")):
            try:
                return humanize_value(json.loads(s), lang=l, indent=indent)
            except Exception:
                return s
        return s
    if isinstance(val, list):
        parts = [humanize_value(x, lang=l, indent=indent) for x in val if str(x).strip()]
        return "; ".join(parts)
    if isinstance(val, dict):
        lines = []
        pad = "  " * indent
        for k, v in val.items():
            if k in ("tier2_version", "tier2_updated_at"):
                continue
            hv = humanize_value(v, lang=l, indent=indent + 1)
            if not hv:
                continue
            title = lbls.get(k) or k.replace("_", " ").capitalize()
            lines.append(f"{pad}- **{title}:** {hv}")
        return "\n".join(lines)
    return str(val)

def humanize_tier2_sections(t2_raw: Any, lang: str = "ru") -> Dict[str, str]:
    d = t2_raw if isinstance(t2_raw, dict) else {}
    if isinstance(t2_raw, str) and t2_raw.strip():
        try: d = json.loads(t2_raw)
        except Exception: d = {}
    out: Dict[str, str] = {}
    for k, v in d.items():
        if k in ("tier2_version", "tier2_updated_at"):
            continue
        txt = humanize_value(v, lang=lang)
        if txt:
            out[k] = txt
    return out
