import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

PILOT_KB_FILE = Path("pilot_knowledge_base.jsonl")

# Запрещённые маркеры чисто человеческих патологий / нерелевантных объектов (урок из аудита M1-M5)
HUMAN_ONLY_STOPWORDS = (
    "курени", "алкоголизм", "синдром леша", "синдром жильбера", "криглера-найяра",
    "атеросклероз коронарн", "инфаркт миокарда у человек", "диатомов", "водоросл",
)

# Биологические уровни и маркеры для автоматической разметки 5-осевой карточки MF
LEVEL_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "Молекулярный": ("igg", "iga", "igm", "bhb", "бгмк", "глюкоз", "белок", "лизин", "метионин", "холин", "фермент", "ммоль", "г/л", "brix", "лпонп", "триглицерид"),
    "Клеточный": ("энтероцит", "гепатоцит", "нейтрофил", "лимфоцит", "пиноцитоз", "митохондр", "клетк", "эпители"),
    "Тканевой": ("слизист", "ворсинк", "паренхим", "жиров", "мышечн", "эпителиальн", "ткань"),
    "Органный": ("сычуг", "рубец", "печен", "кишечник", "вымя", "молочн", "лёгк", "почк", "хрусталик"),
    "Системный": ("иммунитет", "пищевар", "метаболизм", "кровоток", "эндокрин", "кислотно-основн"),
    "Организменный": ("телён", "коров", "нетел", "бычк", "свин", "поросят", "птиц", "привес", "удой", "сохранност", "падёж"),
}


def extract_text_from_uploaded_doc(uploaded_file) -> str:
    """Извлекает чистый текст из загруженного фрагмента (TXT, PDF, DOCX) без издательского мусора."""
    if uploaded_file is None:
        return ""
    name = uploaded_file.name.lower()
    raw = ""
    if name.endswith(".txt") or name.endswith(".md"):
        raw = uploaded_file.getvalue().decode("utf-8", errors="ignore")
    elif name.endswith(".pdf"):
        import io
        data_b = uploaded_file.getvalue()
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data_b))
            raw = "\n\n".join(p.extract_text() or "" for p in reader.pages[:4])
        except Exception:
            try:
                import fitz
                doc_p = fitz.open(stream=data_b, filetype="pdf")
                raw = "\n\n".join(doc_p[i].get_text() for i in range(min(4, len(doc_p))))
            except Exception:
                import zlib
                chunks_pdf = []
                for m_s in re.finditer(rb"stream[\r\n]+(.*?)[\r\n]+endstream", data_b, flags=re.DOTALL):
                    try:
                        dec = zlib.decompress(m_s.group(1)).decode("utf-8", errors="ignore")
                        chunks_pdf.extend(re.findall(r"\(([^()]{2,})\)\s*Tj", dec))
                    except Exception:
                        pass
                raw = " ".join(chunks_pdf)
    elif name.endswith(".docx"):
        import io
        import docx
        doc = docx.Document(io.BytesIO(uploaded_file.getvalue()))
        parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        raw = "\n".join(parts)

    # Склейка переносов слов и очистка лишних пробелов
    raw = re.sub(r"-\s*\n\s*", "", raw)
    raw = re.sub(r"[ \t]+", " ", raw)
    return raw.strip()


def validate_card_physiology(card: Dict[str, Any], source_para: str) -> Tuple[bool, List[str]]:
    """5-ступенчатый фильтр физиологичности, видовой чистоты и достоверности цифр."""
    issues: List[str] = []
    full_c = json.dumps(card, ensure_ascii=False).lower()

    if any(sw in full_c for sw in HUMAN_ONLY_STOPWORDS):
        issues.append("Отклонено видовым цензором: обнаружены маркеры человеческой медицины / нерелевантного объекта.")

    if len(card.get("fact_summary", "")) < 25:
        issues.append("Слишком короткое утверждение (< 25 символов) — отсеяно фильтром «воды».")

    if not card.get("bio_levels"):
        issues.append("Не определён ни один биологический уровень организации.")

    # Проверка, что извлечённые метрики действительно присутствуют в исходном абзаце
    src_nums = set(re.findall(r"\d+(?:[.,]\d+)?", source_para.replace(",", ".")))
    for m_str in card.get("metrics_extracted", []):
        nums_in_m = re.findall(r"\d+(?:[.,]\d+)?", m_str.replace(",", "."))
        if nums_in_m and not any(n in src_nums for n in nums_in_m):
            issues.append(f"Неподтверждённая цифра в метрике: «{m_str}».")

    return len(issues) == 0, issues

