import hashlib
import json
import secrets
import string
from pathlib import Path
from typing import Any, Dict, List, Optional
import streamlit as st

USERS_DB_PATH = Path("users_rbac.json")
BRANDING_DIR = Path("branding_assets")

FEATURE_CATALOG: Dict[str, Dict[str, str]] = {
    # 1. Модули платформы
    "mod_client_cabinet": {"cat": "1. Модули платформы", "label": "Модуль «👤 Личный кабинет клиента (архив отчётов, дашборд, договора)»"},
    "mod_pbpk": {"cat": "1. Модули платформы", "label": "Модуль «Биоэксперт: PBPK и расчёт ПДК (MRL)»"},
    "mod_zcm": {"cat": "1. Модули платформы", "label": "Модуль «Биоэксперт: ЗЦМ и кормление телят»"},
    "mod_feed_budget": {"cat": "1. Модули платформы", "label": "Модуль «Биоэксперт: Кормовой бюджет и экономика стада»"},
    "mod_amr": {"cat": "1. Модули платформы", "label": "Модуль «Биоэксперт: Подбор антибиотиков и резистентность (EUCAST)»"},
    "mod_biochem": {"cat": "1. Модули платформы", "label": "Модуль «Биоэксперт: Биохимия крови и диагностика кормления»"},
    "mod_ration_builder": {"cat": "1. Модули платформы", "label": "Модуль «Биоэксперт: Составление, аудит и оптимизация рационов КРС»"},

    # 2. Оформление и брендирование
    "ui_show_sidebar_logo": {"cat": "2. Оформление и брендирование", "label": "Опция: Логотип в верхней части левой панели"},
    "ui_show_watermark": {"cat": "2. Оформление и брендирование", "label": "Опция: Фоновый водяной знак на основном поле"},

    # 3. Модуль ЗЦМ
    "zcm_block_milk_base": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Основа выпойки (Молоко) — при выключении берётся эталон Экстра"},
    "zcm_func_milk_grade": {"cat": "3. Модуль ЗЦМ", "label": "Функция: Выбор сорта молока (Экстра, Высший, Несортовое, Маститное)"},
    "zcm_func_milk_fat_prot": {"cat": "3. Модуль ЗЦМ", "label": "Функция: Регулировка молока по жиру % и белку %"},
    "zcm_func_refractometer": {"cat": "3. Модуль ЗЦМ", "label": "Функция: Ввод показаний рефрактометра (% Brix)"},
    "zcm_opt_zcm2_compare": {"cat": "3. Модуль ЗЦМ", "label": "Опция: Сравнение двух вариантов ЗЦМ (ЗЦМ №1 vs ЗЦМ №2)"},
    "zcm_func_upload_label": {"cat": "3. Модуль ЗЦМ", "label": "Функция: Загрузка скана / фото этикеток ЗЦМ и комбикорма"},
    "zcm_block_raw_sources": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Сырьевая основа и конструктор компонентов с сохранением"},
    "zcm_block_starter": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Ввод стартерного комбикорма"},
    "zcm_func_starter_builder": {"cat": "3. Модуль ЗЦМ", "label": "Функция: Конструктор сырьевого состава комбикорма (%)"},
    "zcm_block_electrolyte": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Ввод электролитов / регидратантов"},
    "zcm_func_auto_optimize": {"cat": "3. Модуль ЗЦМ", "label": "Функция: Кнопка «РАСЧЁТ» (автоподбор оптимальной дозы ЗЦМ)"},
    "zcm_block_osmolality": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Расчёт и контроль осмоляльности смеси (мОсм/кг)"},
    "zcm_block_syndromes_matrix": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Клинико-физиологическое заключение (12 синдромов и прогноз последствий)"},
    "zcm_block_expert_conclusion": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Сильные стороны, подводные камни и точные рекомендации по коррекции"},
    "zcm_block_full_optimizer": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Авто-оптимизатор всего рациона (идеальные нормы, индекс % и замена сырья)"},
    "zcm_tab_economy": {"cat": "3. Модуль ЗЦМ", "label": "Вкладка: Экономика (BYN/кг привеса, товарность молока, группа)"},
    "zcm_tab_growth_phys": {"cat": "3. Модуль ЗЦМ", "label": "Вкладка: Прогноз роста до 90 дн. и физиология сычуга"},
    "zcm_tab_summary_conclusion": {"cat": "3. Модуль ЗЦМ", "label": "Вкладка: Заключение и выводы (единое управленческое резюме, FCR и чек-лист МТФ)"},
    "zcm_block_dmi_weaning": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Потребность в общем сухом веществе (кг/сут) и готовность к отъёму"},
    "zcm_block_feedroom_memo": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Памятка для кормокухни (навески на группу и расчёт температуры разведения)"},
    "zcm_func_print_report": {"cat": "3. Модуль ЗЦМ", "label": "Функция: Печатный отчёт / протокол консультанта с загрузкой логотипа"},
    "zcm_block_quick_scenarios": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Быстрые полевые сценарии в 1 клик (симулятор ситуаций и автоподбор кормов из базы)"},
    "zcm_func_biosecurity": {"cat": "3. Модуль ЗЦМ", "label": "Опция: Инфекционный фон и биобезопасность площадки (влияние ротации секций и МТФ)"},
    "zcm_func_age_range": {"cat": "3. Модуль ЗЦМ", "label": "Опция: Групповой расчёт по возрастному коридору (от X до Y дней в секции)"},
    "zcm_func_biochem_bridge": {"cat": "3. Модуль ЗЦМ", "label": "Функция: Передача прогноза ЗЦМ в модуль Биохимии крови (лабораторная верификация и динамика)"},
    "zcm_func_fb_bridge": {"cat": "3. Модуль ЗЦМ", "label": "Функция: Передача расчётных норм ЗЦМ и стартера в модуль Кормовой бюджет стада"},
    "zcm_block_ai_validator": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Независимый контур валидации расчётов и промпт-аудит для нейросети (внизу страницы)"},
    "zcm_block_colostrum": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Контроль молозивного периода (% Brix молозива и защита от «иммунной ямы»)"},
    "zcm_block_weaning_schedule": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Пошаговая схема выпойки и плавного отъёма по неделям с экономикой и логотипом"},
    "zcm_block_farm_history": {"cat": "3. Модуль ЗЦМ", "label": "Блок: Журнал аудитов хозяйств («Было → Стало») со сравнением визитов и экономики"},

    # 4. Модуль PBPK
    "pbpk_opt_complex_drug": {"cat": "4. Модуль PBPK", "label": "Опция: Комплексные препараты (выбор 2–4 АДВ одновременно)"},
    "pbpk_block_dairy_milk": {"cat": "4. Модуль PBPK", "label": "Блок: Дойная корова (удой и расчёт браковки молока)"},
    "pbpk_block_regulators": {"cat": "4. Модуль PBPK", "label": "Блок: Выбор юрисдикции ПДК (ЕАЭС, ЕС, Codex, США)"},
    "pbpk_func_manual_pk": {"cat": "4. Модуль PBPK", "label": "Функция: Ручная коррекция ФК-параметров АДВ"},
    "pbpk_tab_physiology": {"cat": "4. Модуль PBPK", "label": "Вкладка: Физиология органов и диаграммы кровотока"},
    "pbpk_tab_monte_carlo": {"cat": "4. Модуль PBPK", "label": "Вкладка: Популяционный расчёт (Монте-Карло и перцентили)"},
    "pbpk_func_export_csv": {"cat": "4. Модуль PBPK", "label": "Функция: Экспорт сводных отчётов в CSV"},

    # 5. Модуль «Кормовой бюджет стада»
    "fb_block_herd_structure": {"cat": "5. Модуль Кормовой бюджет", "label": "Блок: Расчёт структуры поголовья и половозрастных групп"},
    "fb_block_forage_balance": {"cat": "5. Модуль Кормовой бюджет", "label": "Блок: Баланс заготовки объёмистых кормов и страховой фонд"},
    "fb_tab_economy_12m": {"cat": "5. Модуль Кормовой бюджет", "label": "Вкладка: Экономика кормопроизводства на 12 мес. (BYN)"},

    # 6. Модуль «Антибиотики и резистентность (EUCAST)»
    "amr_block_eucast_bp": {"cat": "6. Модуль Антибиотики (EUCAST)", "label": "Блок: Справочник пороговых значений МПК/ЗП (EUCAST)"},
    "amr_func_scheme_select": {"cat": "6. Модуль Антибиотики (EUCAST)", "label": "Функция: Автоподбор антибактериальной схемы по синдрому"},
    "amr_func_pbpk_bridge": {"cat": "6. Модуль Антибиотики (EUCAST)", "label": "Функция: Сквозной переход в PBPK-симулятор браковки"},

    # 7. Модуль «Биохимия крови и диагностика кормления»
    "bio_func_photo_ocr": {"cat": "7. Модуль Биохимия крови", "label": "Функция: Загрузка фото / скана лабораторного бланка крови"},
    "bio_block_syndrome_diag": {"cat": "7. Модуль Биохимия крови", "label": "Блок: Синдромная диагностика метаболических нарушений (С. В. Петровский)"},
    "bio_block_diff_diag": {"cat": "7. Модуль Биохимия крови", "label": "Блок: Дифференциальная диагностика патологий по профилю крови"},
    "bio_func_ration_bridge": {"cat": "7. Модуль Биохимия крови", "label": "Функция: Передача синдромов в модуль коррекции рационов"},

    # 8. Модуль «Составление и аудит рационов КРС»
    "rb_opt_dual_standard": {"cat": "8. Модуль Рационы КРС", "label": "Опция: Переключение стандартов (NASEM 2021 ↔ В. Г. Рядчиков 2014)"},
    "rb_func_upload_photo": {"cat": "8. Модуль Рационы КРС", "label": "Функция: Загрузка фото / скана рационной ведомости и протоколов"},
    "rb_lvl_protein_aa": {"cat": "8. Модуль Рационы КРС", "label": "Уровень 2: Глубокий расчёт белка (РРБ, НРБ, ОБ) и 9 аминокислот"},
    "rb_lvl_minerals_dcad": {"cat": "8. Модуль Рационы КРС", "label": "Уровень 3: Доступные Ca/P, КАБ (DCAD) и микроэлементы"},
    "rb_mode_biochem_fix": {"cat": "8. Модуль Рационы КРС", "label": "Режим 3: Адресная коррекция рациона под биохимию крови"},
    "rb_func_custom_feed": {"cat": "8. Модуль Рационы КРС", "label": "Функция: Конструктор своего корма хозяйства с сохранением в .jsonl"},
    "rb_func_jsonl_io": {"cat": "8. Модуль Рационы КРС", "label": "Функция: Импорт / экспорт файлов базы знаний (.jsonl)"},
}

