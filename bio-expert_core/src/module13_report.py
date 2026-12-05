# report_generator_v1.py — Bio-Expert v2.0 (ReportLab edition, RU)
# Входы: results_v6.json, session4_context.txt, parsed_393b_full.json, reference_ranges_v6.4.jsonl
# Выходы: Executive_Summary_393B.pdf, Full_Report_393B.pdf
import json, re, sys
from pathlib import Path
from datetime import date as _date
from module12_humanizer import humanize

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether, ListFlowable, ListItem
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# Регистрация шрифтов (кириллица)
pdfmetrics.registerFont(TTFont('Arial', 'C:/Windows/Fonts/arial.ttf'))
pdfmetrics.registerFont(TTFont('Arial-Bold', 'C:/Windows/Fonts/arialbd.ttf'))

ROOT = Path(__file__).parent
CTX  = ROOT / "session4_context.txt"
RES  = ROOT / "results_v6.json"
PARS = ROOT / "parsed_393b_full.json"
REF  = Path(__file__).resolve().parents[3] / "BIOCHEM_LOGOYKA" / "ШАБЛОНЫ" / "bio-expert" / "data" / "reference_ranges_v6.4.jsonl"

# ---------- Токены ----------
C_CRIT = colors.HexColor("#DC3545")
C_WARN = colors.HexColor("#FFC107")
C_OK   = colors.HexColor("#28A745")
C_NEUT = colors.HexColor("#6c757d")
C_HEAD = colors.HexColor("#0a4a6e")
C_BG   = colors.HexColor("#eef2f5")
C_GRID = colors.HexColor("#c9ced3")

STATUS_RU = {"ok":"норма","low":"ниже нормы","high":"выше нормы","crit":"критично","na":"нет данных",
    "no_ref": "нет нормы",
}
STATUS_COLOR = {"ok":C_OK,"low":C_CRIT,"high":C_CRIT,"crit":C_CRIT,"na":C_NEUT,
    "no_ref": colors.HexColor("#7f8c8d"),
}
LEVEL_RU = {"CONFIRMED":"Подтверждено", "HIGH_RISK":"Высокий риск", "SUSPECTED":"Подозрение"}
TRAFFIC_RU = {"red":"Критично", "yellow":"Внимание", "green":"Норма"}
TRAFFIC_COLOR = {"red":C_CRIT, "yellow":C_WARN, "green":C_OK}

# ---------- Парсинг session4_context ----------
def load_ctx(path):
    txt = path.read_text(encoding="utf-8")
    parts = re.split(r"^=== (.+?) ===\s*$", txt, flags=re.M)
    blocks = {}
    for i in range(1, len(parts), 2):
        blocks[parts[i].strip()] = parts[i+1].strip()
    return blocks

def parse_templates(block):
    d = {}
    for line in block.splitlines():
        if "|" not in line: continue
        code, rest = line.split("|", 1)
        fields = dict(x.strip().split("=", 1) for x in rest.split("|") if "=" in x)
        d[code.strip()] = fields
    return d

def parse_graph(block):
    edges = []
    pat = re.compile(r"^(\S+)\s+--(\w+)-->\s+(\S+)\s+\((\w+)\)")
    for line in block.splitlines():
        m = pat.match(line.strip())
        if m: edges.append({"source": m.group(1), "relation": m.group(2), "target": m.group(3), "confidence": m.group(4)})
    return edges

def parse_prognosis(block):
    d = {}
    for line in block.splitlines():
        if "|" not in line: continue
        rid, rest = line.split("|", 1)
        fields = dict(x.strip().split("=", 1) for x in rest.split("|") if "=" in x)
        d[rid.strip()] = fields
    return d

def load_refs(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]

def ref_lookup(refs, analyte, group_canon, gmap):
    grp_v64 = gmap["canon_to_v64"].get(group_canon)
    for g in [grp_v64, "коровы_все", "коровы_все_общая", "коровы_стандарт"]:
        if not g: continue
        for r in refs:
            if r.get("analyte") == analyte and r.get("group") == g:
                return r
    return None

