import re, json, time, hashlib
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

RULESET_VERSION = '1.1.0'
UNIT_MAP = {'ме/л': 'ИЕ/л', 'me/л': 'ИЕ/л', 'u/l': 'ИЕ/л', 'iu/l': 'ИЕ/л', 'мг%': 'мг/дл'}
SPECIES_MAP = {'крс': ['крс', 'коров', 'тел', 'бык', 'bos taurus'], 'лошади': ['лошад', 'жереб', 'кобыл', 'equus'], 'свиньи': ['свин', 'порос', 'sus scrofa'], 'мрс': ['мрс', 'овц', 'овец', 'ягн', 'коз', 'ovis'], 'птица': ['птиц', 'кур', 'цыпл', 'бройл', 'gallus'], 'собаки': ['собак', 'щен', 'canis'], 'кошки': ['кошк', 'кот', 'felis']}

HOMO_MAP = str.maketrans({"a":"а","c":"с","e":"е","o":"о","p":"р","x":"х","y":"у","A":"А","B":"В","C":"С","E":"Е","H":"Н","K":"К","M":"М","O":"О","P":"Р","T":"Т","X":"Х"})
def _clean_ocr_text(txt: str) -> str:
    if not txt: return str()
    words = []
    for w in txt.split():
        if re.search(r"[А-Яа-яЁё]", w) and re.search(r"[A-Za-z]", w):
            w = w.translate(HOMO_MAP)
        words.append(w)
    return re.sub(r"\s+", " ", " ".join(words)).strip()

def _check_ocr(card: Dict[str, Any], notes: List[str]) -> None:
    eq = str(card.get('exact_quote') or '')
    if not eq and card.get('raw_ocr'):
        eq = _clean_ocr_text(str(card.get('raw_ocr') or ''))
        card['exact_quote'] = eq
    ru = len(re.findall(r'[А-Яа-яЁё]', eq))
    lat = len(re.findall(r'[A-Za-z]', eq))
    mix = len(re.findall(r'[А-Яа-яЁё][A-Za-z0-9]|[A-Za-z0-9][А-Яа-яЁё]', eq))
    fs_ru = len(re.findall(r'[А-Яа-яЁё]', str(card.get('fact_summary') or str())))
    if mix >= 8 or (ru > 15 and lat > 10 and (lat / max(1, ru + lat)) > 0.25) or (fs_ru > 5 and ru == 0 and lat > 12):
        card['raw_ocr'] = eq
        card['exact_quote'] = ''
        card['ocr_cleanup_queue'] = True
        notes.append('ocr_noise: quote moved to raw_ocr')

def _normalize_and_check_metrics(card: Dict[str, Any], notes: List[str]) -> None:
    fs = str(card.get('fact_summary') or '').lower()
    is_path = any(k in fs for k in ('падеж', 'летальн', 'смертн', 'заболеваем', 'гибел', 'патолог'))
    seen = set(); clean = []; dupes = 0
    for m in (card.get('structured_metrics') or []):
        if not isinstance(m, dict): continue
        if m.get('min') is None and m.get('max') is None and m.get('exact') is None: continue
        u_raw = str(m.get('unit') or '').strip()
        m['unit'] = UNIT_MAP.get(u_raw.lower(), u_raw)
        cond = str(m.get('condition') or '').strip().lower()
        if is_path and cond in ('', 'норма', 'normal'):
            m['condition'] = 'наблюдение'
            notes.append('metric_condition_fixed: norma->nablyudenie')
        y_str = str(m.get('year') or '')
        ym = re.findall(r'20\d{2}', y_str)
        if len(ym) >= 2: m['year_from'], m['year_to'] = int(ym[0]), int(ym[-1])
        elif len(ym) == 1: m['year_from'] = m['year_to'] = int(ym[0])
        sig = (str(m.get('analyte_canon') or '').lower(), str(m.get('species') or '').lower(), str(m.get('age_group') or '').lower(), str(m.get('condition') or '').lower(), m['unit'].lower(), m.get('year_from'), m.get('year_to'))
        if sig in seen: dupes += 1; continue
        seen.add(sig); clean.append(m)
    if dupes: notes.append(f'dedup_metrics: removed {dupes}')
    card['structured_metrics'] = clean

