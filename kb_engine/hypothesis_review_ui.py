import json, sqlite3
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


def render_batch_outcomes_panel(cx: sqlite3.Connection) -> None:
    rej_rows = cx.execute("SELECT ts, details_json FROM audit_log WHERE operation='hypothesis_draft_rejected' ORDER BY id DESC LIMIT 50").fetchall()
    draft_cnt = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft'").fetchone()[0]
    empty_items = []
    for rp in sorted(Path("backups").glob("batch*_report.json")):
        try:
            rep = json.loads(rp.read_text(encoding="utf-8"))
            empty_items.extend(rep.get("llm_empty") or [])
        except Exception:
            pass
    with st.expander(f"📊 Исходы генерации гипотез (промпт v1.2): draft={draft_cnt} · rejected={len(rej_rows)} · llm_empty={len(empty_items)}", expanded=False):
        c1, c2, c3 = st.columns(3)
        c1.metric("1. Принято в draft (strict OK)", draft_cnt)
        c2.metric("2. Отклонено валидатором (rejected)", len(rej_rows))
        c3.metric("3. Пустой ответ LLM (llm_empty)", len(empty_items))
        if rej_rows:
            st.markdown("**Причины отклонения валидатором (`rejected`):**")
            for ts_r, det_j in rej_rows[:15]:
                d = json.loads(det_j or "{}")
                st.markdown(f"- `{d.get('code') or 'no_code'}` (карточки `{', '.join(d.get('source_mf_ids') or [])}`): {'; '.join(d.get('reasons') or [])}")
        if empty_items:
            st.markdown("**Карточки без гипотез (`llm_empty`):**")
            for ei in empty_items[:15]:
                st.markdown(f"- `{ei.get('mf_id')}`: {ei.get('title', '')[:90]}")

def render_hypothesis_review_workbench() -> None:
    if not DB_PATH.exists(): return
    cx = sqlite3.connect(DB_PATH, timeout=15)
    cx.row_factory = sqlite3.Row
    try:
        c_dr = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft'").fetchone()[0]
        c_nc = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='draft' AND (code IS NULL OR TRIM(code)='')").fetchone()[0]
        c_ac = cx.execute("SELECT COUNT(*) FROM hypotheses WHERE status='active'").fetchone()[0]
        with st.expander(f"🧠 Реестр клинических гипотез ({c_dr} draft | {c_nc} без кода | {c_ac} active)", expanded=False):
            dicts = load_clinical_dictionaries()
            f1, f2, f3, f4 = st.columns([1.1, 1.1, 1.1, 1.3])
            st_flt = f1.selectbox("Статус:", ["draft", "active", "archived"], index=0, key="hyp_rev_status")
            only_nc = f2.checkbox(f"⚠️ Только без кода ({c_nc})", value=False, key="hyp_rev_nocode")
            sp_flt = f3.selectbox("Вид:", ["Все", "cattle", "swine", "poultry", "small_ruminants", "equine", "pets"], index=0, key="hyp_rev_sp")
            ctx_flt = f4.selectbox("Контекст:", ["Все"] + list((dicts.get("condition_context") or {}).keys()), index=0, key="hyp_rev_ctx")
            q, params = "SELECT * FROM hypotheses WHERE status=?", [st_flt]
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
                with st.expander(f"{tru} | {f'`{code}`' if code else '⚠️ БЕЗ КОДА'} | {r['species_shard']} / {r['condition_context']}", expanded=False):
                    core, supp, refut, mhints, srcs = _jloads(r["core_signs_json"], []), _jloads(r["supporting_json"], []), _jloads(r["refuting_json"], []), _jloads(r["missing_hints_json"], []), _jloads(r["source_mf_ids_json"], [])
                    mc1, mc2 = st.columns(2)
                    mc1.markdown("**Ядро:**\n" + ("\n".join(f"- `{x.get('metric')}` ({x.get('direction')}, {x.get('degree')}) [`{x.get('mandatory_group')}`]" for x in core) or "- —"))
                    mc2.markdown("**Опровержения:**\n" + ("\n".join(f"- `{x.get('metric')}` = `{x.get('condition')}` (-{x.get('penalty')})" for x in refut) or "- —"))
                    mc3, mc4 = st.columns(2)
                    mc3.markdown("**Поддержка:**\n" + ("\n".join(f"- `{x.get('metric')}` ({x.get('direction')}, +{x.get('weight')})" for x in supp) or "- —"))
                    mc4.markdown("**Чего не хватает:**\n" + ("\n".join(f"- `{x.get('metric') or 'данные'}`: {x.get('why')}" for x in mhints) or "- —"))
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
                            if not ok_v: st.error("\n".join(errs_v))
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
    finally:
        cx.close()
    render_batch_outcomes_panel(cx)
