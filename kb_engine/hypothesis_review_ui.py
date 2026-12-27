import json, sqlite3
from pathlib import Path
from datetime import datetime
from typing import Any, List
import streamlit as st
from kb_engine.hypothesis_validator import DICT_PATH, DB_PATH, load_clinical_dictionaries, validate_hypothesis_payload

def _jloads(val: Any, default: Any):
    if isinstance(val, (list, dict)): return val
    if isinstance(val, str) and val.strip():
        try: return json.loads(val)
        except Exception: return default
    return default

def _inc_semver(ver: str) -> str:
    p = [int(x) for x in str(ver or "1.0.1").split(".") if x.isdigit()]
    while len(p) < 3: p.append(0)
    p[-1] += 1
    return ".".join(str(x) for x in p)


def _render_kb_quarantine_deepseek_box() -> None:
    import glob
    from pilot_kb_lab import load_deepseek_api_key, verify_all_yellow_cards_batch, rebuild_kb_metrics_sqlite_index
    q_cards = []
    for jf in sorted(glob.glob("knowledge_core/kb_*.jsonl")):
        for ln in open(jf, encoding="utf-8"):
            if ln.strip() and '"quarantine_review"' in ln:
                c = json.loads(ln)
                if c.get("status") == "quarantine_review": q_cards.append((jf, c))
    if not q_cards: return
    with st.expander(f"🛡️ Карантин ядра знаний: {len(q_cards)} карт. (авто-разбор DeepSeek)", expanded=True):
        st.caption("Карточки изолированы аудитом качества (пустая единица, неполная цепь или несовпадение цифр). Нажмите для авто-проверки и возврата в боевой слой:")
        if st.button("🤖 Проверить и исправить порцию (25 карт.) через DeepSeek", key="btn_ds_quarantine_fix"):
            ak = load_deepseek_api_key()
            batch = [c for _, c in q_cards[:25]]
            fixed = {x["mf_id"]: x for x in verify_all_yellow_cards_batch(batch, ak, max_workers=3) if x.get("mf_id")}
            for jf in sorted({j for j, _ in q_cards[:25]}):
                p = Path(jf); out = []
                for ln in p.read_text(encoding="utf-8").splitlines():
                    if not ln.strip(): continue
                    rec = json.loads(ln)
                    if rec.get("mf_id") in fixed:
                        rec = fixed[rec["mf_id"]]; rec["status"] = "confirmed"
                    out.append(json.dumps(rec, ensure_ascii=False))
                p.write_text("\n".join(out) + "\n", encoding="utf-8")
            rebuild_kb_metrics_sqlite_index(); st.rerun()

def render_batch_outcomes_panel(cx: sqlite3.Connection) -> None:
    _render_kb_quarantine_deepseek_box()
    rej_rows = cx.execute("SELECT id, ts, details_json FROM audit_log WHERE operation='hypothesis_draft_rejected' ORDER BY id DESC LIMIT 50").fetchall()
    act_cnt = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='active'").fetchone()[0]
    draft_cnt = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft'").fetchone()[0]
    nd_cnt = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='needs_dictionary_update'").fetchone()[0]
    if rej_rows:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("✅ Активно в Матрице", act_cnt)
        c2.metric("📝 Ожидают ревью (draft)", draft_cnt)
        c3.metric("🧬 Ждут словаря", nd_cnt)
        c4.metric("🚫 Отклонено (актуальные)", len(rej_rows))
        if True:
            rc1, rc2 = st.columns([3.0, 1.2], vertical_alignment="center")
            rc1.markdown("**Актуальные причины отклонения валидатором (`rejected`):**")
            if rc2.button("🧹 В архив (очистить витрину)", key="btn_arch_rej_hyps", use_container_width=True):
                cx.execute("UPDATE audit_log SET operation='hypothesis_draft_rejected_archived' WHERE operation='hypothesis_draft_rejected'")
                cx.commit()
                st.rerun()
            for _rid, ts_r, det_j in rej_rows[:15]:
                d = json.loads(det_j or "{}")
                st.markdown(f"- `{d.get('code') or 'no_code'}` ({str(ts_r)[:16]}, карточки `{', '.join(d.get('source_mf_ids') or [])}`): {'; '.join(d.get('reasons') or [])}")