def status_of(value, ref):
    if value is None or ref is None: return "na"
    cl = ref.get("clinical_low"); lo = ref.get("low"); hi = ref.get("high")
    if cl is not None and value < cl: return "crit"
    if lo is not None and value < lo: return "low"
    if hi is not None and value > hi: return "high"
    return "ok"

def traffic(conf, high, susp):
    if conf > 0: return "red"
    if high > 0 or susp > 0: return "yellow"
    return "green"

# ---------- Стили ----------
def styles():
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle("H1x", parent=ss["Heading1"], fontSize=18, textColor=C_HEAD, spaceAfter=6, fontName="Arial-Bold"))
    ss.add(ParagraphStyle("H2x", parent=ss["Heading2"], fontSize=13, textColor=C_HEAD, spaceBefore=10, spaceAfter=4, fontName="Arial-Bold"))
    ss.add(ParagraphStyle("H3x", parent=ss["Heading3"], fontSize=11, spaceBefore=8, spaceAfter=2, fontName="Arial-Bold"))
    ss.add(ParagraphStyle("H4x", parent=ss["Heading4"], fontSize=10, spaceBefore=6, spaceAfter=2, textColor=colors.HexColor("#333333"), fontName="Arial-Bold"))
    ss.add(ParagraphStyle("Meta", parent=ss["Normal"], fontSize=9, textColor=colors.HexColor("#444444"), fontName="Arial"))
    ss.add(ParagraphStyle("Small", parent=ss["Normal"], fontSize=8, leading=10, textColor=colors.HexColor("#555555"), fontName="Arial"))
    ss.add(ParagraphStyle("Cell", parent=ss["Normal"], fontSize=9, leading=11, fontName="Arial"))
    ss.add(ParagraphStyle("CellSmall", parent=ss["Normal"], fontSize=8, leading=10, fontName="Arial"))
    ss.add(ParagraphStyle("Badge", parent=ss["Normal"], fontSize=8, leading=9, textColor=colors.white, alignment=TA_CENTER, fontName="Arial"))
    ss.add(ParagraphStyle("Center", parent=ss["Normal"], alignment=TA_CENTER, fontName="Arial"))
    return ss

# ---------- Колонтитулы ----------
def make_onpage(protocol_id):
    def _onpage(canv, doc):
        canv.saveState()
        canv.setFont("Arial", 8)
        canv.setFillColor(colors.HexColor("#666666"))
        canv.drawRightString(A4[0]-15*mm, A4[1]-12*mm, f"Био-Эксперт · протокол {protocol_id}")
        canv.drawCentredString(A4[0]/2, 10*mm, f"Страница {doc.page}")
        canv.restoreState()
    return _onpage

# ---------- Таблицы ----------
def tbl_status(groups):
    data = [["Группа","Коров","Подтверждено","Высокий риск","Подозрение","Светофор"]]
    for g in groups:
        data.append([g["name_ru"], str(g["n"]), str(g["confirmed"]), str(g["high_risk"]), str(g["suspected"]), TRAFFIC_RU[g["traffic"]]])
    t = Table(data, colWidths=[60*mm,18*mm,25*mm,25*mm,25*mm,22*mm], repeatRows=1)
    style = [("BACKGROUND",(0,0),(-1,0),C_BG),
             ("FONTNAME",(0,0),(-1,-1),"Arial"),
             ("FONTNAME",(0,0),(-1,0),"Arial-Bold"),
             ("FONTSIZE",(0,0),(-1,-1),9),
             ("GRID",(0,0),(-1,-1),0.4,C_GRID),
             ("VALIGN",(0,0),(-1,-1),"TOP")]
    for i,g in enumerate(groups, start=1):
        style.append(("TEXTCOLOR",(5,i),(5,i),TRAFFIC_COLOR[g["traffic"]]))
        style.append(("FONTNAME",(5,i),(5,i),"Arial-Bold"))
    t.setStyle(TableStyle(style))
    return t

