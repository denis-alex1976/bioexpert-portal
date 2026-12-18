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
    req = urllib.request.Request("https://deepseek.com", data=pl, headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})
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
    sec = round(tot * (7.5 if ocr_pct > 25 else 3.2) + (18.0 if use_tier2 else 5.0), 1)
    usd_day = round(0.0022 * tot + (0.0065 if use_tier2 else 0.0), 4)
    usd_off = round(usd_day * 0.42, 4)
    return {"pages": tot, "ocr_pct": ocr_pct, "est_sec": sec, "usd_day": usd_day, "byn_day": round(usd_day * 3.25, 3), "usd_off": usd_off, "byn_off": round(usd_off * 3.25, 3), "is_offpeak": _is_minsk_offpeak()}

def parse_and_enrich_instruction(raw_text: str, file_name: str, category: str, api_key: str, use_reasoner_tier2: bool = True) -> Dict[str, Any]:
    t0 = time.time(); tc = (raw_text or str())[:18000]
    ch = hashlib.sha256(tc[:12000].encode("utf-8")).hexdigest()[:20]
    sa = "Определи категорию документа (detected_category: строго одно из vaccine, vet_drug, feed_additive) и извлеки 100% фактов СТРОГО из официальной инструкции без домыслов. JSON ключи: detected_category, trade_name, species, target_groups, vaccine_type, antigens_or_inn, indications, route, dose, regimen, age_start_days, compatibility, complications, withdrawal_milk_days, withdrawal_meat_days, packaging, shelf_life, approval_date, valid_until, reg_number, full_text_segmented, category_specific."
    r1 = _call_ds(api_key, "deepseek-chat", sa, f"Категория: {category}\nФайл: {file_name}\nТекст:\n{tc}")
    t1 = r1["data"]; tot_tok = r1["tokens"]; tot_usd = r1["usd"]
    sh = detect_species_shard(str(t1.get("species") or "КРС"))
    ag = str(t1.get("antigens_or_inn") or str()); ind = str(t1.get("indications") or str())
    hits = hybrid_search_kb(f"{ag} {ind}", species=sh, limit=6)
    ctx = chr(10).join([f"[{h.get('mf_id', str())}] ({h.get('sources', str())}): {h.get('fact_summary', str())}" for h in hits])
    t2: Dict[str, Any] = {"status": "disabled"}
    if use_reasoner_tier2 and ag:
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
    el_min = round((time.time() - t0) / 60.0, 2)
    try: cx.execute("INSERT INTO ingest_runs (ts, source_name, file_name, pages, cards_added, metrics_added, elapsed_sec, cost_usd, cost_byn, completeness_pct) VALUES (?,?,?,?,?,?,?,?,?,?)", (datetime.now().isoformat(), f"[Инструкция] {tn}", file_name, 1, 1, 0, round(el_min*60, 1), tot_usd, round(tot_usd*3.25, 4), 100.0))
    except Exception: pass
    cx.commit()
    return {"inst_id": iid, "category": fin_cat, "tier1": t1, "tier2": t2, "species_shard": sh, "elapsed_min": el_min, "usd": tot_usd, "tokens": tot_tok}