def render_pending_metrics_queue(cx: sqlite3.Connection) -> None:
    from kb_engine.hypothesis_validator import approve_pending_metrics_and_revalidate
    pm_rows = cx.execute("SELECT canon_metric, occurrences, sample_mf_ids_json, biochem_code, unit, mandatory_group FROM pending_metrics WHERE status='pending' ORDER BY occurrences DESC, canon_metric ASC").fetchall()
    oos_rows = cx.execute("SELECT canon_metric, detected_matrix, occurrences, target_future_module FROM out_of_scope_metrics ORDER BY occurrences DESC").fetchall()
    nd_cnt = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='needs_dictionary_update'").fetchone()[0]
    oos_hyps = cx.execute("SELECT code, title_json, condition_context, core_signs_json, source_mf_ids_json FROM hypotheses WHERE status='out_of_scope' ORDER BY rowid DESC").fetchall()
    with st.expander(f"🧬 Очередь новых показателей: ждут одобрения={len(pm_rows)} · отложено для будущих модулей={len(oos_rows)}", expanded=bool(pm_rows)):
        if pm_rows:
            st.caption("Выберите решение по каждому показателю: добавить в биохимию крови, отложить как специализированный показатель (гормоны, редкие витамины, факторы роста — не в рутинном профиле) или отклонить в out_of_scope.")
            grps = ["energy_markers", "hepatic_markers", "mineral_markers", "trace_elements", "immunity_markers", "protein_markers"]
            decisions = []
            for cm, occ, mf_j, bc, un, mg_cur in pm_rows:
                c1, c2, c3, c4 = st.columns([2.1, 1.2, 1.5, 2.2])
                c1.markdown(f"**`{cm}`** ({occ}x) · `{', '.join(json.loads(mf_j or '[]')[:2])}`")
                b_in = c2.text_input("Код", value=bc or cm.upper(), key=f"pm_bc_{cm}", label_visibility="collapsed")
                g_in = c3.selectbox("Группа", grps, index=grps.index(mg_cur) if mg_cur in grps else 2, key=f"pm_gr_{cm}", label_visibility="collapsed")
                act_in = c4.selectbox("Решение", ["Пропустить", "✅ В биохимию крови", "🧪 Специализированный показатель (не в рутинном профиле)", "🚫 Не биохимия (out_of_scope)"], key=f"pm_act_{cm}", label_visibility="collapsed")
                if act_in != "Пропустить":
                    act_code = "rare_hormone" if "гормон" in act_in else ("reject_out_of_scope" if "out_of_scope" in act_in else "approve")
                    decisions.append({"canon_metric": cm, "biochem_code": b_in, "unit": un or "ммоль/л", "mandatory_group": g_in, "action": act_code})
            if st.button("⚡ Применить решения и перепроверить гипотезы (0 токенов)", key="btn_apply_pm") and decisions:
                res = approve_pending_metrics_and_revalidate(decisions)
                st.success(f"Утверждено метрик: {res['approved_metrics']} · Переведено в draft: {res['promoted_to_draft']}")
                st.rerun()
        if oos_rows:
            st.markdown("**Отложено для будущих модулей (`out_of_scope_metrics`):**")
            _OOS_RU = {"rumen_ph": "pH рубцового содержимого", "rumen_ammonia": "Аммиак рубца", "rumen_distension": "Вздутие / растяжение рубца", "rumen_tone": "Моторика / тонус стенки рубца", "colostrum_igg": "Иммуноглобулины G (IgG) молозива", "colostrum_immunoglobulins": "Общие иммуноглобулины молозива", "vitamin_a_milk": "Витамин A в молоке", "beta_carotene_milk": "Бета-каротин в молоке", "milk_urea_nitrogen": "Мочевина молока (MUN)", "urine_ph": "pH мочи"}
            _MOD_RU = {"rations_cattle": "🌾 Рационы КРС", "colostrum_krs": "🥛 Молозиво", "lactation_milk": "🍼 Молоко и маститы", "necropsy_cattle": "🔬 Патанатомия", "biochem_cattle": "🧪 Биохимия КРС"}
            st.dataframe([{"Показатель (RU)": _OOS_RU.get(r[0], r[0]), "Системный код": r[0], "Матрица": r[1], "Встречаемость": r[2], "Целевой модуль": _MOD_RU.get(r[3], r[3])} for r in oos_rows], use_container_width=True, hide_index=True)
        if oos_hyps:
            st.markdown(f"**Отложенные гипотезы со статусом `out_of_scope` ({len(oos_hyps)} шт., ждут запуска модулей):**")
            st.dataframe([{"Код": r[0], "Название": _jloads(r[1], {}).get("ru", ""), "Контекст": r[2], "Маркеры": ", ".join(x.get("metric","") for x in _jloads(r[3], [])), "Карточки": ", ".join(_jloads(r[4], []))} for r in oos_hyps], use_container_width=True, hide_index=True)