def _check_quote_coverage(card: Dict[str, Any], notes: List[str]) -> None:
    eq = str(card.get('exact_quote') or '').replace(',', '.')
    fs = str(card.get('fact_summary') or '').replace(',', '.')
    if not eq:
        notes.append('quote_missing')
        return
    nums = [n for n in re.findall(r'\b\d+(?:\.\d+)?\b', fs) if not (2000 <= float(n) <= 2030)]
    miss = [n for n in nums if n not in eq and n.rstrip('0').rstrip('.') not in eq]
    if miss:
        notes.append('quote_number_mismatch: ' + ','.join(miss[:4]))
    ms_note = str(card.get('modern_standard_note') or '').lower()
    if any(w in ms_note for w in ('некорректн', 'ошибочн', 'требует сверк', 'не подтвержд')):
        notes.append('modern_standard_warning')

def _detect_bio_matrix(txt: str) -> str:
    t = txt.lower()
    if any(w in t for w in ("молозив", "colostrum")): return "colostrum"
    if any(w in t for w in ("молок", "milk", "соматич", "scc", "mun")): return "milk"
    if any(w in t for w in ("моч", "urine", "урин")): return "urine"
    if any(w in t for w in ("рубец", "рубц", "rumen")): return "rumen"
    return "serum"

def _check_species(card: Dict[str, Any], notes: List[str]) -> None:
    sp = str(card.get('species') or '').lower()
    src_s = ' '.join(card.get('sources') or []).lower()
    txt = (str(card.get('fact_summary') or '') + ' ' + str(card.get('exact_quote') or '')).lower()
    is_comp = any(w in txt for w in ('в отличие от', 'по сравнению', 'unlike', 'whereas', 'compared to', 'у лошад', 'у свиней', 'у собак')) or any(w in src_s for w in ('анатоми', 'anatomy', 'dyce'))
    for k, stems in SPECIES_MAP.items():
        if k in sp and not any(st in txt for st in stems):
            other = [ok for ok, ost in SPECIES_MAP.items() if ok != k and any(st in txt for st in ost)]
            if other and ',' not in sp and 'все' not in sp and not is_comp:
                notes.append(f'species_conflict: {k} vs {other[0]}')
            else:
                notes.append(f'species_unconfirmed_in_quote: {k}')

def _check_source(card: Dict[str, Any], notes: List[str]) -> None:
    s = ' '.join(card.get('sources') or []).lower()
    if not s or 'не указан' in s or 'unknown' in s:
        card['source_tier'] = 'tier_3' if len(str(card.get('exact_quote') or '').strip()) >= 25 else 'unverified'
        notes.append('source_unidentifiable')
    elif any(k in s for k in ('nasem', 'national academies', 'national research council', 'nrc (', '(nrc)', 'nrc,', 'nrc ', 'clsi', 'eucast', 'тр тс', 'еаэс', 'гост')):
        card['source_tier'] = 'tier_1'
    elif any(k in s for k in ('latimer', 'duncan', 'prasse', 'veterinary laboratory', 'петровск', 'витебск', 'нормативные требования', 'вгавм', '2011', '2019', '202', 'dyce', 'анатоми')):
        card['source_tier'] = 'tier_2'
    elif 'кондрахин' in s:
        card['source_tier'] = 'tier_4'
    else:
        card['source_tier'] = 'tier_3'

