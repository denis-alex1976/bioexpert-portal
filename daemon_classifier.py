import json, sqlite3, time
from datetime import datetime
from pathlib import Path
from kb_engine.autopilot_core import update_proc_state

PROC_ID = "daemon_classifier"
BM_MAP = {"BHB":("бгб","bhb"),"NEFA":("нэжк","nefa"),"AST":("аст","ast"),"ALT":("алт","alt"),"GGT":("ггт","ggt"),"GLU":("глюкоз","glucose"),"TP":("общ белок","total protein"),"ALB":("альбумин","albumin"),"UREA":("мочевин","urea"),"CA":("кальц","calcium"),"P":("фосфор","phosphor"),"MG":("магн","magnes"),"WBC":("лейкоцит","wbc","лейкопен"),"HGB":("гемоглобин","hgb"),"RBC":("эритроцит","rbc"),"HCT":("гематокрит","hematocrit")}

def run_classification() -> dict:
    t0 = time.time()
    nos_cat = json.loads(Path("knowledge_core/taxonomy_enums.json").read_text(encoding="utf-8"))["nosology_catalog"]
    cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=60.0); cx.execute("PRAGMA busy_timeout=60000;")
    m_idx = {}
    for mid, ac in cx.execute("SELECT id, UPPER(TRIM(COALESCE(analyte_canon,''))) FROM metrics WHERE analyte_canon != ''").fetchall(): m_idx.setdefault(ac, []).append(mid)
    rows = cx.execute("SELECT mf_id, record_type, diagnostic_method, fact_summary, exact_quote, pathogenesis_chain, domains_json, species_shard FROM cards").fetchall()
    tot = len(rows)
    upd, ev_nos, ev_bm = [], {}, {}
    for mf_id, rtype, dm, fact, quote, patho, doms, sp in rows:
        blob = f"{fact or ''} {quote or ''} {patho or ''} {doms or ''}".lower()
        rt, d_m = str(rtype or ""), str(dm or "")
        nos = next((c for c, kws in nos_cat.items() if any(k in blob for k in kws)), None)
        orgs = [o for o, kws in [("HEPATOBILIARY",("печен","гепат","билирубин","аст","ггт")),("RESPIRATORY",("легк","плевр","бронх","пневмон")),("GASTROINTESTINAL",("рубец","сычуг","кишечн","жкт","диаре","ацидоз")),("REPRODUCTIVE_UDDER",("матк","вымя","мастит","эндометрит")),("HEMATOPOIETIC_IMMUNE",("кров","лейкоцит","эритроцит","иммун","антител")),("MUSCULOSKELETAL",("копыт","сустав","хромот","мышц"))] if any(k in blob for k in kws)]
        if rt == "vaccine_protocol": org, crole = "HEMATOPOIETIC_IMMUNE", "THERAPY_PREVENTION"
        elif rt == "drug_dosage_pk":
            org = "MULTI_ORGAN" if len(orgs) >= 2 else (orgs[0] if orgs else "SYSTEMIC_METABOLIC")
            crole = "WITHDRAWAL_NUTRITION" if any(w in blob for w in ("каренц","выведен","остаточн","молоко","мясо")) else "THERAPY_PREVENTION"
        else:
            org = "MULTI_ORGAN" if len(orgs) >= 2 else (orgs[0] if orgs else ("SYSTEMIC_METABOLIC" if nos in ("KETOSIS_SUBCLINICAL","HYPOCALCEMIA","HYPOMAGNESEMIA") else None))
            crole = "MONITORING" if any(w in blob for w in ("динамик","мониторинг")) else ("PROGNOSIS" if any(w in blob for w in ("прогноз","исход","выбраковк")) else ("DIAG_SCREENING" if d_m in ("BIOCHEM","CBC_OAK") else ("DIAG_CONFIRM" if d_m in ("PCR","ELISA_IFA","MICROBIOLOGY") else ("PATHOGENESIS_LESION" if (d_m=="NECROPSY" or len(str(patho or "").strip())>=20) else ("WITHDRAWAL_NUTRITION" if rt=="nutrition_norm" else "DIFF_DIAGNOSIS")))))
        cstage = "STAGE_6_INTERVENTION_ECON" if (rt in ("drug_dosage_pk","vaccine_protocol") or d_m in ("PBPK_PK","VACCINATION","NUTRITION")) else ("STAGE_5_TERMINAL_LESION" if (rt=="necropsy_lesion" or d_m=="NECROPSY") else ("STAGE_2_COMPENSATION" if (d_m in ("BIOCHEM","CBC_OAK") and any(w in blob for w in ("субклинич","ранн","референс","норма"))) else ("STAGE_3_DECOMPENSATION" if d_m in ("PCR","ELISA_IFA","MICROBIOLOGY") else ("STAGE_1_PREDISPOSING" if any(w in blob for w in ("предпосыл","дефицит","рацион","скученн","стресс")) else ("STAGE_4_CLINICAL" if rt=="clinical_fact" else None)))))
        bms = [{"code": bc, "metric_ids": m_idx.get(bc, [])[:5]} for bc, kws in BM_MAP.items() if any(k in blob for k in kws)]
        dtier = "TIER_1_MUST_HAVE" if d_m in ("BIOCHEM","CBC_OAK","NECROPSY") else ("TIER_3_DEEP_AUDIT" if d_m=="NUTRITION" else "TIER_2_DIFFERENTIAL")
        if nos:
            ev_nos.setdefault((nos, crole), []).append(mf_id)
            for b in bms: ev_bm.setdefault((b["code"], nos), []).append(mf_id)
        upd.append((cstage, nos, org, crole, json.dumps(bms, ensure_ascii=False), dtier, mf_id))
    cx.executemany("UPDATE cards SET causal_stage=?, nosology_canon=?, organ_system=?, clinical_role=?, linked_biomarkers_json=?, diagnostic_value_tier=? WHERE mf_id=?", upd)
    cx.execute("UPDATE metrics SET diagnostic_method=(SELECT c.diagnostic_method FROM cards c WHERE c.mf_id=metrics.mf_id), nosology_canon=(SELECT c.nosology_canon FROM cards c WHERE c.mf_id=metrics.mf_id), clinical_significance=CASE WHEN min_val IS NOT NULL AND max_val IS NOT NULL THEN 'NORMAL' WHEN min_val IS NOT NULL OR max_val IS NOT NULL THEN 'GREY_ZONE' ELSE 'HIGH_ALERT' END")
    now_s, l_cnt = datetime.now().isoformat(timespec="seconds"), 0
    for (nos, crole), ids in ev_nos.items():
        if len(ids) < 2: continue
        lt = "CONFIRMED_BY" if crole=="DIAG_CONFIRM" else ("BIOMARKER_OF" if crole=="DIAG_SCREENING" else ("BROKEN_BY" if crole in ("THERAPY_PREVENTION","WITHDRAWAL_NUTRITION") else "TRIGGERS"))
        l_cnt += 1; cx.execute("INSERT OR REPLACE INTO causal_links VALUES (?,?,?,?,?,?,?,?,?,?)", (f"CL_AUTO_{l_cnt:03d}", nos, f"{nos}_{crole}", lt, "general", "0..+14", "tier_1", json.dumps(ids[:8]), 0.88, now_s))
    for (bc, nos), ids in ev_bm.items():
        if len(ids) < 2: continue
        l_cnt += 1; cx.execute("INSERT OR REPLACE INTO causal_links VALUES (?,?,?,?,?,?,?,?,?,?)", (f"CL_AUTO_{l_cnt:03d}", f"BIOMARKER_{bc}", nos, "BIOMARKER_OF", "general", "-7..+7", "tier_1", json.dumps(ids[:8]), 0.90, now_s))
    for (nos, crole), ids in ev_nos.items():
        if crole == "WITHDRAWAL_NUTRITION":
            l_cnt += 1; cx.execute("INSERT OR REPLACE INTO causal_links VALUES (?,?,?,?,?,?,?,?,?,?)", (f"CL_AUTO_{l_cnt:03d}", nos, f"ECON_IMPACT_{nos}", "ECON_LOSS", "general", "0..+305", "tier_1", json.dumps(ids[:8]), 0.87, now_s))
        elif crole == "PATHOGENESIS_LESION":
            l_cnt += 1; cx.execute("INSERT OR REPLACE INTO causal_links VALUES (?,?,?,?,?,?,?,?,?,?)", (f"CL_AUTO_{l_cnt:03d}", nos, f"COMPLICATION_{nos}", "AGGRAVATES", "general", "+1..+21", "tier_1", json.dumps(ids[:8]), 0.86, now_s))
    cx.commit(); cx.close()
    dt = round(time.time() - t0, 2)
    update_proc_state(PROC_ID, status="completed", pid=0, task_title=f"Классификатор завершён ({tot} карт., {l_cnt+6} связей за {dt} с)", done=tot, total=tot, eta_min=0.0, est_rem_usd=0.0)
    return {"total": tot, "sec": dt, "auto_links": l_cnt + 6}