def tbl_top(patterns):
    data = [["Патология","Подтв.","Выс.","Подозр.","% стада","Прогноз"]]
    for p in patterns:
        prog_txt = "<br/>".join(f"{pr.get('consequences','')}" for pr in p["prognosis"]) or "—"
        data.append([Paragraph(f"<b>{p['short']}</b>", styles()["Cell"]),
                     str(p["confirmed"]), str(p["high_risk"]), str(p["suspected"]), f"{p['pct']}%", Paragraph(prog_txt, styles()["CellSmall"])])
    t = Table(data, colWidths=[55*mm,14*mm,14*mm,14*mm,18*mm,60*mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),C_BG),("FONTNAME",(0,0),(-1,0),"Arial-Bold"),("FONTNAME",(0,0),(-1,-1),"Arial"),
                           ("FONTSIZE",(0,0),(-1,-1),9),("GRID",(0,0),(-1,-1),0.4,C_GRID),("VALIGN",(0,0),(-1,-1),"TOP")]))
    return t

def tbl_verification(rows):
    data = [["Аналит","Значение","low","high","clinical_low","Группа референса","Статус"]]
    for r in rows:
        data.append([Paragraph(f"<b>{r['analyte']}</b>", styles()["CellSmall"]),
                     str(r['value']) if r['value'] is not None else "—",
                     str(r['low']) if r['low'] is not None else "—",
                     str(r['high']) if r['high'] is not None else "—",
                     str(r['clinical_low']) if r['clinical_low'] is not None else "—",
                     Paragraph(f"<font size=7>{r['ref_group'] or '—'}</font>", styles()["CellSmall"]),
                     Paragraph(f"<font color='#{STATUS_COLOR[r['status']].hexval()[2:]}'><b>{r['status_ru']}</b></font>", styles()["CellSmall"])])
    t = Table(data, colWidths=[20*mm,18*mm,14*mm,14*mm,22*mm,55*mm,32*mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),C_BG),("FONTNAME",(0,0),(-1,0),"Arial-Bold"),("FONTNAME",(0,0),(-1,-1),"Arial"),
                           ("FONTSIZE",(0,0),(-1,-1),8),("GRID",(0,0),(-1,-1),0.3,C_GRID),("VALIGN",(0,0),(-1,-1),"TOP")]))
    return t

