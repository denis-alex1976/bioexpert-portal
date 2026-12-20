import io, json, sqlite3
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional
import numpy as np
from PIL import Image
from kb_engine.kb_storage import get_kb_conn
from kb_engine.hybrid_search import hybrid_search_kb, search_macroscopic_signs

MACRO_QUICK_TAGS = [
    "гиперемия / полнокровие",
    "кровоизлияния (петехии / экхимозы)",
    "некроз / очаги распада",
    "фибринозный налёт / экссудат",
    "гнойный экссудат / абсцессы",
    "отёк / гидроторакс / асцит",
    "гепатомегалия / дистрофия печени",
    "спленомегалия",
    "катаральный / геморрагический энтерит",
    "уплотнение / гепатизация лёгких",
    "желтушность слизистых / тканей",
    "увеличение лимфоузлов",
]

def assess_clinical_photo_quality(img_bytes: bytes) -> Dict[str, Any]:
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    w, h = im.size
    gray = np.asarray(im.convert("L"), dtype=np.float32)
    gx = np.diff(gray, axis=1)
    gy = np.diff(gray, axis=0)
    blur_score = round(float(np.var(gx) + np.var(gy)), 1)
    brightness = round(float(np.mean(gray)), 1)
    issues = []
    if min(w, h) < 400:
        issues.append("низкое разрешение (<400 px)")
    if blur_score < 85.0:
        issues.append("снижена резкость / смаз кадра")
    if brightness < 45.0:
        issues.append("недостаточная освещённость (тёмный кадр)")
    elif brightness > 225.0:
        issues.append("сильный пересвет / блики")
    return {
        "width": w,
        "height": h,
        "blur_score": blur_score,
        "brightness": brightness,
        "quality_ok": len(issues) == 0,
        "issues": issues,
    }

def ask_bioexpert_mvp(
    query: str,
    species: str = "",
    mode: str = "clinic",
    use_llm: bool = False,
    api_key: str = "",
) -> Dict[str, Any]:
    cx = get_kb_conn()
    hits = (
        search_macroscopic_signs(query, species=species, limit=6)
        if mode == "necropsy"
        else hybrid_search_kb(query, species=species, limit=6, cx=cx)
    )
    mf_ids = [h["mf_id"] for h in hits if h.get("mf_id")]
    lines = [
        "- **[" + str(h["mf_id"]) + "]** (" + str(h.get("species", "Все виды"))
        + " | " + str(h.get("status", "")) + "): " + str(h.get("fact_summary", ""))
        for h in hits[:4]
    ]
    nl = chr(10)
    if use_llm and api_key and hits:
        from pilot_kb_lab import _call_deepseek_json_or_text
        ctx = nl.join(lines)
        prompt = (
            "Ты ветеринарный клинический ИИ-ассистент Биоэксперт. Отвечай строго по МНН/АДВ "
            "без торговых марок, опираясь на карточки базы и обязательно указывая [MF-...]."
            + nl + "Вопрос: " + query + nl + "Карточки базы:" + nl + ctx
        )
        try:
            ans = _call_deepseek_json_or_text(api_key, "deepseek-chat", prompt, max_tokens=900)
        except Exception:
            ans = "### Доказательная сводка по базе Биоэксперт" + nl + nl + nl.join(lines)
    else:
        ans = (
            "### Доказательная сводка по базе Биоэксперт (строго по МНН/АДВ)" + nl + nl
            + (nl.join(lines) if lines else "По запросу прямых совпадений не найдено; уточните вид или симптомы.")
        )
    cx.execute(
        "INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?,?,?,?)",
        (datetime.now().isoformat(), "b2c_mvp_query", "1.0.0", json.dumps({"mode": mode, "species": species, "query": query[:120], "mf_ids": mf_ids}, ensure_ascii=False)),
    )
    cx.commit()
    cx.close()
    return {"answer": ans, "mf_ids": mf_ids, "hits": hits}

