# kb_engine/multiformat_loader.py
import io
import re
from typing import Any, Dict, List

from kb_engine.table_parser import extract_pdf_page_tables_md, matrix_to_markdown, split_large_markdown_table
from kb_engine.text_sanitizer import sanitize_extracted_text

import threading
_OCR_TLS = threading.local()
_OCR_INIT_LOCK = threading.Lock()


import hashlib as _hl, sqlite3 as _sq
from pathlib import Path as _Pt
_OCR_DB = _Pt(__file__).resolve().parent.parent / "rag_llm_cache.sqlite"

def run_ocr_bytes(img_bytes: bytes) -> str:
    """Потокобезопасное распознавание сканов с дисковым кешем (RU+EN): RapidOCR ONNX."""
    h_key = _hl.md5(img_bytes).hexdigest()
    try:
        with _sq.connect(_OCR_DB) as cx:
            cx.execute("CREATE TABLE IF NOT EXISTS ocr_cache (h TEXT PRIMARY KEY, txt TEXT)")
            row = cx.execute("SELECT txt FROM ocr_cache WHERE h=?", (h_key,)).fetchone()
            if row:
                return row[0]
    except Exception:
        pass
    try:
        import subprocess as _sp_ocr
        from PIL import Image
        p_exe = _Pt("D:/BIOEXPERT_PORTABLE/TESSERACT_OCR/tesseract.exe")
        if p_exe.exists():
            pil_im = Image.open(io.BytesIO(img_bytes))
            try:
                _r_osd = _sp_ocr.run([str(p_exe), "stdin", "stdout", "-l", "rus+eng", "--psm", "0"], input=img_bytes, stdout=_sp_ocr.PIPE, stderr=_sp_ocr.PIPE, timeout=15, creationflags=0x08000000)
                osd = (_r_osd.stdout + _r_osd.stderr).decode("utf-8", errors="ignore")
                m_rot = re.search(r"Rotate:\s*(90|180|270)", osd)
                if m_rot:
                    deg = int(m_rot.group(1))
                    pil_im = pil_im.rotate(360 - deg, expand=True)
                    _b_rot = io.BytesIO(); pil_im.save(_b_rot, format="PNG"); img_bytes = _b_rot.getvalue()
            except Exception:
                pass
            _r_txt = _sp_ocr.run([str(p_exe), "stdin", "stdout", "-l", "rus+eng", "--psm", "6"], input=img_bytes, stdout=_sp_ocr.PIPE, stderr=_sp_ocr.DEVNULL, timeout=25, creationflags=0x08000000)
            out_t = _r_txt.stdout.decode("utf-8", errors="ignore").strip() if _r_txt.returncode == 0 else ""
        else:
            out_t = ""
        if out_t:
            try:
                with _sq.connect(_OCR_DB) as cx:
                    cx.execute("INSERT OR REPLACE INTO ocr_cache (h, txt) VALUES (?, ?)", (h_key, out_t))
            except Exception:
                pass
            return out_t
    except Exception:
        pass
    try:
        from rapidocr_onnxruntime import RapidOCR
        eng = getattr(_OCR_TLS, "engine", None)
        if eng is None:
            with _OCR_INIT_LOCK:
                eng = RapidOCR(use_angle_cls=False)
                _OCR_TLS.engine = eng
        res, _ = eng(img_bytes)
        if res:
            out_s = "\n".join(x[1] for x in res if len(x) >= 2).strip()
            try:
                with _sq.connect(_OCR_DB) as cx:
                    cx.execute("INSERT OR REPLACE INTO ocr_cache (h, txt) VALUES (?, ?)", (h_key, out_s))
            except Exception:
                pass
            return out_s
    except Exception:
        pass
    try:
        import subprocess as _sp_ocr2
        p_exe = _Pt("D:/BIOEXPERT_PORTABLE/TESSERACT_OCR/tesseract.exe")
        if not p_exe.exists(): return ""
        _r_fb = _sp_ocr2.run([str(p_exe), "stdin", "stdout", "-l", "rus+eng"], input=img_bytes, stdout=_sp_ocr2.PIPE, stderr=_sp_ocr2.DEVNULL, timeout=25, creationflags=0x08000000)
        return _r_fb.stdout.decode("utf-8", errors="ignore").strip() if _r_fb.returncode == 0 else ""
    except Exception:
        return ""


