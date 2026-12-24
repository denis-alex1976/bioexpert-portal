import json, math, sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import streamlit as st
from kb_engine.doubt_matrix_engine import load_verified_v64_refs, wilson_ci_95

DB_PATH = Path("knowledge_core/kb.sqlite")
DICT_PATH = Path("knowledge_core/clinical_dictionaries.json")

def calc_sample_representativeness(group_size_N: int, sample_size_n: int, expected_prev_pct: float, target_conf_pct: float = 95.0) -> Dict[str, Any]:
    """
    Три строго разделённых статистических величины (Oetzel G.R., 2004; Nordlund & Cook, 2004; Cannon & Roe, 1982):
      1. detection_prob_pct: вероятность обнаружить хотя бы одно отклонение при доле p0 (гипергеометрическая с поправкой на N)
      2. wilson_ci_95: 95% ДИ Уилсона для доли в выборке (зависит от n и ожидаемой доли p0, не зависит от N)
      3. recommended_min_n: минимальный объём выборки n_rec для достижения target_conf_pct при заданных N и p0
    """
    N = max(1, int(group_size_N))
    n = max(1, min(N, int(sample_size_n)))
    p0 = max(0.01, min(0.99, float(expected_prev_pct) / 100.0))
    t_conf = max(0.50, min(0.999, float(target_conf_pct) / 100.0))

    def _prob_detect(k_n: int) -> float:
        K = max(1, min(N, int(round(N * p0))))
        if k_n > N - K:
            return 1.0
        p_zero = 1.0
        for i in range(k_n):
            p_zero *= (N - K - i) / max(1, (N - i))
        return max(0.0, min(1.0, 1.0 - p_zero))

    det_prob = round(_prob_detect(n) * 100.0, 1)
    k_exp = int(round(n * p0))
    ci_lo, ci_hi = wilson_ci_95(k_exp, n)
    n_rec = N
    for cand_n in range(1, N + 1):
        if _prob_detect(cand_n) >= t_conf:
            n_rec = cand_n
            break
    p_hat = k_exp / max(1, n)
    fpc = math.sqrt((N - n) / max(1, N - 1)) if N > 1 else 1.0
    g_lo = round(max(0.0, p_hat - (p_hat - ci_lo / 100.0) * fpc) * 100.0, 1)
    g_hi = round(min(1.0, p_hat + (ci_hi / 100.0 - p_hat) * fpc) * 100.0, 1)
    return {"N": N, "n": n, "k_exp": k_exp, "p0_pct": round(p0 * 100.0, 1), "detection_prob_pct": det_prob, "wilson_ci_95": (ci_lo, ci_hi), "group_ci_95_fpc": (g_lo, g_hi), "recommended_min_n": n_rec, "empirical_oetzel_n": 12, "target_conf_pct": round(t_conf * 100.0, 1)}

def evaluate_exclusion_rules_on_protocol(
    protocol_obj: Dict[str, Any],
    tech_grp_label: str,
    stage_abbr: str,
    min_confidence: float = 0.80,
) -> List[Dict[str, Any]]:
    """
    Проверяет exclusion_rules на загруженном протоколе.
    Строгое правило: показатель считается 'сданным' только если есть число + каноническая единица (unit_ok=True) + confidence >= 0.80.
    Границы нормы берутся из единого источника v6.4 (load_verified_v64_refs), без дублирования!
    """
    if not DICT_PATH.exists(): return []
    dicts = json.loads(DICT_PATH.read_text(encoding="utf-8"))
    rules = dicts.get("exclusion_rules") or []
    refs = load_verified_v64_refs(tech_grp_label, log_divergence=False)
    animals = protocol_obj.get("animals") or []
    if not animals: return []

    out: List[Dict[str, Any]] = []
    for rl in rules:
        if stage_abbr and stage_abbr not in (rl.get("stage_abbrs") or []):
            continue
        req_codes = rl.get("required_normal_metrics") or []
        missing_or_doubtful: List[str] = []
        abnormal_found: List[str] = []
        valid_checked: List[str] = []

        for code in req_codes:
            if code not in refs:
                missing_or_doubtful.append(f"{code} (нет порога в v6.4)")
                continue
            r_lo, r_hi = refs[code]
            vals_valid = []
            for an in animals:
                vals = an.get("values") or {}
                meta_u = (an.get("meta") or {}).get(code) or {}
                unit_ok = bool(meta_u.get("unit_ok", True))
                conf = float(meta_u.get("effective_confidence") if meta_u.get("effective_confidence") is not None else meta_u.get("confidence", 1.0))
                raw_v = vals.get(code)
                if raw_v is not None and unit_ok and conf >= min_confidence:
                    vals_valid.append(float(raw_v))
                elif raw_v is not None and (not unit_ok or conf < min_confidence):
                    tag = f"{code} ({'неканоническая единица' if not unit_ok else f'низкая уверенность {conf:.2f} < {min_confidence}'})"
                    if tag not in missing_or_doubtful:
                        missing_or_doubtful.append(tag)
            if not vals_valid:
                tag_m = f"{code} (не сдан)"
                if not any(x.startswith(code) for x in missing_or_doubtful):
                    missing_or_doubtful.append(tag_m)
                continue
            valid_checked.append(code)
            mean_v = round(sum(vals_valid) / len(vals_valid), 2)
            if mean_v < r_lo or mean_v > r_hi:
                abnormal_found.append(f"{code} = {mean_v} (норма {r_lo}–{r_hi})")

        if missing_or_doubtful:
            status = "insufficient_data"
        elif abnormal_found:
            status = "feed_factor_present"
        else:
            status = "feed_factor_excluded"
        out.append({"rule_id": rl["rule_id"], "title": rl["title"], "status": status, "missing_or_doubtful": missing_or_doubtful, "abnormal_found": abnormal_found, "conclusion_ru": rl["conclusion_ru"], "recommended_tests": rl.get("recommended_tests") or []})
    return out