ALL_FEATURE_KEYS = list(FEATURE_CATALOG.keys())

ROLE_PRESETS: Dict[str, Dict[str, Any]] = {
    "minimum": {
        "title": "🔹 Минимум (Базовый клиент)",
        "desc": "Базовый расчёт дозы ЗЦМ, контроль рефрактометра (% Brix), осмоляльности, стартера, заключения и прогноз роста.",
        "keys": [
            "mod_client_cabinet", "mod_zcm", "ui_show_sidebar_logo", "zcm_block_milk_base", "zcm_func_refractometer",
            "zcm_block_starter", "zcm_func_auto_optimize", "zcm_block_osmolality",
            "zcm_block_syndromes_matrix", "zcm_block_expert_conclusion", "zcm_tab_growth_phys",
        ],
    },
    "optimum": {
        "title": "🟢 Оптимум (Консультант / Зоотехник)",
        "desc": "Оптимальный набор: ЗЦМ, кормовой бюджет, биохимия крови и аудит/составление рационов (NASEM 2021 / Рядчиков).",
        "keys": [
            "mod_client_cabinet", "mod_zcm", "mod_feed_budget", "mod_biochem", "mod_ration_builder",
            "ui_show_sidebar_logo", "ui_show_watermark", "zcm_block_milk_base",
            "zcm_func_milk_grade", "zcm_func_milk_fat_prot", "zcm_func_refractometer",
            "zcm_opt_zcm2_compare", "zcm_func_upload_label", "zcm_block_raw_sources",
            "zcm_block_starter", "zcm_func_starter_builder", "zcm_func_auto_optimize", "zcm_block_osmolality",
            "zcm_block_syndromes_matrix", "zcm_block_expert_conclusion", "zcm_block_full_optimizer",
            "zcm_tab_economy", "zcm_tab_growth_phys", "zcm_tab_summary_conclusion", "zcm_block_dmi_weaning", "zcm_block_feedroom_memo", "zcm_func_print_report",
            "zcm_block_quick_scenarios", "zcm_func_biosecurity", "zcm_func_age_range", "zcm_func_biochem_bridge", "zcm_func_fb_bridge", "zcm_block_ai_validator", "zcm_block_colostrum", "zcm_block_weaning_schedule", "zcm_block_farm_history",
            "fb_block_herd_structure", "fb_block_forage_balance", "fb_tab_economy_12m",
            "bio_func_photo_ocr", "bio_block_syndrome_diag", "bio_func_ration_bridge",
            "rb_opt_dual_standard", "rb_func_upload_photo", "rb_lvl_protein_aa",
            "rb_mode_biochem_fix", "rb_func_custom_feed",
        ],
    },
    "maximum": {
        "title": "🔥 Максимум (Эксперт / Ветеринар / Админ)",
        "desc": "Полный доступ ко всем 6 модулям и всем 42 функциям платформы (включая PBPK, EUCAST, КАБ/DCAD и импорт .jsonl).",
        "keys": list(ALL_FEATURE_KEYS),
    },
}

