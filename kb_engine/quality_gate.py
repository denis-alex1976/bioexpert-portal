# kb_engine/quality_gate.py
import re
from typing import Any, Dict, List, Tuple
from kb_engine.nlp_normalizer import norm_ru_yo, stem_token_set

MODAL_NOISE = ("возможно", "вероятно", "предположительно", "может быть", "не исключено", "maybe", "possibly", "probably", "suggested")
META_NOISE = ("в данной статье", "авторы изучили", "целью исследования", "в настоящем обзоре", "this study aimed", "we investigated", "in this review")
HALLUCINATION_RE = (
    re.compile(r"печен[ьи]\s+(синтезирует|вырабатывает|производит)\s+(инсулин|кортизол|альдостерон|тироксин|пепсин|гемоглобин)", re.I),
    re.compile(r"печен[ьи]\s+содержит\s+(амилазу|липазу)", re.I),
)
MECHANISM_VERBS = ("ингибирует", "активирует", "повышает", "снижает", "увеличивает", "уменьшает", "стимулирует", "подавляет", "блокирует", "вызывает", "приводит к", "синтезирует", "метаболизирует", "связывает", "катализирует", "регулирует", "inhibits", "activates", "increases", "decreases", "induces", "suppresses", "causes")
METRIC_RE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|мг|г|кг|мкг|нг|мл|л|ммоль|мкмоль|нмоль|ме|ед|ч|мин|сут|дн|см|мм|ккал|мдж|mg|g|kg|ug|ng|ml|l|mmol|umol|iu|h|min|d|mmhg)", re.I)


def verify_quote_in_source(quote: str, source_text: str) -> float:
    """Проверяет наличие цитаты в тексте страницы (0..100)."""
    from kb_engine.text_sanitizer import _collapse_spaced_letters
    q = re.sub(r"\s+", " ", norm_ru_yo(_collapse_spaced_letters(quote)))
    s = re.sub(r"\s+", " ", norm_ru_yo(_collapse_spaced_letters(source_text)))
    if len(q) < 12 or not s:
        return 0.0
    if q in s:
        return 100.0
    try:
        from rapidfuzz import fuzz
        return float(fuzz.partial_ratio(q, s))
    except Exception:
        words = [w for w in q.split() if len(w) >= 4]
        if not words:
            return 0.0
        hits = sum(1 for w in words if w in s)
        return round((hits / len(words)) * 100, 1)


def evaluate_card_quality(card: Dict[str, Any], page_text: str = "") -> Tuple[bool, str, int]:
    """Оценивает качество карточки: (is_valid, reject_reason, quality_score_0_100)."""
    fact = str(card.get("fact_summary", "")).strip()
    if len(fact) < 45:
        return False, "too_short_fact", 0
    low = norm_ru_yo(fact)
    if any(m in low for m in META_NOISE):
        return False, "meta_description", 0
    if any(m in low for m in MODAL_NOISE):
        return False, "modal_speculation", 0
    for rx in HALLUCINATION_RE:
        if rx.search(low):
            return False, "physiological_hallucination", 0

    if "(?)" in fact:
        return False, "uncertain_chart_axis", 0
    metrics = [str(m).strip() for m in (card.get("metrics_extracted") or []) if str(m).strip()]
    bare_nums = sum(1 for m in metrics if re.fullmatch(r"-?\d+(?:[.,]\d+)?", m))
    s_metrics = card.get("structured_metrics") or []
    valid_sm = 0
    for sm in s_metrics:
        if not isinstance(sm, dict):
            continue
        mn, mx = sm.get("min"), sm.get("max")
        if isinstance(mn, (int, float)) and isinstance(mx, (int, float)) and mn > mx:
            return False, f"inverted_range:{mn}>{mx}", 0
        if any(isinstance(sm.get(k), (int, float)) for k in ("min", "max", "exact")):
            valid_sm += 1
    if len(metrics) >= 10 and valid_sm == 0 and (bare_nums / len(metrics)) > 0.5:
        return False, "unlabeled_chart_number_dump", 0
    has_metrics = bool(metrics) or valid_sm > 0 or bool(METRIC_RE.search(fact))
    chain = str(card.get("pathogenesis_chain", "")).strip()
    is_norm = card.get("confidence_type") in ("Стандарт / Мета-анализ", "Физиология / Норма") or card.get("chain_role") == "Физиология / Норма"
    has_mech = ("->" in chain and len(chain) >= 18) or any(v in low for v in MECHANISM_VERBS) or (is_norm and has_metrics)

    if not has_metrics and not has_mech:
        return False, "water_no_metrics_or_mechanism", 15

    quote = str(card.get("exact_quote", "")).strip()
    q_score = verify_quote_in_source(quote, page_text) if page_text else 80.0
    if page_text and quote and q_score < (45.0 if is_norm else 62.0):
        return False, f"unverified_quote:{int(q_score)}", 20

    score = 45 + (25 if has_metrics else 0) + (15 if has_mech else 0) + (15 if q_score >= 78 else 5)
    return True, "ok", min(100, score)


def find_semantic_duplicate(new_card: Dict[str, Any], existing_cards: List[Dict[str, Any]], threshold: float = 0.72) -> int:
    """Возвращает индекс дубля в existing_cards или -1, если карточка уникальна."""
    new_set = stem_token_set(f"{new_card.get('species', '')} {new_card.get('fact_summary', '')}")
    if len(new_set) < 4:
        return -1
    for idx, old in enumerate(existing_cards):
        old_set = old.get("_stem_cache")
        if old_set is None:
            old_set = stem_token_set(f"{old.get('species', '')} {old.get('fact_summary', '')}")
            old["_stem_cache"] = old_set
        inter = len(new_set & old_set)
        union = len(new_set | old_set)
        if union > 0 and (inter / union) >= threshold:
            return idx
    return -1
