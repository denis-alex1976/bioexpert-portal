
class _ReqResp:
    def __init__(self, r): self._r = r; self.status = r.status_code
    def read(self): return self._r.content
    def __enter__(self): return self
    def __exit__(self, *a): self._r.close()

def _requests_urlopen(req, timeout=55):
    import requests
    hdrs = dict(req.header_items()) if hasattr(req, "header_items") else {}
    hdrs.setdefault("User-Agent", "BioExpertPortal/1.0")
    if getattr(req, "data", None) is not None:
        r = requests.post(req.full_url, data=req.data, headers=hdrs, timeout=timeout)
    else:
        r = requests.get(req.full_url, headers=hdrs, timeout=timeout)
    r.raise_for_status()
    return _ReqResp(r)

import ast
import re, time, json, hashlib, urllib.request
from datetime import datetime
from typing import Any, Dict, List
from kb_engine.kb_storage import get_kb_conn, detect_species_shard, upsert_card_to_sqlite
from kb_engine.hybrid_search import hybrid_search_kb
from kb_engine.quality_gate import evaluate_and_sanitize_card

def _clean_ocr_inst_symbols(s: str) -> str:
    t = str(s or "")
    for a, b in [("ЖоПВР", "№ПВР"), ("М2ПВР", "№ПВР"), ("§Е", "gE"), ("§E", "gE"), ("см^", "см³"), ("км^", "км²"), ("1§ ТЦ", "lg ТЦ")]:
        t = t.replace(a, b)
    return t

def _safe_age_days(v) -> int:
    s = str(v or "").lower()
    m = re.search(r"\d+", s)
    if not m: return 0
    val = int(m.group(0))
    if any(w in s for w in ["нед", "week"]): return val * 7
    if any(w in s for w in ["мес", "month"]): return val * 30
    return val

def _safe_int(v) -> int:
    m = re.search(r"\d+", str(v or ""))
    return int(m.group(0)) if m else 0

def _safe_float(v) -> float:
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or "").replace(",", "."))
    return float(m.group(0)) if m else 0.0

def _is_minsk_offpeak() -> bool:
    hm = (datetime.utcnow().hour + 3) % 24; mm = datetime.utcnow().minute
    return (hm > 19 or (hm == 19 and mm >= 30)) or (hm < 3 or (hm == 3 and mm <= 30))

def _safe_json_loads(s: str) -> dict:
    raw = (s or "{}").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I).strip()
    fixed = re.sub(r'\\u(?![0-9a-fA-F]{4})', r'\\\\u', raw)
    fixed = re.sub(r'\\(?!["\\/bfnrtu])', r'\\\\', fixed)
    for _ in range(40):
        try:
            res = json.loads(fixed, strict=False)
            return res if isinstance(res, dict) else {}
        except json.JSONDecodeError as je:
            if "Extra data" in je.msg and "{" in fixed:
                res = json.JSONDecoder(strict=False).raw_decode(fixed[fixed.find("{"):])
                return res if isinstance(res, dict) else {}
            if "Invalid \\escape" in je.msg and 0 <= je.pos < len(fixed):
                bs = fixed.rfind('\\', max(0, je.pos - 2), je.pos + 1)
                if bs >= 0:
                    fixed = fixed[:bs] + '\\\\' + fixed[bs + 1:]
                    continue
            if "Expecting ',' delimiter" in je.msg and je.pos > 0:
                q_idx = fixed.rfind('"', 0, je.pos)
                if q_idx > 0 and fixed[q_idx - 1] != '\\':
                    fixed = fixed[:q_idx] + '\\"' + fixed[q_idx + 1:]
                    continue
            break
    try:
        py_lit = fixed.replace(": true", ": True").replace(": false", ": False").replace(": null", ": None")
        res = ast.literal_eval(py_lit)
        return res if isinstance(res, dict) else {}
    except Exception:
        try:
            m = re.search(r"\{.*\}", fixed, flags=re.S)
            return json.loads(m.group(0), strict=False) if m else {}
        except Exception:
            return {}

def compute_instruction_hash(raw_text: str) -> str:
    from kb_engine.text_sanitizer import sanitize_extracted_text
    tc = _clean_ocr_inst_symbols(sanitize_extracted_text(raw_text or ""))[:18000]
    return hashlib.sha256(tc[:12000].encode("utf-8")).hexdigest()[:20]

