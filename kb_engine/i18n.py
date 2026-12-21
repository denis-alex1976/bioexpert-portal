from typing import Dict

SUPPORTED_LANGS: Dict[str, str] = {
    "ru": "🇷🇺 Русский (RU)",
    "en": "🇬🇧 English (EN)",
}

UI_DICT: Dict[str, Dict[str, str]] = {
    "ru": {
        "user_lbl": "Пользователь",
        "lang_lbl": "Язык интерфейса",
        "logout_btn": "Выйти из системы",
        "nav_title": "Выбор модуля системы:",
        "nav_cabinet": "👤 Личный кабинет",
        "nav_col_bank": "🧊 Банк молозива",
        "nav_col_feed": "🍼 Выпойка новорождённых телят",
        "nav_zcm": "🥛 ЗЦМ и кормление телят",
        "nav_feed_bud": "🌾 Кормовой бюджет стада",
        "nav_amr": "💊 Антибиотики (EUCAST)",
        "nav_biochem": "🩸 Биохимия крови КРС",
        "nav_vac": "💉 Аудит схем вакцинаций",
        "nav_ration": "🐄 Рационы и аудит КРС",
        "nav_pbpk": "🧬 ПБФК и сроки ожидания",
        "nav_b2c": "🤖 ИИ-Ассистент «Биоэксперт»",
        "nav_inst": "📋 Реестр инструкций",
        "conc_title": "🤖 ИИ-Ассистент и Консьерж «Биоэксперт»: клиника, патвскрытие и навигация",
        "conc_sub": "Доказательные консультации по ядру [MF-*] с умным подбором профильных модулей и межмодульных связок.",
        "conc_bridge_hdr": "🧭 Рекомендованный инструмент платформы под вашу задачу",
        "conc_open_btn": "➡️ Перейти в модуль",
        "conc_req_btn": "✨ Запросить подключение модуля",
        "conc_req_ok": "✅ Запрос на подключение модуля отправлен администратору! Мы свяжемся с вами.",
    },
    
    "kz": {
        "lang_label": "Интерфейс тілі / Язык",
        "user_badge": "Пайдаланушы",
        "logout": "Шығу",
        "select_mod": "Платформа модулін таңдаңыз:",
        "conc_title": "БИОЭКСПЕРТ: AI-КӨМЕКШІ ЖӘНЕ КЛИНИКАЛЫҚ КОНСЬЕРЖ",
        "conc_sub": "Дәлелді ветеринариялық талдау, патоморфология (фото) және ЕАЭО/МНН хаттамалары",
        "mod_cabinet": "Жеке кабинет",
        "mod_colostrum": "Уыз банкі",
        "mod_calves": "Жаңа туған бұзауларды қоректендіру",
        "mod_mr": "Сүт алмастырғыш (ЗЦМ) және бұзау",
        "mod_budget": "Табынның азық бюджеті",
        "mod_abx": "Антибиотиктер (EUCAST)",
        "mod_biochem": "ІҚМ қан биохимиясы",
        "mod_vac": "Вакцинация сызбаларының аудиті",
        "mod_rations": "ІҚМ рациондары және аудиті",
        "mod_pbpk": "PBPK және күту мерзімдері (MRL)",
        "mod_b2c": "AI-Көмекші «Биоэксперт»",
        "mod_reg": "Нұсқаулықтар тізілімі",
        "mod_admin": "Суперадмин кабинеті",
    },
    "en": {
        "user_lbl": "User",
        "lang_lbl": "Interface language",
        "logout_btn": "Log out",
        "nav_title": "Select platform module:",
        "nav_cabinet": "👤 Client Cabinet",
        "nav_col_bank": "🧊 Colostrum Bank",
        "nav_col_feed": "🍼 Newborn Calf Feeding",
        "nav_zcm": "🥛 Milk Replacer & Calf Nutrition",
        "nav_feed_bud": "🌾 Herd Feed Budget",
        "nav_amr": "💊 Antibiotics (EUCAST)",
        "nav_biochem": "🩸 Cattle Blood Biochemistry",
        "nav_vac": "💉 Vaccination Audit",
        "nav_ration": "🐄 Cattle Rations & Audit",
        "nav_pbpk": "🧬 PBPK & Withdrawal Periods",
        "nav_b2c": "🤖 Bioexpert AI Concierge",
        "nav_inst": "📋 Official Instructions Registry",
        "conc_title": "🤖 Bioexpert AI Assistant & Concierge: Clinical Reasoning & Module Bridges",
        "conc_sub": "Evidence-based veterinary consultations grounded in [MF-*] cards with smart module recommendations.",
        "conc_bridge_hdr": "🧭 Recommended Platform Module for Your Case",
        "conc_open_btn": "➡️ Open Module",
        "conc_req_btn": "✨ Request Module Activation",
        "conc_req_ok": "✅ Activation request sent to Superadmin! Our team will contact you shortly.",
    },
}

