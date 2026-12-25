from datetime import datetime
from typing import Any, Dict, List
import pandas as pd
import streamlit as st
from kb_engine.lab_profiles_and_groups import get_full_analyte_catalog, explain_profile_metabolic_coverage, save_lab_profile, list_lab_profiles, save_custom_tech_group, list_custom_tech_groups

def render_profiles_and_groups_panels(group_refs_map: Dict[str, Dict[str, Any]], active_group: str, u_login: str, org_name: str, client_label: str, show_profiles: bool = True, show_groups: bool = True) -> List[str]:
    cat = get_full_analyte_catalog(); all_codes = [x["canon"] for x in cat]; lbl_map = {x["canon"]: f"{x['short']} — {x['full']}" for x in cat}
    sel_codes = st.session_state.get("lab_sel_analytes") or all_codes[:21]
    if show_profiles:
        with st.container(border=True):
            st.markdown("#### 🧪 Профиль показателей исследования и библиотека профилей")
            profs = list_lab_profiles(u_login, org_name); p1, p2, p3 = st.columns([2.2, 1.0, 1.0], vertical_alignment="bottom")
            if profs:
                p_map = {f"{p['profile_name']} ({p['owner_user']}, {len(p['codes'])} пок.)": p["codes"] for p in profs}
                p_pick = p1.selectbox("Загрузить профиль из библиотеки:", ["— Текущий выбор —"] + list(p_map.keys()), key="lab_prof_pick")
                if p_pick != "— Текущий выбор —" and st.session_state.get("_last_prof_pick") != p_pick:
                    st.session_state["_last_prof_pick"] = p_pick; sel_codes = [c for c in p_map[p_pick] if c in lbl_map]; st.session_state["lab_sel_analytes"] = sel_codes; st.rerun()
            else: p1.caption("Библиотека профилей пока пуста — выберите показатели и сохраните профиль.")
            if p2.button("✅ Выбрать все", key="lab_sel_all_btn", use_container_width=True): st.session_state["lab_sel_analytes"] = list(all_codes); st.rerun()
            if p3.button("🧹 Очистить", key="lab_clr_all_btn", use_container_width=True): st.session_state["lab_sel_analytes"] = []; st.rerun()
            sel_codes = st.multiselect("Показатели профиля (снимайте ненужные или добавляйте из базы):", all_codes, default=[c for c in sel_codes if c in lbl_map], format_func=lambda c: lbl_map.get(c, c), key="lab_ms_analytes")
            st.session_state["lab_sel_analytes"] = sel_codes
            st.markdown(f"<div style='background:#ECFDF5;border:1px solid #A7F3D0;border-left:4px solid #059669;border-radius:8px;padding:10px 14px;color:#064E3B;line-height:1.38;font-size:0.88rem;margin:6px 0;'>{explain_profile_metabolic_coverage(sel_codes, active_group)}</div>", unsafe_allow_html=True)
            sp1, sp2 = st.columns([2.5, 1.2], vertical_alignment="bottom")
            new_pname = sp1.text_input("Название профиля для сохранения:", placeholder="Напр.: Расширенный биохимический 28", key="lab_new_pname")
            if new_pname.strip() and sel_codes and sp2.button("💾 Сохранить профиль", key="lab_save_prof_btn", use_container_width=True):
                save_lab_profile(u_login, org_name, new_pname.strip(), sel_codes); st.success("Профиль сохранён в библиотеку!"); st.rerun()
    if show_groups:
        with st.container(border=True):
            with st.expander("🗂️ Пользовательские технологические группы и референсные значения (библиотека)", expanded=False):
                base_grps = list(group_refs_map.keys()) or ["Общая группа КРС"]
                cg1, cg2 = st.columns(2)
                cg_name = cg1.text_input("Название новой группы:", placeholder="Напр.: Первотёлки 0–21 дн.", key="lab_cg_name")
                cg_base = cg2.selectbox("Базовая группа (автозаполнение референсов):", base_grps, key="lab_cg_base")
                b_refs = group_refs_map.get(cg_base, {}); rows_ref = []
                for it in cat:
                    cn = it["canon"]; rv = b_refs.get(cn)
                    lo = rv[0] if isinstance(rv, (list, tuple)) and len(rv) > 0 else None
                    hi = rv[1] if isinstance(rv, (list, tuple)) and len(rv) > 1 else None
                    src = rv[3] if isinstance(rv, (list, tuple)) and len(rv) > 3 else "Научное ядро Биоэксперт"
                    rows_ref.append({"Код": cn, "Показатель": f"{it['short']} ({it['full']})", "Мин. реф.": lo, "Макс. реф.": hi, "Источник референса": src, "_orig_lo": lo, "_orig_hi": hi})
                ed_ref = st.data_editor(pd.DataFrame(rows_ref)[["Код", "Показатель", "Мин. реф.", "Макс. реф.", "Источник референса"]], disabled=["Код", "Показатель", "Источник референса"], use_container_width=True, hide_index=True, key="lab_cg_ed")
                if cg_name.strip() and st.button("💾 Сохранить группу в библиотеку", key="lab_cg_save"):
                    dt_now = datetime.now().strftime("%d.%m.%Y"); out_r = {}
                    for idx_r, r in ed_ref.iterrows():
                        cn = r["Код"]; orig = rows_ref[idx_r]; n_lo, n_hi = r["Мин. реф."], r["Макс. реф."]
                        changed = (str(n_lo) != str(orig["_orig_lo"]) or str(n_hi) != str(orig["_orig_hi"]))
                        src_final = f"Пользовательские настройки: {client_label}, {dt_now}" if changed else orig["Источник референса"]
                        out_r[cn] = [None if pd.isna(n_lo) else float(n_lo), None if pd.isna(n_hi) else float(n_hi), "", src_final]
                    save_custom_tech_group(u_login, org_name, client_label, cg_name.strip(), cg_base, out_r); st.success("Группа сохранена в библиотеку!"); st.rerun()
    return sel_codes