def build_structured_lab_task(stage_obj: Dict[str, Any], selected_problems: List[str], prob_dict: Dict[str, Any], manual_extra_codes: List[str], analyte_names: Dict[str, str]) -> Dict[str, Any]:
    """Разделяет показатели задания на: 1) Основные (primary), 2) Дополнительные ранние предикторы (early_transition / supporting), 3) Добавленные вручную."""
    dicts = json.loads(DICT_PATH.read_text(encoding="utf-8")) if DICT_PATH.exists() else {}
    early_rules = dicts.get("early_transition_rules") or {}
    aliases = dicts.get("metric_aliases") or {}
    code_to_bcode = {k: str(v.get("biochem_code") or k.upper()) for k, v in aliases.items()}

    primary_codes: List[str] = []
    why_blocks: List[str] = []
    for pt in selected_problems:
        pinfo = prob_dict.get(pt) or {}
        for ac in (pinfo.get("analytes") or []):
            if ac not in primary_codes: primary_codes.append(ac)
        why_blocks.append(f"**{pt}**\n{pinfo.get('why', '')}")

    early_items: List[Dict[str, str]] = []
    seen_early = set(primary_codes)
    for pc in primary_codes:
        for er in (early_rules.get(pc) or []):
            ec = er["code"]
            if ec not in seen_early:
                seen_early.add(ec)
                early_items.append({"code": ec, "name": analyte_names.get(ec, ec), "why": f"Ранний предиктор / переход (к {pc}): {er['why']}"})

    # Подтягиваем supporting_json и отдельно missing_hints_json из active гипотез выбранного контекста
    ctx = str(stage_obj.get("condition_context") or "general")
    miss_refs: List[str] = []
    if DB_PATH.exists():
        cx = sqlite3.connect(DB_PATH, timeout=10)
        try:
            for (sj, mj, tj) in cx.execute("SELECT supporting_json, missing_hints_json, title_json FROM hypotheses WHERE status='active' AND species_shard='cattle' AND condition_context IN (?, 'general')", (ctx,)).fetchall():
                tru = json.loads(tj or "{}").get("ru") or ""
                for sp in json.loads(sj or "[]"):
                    bc = code_to_bcode.get(str(sp.get("metric") or ""), str(sp.get("metric") or "").upper())
                    if bc and bc not in seen_early:
                        seen_early.add(bc)
                        early_items.append({"code": bc, "name": analyte_names.get(bc, bc), "why": f"Дополнительный маркер гипотезы «{tru}»"})
                for mh in json.loads(mj or "[]"):
                    why_m = str(mh.get("why") or "")
                    if why_m and not why_m.startswith("["):
                        m_lbl = f"`{mh.get('metric')}`: {why_m} *(гипотеза: {tru})*"
                        if m_lbl not in miss_refs: miss_refs.append(m_lbl)
        finally: cx.close()

    manual_items = [{"code": mc, "name": analyte_names.get(mc, mc), "why": "Добавлено врачом вручную"} for mc in manual_extra_codes if mc not in seen_early]
    return {"primary": [{"code": c, "name": analyte_names.get(c, c)} for c in primary_codes], "early": early_items, "manual": manual_items, "why_blocks": why_blocks, "missing_hints_ref": miss_refs}

def _student_t_95(df: int) -> float:
    _t = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228, 12: 2.179, 15: 2.131, 20: 2.086, 25: 2.060, 30: 2.042}
    for k in sorted(_t.keys()):
        if df <= k: return _t[k]
    return 1.96