def t(key: str, lang: str = "ru") -> str:
    l = lang if lang in UI_DICT else "ru"
    return UI_DICT[l].get(key) or UI_DICT["ru"].get(key) or key

PHRASE_RU_EN: Dict[str, str] = {
        "МОДУЛЬ «БИОЭКСПЕРТ: БАНК МОЛОЗИВА, КАЧЕСТВО И СКЛАДСКОЙ УЧЁТ»": "MODULE «BIOEXPERT: COLOSTRUM BANK, QUALITY & INVENTORY»",
    "Фактический запас в Банке (1-й удой)": "Actual Bank Stock (1st Milking)",
    "Планируемый уровень Банка": "Target Bank Capacity",
    "Хватит на поголовье": "Calf Coverage Capacity",
    "Дефицит / Излишек Банка": "Bank Deficit / Surplus",
    "Обзор ситуации в Банке молозива (% от целевой нормы)": "Colostrum Bank Overview (% of Target)",
    "Сильные стороны (в норме):": "Strengths (Within Norm):",
    "Куда обратить внимание сейчас:": "Areas Requiring Attention:",
    "1. Расчёт потребности по фракциям качества и живая логистика": "1. Quality Fraction Demand & Cold-Chain Logistics",
    "2. Подбор тары (4,0 л + 2,0 л), склад пакетов и раздельные схемы Холодильника / Морозильника": "2. Packaging Selection (4.0 L + 2.0 L) & Fridge/Freezer Inventory",
    "3. Приёмка молозива, контроль качества (% Brix / IgG) и закладка в Банк": "3. Colostrum Intake, Quality Control (% Brix / IgG) & Banking",
    "4. Картотека Банка молозива, разморозка (≤42 °C) и контроль сроков": "4. Colostrum Batch Registry, Thawing (≤42 °C) & Expiry Control",
        "МОДУЛЬ «БИОЭКСПЕРТ: ВЫПОЙКА НОВОРОЖДЁННЫХ ТЕЛЯТ И ФОТОКОНТРОЛЬ»": "MODULE «BIOEXPERT: NEWBORN CALF FEEDING & PHOTO CONTROL»",
    "МОДУЛЬ «БИОЭКСПЕРТ: КОРМОВОЙ БЮДЖЕТ И ЭКОНОМИКА СТАДА»": "MODULE «BIOEXPERT: HERD FEED BUDGET & ECONOMICS»",
    "МОДУЛЬ «БИОЭКСПЕРТ: ПОДБОР АНТИБИОТИКОВ И РЕЗИСТЕНТНОСТЬ (EUCAST)»": "MODULE «BIOEXPERT: ANTIBIOTIC SELECTOR & RESISTANCE (EUCAST)»",
    "МОДУЛЬ «БИОЭКСПЕРТ: БИОХИМИЯ КРОВИ И ДИАГНОСТИКА КОРМЛЕНИЯ»": "MODULE «BIOEXPERT: BLOOD BIOCHEMISTRY & NUTRITIONAL DIAGNOSTICS»",
    "МОДУЛЬ «БИОЭКСПЕРТ: АУДИТ И ОПТИМИЗАЦИЯ СХЕМ ВАКЦИНАЦИЙ КРС»": "MODULE «BIOEXPERT: CATTLE VACCINATION SCHEME AUDIT»",
    "МОДУЛЬ «БИОЭКСПЕРТ: СОСТАВЛЕНИЕ, АУДИТ И ОПТИМИЗАЦИЯ РАЦИОНОВ КРС»": "MODULE «BIOEXPERT: CATTLE RATION FORMULATION & AUDIT»",
    "МОДУЛЬ «БИОЭКСПЕРТ: PBPK И РАСЧЁТ ПДК (MRL)»": "MODULE «BIOEXPERT: PBPK & MRL WITHDRAWAL CALCULATOR»",
    "ЛИЧНЫЙ КАБИНЕТ КЛИЕНТА": "CLIENT CABINET & REPORTS ARCHIVE",
    "БИОЭКСПЕРТ: ЗЦМ И КОРМЛЕНИЕ ТЕЛЯТ": "BIOEXPERT: MILK REPLACER & CALF NUTRITION",
    "БИОЭКСПЕРТ: БАНК МОЛОЗИВА И СКЛАДСКОЙ УЧЁТ": "BIOEXPERT: COLOSTRUM BANK & INVENTORY",
    "БИОЭКСПЕРТ: ВЫПОЙКА НОВОРОЖДЁННЫХ ТЕЛЯТ": "BIOEXPERT: NEWBORN CALF FEEDING",
    "БИОЭКСПЕРТ: КОРМОВОЙ БЮДЖЕТ И ЭКОНОМИКА СТАДА": "BIOEXPERT: HERD FEED BUDGET & ECONOMICS",
    "БИОЭКСПЕРТ: ПОДБОР АНТИБИОТИКОВ (EUCAST)": "BIOEXPERT: ANTIBIOTIC SELECTOR (EUCAST)",
    "БИОЭКСПЕРТ: БИОХИМИЯ КРОВИ КРС": "BIOEXPERT: CATTLE BLOOD BIOCHEMISTRY",
    "БИОЭКСПЕРТ: АУДИТ СХЕМ ВАКЦИНАЦИЙ КРС": "BIOEXPERT: CATTLE VACCINATION AUDIT",
    "БИОЭКСПЕРТ: РАЦИОНЫ И АУДИТ КРС": "BIOEXPERT: CATTLE RATIONS & AUDIT",
    "БИОЭКСПЕРТ: PBPK И РАСЧЁТ ПДК (MRL)": "BIOEXPERT: PBPK & MRL WITHDRAWAL",
    "Развернуть все блоки расчёта и аналитики": "Expand all calculation & analytics blocks",
    "Включить сравнение со вторым вариантом ЗЦМ (ЗЦМ №1 против ЗЦМ №2)": "Enable comparison with second Milk Replacer option (#1 vs #2)",
    "Блок 1. Параметры ЗЦМ": "Block 1. Milk Replacer Parameters",
    "Блок 2. ⚡ Автоподбор и регулировка нормы ввода ЗЦМ (г/л молока)": "Block 2. ⚡ Auto-Tuning Milk Replacer Dosage (g/L milk)",
    "🚀 РАСЧЁТ ОПТИМАЛЬНОЙ НОРМЫ ЗЦМ": "🚀 CALCULATE OPTIMAL DOSAGE",
    "Прогноз с/с* привеса": "Projected ADG",
    "Риск диареи и энтерита": "Diarrhea & Enteritis Risk",
    "СВ* и осмоляльность смеси": "DM* & Osmolality",
    "Себестоимость 1 кг привеса": "Cost per 1 kg Gain",
    "Эффект группы": "Group Economic Effect",
    "📊 ПИТАТЕЛЬНОСТЬ И БАЛАНС": "📊 NUTRITION & BALANCE",
    "💰 ЭКОНОМИКА И СТРУКТУРА ЗАТРАТ": "💰 ECONOMICS & COST STRUCTURE",
    "📈 ПРОГНОЗ РОСТА И ФИЗИОЛОГИЯ": "📈 GROWTH & PHYSIOLOGY FORECAST",
    "📋 ЗАКЛЮЧЕНИЕ И ВЫВОДЫ": "📋 CLINICAL SUMMARY & CONCLUSIONS",
    "Блок 3. 📊 Сводный баланс питания, графики и физиологическая безопасность смеси": "Block 3. 📊 Nutrient Balance, Charts & Physiological Safety",
}

