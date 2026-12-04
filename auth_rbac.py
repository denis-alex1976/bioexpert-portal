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
            "mod_zcm", "ui_show_sidebar_logo", "zcm_block_milk_base", "zcm_func_refractometer",
            "zcm_block_starter", "zcm_func_auto_optimize", "zcm_block_osmolality",
            "zcm_block_syndromes_matrix", "zcm_block_expert_conclusion", "zcm_tab_growth_phys",
        ],
    },
    "optimum": {
        "title": "🟢 Оптимум (Консультант / Зоотехник)",
        "desc": "Оптимальный набор: ЗЦМ, кормовой бюджет, биохимия крови и аудит/составление рационов (NASEM 2021 / Рядчиков).",
        "keys": [
            "mod_zcm", "mod_feed_budget", "mod_biochem", "mod_ration_builder",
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
    return feature_key in user.get("features", [])

def require_login() -> Dict[str, Any]:
    users_db = load_users_db()
    _STEALTH_ERR_MSG = (
        "⚠️ **Системная ошибка приложения (Код: ERR_CORE_SESSION_504):** "
        "сбой инициализации рабочего окружения и синхронизации кэша модулей. "
        "Повторите попытку позже или обратитесь в службу технической поддержки."
    )

    if "auth_username" in st.session_state:
        uname = st.session_state["auth_username"]
        u_rec = users_db.get(uname)
        if u_rec and u_rec.get("stealth_blocked", False) and u_rec.get("role") != "superadmin":
            st.session_state.pop("auth_username", None)
            st.session_state.pop("auth_user", None)
            st.error(_STEALTH_ERR_MSG)
        elif not u_rec or u_rec.get("blocked", False):
            st.session_state.pop("auth_username", None)
            st.session_state.pop("auth_user", None)
            st.error("Ваша учётная запись заблокирована или удалена Суперадмином.")
        else:
            st.session_state["auth_user"] = {"username": uname, **u_rec}
            return st.session_state["auth_user"]

    st.title("Биоэксперт: Авторизация в системе")
    with st.form("login_form"):
        login_in = st.text_input("Логин").strip()
        pass_in = st.text_input("Пароль", type="password")
        submitted = st.form_submit_button("Войти в систему", type="primary")

    if submitted:
        u_rec = users_db.get(login_in)
        if not u_rec:
            st.error("Пользователь с таким логином не найден.")
        elif not verify_password(pass_in, u_rec["password_hash"]):
            st.error("Неверный пароль.")
        elif u_rec.get("stealth_blocked", False) and u_rec.get("role") != "superadmin":
            st.error(_STEALTH_ERR_MSG)
        elif u_rec.get("blocked", False):
            st.error("Доступ запрещён: учётная запись заблокирована.")
        else:
            st.session_state["auth_username"] = login_in
            st.session_state["auth_user"] = {"username": login_in, **u_rec}
            st.rerun()
    st.stop()


def render_user_badge_sidebar(current_user: Dict[str, Any]) -> None:
    role_names = {"superadmin": "Суперадмин", "admin": "Администратор", "user": "Пользователь"}
    st.sidebar.markdown(f"**Пользователь:** `{current_user['username']}` ({role_names.get(current_user['role'], current_user['role'])})")
    if st.sidebar.button("Выйти из системы", use_container_width=True):
        st.session_state.pop("auth_username", None)
        st.session_state.pop("auth_user", None)
        st.rerun()
    st.sidebar.markdown("---")

def render_superadmin_cabinet() -> None:
    st.header("Кабинет Суперадмина: Управление доступом, функциями и брендингом")
    users_db = load_users_db()
    BRANDING_DIR.mkdir(exist_ok=True)

    col_create, col_manage = st.columns([1, 1.5])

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
                    users_db[new_login] = {
                        "role": new_role,
                        "full_name": new_fullname or new_login,
                        "password_hash": hash_password(chosen_password),
                        "blocked": False,
                        "features": list(DEFAULT_ROLE_FEATURES[new_role]),
                        "sidebar_logo": "ЛогоДП.png",
                        "watermark_logo": "ЛогоДП.png",
                    }
                    save_users_db(users_db)
                    st.success(f"Создан `{new_login}`! Пароль: `{chosen_password}`")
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

            if st.button("💾 Сохранить права доступа и статус", type="primary", use_container_width=True):
                users_db[target_uname]["role"] = new_role_edit
                users_db[target_uname]["blocked"] = is_blocked
                users_db[target_uname]["stealth_blocked"] = is_stealth_blocked
                users_db[target_uname]["features"] = updated_feats
                save_users_db(users_db)
                st.success(f"Настройки для `{target_uname}` сохранены ({len(updated_feats)} из {len(ALL_FEATURE_KEYS)} активны).")
                st.rerun()

    st.markdown("---")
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