def render_stage_alias_drafts_panel(cx: sqlite3.Connection) -> None:
    from kb_engine.lifecycle_stages import load_cattle_stages, review_stage_alias_drafts_batch
    cx.execute("CREATE TABLE IF NOT EXISTS stage_alias_drafts (raw_label TEXT PRIMARY KEY, suggested_stage_id TEXT, suggested_abbr TEXT, occurrences INTEGER NOT NULL DEFAULT 1, sample_user TEXT, changed_by_user INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending', updated_at TEXT)")
    s_rows = cx.execute("SELECT raw_label, suggested_stage_id, suggested_abbr, occurrences, sample_user, changed_by_user FROM stage_alias_drafts WHERE status='pending' ORDER BY occurrences DESC").fetchall()
    if not s_rows: return
    st.markdown(f"**🏷️ Новые формулировки технологических групп от врачей (`stage_alias_drafts`: {len(s_rows)} шт.):**")
    stgs = load_cattle_stages()
    s_ids = [s["stage_id"] for s in stgs]
    s_map = {s["stage_id"]: f"[{s['abbr']}] {s['title']}" for s in stgs}
    batch_dec = []
    for raw_l, sug_id, sug_ab, occ, usr, chg in s_rows:
        c1, c2, c3 = st.columns([2.5, 2.7, 1.8])
        c1.markdown(f"*«{raw_l}»* ({occ} прот. · `{usr}`{' · ✏️ уточнено врачом' if chg else ''})")
        sel_id = c2.selectbox("Канон", s_ids, index=s_ids.index(sug_id) if sug_id in s_ids else 0, format_func=lambda x: s_map.get(x, x), key=f"sad_sel_{raw_l}", label_visibility="collapsed")
        act_s = c3.selectbox("Решение", ["Пропустить", "✅ В словарь", "🚫 Отклонить"], key=f"sad_act_{raw_l}", label_visibility="collapsed")
        if act_s != "Пропустить":
            batch_dec.append({"raw_label": raw_l, "target_stage_id": sel_id, "action": ("approve" if "словарь" in act_s else "reject")})
    if st.button("💾 Применить решения по группам (0 токенов)", key="btn_apply_sad") and batch_dec:
        res_b = review_stage_alias_drafts_batch(batch_dec)
        st.success(f"Утверждено в словарь: {res_b['approved']} · Отклонено: {res_b['rejected']}")
        st.rerun()


def render_biochem_alias_drafts_panel(cx: sqlite3.Connection) -> None:
    from kb_engine.biochem_protocol_loader import review_biochem_alias_drafts_batch
    from kb_engine.hypothesis_validator import load_clinical_dictionaries
    cx.execute("CREATE TABLE IF NOT EXISTS biochem_alias_drafts (raw_code TEXT PRIMARY KEY, suggested_canon TEXT, unit_hint TEXT, occurrences INTEGER NOT NULL DEFAULT 1, sample_file TEXT, status TEXT NOT NULL DEFAULT 'pending', updated_at TEXT)")
    b_rows = cx.execute("SELECT raw_code, suggested_canon, unit_hint, occurrences, sample_file FROM biochem_alias_drafts WHERE status='pending' ORDER BY occurrences DESC").fetchall()
    if not b_rows: return
    st.markdown(f"**🧪 Новые лабораторные сокращения показателей из бланков (`biochem_alias_drafts`: {len(b_rows)} шт.):**")
    d_all = load_clinical_dictionaries()
    canon_opts = sorted({m.upper() for g in (d_all.get("mandatory_group") or {}).values() for m in (g.get("metrics") or [])} | {"AST", "ALT", "GGT", "AST_ALT_RATIO", "BIL_T", "BIL_D", "AMYL", "LIPA", "CHOL", "TRIG", "CREA", "UREA", "NA", "K", "CA", "CA_ION", "MG", "CL", "P", "CA_P_RATIO", "FE", "GLU", "TP", "AG_RATIO", "ALB", "GLOB"})
    batch_ba = []
    for rc, sug_c, uh, occ, sf in b_rows:
        c1, c2, c3 = st.columns([2.4, 2.4, 1.8])
        c1.markdown(f"`{rc}` ({uh or '-'} · {occ}x · *{sf or 'blank'}*)")
        sel_c = c2.selectbox("Canon", canon_opts, index=canon_opts.index(sug_c) if sug_c in canon_opts else 0, key=f"bad_sel_{rc}", label_visibility="collapsed")
        act_b = c3.selectbox("Action", ["Пропустить", "✅ В словарь", "🚫 Отклонить"], key=f"bad_act_{rc}", label_visibility="collapsed")
        if act_b != "Пропустить":
            batch_ba.append({"raw_code": rc, "target_canon": sel_c, "action": ("approve" if "словарь" in act_b else "reject")})
    if st.button("💾 Применить решения по кодам биохимии (0 токенов)", key="btn_apply_bad") and batch_ba:
        rb = review_biochem_alias_drafts_batch(batch_ba)
        st.success(f"Утверждено кодов: {rb['approved']} · Отклонено: {rb['rejected']}")
        st.rerun()