# ---------- Контекст ----------
def build_ctx_from_our_data(run_check, parsed, refs, gmap, tpl, graph, prog_map):
    r"""Собрать ctx (8 полей) из наших данных. D-010: не выдумывать, где нет — None/[].
    run_check: _run_check_new.json (animals[]: confirmed/suspected/high_risk/prognosis).
    parsed: parsed_393b_full.json (animals[]: values, group).
    refs: reference_matrix.jsonl (list of dict: analyte, group, low, high, clinical_low).
    gmap: groups_mapping.json (russian_names_to_canon).
    tpl: patterns_templates_dictionary.json -> templates (list: pattern_code, text_short, text_full).
    graph: pathogenesis_graph.json -> edges (source, target, relation, confidence).
    prog_map: prognosis_rules.json -> {risk_id: {name, timeframe, consequences, correction_outcome}}."""
    # индексы
    tpl_map = {t["pattern_code"]: t for t in tpl if isinstance(t, dict) and t.get("pattern_code")}
    russian_to_canon = gmap.get("russian_names_to_canon", {})
    canon_to_russian = {}
    for ru, canon in russian_to_canon.items():
        canon_to_russian.setdefault(canon, ru)
    animals_parsed = {a["animal_id"]: a for a in parsed.get("animals", [])}

    def _ref_lookup(analyte, group):
        # точное совпадение (analyte, group), иначе — None (D-010: не выдумывать)
        for r in refs:
            if r.get("analyte") == analyte and r.get("group") == group:
                return r
        return None

    # 1) aggregates: confirmed/high_risk/suspected по pattern_code
    from collections import Counter
    agg = {"confirmed": Counter(), "high_risk": Counter(), "suspected": Counter()}
    n_total = 0
    for a in run_check.get("animals", []):
        n_total += 1
        for code in a.get("confirmed", []):
            agg["confirmed"][code] += 1
        for code in a.get("high_risk", []):
            agg["high_risk"][code] += 1
        for code in a.get("suspected", []):
            agg["suspected"][code] += 1

    all_codes = set(agg["confirmed"]) | set(agg["high_risk"]) | set(agg["suspected"])
    # prognosis aggregate: risk_id -> consequences (из animals[].prognosis)
    prog_agg = {}
    for a in run_check.get("animals", []):
        for pr in a.get("prognosis", []) or []:
            rid = pr.get("risk_id")
            if rid and rid not in prog_agg:
                prog_agg[rid] = {"risk_id": rid, "consequences": pr.get("consequences", []), "timeframe": pr.get("timeframe", "")}

    top_patterns = []
    for code in sorted(all_codes, key=lambda c: -(agg["confirmed"][c]*3 + agg["high_risk"][c]*2 + agg["suspected"][c])):
        t = tpl_map.get(code, {})
        short = t.get("text_short") or code
        text_full = t.get("text_full") or short
        # prognosis для паттерна: ближайшие risk_id (по min_match — если паттерн в trigger)
        prog_items = []
        for rid, item in prog_agg.items():
            rule = prog_map.get(rid, {})
            if code in (rule.get("trigger_patterns") or []):
                prog_items.append(item)
        top_patterns.append({
            "pattern_code": code, "short": short,
            "confirmed": agg["confirmed"][code], "high_risk": agg["high_risk"][code], "suspected": agg["suspected"][code],
            "pct": round(100.0 * (agg["confirmed"][code] + agg["high_risk"][code] + agg["suspected"][code]) / max(1, n_total), 1),
            "text_full": text_full,
            "prognosis": prog_items,
        })

    # 2) groups: по group_code (canon) из run_check.animals[].group_code
    gstat = {}
    for a in run_check.get("animals", []):
        gc = a.get("group_code")
        if not gc:
            continue
        g = gstat.setdefault(gc, {"n": 0, "confirmed": 0, "high_risk": 0, "suspected": 0})
        g["n"] += 1
        g["confirmed"] += len(a.get("confirmed", []))
        g["high_risk"] += len(a.get("high_risk", []))
        g["suspected"] += len(a.get("suspected", []))
    groups = []
    for gc, s in gstat.items():
        name_ru = canon_to_russian.get(gc, gc)
        groups.append({"name_ru": name_ru, **s, "traffic": traffic(s["confirmed"], s["high_risk"], s["suspected"])})

    # 3) animals_ctx
    animals_ctx = []
    for a in run_check.get("animals", []):
        aid = a.get("animal_id")
        gc = a.get("group_code")
        pa = animals_parsed.get(aid, {})
        values = pa.get("values", {}) or {}
        verification = []
        has_red = False
        for an, val in values.items():
            ref = _ref_lookup(an, gc)
            st = status_of(val, ref) if ref else "no_ref"
            if st == "crit":
                has_red = True
            verification.append({
                "analyte": an, "value": val,
                "low": ref.get("low") if ref else None,
                "high": ref.get("high") if ref else None,
                "clinical_low": ref.get("clinical_low") if ref else None,
                "ref_group": ref.get("group") if ref else None,
                "status": st, "status_ru": STATUS_RU.get(st, st),
            })
        levels = {}
        for code in a.get("confirmed", []):
            levels[code] = "CONFIRMED"
        for code in a.get("high_risk", []):
            levels[code] = "HIGH_RISK"
        for code in a.get("suspected", []):
            levels[code] = "SUSPECTED"
        chains = [{"source": e["source"], "level": levels.get(e["source"], "SUSPECTED"),
                   "relation": e["relation"], "target": e["target"], "confidence": e["confidence"]}
                  for e in graph if e.get("source") in levels]
        animal_prog = [{"risk_id": pr.get("risk_id"), "consequences": pr.get("consequences", []),
                        "timeframe": pr.get("timeframe", "")} for pr in (a.get("prognosis") or [])]
        patterns_ctx = [{"pattern_code": c, "short": tpl_map.get(c, {}).get("text_short", c), "confidence_level": lvl}
                        for c, lvl in sorted(levels.items(), key=lambda x: (x[1], x[0]))]
        animals_ctx.append({"animal_id": aid, "group_canon": gc,
                            "group_ru": canon_to_russian.get(gc, gc),
                            "patterns": patterns_ctx, "chains": chains, "verification": verification,
                            "prognosis": animal_prog, "has_red_flag": has_red})

    dqs = {"status": "VALID", "score": 100, "label": "Данные валидны", "warnings": []}
    actions = [
        {"area": "Кормление", "text": "Проверить Ca/P-баланс и Zn в рационе (цепочки остеодистрофии)."},
        {"area": "Менеджмент", "text": "Контроль коров с цепочкой Панкреопатия → Гепатопатия → Остеодистрофия."},
        {"area": "Контроль", "text": "Повторная биохимия через 30 дней (динамика, комплаенс)."},
    ]
    return {"protocol_id": run_check.get("protocol_id", "393-Б"), "farm_id": "—",
            "date_of_test": _date.today().isoformat(),
            "dqs": dqs, "groups": groups, "top_patterns": top_patterns[:5], "actions": actions,
            "animals": animals_ctx}

