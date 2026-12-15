# kb_engine/table_parser.py
from typing import List


def matrix_to_markdown(headers: List[str], rows: List[List[str]]) -> str:
    """Конвертирует двумерную матрицу таблицы в строгий Markdown."""
    if not headers and not rows:
        return ""
    clean_headers = [str(h or "").replace("\n", " ").strip() for h in headers]
    if not any(clean_headers) and rows:
        clean_headers = [str(c or "").replace("\n", " ").strip() for c in rows[0]]
        rows = rows[1:]
    col_count = max(len(clean_headers), max((len(r) for r in rows), default=0))
    if col_count == 0:
        return ""
    clean_headers += [f"Col_{i+1}" for i in range(len(clean_headers), col_count)]
    lines = [
        "| " + " | ".join(clean_headers) + " |",
        "| " + " | ".join(["---"] * col_count) + " |",
    ]
    for row in rows:
        cells = [str(c or "").replace("\n", " ").strip() for c in row]
        if not any(cells):
            continue
        if len(cells) < col_count:
            cells += [""] * (col_count - len(cells))
        elif len(cells) > col_count:
            cells = cells[: col_count - 1] + [" ; ".join(cells[col_count - 1 :])]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) if len(lines) > 2 else ""


def split_large_markdown_table(md_text: str, max_len: int = 1600) -> List[str]:
    """Разрезает длинную Markdown-таблицу по строкам с дублированием шапки."""
    if len(md_text) <= max_len:
        return [md_text] if md_text.strip() else []
    lines = md_text.split("\n")
    if len(lines) < 3:
        return [md_text]
    header_block = lines[0] + "\n" + lines[1]
    chunks, batch, cur_len = [], [], len(header_block)
    for line in lines[2:]:
        if cur_len + len(line) + 1 > max_len and batch:
            chunks.append(header_block + "\n" + "\n".join(batch))
            batch, cur_len = [], len(header_block)
        batch.append(line)
        cur_len += len(line) + 1
    if batch:
        chunks.append(header_block + "\n" + "\n".join(batch))
    return chunks


def extract_pdf_page_tables_md(page) -> List[str]:
    return []
    """Извлекает таблицы со страницы PyMuPDF в виде Markdown-блоков."""
    md_tables: List[str] = []
    try:
        finder = page.find_tables()
        for tbl in getattr(finder, "tables", []):
            matrix = tbl.extract()
            if not matrix or len(matrix) < 2:
                continue
            md = matrix_to_markdown(matrix[0], matrix[1:])
            if md:
                md_tables.extend(split_large_markdown_table(md))
    except Exception:
        pass
    return md_tables
