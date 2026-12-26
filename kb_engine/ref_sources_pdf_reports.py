import json, sqlite3
from pathlib import Path
from datetime import datetime
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib import colors
from kb_engine.biochem_docs_generator import _render_pdf_doc

def collect_active_reference_registry():
    ers = json.loads(Path("knowledge_core/expert_reference_sources.json").read_text(encoding="utf-8")) if Path("knowledge_core/expert_reference_sources.json").exists() else {}
    rows, sources = [], set()
    for it in (ers.get("items") or []):
        src = str(it.get("source") or "").strip()
        if src: sources.add(src)
        rows.append({"group": str(it.get("group") or "Общая база КРС"), "analyte": f"{it.get('name','')} ({it.get('canon','')})", "ref": str(it.get("ref_range") or it.get("notes") or "По стандарту источника"), "source": src})
    if Path("knowledge_core/kb.sqlite").exists():
        cx = sqlite3.connect("knowledge_core/kb.sqlite")
        try:
            for r in cx.execute("SELECT DISTINCT analyte, analyte_canon, age_group, min_val, max_val, exact_val, unit, mf_id FROM kb_metrics_index WHERE lower(species) LIKE '%крс%' OR lower(species) LIKE '%cattle%' LIMIT 250").fetchall():
                rng = f"{r[3]} - {r[4]} {r[6]}" if (r[3] is not None and r[4] is not None) else (f"{r[5]} {r[6]}" if r[5] is not None else "")
                if rng.strip(): rows.append({"group": str(r[2] or "КРС (общая)"), "analyte": f"{r[0]} ({r[1]})", "ref": rng.strip(), "source": f"Ядро знаний [{r[7]}]"})
        except Exception: pass
        finally: cx.close()
    return sorted(sources), rows

def build_general_sources_pdf() -> bytes:
    sources, _ = collect_active_reference_registry()
    def _build(st_h1, st_h2, st_p, fn_font):
        st_sm = ParagraphStyle("BSM", parent=st_p, fontSize=8.5, leading=11)
        story = [Paragraph("ОБЩИЙ СПИСОК ИСТОЧНИКОВ РЕФЕРЕНСНЫХ ИНТЕРВАЛОВ", st_h1),
                 Paragraph(f"<i>Дата формирования: {datetime.now().strftime('%d.%m.%Y %H:%M')} | Фактически используемые в интерпретациях источники (без раскрытия числовых значений)</i>", st_sm), Spacer(1, 10)]
        tbl = Table([["№", "Научный / нормативный источник"]] + [[str(i), Paragraph(s, st_p)] for i, s in enumerate(sources, 1)], colWidths=[30, 460])
        tbl.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#7a1c1c")), ("TEXTCOLOR", (0,0), (-1,0), colors.white), ("GRID", (0,0), (-1,-1), 0.4, colors.grey), ("VALIGN", (0,0), (-1,-1), "TOP")]))
        story.append(tbl); return story
    return _render_pdf_doc(_build)[0]

def build_detailed_sources_pdf() -> bytes:
    _, rows = collect_active_reference_registry()
    def _build(st_h1, st_h2, st_p, fn_font):
        st_sm = ParagraphStyle("BSM", parent=st_p, fontSize=8.5, leading=11)
        story = [Paragraph("РАСШИРЕННЫЙ РЕЕСТР ИСТОЧНИКОВ И ЧИСЛОВЫХ РЕФЕРЕНСОВ ПО ГРУППАМ", st_h1),
                 Paragraph(f"<i>Дата формирования: {datetime.now().strftime('%d.%m.%Y %H:%M')} | Служебный отчёт Суперадмина ({len(rows)} позиций)</i>", st_sm), Spacer(1, 10)]
        data = [["Группа / Возраст", "Показатель", "Референс", "Источник"]] + [[Paragraph(r["group"], st_sm), Paragraph(r["analyte"], st_sm), Paragraph(r["ref"], st_sm), Paragraph(r["source"], st_sm)] for r in rows[:300]]
        tbl = Table(data, colWidths=[105, 125, 85, 175], repeatRows=1)
        tbl.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#7a1c1c")), ("TEXTCOLOR", (0,0), (-1,0), colors.white), ("GRID", (0,0), (-1,-1), 0.35, colors.grey), ("VALIGN", (0,0), (-1,-1), "TOP")]))
        story.append(tbl); return story
    return _render_pdf_doc(_build)[0]