PHRASE_RU_KZ: Dict[str, str] = {"БИОЭКСПЕРТ:": "БИОЭКСПЕРТ:", "Прогноз с/с* привеса": "Тәуліктік өсім болжамы", "Риск диареи и энтерита": "Диарея және энтерит қаупі", "Себестоимость 1 кг привеса": "1 кг өсімнің өзіндік құны", "Эффект группы": "Топтық экономикалық тиімділік"}

def tr_phrase(text: str, lang: str = "ru") -> str:
    if lang not in ("en", "kz") or not isinstance(text, str) or not text:
        return text
    out = text
    src_map = PHRASE_RU_KZ if lang == "kz" else PHRASE_RU_EN
    for ru_s, en_s in src_map.items():
        if ru_s in out:
            out = out.replace(ru_s, en_s)
    return out

def apply_safe_ui_i18n(st_mod, lang: str = "ru") -> None:
    if lang not in ("en", "kz") or getattr(st_mod, "_bio_i18n_wrapped", False):
        return
    st_mod._bio_i18n_wrapped = True
    for fn_name in ("markdown", "subheader", "header", "caption"):
        orig = getattr(st_mod, fn_name)
        def _mk_wrap(f):
            def _w(body, *a, **kw):
                return f(tr_phrase(body, lang) if isinstance(body, str) else body, *a, **kw)
            return _w
        setattr(st_mod, fn_name, _mk_wrap(orig))
    orig_metric = st_mod.metric
    def _w_metric(label, value, delta=None, *a, **kw):
        return orig_metric(tr_phrase(label, lang), tr_phrase(value, lang) if isinstance(value, str) else value, tr_phrase(delta, lang) if isinstance(delta, str) else delta, *a, **kw)
    st_mod.metric = _w_metric
    orig_tabs = st_mod.tabs
    def _w_tabs(tabs_list, *a, **kw):
        return orig_tabs([tr_phrase(x, lang) for x in tabs_list], *a, **kw)
    st_mod.tabs = _w_tabs
