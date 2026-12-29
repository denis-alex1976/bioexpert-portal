from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd
import streamlit as st

from audit_logger import log_activity, save_client_report
from doc_workflow_engine import build_docx_bytes, build_pdf_bytes, render_printable_html

AMR_DB_DIR = Path("amr_db")

# Ветеринарные пограничные значения CLSI VET08 / CA-SFM VET2023 для маститов и БРК КРС
VET_CLSI_MASTITIS_BP: Dict[str, Dict[str, Tuple[float, float, float, float]]] = {
    "Staphylococcus aureus": {
        "Ceftiofur": (2.0, 4.0, 21.0, 17.0),
        "Cefquinome": (2.0, 4.0, 20.0, 16.0),
        "Amoxicillin/clavulanic acid": (4.0, 8.0, 20.0, 19.0),
        "Pirlimycin": (2.0, 4.0, 13.0, 12.0),
        "Enrofloxacin": (0.5, 2.0, 21.0, 16.0),
    },
    "Streptococcus uberis": {
        "Benzylpenicillin": (0.12, 2.0, 28.0, 20.0),
        "Ceftiofur": (2.0, 4.0, 21.0, 17.0),
        "Cefquinome": (1.0, 2.0, 21.0, 17.0),
        "Pirlimycin": (2.0, 4.0, 13.0, 12.0),
    },
    "Mannheimia haemolytica": {
        "Florfenicol": (2.0, 4.0, 19.0, 14.0),
        "Tulathromycin": (16.0, 32.0, 18.0, 14.0),
        "Tilmicosin": (8.0, 16.0, 14.0, 10.0),
        "Enrofloxacin": (0.25, 1.0, 21.0, 16.0),
        "Ceftiofur": (2.0, 4.0, 21.0, 17.0),
    },
}

VET_PATHOGEN_SHORTCUTS: Dict[str, Dict[str, str]] = {
    "Все микроорганизмы базы (полный поиск)": {"query": "", "note": "Полный таксономический справочник бактерий и грибов."},
    "🐄 Телята (БРК): Mannheimia haemolytica": {"query": "Mannheimia haemolytica", "note": "Главный бактериальный возбудитель респираторного комплекса телят (БРК / BRD)."},
    "🐄 Телята (БРК): Pasteurella multocida": {"query": "Pasteurella multocida", "note": "Возбудитель пастереллёза и бронхопневмонии телят и свиней."},
    "🐄 Телята / КРС: Mycoplasma bovis": {"query": "Mycoplasma bovis", "note": "Хронические пневмонии, артриты и маститы КРС (природная устойчивость ко всем бета-лактамам!)."},
    "🐄 Диарея телят: Escherichia coli": {"query": "Escherichia coli", "note": "Колибактериоз и энтеротоксемия новорождённых телят и поросят."},
    "🐄 Диарея / сепсис: Salmonella enterica": {"query": "Salmonella enterica", "note": "Сальмонеллёз телят, поросят и птицы."},
    "🐄 Мастит / инфекции: Staphylococcus aureus": {"query": "Staphylococcus aureus", "note": "Контагиозный мастит дойных коров, абсцессы и раневые инфекции."},
    "🐄 Эндометрит / копыта: Trueperella pyogenes": {"query": "Trueperella pyogenes", "note": "Гнойно-некротические процессы, эндометриты, абсцессы печени и некробактериоз."},
    "🐖 Свиньи (БРК): Actinobacillus pleuropneumoniae": {"query": "Actinobacillus pleuropneumoniae", "note": "Актинобациллярная плевропневмония свиней (в базе есть ветеринарные ECOFF)."},
    "🐖 Свиньи / МРС: Bordetella bronchiseptica": {"query": "Bordetella bronchiseptica", "note": "Атрофический ринит и респираторные инфекции свиней и мелкого рогатого скота."},
}


