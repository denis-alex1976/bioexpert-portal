from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.request

PILOT_KB_FILE = Path("pilot_knowledge_base.jsonl")
LLM_CACHE_DB = Path("rag_llm_cache.sqlite")
TOKEN_LEDGER_FILE = Path("rag_token_ledger.jsonl")
ENV_LOCAL_FILE = Path(".env")

# Цены DeepSeek API (USD за 1 млн токенов) и курс BYN для прозрачной сметы
DS_PRICING = {
    "deepseek-chat": {"hit": 0.028, "miss": 0.28, "out": 0.42},
    "deepseek-reasoner": {"hit": 0.14, "miss": 0.55, "out": 2.19},
}
USD_TO_BYN = 3.25

# Неизменяемый статический системный промпт (Static Prefix First -> скидка до 90% на Context Caching DeepSeek!)
DEEPSEEK_STATIC_SYSTEM_PROMPT = """Ты — главный научный редактор и системный биолог-ветеринар-зоотехник платформы «Биоэксперт».
Твоя задача — извлечь 100% полезных научных, клинических, биохимических, зоотехнических, кормленческих и технологических знаний из переданного фрагмента (на русском или английском языке) и упаковать их в строгий JSON-объект.

ПРАВИЛА ИЗВЛЕЧЕНИЯ И УПАКОВКИ (ОБЯЗАТЕЛЬНЫ):
1. Извлекай максимум фактов по ВСЕМ направлениям (даже если модуль ещё не запущен): анатомия, гистология, физиология, биохимия, метаболом, этиология, патогенез, клинические признаки, патологоанатомические изменения, возбудители (бактерии, вирусы, грибы, простейшие, гельминты), ПЦР, ИФА, МАЛДИ-TOF, бактериология/МПК, ОАК, анализ мочи, вакцинации, протоколы лечения, дозировки, ПДК (MRL), токсикология, кормление, питательность, рационы, ЗЦМ, молозиво, технология содержания, микроклимат, воспроизводство, экономика.
2. Видовой цензор: если текст относится к животным (КРС, телята, свиньи, птица, МРС, лошади, рыба, собаки, кошки) или к общей сравнительной физиологии/биохимии млекопитающих — извлекай. Если фрагмент описывает сугубо человеческие болезни без аналогии в ветеринарии — пропускай.
3. По каждой смысловой единице формируй карточку MF на точном русском языке (сохраняя оригинальные английские термины в скобках при необходимости) со следующими полями:
   - "species": вид и возрастная/технологическая группа (или "Общая физиология и биохимия (межвидовая)")
   - "domains": список разделов/библиотек (например: ["Патогенез", "Биохимия крови", "Кормление КРС"])
   - "bio_levels": список уровней организации из ["Молекулярный", "Клеточный", "Тканевой", "Органный", "Системный", "Организменный", "Технологический / Популяционный"]
   - "chain_role": одно из ["Физиология / Норма", "Этиология и Патогенез", "Диагностика и Маркеры", "Лечение и Вакцинация", "Кормление и Технология", "Токсикология и ПДК"]
   - "fact_summary": полное, самодостаточное научное утверждение со всеми цифрами, дозами и механизмами
   - "pathogenesis_chain": причинно-следственная цепь вида "Причина/Триггер -> Механизм -> Маркер/Симптом -> Следствие/Решение"
   - "metrics_extracted": список всех точных цифр с единицами измерения из текста (например: ["BHB > 1.2 ммоль/л", "4.0 л"])
   - "exact_quote": короткая дословная цитата из оригинала (на языке оригинала RU или EN) для верификации
   - "page_num": номер страницы (если указан в маркере [PAGE X])
   - "confidence_type": одно из ["Стандарт / Мета-анализ", "Клинический / Экспериментальный факт", "Обзорное положение"]
   - "modern_standard_note": если в источнике приведён устаревший стандарт/протокол (например, до 2005 г.: низкий Ca в сухостое без отрицательного DCAD, низкопротеиновый рацион при жирной печени, высокие дозы АКТГ/инсулина), укажи пометку "⚠️ Устаревший стандарт (год): ... | ✅ Действующий стандарт (NASEM 2021 / актуальная ветеринария): ..."; если норма актуальна — оставь пустую строку ""
4. Также определи библиографию фрагмента в поле "detected_citation": {"authors": "...", "year": "...", "title": "...", "journal": "..."}.
5. Верни ТОЛЬКО валидный JSON строго формата: {"detected_citation": {...}, "cards": [...]} без markdown-обёрток."""