def render_needs_expert_source_panel() -> None:
    c_p = Path("knowledge_core/expert_biochem_cases.jsonl")
    v_p = Path("knowledge_core/expert_verified_patterns.json")
    if not c_p.exists(): return
    ver_map = json.loads(v_p.read_text(encoding="utf-8")) if v_p.exists() else {}
    pending = []
    for ln in c_p.read_text(encoding="utf-8").splitlines():
        if not ln.strip(): continue
        try: obj = json.loads(ln)
        except Exception: continue
        for pat in (obj.get("only_expert_raw") or []):
            if pat and pat not in ver_map:
                pending.append((pat, obj.get("stage_abbr", "UNSET"), obj.get("case_id", "")))
    if not pending: return
    st.markdown(f"**💡 Новые паттерны экспертов без лит. подтверждения (`needs_expert_source`: {len(pending)} шт.):**")
    for idx_n, (pat, sab, cid) in enumerate(pending[:15]):
        c1, c2 = st.columns([3.5, 2.0])
        c1.markdown(f"- **{pat}** (`[{sab}]` · `{cid[:18]}`)")
        act_n = c2.selectbox("Act", ["Пропустить", "✅ Утвердить (expert_verified)", "🚫 Отклонить"], key=f"nes_act_{idx_n}_{pat[:12]}", label_visibility="collapsed")
        if act_n != "Пропустить":
            ver_map[pat] = {"status": ("expert_verified" if "expert_verified" in act_n else "rejected"), "stage_abbr": sab, "updated_at": datetime.now().isoformat()}
            v_p.write_text(json.dumps(ver_map, ensure_ascii=False, indent=2), encoding="utf-8")
            st.rerun()


def render_custom_analytes_admin_panel() -> None:
    from kb_engine.custom_analytes_manager import load_custom_analytes, save_custom_analyte_entry, get_disabled_analytes, set_analyte_enabled
    all_ca = load_custom_analytes(only_active=False)
    dis_set = get_disabled_analytes()
    pend = {k: v for k, v in all_ca.items() if v.get("status") == "pending_review"}
    if pend:
        st.markdown(f"**🧪 Новые показатели биохимии на ревью ({len(pend)} шт.):**")
        for code, item in pend.items():
            with st.expander(f"🔍 {code} — {item.get('full_name_ru', code)} ({item.get('unit', '')})", expanded=True):
                c1, c2, c3, c4 = st.columns([2.2, 1.0, 1.0, 1.0])
                fn_ed = c1.text_input("Название", value=item.get("full_name_ru", ""), key=f"ca_fn_{code}")
                un_ed = c2.text_input("Ед. изм.", value=item.get("unit", ""), key=f"ca_un_{code}")
                rmin_ed = c3.text_input("Норма min", value="" if item.get("ref_min") is None else str(item["ref_min"]), key=f"ca_rmin_{code}")
                rmax_ed = c4.text_input("Норма max", value="" if item.get("ref_max") is None else str(item["ref_max"]), key=f"ca_rmax_{code}")
                low_ed = st.text_input("Интерпретация снижения (↓):", value=item.get("low_meaning_ru", ""), key=f"ca_low_{code}")
                high_ed = st.text_input("Интерпретация повышения (↑):", value=item.get("high_meaning_ru", ""), key=f"ca_high_{code}")
                b1, b2 = st.columns(2)
                if b1.button("✅ Утвердить и активировать", key=f"ca_app_{code}"):
                    upd = dict(item); upd.update({"full_name_ru": fn_ed, "unit": un_ed, "ref_min": float(rmin_ed) if rmin_ed.strip() else None, "ref_max": float(rmax_ed) if rmax_ed.strip() else None, "low_meaning_ru": low_ed, "high_meaning_ru": high_ed, "status": "active"})
                    save_custom_analyte_entry(upd); st.rerun()
                if b2.button("🚫 Отклонить", key=f"ca_rej_{code}"):
                    upd = dict(item); upd["status"] = "rejected"; save_custom_analyte_entry(upd); st.rerun()
    with st.expander("⚙️ Включение / отключение показателей в модуле биохимии", expanded=False):
        base_codes = sorted({"AST","ALT","GGT","AST_ALT_RATIO","BIL_T","BIL_D","AMYL","LIPA","CHOL","TRIG","ATHERO_INDEX","CREA","UREA","NA","K","CA","CA_ION","MG","CL","P","CA_P_RATIO","FE","GLU","TP","AG_RATIO","ALB","GLOB","CU","ZN","ALK_RES","HDL","LDL","LDH","ALP","NEFA","CRP","CK","CKMB","URIC_ACID","PAM","CORTISOL","PROGESTERONE","PTH","T4","ESTRADIOL","VIT_D","VIT_B12","BHB","IGG"} | set(all_ca.keys()))
        picked_dis = st.multiselect("Отключённые показатели (исключаются из расчёта и интерпретации):", base_codes, default=sorted(dis_set), key="ca_dis_ms")
        if st.button("💾 Сохранить список отключённых показателей", key="ca_dis_save"):
            for c_b in base_codes: set_analyte_enabled(c_b, c_b not in picked_dis)
            st.success("Список активных показателей обновлён!")