def analyze_clinical_case(
    species: str,
    age_group: str,
    organ_system: str,
    anamnesis: str,
    macro_description: str,
    selected_tags: Optional[List[str]] = None,
    photos_bytes: Optional[List[bytes]] = None,
    use_llm: bool = False,
    api_key: str = "",
    vision_provider_fn: Optional[Callable[[List[bytes], str], str]] = None,
    lang: str = "ru",
) -> Dict[str, Any]:
    vlm_notes = ""
    if photos_bytes and callable(vision_provider_fn):
        try:
            vlm_notes = str(vision_provider_fn(photos_bytes, species) or "").strip()
        except Exception:
            vlm_notes = ""
    tags_str = ", ".join(selected_tags or [])
    combined_macro = "; ".join(x for x in [tags_str, macro_description.strip(), vlm_notes] if x)
    full_query = "; ".join(x for x in [organ_system, anamnesis.strip(), combined_macro] if x)
    cx = get_kb_conn()
    macro_hits = search_macroscopic_signs(combined_macro or full_query, species=species, limit=5) if combined_macro else []
    clin_hits = hybrid_search_kb(full_query, species=species, limit=5, cx=cx) if full_query else []
    seen = set()
    hits = []
    for h in macro_hits + clin_hits:
        mid = h.get("mf_id")
        if mid and mid not in seen:
            seen.add(mid)
            hits.append(h)
    mf_ids = [h["mf_id"] for h in hits[:6]]
    nl = chr(10)
    lines = [
        "- **[" + str(h["mf_id"]) + "]** (" + str(h.get("species", "Все виды"))
        + " | " + str(h.get("status", "")) + "): " + str(h.get("fact_summary", ""))
        for h in hits[:6]
    ]
    if use_llm and api_key and hits:
        from pilot_kb_lab import _call_deepseek_json_or_text
        prompt = (
            ("You are a senior veterinary clinician and epizootologist on the Bioexpert platform. Communicate in a clear, supportive, practical colleague-to-colleague tone (no raw JSON keys, no robotic phrasing, never judge the user's emotional state). Structure your response in 4 clear blocks: 1) Differential prognosis with % probabilities (explicitly listing what was detected on uploaded photos for user confirmation); 2) Critical audit of the vaccination scheme & human-factor risks (vague vaccine names, missed boosters, cold chain, maternal antibody MDA window); 3) Immediate herd-saving actions today (before lab results arrive); 4) Targeted lab diagnostics (PCR/ELISA/biochemistry) with rationale to pinpoint serovariants and refine vaccines/feeding. Ground strictly in [MF-...]:" if lang == "en" else "Ты — опытный практикующий ветеринарный врач и эпизоотолог платформы «Биоэксперт». Пиши живым, лёгким, коллегиальным человеческим языком (без машинных ключей, скобок и канцелярита; не оценивай эмоциональное состояние собеседника). Если приложены фото (патвскрытие, схема вакцинаций, клиника), сначала кратко перечисли, что ты на них увидел, и попроси подтвердить точность. Структурируй разбор по 4 практическим блокам: 1) Комплексный дифференциальный прогноз с ориентировочной % вероятностью гипотез (клиника + динамика + фото + кормление/содержание + вакцинация); 2) Критический аудит схемы вакцинаций и «человеческого фактора» (общие формулировки вместо марки/штамма, сдвиг интервалов, окно колострального иммунитета MDA, холодовая цепь, пропуск голов); 3) Неотложные меры спасения поголовья уже сегодня (не ожидая результатов лаборатории — стартовая схема, коррекция рациона/микроклимата, разрыв путей передачи); 4) Прицельная лабораторная диагностика (ПЦР, ИФА, биохимия, бакпосев) с обоснованием, как она подтвердит первопричину/серовариант и позволит подобрать вакцину с перекрёстной защитой. Опирайся на карточки ядра [MF-...]:")
            + nl + "1. Дифференциальный диагностический ряд (3-5 патологий)."
            + nl + "2. План лабораторного / бактериологического / гистологического подтверждения."
            + nl + "3. Базовый протокол терапии / профилактики по МНН/АДВ (если применимо)."
            + nl + f"Вид: {species}; Группа: {age_group}; Система: {organ_system}"
            + nl + f"Анамнез/клиника: {anamnesis}"
            + nl + f"Макрокартина: {combined_macro}"
            + nl + "Доказательные карточки базы:" + nl + nl.join(lines)
        )
        try:
            ans = _call_deepseek_json_or_text(api_key, "deepseek-chat", prompt, max_tokens=1100)
        except Exception:
            ans = "### Доказательный разбор по карточкам Биоэксперт" + nl + nl + nl.join(lines)
    else:
        ans = (
            "### Доказательный разбор по карточкам Биоэксперт (строго по МНН/АДВ)" + nl + nl
            + (nl.join(lines) if lines else "Прямых совпадений в базе не найдено; уточните признаки.")
        )
    cx.execute(
        "INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?,?,?,?)",
        (datetime.now().isoformat(), "b2c_case_analysis", "1.1.0", json.dumps({"species": species, "organ_system": organ_system, "photos": len(photos_bytes or []), "mf_ids": mf_ids}, ensure_ascii=False)),
    )
    cx.commit()
    cx.close()
    return {
        "answer": ans,
        "mf_ids": mf_ids,
        "hits": hits[:6],
        "combined_macro": combined_macro,
        "vlm_extracted_signs": vlm_notes,
    }
