import hashlib, json, math
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd
import streamlit as st
from kb_engine.lab_profiles_and_groups import get_cattle_general_indicative_refs, get_protocol_header_logo, PROTOCOL_INDICATIVE_DISCLAIMER

LOD_TOKEN = "<LOD"
LOD_DISPLAY = "⚠ — значение ниже предела обнаружения"

def scan_protocol_cells(animals: List[Dict[str, Any]], group_refs_map: Dict[str, Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    gen_refs = get_cattle_general_indicative_refs()
    neg_cells, susp_cells = [], []
    for a in animals:
        sid = str(a.get("sample_no") or "")
        aid = str(a.get("animal_id") or sid)
        g_refs = group_refs_map.get(str(a.get("group") or ""), {})
        t_ov = a.get("text_overrides") or {}
        for cn, val in (a.get("values") or {}).items():
            if val is None or pd.isna(val): continue
            vf = float(val)
            if vf < 0 or t_ov.get(cn) == LOD_DISPLAY:
                neg_cells.append({"sample_no": sid, "animal_id": aid, "canon": cn, "value": vf})
                continue
            rp = g_refs.get(cn) or ((gen_refs[cn]["min"], gen_refs[cn]["max"]) if cn in gen_refs else (None, None))
            lo, hi = (rp[0], rp[1]) if isinstance(rp, (list, tuple)) else (rp.get("min"), rp.get("max"))
            if (lo is not None and float(lo) > 0 and vf < float(lo) * 0.25) or (hi is not None and float(hi) > 0 and vf > float(hi) * 3.5):
                susp_cells.append({"sample_no": sid, "animal_id": aid, "canon": cn, "value": vf, "ref": f"{lo}–{hi}"})
    return {"neg_cells": neg_cells, "suspicious_cells": susp_cells}

def apply_lod_replacement(animals: List[Dict[str, Any]], verifier_login: str, audit_edits: List[Dict[str, Any]]) -> int:
    cnt = 0
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for a in animals:
        vals = a.get("values") or {}
        t_ov = a.setdefault("text_overrides", {})
        for cn, val in list(vals.items()):
            if val is not None and not pd.isna(val) and float(val) < 0:
                old_v = float(val)
                vals[cn] = LOD_TOKEN
                t_ov[cn] = LOD_DISPLAY
                audit_edits.append({"ts": ts, "user": verifier_login, "sample_no": a.get("sample_no"), "animal_id": a.get("animal_id"), "canon": cn, "old": old_v, "new": LOD_TOKEN})
                cnt += 1
    return cnt

def build_verified_protocol_payload(meta: Dict[str, Any], animals: List[Dict[str, Any]], audit_edits: List[Dict[str, Any]], verifier_login: str, total_pages: int) -> Dict[str, Any]:
    raw_dump = json.dumps({"meta": meta, "animals": animals}, ensure_ascii=False, sort_keys=True, default=str)
    sha = hashlib.sha256(raw_dump.encode("utf-8")).hexdigest()[:16]
    return {
        "schema": "VerifiedProtocolPayload_v1",
        "verified_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "verified_by": verifier_login,
        "pages_verified": total_pages,
        "protocol_sha256": sha,
        "edits_count": len(audit_edits),
        "audit_edits": audit_edits,
        "metadata": dict(meta),
        "animals": animals,
    }


def render_a4_page_verifier(animals: List[Dict[str, Any]], meta: Dict[str, Any], tpl_spec: Dict[str, Any], group_refs_map: Dict[str, Dict[str, Any]], user_rec: Dict[str, Any], sel_codes: List[str]) -> Optional[Dict[str, Any]]:
    v_login = str((user_rec or {}).get("username") or "executor")
    per_pg = int(tpl_spec.get("animals_per_page") or 15)
    tot_pg = max(1, math.ceil(max(1, len(animals)) / per_pg))
    edits = st.session_state.setdefault("lab_a4_edits", list())
    scan = scan_protocol_cells(animals, group_refs_map)
    with st.container(border=True):
        st.markdown("#### 📐 Полноэкранная постраничная верификация протокола A4 (альбомная ориентация)")
        st.markdown("<div style='display:flex;gap:10px;flex-wrap:wrap;font-size:0.84rem;margin-bottom:8px;'><span style='background:#FEE2E2;color:#991B1B;padding:3px 9px;border-radius:6px;border:1px solid #FCA5A5;'>🔴 Отрицательное / &lt;LOD</span><span style='background:rgba(254,243,199,0.75);color:#92400E;padding:3px 9px;border-radius:6px;border:1px solid #FCD34D;'>🟡 Сомнительное (маш. проверка)</span><span style='background:#DCFCE7;color:#166534;padding:3px 9px;border-radius:6px;border:1px solid #86EFAC;'>🟢 Исправлено / объединено</span></div>", unsafe_allow_html=True)
        if scan.get("neg_cells"):
            nc1, nc2 = st.columns(2, vertical_alignment="center")
            nc1.error(f"🔴 Отрицательных ячеек (< 0): {len(scan['neg_cells'])} шт.")
            if nc2.button("⚠ Заменить все < 0 на «ниже предела обнаружения» (<LOD)", key="lab_a4_lod_all", use_container_width=True):
                apply_lod_replacement(animals, v_login, edits); st.rerun()
        if scan.get("suspicious_cells"):
            st.warning("🟡 Машинная проверка (выбросы): " + "; ".join(f"Проба {x['animal_id']} {x['canon']}={x['value']} (реф. {x['ref']})" for x in scan["suspicious_cells"][:8]))
        pg_idx = int(st.number_input(f"Лист A4 для проверки и подтверждения (всего листов: {tot_pg}):", min_value=1, max_value=tot_pg, value=min(int(st.session_state.get("lab_a4_cur_pg", 1)), tot_pg), key="lab_a4_pg_num")) - 1
        st.session_state["lab_a4_cur_pg"] = pg_idx + 1
        chunk = animals[pg_idx * per_pg : (pg_idx + 1) * per_pg]
        logo_p = get_protocol_header_logo(user_rec)
        with st.container(border=True):
            hc1, hc2 = st.columns([1, 3])
            if logo_p: hc1.image(logo_p, width=130)
            else: hc1.caption("Логотип исполнителя (настраивается в 1-м аккаунте)")
            hc2.markdown(f"**РЕЗУЛЬТАТЫ ИССЛЕДОВАНИЙ БИОХИМИИ КРОВИ ({str(tpl_spec.get('species_title') or 'КРС').upper()})**  \nПротокол **{meta.get('protocol_no', '')}** от **{meta.get('protocol_date') or meta.get('test_date') or '—'}** | {meta.get('party_role', 'Заказчик')}: **{meta.get('customer', '')}** | **Лист {pg_idx+1} из {tot_pg} (A4 альбомно)**")
            gen_refs = get_cattle_general_indicative_refs()
            items = [it for it in ((tpl_spec.get("standard_analytes") or list()) + (tpl_spec.get("additional_analytes") or list())) if not sel_codes or it["canon"] in sel_codes or int(it.get("row", 0)) < 41]
            rows_a4 = list()
            for it in items:
                cn = it["canon"]; gr = gen_refs.get(cn, dict())
                row_d = {"Показатель": it["full"], "Код": it["short"], "Реф. КРС": f"{gr.get('min', it.get('min', ''))}–{gr.get('max', it.get('max', ''))}", "Ед.": it.get("unit", "")}
                has_v = False
                for an in chunk:
                    col_k = f"№{an.get('animal_id')} ({an.get('group') or '—'})"
                    t_ov = (an.get("text_overrides") or dict()).get(cn); val = (an.get("values") or dict()).get(cn)
                    if t_ov: row_d[col_k] = t_ov; has_v = True
                    elif val is not None: row_d[col_k] = val; has_v = True
                    else: row_d[col_k] = "—"
                if int(it.get("row", 0)) >= 41 and not has_v: continue
                rows_a4.append((cn, row_d))
            df_a4 = pd.DataFrame([r[1] for r in rows_a4])
            ed_a4 = st.data_editor(df_a4, disabled=["Показатель", "Код", "Реф. КРС", "Ед."], use_container_width=True, hide_index=True, key=f"lab_a4_ed_{pg_idx+1}")
            ts_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for r_i, (cn, _) in enumerate(rows_a4):
                for an in chunk:
                    col_k = f"№{an.get('animal_id')} ({an.get('group') or '—'})"
                    nv = ed_a4.iloc[r_i].get(col_k); ov = (an.get("text_overrides") or dict()).get(cn) or (an.get("values") or dict()).get(cn)
                    if str(nv or "").strip() not in ("", "—") and str(nv or "").strip() != str(ov or "").strip():
                        try:
                            fv = float(str(nv).replace(",", ".")); an["values"][cn] = fv; an.get("text_overrides", dict()).pop(cn, None)
                            edits.append({"ts": ts_now, "user": v_login, "sample_no": an.get("sample_no"), "animal_id": an.get("animal_id"), "canon": cn, "old": ov, "new": fv})
                        except Exception: an.setdefault("text_overrides", dict())[cn] = str(nv).strip()
            st.caption(f"Примечание бланка: {tpl_spec.get('footer_note', '')} | {PROTOCOL_INDICATIVE_DISCLAIMER} | Исполнитель: {v_login}")
        ver_pages = st.session_state.setdefault("lab_a4_verified_pages", set())
        if st.checkbox(f"✅ Подтверждаю достоверность данных на листе {pg_idx+1} из {tot_pg} (исполнитель: {v_login})", value=((pg_idx+1) in ver_pages), key=f"lab_a4_chk_p_{pg_idx+1}"): ver_pages.add(pg_idx + 1)
        else: ver_pages.discard(pg_idx + 1)
        st.caption(f"Статус верификации листов A4: подтверждено {len(ver_pages)} из {tot_pg}.")
        if len(ver_pages) < tot_pg:
            st.info("⏳ Подтвердите все листы A4 протокола, чтобы разблокировать передачу VerifiedProtocolPayload на интерпретацию и выгрузку.")
            return None
        return build_verified_protocol_payload(meta, animals, edits, v_login, tot_pg)