def render_hypothesis_review_workbench() -> None:
    if not DB_PATH.exists(): return
    cx = sqlite3.connect(DB_PATH, timeout=15)
    cx.row_factory = sqlite3.Row
    try:
        c_dr = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft'").fetchone()[0]
        c_nc = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft' AND (code IS NULL OR TRIM(code)='')").fetchone()[0]
        c_ac = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='active'").fetchone()[0]
        c_pm = cx.execute("SELECT COUNT(*) FROM pending_metrics WHERE status='pending'").fetchone()[0]
        _pm_alert = f" · ⚠️ +{c_pm} нов. показателей" if c_pm > 0 else ""
        with st.expander(f"🧠 Реестр и контур генерации гипотез ({c_dr} draft | {c_ac} active{_pm_alert})", expanded=False):
            render_pending_metrics_queue(cx)
            render_stage_alias_drafts_panel(cx)
            render_biochem_alias_drafts_panel(cx)
            render_needs_expert_source_panel()
            with st.expander("🔬 Рентген источников без гипотез (выборочная генерация из БД)", expanded=False):
                hyp_mfs = {str(m) for (sj,) in cx.execute("SELECT source_mf_ids_json FROM hypotheses").fetchall() for m in _jloads(sj, [])}
                s_map_x: Dict[str, Dict[str, int]] = {}
                for mfid, st_c, sjson, pchain in cx.execute("SELECT mf_id, status, sources_json, pathogenesis_chain FROM cards").fetchall():
                    if st_c not in ("confirmed", "partially_confirmed") or mfid in hyp_mfs or len(str(pchain or "")) <= 20: continue
                    srcs = _jloads(sjson, [])
                    bk = str(srcs[0]).strip() if srcs else ""
                    if not bk or any(k in bk.lower() for k in ("анатоми", "anatomy", "dyce")): continue
                    r_x = s_map_x.setdefault(bk, {"cnt": 0})
                    r_x["cnt"] += 1
                top_x = sorted([(k, v["cnt"]) for k, v in s_map_x.items() if v["cnt"] >= 10], key=lambda x: x[1], reverse=True)[:25]
                if not top_x:
                    st.caption("🟢 Все крупные клинические источники в базе уже пройдены генератором гипотез.")
                else:
                    from kb_engine.hypothesis_validator import HYPOTHESIS_MODULES
                    xc1, xc2, xc3 = st.columns([2.2, 1.3, 1.1], vertical_alignment="bottom")
                    pick_src = xc1.selectbox("Источник с необработанными карточками:", [x[0] for x in top_x], format_func=lambda s: f"{s[:58]} ({s_map_x[s]['cnt']} карт.)", key="xray_src_sel")
                    pick_mod = xc2.selectbox("Целевой модуль:", list(HYPOTHESIS_MODULES.keys()), format_func=lambda m: HYPOTHESIS_MODULES[m], key="xray_mod_sel")
                    c_avail = min(40, s_map_x[pick_src]["cnt"])
                    est_m, est_u = max(0.2, round((c_avail / 10.0) * 0.12, 1)), round((c_avail / 10.0) * 0.004, 3)
                    if xc3.button(f"🧬 Извлечь (~{est_m} мин · ~${est_u})", key="xray_run_btn", type="primary", use_container_width=True):
                        import importlib as _imp_x, pilot_kb_lab as _pkl_x; _imp_x.reload(_pkl_x)
                        with st.spinner(f"Извлекаем гипотезы из «{pick_src[:45]}» ({c_avail} карт.)..."):
                            a_n, r_n = _pkl_x.extract_module_hypotheses_for_source(pick_src, _pkl_x.load_deepseek_api_key(), target_module=pick_mod, max_cards=40)
                        st.success(f"✅ Извлечено черновиков в {HYPOTHESIS_MODULES[pick_mod]}: {a_n} (отклонено валидатором: {r_n})")
                        st.rerun()
            dicts = load_clinical_dictionaries()
            from kb_engine.hypothesis_validator import HYPOTHESIS_MODULES
            m_stats = cx.execute("SELECT COALESCE(module_code,'biochem_cattle'), status, COUNT(*) FROM hypotheses WHERE status IN ('active','draft','needs_dictionary_update') GROUP BY 1, 2").fetchall()
            st.markdown("**📊 Состояние контура гипотез по всем направлениям:**")
            mod_items = list(HYPOTHESIS_MODULES.items())
            for r_off in (0, 3):
                g_cols = st.columns(3, gap="medium")
                for c_idx, (mc, mlbl) in enumerate(mod_items[r_off:r_off + 3]):
                    a_n = sum(c for m, s, c in m_stats if m == mc and s == "active")
                    d_n = sum(c for m, s, c in m_stats if m == mc and s == "draft")
                    w_n = sum(c for m, s, c in m_stats if m == mc and s == "needs_dictionary_update")
                    bdr = "#1f7a4c" if a_n > 0 else ("#c57b17" if d_n > 0 else "#d0d7de")
                    bg = "#f4fbf7" if a_n > 0 else ("#fffdf7" if d_n > 0 else "#f8fafc")
                    w_tag = f" · <span style='color:#b45309'>ждут словаря: <b>{w_n}</b></span>" if w_n else ""
                    g_cols[c_idx].markdown(
                        f"<div style='border:1px solid {bdr};border-left:4px solid {bdr};background:{bg};border-radius:8px;padding:10px 14px;margin-bottom:8px;'>"
                        f"<div style='font-size:13px;font-weight:600;color:#1e293b;margin-bottom:4px;'>{mlbl}</div>"
                        f"<div style='font-size:15px;color:#0f172a;'>Активно: <b>{a_n}</b> &nbsp;|&nbsp; Черновики: <b>{d_n}</b>{w_tag}</div></div>",
                        unsafe_allow_html=True,
                    )
            f0, f1, f3, f4 = st.columns(4, gap="medium")
            mod_opts = ["Все"] + list(HYPOTHESIS_MODULES.keys())
            mod_flt = f0.selectbox("Направление:", mod_opts, format_func=lambda x: "🌐 Все направления" if x == "Все" else HYPOTHESIS_MODULES.get(x, x), index=0, key="hyp_rev_mod")
            st_flt = f1.selectbox("Статус:", ["draft", "active", "archived"], index=0, key="hyp_rev_status")
            sp_flt = f3.selectbox("Вид:", ["Все", "cattle", "swine", "poultry", "small_ruminants", "equine", "pets"], index=0, key="hyp_rev_sp")
            ctx_flt = f4.selectbox("Контекст:", ["Все"] + list((dicts.get("condition_context") or {}).keys()), index=0, key="hyp_rev_ctx")
            only_nc = st.checkbox(f"⚠️ Показать только без кода ({c_nc})", value=False, key="hyp_rev_nocode") if (c_nc > 0 and st_flt == "draft") else False
            if st_flt == "draft" and c_dr > 0:
                import importlib as _imp_p, pilot_kb_lab as _pkl; _imp_p.reload(_pkl); load_deepseek_api_key, audit_draft_hypotheses_with_reasoner = _pkl.load_deepseek_api_key, _pkl.audit_draft_hypotheses_with_reasoner
                ac1, ac2, ac3 = st.columns([1.5, 1.4, 1.2])
                unrev_n = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft' AND COALESCE(ai_review_json,'')=''").fetchone()[0]
                app_rows = cx.execute("SELECT * FROM hypotheses WHERE status='draft' AND ai_review_json LIKE '%\"APPROVE_AUTO\"%'".replace('\\"', '"')).fetchall()
                rej_n = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft' AND ai_review_json LIKE '%\"REJECT_AUTO\"%'".replace('\\"', '"')).fetchone()[0]
                _est_rsn_min = max(0.3, round(unrev_n * 0.04, 1))
                _est_rsn_usd = round(unrev_n * 0.0009, 3)
                _rsn_help = f"Пакетная проверка всех {unrev_n} черновиков порциями по 10 шт. через DeepSeek-Reasoner. Прогноз времени: ~{_est_rsn_min} мин · ориентир расхода: ~${_est_rsn_usd}."
                if ac1.button(f"🤖 Аудит Reasoner ({unrev_n} шт. · ~{_est_rsn_min} мин)", key="btn_hyp_rsn_audit", type="primary" if unrev_n > 0 else "secondary", disabled=(unrev_n == 0), help=_rsn_help, use_container_width=True):
                    import time as _tm_r
                    _r_bar = st.progress(0.0)
                    _r_stat = st.empty()
                    _tot_r, _done_r, _sum_a, _sum_h, _sum_j, _t0_r = unrev_n, 0, 0, 0, 0, _tm_r.time()
                    _b_num, _b_tot = 0, max(1, (_tot_r + 7) // 8)
                    while _done_r < _tot_r:
                        _b_num += 1
                        _el_m = (_tm_r.time() - _t0_r) / 60.0
                        _rem_m = max(0.1, round((_tot_r - _done_r) * 0.04, 1))
                        _r_stat.info(f"⏳ Пачка **{_b_num} из {_b_tot}** · Проверено **{_done_r} из {_tot_r}** (✅ {_sum_a} | 🟡 {_sum_h} | 🔴 {_sum_j}) · прошло {_el_m:.1f} мин, осталось ~{_rem_m:.1f} мин...")
                        res_a = audit_draft_hypotheses_with_reasoner(load_deepseek_api_key(), batch_size=8, module_filter=mod_flt)
                        if res_a["checked"] <= 0:
                            break
                        _done_r += res_a["checked"]
                        _sum_a += res_a["approved"]; _sum_h += res_a["needs_human"]; _sum_j += res_a["rejected"]
                        _r_bar.progress(min(1.0, _done_r / max(1, _tot_r)))
                    _r_stat.success(f"🏁 Аудит завершён за {(_tm_r.time() - _t0_r)/60.0:.1f} мин! Проверено: {_done_r} · ✅ Одобрено: {_sum_a} · 🟡 Вручную: {_sum_h} · 🔴 Брак: {_sum_j}")
                    st.rerun()
                if ac2.button(f"✅ Утвердить одобренные ({len(app_rows)} шт.) в ACTIVE", key="btn_hyp_mass_app", type="primary" if app_rows else "secondary", disabled=(len(app_rows) == 0), use_container_width=True):
                    dc = load_clinical_dictionaries(); ni = datetime.now().isoformat(); act_cnt_m = 0
                    for ar in app_rows:
                        cc = str(ar["code"] or "").strip().lower()
                        if not cc.startswith("hyp_"): continue
                        dc.setdefault("hypothesis_codes", {}).setdefault(cc, {"title": _jloads(ar["title_json"], {})})
                        cx.execute("UPDATE hypotheses SET status='archived', updated_at=? WHERE code=? AND status='active' AND COALESCE(module_code,'biochem_cattle')=? AND hypothesis_id!=?", (ni, cc, ar["module_code"] or "biochem_cattle", ar["hypothesis_id"]))
                        cx.execute("UPDATE hypotheses SET status='active', updated_at=? WHERE hypothesis_id=?", (ni, ar["hypothesis_id"]))
                        act_cnt_m += 1
                    dc["version"] = _inc_semver(dc.get("version", "1.0.1")); DICT_PATH.write_text(json.dumps(dc, ensure_ascii=False, indent=2), encoding="utf-8")
                    cx.commit(); st.success(f"Активировано в боевой контур: {act_cnt_m} гипотез!"); st.rerun()
                inc_n = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft' AND ai_review_json LIKE '%NEEDS_HUMAN%'").fetchone()[0]
                if inc_n > 0 and ac3.button(f"🔄 Перепроверить инкубатор\n({inc_n} шт. · до 365 дн.)", key="btn_hyp_recheck_inc", help="Повторно проверить гипотезы из годового инкубатора по новым источникам БД", use_container_width=True):
                    for ir in cx.execute("SELECT hypothesis_id, ai_review_json FROM hypotheses WHERE status='draft' AND ai_review_json LIKE '%NEEDS_HUMAN%'").fetchall():
                        d_i = json.loads(ir[1] or "{}"); d_i["recheck_pending"] = True
                        cx.execute("UPDATE hypotheses SET ai_review_json='' WHERE hypothesis_id=?", (ir[0],))
                    cx.commit(); st.rerun()
                elif ac3.button(f"🗄️ В архив брак ({rej_n} шт.)", key="btn_hyp_mass_rej", disabled=(rej_n == 0), use_container_width=True):
                    cx.execute("UPDATE hypotheses SET status='archived', updated_at=? WHERE status='draft' AND ai_review_json LIKE '%\"REJECT_AUTO\"%'".replace('\\"', '"'), (datetime.now().isoformat(),))
                    cx.commit(); st.rerun()
            q, params = "SELECT * FROM hypotheses WHERE status=?", [st_flt]
            if mod_flt != "Все": q += " AND COALESCE(module_code,'biochem_cattle')=?"; params.append(mod_flt)
            if only_nc and st_flt == "draft": q += " AND (code IS NULL OR TRIM(code)='')"
            if sp_flt != "Все": q += " AND species_shard=?"; params.append(sp_flt)
            if ctx_flt != "Все": q += " AND condition_context=?"; params.append(ctx_flt)
            rows = cx.execute(q + " ORDER BY updated_at DESC LIMIT 50", params).fetchall()
            if not rows:
                st.caption("По выбранным фильтрам гипотез пока нет.")
                return
            for r in rows:
                hid, code = r["hypothesis_id"], r["code"]
                td = _jloads(r["title_json"], {})
                tru = td.get("ru") or td.get("en") or hid
                rv = _jloads(r["ai_review_json"], {})
                v_badge = f" · {'🟢' if rv.get('verdict')=='APPROVE_AUTO' else ('🔴' if rv.get('verdict')=='REJECT_AUTO' else '🟡')} {rv.get('verdict')} ({rv.get('confidence',0)}%)" if rv else ""
                m_tag = HYPOTHESIS_MODULES.get(r['module_code'] or 'biochem_cattle', r['module_code'] or 'biochem_cattle')
                with st.expander(f"{m_tag} · {tru} | {f'`{code}`' if code else '⚠️ БЕЗ КОДА'}{v_badge}", expanded=False):
                    if rv: st.info(f"**Вердикт DeepSeek-Reasoner ({rv.get('verdict')}, {rv.get('confidence',0)}% · {rv.get('evidence_grade','источники оценены')}):** {rv.get('note_ru','')}")
                    core, supp, refut, mhints, srcs = _jloads(r["core_signs_json"], []), _jloads(r["supporting_json"], []), _jloads(r["refuting_json"], []), _jloads(r["missing_hints_json"], []), _jloads(r["source_mf_ids_json"], [])
                    mc1, mc2 = st.columns(2)
                    mc1.markdown("**Ядро:**\n" + ("\n".join(f"- `{x.get('metric')}` ({x.get('direction')}, {x.get('degree')}) [`{x.get('mandatory_group')}`]" for x in core) or "- —"))
                    mc2.markdown("**Опровержения:**\n" + ("\n".join(f"- `{x.get('metric')}` = `{x.get('condition')}` (-{x.get('penalty')})" for x in refut) or "- —"))
                    mc3, mc4 = st.columns(2)
                    mc3.markdown("**Поддержка:**\n" + ("\n".join(f"- `{x.get('metric')}` ({x.get('direction')}, +{x.get('weight')})" for x in supp) or "- —"))
                    mc4.markdown("**Чего не хватает:**\n" + ("\n".join(f"- `{x.get('metric') or 'данные'}`: {x.get('why')}" if isinstance(x, dict) else f"- {x}" for x in mhints) or "- —"))
                    with st.expander(f"📚 Источники ({len(srcs)} карт.)", expanded=False):
                        for mf in srcs:
                            cr = cx.execute("SELECT fact_summary, exact_quote FROM cards WHERE mf_id=?", (str(mf),)).fetchone()
                            if cr: st.markdown(f"- **`{mf}`**: {cr['fact_summary']}"); st.caption(f"Цитата: *{cr['exact_quote'] or ''}*")
                    if st_flt == "draft":
                        hcodes_dict = list((dicts.get("hypothesis_codes") or {}).keys())
                        dc0, dc1, dc2 = st.columns([1.6, 1.6, 1.3])
                        pick_d = dc0.selectbox("Из словаря hypothesis_codes:", ["— ввести новый hyp_* —"] + hcodes_dict, index=(hcodes_dict.index(code)+1 if code in hcodes_dict else 0), key=f"hpick_{hid}")
                        ncode = dc1.text_input("Код (префикс hyp_):", value=(pick_d if pick_d != "— ввести новый hyp_* —" else str(code or "hyp_")), key=f"hc_{hid}")
                        add_d = dc2.checkbox(f"Внести в словарь (v{_inc_semver(dicts.get('version','1.0.1'))})", value=(pick_d == "— ввести новый hyp_* —"), key=f"hd_{hid}")
                        b1, b2, b3 = st.columns(3)
                        if b1.button("💾 Сохранить код", key=f"hs_{hid}", use_container_width=True):
                            cc = ncode.strip().lower() or None
                            cx.execute("UPDATE hypotheses SET code=?, updated_at=? WHERE hypothesis_id=?", (cc, datetime.now().isoformat(), hid))
                            if add_d and cc:
                                dc = load_clinical_dictionaries(); dc.setdefault("hypothesis_codes", {})[cc] = {"title": td}; dc["version"] = _inc_semver(dc.get("version","1.0.1")); DICT_PATH.write_text(json.dumps(dc, ensure_ascii=False, indent=2), encoding="utf-8")
                            cx.commit(); st.rerun()
                        if b2.button("✅ В ACTIVE", type="primary", disabled=(not ncode.strip() or ncode.strip() in ("hyp_", "null", "none")), key=f"ha_{hid}", use_container_width=True):
                            cc = ncode.strip().lower(); hchk = dict(r); hchk["code"] = cc; hchk["status"] = "active"
                            ok_v, errs_v = validate_hypothesis_payload(hchk, mode="strict", db_path=DB_PATH, dicts=dicts)
                            non_ser_v = (r["module_code"] or "biochem_cattle") != "biochem_cattle" and all("не относится к биохимии крови" in e or "отсутствует в справочнике" in e for e in errs_v)
                            if not ok_v and not non_ser_v: st.error("\n".join(errs_v))
                            else:
                                ni = datetime.now().isoformat(); cx.execute("BEGIN IMMEDIATE")
                                cx.execute("UPDATE hypotheses SET status='archived', updated_at=? WHERE code=? AND status='active' AND hypothesis_id!=?", (ni, cc, hid))
                                cx.execute("UPDATE hypotheses SET code=?, status='active', updated_at=? WHERE hypothesis_id=?", (cc, ni, hid))
                                cx.execute("INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?,?,?,?)", (ni, "hypothesis_updated", r["ruleset_version"], json.dumps({"hypothesis_id": hid, "code": cc, "action": "promoted_to_active"}, ensure_ascii=False)))
                                cx.commit(); st.rerun()
                        rc_code = b3.selectbox("Код причины архива:", ["wrong_context", "wrong_core", "duplicate", "not_clinical_syndrome", "insufficient_evidence", "other"], key=f"hrc_{hid}")
                        rr = b3.text_input("Пометка / комментарий:", placeholder="напр.: ждёт rumen_markers в v1.0.2", key=f"hrr_{hid}")
                        if b3.button("🗄️ В архив", key=f"hrj_{hid}", use_container_width=True):
                            ni = datetime.now().isoformat()
                            if rr.strip():
                                mh_upd = _jloads(r["missing_hints_json"], []) + [{"metric": None, "why": f"[{rc_code}] {rr.strip()}"}]
                                cx.execute("UPDATE hypotheses SET status='archived', missing_hints_json=?, updated_at=? WHERE hypothesis_id=?", (json.dumps(mh_upd, ensure_ascii=False), ni, hid))
                            else:
                                cx.execute("UPDATE hypotheses SET status='archived', updated_at=? WHERE hypothesis_id=?", (ni, hid))
                            cx.execute("INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?,?,?,?)", (ni, "hypothesis_updated", r["ruleset_version"], json.dumps({"hypothesis_id": hid, "code": r["code"], "action": "archived", "reason_code": rc_code, "note": rr.strip()}, ensure_ascii=False)))
                            cx.commit(); st.rerun()
            render_batch_outcomes_panel(cx)
    finally:
        cx.close()
