import json, sqlite3
from pathlib import Path
from kb_engine.autopilot_core import load_all_proc_states, load_budget_cfg

DB_PATH = "knowledge_core/kb.sqlite"
SP_NAMES = {"cattle": "🐄 КРС", "swine": "🐖 Свиньи", "poultry": "🐔 Птица", "small_ruminants": "🐑 МРС", "equine": "🐎 Лошади", "pets": "🐕 Мелкие дом.", "aquaculture": "🐟 Аквакультура", "multi_species": "🧬 Межвидовые", "general": "📚 Общие / Сравн."}
RT_NAMES = {"clinical_fact": "🩺 Клиника и патогенез", "drug_dosage_pk": "💊 Дозировки и ФК (PBPK)", "nutrition_norm": "🌾 Кормление и рационы", "lab_reference": "🧪 Биохимия и референсы", "vaccine_protocol": "💉 Вакцинации и иммунитет", "necropsy_lesion": "🔬 Патологоанатомия", "assay_cutoff": "🎯 Пороги ИФА / ПЦР"}

def compute_kb_dashboard_data() -> dict:
    cx = sqlite3.connect(DB_PATH, timeout=30.0)
    c = cx.cursor()
    st_map = dict(c.execute("SELECT status, COUNT(*) FROM cards GROUP BY status").fetchall())
    act = sum(v for k, v in st_map.items() if k != "deprecated")
    conf = int(st_map.get("confirmed", 0))
    part = int(st_map.get("partially_confirmed", 0))
    unv = int(st_map.get("unverified", 0))
    cfl = int(st_map.get("conflict", 0))
    dep = int(st_map.get("deprecated", 0))
    t1 = c.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND source_tier='tier_1'").fetchone()[0]
    q_ok = c.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND LENGTH(TRIM(COALESCE(exact_quote,''))) >= 15").fetchone()[0]
    q_rem = c.execute("SELECT COUNT(*) FROM cards WHERE status != 'deprecated' AND COALESCE(quote_backfill_tried,0)=0 AND LENGTH(TRIM(COALESCE(exact_quote,''))) < 15").fetchone()[0]
    arb_rem = c.execute("SELECT COUNT(*) FROM cards WHERE status IN ('conflict','unverified','partially_confirmed') AND COALESCE(quality_notes,'') NOT LIKE 'reasoner_keep_final:%' AND (status != 'partially_confirmed' OR LENGTH(TRIM(COALESCE(exact_quote,''))) >= 15)").fetchone()[0]
    m_kinds = dict(c.execute("SELECT COALESCE(metric_kind,'other'), COUNT(*) FROM metrics WHERE status != 'deprecated' GROUP BY metric_kind").fetchall())
    hyps = dict(c.execute("SELECT status, COUNT(*) FROM hypotheses GROUP BY status").fetchall())
    alts = c.execute("SELECT COUNT(*) FROM hypothesis_alternatives").fetchone()[0]
    insts = c.execute("SELECT COUNT(*) FROM product_instructions").fetchone()[0]
    sp_raw = c.execute("SELECT COALESCE(species_shard,'general'), status, LENGTH(TRIM(COALESCE(exact_quote,'')))>=15, COUNT(*) FROM cards WHERE status != 'deprecated' GROUP BY species_shard, status, LENGTH(TRIM(COALESCE(exact_quote,'')))>=15").fetchall()
    rt_raw = c.execute("SELECT COALESCE(record_type,'clinical_fact'), status, LENGTH(TRIM(COALESCE(exact_quote,'')))>=15, COUNT(*) FROM cards WHERE status != 'deprecated' GROUP BY record_type, status, LENGTH(TRIM(COALESCE(exact_quote,'')))>=15").fetchall()
    sp_m = dict(c.execute("SELECT COALESCE(species_shard,'general'), COUNT(*) FROM metrics WHERE status != 'deprecated' GROUP BY species_shard").fetchall())
    cx.close()
    sp_agg, rt_agg = {}, {}
    for sh, st, hq, n in sp_raw:
        d = sp_agg.setdefault(sh, {"Вид": SP_NAMES.get(sh, sh), "Всего": 0, "Confirmed": 0, "С цитатой": 0, "Метрик": int(sp_m.get(sh, 0))})
        d["Всего"] += n; d["Confirmed"] += n if st == "confirmed" else 0; d["С цитатой"] += n if hq else 0
    for rt, st, hq, n in rt_raw:
        d = rt_agg.setdefault(rt, {"Направление": RT_NAMES.get(rt, rt), "Всего": 0, "Confirmed": 0, "С цитатой": 0})
        d["Всего"] += n; d["Confirmed"] += n if st == "confirmed" else 0; d["С цитатой"] += n if hq else 0
    _fi = lambda v: f"{int(v):,}".replace(",", " ")
    for d in sp_agg.values():
        d["_sort"] = d["Всего"]
        d["Confirmed %"] = round(100.0 * d["Confirmed"] / max(1, d["Всего"]), 2)
        d["Цитаты %"] = f"{100.0 * d['С цитатой'] / max(1, d['Всего']):.2f}%"
        for k in ("Всего", "Confirmed", "С цитатой", "Метрик"): d[k] = _fi(d[k])
    for d in rt_agg.values():
        d["_sort"] = d["Всего"]
        d["Confirmed %"] = round(100.0 * d["Confirmed"] / max(1, d["Всего"]), 2)
        d["Цитаты %"] = f"{100.0 * d['С цитатой'] / max(1, d['Всего']):.2f}%"
        for k in ("Всего", "Confirmed", "С цитатой"): d[k] = _fi(d[k])
    d_hyp = int(hyps.get("draft", 0))
    tm_p = Path("knowledge_core/table_matrix_state.json")
    tm_d = len(json.loads(tm_p.read_text(encoding="utf-8-sig")).get("done_hashes", [])) if tm_p.exists() else 0
    pdf_rem = max(0, 114 - tm_d)
    usd_d1, usd_d2, usd_d3 = round(q_rem * 0.00009, 3), round(arb_rem * 0.00025, 3), round(d_hyp * 0.0008 + pdf_rem * 0.0012, 3)
    min_d1, min_d2, min_d3 = round(q_rem * 0.005, 1), round((arb_rem / 24.0) * 0.22, 1), round(d_hyp * 0.12 + pdf_rem * 0.15, 1)
    tot_usd = round(usd_d1 + usd_d2 + usd_d3, 2)
    tot_min = round(max(min_d1, min_d2, min_d3), 1)
    bcfg = load_budget_cfg()
    cap = max(0.5, float(bcfg.get("total_daily_cap_usd", 8.5)))
    purity = round(min(100.0, 50.0 + 30.0 * (q_ok / max(1, act)) + 20.0 * (conf / max(1, act))), 2)
    return {"act": act, "conf": conf, "part": part, "unv": unv, "cfl": cfl, "dep": dep, "t1": t1, "q_ok": q_ok, "purity": purity, "q_rem": q_rem, "arb_rem": arb_rem, "d_hyp": d_hyp, "pdf_rem": pdf_rem, "usd_d1": usd_d1, "usd_d2": usd_d2, "usd_d3": usd_d3, "min_d1": min_d1, "min_d2": min_d2, "min_d3": min_d3, "tot_usd": tot_usd, "tot_byn": round(tot_usd * 3.25, 2), "tot_min": tot_min, "days_est": round(tot_usd / cap, 2), "m_kinds": m_kinds, "hyps": hyps, "alts": alts, "insts": insts, "sp_rows": sorted(sp_agg.values(), key=lambda x: -x["_sort"]), "rt_rows": sorted(rt_agg.values(), key=lambda x: -x["_sort"])}
