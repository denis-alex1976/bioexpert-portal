import os
from pathlib import Path
from typing import Any, Dict, Optional
import streamlit as st
from b2c_assistant import MACRO_QUICK_TAGS, analyze_clinical_case, assess_clinical_photo_quality
from kb_engine.kb_storage import (
    SHARD_META,
    SYSTEM_KEYWORDS,
    convert_case_to_mf_card,
    list_clinical_cases,
    save_clinical_case,
    update_case_confirmed_dx,
)

def render_b2c_assistant_module(current_user: Optional[Dict[str, Any]] = None) -> None:
    st.markdown("<div class='top-sticky-module-title'>🤖 ИИ-Ассистент «Биоэксперт»: клиника, патвскрытие и визуальная база</div>", unsafe_allow_html=True)
    st.caption("Доказательные консультации строго по МНН/АДВ (без торговых марок) с привязкой к карточкам [MF-*] и накоплением фото-базы кейсов.")
    uname = (current_user or {}).get("username", "specialist")
    ds_key = st.session_state.get("deepseek_api_key") or os.getenv("DEEPSEEK_API_KEY", "")

    tab_consult, tab_archive = st.tabs(["🩺 Клинический и фото-разбор", "🗂️ Архив кейсов и фото-банк"])

    with tab_consult:
        c1, c2, c3 = st.columns([1.2, 1.0, 1.3])
        shard_keys = list(SHARD_META.keys())
        sel_shard = c1.selectbox(
            "Вид животных",
            shard_keys,
            format_func=lambda k: SHARD_META[k][0],
            key="b2c_mod_shard",
        )
        sp_label = SHARD_META[sel_shard][0]
        age_group = c2.text_input("Возрастная / техн. группа", value="молодняк / взрослые", key="b2c_mod_age")
        organ_sys = c3.selectbox("Орган / система", list(SYSTEM_KEYWORDS.keys()), key="b2c_mod_sys")

        uploaded_files = st.file_uploader(
            "Фотографии клиники или патвскрытия (JPG / PNG / WEBP, до 4 файлов)",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key="b2c_mod_photos",
        )
        prepared_photos = []
        if uploaded_files:
            cols_img = st.columns(min(4, len(uploaded_files)))
            for idx, uf in enumerate(uploaded_files[:4]):
                raw_b = uf.getvalue()
                qc = assess_clinical_photo_quality(raw_b)
                ext = Path(uf.name).suffix.lstrip(".").lower() or "jpg"
                prepared_photos.append({"bytes": raw_b, "ext": ext, "name": uf.name, **qc})
                with cols_img[idx]:
                    st.image(raw_b, use_container_width=True)
                    if qc["quality_ok"]:
                        st.caption(f"🟢 {qc['width']}×{qc['height']} | резк. {qc['blur_score']}")
                    else:
                        st.warning(f"⚠️ {', '.join(qc['issues'])}")

        sel_tags = st.multiselect("Быстрые теги макроскопических и клинических признаков:", MACRO_QUICK_TAGS, key="b2c_mod_tags")
        anamnesis = st.text_area("Анамнез и клинические признаки (температура, падёж, динамика, кормление):", height=85, key="b2c_mod_anam")
        macro_desc = st.text_area("Описание патологических изменений (локализация, цвет, консистенция, размеры очагов, экссудат):", height=85, key="b2c_mod_macro")

        b1, b2 = st.columns([1.4, 1.0])
        use_llm = b1.checkbox("Подключить ИИ-синтез ответа (DeepSeek, строго по МНН/АДВ)", value=bool(ds_key), disabled=not bool(ds_key), key="b2c_mod_llm")
        if b2.button("🔍 Провести доказательный разбор", type="primary", use_container_width=True, key="b2c_mod_run"):
            if not (anamnesis.strip() or macro_desc.strip() or sel_tags):
                st.warning("Введите анамнез, описание признаков или выберите хотя бы один тег.")
            else:
                with st.spinner("Поиск по видовому шарду и макропризнакам [MF-*]..."):
                    res = analyze_clinical_case(
                        species="" if sel_shard == "general" else sp_label,
                        age_group=age_group,
                        organ_system=organ_sys,
                        anamnesis=anamnesis,
                        macro_description=macro_desc,
                        selected_tags=sel_tags,
                        photos_bytes=[p["bytes"] for p in prepared_photos],
                        use_llm=use_llm,
                        api_key=ds_key,
                    )
                    st.session_state["b2c_last_result"] = {
                        "res": res,
                        "shard": sel_shard,
                        "sp_label": sp_label,
                        "age_group": age_group,
                        "organ_sys": organ_sys,
                        "anamnesis": anamnesis,
                        "macro_desc": res["combined_macro"],
                        "photos": prepared_photos,
                    }

        last_pack = st.session_state.get("b2c_last_result")
        if last_pack:
            r_out = last_pack["res"]
            st.markdown(r_out["answer"])
            if r_out.get("mf_ids"):
                st.caption("🔗 Использованные карточки ядра знаний: " + ", ".join(r_out["mf_ids"]))
            with st.form("b2c_save_case_form"):
                pre_dx = st.text_input("Предварительный диагноз для фиксации кейса в базе:", value="", placeholder="Например: катарально-гнойная бронхопневмония / гепатоз")
                if st.form_submit_button("💾 Сохранить кейс и фото в визуальную базу", use_container_width=True):
                    cid = save_clinical_case(
                        user_login=uname,
                        species_shard=last_pack["shard"],
                        species_label=last_pack["sp_label"],
                        age_group=last_pack["age_group"],
                        organ_system=last_pack["organ_sys"],
                        anamnesis=last_pack["anamnesis"],
                        macro_description=last_pack["macro_desc"],
                        preliminary_dx=pre_dx,
                        matched_mf_ids=r_out.get("mf_ids", []),
                        photos=last_pack["photos"],
                        vlm_extracted_signs=r_out.get("vlm_extracted_signs", ""),
                    )
                    st.success(f"✅ Кейс **{cid}** и фотографии ({len(last_pack['photos'])} шт.) сохранены в базу!")

    with tab_archive:
        cases = list_clinical_cases(limit=40)
        if not cases:
            st.info("Архив клинических и патологоанатомических кейсов пока пуст.")
        else:
            st.caption(f"Всего кейсов в архиве: **{len(cases)}**")
            for c in cases:
                st_badge = "🧬 Конвертирован в " + c["linked_mf_id"] if c["linked_mf_id"] else ("✅ Подтверждён" if c["status"] == "confirmed" else "📝 Черновик")
                hdr = f"{c['case_id']} | {c['created_at'][:16]} | {c['species_label']} — {c['organ_system']} | Фото: {c['img_cnt']} | {st_badge}"
                with st.expander(hdr, expanded=False):
                    st.markdown(f"**Группа:** {c['age_group']} | **Автор:** {c['user_login']} | **Связанные MF:** {', '.join(c['matched_mf_ids']) or '—'}")
                    if c["anamnesis"]:
                        st.markdown(f"**Анамнез:** {c['anamnesis']}")
                    if c["macro_description"]:
                        st.markdown(f"**Макрокартина:** {c['macro_description']}")
                    if c["images"]:
                        ic = st.columns(min(4, len(c["images"])))
                        for idx_i, img_p in enumerate(c["images"][:4]):
                            if Path(img_p).exists():
                                ic[idx_i].image(img_p, use_container_width=True)
                    dx_in = st.text_input("Подтверждённый диагноз (ПЦР / бакпосев / гистология):", value=c["confirmed_dx"] or c["preliminary_dx"], key=f"dx_{c['case_id']}")
                    ac1, ac2 = st.columns(2)
                    if ac1.button("💾 Подтвердить диагноз", key=f"conf_{c['case_id']}", use_container_width=True):
                        if dx_in.strip():
                            update_case_confirmed_dx(c["case_id"], dx_in.strip())
                            st.success("Диагноз подтверждён!")
                            st.rerun()
                    if not c["linked_mf_id"]:
                        if ac2.button("🧬 Конвертировать в карточку базы знаний (MF-*)", key=f"conv_{c['case_id']}", use_container_width=True):
                            if dx_in.strip() and dx_in.strip() != (c["confirmed_dx"] or ""):
                                update_case_confirmed_dx(c["case_id"], dx_in.strip())
                            conv = convert_case_to_mf_card(c["case_id"])
                            st.success(f"✅ Создана верифицированная карточка **{conv['mf_id']}**!")
                            st.rerun()
