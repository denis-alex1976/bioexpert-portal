from kb_engine.hypothesis_validator import normalize_biochem_metric_and_matrix
import json, math, sqlite3, uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import streamlit as st

DB_PATH = Path("knowledge_core/kb.sqlite")
DICT_PATH = Path("knowledge_core/clinical_dictionaries.json")
CORE_CFG = Path("bio-expert_core/config/system_config.json")

# Главный источник истины (Вариант B — 100% воспроизводимость локально и в Streamlit Cloud)
BUILTIN_V64_META = {
    "CA": {"lo": 2.10, "hi": 2.80, "unit": "ммоль/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "P": {"lo": 1.45, "hi": 2.10, "unit": "ммоль/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "MG": {"lo": 0.85, "hi": 1.25, "unit": "ммоль/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "TP": {"lo": 68.0, "hi": 82.0, "unit": "г/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "ALB": {"lo": 30.0, "hi": 42.0, "unit": "г/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "GLU": {"lo": 3.30, "hi": 4.00, "unit": "ммоль/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "UREA": {"lo": 3.30, "hi": 6.70, "unit": "ммоль/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "AST": {"lo": 45.0, "hi": 110.0, "unit": "Ед/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "GGT": {"lo": 6.0, "hi": 29.0, "unit": "Ед/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "BIL_T": {"lo": 1.0, "hi": 8.5, "unit": "мкмоль/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "BHB": {"lo": 0.20, "hi": 1.00, "unit": "ммоль/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "NEFA": {"lo": 0.10, "hi": 0.60, "unit": "ммоль/л", "matrix": "serum", "source_ref": "biochem_module_v64"},
    "NA": {"lo": 132.0, "hi": 152.0, "unit": "ммоль/л", "matrix": "serum", "source_ref": "biochem_core_v64"},
    "K": {"lo": 3.90, "hi": 5.80, "unit": "ммоль/л", "matrix": "serum", "source_ref": "biochem_core_v64"},
    "SE": {"lo": 70.0, "hi": 150.0, "unit": "мкг/л", "matrix": "serum", "source_ref": "biochem_core_v64"},
    "IGG": {"lo": 10.0, "hi": 45.0, "unit": "г/л", "matrix": "serum", "source_ref": "MF-261214-018_fpt_calf"},
}
BUILTIN_V64_REFS = {k: (v["lo"], v["hi"]) for k, v in BUILTIN_V64_META.items()}

def wilson_ci_95(k: int, n: int) -> Tuple[float, float]:
    if n <= 0: return 0.0, 0.0
    z, p = 1.96, max(0.0, min(1.0, k / n))
    denom = 1.0 + (z * z) / n
    center = p + (z * z) / (2.0 * n)
    rad = z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)
    return round(max(0.0, (center - rad) / denom) * 100.0, 1), round(min(1.0, (center + rad) / denom) * 100.0, 1)

def map_group_to_contexts(tech_grp_label: str) -> List[str]:
    gl = str(tech_grp_label or "").lower()
    if "телят" in gl: return ["calf_colostrum_period", "general"]
    if "новотел" in gl or "транзит" in gl or "раздой" in gl: return ["transition_after_calving", "general"]
    if "сухост" in gl or "нетел" in gl: return ["dry_off", "transition_before_calving", "general"]
    if "лактир" in gl or "дой" in gl: return ["lactating", "general"]
    return ["transition_after_calving", "lactating", "calf_colostrum_period", "dry_off", "transition_before_calving", "general"]

def load_verified_v64_refs(tech_grp_label: str, log_divergence: bool = False) -> Dict[str, Tuple[float, float]]:
    refs = dict(BUILTIN_V64_REFS)
    is_calf = "телят" in str(tech_grp_label or "").lower()
    refs["GGT"] = (6.0, 250.0) if is_calf else (6.0, 29.0)
    # Строгая проверка полноты по metric_aliases и различия порогов GGT
    if DICT_PATH.exists():
        aliases = json.loads(DICT_PATH.read_text(encoding="utf-8")).get("metric_aliases") or {}
        for mn, al in aliases.items():
            if al.get("reference_source") == "biochem_core":
                bc = str(al.get("biochem_code") or mn.upper())
                assert bc in refs, f"Missing v6.4 ref for {mn} ({bc})"
    assert refs["GGT"][1] == (250.0 if is_calf else 29.0), "GGT age rule mismatch"
    if log_divergence and CORE_CFG.exists() and DB_PATH.exists():
        try:
            cfg = json.loads(CORE_CFG.read_text(encoding="utf-8"))
            divs = []
            for k, v in (cfg.get("reference_ranges") or {}).items():
                ku = k.upper()
                if ku in refs and isinstance(v, dict) and "min" in v and "max" in v:
                    cv = (float(v["min"]), float(v["max"]))
                    if cv != refs[ku]: divs.append({"metric": ku, "core": cv, "v64": refs[ku]})
            if divs:
                cx = sqlite3.connect(DB_PATH, timeout=5)
                cx.execute("INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?,?,?,?)", (datetime.now().isoformat(), "refs_divergence", "v6.4", json.dumps(divs, ensure_ascii=False)))
                cx.commit(); cx.close()
        except Exception: pass
    return refs

def _resolve_metric_ref(m_name: str, al: Dict[str, Any], core_refs: Dict[str, Tuple[float, float]], cx: sqlite3.Connection) -> Tuple[Optional[float], Optional[float], str]:
    b_code = str(al.get("biochem_code") or m_name.upper())
    if (str(al.get("reference_source") or "").startswith("biochem_") or str(al.get("reference_source") or "").startswith("MF-")) and b_code in core_refs:
        return core_refs[b_code][0], core_refs[b_code][1], "v6.4_main"
    for ac in (al.get("kb_analytes") or [m_name]):
        r = cx.execute(
            "SELECT MIN(min_val), MAX(max_val) FROM metrics "
            "WHERE LOWER(analyte_canon)=LOWER(?) AND status IN ('verified','confirmed','partially_confirmed') "
            "AND species_shard IN ('cattle','general') AND COALESCE(NULLIF(matrix_type,''),'serum')='serum'",
            (ac,),
        ).fetchone()
        if r and r[0] is not None and r[1] is not None and float(r[1]) > float(r[0]):
            return float(r[0]), float(r[1]), "kb_metrics_serum"
    fb = al.get("fallback_ref")
    if isinstance(fb, list) and len(fb) == 2: return float(fb[0]), float(fb[1]), "fallback_ref"
    return None, None, "none"

def evaluate_active_hypotheses(protocol_obj: Dict[str, Any], tech_grp_label: str, engine_titles: Optional[List[str]] = None, db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    if not db_path.exists() or not DICT_PATH.exists(): return []
    dicts = json.loads(DICT_PATH.read_text(encoding="utf-8"))
    aliases_raw, mg_dict = dicts.get("metric_aliases") or {}, dicts.get("mandatory_group") or {}
    aliases = {str(k).lower(): v for k, v in aliases_raw.items()}
    allowed_ctx = set(map_group_to_contexts(tech_grp_label))
    animals = protocol_obj.get("animals") or []
    if not animals: return []
    core_refs = load_verified_v64_refs(tech_grp_label, log_divergence=True)
    cx = sqlite3.connect(db_path, timeout=10); cx.row_factory = sqlite3.Row
    try:
        hyps = cx.execute("SELECT * FROM hypotheses WHERE status='active' AND species_shard='cattle' AND COALESCE(module_code, 'biochem_cattle')='biochem_cattle' ORDER BY code ASC").fetchall()
        id_meta = {r["hypothesis_id"]: f"{json.loads(r['title_json'] or '{}').get('ru') or r['code']} (`{r['code']}`)" for r in cx.execute("SELECT hypothesis_id, code, title_json FROM hypotheses").fetchall()}
        results, eng_blob = [], " ".join(engine_titles or []).lower()
        for h in hyps:
            ctx = str(h["condition_context"] or "general")
            if ctx not in allowed_ctx: continue
            ag_low = str(h["age_group"] or "").lower()
            if "calf_colostrum_period" in allowed_ctx and ctx == "general" and not any(w in ag_low for w in ("calf", "телят", "телён", "новорожден")):
                continue
            core_s, supp_s, refut_s = json.loads(h["core_signs_json"] or "[]"), json.loads(h["supporting_json"] or "[]"), json.loads(h["refuting_json"] or "[]")
            miss_h, srcs = json.loads(h["missing_hints_json"] or "[]"), json.loads(h["source_mf_ids_json"] or "[]")
            aff_an, tst_an, p_supp_an, p_ref_an = 0, 0, 0, 0
            dev_m, tst_m, chits, cnorms, shits, rhits, mproto = set(), set(), [], [], [], [], []
            for an in animals:
                vals = an.get("values") or {}; grp_state: Dict[str, Dict[str, int]] = {}
                for cs in core_s:
                    mn = str(cs.get("metric") or ""); mg = str(cs.get("mandatory_group") or mn)
                    grp_state.setdefault(mg, {"dev": 0, "norm": 0, "miss": 0})
                    cm, _ = normalize_biochem_metric_and_matrix(mn); al = aliases.get(cm) or aliases.get(mn.lower()) or {}; bc = al.get("biochem_code") or cm.upper()
                    rlo, rhi, rsrc = _resolve_metric_ref(mn, al, core_refs, cx); rv = vals.get(bc) if bc in vals else vals.get(mn)
                    if rv is None or rlo is None or rhi is None:
                        grp_state[mg]["miss"] += 1
                        if mn not in mproto: mproto.append(mn)
                        continue
                    tst_m.add(mn); v = float(rv); ahi = round(rhi * 1.35, 2) if cs.get("context_adjust") == "physiological_in_transition" else rhi; dd = cs.get("direction")
                    if (dd == "up" and v > ahi) or (dd == "down" and v < rlo) or (dd == "any" and (v < rlo or v > ahi)):
                        grp_state[mg]["dev"] += 1; dev_m.add(mn); msg = f"{mn} (`{bc}`): **{v}** {al.get('unit','')} (норма {rlo}–{ahi} [{rsrc}])"
                        if msg not in chits: chits.append(msg)
                    elif rlo <= v <= ahi:
                        grp_state[mg]["norm"] += 1; nmsg = f"{mn} (`{bc}`) в норме ({v} {al.get('unit','')})"
                        if nmsg not in cnorms: cnorms.append(nmsg)
                # Оценка по правилам mandatory_group (at_least_one vs all_required)
                all_grps_ok, all_grps_tested, any_dev, strictly_refuted = True, True, False, False
                for mg, st_g in grp_state.items():
                    rule = (mg_dict.get(mg) or {}).get("rule", "at_least_one")
                    if st_g["dev"] > 0: any_dev = True
                    if rule == "at_least_one":
                        if st_g["dev"] > 0: continue
                        all_grps_ok = False
                        if st_g["miss"] > 0: all_grps_tested = False
                        elif st_g["norm"] > 0: strictly_refuted = True
                    else:
                        if st_g["miss"] > 0: all_grps_ok = False; all_grps_tested = False
                        elif st_g["norm"] > 0: all_grps_ok = False; strictly_refuted = True
                if all_grps_tested and len(grp_state) > 0:
                    tst_an += 1
                    if all_grps_ok: aff_an += 1
                elif any_dev: p_supp_an += 1
                elif strictly_refuted: p_ref_an += 1
                for rf in refut_s:
                    mn = str(rf.get("metric") or ""); cm, _ = normalize_biochem_metric_and_matrix(mn); al = aliases.get(cm) or aliases.get(mn.lower()) or {}; bc = al.get("biochem_code") or cm.upper()
                    rlo, rhi, _ = _resolve_metric_ref(mn, al, core_refs, cx); rv = vals.get(bc) if bc in vals else vals.get(mn)
                    if rv is not None and rlo is not None and rhi is not None and rf.get("condition") == "normal" and rlo <= float(rv) <= rhi:
                        rm = f"{mn} (`{bc}`) в норме ({rv} {al.get('unit','')}) — штраф -{rf.get('penalty', 0.2)}"
                        if rm not in rhits: rhits.append(rm)
            if aff_an > 0: st_ev = "core_matched"
            elif p_supp_an > 0: st_ev = "core_partial_support"
            elif p_ref_an > 0: st_ev = "core_partial_refuted"
            else: continue
            share = round((aff_an / max(1, tst_an)) * 100.0, 1) if (st_ev == "core_matched" and tst_an >= 5) else None
            alts_lbl = [id_meta.get(r["alternative_id"], r["alternative_id"]) for r in cx.execute("SELECT alternative_id FROM hypothesis_alternatives WHERE hypothesis_id=?", (h["hypothesis_id"],)).fetchall()]
            ev_weights, act_protos, best_grade = [], [], "C"
            g_map = {"A": 1.5, "B": 1.25, "C": 1.0, "D": 0.7}
            if srcs:
                ph = ",".join("?" for _ in srcs)
                for cr in cx.execute(f"SELECT evidence_grade, actionable_protocol FROM cards WHERE mf_id IN ({ph}) AND status != 'deprecated'", srcs).fetchall():
                    g = str(cr["evidence_grade"] or "C")
                    ev_weights.append(g_map.get(g, 1.0))
                    if g < best_grade: best_grade = g
                    ap_s = str(cr["actionable_protocol"] or "").strip()
                    if ap_s and ap_s not in act_protos and len(act_protos) < 3: act_protos.append(ap_s)
            ev_w = round(sum(ev_weights) / len(ev_weights), 2) if ev_weights else 1.0
            td = json.loads(h["title_json"] or "{}"); tru = td.get("ru") or td.get("en") or h["code"]
            results.append({"hypothesis_id": h["hypothesis_id"], "code": h["code"], "title_ru": tru, "eval_state": st_ev, "markers_dev": len(dev_m), "markers_tested": len(tst_m), "markers_total": len(core_s), "part_supp_animals": p_supp_an, "part_ref_animals": p_ref_an, "condition_context": ctx, "is_general_ctx": (ctx == "general"), "ruleset_version": h["ruleset_version"], "animals_matched": aff_an, "animals_tested": tst_an, "animals_total": len(animals), "share_pct": share, "ci_95": wilson_ci_95(aff_an, max(1, tst_an)), "core_hits": chits, "supp_hits": shits, "refut_hits": list(dict.fromkeys(cnorms + rhits)), "alternatives": alts_lbl, "missing_hints": [x for x in miss_h if not str(x.get("why") or "").startswith("[")], "missing_in_protocol": mproto, "source_mf_ids": srcs, "evidence_grade": best_grade, "evidence_weight": ev_w, "actionable_protocols": act_protos, "engine_aligned": any(tok in eng_blob for tok in tru.lower().split()[:2] if len(tok) > 4)})
        return sorted(results, key=lambda x: ({"core_matched": 0, "core_partial_support": 1, "core_partial_refuted": 2}[x["eval_state"]], -((x["share_pct"] or 0.0) * x.get("evidence_weight", 1.0))))
    finally: cx.close()

def _save_clinician_observation(user_login: str, hypothesis_id: str, code: str, action: str, reason: str, ctx_obj: Dict[str, Any]) -> None:
    if not DB_PATH.exists(): return
    cx = sqlite3.connect(DB_PATH, timeout=10)
    try:
        ni = datetime.now().isoformat()
        cx.execute("INSERT INTO clinician_feedback (feedback_id, ts, user_login, module_name, hypothesis_id, action, feedback_role, reason_text, context_json, ruleset_version) VALUES (?,?,?,?,?,?,?,?,?,?)", (f"fb_{uuid.uuid4().hex[:12]}", ni, str(user_login or "vet"), "biochemistry_cattle", hypothesis_id, action, "observation", str(reason or "").strip(), json.dumps({"eval_state": ctx_obj.get("eval_state"), "animals_matched": ctx_obj.get("animals_matched"), "animals_tested": ctx_obj.get("animals_tested")}, ensure_ascii=False), str(ctx_obj.get("ruleset_version") or "v2.0")))
        if action == "rejected":
            rc = cx.execute("SELECT COUNT(*) FROM clinician_feedback WHERE hypothesis_id=? AND action='rejected'", (hypothesis_id,)).fetchone()[0]
            if rc > 0 and rc % 3 == 0:
                cx.execute("INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?,?,?,?)", (ni, "hypothesis_feedback_alert", str(ctx_obj.get("ruleset_version") or "v2.0"), json.dumps({"hypothesis_id": hypothesis_id, "code": code, "rejected_total": rc, "alert": "Требуется ревью эксперта: >=3 отклонений"}, ensure_ascii=False)))
        cx.commit()
    finally: cx.close()

def render_doubt_matrix_panel(protocol_obj: Dict[str, Any], tech_grp_label: str, engine_titles: Optional[List[str]] = None, user_login: str = "vet_specialist") -> None:
    matches = evaluate_active_hypotheses(protocol_obj, tech_grp_label, engine_titles)
    if not matches: return
    with st.expander(f"🧠 Клинические гипотезы и «Матрица сомнения» ({len(matches)} гипотез в оценке)", expanded=True):
        st.caption("ℹ️ **Аналитическая надстройка (Вариант C):** дополняет основной расчёт порогов, показывая как подтверждающие признаки ядра, так и факторы сомнения и недостающие анализы. Выборка животных неслучайна — оценка носит ориентировочный характер.")
        for m in matches:
            hid = m["hypothesis_id"]
            c_warn = " · ⚠️ *контекст общий (`general`), не привязан к фазе*" if m["is_general_ctx"] else f" · контекст: `{m['condition_context']}`"
            st.markdown(f"#### {m['title_ru']} (`{m['code']}`){c_warn}")
            miss_note = f" (сработало по правилу `at_least_one`, но панель неполная — не сданы: `{', '.join(m['missing_in_protocol'])}`)" if m["missing_in_protocol"] else ""
            if m["eval_state"] == "core_matched":
                if m["share_pct"] is not None:
                    st.info(f"📊 **Ядро сработало (`core_matched`){miss_note}:** у **{m['animals_matched']} из {m['animals_tested']}** животных с оценённым ядром (**{m['share_pct']}%** | ориентировочный **95% ДИ Уилсона: {m['ci_95'][0]}%–{m['ci_95'][1]}%**, *выборка неслучайна*). По панели группы: отклонено **{m['markers_dev']} из {m['markers_tested']}** сданных маркеров ядра (всего в ядре: {m['markers_total']}).")
                else:
                    st.info(f"📊 **Ядро сработало (`core_matched`){miss_note}:** у **{m['animals_matched']} из {m['animals_tested']}** животных с оценённым ядром (*n={m['animals_tested']} < 5: выборка мала, процент не рассчитывается, ориентировочный 95% ДИ Уилсона: {m['ci_95'][0]}%–{m['ci_95'][1]}%*). По панели группы: отклонено **{m['markers_dev']} из {m['markers_tested']}** сданных маркеров ядра (всего в ядре: {m['markers_total']}).")
            elif m["eval_state"] == "core_partial_support":
                st.warning(f"🟡 **Частичное подтверждение ядра (`core_partial_support`):** по панели группы отклонено **{m['markers_dev']} из {m['markers_tested']}** сданных маркеров (всего в ядре: {m['markers_total']}), не сданы: `{', '.join(m['missing_in_protocol'])}`.")
            else:
                st.error(f"⚪ **Частичное опровержение ядра (`core_partial_refuted`):** сданный маркер ядра в норме (по панели группы отклонено **0 из {m['markers_tested']}** сданных; гипотеза маловероятна), не сданы: `{', '.join(m['missing_in_protocol'])}`.")
            c1, c2 = st.columns(2)
            c1.markdown("**1. Ядро признаков (отклонения):**\n" + ("\n".join(f"- {x}" for x in m["core_hits"]) or "- Отклонений по сданным маркерам ядра нет"))
            c2.markdown("**2. Что опровергает (сомнение):**\n" + ("\n".join(f"- {x}" for x in m["refut_hits"]) or "- Опровергающих показателей в норме не выявлено"))
            c3, c4 = st.columns(2)
            alt_t = ("\n- **Конкурирующая альтернатива:** " + "; ".join(m["alternatives"])) if m["alternatives"] else "\n- **Конкурирующая альтернатива:** *альтернатива не определена (не заполнена в справочнике)*"
            c3.markdown("**3. Поддержка и альтернативы:**\n" + ("\n".join(f"- {x}" for x in m["supp_hits"]) or "- Дополнительных маркеров поддержки не передано") + alt_t)
            ml = [f"- `{x.get('metric') or 'анализ'}`: {x.get('why')}" for x in m["missing_hints"]]
            if m["missing_in_protocol"]: ml.insert(0, f"- **Не сданы в протоколе:** `{', '.join(m['missing_in_protocol'])}`")
            c4.markdown("**4. Чего не хватает для дифференциации:**\n" + ("\n".join(ml) or "- —"))
            st.caption(f"📚 Источники ядра: `{', '.join(m['source_mf_ids'])}`")
            fc1, fc2, fc3 = st.columns([3.0, 1.0, 1.0])
            fbn = fc1.text_input("Наблюдение врача (не меняет веса гипотез, фиксируется в журнал как юрслед):", placeholder="Комментарий врача...", key=f"fbn_{hid}")
            if fc2.button("✅ Согласен", key=f"fba_{hid}", use_container_width=True): _save_clinician_observation(user_login, hid, m["code"], "accepted", fbn, m); st.toast("Наблюдение записано.")
            if fc3.button("❌ Отклонить", key=f"fbr_{hid}", use_container_width=True): _save_clinician_observation(user_login, hid, m["code"], "rejected", fbn, m); st.toast("Отклонение записано.")
            st.divider()