def _norm_trade_key(name: str) -> str:
    s = re.sub(r"[®™«»\"'()\[\]]", " ", (name or "").lower())
    s = re.sub(r"(_?инструкц[а-яё0-9._-]*|\b\d{2}\.\d{2}\.\d{4}\b|\b20\d{2}\s*год\b|\.pdf$|\.docx?$)", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def find_existing_instruction(cx, raw_text: str, file_name: str):
    ch = compute_instruction_hash(raw_text)
    row = cx.execute("SELECT inst_id, trade_name FROM product_instructions WHERE content_hash=?", (ch,)).fetchone()
    if row:
        return row
    gname = guess_trade_name_from_text(raw_text, file_name)
    gk, fk = _norm_trade_key(gname), _norm_trade_key(file_name)
    if len(gk) >= 6 or len(fk) >= 6:
        for iid, tn in cx.execute("SELECT inst_id, trade_name FROM product_instructions").fetchall():
            tk = _norm_trade_key(tn)
            if len(tk) >= 6 and (tk == gk or tk == fk):
                return (iid, tn)
    return None

def cleanup_superseded_instruction(cx, new_iid: str, content_hash: str, trade_name: str, antigens: str) -> int:
    old_ids = {r[0] for r in cx.execute("SELECT inst_id FROM product_instructions WHERE content_hash=? AND inst_id!=?", (content_hash, new_iid)).fetchall()}
    tk = _norm_trade_key(trade_name)
    ak = re.sub(r"\s+", " ", (antigens or "").lower().strip())[:80]
    if len(tk) >= 6:
        for oid, otn, oag in cx.execute("SELECT inst_id, trade_name, antigens_or_inn FROM product_instructions WHERE inst_id!=?", (new_iid,)).fetchall():
            if _norm_trade_key(otn) == tk and (not ak or re.sub(r"\s+", " ", (oag or "").lower().strip())[:80] == ak):
                old_ids.add(oid)
    for oid in old_ids:
        for tbl in ("product_instructions", "instructions_fts", "instruction_embeddings"):
            cx.execute(f"DELETE FROM [{tbl}] WHERE inst_id=?", (oid,))
        for ctbl in ("cards", "cards_fts", "card_embeddings"):
            cx.execute(f"DELETE FROM [{ctbl}] WHERE mf_id LIKE ?", (f"MF-{oid}%",))
    return len(old_ids)

def _call_ds(api_key: str, model: str, sys_p: str, usr_p: str) -> Dict[str, Any]:
    u_chat = "https://" + ".".join(["api", "deepseek", "com"]) + "/chat/completions"
    pl = json.dumps({"model": model, "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}], "response_format": {"type": "json_object"}, "temperature": 0.1}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(u_chat, data=pl, headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    last_err = None
    for _att in range(3):
        try:
            with _requests_urlopen(req, timeout=240) as resp:
                raw_resp = resp.read().decode("utf-8")
                break
        except Exception as _net_e:
            last_err = _net_e
            time.sleep(3 * (_att + 1))
    else:
        raise last_err
    d = json.loads(raw_resp)
    u = d.get("usage") or {}
    in_t = int(u.get("prompt_tokens") or 0)
    out_t = int(u.get("completion_tokens") or 0)
    mult = 0.5 if _is_minsk_offpeak() else 1.0
    usd = round(((in_t / 1e6) * (0.55 if "reasoner" in model else 0.27) + (out_t / 1e6) * (2.19 if "reasoner" in model else 1.10)) * mult, 5)
    return {"data": _safe_json_loads(d["choices"][0]["message"]["content"]), "tokens": in_t + out_t, "usd": usd}

def probe_instruction_xray(file_bytes: bytes, file_name: str, use_tier2: bool = True) -> Dict[str, Any]:
    from pilot_kb_lab import extract_pages_from_uploaded_doc
    pages = extract_pages_from_uploaded_doc(type("F", (), {"name": file_name, "getvalue": lambda s: file_bytes})())
    tot = max(1, len(pages))
    ocr_p = sum(1 for p in pages if p.get("is_ocr") or len(str(p.get("text", str())).strip()) < 80)
    ocr_pct = round(ocr_p * 100 / tot)
    sec = round(tot * (9.5 if ocr_pct > 25 else 5.5) + (38.0 if use_tier2 else 8.0), 1)
    from kb_engine.deepseek_pricing import estimate_batch_cache_economics
    usd_day = estimate_batch_cache_economics(1, 320, 1400 * tot, 950 if use_tier2 else 550)["with_cache_usd"]
    usd_off = usd_day
    return {"pages": tot, "ocr_pct": ocr_pct, "est_sec": sec, "usd_day": usd_day, "byn_day": round(usd_day * 3.25, 3), "usd_off": usd_off, "byn_off": round(usd_off * 3.25, 3), "is_offpeak": _is_minsk_offpeak()}

TIER2_V2_PROMPT = (
    "Ты — ветеринарный патофизиолог, эпизоотолог и фармаколог. Сформируй глубокую прикладную аналитическую справку (Tier 2 v2.0) "
    "СТРОГО по официальной инструкции, базе знаний kb.sqlite и авторитетным источникам (WOAH, Merck Vet Manual, EMA/EFSA) без домыслов "
    "(если верифицированных данных по пункту нет — пиши: нет верифицированных данных). Верни ТОЛЬКО JSON с ключами: "
    "tier2_version (строго '2.0'), object_name, pathogenesis_and_tropism (входные ворота, органы-мишени, звенья патогенеза, возраст уязвимости), "
    "optimal_vaccination_window (оптимальный возраст/срок ввода с учётом колостральных антител MDA и сроков выработки иммунитета), "
    "serovariants_and_cross_protection (серотипы/штаммы возбудителя и наличие/отсутствие перекрёстной защиты), "
    "transmission_and_interruption (пути передачи и конкретные меры разрыва эпизоотической цепи), "
    "associative_infections_logic (типичные микст-инфекции и диагностические маркеры первопричины), "
    "shedding_or_kinetics, virulence_or_efficacy, mda_or_metabolic_impact, "
    "grounding_boundary (чёткое разделение: что взято из текста инструкции, а что из научной справки), source_citations."
)

def get_tier2_audit_counts(cx=None) -> Dict[str, int]:
    cx = cx or get_kb_conn()
    rows = cx.execute("SELECT tier2_scientific_json FROM product_instructions").fetchall()
    tot = len(rows); need_v2 = 0; stale_30d = 0
    now_dt = datetime.now()
    for (raw_j,) in rows:
        try: d = json.loads(raw_j or "{}")
        except Exception: d = {}
        if not isinstance(d, dict) or d.get("tier2_version") != "2.0":
            need_v2 += 1
        else:
            ts = str(d.get("tier2_updated_at") or "")
            try:
                if (now_dt - datetime.fromisoformat(ts[:19])).days >= 30: stale_30d += 1
            except Exception:
                pass
    return {"total": tot, "need_v2": need_v2, "stale_30d": stale_30d}

def upgrade_instructions_tier2_v2(api_key: str, mode: str = "upgrade_v2", limit: int = 0, progress_cb=None, stop_check_cb=None) -> Dict[str, Any]:
    cx = get_kb_conn()
    rows = cx.execute("SELECT inst_id, category, trade_name, species_shard, antigens_or_inn, indications, route, dose, regimen, complications, tier2_scientific_json, source_file FROM product_instructions").fetchall()
    now_dt = datetime.now(); todo = []
    for r in rows:
        try: d = json.loads(r[10] or "{}")
        except Exception: d = {}
        is_v2 = isinstance(d, dict) and d.get("tier2_version") == "2.0"
        if mode == "monthly_refresh":
            if not is_v2: todo.append(r)
            else:
                try:
                    if (now_dt - datetime.fromisoformat(str(d.get("tier2_updated_at") or "")[:19])).days >= 30: todo.append(r)
                except Exception: pass
        elif not is_v2:
            todo.append(r)
    total_todo = len(todo)
    if limit and int(limit) > 0: todo = todo[:int(limit)]
    done_n, tot_usd, tot_tok, stopped_reason = 0, 0.0, 0, ""
    for idx, r in enumerate(todo, 1):
        if stop_check_cb:
            sr = stop_check_cb()
            if sr:
                stopped_reason = sr; break
        iid, cat, tn, sh, ag, ind, rt, ds, rg, cmp, old_t2, sf = r
        if progress_cb: progress_cb(idx, len(todo), tn)
        ctx = "\n".join([f"- {x['fact_summary']}" for x in hybrid_search_kb(f"{ag} {ind}"[:180], species=sh, limit=5)])
        usr_q = f"Препарат: {tn} | Категория: {cat} | Вид: {sh}\nВозбудитель/ДВ: {ag}\nПоказания: {ind}\nСхема/доза: {ds}; {rg}; путь: {rt}\nКонтекст kb.sqlite:\n{ctx or 'нет записей'}"
        res = _call_ds(api_key, "deepseek-chat", TIER2_V2_PROMPT, usr_q)
        t2_new = res["data"] if isinstance(res.get("data"), dict) else {}
        if t2_new:
            t2_new["tier2_version"] = "2.0"
            t2_new["tier2_updated_at"] = datetime.now().isoformat()
            cx.execute("UPDATE product_instructions SET tier2_scientific_json=? WHERE inst_id=?", (json.dumps(t2_new, ensure_ascii=False), iid))
            index_instruction_to_kb_layers(cx, iid, tn, cat, sh, sh, ag, ind, {"route": rt, "dose": ds, "regimen": rg, "complications": cmp}, t2_new, "", sf)
            cx.commit(); done_n += 1
        tot_usd = round(tot_usd + float(res.get("usd", 0.0)), 5)
        tot_tok += int(res.get("tokens", 0))
    return {"upgraded": done_n, "remaining": max(0, total_todo - done_n), "usd": tot_usd, "tokens": tot_tok, "stopped_reason": stopped_reason}

def parse_and_enrich_instruction(raw_text: str, file_name: str, category: str, api_key: str, use_reasoner_tier2: bool = True, progress_cb=None) -> Dict[str, Any]:
    t0 = time.time(); from kb_engine.text_sanitizer import sanitize_extracted_text
    tc = _clean_ocr_inst_symbols(sanitize_extracted_text(raw_text or str()))[:18000]
    ch = hashlib.sha256(tc[:12000].encode("utf-8")).hexdigest()[:20]
    sa = "Определи категорию документа (detected_category: строго одно из vaccine, vet_drug, feed_additive) и извлеки 100% фактов СТРОГО из официальной инструкции без домыслов. JSON ключи: detected_category, trade_name, species, target_groups, vaccine_type, antigens_or_inn, indications, route, dose, regimen, age_start_days, compatibility, complications, withdrawal_milk_days, withdrawal_meat_days, packaging, shelf_life, approval_date, valid_until, reg_number, full_text_segmented, category_specific."
    if progress_cb: progress_cb("Шаг 2/3: Извлечение 100% фактов инструкции (Tier 1)...")
    r1 = _call_ds(api_key, "deepseek-chat", sa, f"Категория: {category}\nФайл: {file_name}\nТекст:\n{tc}")
    t1 = r1["data"]; tot_tok = r1["tokens"]; tot_usd = r1["usd"]
    sh = detect_species_shard(f"{t1.get('species') or ''} {t1.get('target_groups') or ''} {t1.get('indications') or ''}" or "КРС")
    ag = str(t1.get("antigens_or_inn") or str()); ind = str(t1.get("indications") or str())
    hits = hybrid_search_kb(f"{ag} {ind}", species=sh, limit=6)
    ctx = chr(10).join([f"[{h.get('mf_id', str())}] ({h.get('sources', str())}): {h.get('fact_summary', str())}" for h in hits])
    t2: Dict[str, Any] = {"status": "disabled"}
    if use_reasoner_tier2 and ag:
        if progress_cb: progress_cb("Шаг 3/3: Глубокая аналитика возбудителя/ДВ (Tier 2)...")
        sb = TIER2_V2_PROMPT
        r2 = _call_ds(api_key, "deepseek-reasoner", sb, f"Объект: {ag}\nКонтекст kb.sqlite:\n{ctx or 'нет записей'}")
        t2 = r2["data"]; tot_tok += r2["tokens"]; tot_usd = round(tot_usd + r2["usd"], 5)
    iid = "INST-" + datetime.now().strftime("%y%m%d") + "-" + ch[:6].upper()
    tn = str(t1.get("trade_name") or file_name)
    cx = get_kb_conn()
    cleanup_superseded_instruction(cx, iid, ch, tn, ag)
    det_cat = str(t1.get("detected_category") or str()).strip()
    fin_cat = det_cat if (category == "auto" and det_cat in ("vaccine", "vet_drug", "feed_additive")) else ("vet_drug" if category == "auto" else category)
    cx.execute("INSERT OR REPLACE INTO product_instructions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (iid, ch, fin_cat, tn, sh, str(t1.get("target_groups") or str()), str(t1.get("vaccine_type") or str()), ag, ind, str(t1.get("route") or str()), str(t1.get("dose") or str()), str(t1.get("regimen") or str()), _safe_age_days(t1.get("age_start_days")), str(t1.get("compatibility") or str()), str(t1.get("complications") or str()), _safe_float(t1.get("withdrawal_milk_days")), _safe_float(t1.get("withdrawal_meat_days")), str(t1.get("packaging") or str()), str(t1.get("shelf_life") or str()), json.dumps(t1.get("category_specific") or {}, ensure_ascii=False), json.dumps(t2, ensure_ascii=False), file_name, "tier_1", datetime.now().isoformat(), str(t1.get("approval_date") or str()), str(t1.get("valid_until") or str()), str(t1.get("reg_number") or str()), json.dumps(t1.get("full_text_segmented") or {}, ensure_ascii=False)))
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
        m = re.search(r"(?:препарата|вакцины|добавки)\s+«([^»]{3,70})»", ln, re.I)
        if m: return m.group(1).strip()
        if len(ln) <= 65 and sum(1 for c in ln if c.isupper()) >= max(4, len(ln)//2) and not any(w in ln.upper() for w in ["ИНСТРУКЦИЯ", "УТВЕРЖДАЮ", "СОСТАВ", "ОБЩИЕ", "РОССЕЛЬХОЗ", "СОГЛАСОВАНО", "МИНИСТЕРСТВО", "ДЕПАРТАМЕНТ", "ВЕТЕРИНАРН", "ПРИМЕНЕНИЮ", "УТВЕРЖДЕНА"]):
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