def _is_broken_text_layer(txt: str) -> bool:
    """Определяет пустой или битый OCR-слой на странице PDF."""
    if len(txt) < 120:
        return True
    tokens = txt.split()
    if len(tokens) < 15:
        return True
    garbage_toks = sum(1 for w in tokens if len(w) == 1 and not w.isalnum())
    return (garbage_toks / len(tokens)) > 0.35


def _chunk_stream(full_text: str, layer: str, chunk_size: int = 3200) -> List[Dict[str, Any]]:
    clean = sanitize_extracted_text(full_text)
    if not clean:
        return []
    return [
        {"page": i // chunk_size + 1, "text": clean[i : i + chunk_size], "layer": layer}
        for i in range(0, len(clean), chunk_size)
    ]


def load_document_pages(file_name: str, data_bytes: bytes) -> List[Dict[str, Any]]:
    """Мультиформатный загрузчик: PDF (текст+OCR+таблицы), DOCX, XLSX/CSV, HTML, TXT, JPG/PNG/TIFF."""
    name = (file_name or "").lower()
    pages: List[Dict[str, Any]] = []
    if name.endswith(".pdf"):
        import pymupdf
        doc = pymupdf.open(stream=data_bytes, filetype="pdf")
        try:
            for idx, page in enumerate(doc, 1):
                raw_txt = sanitize_extracted_text(page.get_text("text", sort=True) or "")
                layer = "text"
                if _is_broken_text_layer(raw_txt):
                    ocr_txt = sanitize_extracted_text(run_ocr_bytes(page.get_pixmap(dpi=220).tobytes("png")))
                    if len(ocr_txt) > len(raw_txt):
                        raw_txt, layer = ocr_txt, "ocr"
                tbls = extract_pdf_page_tables_md(page)
                if tbls:
                    raw_txt = (raw_txt + "\n\n" + "\n\n".join(tbls)).strip()
                pages.append({"page": idx, "text": raw_txt, "layer": layer})
        finally:
            doc.close()
        return pages
    if name.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data_bytes))
        blocks = [p.text.strip() for p in d.paragraphs if p.text.strip()]
        for t in d.tables:
            mat = [[c.text.strip() for c in r.cells] for r in t.rows]
            if len(mat) >= 2:
                blocks.extend(split_large_markdown_table(matrix_to_markdown(mat[0], mat[1:])))
        return _chunk_stream("\n\n".join(blocks), "docx")
    if name.endswith((".xlsx", ".xls", ".csv")):
        import pandas as pd
        df = pd.read_csv(io.BytesIO(data_bytes)) if name.endswith(".csv") else pd.read_excel(io.BytesIO(data_bytes))
        rows = [[str(v) if pd.notna(v) else "" for v in r] for r in df.values.tolist()]
        md = matrix_to_markdown([str(c) for c in df.columns], rows)
        return [{"page": i + 1, "text": blk, "layer": "table"} for i, blk in enumerate(split_large_markdown_table(md))]
    if name.endswith((".png", ".jpg", ".jpeg", ".tiff", ".tif", ".webp", ".bmp", ".gif")):
        from PIL import Image, ImageSequence
        im = Image.open(io.BytesIO(data_bytes))
        out_pages: List[Dict[str, Any]] = []
        p_idx = 1
        for frame in ImageSequence.Iterator(im):
            rgb = frame.convert("RGB")
            w, h = rgb.size
            parts = [rgb.crop((0, 0, int(w * 0.50), h)), rgb.crop((int(w * 0.50), 0, w, h))] if (w / max(1, h)) >= 1.28 else [rgb]
            for part in parts:
                from PIL import ImageEnhance, ImageOps
                part = ImageEnhance.Sharpness(ImageOps.autocontrast(part.convert('L')).convert('RGB')).enhance(1.5)
                if max(part.size) > 2200:
                    scale = 2200 / max(part.size)
                    part = part.resize((int(part.width * scale), int(part.height * scale)))
                buf = io.BytesIO()
                part.save(buf, format="PNG")
                txt = sanitize_extracted_text(run_ocr_bytes(buf.getvalue()))
                if txt:
                    out_pages.append({"page": p_idx, "text": txt, "layer": "ocr"})
                p_idx += 1
        return out_pages
    raw_s = data_bytes.decode("utf-8", errors="ignore")
    if name.endswith((".html", ".htm")):
        raw_s = re.sub(r"<style[^>]*>.*?</style>|<script[^>]*>.*?</script>|<[^>]+>", " ", raw_s, flags=re.S | re.I)
    return _chunk_stream(raw_s, "text")