def _calc_student_sample(n_total: int, n_sample: int) -> Dict[str, Any]:
    import math
    N = max(2, int(n_total)); cv, delta, n_rec = 0.18, 0.10, 12
    for cand in range(2, N + 1):
        t = _student_t_95(cand - 1)
        if cand >= math.ceil((N * (t ** 2) * (cv ** 2)) / ((delta ** 2) * (N - 1) + (t ** 2) * (cv ** 2))):
            n_rec = cand; break
    n_rec = min(N, max(2, n_rec)); n_cur = max(1, min(N, int(n_sample)))
    if n_cur == 1:
        return {"n_rec": n_rec, "n_cur": 1, "conf_pct": round(min(25.0, 100.0 / N + 8.0), 1), "ci_half_pct": 100.0}
    se_rel = (cv / math.sqrt(n_cur)) * math.sqrt(max(0.0, (N - n_cur) / max(1, N - 1)))
    ci_half = round(_student_t_95(n_cur - 1) * se_rel * 100.0, 1)
    conf_p = round(min(99.9, math.erf((delta / max(1e-6, se_rel)) / math.sqrt(2.0)) * 100.0), 1)
    return {"n_rec": n_rec, "n_cur": n_cur, "conf_pct": conf_p, "ci_half_pct": ci_half}

def render_sample_size_calculator(stage_obj: Optional[Dict[str, Any]] = None) -> None:
    with st.expander("📐 Регламент отбора проб крови и расчёт достоверности (критерий Стьюдента)", expanded=False):
        st.markdown("**Назначение:** оценка метаболического статуса каждого животного и всей группы.")
        st.markdown("**Правила:** кровь берут утром до кормления внутри одной технологической группы.")
        if stage_obj and stage_obj.get("sampling_regimen"): st.info(f"🩸 **{stage_obj['title']}:** {stage_obj['sampling_regimen']}")
        c1, c2 = st.columns(2)
        n_grp = c1.number_input("Поголовье в группе (гол.):", min_value=2, max_value=5000, value=100, step=5, key="btb_ngrp")
        auto_rec = _calc_student_sample(int(n_grp), 1)["n_rec"]
        if st.session_state.get("_btb_last_n") != int(n_grp): st.session_state["_btb_last_n"], st.session_state["btb_nsmp"] = int(n_grp), int(auto_rec)
        n_smp = c2.number_input("Планируемое / факт. число проб (гол.):", min_value=1, max_value=int(n_grp), value=int(st.session_state.get("btb_nsmp", auto_rec)), step=1, key="btb_nsmp")
        res = _calc_student_sample(int(n_grp), int(n_smp))
        st.success(f"✅ Рекомендован отбор проб: **{res['n_rec']} гол.** (достоверность **95%** для экстраполяции на группу **{int(n_grp)} гол.**).")
        m1, m2 = st.columns(2)
        m1.metric("Достоверность переноса на группу", f"{res['conf_pct']}%")
        m2.metric("Доверительный интервал (ДИ 95%)", f"±{res['ci_half_pct']}% от среднего")
        if res["n_cur"] == 1: st.warning("⚠️ 1 проба характеризует только одну особь и не переносится на группу.")
        st.caption("Достоверность по t-критерию Стьюдента (стандарт ≥95%). ДИ 95% — коридор истинного среднего всей группы.")

def render_exclusion_rules_panel(protocol_obj: Dict[str, Any], tech_grp_label: str, stage_abbr: str) -> None:
    res_list = evaluate_exclusion_rules_on_protocol(protocol_obj, tech_grp_label, stage_abbr)
    if not res_list: return
    with st.expander(f"🛡️ Проверка правила исключения кормового фактора ({len(res_list)} правил для `[{stage_abbr}]`)", expanded=True):
        for r in res_list:
            st.markdown(f"**{r['title']}**")
            if r["status"] == "feed_factor_excluded":
                st.success(f"✅ **Кормовой фактор исключён:** {r['conclusion_ru']}")
                tests_md = "\n".join(f"- **{t['pathogen']}** — метод: `{t['method']}`" for t in r["recommended_tests"])
                st.markdown("**Рекомендуемая дифференциальная инфекционно-инвазионная панель:**\n" + tests_md)
            elif r["status"] == "feed_factor_present":
                st.warning(f"⚠️ **Выявлены метаболические отклонения:** {', '.join(r['abnormal_found'])}. Алиментарно-метаболический фактор подтверждён и требует коррекции рациона.")
            else:
                st.info(f"ℹ️ **Недостаточно данных для исключения кормового фактора:** не сданы или требуют проверки: `{', '.join(r['missing_or_doubtful'])}`.")