def _check_conflicts(card: Dict[str, Any], idx: Dict[str, List[Dict[str, Any]]], notes: List[str]) -> None:
    confs = []
    full_t = f"{card.get('fact_summary') or ''} {card.get('exact_quote') or ''}"
    mat = _detect_bio_matrix(full_t)
    age_g = str(card.get('age_group') or '').lower()
    if not age_g:
        age_g = 'calf' if any(w in full_t.lower() for w in ('телён', 'телят', 'calf', 'calves', 'новорожд')) else 'adult'
    for m in (card.get('structured_metrics') or []):
        key = '|'.join([str(m.get('analyte_canon') or '').lower(), str(m.get('species') or '').lower(), str(m.get('unit') or '').lower(), mat, age_g])
        lo, hi = m.get('min'), m.get('max')
        if lo is None or hi is None: continue
        for prev in idx.get(key, []):
            if prev.get('card_id') == card.get('mf_id'): continue
            plo, phi = prev.get('min'), prev.get('max')
            if plo is not None and phi is not None and (hi < plo * 0.65 or lo > phi * 1.35):
                cid = prev['card_id']
                confs.append({'card_id': cid, 'type': 'numeric_range', 'detail': f'[{mat}/{age_g}] {lo}-{hi} vs {plo}-{phi}'})
                notes.append(f'numeric_conflict_with: {cid}')
        idx.setdefault(key, []).append({'card_id': card.get('mf_id'), 'min': lo, 'max': hi})
    if confs: card['conflict_with'] = confs

def _resolve_status(notes: List[str]) -> str:
    joined = ' '.join(notes)
    if 'conflict' in joined: return 'conflict'
    if 'ocr_noise' in joined or 'quote_missing' in joined: return 'unverified'
    if 'mismatch' in joined or 'unconfirmed' in joined or 'modern_standard_warning' in joined or 'source_unidentifiable' in joined: return 'partially_confirmed'
    return 'confirmed'

