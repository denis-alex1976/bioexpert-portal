import sqlite3, json
from pathlib import Path
from typing import List, Dict, Any

DB_PATH = Path("knowledge_core/kb.sqlite")

def _ro_conn() -> sqlite3.Connection:
    cx = sqlite3.connect(str(DB_PATH), timeout=30.0)
    cx.row_factory = sqlite3.Row
    cx.execute("PRAGMA query_only = ON;")
    cx.create_function("RU_LOW", 1, lambda s: str(s or "").lower())
    return cx

def query_verified_evidence(
    query_text: str,
    species_shard: str = "cattle",
    matrix_type: str = "",
    lifecycle_stage: str = "",
    limit: int = 5,
) -> List[Dict[str, Any]]:
    """Возвращает строго верифицированные факты из kb.sqlite с цитатами и протоколами вмешательства."""
    if not DB_PATH.exists():
        return []
    cx = _ro_conn()
    try:
        tokens = [w.strip().lower() for w in str(query_text or "").replace(",", " ").split() if len(w.strip()) >= 3][:6]
        sql = (
            "SELECT mf_id, species, age_group, status, fact_summary, exact_quote, pathogenesis_chain, "
            "sources_json, matrix_type, lifecycle_stage, evidence_grade, actionable_protocol "
            "FROM cards WHERE status IN ('confirmed', 'partially_confirmed') "
            "AND species_shard IN (?, 'general', 'multi_species')"
        )
        params: List[Any] = [species_shard]
        if matrix_type:
            sql += " AND (matrix_type = ? OR matrix_type = '')"
            params.append(matrix_type)
        if lifecycle_stage and lifecycle_stage != "general":
            sql += " AND (lifecycle_stage = ? OR lifecycle_stage = 'general')"
            params.append(lifecycle_stage)
        for t in tokens:
            sql += " AND (RU_LOW(fact_summary) LIKE ? OR RU_LOW(pathogenesis_chain) LIKE ? OR RU_LOW(clinical_signs) LIKE ?)"
            pat = f"%{t}%"
            params.extend([pat, pat, pat])
        sql += " ORDER BY CASE evidence_grade WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 4 END, CASE status WHEN 'confirmed' THEN 1 ELSE 2 END LIMIT ?"
        params.append(int(limit))
        out = []
        for r in cx.execute(sql, params).fetchall():
            d = dict(r)
            try:
                d["sources"] = json.loads(d.pop("sources_json") or "[]")
            except Exception:
                d["sources"] = []
            out.append(d)
        return out
    finally:
        cx.close()

def query_drug_instruction_official(inn_or_name: str, species_shard: str = "cattle", limit: int = 4) -> List[Dict[str, Any]]:
    """Поиск официальных инструкций (629 шт.) по ДВ или торговому названию с дозами и сроками каренции."""
    if not DB_PATH.exists():
        return []
    cx = _ro_conn()
    try:
        q = f"%{str(inn_or_name or '').strip().lower()}%"
        rows = cx.execute(
            "SELECT inst_id, category, trade_name, species_shard, antigens_or_inn, indications, route, dose, regimen, "
            "withdrawal_milk_days, withdrawal_meat_days, reg_number "
            "FROM product_instructions WHERE (RU_LOW(trade_name) LIKE ? OR RU_LOW(antigens_or_inn) LIKE ? OR RU_LOW(indications) LIKE ?) "
            "AND (species_shard = ? OR species_shard = 'general' OR species_shard LIKE ?) LIMIT ?",
            (q, q, q, species_shard, f"%{species_shard}%", int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        cx.close()

def query_stage_metrics(
    analyte_canons: List[str],
    species_shard: str = "cattle",
    matrix_type: str = "",
    lifecycle_stage: str = "",
) -> List[Dict[str, Any]]:
    """Возвращает подтверждённые числовые нормы из metrics по списку аналитов, биосреде и стадии."""
    if not DB_PATH.exists() or not analyte_canons:
        return []
    cx = _ro_conn()
    try:
        ph = ",".join("?" for _ in analyte_canons)
        sql = (
            f"SELECT m.analyte_canon, m.species, m.age_group, m.condition, m.unit, m.min_val, m.max_val, m.exact_val, "
            f"m.status, m.matrix_type, m.lifecycle_stage, c.sources_json "
            f"FROM metrics m LEFT JOIN cards c ON m.mf_id = c.mf_id "
            f"WHERE RU_LOW(m.analyte_canon) IN ({ph}) AND m.status IN ('confirmed', 'partially_confirmed') "
            f"AND m.species_shard IN (?, 'general')"
        )
        params: List[Any] = [a.lower().strip() for a in analyte_canons] + [species_shard]
        if matrix_type:
            sql += " AND (m.matrix_type = ? OR m.matrix_type = '')"
            params.append(matrix_type)
        if lifecycle_stage and lifecycle_stage != "general":
            sql += " AND (m.lifecycle_stage = ? OR m.lifecycle_stage = 'general')"
            params.append(lifecycle_stage)
        return [dict(r) for r in cx.execute(sql, params).fetchall()]
    finally:
        cx.close()