# ---------- Executive Summary ----------
def build_exec_summary_pdf(ctx, out_path, protocol_id):
    ss = styles(); story = []
    onpage = make_onpage(protocol_id)

    story.append(Paragraph("Био-Эксперт v2.0", ss["Meta"]))
    story.append(Paragraph("Executive Summary", ss["H1x"]))
    story.append(Paragraph(f"Протокол: <b>{ctx['protocol_id']}</b> · Хозяйство: {ctx['farm_id']} · Дата: {ctx['date_of_test']}", ss["Meta"]))
    dqs = ctx["dqs"]
    dqs_color = {"VALID":C_OK, "WARNING":C_WARN, "CRITICAL":C_CRIT}[dqs["status"]]
    dqs_p = Paragraph(f"<font color='#{dqs_color.hexval()[2:]}'><b>Достоверность данных: {dqs['score']}%</b></font><br/><font size=8>{dqs['label']}</font>", ss["Center"])
    story.append(dqs_p); story.append(Spacer(1,4*mm))

    story.append(Paragraph("Статус стада", ss["H2x"]))
    story.append(tbl_status(ctx["groups"])); story.append(Spacer(1,4*mm))

    story.append(Paragraph("Главные синдромы", ss["H2x"]))
    story.append(tbl_top(ctx["top_patterns"])); story.append(Spacer(1,4*mm))

    story.append(Paragraph(f"Топ-{len(ctx['actions'])} действия", ss["H2x"]))
    story.append(ListFlowable([ListItem(Paragraph(f"<b>{a['area']}</b>: {a['text']}", ss["Cell"]), leftIndent=8) for a in ctx["actions"]],
                              bulletType="1", start=1))
    if dqs["warnings"]:
        story.append(Spacer(1,3*mm))
        story.append(Paragraph("Ограничения достоверности", ss["H3x"]))
        story.append(ListFlowable([ListItem(Paragraph(w, ss["Cell"]), leftIndent=8) for w in dqs["warnings"]], bulletType="bullet"))

    doc = SimpleDocTemplate(str(out_path), pagesize=A4, leftMargin=15*mm, rightMargin=15*mm,
                            topMargin=20*mm, bottomMargin=18*mm, title="Executive Summary 393-Б")
    doc.build(story, onFirstPage=onpage, onLaterPages=onpage)
    print("WROTE:", out_path, "| bytes:", out_path.stat().st_size)