def evaluate_and_sanitize_card(card: Dict[str, Any], idx: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> Tuple[Dict[str, Any], Dict[str, List[Dict[str, Any]]]]:
    if idx is None: idx = {}
    notes: List[str] = []
    _check_ocr(card, notes)
    _normalize_and_check_metrics(card, notes)
    _check_quote_coverage(card, notes)
    _check_species(card, notes)
    _check_source(card, notes)
    _check_conflicts(card, idx, notes)
    card['status'] = _resolve_status(notes)
    card['ruleset_version'] = RULESET_VERSION
    card['quality_notes'] = '; '.join(notes) if notes else 'ok'
    return card, idx


def append_audit_log(log_path: Path, payload: Dict[str, Any]) -> None:
    prev_h = '0' * 64
    if log_path.exists():
        lns = [x for x in log_path.read_text(encoding='utf-8').splitlines() if x.strip()]
        if lns: prev_h = json.loads(lns[-1]).get('hash', prev_h)
    rec = {'ts': datetime.now().isoformat(), 'ruleset_version': RULESET_VERSION, **payload, 'prev_hash': prev_h}
    rec['hash'] = hashlib.sha256(json.dumps(rec, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    with log_path.open('a', encoding='utf-8') as f: f.write(json.dumps(rec, ensure_ascii=False) + '\n')

def run_unit_tests_10() -> Tuple[int, int]:
    cases = [
        ({'mf_id':'T1','species':'КРС','fact_summary':'Глюкоза 2.5 ммоль/л','exact_quote':'Глюкоза КРС 2.5 ммоль/л','sources':['ВГАВМ 2019']}, 'confirmed'),
        ({'mf_id':'T2','species':'КРС','fact_summary':'Воспаление','exact_quote':'<DapltirHT Bocna11e1-111e 6oJie3H','sources':['Кондрахин 2003']}, 'unverified'),
        ({'mf_id':'T3','species':'КРС','fact_summary':'Колики у лошадей','exact_quote':'Колики лошадей при завале','sources':['Кондрахин 2003']}, 'conflict'),
        ({'mf_id':'T4','species':'КРС','fact_summary':'Кальций 3.2 ммоль/л','exact_quote':'Кальций КРС 2.5 ммоль/л','sources':['ВГАВМ 2019']}, 'partially_confirmed'),
        ({'mf_id':'T5','species':'КРС','fact_summary':'Падеж телят 76%','exact_quote':'Падеж телят 76%','sources':['ВГАВМ 2019'],'structured_metrics':[{'analyte_canon':'падеж','species':'КРС','unit':'%','exact':76,'condition':'норма'}]}, 'confirmed'),
        ({'mf_id':'T6','species':'КРС','fact_summary':'Норма','exact_quote':'Норма КРС','sources':['Не указаны, 2024']}, 'unverified'),
        ({'mf_id':'T7','species':'КРС, лошади','fact_summary':'Белок КРС и лошади','exact_quote':'Белок у КРС и лошадей','sources':['ВГАВМ 2019']}, 'confirmed'),
        ({'mf_id':'T8','species':'КРС','fact_summary':'Амилаза КРС','exact_quote':'Амилаза КРС','sources':['ВГАВМ 2019'],'structured_metrics':[{'analyte_canon':'амилаза','species':'КРС','unit':'МЕ/л','min':10,'max':20},{'analyte_canon':'амилаза','species':'КРС','unit':'ИЕ/л','min':10,'max':20}]}, 'confirmed'),
        ({'mf_id':'T9','species':'КРС','fact_summary':'Амилаза КРС','exact_quote':'Амилаза КРС','sources':['ВГАВМ 2019'],'structured_metrics':[{'analyte_canon':'амилаза','species':'КРС','unit':'ИЕ/л','min':100,'max':400}]}, 'conflict'),
        ({'mf_id':'T10','species':'КРС','fact_summary':'Без цитаты','exact_quote':'','sources':['ВГАВМ 2019']}, 'unverified'),
    ]
    passed = 0; idx = {}
    for c, exp in cases:
        res, idx = evaluate_and_sanitize_card(c, idx)
        if res['status'] == exp: passed += 1
        else: print('FAIL:', c['mf_id'], 'got', res['status'], 'exp', exp, res['quality_notes'])
    return passed, len(cases)

def run_quality_gate_batch(apply_changes: bool = False) -> Dict[str, Any]:
    t0 = time.time(); idx = {}; st_cnt = Counter(); tier_cnt = Counter(); tot = 0; tot_m = 0
    kc = Path('knowledge_core')
    for fp in sorted(kc.glob('kb_*.jsonl')):
        out = []
        for ln in fp.read_text(encoding='utf-8').splitlines():
            if not ln.strip(): continue
            c, idx = evaluate_and_sanitize_card(json.loads(ln), idx)
            tot += 1; tot_m += len(c.get('structured_metrics') or [])
            st_cnt[c['status']] += 1; tier_cnt[c.get('source_tier','unknown')] += 1
            out.append(json.dumps(c, ensure_ascii=False))
        if apply_changes: fp.write_text('\n'.join(out) + '\n', encoding='utf-8')
    el = round(time.time() - t0, 3)
    rep = {'operation': 'quality_gate_full', 'mode': 'apply' if apply_changes else 'dry-run', 'total_cards': tot, 'total_metrics': tot_m, 'statuses': dict(st_cnt), 'tiers': dict(tier_cnt), 'elapsed_sec': el}
    append_audit_log(kc / ('kb_audit.jsonl' if apply_changes else 'kb_audit.dry-run.jsonl'), rep)
    return rep

def evaluate_card_quality(card: Dict[str, Any], page_text: str = "") -> Tuple[bool, str, float]:
    if not isinstance(card, dict):
        return False, "not_a_dict", 0.0
    fact = str(card.get("fact_summary") or "").strip()
    if len(fact) < 25:
        return False, "too_short_fact", 0.1
    sanitized, _ = evaluate_and_sanitize_card(dict(card))
    card.update(sanitized)
    notes = card.get("quality_notes") or []
    st = str(card.get("status") or "confirmed")
    score = 0.95 if st == "confirmed" else (0.75 if st == "partially_confirmed" else 0.55)
    if page_text and card.get("exact_quote"):
        q_toks = {w for w in str(card["exact_quote"]).lower().split() if len(w) > 3}
        if q_toks:
            p_low = page_text.lower()
            hit = sum(1 for w in q_toks if w in p_low) / len(q_toks)
            score = round(min(1.0, 0.5 + 0.5 * hit), 3)
            if hit < 0.25 and len(q_toks) >= 4:
                return False, "quote_not_on_page", score
    if "garbage_ocr" in " ".join(str(x) for x in notes).lower():
        return False, "garbage_ocr", 0.2
    return True, "", score
