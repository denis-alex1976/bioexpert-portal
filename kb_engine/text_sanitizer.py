# kb_engine/text_sanitizer.py
import re
from typing import Tuple

HOMOGLYPHS = {
    "a": "а", "c": "с", "e": "е", "o": "о", "p": "р", "x": "х", "y": "у",
    "A": "А", "C": "С", "E": "Е", "O": "О", "P": "Р", "X": "Х", "Y": "У",
    "M": "М", "T": "Т", "K": "К", "H": "Н", "B": "В",
}

SHORT_GARBAGE = ("isbn", "issn", "©", "удк", "ббк", "library of congress")
WIDE_GARBAGE = (
    "academic editor", "received:", "revised:", "accepted:", "creative commons",
    "cc by", "all rights reserved", "licensee", "издательство", "springer",
    "elsevier", "wiley", "cataloging-in-publication", "главный редактор",
)

TOC_RE = re.compile(r"\.\s*\.\s*\.\s*\.")
INDEX_RE = re.compile(r"\b[А-Яа-яA-Za-z-]{2,}\b,\s*\d+(?:\s*[,–-]\s*\d+)*")
REF_RE = re.compile(r"(doi:\s*10\.|crossref|pmid\s*:|\[pubmed\]|et\s+al\.\s*\(\d{4}\))", re.I)
CIT_RE = re.compile(r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]")


def fix_mixed_ocr_words(text: str) -> str:
    """Заменяет латинские омоглифы на кириллицу в смешанных русских словах."""
    out = []
    for word in text.split():
        if re.search(r"[а-яА-ЯёЁ]", word) and re.search(r"[a-zA-Z]", word):
            word = "".join(HOMOGLYPHS.get(ch, ch) for ch in word)
        out.append(word)
    return " ".join(out)


def _collapse_spaced_letters(txt: str) -> str:
    t = re.sub(r"(?<![А-Яа-яЁёA-Za-z0-9])(?:[А-Яа-яЁёA-Za-z0-9,.-]\s+){2,}[А-Яа-яЁёA-Za-z0-9](?![А-Яа-яЁёA-Za-z0-9])",
               lambda m: re.sub(r"\s+", "", m.group(0)), txt)
    return t

def sanitize_extracted_text(raw_text: str) -> str:
    raw_text = _collapse_spaced_letters(raw_text or "")
    """Санитарная очистка текста из PDF/OCR: переносы, омоглифы, шум."""
    if not raw_text:
        return ""
    t = raw_text.replace("\xa0", " ").replace("\r", "\n")
    t = re.sub(r"([a-zA-Zа-яА-ЯёЁ]{2,})-\s*\n\s*([a-zа-яё]{2,})", r"\1\2", t)
    t = re.sub(r"([a-zA-Zа-яА-Я]{2,})\s*\d+\.\s*([a-zA-Zа-яА-Я]{2,})", r"\1\2", t)
    lines = []
    for ln in t.splitlines():
        s = re.sub(r"[ \t]+", " ", ln).strip()
        if not s or re.match(r"^[|/\\_~=*#-]{2,}$", s) or re.match(r"^\d{1,4}$", s):
            continue
        lines.append(fix_mixed_ocr_words(s))
    return "\n".join(lines).strip()


def classify_page_garbage(text: str) -> Tuple[bool, str]:
    text = _collapse_spaced_letters(text or '')
    if re.search(r"(?:г/л|ммоль/л|мкмоль/л|ие/л|мг%|мкг%|таблица\s*4\.|приложение\s*[1-5])", text.lower()):
        return False, ""
    """Определяет мусорную страницу до отправки в LLM: (is_garbage, reason)."""
    clean = sanitize_extracted_text(text)
    if len(clean) < 110:
        return True, "too_short"
    low = clean.lower()
    head_180, head_550 = low[:180], low[:550]
    if any(m in head_180 for m in SHORT_GARBAGE):
        return True, "copyright_meta"
    if any(m in head_550 for m in WIDE_GARBAGE) and len(clean) < 1800:
        return True, "editorial_meta"
    if len(TOC_RE.findall(clean)) >= 3:
        return True, "toc"
    if len(INDEX_RE.findall(clean)) >= 5:
        return True, "subject_index"
    if len(REF_RE.findall(clean)) >= 4 or len(CIT_RE.findall(clean)) >= 12:
        return True, "references"
    alpha_words = [w for w in clean.split() if re.search(r"[a-zA-Zа-яА-ЯёЁ]{2,}", w)]
    if len(alpha_words) < 15:
        return True, "low_word_density"
    return False, ""