DEFAULT_ROLE_FEATURES = {
    "superadmin": ALL_FEATURE_KEYS,
    "admin": ROLE_PRESETS["maximum"]["keys"],
    "user": ROLE_PRESETS["optimum"]["keys"],
}

def generate_password(length: int = 10) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))

def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(8)
    digest = hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()
    return f"{salt}${digest}"

def verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, _ = stored_hash.split("$", 1)
    return hash_password(password, salt) == stored_hash

def load_users_db() -> Dict[str, Any]:
    if not USERS_DB_PATH.exists():
        initial_db = {
            "superadmin": {
                "role": "superadmin",
                "full_name": "Главный администратор системы",
                "password_hash": hash_password("superadmin123"),
                "blocked": False,
                "features": list(ALL_FEATURE_KEYS),
                "sidebar_logo": "ЛогоДП.png",
                "watermark_logo": "ЛогоДП.png",
            }
        }
        save_users_db(initial_db)
        return initial_db
    data = json.loads(USERS_DB_PATH.read_text(encoding="utf-8"))
    if "superadmin" in data and set(data["superadmin"].get("features", [])) != set(ALL_FEATURE_KEYS):
        data["superadmin"]["features"] = list(ALL_FEATURE_KEYS)
        save_users_db(data)
    return data

def save_users_db(data: Dict[str, Any]) -> None:
    USERS_DB_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def has_access(feature_key: str) -> bool:
    user = st.session_state.get("auth_user")
    if not user:
        return False
    if user.get("role") == "superadmin":
        return True
    # Пока договор не подписан и не оплачен (и не включён демо-режим), открыт только Личный кабинет и оформление
    if not user.get("contract_paid_active", False):
        if feature_key in ("mod_client_cabinet", "ui_show_sidebar_logo", "ui_show_watermark"):
            return True
        return False
    return feature_key in user.get("features", [])

def require_login() -> Dict[str, Any]:
    users_db = load_users_db()
    _STEALTH_ERR_MSG = (
        "⚠️ **Системная ошибка приложения (Код: ERR_CORE_SESSION_504):** "
        "сбой инициализации рабочего окружения и синхронизации кэша модулей. "
        "Повторите попытку позже или обратитесь в службу технической поддержки."
    )

    from datetime import datetime as _dt_auth
    now_dt = _dt_auth.now()
    today_iso = now_dt.strftime("%Y-%m-%d")

    if "auth_username" in st.session_state:
        uname = st.session_state["auth_username"]
        u_rec = users_db.get(uname)
        exp_d = str(u_rec.get("expires_at", "")).strip() if u_rec else ""
        if u_rec and u_rec.get("stealth_blocked", False) and u_rec.get("role") != "superadmin":
            st.session_state.pop("auth_username", None)
            st.session_state.pop("auth_user", None)
            st.error(_STEALTH_ERR_MSG)
        elif not u_rec or u_rec.get("blocked", False):
            st.session_state.pop("auth_username", None)
            st.session_state.pop("auth_user", None)
            st.error("Ваша учётная запись заблокирована или удалена Суперадмином.")
        elif exp_d and u_rec.get("role") != "superadmin" and today_iso > exp_d:
            st.session_state.pop("auth_username", None)
            st.session_state.pop("auth_user", None)
            st.error(f"Срок действия вашей подписки истёк ({exp_d}). Обратитесь к администратору для продления договора.")
        else:
            last_hb = st.session_state.get("_last_hb_ts", 0.0)
            if (now_dt.timestamp() - last_hb) > 60.0 and st.session_state.get("auth_session_token"):
                users_db[uname]["active_session_token"] = st.session_state["auth_session_token"]
                users_db[uname]["active_session_ping"] = now_dt.isoformat(timespec="seconds")
                save_users_db(users_db)
                st.session_state["_last_hb_ts"] = now_dt.timestamp()
            st.session_state["auth_user"] = {"username": uname, **u_rec}
            return st.session_state["auth_user"]

    st.title("Биоэксперт: Авторизация в системе")
    with st.form("login_form"):
        login_in = st.text_input("Логин").strip()
        pass_in = st.text_input("Пароль", type="password")
        submitted = st.form_submit_button("Войти в систему", type="primary")

    if submitted:
        u_rec = users_db.get(login_in)
        exp_d = str(u_rec.get("expires_at", "")).strip() if u_rec else ""
        busy_another = False
        if u_rec and u_rec.get("role") != "superadmin" and bool(u_rec.get("single_session_lock", True)):
            act_tok = str(u_rec.get("active_session_token", "")).strip()
            ping_str = str(u_rec.get("active_session_ping", "")).strip()
            if act_tok and ping_str:
                try:
                    idle_min = (now_dt - _dt_auth.fromisoformat(ping_str)).total_seconds() / 60.0
                    if idle_min < 25.0:
                        busy_another = True
                except Exception:
                    pass

        if not u_rec:
            st.error("Пользователь с таким логином не найден.")
        elif not verify_password(pass_in, u_rec["password_hash"]):
            st.error("Неверный пароль.")
        elif u_rec.get("stealth_blocked", False) and u_rec.get("role") != "superadmin":
            st.error(_STEALTH_ERR_MSG)
        elif u_rec.get("blocked", False):
            st.error("Доступ запрещён: учётная запись заблокирована.")
        elif exp_d and u_rec.get("role") != "superadmin" and today_iso > exp_d:
            st.error(f"Срок действия подписки по данному аккаунту истёк ({exp_d}). Обратитесь к администратору для продления.")
        elif busy_another:
            st.warning(
                "⚠️ **Учётная запись сейчас уже используется на другом устройстве.**\n\n"
                "Тариф предусматривает 1 одновременное рабочее место. Пожалуйста, дождитесь завершения сеанса коллеги или обратитесь к администратору для подключения дополнительного аккаунта для параллельной работы."
            )
        else:
            new_tok = secrets.token_hex(12)
            users_db[login_in]["active_session_token"] = new_tok
            users_db[login_in]["active_session_ping"] = now_dt.isoformat(timespec="seconds")
            save_users_db(users_db)
            st.session_state["auth_username"] = login_in
            st.session_state["auth_session_token"] = new_tok
            st.session_state["_last_hb_ts"] = now_dt.timestamp()
            st.session_state["auth_user"] = {"username": login_in, **users_db[login_in]}
            st.rerun()
    st.stop()