@st.cache_resource(show_spinner=False)
def load_amr_tables() -> Dict[str, pd.DataFrame]:
    """Мгновенно загружает 6 таблиц базы AMR / EUCAST 2026 с дисковым кэшированием в .pkl."""
    tables: Dict[str, pd.DataFrame] = {
        "antimicrobials": pd.DataFrame(),
        "breakpoints": pd.DataFrame(),
        "dosages": pd.DataFrame(),
        "intrinsic": pd.DataFrame(),
        "groups": pd.DataFrame(),
        "microorganisms": pd.DataFrame(),
    }
    if not AMR_DB_DIR.exists():
        return tables

    cache_pkl = AMR_DB_DIR / "amr_fast_cache.pkl"
    data_files = sorted(
        list(AMR_DB_DIR.glob("*.csv")) + list(AMR_DB_DIR.glob("*.xlsx")) + list(AMR_DB_DIR.glob("*.xls"))
    )
    if not data_files:
        return tables

    latest_src_mtime = max(f.stat().st_mtime for f in data_files)
    if cache_pkl.exists() and cache_pkl.stat().st_mtime >= latest_src_mtime:
        try:
            import pickle
            return pickle.loads(cache_pkl.read_bytes())
        except Exception:
            pass

    for f_path in data_files:
        try:
            df = pd.read_csv(f_path, low_memory=False) if f_path.suffix.lower() == ".csv" else pd.read_excel(f_path)
        except Exception:
            continue
        cols = set(df.columns.astype(str))
        if {"atc", "oral_ddd", "iv_ddd"}.issubset(cols):
            tables["antimicrobials"] = df
        elif {"guideline", "breakpoint_S", "breakpoint_R", "disk_dose"}.issubset(cols):
            tables["breakpoints"] = df
        elif {"dose_times", "administration", "eucast_version"}.issubset(cols):
            tables["dosages"] = df
        elif cols == {"microorganism", "antibiotic"}:
            tables["intrinsic"] = df
        elif {"mo_group_name", "mo_name"}.issubset(cols) and len(cols) <= 5:
            tables["groups"] = df
        elif {"fullname", "domain", "kingdom", "genus"}.issubset(cols):
            tables["microorganisms"] = df

    try:
        import pickle
        cache_pkl.write_bytes(pickle.dumps(tables))
    except Exception:
        pass
    return tables


AMR_TO_PBPK_DRUG_MAP: Dict[str, str] = {
    "Amoxicillin": "Амоксициллин",
    "Ampicillin": "Ампициллин",
    "Benzylpenicillin": "Бензилпенициллин",
    "Ceftiofur": "Цефтиофур",
    "Cefquinome": "Цефквином",
    "Cefalexin": "Цефалексин",
    "Enrofloxacin": "Энрофлоксацин",
    "Ciprofloxacin": "Ципрофлоксацин",
    "Marbofloxacin": "Марбофлоксацин",
    "Danofloxacin": "Данофлоксацин",
    "Florfenicol": "Флорфеникол",
    "Oxytetracycline": "Окситетрациклин",
    "Doxycycline": "Доксициклин",
    "Chlortetracycline": "Хлортетрациклин",
    "Tetracycline": "Тетрациклин",
    "Tylosin": "Тилозин",
    "Tilmicosin": "Тилмикозин",
    "Tulathromycin": "Тулатромицин",
    "Gentamicin": "Гентамицин",
    "Neomycin": "Неомицин",
    "Colistin": "Колистин",
    "Trimethoprim/sulfamethoxazole": "Сульфаметоксазол / Триметоприм",
}


def interpret_susceptibility(
    method: str,
    measured_val: float,
    bp_s: Optional[float],
    bp_r: Optional[float],
) -> Tuple[str, str]:
    """Интерпретирует результат подтитра по EUCAST 2026: S (чувствителен), I (повышенная экспозиция), R (резистентен)."""
    if pd.isna(bp_s) or pd.isna(bp_r):
        return "ND", "Нет пограничных значений в таблице"
    s_val, r_val = float(bp_s), float(bp_r)
    if method == "MIC":
        if measured_val <= s_val:
            return "S", f"S — Чувствителен (МПК {measured_val} ≤ {s_val} мкг/мл)"
        if measured_val > r_val:
            return "R", f"R — Резистентен (МПК {measured_val} > {r_val} мкг/мл)"
        return "I", f"I — Чувствителен при повышенной экспозиции ({s_val} < МПК ≤ {r_val} мкг/мл)"
    else:
        if measured_val >= s_val:
            return "S", f"S — Чувствителен (зона {measured_val:.0f} ≥ {s_val:.0f} мм)"
        if measured_val < r_val:
            return "R", f"R — Резистентен (зона {measured_val:.0f} < {r_val:.0f} мм)"
        return "I", f"I — Чувствителен при повышенной экспозиции ({r_val:.0f} ≤ зона < {s_val:.0f} мм)"


def _badge_sir(code: str, text: str) -> str:
    styles = {
        "S": "background-color:#dcfce7; color:#166534; font-weight:700; padding:3px 8px; border-radius:5px;",
        "I": "background-color:#fef9c3; color:#854d0e; font-weight:700; padding:3px 8px; border-radius:5px;",
        "R": "background-color:#fee2e2; color:#991b1b; font-weight:700; padding:3px 8px; border-radius:5px;",
    }
    return f"<span style='{styles.get(code, '')}'>{text}</span>"