def parse_text_to_mf_cards(
    raw_text: str, species: str, domain_tag: str, source_ref: str,
) -> List[Dict[str, Any]]:
    """Разбирает фрагмент текста (1–2 стр.) в 5-осевые карточки MF с причинно-следственными связями и валидацией."""
    paragraphs = [p.strip() for p in re.split(r"\n{2,}|(?<=[.!?])\s+(?=[А-ЯA-Z])", raw_text) if len(p.strip()) >= 35]
    # Группируем по 2–3 предложения в смысловой блок (300–700 символов) для сохранения контекста
    chunks: List[str] = []
    buf = ""
    for p in paragraphs:
        if len(buf) + len(p) < 550:
            buf = (buf + " " + p).strip()
        else:
            if buf:
                chunks.append(buf)
            buf = p
    if buf:
        chunks.append(buf)

    cards: List[Dict[str, Any]] = []
    for idx, ch in enumerate(chunks, 1):
        low = ch.lower()
        levels = [lvl for lvl, kws in LEVEL_KEYWORDS.items() if any(k in low for k in kws)] or ["Организменный"]

        # Извлечение точных числовых показателей с единицами измерения
        metrics = re.findall(
            r"\d+(?:[.,]\d+)?\s*(?:%|°C|г/л|г/дл|ммоль/л|мкмоль/л|МДж/л|МДж/кг|кг|г|л|ч|сут|дн\.|мес\.)",
            ch,
        )
        metrics_clean = list(dict.fromkeys(m.strip() for m in metrics))

        # Определение роли в причинно-следственной цепочке
        if any(w in low for w in ("рекоменд", "выпойк", "ввод", "профилакт", "лечен", "обеспеч", "переход")):
            role = "Профилактика / Коррекция"
        elif any(w in low for w in ("сниж", "паден", "дефицит", "риск", "падёж", "диспепс", "кетоз", "ацидоз", "наруш")):
            role = "Нарушение / Патогенез"
        elif metrics_clean:
            role = "Диагностический маркер / Норма"
        else:
            role = "Физиология / Механизм"

        c_hash = hashlib.md5(re.sub(r"\W+", "", low).encode("utf-8")).hexdigest()[:12]
        card = {
            "mf_id": f"MF-{datetime.now().strftime('%y%m%d')}-{idx:03d}",
            "schema_version": "4.8-unified",
            "content_hash": c_hash,
            "species": species,
            "domain_tag": domain_tag,
            "bio_levels": levels,
            "chain_role": role,
            "fact_summary": ch,
            "metrics_extracted": metrics_clean,
            "sources": [source_ref],
            "status": "candidate",
        }
        is_ok, issues = validate_card_physiology(card, ch)
        card["is_valid"] = is_ok
        card["validation_issues"] = issues
        cards.append(card)

    # Связываем соседние валидные карточки в единую причинно-следственную цепь
    valid_cards = [c for c in cards if c["is_valid"]]
    for i in range(len(valid_cards) - 1):
        valid_cards[i]["next_causal_id"] = valid_cards[i + 1]["mf_id"]
    return cards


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
        if not c.get("is_valid"):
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
    """Многоуровневый поиск по утверждённой базе знаний (ключевые термины + метрики + вид + уровень)."""
    kb = load_pilot_kb()
    q_tokens = [w for w in re.findall(r"[а-яa-z0-9%]+", query.lower()) if len(w) >= 2]
    scored: List[Tuple[int, Dict[str, Any]]] = []
    for rec in kb:
        if species_filter != "Все" and species_filter not in rec.get("species", ""):
            continue
        if level_filter != "Все" and level_filter not in rec.get("bio_levels", []):
            continue
        hay = (rec.get("fact_summary", "") + " " + " ".join(rec.get("metrics_extracted", [])) + " " + rec.get("domain_tag", "")).lower()
        score = sum(3 if t in " ".join(rec.get("metrics_extracted", [])).lower() else 1 for t in q_tokens if t in hay) if q_tokens else 1
        if score > 0:
            scored.append((score, rec))
    scored.sort(key=lambda x: -x[0])
    return [x[1] for x in scored]