def render_user_badge_sidebar(current_user: Dict[str, Any]) -> None:
    role_names = {"superadmin": "Суперадмин", "admin": "Администратор", "user": "Пользователь"}
    st.sidebar.markdown(f"**Пользователь:** `{current_user['username']}` ({role_names.get(current_user['role'], current_user['role'])})")
    if st.sidebar.button("Выйти из системы", use_container_width=True):
        udb = load_users_db()
        un = current_user["username"]
        if un in udb:
            udb[un]["active_session_token"] = ""
            udb[un]["active_session_ping"] = ""
            save_users_db(udb)
        st.session_state.pop("auth_username", None)
        st.session_state.pop("auth_session_token", None)
        st.session_state.pop("auth_user", None)
        st.rerun()
    st.sidebar.markdown("---")

def render_superadmin_cabinet() -> None:
    st.markdown("<div class='top-sticky-module-title'>⚙️ Кабинет Суперадмина: Доступ, Прейскурант, Договоры и CRM</div>", unsafe_allow_html=True)
    users_db = load_users_db()
    BRANDING_DIR.mkdir(exist_ok=True)

    sa_tab_users, sa_tab_price, sa_tab_docs, sa_tab_arch = st.tabs([
        "👥 ПОЛЬЗОВАТЕЛИ И ПРАВА",
        "🏷️ ПРЕЙСКУРАНТ, СКИДКИ И НАЛОГИ РБ",
        "⚖️ ДОГОВОРЫ, ПРАВКИ И ЕЖЕМЕСЯЧНЫЕ ПАКЕТЫ",
        "🗂️ АРХИВ ДОКУМЕНТОВ ООО И АНАЛИТИКА",
    ])

    with sa_tab_users:
        col_create, col_manage = st.columns([1, 1.5])
        if True:
            pass

    if True:
        with col_create:
        with st.container(border=True):
            st.subheader("Создать учётную запись")
            new_login = st.text_input("Новый логин (латиницей)", key="sa_new_login").strip()
            new_fullname = st.text_input("ФИО / Организация", key="sa_new_name")
            new_role = st.selectbox("Роль", ["user", "admin"], format_func=lambda r: "Пользователь (user)" if r == "user" else "Администратор (admin)")

            pass_mode = st.radio("Способ задания пароля:", ["Сгенерировать автоматически", "Задать вручную"])
            if pass_mode == "Сгенерировать автоматически":
                if "sa_gen_pass" not in st.session_state or st.button("🔄 Другой пароль"):
                    st.session_state["sa_gen_pass"] = generate_password(10)
                chosen_password = st.text_input("Сгенерированный пароль", value=st.session_state["sa_gen_pass"])
            else:
                chosen_password = st.text_input("Введите пароль вручную", type="password", key="sa_man_pass")

            if st.button("Создать пользователя", type="primary", use_container_width=True):
                if not new_login or " " in new_login:
                    st.error("Укажите корректный логин без пробелов.")
                elif new_login in users_db:
                    st.error(f"Логин '{new_login}' уже существует.")
                elif len(chosen_password) < 4:
                    st.error("Пароль должен содержать минимум 4 символа.")
                else:
                    init_feats = list(dict.fromkeys(["mod_client_cabinet"] + list(DEFAULT_ROLE_FEATURES[new_role])))
                    users_db[new_login] = {
                        "role": new_role,
                        "full_name": new_fullname or new_login,
                        "password_hash": hash_password(chosen_password),
                        "blocked": False,
                        "contract_paid_active": False,
                        "features": init_feats,
                        "sidebar_logo": "ЛогоДП.png",
                        "watermark_logo": "ЛогоДП.png",
                    }
                    save_users_db(users_db)
                    from audit_logger import add_crm_task, upsert_client_profile
                    from doc_workflow_engine import CLIENT_ARCHIVES_DIR
                    (CLIENT_ARCHIVES_DIR / new_login).mkdir(parents=True, exist_ok=True)
                    upsert_client_profile(new_login, {"org_name": new_fullname or new_login})
                    add_crm_task(new_login, new_fullname or new_login, "2026-12-10", "Высокий", "Подписать договор и выставить первый счёт", "Автозадача при регистрации нового клиента")
                    st.success(f"Создан `{new_login}`! Личный кабинет сформирован автоматически (рабочие модули откроются после оплаты/демо). Пароль: `{chosen_password}`")
                    st.session_state.pop("sa_gen_pass", None)

    with col_manage:
        with st.container(border=True):
            st.subheader("Настройка прав, логотипов, блокировки и пароля")
            target_uname = st.selectbox("Выберите учётную запись", list(users_db.keys()))
            t_rec = users_db[target_uname]

            if t_rec["role"] != "superadmin":
                cb1, cb2, cb3 = st.columns(3)
                new_role_edit = cb1.selectbox("Роль", ["user", "admin"], index=0 if t_rec["role"] == "user" else 1, key=f"sa_erole_{target_uname}")
                is_blocked = cb2.checkbox("Заблокировать (явно)", value=bool(t_rec.get("blocked", False)), key=f"sa_blk_{target_uname}")
                if cb3.button("Удалить аккаунт", key=f"sa_del_{target_uname}"):
                    del users_db[target_uname]
                    save_users_db(users_db)
                    st.rerun()
                is_stealth_blocked = st.checkbox(
                    "🕵️ Скрытая блокировка (при входе показывать пользователю системную ошибку программы)",
                    value=bool(t_rec.get("stealth_blocked", False)),
                    key=f"sa_stealth_{target_uname}",
                )
            else:
                new_role_edit, is_blocked, is_stealth_blocked = "superadmin", False, False

            with st.expander("🖼️ Индивидуальный логотип и фоновый рисунок для этого пользователя"):
                up_sb = st.file_uploader("Загрузить логотип для левой панели (PNG/JPG)", type=["png", "jpg", "jpeg"], key=f"up_sb_{target_uname}")
                if up_sb is not None:
                    dest_sb = BRANDING_DIR / f"{target_uname}_sidebar_{up_sb.name}"
                    dest_sb.write_bytes(up_sb.read())
                    users_db[target_uname]["sidebar_logo"] = str(dest_sb)
                    save_users_db(users_db)
                    st.success(f"Логотип панели привязан к `{target_uname}`")

                up_wm = st.file_uploader("Загрузить фоновый водяной знак (PNG/JPG)", type=["png", "jpg", "jpeg"], key=f"up_wm_{target_uname}")
                if up_wm is not None:
                    dest_wm = BRANDING_DIR / f"{target_uname}_watermark_{up_wm.name}"
                    dest_wm.write_bytes(up_wm.read())
                    users_db[target_uname]["watermark_logo"] = str(dest_wm)
                    save_users_db(users_db)
                    st.success(f"Фоновый рисунок привязан к `{target_uname}`")

                st.caption(f"Текущий логотип: `{t_rec.get('sidebar_logo', 'ЛогоДП.png')}` | Фон: `{t_rec.get('watermark_logo', 'ЛогоДП.png')}`")

            with st.expander("🔑 Смена пароля"):
                new_pwd_val = st.text_input("Новый пароль (оставьте пустым для автогенерации)", key="sa_rst_p")
                if st.button("Обновить пароль"):
                    pwd_final = new_pwd_val.strip() if len(new_pwd_val.strip()) >= 4 else generate_password(10)
                    users_db[target_uname]["password_hash"] = hash_password(pwd_final)
                    save_users_db(users_db)
                    st.success(f"Новый пароль для `{target_uname}`: `{pwd_final}`")

            st.markdown("**Быстрый выбор готового набора функций (в один клик):**")
            p_cols = st.columns(3)
            for idx_p, p_code in enumerate(["minimum", "optimum", "maximum"]):
                p_meta = ROLE_PRESETS[p_code]
                with p_cols[idx_p]:
                    if st.button(p_meta["title"], key=f"btn_pr_{target_uname}_{p_code}", use_container_width=True):
                        users_db[target_uname]["features"] = list(p_meta["keys"])
                        save_users_db(users_db)
                        st.rerun()
                    st.caption(p_meta["desc"])
                    with st.expander(f"Перечень опций ({len(p_meta['keys'])} шт.)"):
                        for k_item in p_meta["keys"]:
                            st.markdown(f"- {FEATURE_CATALOG[k_item]['label']}")

            st.markdown("**Ручная настройка отдельных модулей, блоков и опций:**")
            current_feats = set(t_rec.get("features", []))
            updated_feats: List[str] = []
            by_cat: Dict[str, List[str]] = {}
            for f_key, f_meta in FEATURE_CATALOG.items():
                by_cat.setdefault(f_meta["cat"], []).append(f_key)

            for cat_title, keys_in_cat in by_cat.items():
                st.markdown(f"<div style='color:#8b0000; font-weight:700; font-size:1.02rem; margin-top:10px; margin-bottom:4px;'>{cat_title}</div>", unsafe_allow_html=True)
                for f_key in keys_in_cat:
                    if st.checkbox(FEATURE_CATALOG[f_key]["label"], value=(f_key in current_feats), key=f"chk_{target_uname}_{f_key}"):
                        updated_feats.append(f_key)

            st.markdown("**Коммерческие параметры подписки и защита от раздачи логина:**")
            sub_c1, sub_c2 = st.columns(2)
            exp_val_in = sub_c1.text_input(
                "Срок действия доступа (ГГГГ-ММ-ДД, пусто = бессрочно)",
                value=str(t_rec.get("expires_at", "")),
                placeholder="2027-12-31",
                key=f"sa_exp_{target_uname}",
            ).strip()
            single_sess_in = sub_c2.checkbox(
                "🔒 Запретить параллельный вход с 2-х ПК (1 рабочее место)",
                value=bool(t_rec.get("single_session_lock", True)),
                key=f"sa_ssess_{target_uname}",
            )
            paid_act_in = st.checkbox(
                "✅ Договор подписан и оплачен / Демо-режим активен (открыть рабочие модули клиенту)",
                value=bool(t_rec.get("contract_paid_active", False)),
                key=f"sa_paidact_{target_uname}",
            )

            if st.button("💾 Сохранить права доступа, подписку и статус", type="primary", use_container_width=True):
                users_db[target_uname]["role"] = new_role_edit
                users_db[target_uname]["blocked"] = is_blocked
                users_db[target_uname]["stealth_blocked"] = is_stealth_blocked
                users_db[target_uname]["expires_at"] = exp_val_in
                users_db[target_uname]["single_session_lock"] = single_sess_in
                users_db[target_uname]["contract_paid_active"] = paid_act_in
                users_db[target_uname]["features"] = updated_feats
                save_users_db(users_db)
                st.success(f"Настройки для `{target_uname}` сохранены ({len(updated_feats)} из {len(ALL_FEATURE_KEYS)} активны).")
                st.rerun()

    with sa_tab_arch:
      with st.container(border=True):
        st.subheader("📊 Журнал входов и аналитика интереса пользователей (30 последних сессий)")
        from audit_logger import fetch_recent_sessions
        import pandas as pd

        sessions_data = fetch_recent_sessions(limit=30)
        if not sessions_data:
            st.info("Записей входов пока нет. Они появятся автоматически при входе и работе пользователей.")
        else:
            df_log = pd.DataFrame(sessions_data)
            st.dataframe(df_log, use_container_width=True, hide_index=True)

            # Сводная аналитика интереса по модулям
            mod_counts: Dict[str, int] = {}
            for row in sessions_data:
                if row["Использованные модули"] != "—":
                    for m in row["Использованные модули"].split(", "):
                        mod_counts[m] = mod_counts.get(m, 0) + 1
            if mod_counts:
                st.markdown("**Рейтинг востребованности модулей (по последним 30 входам):**")
                df_rank = pd.DataFrame(
                    [{"Модуль платформы": k, "Количество сессий": v} for k, v in sorted(mod_counts.items(), key=lambda x: -x[1])]
                )
                st.dataframe(df_rank, use_container_width=True, hide_index=True)

    with sa_tab_docs:
      with st.container(border=True):
        st.subheader("💼 Коммерческий CRM: Договора, бухгалтерия клиентов и заявки на модули")
        from audit_logger import add_client_contract, fetch_client_contracts, fetch_module_requests, update_module_request_status
        import pandas as pd

        reqs = fetch_module_requests()
        if reqs:
            st.markdown("**📩 Заявки клиентов из Личного кабинета на подключение модулей и мостов:**")
            st.dataframe(pd.DataFrame(reqs), use_container_width=True, hide_index=True)
            rq1, rq2, rq3 = st.columns([2, 1.5, 1])
            sel_rq_id = rq1.selectbox("Выберите заявку:", [r["req_id"] for r in reqs], format_func=lambda i: next(f"{x['created_at']} | {x['org_name']} — {x['requested_item']} [{x['status']}]" for x in reqs if x["req_id"] == i))
            new_rq_st = rq2.selectbox("Новый статус заявки:", ["Новая заявка", "Выставлен счёт", "Подключено", "Отклонено"])
            if rq3.button("Обновить статус", use_container_width=True):
                update_module_request_status(sel_rq_id, new_rq_st)
                st.rerun()

        with st.expander("➕ Зарегистрировать договор, акт или счёт в Личный кабинет клиента"):
            dc1, dc2, dc3 = st.columns(3)
            c_user = dc1.selectbox("Клиент (логин):", list(users_db.keys()), key="crm_c_user")
            c_num = dc2.text_input("Номер договора / счёта:", placeholder="№ 14-БЭ/2026", key="crm_c_num")
            c_unp = dc3.text_input("УНП клиента:", placeholder="190000000", key="crm_c_unp")
            dc4, dc5, dc6 = st.columns(3)
            c_date = dc4.text_input("Дата договора (ГГГГ-ММ-ДД):", value="2026-12-06", key="crm_c_date")
            c_valid = dc5.text_input("Действует до (ГГГГ-ММ-ДД):", value="2027-12-06", key="crm_c_valid")
            c_amt = dc6.number_input("Сумма договора (BYN):", 0.0, 200000.0, 1500.0, 50.0, key="crm_c_amt")
            dc7, dc8 = st.columns(2)
            c_tariff = dc7.text_input("Тариф / Модули:", value="МТФ Стандарт (ЗЦМ + Личный кабинет)", key="crm_c_tar")
            c_paid = dc8.selectbox("Статус оплаты и актов:", ["Оплачен (Акт подписан)", "Оплачен (Ожидает акт)", "Выставлен счёт", "Демо-доступ 14 дн."], key="crm_c_paid")
            c_act = st.text_input("Примечание бухгалтерии (номер акта, платёжки):", key="crm_c_act")
            c_doc = st.file_uploader("Прикрепить скан договора / счёта / акта (PDF, DOCX, XLSX, PNG):", type=["pdf", "docx", "xlsx", "png", "jpg"], key="crm_c_doc")
            if st.button("💾 Добавить договор в Личный кабинет клиента", type="primary"):
                if c_num.strip():
                    saved_doc_p = ""
                    if c_doc is not None:
                        BRANDING_DIR.mkdir(exist_ok=True)
                        dest_doc = BRANDING_DIR / f"doc_{c_user}_{c_doc.name}"
                        dest_doc.write_bytes(c_doc.read())
                        saved_doc_p = str(dest_doc)
                    add_client_contract(c_user, users_db[c_user].get("full_name", c_user), c_unp.strip(), c_num.strip(), c_date.strip(), c_valid.strip(), c_tariff.strip(), c_amt, c_paid, c_act.strip(), saved_doc_p)
                    st.success(f"Договор {c_num} добавлен в Личный кабинет `{c_user}`!")
                    st.rerun()

        all_contracts = fetch_client_contracts()
        if all_contracts:
            st.markdown("**📋 Реестр всех заключённых договоров платформы:**")
            st.dataframe(pd.DataFrame(all_contracts).drop(columns=["contract_id", "doc_file_path"], errors="ignore"), use_container_width=True, hide_index=True)

    with sa_tab_price:
      with st.container(border=True):
        st.subheader("🏷️ Единый Прейскурант № 1, скидки и ручной налоговый калькулятор (РБ)")
        from audit_logger import fetch_client_discounts, fetch_monthly_packages, fetch_price_list, save_client_discount, save_price_list_item
        from doc_workflow_engine import DEFAULT_PRICES_BYN, calculate_client_tariff_breakdown, get_effective_price_list, load_executor_cfg, save_executor_cfg

        ex_cfg = load_executor_cfg()
        plist_cur = get_effective_price_list(fetch_price_list())

        with st.expander("🏢 Реквизиты Исполнителя, система налогообложения и ручная настройка ставок (%)", expanded=False):
            ec1, ec2, ec3 = st.columns([2, 1, 1.5])
            ex_cfg["org_name"] = ec1.text_input("Наименование Исполнителя:", value=ex_cfg.get("org_name", ""))
            ex_cfg["unp"] = ec2.text_input("УНП Исполнителя:", value=ex_cfg.get("unp", ""))
            ex_cfg["director_name"] = ec3.text_input("Директор Исполнителя:", value=ex_cfg.get("director_name", ""))
            ec4, ec5, ec6 = st.columns([2, 1.5, 1])
            ex_cfg["legal_address"] = ec4.text_input("Юр. адрес Исполнителя:", value=ex_cfg.get("legal_address", ""))
            ex_cfg["iban"] = ec5.text_input("IBAN Исполнителя:", value=ex_cfg.get("iban", ""))
            ex_cfg["bic"] = ec6.text_input("БИК банка:", value=ex_cfg.get("bic", ""))
            ex_cfg["bank_name"] = st.text_input("Банк Исполнителя:", value=ex_cfg.get("bank_name", ""))

            tax_lbl = st.radio("Режим налогообложения Исполнителя:", ["УСН без НДС (упрощённая система)", "ОСН с НДС (общая система)"], index=0 if ex_cfg.get("tax_mode") == "USN_NO_VAT" else 1, horizontal=True)
            ex_cfg["tax_mode"] = "USN_NO_VAT" if tax_lbl.startswith("УСН") else "OSN_VAT_20"

            st.markdown("**Ручная настройка процентных ставок налогов и взносов (%):**")
            tx1, tx2, tx3, tx4, tx5 = st.columns(5)
            ex_cfg["usn_rate_pct"] = tx1.number_input("Ставка УСН (%)", 0.0, 30.0, float(ex_cfg.get("usn_rate_pct", 6.0)), 0.5)
            ex_cfg["vat_rate_pct"] = tx2.number_input("Ставка НДС (%)", 0.0, 30.0, float(ex_cfg.get("vat_rate_pct", 20.0)), 1.0)
            ex_cfg["profit_tax_pct"] = tx3.number_input("Налог на прибыль (%)", 0.0, 35.0, float(ex_cfg.get("profit_tax_pct", 20.0)), 1.0)
            ex_cfg["fszn_rate_pct"] = tx4.number_input("ФСЗН + страх. (%)", 0.0, 50.0, float(ex_cfg.get("fszn_rate_pct", 35.2)), 0.1)
            ex_cfg["div_tax_pct"] = tx5.number_input("Налог дивиденды (%)", 0.0, 25.0, float(ex_cfg.get("div_tax_pct", 13.0)), 1.0)
            ex_cfg["director_salary_byn"] = st.number_input("Плановый ФОТ директора/сотрудников в месяц (BYN):", 0.0, 50000.0, float(ex_cfg.get("director_salary_byn", 800.0)), 50.0)

            if st.button("💾 Сохранить реквизиты и налоговые ставки", type="primary", key="sa_save_ex_cfg"):
                save_executor_cfg(ex_cfg)
                st.success("✅ Настройки Исполнителя и процентные ставки сохранены!")
                st.rerun()

        with st.expander("📋 Единый Прейскурант № 1 (базовые цены модулей и мостов без НДС)", expanded=False):
            for ik, imeta in plist_cur.items():
                pc1, pc2, pc3 = st.columns([2.5, 1, 0.8])
                pc1.markdown(f"**{imeta['title']}**")
                new_p = pc2.number_input("База без НДС (BYN/мес)", 0.0, 10000.0, float(imeta["base_price_byn"]), 5.0, key=f"pl_p_{ik}")
                if pc3.button("Сохранить", key=f"pl_btn_{ik}"):
                    save_price_list_item(ik, imeta["item_type"], imeta["title"], new_p)
                    st.rerun()

        with st.expander("🎁 Назначить скидку (Доп. соглашение или Счёт-протокол акционный)", expanded=False):
            sd1, sd2, sd3 = st.columns([1.3, 1.7, 1])
            d_user = sd1.selectbox("Клиент (или для всех):", ["__ALL__"] + list(users_db.keys()), format_func=lambda u: "🌟 Общая акция для всех" if u == "__ALL__" else u, key="sa_d_user")
            d_item = sd2.selectbox("Модуль / Мост:", ["__ALL_ITEMS__"] + list(plist_cur.keys()), format_func=lambda k: "Все модули и мосты" if k == "__ALL_ITEMS__" else plist_cur[k]["title"], key="sa_d_item")
            d_pct = sd3.number_input("Скидка (%):", 1.0, 90.0, 15.0, 1.0, key="sa_d_pct")
            sd4, sd5, sd6 = st.columns(3)
            d_from = sd4.text_input("Действует ОТ (ГГГГ-ММ-ДД):", value="2026-12-01", key="sa_d_from")
            d_to = sd5.text_input("Действует ДО (ГГГГ-ММ-ДД):", value="2027-03-31", key="sa_d_to")
            d_mode = sd6.selectbox("Документ-основание:", ["Доп. соглашение (основной)", "Счёт-протокол (временный/акция)"], key="sa_d_mode")
            d_num = st.text_input("Номер Доп. соглашения / приказа об акции:", value="ДС-1", key="sa_d_num")
            if st.button("✅ Активировать скидку", type="primary", key="sa_d_save"):
                save_client_discount(d_user, d_item, d_pct, d_from.strip(), d_to.strip(), d_mode, d_num.strip())
                st.success("Скидка активирована и автоматически применится при расчёте счетов и договоров!")
                st.rerun()

        with st.expander("🧾 Калькулятор налогов, чистой прибыли и календарь выплат (РБ)", expanded=False):
            all_pkgs = fetch_monthly_packages()
            rev_fact = sum(float(p["invoice_amount"]) for p in all_pkgs if p["paid_confirmed"])
            rev_sim = st.number_input("Выручка за месяц для расчёта (BYN, авто из оплат или вручную):", 0.0, 500000.0, max(rev_fact, 5000.0), 500.0, key="sa_tax_rev")
            sal = float(ex_cfg.get("director_salary_byn", 800.0))
            fszn_amt = round(sal * float(ex_cfg.get("fszn_rate_pct", 35.2)) / 100.0, 2)
            usn_r = float(ex_cfg.get("usn_rate_pct", 6.0))
            vat_r = float(ex_cfg.get("vat_rate_pct", 20.0))
            prof_r = float(ex_cfg.get("profit_tax_pct", 20.0))
            div_r = float(ex_cfg.get("div_tax_pct", 13.0))

            usn_tax = round(rev_sim * usn_r / 100.0, 2)
            profit_before_div_usn = max(0.0, rev_sim - usn_tax - sal - fszn_amt)
            net_hand_usn = round(profit_before_div_usn * (1.0 - div_r / 100.0) + sal * 0.86, 2)

            vat_out = round(rev_sim * vat_r / (100.0 + vat_r), 2)
            prof_tax = round(max(0.0, rev_sim - vat_out - sal - fszn_amt) * prof_r / 100.0, 2)
            net_hand_osn = round(max(0.0, rev_sim - vat_out - sal - fszn_amt - prof_tax) * (1.0 - div_r / 100.0) + sal * 0.86, 2)

            tc1, tc2, tc3 = st.columns(3)
            tc1.metric(f"Налог УСН ({usn_r:.1f}%)", f"{usn_tax:,.2f} BYN".replace(",", " "), f"ФСЗН+страх: {fszn_amt:.2f} BYN")
            tc2.metric("Чистыми на руки (УСН без НДС)", f"{net_hand_usn:,.2f} BYN".replace(",", " "), "С учётом дивидендов и з/п")
            tc3.metric(f"Чистыми на руки (ОСН с НДС {vat_r:.0f}%)", f"{net_hand_osn:,.2f} BYN".replace(",", " "), f"Разница: {net_hand_usn - net_hand_osn:+.2f} BYN")

            st.info(
                "📅 **Календарь обязательных налоговых сроков РБ:**\n"
                "• **Ежемесячно (в день выплаты з/п):** уплата ФСЗН (34% + 1%) и подоходного налога (13%).\n"
                "• **Ежеквартально (декларация до 20-го, уплата до 22-го числа):** за I кв. — до **22 апреля**, за II кв. — до **22 июля**, за III кв. — до **22 октября**, за IV кв. — до **22 января**.\n"
                "• **Рекомендация по переходу на ОСН (с НДС):** пока годовая выручка ниже лимита НК РБ для УСН и клиенты (СПК/ОАО) не требуют входной НДС к вычету, **УСН без НДС экономит вам "
                f"{max(0.0, net_hand_usn - net_hand_osn):.2f} BYN/мес**."
            )

    with sa_tab_docs:
      with st.container(border=True):
        with st.expander("⚖️ Согласование правок договоров клиентов (Принять / Встречная редакция / Отклонить)", expanded=True):
            from audit_logger import add_contract_revision, fetch_contract_revisions, update_contract_revision
            all_revs = fetch_contract_revisions()
            pending_revs = [r for r in all_revs if "На согласовании" in r["status"]]
            if not pending_revs:
                st.info("Договоров с новыми правками от клиентов на согласовании нет.")
            else:
                sel_rv_i = st.selectbox("Выберите договор с правками:", range(len(pending_revs)), format_func=lambda i: f"v{pending_revs[i]['version_num']} | Клиент: {pending_revs[i]['username']} | Договор № {pending_revs[i]['contract_num']}")
                rv_obj = pending_revs[sel_rv_i]
                st.warning(f"**Анализ рисков (юридических, бухгалтерских и финансовых):**\n\n{rv_obj['risk_comments']}")
                st.markdown(rv_obj["diff_html"], unsafe_allow_html=True)
                counter_txt = st.text_area("Комментарий или встречная редакция спорного пункта для клиента:", key=f"sa_cnt_{rv_obj['rev_id']}")
                rc_b1, rc_b2, rc_b3 = st.columns(3)
                if rc_b1.button("✅ Принять правки клиента", key=f"rv_ok_{rv_obj['rev_id']}", use_container_width=True):
                    update_contract_revision(rv_obj["rev_id"], "Принято Исполнителем", counter_txt or "Правки согласованы.")
                    st.rerun()
                if rc_b2.button("✏️ Предложить встречную редакцию", key=f"rv_cnt_{rv_obj['rev_id']}", use_container_width=True):
                    update_contract_revision(rv_obj["rev_id"], "Направлена встречная редакция", counter_txt)
                    add_contract_revision(rv_obj["username"], rv_obj["contract_num"], rv_obj["version_num"] + 1, "Исполнитель (встречная редакция)", "На согласовании клиента", rv_obj["contract_text"], "", "", counter_txt)
                    st.rerun()
                if rc_b3.button("❌ Отклонить (вернуть наш шаблон)", key=f"rv_rej_{rv_obj['rev_id']}", use_container_width=True):
                    update_contract_revision(rv_obj["rev_id"], "Отклонено (действует шаблон Исполнителя)", counter_txt or "Правки не приняты по финансово-бухгалтерским причинам.")
                    st.rerun()

        with st.expander("📦 Ежемесячное закрытие пакетов (Счёт + Акт + Отчёт) и светофор недосдач", expanded=False):
            from audit_logger import fetch_client_profile, upsert_monthly_package
            from doc_workflow_engine import CLIENT_ARCHIVES_DIR, build_invoice_and_act_html
            pk_c1, pk_c2, pk_c3 = st.columns(3)
            pk_user = pk_c1.selectbox("Клиент для закрытия месяца:", [u for u in users_db if u != "superadmin"] or list(users_db.keys()), key="sa_pk_u")
            pk_ym = pk_c2.text_input("Период (ГГГГ-ММ):", value="2026-12", key="sa_pk_ym")
            pk_paid = pk_c3.checkbox("Оплата поступила на р/с", value=True, key="sa_pk_paid")
            if st.button("🚀 Сформировать пакет месяца (Счёт-протокол + Акт) в архив клиента", type="primary", key="sa_pk_gen"):
                c_prof = fetch_client_profile(pk_user)
                u_f = users_db[pk_user].get("features", [])
                t_c = calculate_client_tariff_breakdown(u_f, FEATURE_CATALOG, plist_cur, fetch_client_discounts(pk_user), ex_cfg.get("tax_mode", "USN_NO_VAT"))
                inv_n, act_n, c_n = f"СЧ-{pk_user.upper()}-{pk_ym}", f"АКТ-{pk_user.upper()}-{pk_ym}", f"{pk_user.upper()}-2026"
                arch_d = CLIENT_ARCHIVES_DIR / pk_user / pk_ym
                arch_d.mkdir(parents=True, exist_ok=True)
                inv_p, act_p = arch_d / f"Schet_{pk_ym}.html", arch_d / f"Akt_{pk_ym}.html"
                inv_p.write_text(build_invoice_and_act_html("INVOICE", inv_n, f"{pk_ym}-05", pk_ym, c_n, ex_cfg, c_prof, t_c), encoding="utf-8")
                act_p.write_text(build_invoice_and_act_html("ACT", act_n, f"{pk_ym}-28", pk_ym, c_n, ex_cfg, c_prof, t_c), encoding="utf-8")
                upsert_monthly_package({"username": pk_user, "period_ym": pk_ym, "contract_num": c_n, "invoice_num": inv_n, "invoice_amount": t_c["total_payable"], "paid_confirmed": 1 if pk_paid else 0, "act_num": act_n, "invoice_file_path": str(inv_p), "act_file_path": str(act_p)})
                st.success(f"✅ Пакет за {pk_ym} ({t_c['total_payable']:.2f} BYN) сформирован и размещён в архиве клиента!")
                st.rerun()

            all_p = fetch_monthly_packages()
            if all_p:
                st.dataframe(pd.DataFrame([{"Клиент": p["username"], "Период": p["period_ym"], "Сумма": f"{p['invoice_amount']:.2f} BYN", "Оплата": "✅" if p["paid_confirmed"] else "❌ Нет", "Скан Акта": "✅" if p["act_signed_scan_path"] else "❌ Нет", "Бумажные": "📨 Запрос" if p["paper_requested"] else "ЭДО"} for p in all_p]), use_container_width=True, hide_index=True)

    with sa_tab_arch:
      with st.container(border=True):
        with st.expander("🗂️ Архив документов Исполнителя (Устав, УСН, Прейскурант с автоопределением)", expanded=True):
            from audit_logger import fetch_company_documents, save_company_document
            from doc_workflow_engine import COMPANY_DOCS_DIR, detect_scanned_doc_category
            up_exec_doc = st.file_uploader("Загрузить скан документа ООО (Устав, Свидетельство ЕГР, УСН, Прейскурант):", type=["pdf", "jpg", "jpeg", "png", "docx"], key="sa_up_exdoc")
            if up_exec_doc is not None and st.button("💾 Распознать и сохранить в архив ООО", key="sa_save_exdoc"):
                cat_dir, det_lbl = detect_scanned_doc_category(up_exec_doc.name)
                dest_dir = COMPANY_DOCS_DIR / cat_dir
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest_f = dest_dir / up_exec_doc.name
                dest_f.write_bytes(up_exec_doc.read())
                save_company_document(cat_dir, up_exec_doc.name, str(dest_f), det_lbl)
                st.success(f"✅ Документ распознан как «{det_lbl}» и сохранён в `{dest_f}`!")
                st.rerun()
            ex_docs = fetch_company_documents()
            if ex_docs:
                st.dataframe(pd.DataFrame(ex_docs).drop(columns=["doc_id"], errors="ignore"), use_container_width=True, hide_index=True)