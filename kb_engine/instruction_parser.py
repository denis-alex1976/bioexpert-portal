import re, time, json, hashlib, urllib.request
from datetime import datetime
from typing import Any, Dict, List
from kb_engine.kb_storage import get_kb_conn, detect_species_shard, upsert_card_to_sqlite
from kb_engine.hybrid_search import hybrid_search_kb
from kb_engine.quality_gate import evaluate_and_sanitize_card

def _is_minsk_offpeak() -> bool:
    hm = (datetime.utcnow().hour + 3) % 24; mm = datetime.utcnow().minute
    return (hm > 19 or (hm == 19 and mm >= 30)) or (hm < 3 or (hm == 3 and mm <= 30))

def _call_ds(api_key: str, model: str, sys_p: str, usr_p: str) -> Dict[str, Any]:
    pl = json.dumps({"model": model, "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}], "temperature": 0.0, "response_format": {"type": "json_object"}}).encode("utf-8")
    req = urllib.request.Request("https://api.deepseek.com/chat/completions", data=pl, headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=110) as r: d = json.loads(r.read().decode("utf-8"))
    u = d.get("usage") or {}
    pt, ct = int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)
    k_off = 0.42 if _is_minsk_offpeak() else 1.0
    rate = (0.00219 if "reasoner" in model else 0.00042) * k_off
    cost = round(((pt * 0.25 + ct) / 1000.0) * rate, 5)
    return {"data": json.loads(d["choices"][0]["message"]["content"]), "tokens": pt + ct, "usd": cost}

def probe_instruction_xray(file_bytes: bytes, file_name: str, use_tier2: bool = True) -> Dict[str, Any]:
    from pilot_kb_lab import extract_pages_from_uploaded_doc
    pages = extract_pages_from_uploaded_doc(type("F", (), {"name": file_name, "getvalue": lambda s: file_bytes})())
    tot = max(1, len(pages))
    ocr_p = sum(1 for p in pages if p.get("is_ocr") or len(str(p.get("text", str())).strip()) < 80)
    ocr_pct = round(ocr_p * 100 / tot)
    sec = round(tot * (9.5 if ocr_pct > 25 else 5.5) + (38.0 if use_tier2 else 8.0), 1)
    usd_day = round(0.0032 * tot + (0.0110 if use_tier2 else 0.0), 4)
    usd_off = round(usd_day * 0.42, 4)
    return {"pages": tot, "ocr_pct": ocr_pct, "est_sec": sec, "usd_day": usd_day, "byn_day": round(usd_day * 3.25, 3), "usd_off": usd_off, "byn_off": round(usd_off * 3.25, 3), "is_offpeak": _is_minsk_offpeak()}

def parse_and_enrich_instruction(raw_text: str, file_name: str, category: str, api_key: str, use_reasoner_tier2: bool = True, progress_cb=None) -> Dict[str, Any]:
    t0 = time.time(); from kb_engine.text_sanitizer import sanitize_extracted_text
    tc = sanitize_extracted_text(raw_text or str())[:18000]
    ch = hashlib.sha256(tc[:12000].encode("utf-8")).hexdigest()[:20]
    sa = "Определи категорию документа (detected_category: строго одно из vaccine, vet_drug, feed_additive) и извлеки 100% фактов СТРОГО из официальной инструкции без домыслов. JSON ключи: detected_category, trade_name, species, target_groups, vaccine_type, antigens_or_inn, indications, route, dose, regimen, age_start_days, compatibility, complications, withdrawal_milk_days, withdrawal_meat_days, packaging, shelf_life, approval_date, valid_until, reg_number, full_text_segmented, category_specific."
    if progress_cb: progress_cb("Шаг 2/3: Извлечение 100% фактов инструкции (Tier 1)...")
    r1 = _call_ds(api_key, "deepseek-chat", sa, f"Категория: {category}\nФайл: {file_name}\nТекст:\n{tc}")
    t1 = r1["data"]; tot_tok = r1["tokens"]; tot_usd = r1["usd"]
    sh = detect_species_shard(str(t1.get("species") or "КРС"))
    ag = str(t1.get("antigens_or_inn") or str()); ind = str(t1.get("indications") or str())
    hits = hybrid_search_kb(f"{ag} {ind}", species=sh, limit=6)
    ctx = chr(10).join([f"[{h.get('mf_id', str())}] ({h.get('sources', str())}): {h.get('fact_summary', str())}" for h in hits])
    t2: Dict[str, Any] = {"status": "disabled"}
    if use_reasoner_tier2 and ag:
        if progress_cb: progress_cb("Шаг 3/3: Глубокая аналитика возбудителя/ДВ (Tier 2)...")
        sb = "Ты — ветеринарный патофизиолог, эпизоотолог и фармаколог. Сформируй глубокую аналитическую справку СТРОГО по базе знаний и авторитетным источникам (WOAH, Merck Vet Manual, EMA/EFSA) без домыслов (если данных нет — пиши: нет верифицированных данных). JSON: object_name, pathogenesis_or_mechanism, stages_and_timing, shedding_or_kinetics, virulence_or_efficacy, serotypes_or_interactions, mda_or_metabolic_impact, source_citations."
        r2 = _call_ds(api_key, "deepseek-reasoner", sb, f"Объект: {ag}\nКонтекст kb.sqlite:\n{ctx or 'нет записей'}")
        t2 = r2["data"]; tot_tok += r2["tokens"]; tot_usd = round(tot_usd + r2["usd"], 5)
    iid = "INST-" + datetime.now().strftime("%y%m%d") + "-" + ch[:6].upper()
    tn = str(t1.get("trade_name") or file_name)
    cx = get_kb_conn()
    det_cat = str(t1.get("detected_category") or str()).strip()
    fin_cat = det_cat if (category == "auto" and det_cat in ("vaccine", "vet_drug", "feed_additive")) else ("vet_drug" if category == "auto" else category)
    cx.execute("INSERT OR REPLACE INTO product_instructions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (iid, ch, fin_cat, tn, sh, str(t1.get("target_groups") or str()), str(t1.get("vaccine_type") or str()), ag, ind, str(t1.get("route") or str()), str(t1.get("dose") or str()), str(t1.get("regimen") or str()), int(t1.get("age_start_days") or 0), str(t1.get("compatibility") or str()), str(t1.get("complications") or str()), float(t1.get("withdrawal_milk_days") or 0.0), float(t1.get("withdrawal_meat_days") or 0.0), str(t1.get("packaging") or str()), str(t1.get("shelf_life") or str()), json.dumps(t1.get("category_specific") or {}, ensure_ascii=False), json.dumps(t2, ensure_ascii=False), file_name, "tier_1", datetime.now().isoformat(), str(t1.get("approval_date") or str()), str(t1.get("valid_until") or str()), str(t1.get("reg_number") or str()), json.dumps(t1.get("full_text_segmented") or {}, ensure_ascii=False)))
    mf_c = {"mf_id": "MF-" + iid, "species": str(t1.get("species") or "КРС"), "fact_summary": f"{tn} ({ag}): доза {t1.get('dose', str())}, схема {t1.get('regimen', str())}, путь {t1.get('route', str())}. Каренция: молоко {t1.get('withdrawal_milk_days', 0)} дн., мясо {t1.get('withdrawal_meat_days', 0)} дн.", "pathogenesis_chain": str(t2.get("pathogenesis_or_mechanism") or str()), "exact_quote": tc[:450], "sources": [f"Официальная инструкция: {tn} ({file_name})"], "domains": ["Фармакология и иммунопрофилактика"]}
    c_ok, _ = evaluate_and_sanitize_card(mf_c)
    upsert_card_to_sqlite(cx, c_ok)
    index_instruction_to_kb_layers(cx, iid, tn, fin_cat, str(t1.get("species") or "КРС"), sh, ag, ind, t1, json.loads(json.dumps(t2)), tc, file_name)
    el_min = round((time.time() - t0) / 60.0, 2)
    try: cx.execute("INSERT INTO ingest_runs (ts, source_name, file_name, pages, cards_added, metrics_added, elapsed_sec, cost_usd, cost_byn, completeness_pct) VALUES (?,?,?,?,?,?,?,?,?,?)", (datetime.now().isoformat(), f"[Инструкция] {tn}", file_name, 1, 1, 0, round(el_min*60, 1), tot_usd, round(tot_usd*3.25, 4), 100.0))
    except Exception: pass
    cx.commit()
    return {"inst_id": iid, "category": fin_cat, "tier1": t1, "tier2": t2, "species_shard": sh, "elapsed_min": el_min, "usd": tot_usd, "tokens": tot_tok}

def guess_trade_name_from_text(raw_text: str, fallback_file: str) -> str:
    from kb_engine.text_sanitizer import sanitize_extracted_text
    clean = sanitize_extracted_text(raw_text or str())
    for ln in [x.strip() for x in clean.splitlines() if x.strip()][:28]:
        m = re.search(r"(?:?????????|???????|???????)\s+«([^»]{3,70})»", ln, re.I)
        if m: return m.group(1).strip()
        if len(ln) <= 65 and sum(1 for c in ln if c.isupper()) >= max(4, len(ln)//2) and not any(w in ln.upper() for w in ["ИНСТРУКЦИЯ", "УТВЕРЖДАЮ", "СОСТАВ", "ОБЩИЕ", "РОССЕЛЬХОЗ"]):
            return ln
    return fallback_file

def index_instruction_to_kb_layers(cx, inst_id: str, tn: str, cat: str, sp_txt: str, sh: str, ag: str, ind: str, t1: dict, t2: dict, raw_clean: str, fn: str):
    import numpy as np
    from kb_engine.hybrid_search import _get_text_vec
    from kb_engine.quality_gate import evaluate_and_sanitize_card
    from kb_engine.kb_storage import upsert_card_to_sqlite
    blob = f"{tn} {ag} {ind} {t1.get('route',str())} {t1.get('dose',str())} {t1.get('regimen',str())} {t1.get('complications',str())} {json.dumps(t2, ensure_ascii=False)}"
    cx.execute("DELETE FROM instructions_fts WHERE inst_id=?", (inst_id,))
    cx.execute("INSERT INTO instructions_fts VALUES (?,?,?,?,?,?,?,?,?)", (inst_id, tn, ag, ind, str(t1.get("route") or str()), str(t1.get("dose") or str()), str(t1.get("regimen") or str()), str(t1.get("complications") or str()), blob))
    vec = _get_text_vec(blob[:2000], 384).astype(np.float32).tobytes()
    cx.execute("INSERT OR REPLACE INTO instruction_embeddings VALUES (?,?)", (inst_id, vec))
    secs = [("1-DOSE", f"{tn} ({ag}): доза {t1.get('dose',str())}, способ {t1.get('route',str())}, схема {t1.get('regimen',str())}, возраст от {t1.get('age_start_days',0)} дн."), ("2-COMP", f"{tn}: противопоказания и осложнения — {t1.get('complications',str())}; совместимость — {t1.get('compatibility',str())}"), ("3-WITH", f"{tn}: каренция молоко {t1.get('withdrawal_milk_days',0)} дн., мясо {t1.get('withdrawal_meat_days',0)} дн., срок годности {t1.get('shelf_life',str())}")]
    if isinstance(t2, dict) and t2.get("pathogenesis_or_mechanism"): secs.append(("4-T2", f"{tn} ({ag}): {t2.get('pathogenesis_or_mechanism',str())} | Выделение/кинетика: {t2.get('shedding_or_kinetics',str())}"))
    for sfx, fsum in secs:
        c_ok, _ = evaluate_and_sanitize_card({"mf_id": f"MF-{inst_id}-{sfx}", "species": sp_txt, "fact_summary": fsum, "exact_quote": raw_clean[:420], "sources": [f"Официальная инструкция: {tn} ({fn})"], "domains": ["Фармакология и иммунопрофилактика"]})
        upsert_card_to_sqlite(cx, c_ok)

def search_instructions_hybrid(query: str, category: str = "all", species: str = "all", limit: int = 15) -> list:
    import numpy as np
    from kb_engine.kb_storage import get_kb_conn
    from kb_engine.hybrid_search import _get_text_vec
    cx = get_kb_conn(); q_clean = re.sub(r"[^\w\sа-яА-ЯёЁ-]", " ", query or str()).strip()
    if not q_clean: return [dict(r) for r in cx.execute("SELECT inst_id, category, trade_name, species_shard, vaccine_type, antigens_or_inn, dose, regimen FROM product_instructions ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
    qv = _get_text_vec(q_clean, 384); fts_q = " OR ".join([w + "*" for w in q_clean.split() if len(w) > 2])
    fts_ids = [r[0] for r in cx.execute("SELECT inst_id FROM instructions_fts WHERE instructions_fts MATCH ? LIMIT 40", (fts_q,)).fetchall()] if fts_q else []
    scored = []
    for r in cx.execute("SELECT p.inst_id, p.category, p.trade_name, p.species_shard, p.vaccine_type, p.antigens_or_inn, p.dose, p.regimen, e.vec FROM product_instructions p LEFT JOIN instruction_embeddings e ON p.inst_id=e.inst_id").fetchall():
        if category != "all" and r[1] != category: continue
        if species != "all" and r[3] != species: continue
        cos = float(np.dot(qv, np.frombuffer(r[8], dtype=np.float32))) if r[8] else 0.0
        bm = (1.0 / (1 + fts_ids.index(r[0]))) if r[0] in fts_ids else 0.0
        sc = round(cos * 0.65 + bm * 0.35, 4)
        if sc > 0.12 or r[0] in fts_ids: scored.append((sc, {"Релевантность": sc, "ID": r[0], "Категория": r[1], "Торговое название": r[2], "Вид": r[3], "Тип": r[4], "Состав/ДВ": r[5], "Доза": r[6], "Схема": r[7]}))
    scored.sort(key=lambda x: x[0], reverse=True); return [x[1] for x in scored[:limit]]
