from datetime import datetime
from typing import Any, Dict, List, Tuple
import pandas as pd
import streamlit as st
from kb_engine.lab_profiles_and_groups import get_full_analyte_catalog, explain_profile_metabolic_coverage, save_lab_profile, list_lab_profiles, save_custom_tech_group, list_custom_tech_groups, resolve_recommended_ref

def render_profiles_and_groups_panels(group_refs_map: Dict[str, Dict[str, Any]], u_login: str, org_name: str, client_label: str, show_profiles: bool = True, show_groups: bool = True) -> Tuple[str, List[str]]:
    cat = get_full_analyte_catalog(); all_codes = [x["canon"] for x in cat]; lbl_map = {x["canon"]: f"{x['short']} — {x['full']}" for x in cat}
    sel_codes = st.session_state.get("lab_sel_analytes") or all_codes[:21]
    all_grps = ["— Без привязки к группе (универсальный режим) —"] + list(group_refs_map.keys())
    cur_grp = st.session_state.get("lab_active_group") or all_grps[0]
    if cur_grp not in all_grps: cur_grp = all_grps[0]
    if show_groups or show_profiles:
        with st.expander("🗂️ Технологическая группа, профиль показателей и референсы (библиотека аккаунта / юрлица)", expanded=False):
            if show_groups:
                cur_grp = st.selectbox("Выберите технологическую группу (из живой линейки или библиотеки аккаунта):", all_grps, index=all_grps.index(cur_grp), key="lab_grp_top_sel")
                st.session_state["lab_active_group"] = cur_grp
            if show_profiles:
                with st.container(border=True):
                    st.markdown("#### 🧪 Профиль показателей исследования и библиотека профилей")
                    profs = list_lab_profiles(u_login, org_name); p1, p2, p3 = st.columns([2.2, 1.0, 1.0], vertical_alignment="bottom")
                    if profs:
                        p_map = {f"{p['profile_name']} ({p['target_group'] or 'универс.'}, {len(p['codes'])} пок.)": p for p in profs}
                        p_pick = p1.selectbox("Загрузить профиль из библиотеки:", ["— Текущий выбор —"] + list(p_map.keys()), key="lab_prof_pick")
                        if p_pick != "— Текущий выбор —" and st.session_state.get("_last_prof_pick") != p_pick:
                            _po = p_map[p_pick]; st.session_state["_last_prof_pick"] = p_pick; st.session_state["lab_sel_analytes"] = [c for c in _po["codes"] if c in lbl_map]
                            if _po.get("target_group"): st.session_state["lab_active_group"] = _po["target_group"]
                            st.rerun()
                    else: p1.caption("Библиотека профилей пока пуста.")
                    if p2.button("✅ Выбрать все", key="lab_sel_all_btn", use_container_width=True): st.session_state["lab_sel_analytes"] = list(all_codes); st.rerun()
                    if p3.button("🧹 Очистить", key="lab_clr_all_btn", use_container_width=True): st.session_state["lab_sel_analytes"] = []; st.rerun()
                    sel_codes = st.multiselect("Показатели профиля:", all_codes, default=[c for c in sel_codes if c in lbl_map], format_func=lambda c: lbl_map.get(c, c), key="lab_ms_analytes")
                    st.session_state["lab_sel_analytes"] = sel_codes
                    st.markdown(f"<div style='background:#ECFDF5;border:1px solid #A7F3D0;border-left:4px solid #059669;border-radius:8px;padding:10px 14px;color:#064E3B;line-height:1.38;font-size:0.88rem;margin:6px 0;'>{explain_profile_metabolic_coverage(sel_codes, cur_grp)}</div>", unsafe_allow_html=True)
                    sp1, sp2 = st.columns([2.5, 1.2], vertical_alignment="bottom")
                    new_pname = sp1.text_input("Название профиля для сохранения:", placeholder="Напр.: Расширенный биохимический 28", key="lab_new_pname")
                    if new_pname.strip() and sel_codes and sp2.button("💾 Сохранить профиль", key="lab_save_prof_btn", use_container_width=True):
                        save_lab_profile(u_login, org_name, new_pname.strip(), sel_codes, target_group=("" if cur_grp.startswith("—") else cur_grp)); st.success("Профиль сохранён в библиотеку!"); st.rerun()
            if show_groups:
                with st.container(border=True):
                    st.markdown("#### ➕ Сформировать пользовательскую группу и настроить референсы")
                    st.markdown("<style>[data-testid='stDataEditor']{user-select:none!important;-webkit-user-select:none!important;}</style>", unsafe_allow_html=True)
                    base_grps = list(group_refs_map.keys()) or ["Общая группа КРС"]
                    cg1, cg2, cg3 = st.columns([2.0, 2.0, 1.2], vertical_alignment="bottom")
                    cg_name = cg1.text_input("Название новой группы:", placeholder="Напр.: Первотёлки 0–21 дн.", key="lab_cg_name")
                    def_b = cur_grp if cur_grp in base_grps else base_grps[0]
                    cg_base = cg2.selectbox("Базовая группа (источник референсов):", base_grps, index=base_grps.index(def_b), key="lab_cg_base")
                    if cg3.button("🔄 Вернуть рекомендуемые", key="lab_cg_reset_btn", use_container_width=True):
                        st.session_state["lab_cg_ver"] = int(st.session_state.get("lab_cg_ver", 0)) + 1; st.rerun()
                    active_set = set(sel_codes) if sel_codes else set(all_codes); rows_ref = []
                    for it in [x for x in cat if x["canon"] in active_set]:
                        cn = it["canon"]; lo, hi, src = resolve_recommended_ref(cn, cg_base, group_refs_map)
                        rows_ref.append({"Код": cn, "Показатель": f"{it['short']} ({it['full']})", "Мин. реф.": lo, "Макс. реф.": hi, "Источник референса": src, "_orig_lo": lo, "_orig_hi": hi})
                    ed_key = f"lab_cg_ed_{cg_base}_{len(rows_ref)}_{st.session_state.get('lab_cg_ver', 0)}"
                    ed_ref = st.data_editor(pd.DataFrame(rows_ref)[["Код", "Показатель", "Мин. реф.", "Макс. реф.", "Источник референса"]], disabled=["Код", "Показатель", "Источник референса"], use_container_width=True, hide_index=True, key=ed_key)
                    if cg_name.strip() and st.button("💾 Сохранить группу в библиотеку", key="lab_cg_save"):
                        dt_now = datetime.now().strftime("%d.%m.%Y"); out_r = {}
                        for idx_r, r in ed_ref.iterrows():
                            cn = r["Код"]; orig = rows_ref[idx_r]; n_lo, n_hi = r["Мин. реф."], r["Макс. реф."]
                            changed = (str(n_lo) != str(orig["_orig_lo"]) or str(n_hi) != str(orig["_orig_hi"]))
                            src_final = f"Пользовательские настройки: {client_label}, {dt_now}" if changed else orig["Источник референса"]
                            out_r[cn] = [None if pd.isna(n_lo) else float(n_lo), None if pd.isna(n_hi) else float(n_hi), "", src_final]
                        save_custom_tech_group(u_login, org_name, client_label, cg_name.strip(), cg_base, out_r); st.session_state["lab_active_group"] = cg_name.strip(); st.success("Группа сохранена!"); st.rerun()
    return cur_grp, sel_codes