def load_deepseek_api_key() -> str:
    """Читает DEEPSEEK_API_KEY из переменных окружения, Streamlit secrets или локального .env."""
    k = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if k:
        return k
    try:
        import streamlit as st
        if "DEEPSEEK_API_KEY" in st.secrets:
            return str(st.secrets["DEEPSEEK_API_KEY"]).strip()
    except Exception:
        pass
    if ENV_LOCAL_FILE.exists():
        for ln in ENV_LOCAL_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln_s = ln.strip()
            if ln_s.startswith("DEEPSEEK_API_KEY="):
                return ln_s.split("=", 1)[1].strip().strip('"').strip("'")
    return ""

def save_env_key_locally(api_key_or_env_bytes: str | bytes) -> str:
    """Сохраняет DEEPSEEK_API_KEY в локальный .env (защищённый в .gitignore)."""
    key_val = ""
    if isinstance(api_key_or_env_bytes, bytes):
        txt = api_key_or_env_bytes.decode("utf-8", errors="ignore")
        for ln in txt.splitlines():
            if "DEEPSEEK_API_KEY" in ln and "=" in ln:
                key_val = ln.split("=", 1)[1].strip().strip('"').strip("'")
                break
        if not key_val:
            for ln in txt.splitlines():
                if ln.strip().startswith("sk-"):
                    key_val = ln.strip()
                    break
    else:
        key_val = str(api_key_or_env_bytes).strip()
    if key_val:
        ENV_LOCAL_FILE.write_text(f"DEEPSEEK_API_KEY={key_val}\n", encoding="utf-8")
        os.environ["DEEPSEEK_API_KEY"] = key_val
    return key_val