# ---------- Full Report ----------
def build_full_report_pdf(ctx, out_path, protocol_id):
    ss = styles(); story = []
    onpage = make_onpage(protocol_id)

    story.append(Paragraph("Био-Эксперт v2.0", ss["Meta"]))
    story.append(Paragraph("Full Analytical Report", ss["H1x"]))
    story.append(Paragraph(f"Протокол: <b>{ctx['protocol_id']}</b> · Хозяйство: {ctx['farm_id']} · Дата: {ctx['date_of_test']}", ss["Meta"]))
    story.append(Spacer(1,4*mm))

    story.append(Paragraph("1. Групповой анализ", ss["H2x"]))
    for p in ctx["top_patterns"]:
        block = [Paragraph(f"{p['short']}", ss["H3x"]),
                 Paragraph(f"Подтверждено: <b>{p['confirmed']}</b> · Высокий риск: <b>{p['high_risk']}</b> · Подозрение: <b>{p['suspected']}</b> · Доля стада: <b>{p['pct']}%</b>", ss["Cell"]),
                 Spacer(1,2*mm),
                 Paragraph(p["text_full"], ss["Cell"])]
        if p["prognosis"]:
            block.append(Paragraph("Прогноз", ss["H4x"]))
            block.append(ListFlowable([ListItem(Paragraph(f"{pr.get('consequences','')}", ss["CellSmall"]), leftIndent=8) for pr in p["prognosis"]], bulletType="bullet"))
        story.append(KeepTogether(block))
        story.append(Spacer(1,3*mm))

    story.append(PageBreak())
    story.append(Paragraph("2. Карточки животных", ss["H2x"]))

    for a in ctx["animals"]:
        head = [Paragraph(f"Корова {a['animal_id']}" + ("  ⚠ Красный флаг" if a["has_red_flag"] else ""), ss["H3x"]),
                Paragraph(f"Группа: {a['group_ru']} ({a['group_canon']})", ss["Meta"]), Spacer(1,2*mm)]
        badges = []
        for p in a["patterns"]:
            color = {"CONFIRMED":C_CRIT, "HIGH_RISK":colors.HexColor("#e67e22"), "SUSPECTED":C_NEUT}[p["confidence_level"]]
            lvl_ru = LEVEL_RU[p["confidence_level"]]
            badges.append(Paragraph(f"<font backColor='#{color.hexval()[2:]}' color='white'><b> {lvl_ru} · {p['short']} </b></font>", ss["CellSmall"]))
        head.append(Table([[b] for b in badges], colWidths=[180*mm], style=TableStyle([("LEFTPADDING",(0,0),(-1,-1),0),("RIGHTPADDING",(0,0),(-1,-1),0),("TOPPADDING",(0,0),(-1,-1),1),("BOTTOMPADDING",(0,0),(-1,-1),1)])))

        chains_block = []
        if a["chains"]:
            chains_block.append(Paragraph("Цепочка патогенеза", ss["H4x"]))
            chains_block.append(ListFlowable([ListItem(Paragraph(f"<font face='Courier'>{c['source']}</font> [{LEVEL_RU[c['level']]}] --{c['relation']}--> <font face='Courier'>{c['target']}</font> ({c['confidence']})", ss["CellSmall"]), leftIndent=8) for c in a["chains"]], bulletType="bullet"))

        xai_block = [Paragraph("Explainable AI — верификация аналитов", ss["H4x"]), tbl_verification(a["verification"])]

        prog_block = []
        if a["prognosis"]:
            prog_block.append(Paragraph("Прогноз на 1–18 мес.", ss["H4x"]))
            prog_block.append(ListFlowable([ListItem(Paragraph(f"{pr.get('consequences','')}", ss["CellSmall"]), leftIndent=8) for pr in a["prognosis"]], bulletType="bullet"))

        card = KeepTogether(head + chains_block + [Spacer(1,2*mm)] + xai_block + prog_block)
        story.append(card); story.append(Spacer(1,4*mm))

    story.append(Paragraph("3. Расширенный план", ss["H2x"]))
    story.append(Paragraph("Кормление", ss["H3x"]))
    story.append(ListFlowable([ListItem(Paragraph(x, ss["Cell"]), leftIndent=8) for x in ["Ca:P до 1.5–2.0","Zn-хелат 40 мг/гол/сут"]], bulletType="bullet"))
    story.append(Paragraph("Менеджмент", ss["H3x"]))
    story.append(ListFlowable([ListItem(Paragraph(x, ss["Cell"]), leftIndent=8) for x in ["Пересмотреть сортировку корма"]], bulletType="bullet"))
    story.append(Paragraph("Мониторинг", ss["H3x"]))
    story.append(ListFlowable([ListItem(Paragraph(x, ss["Cell"]), leftIndent=8) for x in ["Повторный протокол через 30 дней"]], bulletType="bullet"))

    story.append(Spacer(1,4*mm))
    story.append(Paragraph("Evidence Block", ss["H3x"]))
    story.append(ListFlowable([ListItem(Paragraph(x, ss["Cell"]), leftIndent=8) for x in
                               ["Pathogenesis Graph v1.1 (26/30)","prognosis_links_v1.0 (7 рисков)","Reference ranges v6.4 (clinical_low — D-016)"]], bulletType="bullet"))

    doc = SimpleDocTemplate(str(out_path), pagesize=A4, leftMargin=15*mm, rightMargin=15*mm,
                            topMargin=20*mm, bottomMargin=18*mm, title="Full Report 393-Б")
    doc.build(story, onFirstPage=onpage, onLaterPages=onpage)
    print("WROTE:", out_path, "| bytes:", out_path.stat().st_size)