def _render_html_table(df: pd.DataFrame) -> None:
    st.markdown(df.to_html(index=False, classes="bio-table", escape=False), unsafe_allow_html=True)


def render_amr_module() -> None:
    """Модуль «Биоэксперт: Подбор антибиотиков, анализ резистентности (EUCAST 2026) и связка с PBPK»."""
    st.title("Биоэксперт: Подбор антибиотиков и анализ резистентности (EUCAST 2026)")
    log_activity(module_name="Антибиотикорезистентность (AMR)")
    st.caption(
        "Проверка природной резистентности возбудителя, интерпретация лабораторных посевов (МПК и диски) по стандарту EUCAST 2026 / CLSI VET08, "
        "подбор режимов дозирования и передача АДВ в PBPK-симулятор для расчёта ПДК (MRL)."
    )

    if "biochem_to_ration_bridge" in st.session_state:
        b_syn = st.session_state["biochem_to_ration_bridge"].get("syndromes", [])
        if any(s in b_syn for s in ("KETOSIS_RISK", "HYPOCALCEMIA_PARESIS_RISK", "HEPATODYSTROPHY_INITIAL")):
            st.warning("🔗 **Сигнал из модуля «🩸 Биохимия крови»:** выявлен кетоз / гипокальциемия (метаболическая иммуносупрессия нейтрофилов — повышен риск острых коли-маститов и эндометритов).")

    tables = load_amr_tables()
    df_ab = tables["antimicrobials"]
    df_bp = tables["breakpoints"]
    df_dos = tables["dosages"]
    df_intr = tables["intrinsic"]
    df_mo = tables["microorganisms"]

    if df_ab.empty or df_mo.empty:
        st.error(
            "⚠️ База данных AMR не найдена в папке **`amr_db/`**. "
            "Проверьте, что в папке `amr_db` лежат файлы antimicrobials, clinical_breakpoints, dosages, intrinsic_resistant, microorganisms, microorganism_groups."
        )
        return

    with st.sidebar:
        st.header("1. Возбудитель и профиль")
        shortcut_key = st.selectbox("Быстрый выбор ветеринарного патогена", list(VET_PATHOGEN_SHORTCUTS.keys()))
        sc_info = VET_PATHOGEN_SHORTCUTS[shortcut_key]
        st.info(sc_info["note"])

        search_mo = st.text_input("Поиск микроорганизма (латынь)", value=sc_info["query"]).strip()
        gram_filter = st.selectbox("Фильтр по окраске по Граму", ["Все", "Gram-negative", "Gram-positive"])

        mo_sub = df_mo[~df_mo["fullname"].astype(str).str.startswith("(")].copy()
        if gram_filter != "Все" and "gramstain" in mo_sub.columns:
            mo_sub = mo_sub[mo_sub["gramstain"].astype(str) == gram_filter]
        if search_mo:
            q_low = search_mo.lower()
            mo_sub = mo_sub[mo_sub["fullname"].astype(str).str.lower().apply(lambda s: q_low in s)]

        mo_options = mo_sub["fullname"].dropna().unique().tolist()[:120]
        if not mo_options:
            mo_options = ["Escherichia coli", "Mannheimia haemolytica", "Pasteurella multocida", "Staphylococcus aureus"]
        selected_mo = st.selectbox("Целевой микроорганизм", mo_options)

        mo_match = df_mo[df_mo["fullname"] == selected_mo]
        if not mo_match.empty:
            mo_row = mo_match.iloc[0]
            st.caption(
                f"Таксономия: **{mo_row.get('gramstain', '—')}** | Кислород: **{mo_row.get('oxygen_tolerance', '—')}** | "
                f"Семейство: *{mo_row.get('family', '—')}*"
            )

    intr_ab_names: List[str] = []
    if not df_intr.empty:
        sel_low = selected_mo.lower()
        intr_ab_names = sorted(
            df_intr[df_intr["microorganism"].astype(str).str.lower() == sel_low]["antibiotic"].dropna().unique().tolist()
        )

    col_safe, col_stop = st.columns([1.3, 1])
    with col_stop:
        with st.container(border=True):
            st.markdown(f"<div class='block-banner-blue'>⛔ Природная резистентность ({selected_mo})</div>", unsafe_allow_html=True)
            if intr_ab_names:
                st.error(f"Возбудитель **{selected_mo}** обладает естественной устойчивостью к **{len(intr_ab_names)}** препаратам (назначать неэффективно):")
                st.write(", ".join(f"`{x}`" for x in intr_ab_names))
            else:
                st.success(f"Для **{selected_mo}** в базе не зафиксировано видовой природной резистентности к основным классам АБП.")

    with col_safe:
        with st.container(border=True):
            st.markdown("<div class='block-banner-green'>🔬 Интерпретатор лабораторного подтитра (EUCAST 2026 / ECOFF)</div>", unsafe_allow_html=True)
            words = [w.strip("()") for w in selected_mo.split() if w.strip("()")]
            genus_q = words[0].lower() if words else ""
            bp_mo = df_bp[df_bp["mo_name"].astype(str).str.lower().apply(lambda s: genus_q in s)].copy() if (not df_bp.empty and genus_q) else pd.DataFrame()

            if not bp_mo.empty:
                latest_gl = sorted(bp_mo["guideline"].dropna().unique().tolist(), reverse=True)[0]
                bp_mo = bp_mo[bp_mo["guideline"] == latest_gl]
                st.caption(f"Актуальный стандарт: **{latest_gl}** (найдено {len(bp_mo)} правил для рода *{words[0]}*).")

                c_m1, c_m2, c_m3 = st.columns(3)
                test_method = c_m1.selectbox("Метод лаборатории", ["DISK", "MIC"], format_func=lambda m: "Диски (мм)" if m == "DISK" else "МПК / MIC (мкг/мл)")
                bp_sub = bp_mo[bp_mo["method"] == test_method]
                ab_choices = sorted(bp_sub["ab_name"].dropna().unique().tolist()) if not bp_sub.empty else []

                if ab_choices:
                    sel_ab_test = c_m2.selectbox("Антибиотик в посеве", ab_choices)
                    def_val = 22.0 if test_method == "DISK" else 0.5
                    meas_val = c_m3.number_input("Результат (мм или мкг/мл)", 0.001, 256.0, def_val, 0.5 if test_method == "DISK" else 0.1)

                    rule_row = bp_sub[bp_sub["ab_name"] == sel_ab_test].iloc[0]
                    sir_code, sir_desc = interpret_susceptibility(test_method, meas_val, rule_row["breakpoint_S"], rule_row["breakpoint_R"])
                    st.markdown(f"Вердикт EUCAST: {_badge_sir(sir_code, sir_desc)}", unsafe_allow_html=True)
                    if sir_code == "I":
                        st.warning("⚠️ Категория **I (повышенная экспозиция)**: требуется применение **усиленной дозировки (`high_dosage`)** и обязательный перерасчёт сроков браковки в PBPK!")
                    elif sir_code == "R":
                        st.error("🚫 Штамм **резистентен (R)** — выберите другой препарат из зелёного списка ниже.")
                else:
                    st.info("Для выбранного метода посева нет правил; переключите метод (Диски / МПК).")
            else:
                st.info(f"Прямые пограничные таблицы EUCAST для *{selected_mo}* отсутствуют; используйте справочник препаратов и дозировок ниже.")

    st.markdown("<hr class='block-sep'>", unsafe_allow_html=True)
    st.subheader("💊 Выбор антимикробного препарата, схема дозирования и передача в PBPK (MRL)")

    ab_filtered = df_ab[~df_ab["name"].isin(intr_ab_names)].copy()
    vet_priority = list(AMR_TO_PBPK_DRUG_MAP.keys())
    ab_filtered["is_vet_core"] = ab_filtered["name"].isin(vet_priority)
    ab_filtered = ab_filtered.sort_values(by=["is_vet_core", "name"], ascending=[False, True])

    sel_ab_name = st.selectbox("Выберите препарат (природно-резистентные исключены автоматически)", ab_filtered["name"].dropna().tolist())
    ab_info = ab_filtered[ab_filtered["name"] == sel_ab_name].iloc[0]
    ab_code_col = next((c for c in ["ab", "antimicrobial", "code"] if c in ab_filtered.columns), ab_filtered.columns[0])
    ab_code_val = str(ab_info[ab_code_col]) if ab_code_col in ab_info.index else "—"

    d_col1, d_col2 = st.columns([1.2, 1])
    with d_col1:
        st.markdown(
            f"**Препарат:** `{ab_info['name']}` (код AMR: `{ab_code_val}`)  \n"
            f"**Фармакологическая группа:** {ab_info.get('group', '—')}  \n"
            f"**Коды ATC / ATCvet:** `{ab_info.get('atc', '—')}`"
        )
        if not df_dos.empty:
            dos_code_col = next((c for c in ["ab", "antimicrobial", "name"] if c in df_dos.columns), df_dos.columns)
            match_val = sel_ab_name if dos_code_col == "name" else ab_code_val
            dos_sub = df_dos[df_dos[dos_code_col].astype(str) == str(match_val)]
            if not dos_sub.empty:
                st.markdown("**Режимы дозирования из базы EUCAST:**")
                dos_disp = dos_sub[["type", "dose", "dose_times", "administration", "notes"]].rename(
                    columns={"type": "Режим", "dose": "Разовая доза", "dose_times": "Кратность/сут", "administration": "Путь", "notes": "Примечание"}
                )
                _render_html_table(dos_disp)

    with d_col2:
        with st.container(border=True):
            st.markdown("**🔗 Сквозная интеграция с модулем PBPK и ПДК (MRL)**")
            pbpk_ru_name = AMR_TO_PBPK_DRUG_MAP.get(sel_ab_name)
            if pbpk_ru_name:
                st.success(f"Препарат сопоставлен с PBPK-базой: **{pbpk_ru_name}**.")
                if st.button(f"🧪 Передать «{pbpk_ru_name}» в PBPK-симулятор для расчёта ПДК", type="primary", use_container_width=True):
                    st.session_state["pbpk_preset_drug"] = pbpk_ru_name
                    st.session_state["force_nav_section"] = "Биоэксперт: PBPK-симулятор и расчёт ПДК (MRL)"
                    st.rerun()
            else:
                st.info("Для этого препарата можно вручную задать ФК-параметры в модуле PBPK (раздел «Ручная коррекция ФК-параметров АДВ»).")
            try:
                from kb_engine.kb_platform_bridge import query_verified_evidence as _qve_amr
                _drug_q = str(pbpk_ru_name or sel_ab_name or "")
                _ev_amr = _qve_amr(_drug_q, species_shard="cattle", limit=3)
                if _ev_amr:
                    with st.expander(f"📚 Доказательная база по «{_drug_q}» ({len(_ev_amr)} факт.)", expanded=False):
                        for _ea in _ev_amr:
                            st.caption(f"• [{_ea['mf_id']} | Ур. {_ea.get('evidence_grade','C')}] {_ea['fact_summary']}")
            except Exception:
                pass

    if selected_mo in VET_CLSI_MASTITIS_BP:
        with st.expander(f"🐄 Ветеринарные пограничные значения CLSI VET08 / CA-SFM для {selected_mo}", expanded=True):
            vet_rows = [
                {"Препарат (АДВ)": ab_n, "МПК S ≤ (мкг/мл)": s_m, "МПК R > (мкг/мл)": r_m, "Диск S ≥ (мм)": int(s_d), "Диск R < (мм)": int(r_d)}
                for ab_n, (s_m, r_m, s_d, r_d) in VET_CLSI_MASTITIS_BP[selected_mo].items()
            ]
            _render_html_table(pd.DataFrame(vet_rows))

    amr_doc_txt = (
        f"ПРОТОКОЛ ПОДБОРА АНТИМИКРОБНОЙ ТЕРАПИИ (EUCAST 2026 / CLSI VET08)\n"
        f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')} | Возбудитель: {selected_mo}\n"
        f"Выбранный препарат (АДВ): {sel_ab_name} (код ATC: {ab_info.get('atc', '—')})\n"
        f"Природная резистентность исключена по {len(intr_ab_names)} позициям.\n"
        f"Сопоставление с PBPK (расчёт ПДК / MRL): {AMR_TO_PBPK_DRUG_MAP.get(sel_ab_name, 'Требуется ручной ввод ФК-параметров')}"
    )
    ex1, ex2, ex3, ex4 = st.columns(4)
    ex1.download_button("📥 Заключение Word (.docx)", data=build_docx_bytes(f"Подбор АБП — {selected_mo}", amr_doc_txt), file_name="AMR_Protocol.docx", use_container_width=True)
    ex2.download_button("📄 Заключение PDF (.pdf)", data=build_pdf_bytes(f"Подбор АБП — {selected_mo}", amr_doc_txt), file_name="AMR_Protocol.pdf", mime="application/pdf", use_container_width=True)
    ex3.download_button("🖨️ Печать (HTML)", data=render_printable_html(f"Подбор АБП — {selected_mo}", amr_doc_txt).encode("utf-8"), file_name="AMR_Protocol.html", mime="text/html", use_container_width=True)
    uname_a = st.session_state.get("auth_user", {}).get("username", "user")
    if ex4.button("📑 В Личный кабинет", key="amr_save_cab_btn", use_container_width=True):
        save_client_report(uname_a, "Антибиотикорезистентность (AMR)", f"Подбор АБП ({selected_mo} -> {sel_ab_name})", html_content=render_printable_html(f"Подбор АБП — {selected_mo}", amr_doc_txt))
        st.success("✅ Протокол подтитра сохранён в Личный кабинет!")