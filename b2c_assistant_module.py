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
    from kb_engine.i18n import t as _tr
    _ulang = (current_user or {}).get("ui_lang") or st.session_state.get("ui_lang", "ru")
    st.markdown(f"<div class='top-sticky-module-title'>{_tr('conc_title', _ulang)}</div>", unsafe_allow_html=True)
    st.caption(_tr("conc_sub", _ulang))
    uname = (current_user or {}).get("username", "specialist")
    from pilot_kb_lab import load_deepseek_api_key as _ld_k
    ds_key = st.session_state.get("deepseek_api_key") or os.getenv("DEEPSEEK_API_KEY", "") or _ld_k()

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
        with st.expander("🎙️ Голосовой ввод анамнеза / патвскрытия (микрофон, без затрат токенов)", expanded=False):
            _vc1, _vc2 = st.columns([1.3, 1.2])
            _aud_note = _vc1.audio_input("Записать голосовую заметку врача:", key="b2c_mod_audio")
            if _aud_note is not None:
                _vc1.caption(f"🟢 Аудиозапись прикреплена ({len(_aud_note.getvalue())//1024} КБ)")
            with _vc2:
                import streamlit.components.v1 as _stc_v
                _s_lang = "en-US" if _ulang == "en" else "ru-RU"
                _stc_v.html(f"""<div style="font-family:sans-serif;font-size:13px;">
                <button id="recBtn" onclick="startDict()" style="padding:7px 14px;border-radius:8px;border:1px solid #166534;background:#dcfce7;color:#14532d;font-weight:600;cursor:pointer;">🎤 Надиктовать текст (RU/EN)</button>
                <div id="vOut" style="margin-top:6px;padding:6px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;min-height:36px;color:#0f172a;">Нажмите кнопку и говорите...</div>
                <script>
                function startDict(){{
                  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
                  if(!SR){{ document.getElementById('vOut').innerText='Браузер не поддерживает SpeechRecognition (используйте Edge/Chrome)'; return; }}
                  const r = new SR(); r.lang='{_s_lang}'; r.interimResults=true; r.continuous=true;
                  document.getElementById('recBtn').innerText='🔴 Идёт запись... (говорите)';
                  r.onresult=(e)=>{{ let t=''; for(let i=0;i<e.results.length;i++) t+=e.results[i][0].transcript+' '; document.getElementById('vOut').innerText=t; }};
                  r.onerror=(e)=>{{ document.getElementById('recBtn').innerText='🎤 Повторить запись'; }};
                  r.start();
                }}
                </script></div>""", height=95)
        anamnesis = st.text_area("Анамнез и клинические признаки (температура, падёж, динамика, кормление):", height=85, key="b2c_mod_anam")
        vac_scheme_in = st.text_input("Текущая схема вакцинаций и последние обработки (препараты, серии, сроки ввода):", key="b2c_mod_vac_sch")
        macro_desc = st.text_area("Описание патологических изменений (локализация, цвет, консистенция, размеры очагов, экссудат):", height=85, key="b2c_mod_macro")

        b1, b2 = st.columns([1.4, 1.0])
        use_llm = b1.checkbox("Подключить клинический ИИ-синтез ответа (строго по МНН/АДВ)", value=bool(ds_key), disabled=not bool(ds_key), key="b2c_mod_llm")
        if b2.button("🔍 Провести доказательный разбор", type="primary", use_container_width=True, key="b2c_mod_run"):
            if not (anamnesis.strip() or macro_desc.strip() or sel_tags):
                st.warning("Введите анамнез, описание признаков или выберите хотя бы один тег.")
            else:
                with st.spinner("Поиск по видовому шарду и макропризнакам [MF-*]..."):
                    res = analyze_clinical_case(
                        species="" if sel_shard == "general" else sp_label,
                        age_group=age_group,
                        organ_system=organ_sys,
                        anamnesis=(anamnesis + (f"\nТекущая схема вакцинаций по данным хозяйства: {vac_scheme_in}" if vac_scheme_in.strip() else "")),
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
            _sum_clean = str(r_out.get("summary_md") or r_out.get("answer_md") or r_out.get("report_md") or "")
            if _sum_clean:
                _ac1, _ac2, _ac3 = st.columns([1.2, 1.4, 1.4])
                if _ac1.button("🔊 Озвучить сводку (аудио)", key="b2c_tts_btn", use_container_width=True):
                    import streamlit.components.v1 as _stc
                    _js_txt = json.dumps(_sum_clean[:900], ensure_ascii=False)
                    _stc.html(f"<script>window.speechSynthesis.cancel(); var u = new SpeechSynthesisUtterance({_js_txt}); u.lang = '{'en-US' if _ulang=='en' else 'ru-RU'}'; window.speechSynthesis.speak(u);</script>", height=0)
                _ac2.download_button("📄 Скачать справку: Схема и меры", data=_sum_clean.encode("utf-8"), file_name="Bioexpert_Action_Plan.md", mime="text/markdown", use_container_width=True)
                _ac3.download_button("🧪 Скачать направление: ПЦР / ИФА", data=("НАПРАВЛЕНИЕ НА ЛАБОРАТОРНЫЕ ИССЛЕДОВАНИЯ (БИОЭКСПЕРТ)\n\n" + _sum_clean).encode("utf-8"), file_name="Bioexpert_Lab_Referral.txt", mime="text/plain", use_container_width=True)
            if r_out.get("mf_ids"):
                st.caption("🔗 Использованные карточки ядра знаний: " + ", ".join(r_out["mf_ids"]))
            try:
                from kb_engine.kb_platform_bridge import query_verified_evidence as _qve_b2c
                _ev_b2c = _qve_b2c(f"{last_pack.get('anamnesis','')} {last_pack.get('organ_sys','')}", species_shard=last_pack.get("shard","cattle"), limit=4)
                if _ev_b2c:
                    with st.expander(f"📚 Подтверждённые факты и протоколы из Единой базы знаний ({len(_ev_b2c)} шт.)", expanded=False):
                        for _it in _ev_b2c:
                            _ap_s = f" | **Протокол:** {_it['actionable_protocol']}" if _it.get("actionable_protocol") else ""
                            st.markdown(f"- **`{_it['mf_id']}`** [Уровень **{_it.get('evidence_grade','C')}**]: {_it['fact_summary']}{_ap_s}")
            except Exception:
                pass
            from kb_engine.concierge_engine import match_concierge_bridge, log_concierge_event
            from auth_rbac import has_access as _ha_c
            _q_comb = f"{last_pack.get('anamnesis', '')} {last_pack.get('macro_desc', '')} {last_pack.get('organ_sys', '')}"
            _br = match_concierge_bridge(_q_comb, _ha_c, lang=_ulang)
            if _br and st.session_state.get("_conc_shown_rule") in (None, _br["rule_id"]):
                if st.session_state.get("_conc_shown_rule") != _br["rule_id"]:
                    st.session_state["_conc_shown_rule"] = _br["rule_id"]
                    log_concierge_event(uname, _br["rule_id"], _br["target_mod"], "shown", _ulang, _q_comb)
                with st.container(border=True):
                    st.markdown(f"**{_tr('conc_bridge_hdr', _ulang)}:** {_br['title']}")
                    st.caption(_br["pitch"])
                    _mod_nav_map = {"mod_colostrum_bank": "🧊 Банк молозива", "mod_colostrum_feeding": "🍼 Выпойка новорождённых телят", "mod_zcm": "🥛 ЗЦМ и кормление телят", "mod_feed_budget": "🌾 Кормовой бюджет стада", "mod_amr": "💊 Антибиотики (EUCAST)", "mod_biochem": "🩸 Биохимия крови КРС", "mod_vac_audit": "💉 Аудит схем вакцинаций", "mod_ration_builder": "🐄 Рационы и аудит КРС", "mod_pbpk": "🧬 ПБФК и сроки ожидания", "mod_inst_registry": "📋 Реестр инструкций"}
                    if _br["has_access"] and _br["target_mod"] in _mod_nav_map:
                        if st.button(_tr("conc_open_btn", _ulang), key=f"copen_{_br['rule_id']}"):
                            log_concierge_event(uname, _br["rule_id"], _br["target_mod"], "clicked_open", _ulang, _q_comb)
                            st.session_state["force_nav_section"] = _mod_nav_map[_br["target_mod"]]
                            st.rerun()
                    elif not _br["has_access"]:
                        if st.button(_tr("conc_req_btn", _ulang), type="primary", key=f"creq_{_br['rule_id']}"):
                            log_concierge_event(uname, _br["rule_id"], _br["target_mod"], "requested_access", _ulang, _q_comb)
                            st.success(_tr("conc_req_ok", _ulang))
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