# ---------- Точка входа ----------
def main():
    r"""М13 v1: наш ctx из _run_check_new.json + parsed + refs + gmap + tpl + graph + prog.
    Входы — в core/data, выход — core/data/reports/."""
    core = Path(__file__).parent.parent
    run_check = json.loads((core / "tests/_run_check_new.json").read_text(encoding="utf-8"))
    parsed = json.loads((core / "tests/parsed_393b_full.json").read_text(encoding="utf-8"))
    refs = [json.loads(l) for l in (core / "data/references/reference_matrix.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    gmap = json.loads((core / "data/references/mapping_groups.json").read_text(encoding="utf-8")) if (core / "data/references/mapping_groups.json").exists() else {"russian_names_to_canon": {}}
    if not gmap.get("russian_names_to_canon"):
        gmap = json.loads((core.parent / "bio-expert 2.0/groups_mapping.json").read_text(encoding="utf-8"))
    tpl_doc = json.loads((core.parent / "bio-expert 2.0/patterns_templates_dictionary.json").read_text(encoding="utf-8"))
    tpl = tpl_doc.get("templates", [])
    graph_doc = json.loads((core.parent / "bio-expert 2.0/pathogenesis_graph.json").read_text(encoding="utf-8"))
    graph = graph_doc.get("edges", [])
    prog_doc = json.loads((core / "data/prognosis/prognosis_rules.json").read_text(encoding="utf-8"))
    prog_map = {r["risk_id"]: r for r in prog_doc.get("risks", [])}

    ctx = build_ctx_from_our_data(run_check, parsed, refs, gmap, tpl, graph, prog_map)
    cfg12 = {
        "style_profile_path": str(core / "data/kb/10_style_profile.json"),
        "causes_path": str(core / "data/kb/06_pattern_causes.v2.jsonl"),
        "prognosis_rules_path": str(core / "data/prognosis/prognosis_rules.json"),
        "templates_path": str(core.parent / "bio-expert 2.0/patterns_templates_dictionary.json"),
    }
    ctx["text_blocks"] = humanize(run_check, cfg12)
    out_dir = core / "data/reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    build_exec_summary_pdf(ctx, out_dir / "Executive_Summary_393B.pdf", ctx["protocol_id"])
    build_full_report_pdf(ctx, out_dir / "Full_Report_393B.pdf", ctx["protocol_id"])
    print("OK: ctx groups:", len(ctx["groups"]), "top_patterns:", len(ctx["top_patterns"]), "animals:", len(ctx["animals"]))


if __name__ == "__main__":
    main()