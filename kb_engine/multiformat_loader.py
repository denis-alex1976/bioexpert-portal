# kb_engine/multiformat_loader.py
import io
import re
from typing import Any, Dict, List

from kb_engine.table_parser import extract_pdf_page_tables_md, matrix_to_markdown, split_large_markdown_table
from kb_engine.text_sanitizer import sanitize_extracted_text

_RAPID_OCR = None


def run_ocr_bytes(img_bytes: bytes) -> str:
    """Распознавание сканов (RU+EN): RapidOCR ONNX -> fallback pytesseract."""
    global _RAPID_OCR
    try:
        from rapidocr_onnxruntime import RapidOCR
        if _RAPID_OCR is None:
            _RAPID_OCR = RapidOCR()
        res, _ = _RAPID_OCR(img_bytes)
        if res:
            return "\n".join(x[1] for x in res if len(x) >= 2).strip()
    except Exception:
        pass
    try:
        from PIL import Image
        import pytesseract
        return pytesseract.image_to_string(Image.open(io.BytesIO(img_bytes)), lang="rus+eng").strip()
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
            parts = [rgb.crop((0, 0, int(w * 0.515), h)), rgb.crop((int(w * 0.485), 0, w, h))] if (w / max(1, h)) >= 1.28 else [rgb]
            for part in parts:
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