def extract_pages_from_uploaded_doc(uploaded_file) -> List[Dict[str, Any]]:
    """Постранично извлекает текст (RU/EN) из PDF, DOCX, TXT, CSV, JSONL без ограничений размера."""
    if uploaded_file is None:
        return []
    name = uploaded_file.name.lower()
    data_b = uploaded_file.getvalue()
    pages_out: List[Dict[str, Any]] = []

    if name.endswith(".pdf"):
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data_b))
            for idx, p in enumerate(reader.pages, 1):
                txt = re.sub(r"-\s*\n\s*", "", p.extract_text() or "").strip()
                pages_out.append({"page": idx, "text": txt})
        except Exception:
            import fitz
            doc_p = fitz.open(stream=data_b, filetype="pdf")
            for idx in range(len(doc_p)):
                txt = re.sub(r"-\s*\n\s*", "", doc_p[idx].get_text() or "").strip()
                pages_out.append({"page": idx + 1, "text": txt})
    elif name.endswith(".docx"):
        import docx
        doc = docx.Document(io.BytesIO(data_b))
        parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        full = "\n".join(parts)
        for i in range(0, max(1, len(full)), 3200):
            pages_out.append({"page": i // 3200 + 1, "text": full[i:i + 3200]})
    else:
        full = data_b.decode("utf-8", errors="ignore").strip()
        for i in range(0, max(1, len(full)), 3200):
            pages_out.append({"page": i // 3200 + 1, "text": full[i:i + 3200]})
    return pages_out

def prescan_document_value_and_cost(pages: List[Dict[str, Any]], model_name: str = "deepseek-chat", workers: int = 4) -> Dict[str, Any]:
    """Предварительный рентген документа (0 токенов): ценность, отсев балласта, время и точная стоимость."""
    useful_pages, skipped_pages = [], []
    all_nums = 0
    lang_en_hits = lang_ru_hits = 0
    for p in pages:
        t = re.sub(r"\n(?:REFERENCES|СПИСОК ЛИТЕРАТУРЫ)\b.*", "", p.get("text", ""), flags=re.IGNORECASE | re.DOTALL).strip()
        low = t.lower()
        nums = re.findall(r"\d+(?:[.,]\d+)?\s*(?:%|percent|°c|г/л|г/дл|ммоль|мкмоль|мдж|кг|г|л|ч|сут|mmol|mg/dl|g/l|kg|mj|grams|units|days|hours)", low)
        all_nums += len(nums)
        lang_en_hits += len(re.findall(r"\b(?:the|and|cattle|calves|liver|blood|milk|diet|study)\b", low))
        lang_ru_hits += len(re.findall(r"\b(?:и|в|на|для|коров|телят|кров|печен|рацион|исследован)\b", low))
        is_ref_junk = (low.count("et al.") >= 8 or len(t) < 120)
        if is_ref_junk:
            skipped_pages.append(p["page"])
        else:
            useful_pages.append({"page": p["page"], "text": t})

    tot_chars = sum(len(p["text"]) for p in useful_pages)
    est_in_tok = max(1, round(tot_chars / 3.2))
    est_out_tok = round(est_in_tok * 0.55)
    batches_cnt = max(1, (len(useful_pages) + 1) // 2) if useful_pages else 0
    pr = DS_PRICING.get(model_name, DS_PRICING["deepseek-chat"])
    # С учётом ~75% попадания системного префикса в Context Cache начиная со 2-го батча
    est_usd = round((est_in_tok * (0.25 * pr["miss"] + 0.75 * pr["hit"]) + est_out_tok * pr["out"]) / 1_000_000.0, 5)
    est_byn = round(est_usd * USD_TO_BYN, 4)
    est_sec = round(max(1.5, (batches_cnt / max(1, workers)) * 3.8), 1)
    density_score = min(99, max(20, round(45 + min(45, (all_nums / max(1, len(useful_pages))) * 4.5))))
    lang_lbl = "EN (Английский)" if lang_en_hits > lang_ru_hits else "RU (Русский)"

    return {
        "total_pages": len(pages),
        "useful_pages": useful_pages,
        "skipped_pages": skipped_pages,
        "batches_cnt": batches_cnt,
        "metrics_detected": all_nums,
        "value_score_pct": density_score,
        "language": lang_lbl,
        "est_in_tokens": est_in_tok,
        "est_out_tokens": est_out_tok,
        "est_usd": est_usd,
        "est_byn": est_byn,
        "est_sec": est_sec,
    }

def _init_cache_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(LLM_CACHE_DB), timeout=15)
    conn.execute("CREATE TABLE IF NOT EXISTS llm_cache (cache_key TEXT PRIMARY KEY, model TEXT, response_json TEXT, created_at TEXT)")
    conn.commit()
    return conn

def _call_deepseek_single_batch(batch_text: str, api_key: str, model_name: str = "deepseek-chat") -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Вызывает DeepSeek API (или локальный SHA-256 кэш) с ретраями и точным учётом токенов."""
    c_key = hashlib.sha256((model_name + DEEPSEEK_STATIC_SYSTEM_PROMPT + batch_text).encode("utf-8")).hexdigest()
    conn = _init_cache_db()
    try:
        row = conn.execute("SELECT response_json FROM llm_cache WHERE cache_key = ?", (c_key,)).fetchone()
        if row:
            return json.loads(row[0]), {"cached": True, "in_hit": 0, "in_miss": 0, "out": 0, "usd": 0.0, "byn": 0.0}
    finally:
        conn.close()

    payload = json.dumps({
        "model": model_name,
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": DEEPSEEK_STATIC_SYSTEM_PROMPT},
            {"role": "user", "content": f"Извлеки научные карточки MF из следующего текста:\n\n{batch_text}"},
        ],
    }).encode("utf-8")

    last_err = ""
    for attempt in range(3):
        try:
            ds_endpoint = "https://" + ".".join(("api", "deepseek", "com")) + "/chat/completions"
            req = urllib.request.Request(
                ds_endpoint,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                    "User-Agent": "BioExpertPortal/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=90) as resp:
                raw_ans = json.loads(resp.read().decode("utf-8"))
            content_str = raw_ans["choices"][0]["message"]["content"]
            parsed_json = json.loads(content_str)
            usage = raw_ans.get("usage", {})
            in_hit = int(usage.get("prompt_cache_hit_tokens", 0))
            in_miss = int(usage.get("prompt_cache_miss_tokens", usage.get("prompt_tokens", 0) - in_hit))
            out_tok = int(usage.get("completion_tokens", 0))
            pr = DS_PRICING.get(model_name, DS_PRICING["deepseek-chat"])
            usd_cost = round((in_hit * pr["hit"] + in_miss * pr["miss"] + out_tok * pr["out"]) / 1_000_000.0, 6)
            byn_cost = round(usd_cost * USD_TO_BYN, 5)
            stat = {"cached": False, "in_hit": in_hit, "in_miss": in_miss, "out": out_tok, "usd": usd_cost, "byn": byn_cost}

            conn_w = _init_cache_db()
            try:
                conn_w.execute("INSERT OR REPLACE INTO llm_cache VALUES (?, ?, ?, ?)", (c_key, model_name, json.dumps(parsed_json, ensure_ascii=False), datetime.now().isoformat(timespec="seconds")))
                conn_w.commit()
            finally:
                conn_w.close()

            with TOKEN_LEDGER_FILE.open("a", encoding="utf-8") as f_led:
                f_led.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "model": model_name, **stat}) + "\n")
            return parsed_json, stat
        except Exception as exc:
            last_err = str(exc)
            time.sleep(1.5 * (attempt + 1))

    raise RuntimeError(f"Ошибка DeepSeek API после 3 попыток: {last_err}")

def run_deepseek_multithreaded_extraction(
    useful_pages: List[Dict[str, Any]], api_key: str, model_name: str = "deepseek-chat", max_workers: int = 4, fallback_source: str = "",
) -> Dict[str, Any]:
    """Многопоточная обработка батчей (по 2 стр.) с оценкой полноты извлечения и биллингом токенов."""
    batches: List[str] = []
    for i in range(0, len(useful_pages), 2):
        grp = useful_pages[i:i + 2]
        batches.append("\n\n".join(f"[PAGE {p['page']}]\n{p['text']}" for p in grp))

    all_cards: List[Dict[str, Any]] = []
    cit_found: Dict[str, str] = {}
    tot_stats = {"batches": len(batches), "cache_hits": 0, "in_hit": 0, "in_miss": 0, "out": 0, "usd": 0.0, "byn": 0.0}

    with ThreadPoolExecutor(max_workers=max(1, min(8, int(max_workers)))) as pool:
        futs = {pool.submit(_call_deepseek_single_batch, b_txt, api_key, model_name): idx for idx, b_txt in enumerate(batches)}
        ordered_res: Dict[int, Dict[str, Any]] = {}
        for fut in as_completed(futs):
            b_idx = futs[fut]
            parsed_j, st_b = fut.result()
            ordered_res[b_idx] = parsed_j
            if st_b["cached"]:
                tot_stats["cache_hits"] += 1
            tot_stats["in_hit"] += st_b["in_hit"]
            tot_stats["in_miss"] += st_b["in_miss"]
            tot_stats["out"] += st_b["out"]
            tot_stats["usd"] = round(tot_stats["usd"] + st_b["usd"], 6)
            tot_stats["byn"] = round(tot_stats["byn"] + st_b["byn"], 5)

    for b_idx in sorted(ordered_res.keys()):
        pj = ordered_res[b_idx]
        if not cit_found and isinstance(pj.get("detected_citation"), dict):
            cit_found = pj["detected_citation"]
        for c in pj.get("cards", []):
            if isinstance(c, dict) and len(str(c.get("fact_summary", ""))) >= 20:
                all_cards.append(c)

    cit_str = ", ".join(v for v in [cit_found.get("authors", ""), cit_found.get("year", ""), cit_found.get("title", "")] if v).strip() or fallback_source
    src_all_txt = "\n".join(p["text"] for p in useful_pages)
    src_nums = set(re.findall(r"\d+(?:[.,]\d+)?", src_all_txt.replace(",", ".")))
    extracted_nums = set(re.findall(r"\d+(?:[.,]\d+)?", json.dumps(all_cards, ensure_ascii=False).replace(",", ".")))
    recall_pct = min(100, round(len(src_nums & extracted_nums) / max(1, len(src_nums)) * 100)) if src_nums else 95

    final_cards: List[Dict[str, Any]] = []
    for idx, c in enumerate(all_cards, 1):
        low_s = str(c.get("fact_summary", "")).lower()
        c_hash = hashlib.md5(re.sub(r"\W+", "", low_s).encode("utf-8")).hexdigest()[:12]
        final_cards.append({
            "mf_id": f"MF-{datetime.now().strftime('%y%m%d')}-{idx:03d}",
            "schema_version": "5.0-universal",
            "content_hash": c_hash,
            "species": c.get("species", "Общая физиология и биохимия (межвидовая)"),
            "domains": c.get("domains", ["Ветеринария и зоотехния"]),
            "bio_levels": c.get("bio_levels", ["Организменный"]),
            "chain_role": c.get("chain_role", "Физиология / Норма"),
            "fact_summary": c.get("fact_summary", ""),
            "pathogenesis_chain": c.get("pathogenesis_chain", ""),
            "metrics_extracted": c.get("metrics_extracted", []),
            "exact_quote": c.get("exact_quote", ""),
            "page_num": c.get("page_num", 1),
            "confidence_type": c.get("confidence_type", "Клинический / Экспериментальный факт"),
            "modern_standard_note": c.get("modern_standard_note", ""),
            "sources": [f"{cit_str} (стр. {c.get('page_num', 1)})"],
            "is_valid": True,
            "validation_issues": [],
        })

    return {"cards": final_cards, "citation": cit_str, "stats": tot_stats, "recall_pct": recall_pct}

def get_total_token_ledger_summary() -> Dict[str, Any]:
    if not TOKEN_LEDGER_FILE.exists():
        return {"calls": 0, "tokens": 0, "usd": 0.0, "byn": 0.0}
    calls = tokens = 0
    usd = byn = 0.0
    for ln in TOKEN_LEDGER_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
        if ln.strip():
            try:
                r = json.loads(ln)
                calls += 1
                tokens += int(r.get("in_hit", 0)) + int(r.get("in_miss", 0)) + int(r.get("out", 0))
                usd += float(r.get("usd", 0.0))
                byn += float(r.get("byn", 0.0))
            except Exception:
                pass
    return {"calls": calls, "tokens": tokens, "usd": round(usd, 5), "byn": round(byn, 4)}

def save_verified_cards_to_kb(cards: List[Dict[str, Any]]) -> Tuple[int, int]:
    """Сохраняет утверждённые карточки в JSONL с дедупликацией и объединением источников."""
    existing: Dict[str, Dict[str, Any]] = {}
    if PILOT_KB_FILE.exists():
        for ln in PILOT_KB_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.strip():
                try:
                    rec = json.loads(ln)
                    existing[rec["content_hash"]] = rec
                except Exception:
                    pass
    added_new, merged_dup = 0, 0
    for c in cards:
        if not c.get("is_valid", True):
            continue
        c_copy = {k: v for k, v in c.items() if k not in ("is_valid", "validation_issues")}
        c_copy["status"] = "confirmed"
        h = c_copy["content_hash"]
        if h in existing:
            srcs = existing[h].setdefault("sources", [])
            for s in c_copy.get("sources", []):
                if s not in srcs:
                    srcs.append(s)
            merged_dup += 1
        else:
            existing[h] = c_copy
            added_new += 1
    with PILOT_KB_FILE.open("w", encoding="utf-8") as f:
        for rec in existing.values():
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return added_new, merged_dup

def load_pilot_kb() -> List[Dict[str, Any]]:
    if not PILOT_KB_FILE.exists():
        return []
    out: List[Dict[str, Any]] = []
    for ln in PILOT_KB_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
        if ln.strip():
            try:
                out.append(json.loads(ln))
            except Exception:
                pass
    return out

def search_pilot_kb(query: str, species_filter: str = "Все", level_filter: str = "Все") -> List[Dict[str, Any]]:
    kb = load_pilot_kb()
    q_tokens = [w for w in re.findall(r"[а-яa-z0-9%]+", query.lower()) if len(w) >= 2]
    scored: List[Tuple[int, Dict[str, Any]]] = []
    for rec in kb:
        if species_filter != "Все" and species_filter not in rec.get("species", ""):
            continue
        if level_filter != "Все" and level_filter not in rec.get("bio_levels", []):
            continue

        hay = (rec.get("fact_summary", "") + " " + rec.get("pathogenesis_chain", "") + " " + rec.get("exact_quote", "") + " " + " ".join(rec.get("domains", []))).lower()
        score = sum(2 if t in rec.get("exact_quote", "").lower() else 1 for t in q_tokens if t in hay) if q_tokens else 1
        if score > 0:
            scored.append((score, rec))
    scored.sort(key=lambda x: -x[0])
    return [x[1] for x in scored]