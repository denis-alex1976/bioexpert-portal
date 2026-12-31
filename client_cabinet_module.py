from billing_wallet_engine import fetch_wallet_ledger, get_monthly_wallet_summary, get_wallet_account
import base64
from datetime import datetime
from pathlib import Path
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from audit_logger import (
    add_contract_revision,
    add_crm_task,
    create_module_request,
    fetch_client_contracts,
    fetch_client_discounts,
    fetch_client_profile,
    fetch_client_reports,
    fetch_contract_revisions,
    fetch_crm_tasks,
    fetch_doc_registry,
    fetch_monthly_packages,
    fetch_org_usernames,
    fetch_price_list,
    fetch_user_sessions,
    generate_next_contract_code,
    has_signed_contract_for_invoice,
    upsert_client_profile,
    upsert_doc_registry,
    upsert_monthly_package,
)
from auth_rbac import FEATURE_CATALOG, DEFAULT_ROLE_FEATURES, generate_password, has_access, hash_password, load_users_db, save_users_db
from doc_workflow_engine import (
    CLIENT_ARCHIVES_DIR,
    analyze_contract_redline,
    build_docx_bytes,
    build_invoice_and_act_html,
    build_pdf_bytes,
    render_public_offer_b2c_text,
    calculate_client_tariff_breakdown,
    extract_text_from_uploaded_doc,
    get_effective_price_list,
    load_executor_cfg,
    render_contract_template_text,
)

KPI_OPTIONS_MAP = {
    "reports_30d": "📑 Сформировано отчётов (30 дн.)",
    "econ_30d": "💰 Расчётный эффект (BYN / 30 дн.)",
    "adg_gain": "📈 Средний прирост привеса (г/сут)",
    "sessions_30d": "⏱️ Активность специалистов (сессий)",
    "docs_status": "📄 Закрытие документов (акты/оплата)",
    "active_mods": "🧩 Подключённые модули",
    "risk_drop": "🛡️ Снижение риска диареи (%)",
    "team_users": "👥 Аккаунты специалистов юрлица",
    "contract_term": "📅 Статус договора и пролонгации",
    "open_tasks": "🔔 Открытые задачи по документам",
}


