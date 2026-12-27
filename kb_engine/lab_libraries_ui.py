from datetime import datetime
from typing import Any, Dict, List, Tuple
import pandas as pd
import streamlit as st
from kb_engine.lab_profiles_and_groups import (
    get_full_analyte_catalog, get_calc_analyte_catalog, explain_profile_metabolic_coverage,
    check_profile_overlaps_and_calc_hints, save_lab_profile, list_lab_profiles,
    clean_profile_base_name, format_profile_label, find_similar_profiles, delete_lab_profile,
    save_custom_tech_group, list_custom_tech_groups, delete_custom_tech_group, get_general_indicative_ref_row,
)

def render_profiles_and_groups_panels(group_refs_map: Dict[str, Dict[str, Any]], u_login: str, org_name: str, client_label: str, show_profiles: bool = True, show_groups: bool = True) -> Tuple[str, List[str]]:
    cat, calc_cat = get_full_analyte_catalog(), get_calc_analyte_catalog()
    all_codes = [x["canon"] for x in cat]
    lbl_map = {x["canon"]: f"{x['short']} — {x['full']}" for x in cat}
    calc_all = [x["canon"] for x in calc_cat]
    calc_lbl = {x["canon"]: f"{x['short']} — {x['full']}" for x in calc_cat}
    sel_codes = st.session_state.get("lab_sel_analytes") or all_codes[:21]
    all_grps = ["— Без привязки к группе (универсальный режим) —"] + list(group_refs_map.keys())
    cur_grp = st.session_state.get("lab_active_group") or all_grps[0]
    if cur_grp not in all_grps: cur_grp = all_grps[0]
    if show_groups or show_profiles:
        with st.expander("🗂️ Технологическая группа, профили показателей и пользовательские референсы", expanded=False):
            if show_groups:
                cur_grp = st.selectbox("Технологическая группа исследования:", all_grps, index=all_grps.index(cur_grp), key="lab_grp_top_sel")
                st.session_state["lab_active_group"] = cur_grp
            tab_p, tab_r = st.tabs(["🧪 Профили показателей исследования", "📏 Пользовательские референсы под технологическую группу"])
            with tab_p:
                if st.session_state.get("lab_prof_flash"): st.success(st.session_state.pop("lab_prof_flash"))
                profs = list_lab_profiles(u_login, org_name)
                p_map = {format_profile_label(p["profile_name"], p["codes"]): p for p in profs}
                picked_labels = st.multiselect("1. Готовые профили из библиотеки (можно выбрать несколько):", list(p_map.keys()), key="lab_profs_multi") if p_map else list()
                picked_profs = [p_map[k] for k in picked_labels]
                prof_all_set = {c for pr in picked_profs for c in (pr.get("codes") or list())}
                avail_single = [c for c in all_codes if c not in prof_all_set]
                avail_calc = [c for c in calc_all if c not in prof_all_set]
                def_ex = [c for c in (st.session_state.get("lab_extra_analytes") or (list() if picked_profs else [x for x in sel_codes if x in avail_single])) if c in avail_single]
                extra_codes = st.multiselect("2. Отдельные входные показатели (исключены входящие в выбранные профили):", avail_single, default=def_ex, format_func=lambda c: lbl_map.get(c, c), key="lab_ms_extra")
                st.session_state["lab_extra_analytes"] = extra_codes
                b_all, b_clr = st.columns(2)
                if b_all.button("✅ Выбрать все доступные одиночные", key="lab_sel_all_btn", use_container_width=True): st.session_state["lab_extra_analytes"] = list(avail_single); st.rerun()
                if b_clr.button("🧹 Очистить выбранные одиночные", key="lab_clr_all_btn", use_container_width=True): st.session_state["lab_extra_analytes"] = list(); st.rerun()
                def_calc = [c for c in st.session_state.get("lab_sel_calc_analytes", ["CA_ION", "AG_RATIO", "AST_ALT_RATIO", "CA_P_RATIO"]) if c in avail_calc]
                calc_sel = st.multiselect("3. Расчётные показатели (исключены входящие в выбранные профили):", avail_calc, default=def_calc, format_func=lambda c: calc_lbl.get(c, c), key="lab_ms_calc")
                st.session_state["lab_sel_calc_analytes"] = calc_sel
                chk = check_profile_overlaps_and_calc_hints(picked_profs, extra_codes, calc_sel)
                if chk["has_overlap"]: st.warning(f"⚠️ {chk['overlap_msg']}")
                for h_msg in chk["calc_hints"]: st.info(f"💡 Напоминание: {h_msg}")
                full_combo = list(dict.fromkeys(chk["combined_codes"] + calc_sel))
                sel_codes = full_combo; st.session_state["lab_sel_analytes"] = full_combo
                st.markdown(f"<div style='background:#ECFDF5;border:1px solid #A7F3D0;border-left:4px solid #059669;border-radius:8px;padding:10px 14px;color:#064E3B;line-height:1.38;font-size:0.88rem;margin:8px 0;'>{explain_profile_metabolic_coverage(full_combo, cur_grp)}</div>", unsafe_allow_html=True)
                sim = find_similar_profiles(u_login, org_name, full_combo) if full_combo else {"exact": None, "similar": list()}
                if sim["exact"]:
                    st.warning(f"ℹ️ Данный набор показателей (100% совпадение) уже сохранён в вашей базе под названием: «{format_profile_label(sim['exact']['profile_name'], sim['exact']['codes'])}».")
                elif sim["similar"]:
                    top_s = sim["similar"][0]
                    st.info(f"🔍 В библиотеке есть похожий профиль «{format_profile_label(top_s['profile']['profile_name'], top_s['profile']['codes'])}» (совпадение {top_s['pct']}%). Совпадают: {', '.join(top_s['same'][:12])}. Отличаются: {', '.join(top_s['diff'][:10]) or 'нет'}.")
                sp1, sp2 = st.columns([2.6, 1.1], vertical_alignment="bottom")
                new_pname = sp1.text_input("Название профиля (система сама добавит полное число показателей в скобках):", placeholder="Напр.: Стандартный биохимический профиль КРС", key="lab_new_pname")
                can_save = bool(new_pname.strip() and full_combo and not sim["exact"])
                if sp2.button("💾 Сохранить профиль", key="lab_save_prof_btn", use_container_width=True, disabled=not can_save):
                    base_n = clean_profile_base_name(new_pname)
                    save_lab_profile(u_login, org_name, base_n, full_combo, target_group=("" if cur_grp.startswith("—") else cur_grp))
                    st.session_state["lab_prof_flash"] = f"✅ Профиль «{format_profile_label(base_n, full_combo)}» успешно сохранён в библиотеку!"
                    st.rerun()
                if p_map:
                    st.divider()
                    dc1, dc2 = st.columns([2.6, 1.1], vertical_alignment="bottom")
                    del_pick = dc1.selectbox("Удалить профиль из библиотеки аккаунта:", ["— Не выбрано —"] + list(p_map.keys()), key="lab_del_prof_sel")
                    if dc2.button("🗑️ Удалить профиль", key="lab_del_prof_btn", use_container_width=True, disabled=(del_pick == "— Не выбрано —")):
                        delete_lab_profile(p_map[del_pick]["id"])
                        st.session_state["lab_prof_flash"] = f"🗑️ Профиль «{del_pick}» удалён из библиотеки."
                        st.rerun()
            with tab_r:
                if st.session_state.get("lab_ref_flash"): st.success(st.session_state.pop("lab_ref_flash"))
                saved_grps = list_custom_tech_groups(u_login, org_name)
                if saved_grps:
                    sg_map = {f"{g['group_name']} ({len(g.get('refs') or dict())} пок., {g.get('created_at','')})": g for g in saved_grps}
                    v1, v2, v3 = st.columns([2.3, 1.0, 1.0], vertical_alignment="bottom")
                    sg_pick = v1.selectbox("Сохранённые пользовательские референсы (просмотр / применение / удаление):", ["— Не выбрано —"] + list(sg_map.keys()), key="lab_sg_view_sel")
                    if sg_pick != "— Не выбрано —":
                        sg_obj = sg_map[sg_pick]
                        if v2.button("✅ Применить в протокол", key="lab_sg_use_btn", use_container_width=True):
                            st.session_state["lab_active_group"] = sg_obj["group_name"]; st.session_state["lab_ref_flash"] = f"✅ Применены пользовательские референсы «{sg_obj['group_name']}»."; st.rerun()
                        if v3.button("🗑️ Удалить референсы", key="lab_sg_del_btn", use_container_width=True):
                            delete_custom_tech_group(sg_obj["id"]); st.session_state["lab_ref_flash"] = f"🗑️ Профиль референсов «{sg_obj['group_name']}» удалён."; st.rerun()
                        cat_by_c = {x["canon"]: x for x in (cat + calc_cat)}
                        prev_rows = [{"Код": cn, "Показатель": cat_by_c.get(cn, dict()).get("full", cn), "Мин. реф.": rv[0], "Макс. реф.": rv[1], "Источник": rv[3] if len(rv) > 3 else ""} for cn, rv in (sg_obj.get("refs") or dict()).items()]
                        if prev_rows:
                            st.caption(f"Просмотр сохранённого профиля референсов «{sg_obj['group_name']}»:")
                            st.dataframe(pd.DataFrame(prev_rows), use_container_width=True, hide_index=True)
                st.markdown("<style>[data-testid='stDataEditor']{user-select:none!important;-webkit-user-select:none!important;}</style>", unsafe_allow_html=True)
                all_ref_cat = cat + calc_cat
                ref_lbl_m = {x["canon"]: f"{x['short']} — {x['full']}" for x in all_ref_cat}
                rc1, rc2 = st.columns([1.8, 2.2], vertical_alignment="bottom")
                cg_name = rc1.text_input("Название профиля референсов / технологической группы:", placeholder="Напр.: Первотёлки 0–21 дн. (нормы хозяйства)", key="lab_cg_name")
                cg_link = rc2.text_input("Ссылка на источник норм (необязательно):", placeholder="ГОСТ / Методичка / Внутр. регламент", key="lab_cg_src_link")
                picked_ref_codes = st.multiselect("Выберите показатели для настройки референсов под эту группу (не нужно заполнять все):", [x["canon"] for x in all_ref_cat], default=[c for c in sel_codes[:10] if c in ref_lbl_m], format_func=lambda c: ref_lbl_m.get(c, c), key="lab_cg_codes_ms")
                rows_ref = [{"Код": it["canon"], "Показатель": f"{it['short']} ({it['full']})", "Мин. реф.": lo, "Макс. реф.": hi, "Базовый ориентир": src, "_lo": lo, "_hi": hi} for it in [x for x in all_ref_cat if x["canon"] in set(picked_ref_codes)] for lo, hi, src in [get_general_indicative_ref_row(it["canon"])]]
                if rows_ref:
                    ed_ref = st.data_editor(pd.DataFrame(rows_ref)[["Код", "Показатель", "Мин. реф.", "Макс. реф.", "Базовый ориентир"]], disabled=["Код", "Показатель", "Базовый ориентир"], use_container_width=True, hide_index=True, key=f"lab_cg_ed_{len(rows_ref)}")
                    if cg_name.strip() and st.button("💾 Сохранить пользовательские референсы", key="lab_cg_save", type="primary"):
                        dt_now = datetime.now().strftime("%d.%m.%Y"); out_r = dict()
                        for idx_r, r in ed_ref.iterrows():
                            cn, orig = r["Код"], rows_ref[idx_r]; n_lo, n_hi = r["Мин. реф."], r["Макс. реф."]
                            ch = (str(n_lo) != str(orig["_lo"]) or str(n_hi) != str(orig["_hi"]))
                            src_f = (f"Источник пользователя: {cg_link.strip()} ({client_label}, {dt_now})" if cg_link.strip() else f"Установлено пользователем: {client_label}, {dt_now}") if ch else orig["Базовый ориентир"]
                            out_r[cn] = [None if pd.isna(n_lo) else float(n_lo), None if pd.isna(n_hi) else float(n_hi), "", src_f]
                        save_custom_tech_group(u_login, org_name, client_label, cg_name.strip(), "Пользовательские референсы", out_r)
                        st.session_state["lab_active_group"] = cg_name.strip()
                        st.session_state["lab_ref_flash"] = f"✅ Пользовательские референсы «{cg_name.strip()}» ({len(out_r)} пок.) сохранены!"
                        st.rerun()
    return cur_grp, sel_codes
