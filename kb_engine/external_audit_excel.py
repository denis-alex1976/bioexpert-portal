import math, io, json, sqlite3, py_compile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

def calc_audit_sample_metrics(pool_n: int, custom_n: int = 0) -> Dict[str, Any]:
    N = max(0, int(pool_n))
    if N == 0:
        return {"pool_n": 0, "rec_n": 0, "use_n": 0, "rep_pct": 0.0, "err_pct": 0.0}
    z2pq = (1.96 ** 2) * 0.25
    e2 = 0.05 ** 2
    n0 = z2pq / e2
    rec_n = max(1, min(N, math.ceil((n0 * N) / (n0 + N - 1))))
    use_n = max(1, min(N, int(custom_n) if int(custom_n) > 0 else rec_n))
    rep_pct = round(use_n * 100.0 / N, 1)
    if use_n >= N:
        err_pct = 0.0
    else:
        fpc = (N - use_n) / max(1, N - 1)
        err_pct = round(100.0 * 1.96 * math.sqrt((0.25 / use_n) * fpc), 1)
    return {"pool_n": N, "rec_n": rec_n, "use_n": use_n, "rep_pct": rep_pct, "err_pct": err_pct}

def query_audit_pool(db_path: str, status_f: str, shard_f: str, q_str: str, scope_f: str = "cards") -> List[Dict[str, Any]]:
    cx = sqlite3.connect(db_path)
    cx.row_factory = sqlite3.Row
    wh, args = ["status != 'deprecated'"], []
    if scope_f == "cards":
        wh.append("mf_id NOT LIKE 'MF-INST-%'")
    elif scope_f == "inst":
        wh.append("mf_id LIKE 'MF-INST-%'")
    if status_f and status_f != "Все":
        wh.append("status = ?"); args.append(status_f)
    if shard_f and shard_f != "Все":
        wh.append("species_shard = ?"); args.append(shard_f)
    if q_str and q_str.strip():
        lk = f"%{q_str.strip()}%"
        wh.append("(fact_summary LIKE ? OR exact_quote LIKE ? OR sources_json LIKE ?)")
        args.extend([lk, lk, lk])
    rows = [dict(r) for r in cx.execute(f"SELECT mf_id, species_shard, species, chain_role, status, source_tier, fact_summary, exact_quote, sources_json, page_num, quality_notes FROM cards WHERE {' AND '.join(wh)} ORDER BY sources_json, page_num", args).fetchall()]
    cx.close()
    return rows

def build_audit_excel_bytes(pool: List[Dict[str, Any]], use_n: int, meta: Dict[str, Any]) -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.worksheet.datavalidation import DataValidation
    N = len(pool)
    if use_n >= N:
        sample = pool
    else:
        step = N / float(use_n)
        sample = [pool[min(N - 1, int(i * step))] for i in range(use_n)]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ведомость аудита БД"
    ws.merge_cells("A1:J1")
    ws["A1"] = f"ВЕДОМОСТЬ НЕЗАВИСИМОГО ВНЕШНЕГО ЭКСПЕРТНОГО АУДИТА БД «БИОЭКСПЕРТ» | {datetime.now().strftime('%d.%m.%Y %H:%M')}"
    ws["A1"].font = Font(bold=True, size=12, color="FFFFFF")
    ws["A1"].fill = PatternFill("solid", fgColor="4C1D95")
    ws.merge_cells("A2:J2")
    ws["A2"] = f"Фильтр: вид={meta.get('shard','Все')}, статус={meta.get('status','Все')} | Пул N={N}, выборка n={len(sample)} ({meta.get('rep_pct',0)}% охвата, погрешность ±{meta.get('err_pct',0)}% при 95% ДИ)"
    ws["A2"].font = Font(italic=True, size=10, color="3B0764")
    headers = ["ID карточки (не менять)", "Вид", "Роль / Категория", "Текущий статус", "Формулировка факта и нормы", "Цитата и источник (стр.)", "Примечание авто-аудита", "Вердикт эксперта (выбор)", "Комментарий / правка нормы", "ФИО и организация эксперта"]
    ws.append(headers)
    for col_i in range(1, 11):
        c = ws.cell(row=3, column=col_i)
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="6D28D9")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for r in sample:
        srcs = ", ".join(json.loads(r.get("sources_json") or "[]")) if str(r.get("sources_json","")).startswith("[") else str(r.get("sources_json",""))
        ws.append([r["mf_id"], r.get("species",""), r.get("chain_role",""), {"conflict": "🔴 Расхождение / уточнение (conflict)", "unverified": "🟡 На сверке (unverified)", "quarantine_review": "🟠 Карантин авто-контроля (quarantine)", "partially_confirmed": "🔵 Частично подтверждено", "confirmed": "🟢 Подтверждено"}.get(r.get("status",""), r.get("status","")), r.get("fact_summary",""), f"{r.get('exact_quote','')} [{srcs}, стр.{r.get('page_num','')}]", r.get("quality_notes",""), "", "", ""])
    dv = DataValidation(type="list", formula1='"Подтвердить (confirmed),Отклонить / В архив (deprecated),Требует уточнения"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"H4:H{len(sample)+3}")
    widths = [18, 16, 22, 16, 48, 44, 28, 26, 34, 28]
    for idx, w in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = w
    for row in ws.iter_rows(min_row=4, max_row=len(sample)+3):
        for cell in row: cell.alignment = Alignment(vertical="top", wrap_text=True)
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()

def parse_and_apply_audit_excel(file_bytes: bytes, db_path: str, apply_now: bool = False) -> Dict[str, Any]:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb.active
    items = []
    for row in ws.iter_rows(min_row=4, values_only=True):
        if not row or not row[0]: continue
        mf_id = str(row[0]).strip()
        verd_raw = str(row[7] or "").strip().lower()
        if not verd_raw: continue
        new_st = "confirmed" if "подтверд" in verd_raw or "confirmed" in verd_raw else ("deprecated" if "отклон" in verd_raw or "deprecated" in verd_raw else "unverified")
        items.append({"mf_id": mf_id, "new_status": new_st, "note": str(row[8] or "").strip(), "expert": str(row[9] or "").strip()})
    if apply_now and items:
        cx = sqlite3.connect(db_path)
        now_s = datetime.now().strftime("%d.%m.%Y")
        for it in items:
            exp_lbl = it["expert"] or "Независимый ветеринарный эксперт"
            q_add = f"[Внешний аудит {now_s}: {exp_lbl}] {it['note']}".strip()
            cx.execute("UPDATE cards SET status = ?, quality_notes = TRIM(COALESCE(quality_notes,'') || ' | ' || ?), updated_at = ? WHERE mf_id = ?", (it["new_status"], q_add, datetime.now().isoformat(), it["mf_id"]))
        cx.execute("INSERT INTO cards_fts(cards_fts) VALUES('rebuild')")
        cx.commit(); cx.close()
    return {"total_filled": len(items), "confirmed": sum(1 for x in items if x["new_status"] == "confirmed"), "deprecated": sum(1 for x in items if x["new_status"] == "deprecated"), "clarify": sum(1 for x in items if x["new_status"] == "unverified"), "items": items}