def render_client_cabinet_module() -> None:
    st.markdown("<div class='top-sticky-module-title'>👤 Личный кабинет организации «Биоэксперт»</div>", unsafe_allow_html=True)
    user = st.session_state.get("auth_user", {})
    uname = user.get("username", "user")
    prof = fetch_client_profile(uname)
    org_name = prof.get("org_name") or user.get("full_name", uname)
    unp_cur = str(prof.get("unp", "")).strip()
    org_logins = fetch_org_usernames(uname)
    exec_cfg = load_executor_cfg()

    reports = []
    sessions = []
    for lg in org_logins:
        reports.extend(fetch_client_reports(username=lg, limit=200))
        sessions.extend(fetch_user_sessions(username=lg, limit=200))
    reports.sort(key=lambda x: x["created_at"], reverse=True)
    contracts = fetch_client_contracts(username=uname)
    packages = fetch_monthly_packages(username=uname)
    tasks = [t for t in fetch_crm_tasks(username=uname) if t["status"] == "Открыта"]

    now_dt = datetime.now()
    reps_30d = [r for r in reports if (now_dt - datetime.fromisoformat(r["created_at"].replace(" ", "T"))).days <= 30]
    sess_30d = [s for s in sessions if (now_dt - datetime.fromisoformat(s["login_time"])).days <= 30]
    total_econ_30d = sum(float(r.get("econ_effect_byn", 0.0)) for r in reps_30d)
    total_mins_30d = round(sum(float(s.get("duration_min", 0.0)) for s in sess_30d), 1)
    adg_reps = [r for r in reps_30d if r["adg_after"] > 0]
    avg_adg_30d = round(sum(r["adg_after"] - r["adg_before"] for r in adg_reps) / max(1, len(adg_reps)), 0) if adg_reps else 0
    avg_risk_drop = round(sum(r["risk_before"] - r["risk_after"] for r in adg_reps) / max(1, len(adg_reps)), 1) if adg_reps else 0.0
    active_mods_cnt = sum(1 for k in FEATURE_CATALOG if k.startswith("mod_") and has_access(k))
    unclosed_pkgs = [p for p in packages if not p["paid_confirmed"] or not p["act_signed_scan_path"]]

    ok_inv_gate, _, gate_hint = has_signed_contract_for_invoice(uname)
    if not user.get("contract_paid_active", False) and user.get("role") != "superadmin":
        step_msg = (
            "1️⃣ Заполните реквизиты и контактных лиц во вкладке «✍️ Договор и реквизиты»."
            if not unp_cur else (
                f"2️⃣ {gate_hint} (после получения скана/оплаты откроются рабочие модули и 2 доп. аккаунта)."
                if not ok_inv_gate else "3️⃣ Основание для счёта подтверждено — ожидается поступление оплаты по счёту."
            )
        )
        st.info(f"🧭 **Текущий этап оформления:** {step_msg}")

    with st.expander("⚙️ Настроить витрину KPI-плиток для руководителя (1, 2 или 3 ряда по 5 плиток)", expanded=False):
        chosen_kpis = st.multiselect(
            "Выберите от 5 до 15 показателей (каждые 5 формируют новый ряд):",
            list(KPI_OPTIONS_MAP.keys()),
            default=[k for k in prof.get("kpi_prefs", []) if k in KPI_OPTIONS_MAP] or ["reports_30d", "econ_30d", "adg_gain", "sessions_30d", "docs_status"],
            format_func=lambda k: KPI_OPTIONS_MAP[k],
            max_selections=15,
        )
        if st.button("💾 Сохранить набор KPI-плиток", key="btn_save_kpi_prefs") and len(chosen_kpis) >= 1:
            prof["kpi_prefs"] = chosen_kpis
            upsert_client_profile(uname, prof)
            st.rerun()

    kpi_cards_pool = {
        "reports_30d": ("kpi-ok", "📑 Сформировано отчётов (30 дн.)", f"{len(reps_30d)} шт.", f"Всего в архиве: {len(reports)} шт."),
        "econ_30d": ("kpi-ok", "💰 Расчётный эффект (30 дн.)", f"{total_econ_30d:,.0f} BYN".replace(",", " "), "Суммарно по всем специалистам"),
        "adg_gain": ("kpi-ok", "📈 Средний прирост привеса", f"{avg_adg_30d:+.0f} г/сут", "Оптимизации «Было → Стало»"),
        "sessions_30d": ("kpi-ok", "⏱️ Активность в системе (30 дн.)", f"{len(sess_30d)} сессий", f"Время работы: {total_mins_30d} мин."),
        "docs_status": ("kpi-bad" if unclosed_pkgs else "kpi-ok", "📄 Закрытие документов", f"Открыто: {len(unclosed_pkgs)}" if unclosed_pkgs else "Всё закрыто", f"Пакетов в архиве: {len(packages)}"),
        "active_mods": ("kpi-warn", "🧩 Подключённые модули", f"{active_mods_cnt} из 9", "Настройка во вкладке «Модули»"),
        "team_users": ("kpi-ok", "👥 Аккаунты юрлица", f"{len(org_logins)} из 2", f"УНП: {unp_cur or 'не указан'}"),
        "contract_term": ("kpi-ok" if contracts else "kpi-warn", "📅 Договор и пролонгация", contracts[0]["contract_num"] if contracts else "Не оформлен", f"До {contracts[0]['valid_until']} (автопролонгация)" if contracts else "Требуется заполнить реквизиты"),
        "open_tasks": ("kpi-warn" if tasks else "kpi-ok", "🔔 Незакрытые задачи", f"{len(tasks)} шт.", "Контроль сроков и актов"),
    }
    show_keys = [k for k in prof.get("kpi_prefs", []) if k in kpi_cards_pool] or ["reports_30d", "econ_30d", "adg_gain", "sessions_30d", "docs_status"]
    for row_start in range(0, len(show_keys), 5):
        chunk = show_keys[row_start:row_start + 5]
        cards_html = "".join(
            f"<div class='kpi-card {kpi_cards_pool[k][0]}'><div class='kpi-title'>{kpi_cards_pool[k][1]}</div>"
            f"<div class='kpi-val'>{kpi_cards_pool[k][2]}</div><div class='kpi-sub'>{kpi_cards_pool[k][3]}</div></div>"
            for k in chunk
        )
        st.markdown(f"<div class='kpi-grid-5'>{cards_html}</div>", unsafe_allow_html=True)

    tab_dash, tab_arch, tab_contract, tab_docs, tab_mods = st.tabs([
        "📊 ДАШБОРД И СВОДКА",
        "📁 АРХИВ ОТЧЁТОВ",
        "✍️ ДОГОВОР И РЕКВИЗИТЫ",
        "🧾 СЧЕТА, АКТЫ И ЗАДАЧИ",
        "🧩 МОИ МОДУЛИ",
    ])

    with tab_contract:
        st.subheader("✍️ Карточка организации, контактные лица, шаблон договора РБ и аккаунты сотрудников")
        with st.expander("🏢 1. Реквизиты организации (обязательны все поля для формирования договора)", expanded=(not bool(prof.get("unp")))):
            st.caption("⚠️ Все поля реквизитов ниже являются обязательными для автоматического заполнения и регистрации договора.")
            rc1, rc2, rc3 = st.columns([2, 1, 1.5])
            p_org = rc1.text_input("Полное наименование (СПК, ОАО, ООО) *:", value=prof.get("org_name", org_name), key="lk_p_org")
            p_unp = rc2.text_input("УНП (9 цифр) *:", value=prof.get("unp", ""), key="lk_p_unp")
            p_dir = rc3.text_input("ФИО руководителя полностью *:", value=prof.get("director_name", ""), key="lk_p_dir")

            rc4, rc5, rc6 = st.columns([2, 1, 1])
            p_addr = rc4.text_input("Юридический адрес *:", value=prof.get("legal_address", ""), key="lk_p_addr")
            p_okpo = rc5.text_input("ОКПО (при наличии):", value=prof.get("okpo", ""), key="lk_p_okpo")
            p_phone = rc6.text_input("Телефон / факс *:", value=prof.get("phone_fax", ""), key="lk_p_phone")

            bk1, bk2, bk3, bk4 = st.columns([1.4, 1.2, 1.4, 0.8])
            p_iban = bk1.text_input("Основной р/с (IBAN) *:", value=prof.get("iban", ""), key="lk_p_iban")
            p_bank = bk2.text_input("Наименование банка *:", value=prof.get("bank_name", ""), key="lk_p_bank")
            p_bank_addr = bk3.text_input("Адрес банка *:", value=prof.get("bank_address", ""), key="lk_p_bank_addr")
            p_bic = bk4.text_input("БИК *:", value=prof.get("bic", ""), key="lk_p_bic")
            p_iban2 = st.text_input("Дополнительный расчётный счёт (при наличии):", value=prof.get("iban_2", ""), key="lk_p_iban2")

            rc7, rc8 = st.columns([1.2, 1.8])
            p_srole = rc7.text_input("Должность подписанта *:", value=prof.get("signer_role", "Председатель / Директор"), key="lk_p_srole")
            basis_cur = str(prof.get("director_basis", "Устава"))
            basis_type = rc8.radio("Действует на основании *:", ["Устава", "Доверенности"], index=1 if "доверенност" in basis_cur.lower() else 0, horizontal=True, key="lk_basis_type")
            poa_num = poa_date = ""
            if basis_type == "Доверенности":
                bd1, bd2 = st.columns(2)
                poa_num = bd1.text_input("Номер доверенности *:", value=prof.get("poa_num", ""), placeholder="№ 14", key="lk_poa_num")
                poa_date = bd2.text_input("Дата доверенности *:", value=prof.get("poa_date", "10.01.2026"), key="lk_poa_date")
                p_basis = f"Доверенности {poa_num.strip()} от {poa_date.strip()}"
            else:
                p_basis = "Устава"

            p_emails = st.text_input("E-mail адреса для рассылки счетов, актов и отчётов (через запятую) *:", value=prof.get("emails", ""), placeholder="buh@farm.by, direktor@farm.by", key="lk_p_emails")

            st.markdown("**👥 Контактные лица организации и сотрудники с аккаунтами (обязательны все 4 поля в каждой строке):**")
            c_rows = list(prof.get("contacts_list") or [{"fio": p_dir or "", "role": "Руководитель / Ответственный", "phone": p_phone, "email": ""}])
            edited_contacts = st.data_editor(pd.DataFrame(c_rows).rename(columns={"fio": "ФИО полностью *", "role": "Должность *", "phone": "Телефон *", "email": "E-mail *"}), num_rows="dynamic", use_container_width=True, key="lk_contacts_editor")

            if st.button("💾 Проверить и сохранить реквизиты и контактных лиц", type="primary", key="lk_save_prof"):
                req_fields = [p_org, p_unp, p_dir, p_addr, p_phone, p_iban, p_bank, p_bank_addr, p_bic, p_srole, p_emails]
                clean_contacts, contacts_ok = [], True
                for _, row in edited_contacts.iterrows():
                    f_v, r_v, ph_v, em_v = [str(row.get(k, "")).strip() for k in ("ФИО полностью *", "Должность *", "Телефон *", "E-mail *")]
                    if any([f_v, r_v, ph_v, em_v]):
                        if not all([f_v, r_v, ph_v, em_v]): contacts_ok = False
                        clean_contacts.append({"fio": f_v, "role": r_v, "phone": ph_v, "email": em_v})
                if not all(str(x).strip() for x in req_fields) or not clean_contacts or not contacts_ok or (basis_type == "Доверенности" and not poa_num.strip()):
                    st.error("⚠️ Заполните ВСЕ обязательные поля реквизитов, адрес банка, доверенность и все 4 колонки по каждому контактному лицу!")
                else:
                    prof.update({"org_name": p_org.strip(), "unp": p_unp.strip(), "okpo": p_okpo.strip(), "phone_fax": p_phone.strip(), "director_name": p_dir.strip(), "signer_role": p_srole.strip(), "legal_address": p_addr.strip(), "iban": p_iban.strip(), "iban_2": p_iban2.strip(), "bank_name": p_bank.strip(), "bank_address": p_bank_addr.strip(), "bic": p_bic.strip(), "director_basis": p_basis, "poa_num": poa_num.strip(), "poa_date": poa_date.strip(), "emails": p_emails.strip(), "contacts_list": clean_contacts})
                    upsert_client_profile(uname, prof)
                    st.success("✅ Все реквизиты и контакты сохранены и объединены по УНП организации!")
                    st.rerun()

        org_code_lbl = f"К-{unp_cur}" if unp_cur else f"К-{uname.upper()}"
        coded_accs = [f"`{org_code_lbl}-А{idx+1:02d}` ({x})" for idx, x in enumerate(org_logins)]
        with st.expander(f"👥 2. Аккаунты специалистов юрлица (Код предприятия: {org_code_lbl} | {len(org_logins)} из 2 базовых)", expanded=False):
            st.caption("Базовый тариф включает 2 штатных аккаунта специалистов юрлица с общим УНП и архивом. Дополнительные аккаунты подключаются за доп. плату по Прейскуранту (100 BYN/мес, по стартовой акции −50% = 50 BYN/мес).")
            st.markdown("**Зарегистрированные аккаунты организации:** " + ", ".join(coded_accs))
            if not user.get("contract_paid_active", False) and user.get("role") != "superadmin":
                st.info("🔒 Создание 2-го штатного аккаунта откроется автоматически после подтверждения договора и оплаты.")
            elif len(org_logins) >= 2:
                st.success("✅ Созданы все 2 штатных аккаунта по базовому договору юрлица.")
                if st.button("➕ Запросить дополнительный аккаунт специалиста (+1 рабочее место сверх 2-х)", key="lk_req_extra_seat"):
                    create_module_request(uname, org_name, "Дополнительный аккаунт специалиста юрлица (сверх 2-х базовых)", f"Код предприятия: {org_code_lbl}, текущих аккаунтов: {len(org_logins)}")
                    st.success("✅ Заявка на дополнительный аккаунт отправлена Исполнителю!")
            else:
                tc1, tc2, tc3 = st.columns(3)
                sub_fio = tc1.text_input("ФИО специалиста полностью *:", key="sub_u_fio")
                sub_pos = tc2.text_input("Должность *:", placeholder="Главный ветврач", key="sub_u_pos")
                sub_log = tc3.text_input("Логин (латиницей) *:", placeholder="voshod_vet", key="sub_u_log").strip()
                tc4, tc5 = st.columns(2)
                sub_ph = tc4.text_input("Телефон *:", key="sub_u_ph")
                sub_em = tc5.text_input("E-mail *:", key="sub_u_em")
                if st.button("➕ Создать аккаунт специалиста юрлица", type="primary", key="btn_add_sub_u"):
                    udb = load_users_db()
                    if not all([sub_fio.strip(), sub_pos.strip(), sub_log, sub_ph.strip(), sub_em.strip()]) or " " in sub_log:
                        st.error("⚠️ Заполните все поля специалиста без пробелов в логине!")
                    elif sub_log in udb:
                        st.error("Такой логин уже занят.")
                    else:
                        new_p = generate_password(10)
                        udb[sub_log] = {
                            "role": "user", "full_name": f"{sub_fio.strip()} ({sub_pos.strip()})",
                            "password_hash": hash_password(new_p), "blocked": False,
                            "contract_paid_active": True, "expires_at": user.get("expires_at", ""),
                            "features": list(user.get("features", [])),
                            "sidebar_logo": user.get("sidebar_logo", "ЛогоДП.png"),
                            "watermark_logo": user.get("watermark_logo", "ЛогоДП.png"),
                        }
                        save_users_db(udb)
                        c_list_upd = list(prof.get("contacts_list") or [])
                        c_list_upd.append({"fio": sub_fio.strip(), "role": sub_pos.strip(), "phone": sub_ph.strip(), "email": sub_em.strip()})
                        prof["contacts_list"] = c_list_upd
                        upsert_client_profile(sub_log, prof)
                        st.success(f"✅ Создан аккаунт `{sub_log}` для **{sub_fio}**! Пароль для входа: `{new_p}`")

        st.markdown("#### 📄 3. Шаблон договора РБ (рамочный, с отсылкой на Прейскурант № 1 и автопролонгацией)")
        c_kind = st.radio("Вид договора:", ["Годовой (с автопролонгацией)", "Разовый"], horizontal=True, key="lk_ckind")
        c_num_str = contracts[0]["contract_num"] if contracts else generate_next_contract_code(unp_cur, uname)
        c_date_str = contracts[0]["contract_date"] if contracts else datetime.now().strftime("%Y-%m-%d")
        c_valid_str = (contracts[0]["valid_until"] if contracts else user.get("expires_at")) or f"{datetime.now().year + 1}-12-31"

        base_contract_txt = render_contract_template_text(c_num_str, c_date_str, "Годовой" if "Годовой" in c_kind else "Разовый", c_valid_str, exec_cfg, prof)
        blank_contract_txt = render_contract_template_text("БЭ-2026/000000000-001", "«___» _________ 2026 г.", "Годовой", "31.12.2027", exec_cfg, {})

        with st.expander("👁️ Посмотреть текст шаблона договора прямо на экране", expanded=False):
            view_mode = st.radio("Режим просмотра:", ["Заполненный по вашим реквизитам", "Пустой эталонный бланк для ознакомления"], horizontal=True, key="lk_cview_mode")
            st.text_area("Текст договора:", value=base_contract_txt if view_mode.startswith("Заполненный") else blank_contract_txt, height=340, key="lk_cview_area")

        dc_b1, dc_b2, dc_b3, dc_b4 = st.columns(4)
        dc_b1.download_button("📥 Договор Word (.docx)", data=build_docx_bytes(f"Договор № {c_num_str}", base_contract_txt), file_name=f"Dogovor_{c_num_str.replace('/', '_')}.docx", type="primary", use_container_width=True)
        dc_b2.download_button("📄 Договор PDF (.pdf)", data=build_pdf_bytes(f"Договор № {c_num_str}", base_contract_txt), file_name=f"Dogovor_{c_num_str.replace('/', '_')}.pdf", mime="application/pdf", use_container_width=True)
        html_c_print = f"<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'></head><body style='font-family:Arial;margin:28px;white-space:pre-wrap;line-height:1.45;'>{base_contract_txt}</body></html>"
        dc_b3.download_button("🖨️ Печать (HTML)", data=html_c_print.encode("utf-8"), file_name=f"Dogovor_{c_num_str.replace('/', '_')}.html", mime="text/html", use_container_width=True)
        dc_b4.download_button("📄 Пустой бланк (.pdf)", data=build_pdf_bytes("Шаблон Договора", blank_contract_txt), file_name="Shablon_Dogovora.pdf", mime="application/pdf", use_container_width=True)

        dup_c1, dup_c2 = st.columns([2, 1])
        dup_mail = dup_c1.text_input("E-mail для отправки / дублирования договора:", value=prof.get("emails", ""), key="lk_dup_mail")
        if dup_c2.button("📨 Зафиксировать отправку / продублировать", key="lk_dup_btn", use_container_width=True) and dup_mail.strip():
            t_iso = datetime.now().strftime("%Y-%m-%d")
            upsert_doc_registry({"username": uname, "org_name": org_name, "unp": unp_cur, "doc_type": "Договор", "doc_num": c_num_str, "doc_date": t_iso, "sent_at": t_iso, "sent_emails": dup_mail.strip(), "edo_status": "Отправлен на согласование, ожидается скан", "paper_status": "Ожидается оригинал почтой", "copies_count": 2})
            st.success(f"✅ Договор № {c_num_str} зафиксирован как отправленный {t_iso} на адрес {dup_mail.strip()}!")
            st.rerun()

        if contracts:
            st.markdown("**📋 Реестр договоров вашей организации:**")
            st.dataframe(pd.DataFrame([{"№ Договора": c["contract_num"], "Дата": c["contract_date"], "Действует до": c["valid_until"], "Условия": "Годовой (автопролонгация)", "Статус": c["paid_status"]} for c in contracts]), use_container_width=True, hide_index=True)

        st.markdown("#### 📤 4. Загрузка подписанного скана договора ИЛИ договора с вашими правками")
        up_c_file = st.file_uploader("Загрузите скан договора (PDF/JPG/PNG), контейнер ЭЦП (.p7s/.sig) или правки (.docx):", type=["pdf", "jpg", "jpeg", "png", "docx", "p7s", "sig"], key="lk_up_contract")
        if up_c_file is not None and st.button("📨 Отправить документ Исполнителю", key="lk_send_contract"):
            arch_dir = CLIENT_ARCHIVES_DIR / uname / datetime.now().strftime("%Y-%m")
            arch_dir.mkdir(parents=True, exist_ok=True)
            f_bytes = up_c_file.read()
            saved_p = arch_dir / f"Contract_{up_c_file.name}"
            saved_p.write_bytes(f_bytes)
            revs = fetch_contract_revisions(uname)
            next_v = len(revs) + 1
            if up_c_file.name.lower().endswith(".docx"):
                ed_txt = extract_text_from_uploaded_doc(f_bytes, up_c_file.name)
                diff_h, r_comm = analyze_contract_redline(base_contract_txt, ed_txt)
                add_contract_revision(uname, c_num_str, next_v, "Клиент (правки)", "На согласовании Суперадмина", ed_txt, diff_h, r_comm, "", str(saved_p))
                add_crm_task(uname, org_name, datetime.now().strftime("%Y-%m-%d"), "Высокий", f"Согласовать правки к договору № {c_num_str} (v{next_v})", r_comm)
                st.success("✅ Файл с правками проанализирован и отправлен Суперадмину на согласование!")
            else:
                add_contract_revision(uname, c_num_str, next_v, "Клиент (скан)", "Подписан клиентом (проверка оплаты)", base_contract_txt, "", "Загружен подписанный скан договора.", "", str(saved_p))
                add_crm_task(uname, org_name, datetime.now().strftime("%Y-%m-%d"), "Высокий", f"Проверить подписанный договор № {c_num_str} и оплату", f"Файл: {saved_p.name}")
                st.success("✅ Подписанный скан договора загружен в архив и передан на проверку!")
            st.rerun()

        revs_list = fetch_contract_revisions(uname)
        if revs_list:
            st.markdown("#### 📜 История версий и согласования договора")
            for rv in revs_list:
                with st.expander(f"Версия v{rv['version_num']} от {rv['created_at']} ({rv['author_side']}) — Статус: {rv['status']}"):
                    if rv.get("admin_reply"):
                        st.info(f"💬 Ответ / редакция Исполнителя: {rv['admin_reply']}")
                    if rv.get("diff_html"):
                        st.markdown(rv["diff_html"], unsafe_allow_html=True)

    with tab_dash:
        st.subheader("📊 Аналитика работы и автоматическая сводка для руководителя")
        period_choice = st.radio("Период сводки:", ["За 7 дней (неделя)", "За 30 дней (месяц)"], horizontal=True)
        days_win = 7 if "7" in period_choice else 30
        win_reps = [r for r in reports if (now_dt - datetime.fromisoformat(r["created_at"].replace(" ", "T"))).days <= days_win]
        win_sess = [s for s in sessions if (now_dt - datetime.fromisoformat(s["login_time"])).days <= days_win]
        win_econ = sum(float(r.get("econ_effect_byn", 0.0)) for r in win_reps)
        if win_reps:
            df_chart = pd.DataFrame(win_reps[::-1])
            fig = go.Figure(go.Bar(x=df_chart["created_at"], y=df_chart["econ_effect_byn"], marker_color="#16a34a"))
            fig.update_layout(title=f"Экономический эффект по отчётам ({period_choice})", yaxis_title="BYN", height=290)
            st.plotly_chart(fig, use_container_width=True)
        rows_trs = "".join(f"<tr><td>{r['created_at']}</td><td>{r['module_name']}</td><td>{r['farm_name']}</td><td>{r['report_title']}</td><td><b>{r['econ_effect_byn']:+.2f} BYN</b></td></tr>" for r in win_reps) or "<tr><td colspan='5'>Расчёты за период не сохранялись.</td></tr>"
        sum_html = f"<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'></head><body style='font-family:Arial;margin:24px;'><h2>ОТЧЁТ ОБ АКТИВНОСТИ И ПОЛУЧЕННОЙ ВЫГОДЕ ({org_name}, {period_choice})</h2><p>Сессий: <b>{len(win_sess)}</b> | Отчётов: <b>{len(win_reps)}</b> | Эффект: <b>{win_econ:+.2f} BYN</b></p><table border='1' cellspacing='0' cellpadding='6' width='100%'><tr><th>Дата</th><th>Модуль</th><th>Объект</th><th>Отчёт</th><th>Выгода</th></tr>{rows_trs}</table></body></html>"
        st.download_button("📥 Скачать сводный отчёт для директора (HTML / PDF)", data=sum_html.encode("utf-8"), file_name=f"Svodka_{uname}_{days_win}d.html", mime="text/html", type="primary")

    with tab_arch:
        st.subheader("📁 Архив сформированных отчётов и протоколов")
        if not reports:
            st.info("Архив отчётов пока пуст.")
        else:
            st.dataframe(pd.DataFrame([{"Дата": r["created_at"], "Специалист": r["username"], "Модуль": r["module_name"], "Объект": r["farm_name"], "Отчёт": r["report_title"], "Эффект": f"{r['econ_effect_byn']:+.2f} BYN"} for r in reports]), use_container_width=True, hide_index=True)
            sel_i = st.selectbox("Скачать документ из архива:", range(len(reports)), format_func=lambda i: f"{reports[i]['created_at']} — {reports[i]['report_title']}")
            if reports[sel_i].get("html_content"):
                st.download_button("📥 Скачать / Печать (HTML / PDF)", data=reports[sel_i]["html_content"].encode("utf-8"), file_name=f"Report_{reports[sel_i]['report_id']}.html", mime="text/html")

    with tab_docs:
        st.subheader("🧾 Ежемесячные счета, акты выполненных работ и Реестр документов")
        w_acc = get_wallet_account(uname)
        with st.container(border=True):
            wc1, wc2, wc3 = st.columns([1.2, 1.3, 1.5])
            wc1.metric("💳 Баланс кошелька (BYN)", f"{w_acc['balance_byn']:.2f}", f"Доступно: {w_acc['available_byn']:.2f} BYN")
            top_amt = wc2.number_input("Сумма пополнения (BYN):", min_value=10.0, max_value=50000.0, value=100.0, step=10.0, key="lk_w_topup_amt")
            inv_n = f"СЧ-{datetime.now().strftime('%y%m%d-%H%M')}"
            t_calc = {"total_payable": round(float(top_amt), 2), "total_vat": 0.0, "lines": [{"title": "Авансовое пополнение кошелька платформы «Биоэксперт»", "included_options": w_acc["wallet_key"], "discount_info": "Без скидки", "price_after_disc_no_vat": round(float(top_amt), 2), "vat_byn": 0.0, "final_byn": round(float(top_amt), 2)}]}
            inv_h, _ = build_invoice_and_act_html("INVOICE", inv_n, datetime.now().strftime("%d.%m.%Y"), datetime.now().strftime("%Y-%m"), c_num_str, exec_cfg, prof, t_calc)
            wc2.download_button("📄 Счёт на пополнение (HTML/PDF)", data=inv_h.encode("utf-8"), file_name=f"Schet_Popolnenie_{inv_n}.html", mime="text/html", use_container_width=True)
            sel_ym = wc3.text_input("Период для Единоличного ПУД (ГГГГ-ММ):", value=datetime.now().strftime("%Y-%m"), key="lk_w_ym")
            m_sum = get_monthly_wallet_summary(uname, sel_ym)
            act_lines = [{"title": f"Услуги модуля {x['module_code'] or 'platform'} ({x['ops_cnt']} опер.)", "included_options": f"Период {sel_ym}", "discount_info": "По факту списания", "price_after_disc_no_vat": x["spent_byn"], "vat_byn": 0.0, "final_byn": x["spent_byn"]} for x in m_sum["items"]] or [{"title": "Информационно-аналитические услуги «Биоэксперт»", "included_options": f"Период {sel_ym}", "discount_info": "—", "price_after_disc_no_vat": 0.0, "vat_byn": 0.0, "final_byn": 0.0}]
            act_h, _ = build_invoice_and_act_html("SOLE_ACT", f"ПУД-{sel_ym.replace('-','')}", datetime.now().strftime("%d.%m.%Y"), sel_ym, c_num_str, exec_cfg, prof, {"total_payable": m_sum["total_spent_byn"], "total_vat": 0.0, "lines": act_lines})
            wc3.download_button(f"📥 Единоличный Акт № 13 ({m_sum['total_spent_byn']:.2f} BYN)", data=act_h.encode("utf-8"), file_name=f"Edinolichny_Act_{sel_ym}.html", mime="text/html", use_container_width=True)
            w_rows = fetch_wallet_ledger(uname, limit=15)
            if w_rows:
                with st.expander(f"📜 История операций кошелька ({w_acc['wallet_key']} | {len(w_rows)} послед.)", expanded=False):
                    st.dataframe(pd.DataFrame([{"Дата": r["ts"], "Операция": r["op_type"], "Сумма BYN": f"{r['amount_byn']:+.2f}", "Остаток BYN": f"{r['balance_after']:.2f}", "Модуль": r["module_code"] or "—", "Примечание": r["note"]} for r in w_rows]), use_container_width=True, hide_index=True)
        org_reg = fetch_doc_registry(uname)
        if org_reg:
            st.markdown("**📑 Реестр всех документов организации (ЭДО и бумажные оригиналы):**")
            st.dataframe(pd.DataFrame([{"Документ": r["doc_type"], "№": r["doc_num"], "Дата": r["doc_date"], "Отправлен на e-mail": r["sent_emails"] or "—", "Статус ЭДО (скан)": r["edo_status"], "Бумажный оригинал": r["paper_status"], "Экз.": r["copies_count"], "Трек почты": r["postal_track"] or "—"} for r in org_reg]), use_container_width=True, hide_index=True)
        if tasks:
            st.markdown("**🔔 Активные задачи и напоминания по документам:**")
            st.dataframe(pd.DataFrame([{"Срок": t["due_date"], "Приоритет": t["priority"], "Задача": t["title"], "Детали": t["details"]} for t in tasks]), use_container_width=True, hide_index=True)
        if not packages:
            st.info("Ежемесячные пакеты документов (Счёт-протокол, Акт и Отчёт об услугах) появятся здесь после активации договора.")
        else:
            st.dataframe(pd.DataFrame([{"Период": p["period_ym"], "Счёт №": p["invoice_num"] or "—", "Сумма (BYN)": f"{p['invoice_amount']:.2f}", "Оплата": "✅ Оплачен" if p["paid_confirmed"] else "⏳ Ожидает", "Акт №": p["act_num"] or "—", "Скан Акта": "✅ Загружен" if p["act_signed_scan_path"] else "❌ Нет", "Оригиналы": "📦 Отправлены" if p["paper_sent_note"] else ("📨 Запрошены" if p["paper_requested"] else "ЭДО (по запросу)")} for p in packages]), use_container_width=True, hide_index=True)
            sel_pkg_i = st.selectbox("Выберите период:", range(len(packages)), format_func=lambda i: f"Период {packages[i]['period_ym']} (Счёт № {packages[i]['invoice_num']})")
            cur_pkg = packages[sel_pkg_i]
            pk1, pk2, pk3 = st.columns(3)
            if cur_pkg.get("invoice_file_path") and Path(cur_pkg["invoice_file_path"]).exists():
                pk1.download_button("📥 Скачать Счёт-протокол (PDF/HTML)", data=Path(cur_pkg["invoice_file_path"]).read_bytes(), file_name=Path(cur_pkg["invoice_file_path"]).name, use_container_width=True)
            if cur_pkg.get("act_file_path") and Path(cur_pkg["act_file_path"]).exists():
                pk2.download_button("📥 Скачать Акт оказанных услуг (PDF/HTML)", data=Path(cur_pkg["act_file_path"]).read_bytes(), file_name=Path(cur_pkg["act_file_path"]).name, use_container_width=True)
            if not cur_pkg.get("paper_requested") and pk3.button("📮 Запросить оригиналы почтой", key=f"req_pap_{cur_pkg['pkg_id']}", use_container_width=True):
                cur_pkg["paper_requested"] = 1
                upsert_monthly_package(cur_pkg)
                add_crm_task(uname, org_name, datetime.now().strftime("%Y-%m-%d"), "Обычный", f"Отправить почтой оригиналы за {cur_pkg['period_ym']}", f"Адрес: {prof.get('legal_address')}")
                st.rerun()
            up_act_scan = st.file_uploader(f"Загрузить подписанный скан Акта или ЭЦП (.p7s/.sig) за {cur_pkg['period_ym']}:", type=["pdf", "jpg", "jpeg", "png", "p7s", "sig"], key=f"up_act_{cur_pkg['pkg_id']}")
            if up_act_scan is not None and st.button("💾 Прикрепить подписанный Акт", key=f"btn_act_{cur_pkg['pkg_id']}"):
                arch_d = CLIENT_ARCHIVES_DIR / uname / cur_pkg["period_ym"]
                arch_d.mkdir(parents=True, exist_ok=True)
                act_p = arch_d / f"Signed_Act_{cur_pkg['period_ym']}_{up_act_scan.name}"
                act_p.write_bytes(up_act_scan.read())
                cur_pkg["act_signed_scan_path"] = str(act_p)
                upsert_monthly_package(cur_pkg)
                st.rerun()

    with tab_mods:
        st.subheader("🧩 Подключённые модули и межмодульные мосты")
        MOD_SHOWCASE = [
            ("mod_zcm", "🥛 ЗЦМ и кормление телят", "Аудит выпойки, осмоляльность, 12 синдромов, оптимизатор «Было → Стало», регламент отъёма и прогноз молока 1-й лактации."),
            ("mod_biochem", "🩸 Биохимия крови КРС", "Синдромная диагностика метаболизма, биохимическая интерпретация показателей крови и контроль динамики по возрастам."),
            ("mod_feed_budget", "🌾 Кормовой бюджет стада", "Расчёт годовой потребности стада в кормах, структуре посевных площадей, заготовке сенажа/силоса и бюджете закупок."),
            ("mod_ration_builder", "🐄 Рационы и аудит КРС", "Составление и оптимизация рационов дойных и сухостойных коров по стандартам NASEM (2021) и В. Г. Рядчикова."),
            ("mod_amr", "💊 Антибиотики (EUCAST)", "Подбор антибактериальной терапии с учётом пороговых значений МПК (EUCAST) и профилактика резистентности."),
            ("mod_pbpk", "🧬 PBPK (РВРК) и сроки ожидания", "Фармакокинетическое моделирование остатков ветпрепаратов в молоке и мясе по стандартам ЕАЭС, ЕС, Codex и FDA."),
        ]
        for m_key, m_title, m_desc in MOD_SHOWCASE:
            is_on = has_access(m_key)
            with st.container(border=True):
                mc1, mc2 = st.columns([3, 1])
                mc1.markdown(f"**{m_title}** — {'🟢 **ПОДКЛЮЧЁН**' if is_on else '🔒 **ДОСТУПЕН К ПОДКЛЮЧЕНИЮ**'}")
                mc1.caption(m_desc)
                if not is_on and mc2.button("📩 Запросить подключение", key=f"req_mod_{m_key}", use_container_width=True):
                    create_module_request(uname, org_name, f"Подключение модуля: {m_title}", "Запрос из Личного кабинета")
                    st.success("Заявка отправлена администратору!")