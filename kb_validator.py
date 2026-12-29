import sqlite3, json
from pathlib import Path
from datetime import datetime

DB_PATH = "knowledge_core/kb.sqlite"
REPORT_PATH = Path("knowledge_core/kb_validator_report.json")

def run_kb_validation(save_report: bool = True) -> dict:
    cx = sqlite3.connect(DB_PATH, timeout=10)
    tot_c = cx.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
    act_c = cx.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated'").fetchone()[0]
    fts_c = cx.execute("SELECT COUNT(*) FROM cards_fts").fetchone()[0]
    emb_c = cx.execute("SELECT COUNT(*) FROM card_embeddings").fetchone()[0]

    false_conf = cx.execute("SELECT COUNT(*) FROM cards WHERE status IN ('confirmed','partially_confirmed') AND LENGTH(TRIM(COALESCE(exact_quote,'')))<15 AND COALESCE(quality_notes,'') NOT LIKE 'reasoner_ok:%'").fetchone()[0]
    wrong_gen = cx.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND species_shard='general' AND species NOT LIKE '%,%' AND LOWER(species) NOT LIKE '% и %' AND (LOWER(species) LIKE '%крс%' OR LOWER(species) LIKE '%свин%' OR LOWER(species) LIKE '%птиц%' OR LOWER(species) LIKE '%овц%' OR LOWER(species) LIKE '%коз%' OR LOWER(species) LIKE '%собак%' OR LOWER(species) LIKE '%кош%')").fetchone()[0]
    raw_dict = cx.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND TRIM(COALESCE(pathogenesis_chain,'')) LIKE '{%'").fetchone()[0]
    bad_hdr = cx.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND (exact_quote LIKE 'СОГЛАСОВАНО%' OR exact_quote LIKE '%Заместитель Руководителя%')").fetchone()[0]
    dup_cards = cx.execute("SELECT COUNT(*) - COUNT(DISTINCT LOWER(TRIM(fact_summary))) FROM cards WHERE status != 'deprecated'").fetchone()[0]

    orphan_m = cx.execute("SELECT COUNT(*) FROM metrics WHERE status != 'deprecated' AND (mf_id='CACHE-LLM' OR mf_id NOT IN (SELECT mf_id FROM cards WHERE status != 'deprecated'))").fetchone()[0]
    bad_m = cx.execute("SELECT COUNT(*) FROM metrics WHERE status != 'deprecated' AND (TRIM(COALESCE(unit,''))='' OR (min_val IS NOT NULL AND max_val IS NOT NULL AND min_val > max_val))").fetchone()[0]
    dup_m = cx.execute("SELECT COUNT(*) - COUNT(DISTINCT mf_id||'|'||analyte_canon||'|'||COALESCE(species,'')||'|'||COALESCE(condition,'')||'|'||COALESCE(min_val,'')||'|'||COALESCE(max_val,'')||'|'||COALESCE(exact_val,'')) FROM metrics WHERE status != 'deprecated'").fetchone()[0]

    bad_hyp = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='active' AND (TRIM(COALESCE(core_signs_json,'[]')) IN ('','[]') OR TRIM(COALESCE(refuting_json,'[]')) IN ('','[]') OR TRIM(COALESCE(signals_out_json,'[]')) IN ('','[]'))").fetchone()[0]
    alt_l = cx.execute("SELECT COUNT(*) FROM hypothesis_alternatives").fetchone()[0]
    alt_p = cx.execute("SELECT COUNT(DISTINCT CASE WHEN hypothesis_id<alternative_id THEN hypothesis_id||'|'||alternative_id ELSE alternative_id||'|'||hypothesis_id END) FROM hypothesis_alternatives").fetchone()[0]
    asym_alt = abs(alt_l - alt_p * 2)

    valid_ids = {r[0] for r in cx.execute("SELECT mf_id FROM cards WHERE status != 'deprecated'").fetchall()}
    bad_href = 0
    for srefs in cx.execute("SELECT source_mf_ids_json FROM hypotheses WHERE status='active'").fetchall():
        try:
            if any(x not in valid_ids for x in json.loads(srefs[0] or "[]")): bad_href += 1
        except Exception: pass

    bio_cov = cx.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND TRIM(COALESCE(biomarkers_json,'[]')) NOT IN ('','[]')").fetchone()[0]
    mat_cov = cx.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND TRIM(COALESCE(matrix_type,'')) != ''").fetchone()[0]
    cx.close()

    checks = [
        {"name": "Синхронность индексов (cards == FTS == embeddings)", "issues": abs(tot_c - fts_c) + abs(tot_c - emb_c), "weight": 15},
        {"name": "Честные статусы (нет confirmed/partial без цитаты и Reasoner)", "issues": false_conf, "weight": 12},
        {"name": "Видовые шарды (нет явных видов в general)", "issues": wrong_gen, "weight": 8},
        {"name": "Чистота текста (нет dict в механизме и шапок в цитатах)", "issues": raw_dict + bad_hdr, "weight": 8},
        {"name": "Отсутствие дублей карточек (fact_summary)", "issues": dup_cards, "weight": 8},
        {"name": "Привязка метрик к активным карточкам (0 висячих)", "issues": orphan_m, "weight": 12},
        {"name": "Валидность границ и единиц измерения метрик", "issues": bad_m + dup_m, "weight": 8},
        {"name": "Полнота и чистота ссылок активных гипотез", "issues": bad_hyp + bad_href, "weight": 12},
        {"name": "Симметричность матрицы альтернативных пар", "issues": asym_alt, "weight": 7},
        {"name": "Покрытие прикладных полей (биомаркеры и биосреда >= 55%)", "issues": 0 if (bio_cov / max(1, act_c) >= 0.55 and mat_cov / max(1, act_c) >= 0.55) else 1, "weight": 10},
    ]

    score = 0.0
    for ch in checks:
        if ch["issues"] == 0:
            score += ch["weight"]
        else:
            score += max(0.0, ch["weight"] * max(0.0, 1.0 - min(1.0, ch["issues"] / 50.0)))

    rep = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "health_score": round(score, 1),
        "active_cards": act_c,
        "total_issues": sum(c["issues"] for c in checks),
        "checks": checks,
    }
    if save_report:
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    return rep



def auto_heal_kb() -> int:
    """Автоматически устраняет мелкие детерминированные дефекты, выявленные валидатором (0 токенов API)."""
    cx = sqlite3.connect(DB_PATH, timeout=15)
    healed = 0
    healed += cx.execute("UPDATE metrics SET status='deprecated' WHERE status != 'deprecated' AND (TRIM(COALESCE(unit,''))='' OR (min_val IS NOT NULL AND max_val IS NOT NULL AND min_val > max_val))").rowcount
    # Дедупликация точных дублей в metrics, если появились
    seen = set()
    for rid, mf_id, ac, sp, cond, mn, mx, ex in cx.execute("SELECT id, mf_id, analyte_canon, species, condition, min_val, max_val, exact_val FROM metrics WHERE status != 'deprecated' ORDER BY id ASC").fetchall():
        k = (mf_id, str(ac).lower(), str(sp).lower(), str(cond).lower(), mn, mx, ex)
        if k in seen:
            cx.execute("UPDATE metrics SET status='deprecated' WHERE id=?", (rid,))
            healed += 1
        else:
            seen.add(k)
    cx.commit(); cx.close()
    return healed

if __name__ == "__main__":
    print(json.dumps(run_kb_validation(True), ensure_ascii=False, indent=2))
