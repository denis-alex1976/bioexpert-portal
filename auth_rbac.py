
class _ReqResp:
    def __init__(self, r): self._r = r; self.status = r.status_code
    def read(self): return self._r.content
    def __enter__(self): return self
    def __exit__(self, *a): self._r.close()

def _requests_urlopen(req, timeout=55):
    import requests
    hdrs = dict(req.header_items()) if hasattr(req, "header_items") else {}
    hdrs.setdefault("User-Agent", "BioExpertPortal/1.0")
    if getattr(req, "data", None) is not None:
        r = requests.post(req.full_url, data=req.data, headers=hdrs, timeout=timeout)
    else:
        r = requests.get(req.full_url, headers=hdrs, timeout=timeout)
    r.raise_for_status()
    return _ReqResp(r)

import time
from datetime import datetime, timedelta
import re
import hashlib
import json
import secrets
import string
from pathlib import Path
from typing import Any, Dict, List, Optional
import streamlit as st
from pilot_kb_lab import (
    KC_DIR,
    calibrate_digital_twin_benchmark_with_reasoner,
    deduplicate_semantic_kb,
    extract_pages_from_uploaded_doc,
    fetch_deepseek_account_balance,
    format_text_with_abbr_tooltips,
    generate_literature_recommendations_for_gap,
    get_total_token_ledger_summary,
    load_deepseek_api_key,
    load_pilot_kb,
    load_recommended_sources_backlog,
    prescan_document_value_and_cost,
    estimate_backlog_generation_cost,
    generate_cards_from_mandatory_backlog,
    get_kb_maintenance_state,
    revalidate_backlog_standards,
    run_deepseek_multithreaded_extraction,
    save_env_key_locally,
    save_verified_cards_to_kb,
    search_pilot_kb,
    toggle_recommended_source_status,
    verify_all_yellow_cards_batch,
    verify_yellow_card_with_reasoner,
)

USERS_DB_PATH = Path("users_rbac.json")
BRANDING_DIR = Path("branding_assets")

FEATURE_CATALOG: Dict[str, Dict[str, str]] = {
    "mod_b2c_assistant": {"label": "🤖 Модуль: ИИ-Ассистент «Биоэксперт» (клиника, фото и кейсы)", "cat": "Модули платформы"},
    # 1. Модули платформы
    "mod_client_cabinet": {"cat": "1. Модули платформы", "label": "Модуль «👤 Личный кабинет клиента (архив отчётов, дашборд, договора)»"},
    "lk_func_kpi": {"cat": "1.1 Опции Личного кабинета", "label": "Функция ЛК: Показатели работы и экономический эффект (KPI)"},
    "lk_func_contract": {"cat": "1.1 Опции Личного кабинета", "label": "Функция ЛК: Карточка реквизитов, Договор и Скидки"},
    "lk_func_subusers": {"cat": "1.1 Опции Личного кабинета", "label": "Функция ЛК: Управление аккаунтами юрлица (до 2-х базовых)"},
    "lk_func_docs": {"cat": "1.1 Опции Личного кабинета", "label": "Функция ЛК: Счета, Акты и Реестр документов"},
    "lk_func_archive": {"cat": "1.1 Опции Личного кабинета", "label": "Функция ЛК: Архив расчётных отчётов"},
    "kb_show_commercial_brands": {"cat": "1.1 Опции Личного кабинета", "label": "Опция БЗ: Показывать коммерческие названия препаратов (торговые марки)"},
    "mod_colostrum_bank": {"cat": "1. Модули платформы", "label": "Модуль «🧊 Биоэксперт: Банк молозива, качество и складской учёт»"},
    "mod_colostrum_feeding": {"cat": "1. Модули платформы", "label": "Модуль «🍼 Биоэксперт: Выпойка новорождённых телят и фотоконтроль»"},
    "mod_pbpk": {"cat": "1. Модули платформы", "label": "Модуль «🧬 Биоэксперт: PBPK и расчёт ПДК (MRL)»"},
    "mod_zcm": {"cat": "1. Модули платформы", "label": "Модуль «🥛 Биоэксперт: ЗЦМ и кормление телят»"},
    "mod_feed_budget": {"cat": "1. Модули платформы", "label": "Модуль «🌾 Биоэксперт: Кормовой бюджет и экономика стада»"},
    "mod_amr": {"cat": "1. Модули платформы", "label": "Модуль «💊 Биоэксперт: Подбор антибиотиков и резистентность (EUCAST)»"},
    "mod_biochem": {"cat": "1. Модули платформы", "label": "Модуль «🩸 Биоэксперт: Биохимия крови и диагностика кормления»"},
    "mod_vac_audit": {"cat": "1. Модули платформы", "label": "Модуль «💉 Биоэксперт: Аудит и оптимизация схем вакцинаций КРС»"},
    "mod_inst_registry": {"cat": "1. Модули платформы", "label": "Модуль «📋 Биоэксперт: Реестр официальных инструкций»"},
    "mod_ration_builder": {"cat": "1. Модули платформы", "label": "Модуль «🐄 Биоэксперт: Составление, аудит и оптимизация рационов КРС»"},
    "mod_b2c_assistant": {"cat": "1. Модули платформы", "label": "Модуль «🤖 Биоэксперт: Виртуальный ИИ-Ассистент (клиника, фото и кейсы)»"},

    # 2. Оформление и брендирование
    "ui_show_sidebar_logo": {"cat": "2. Оформление и брендирование", "label": "Опция: Логотип в верхней части левой панели"},
    "lab_opt_ref_choice": {"cat": "5. Кабинет лаборатории (Биохимия)", "label": "Опция Лаб: Выбор источника референсов (свои / общие / база)"},
    "lab_opt_auto_summary": {"cat": "5. Кабинет лаборатории (Биохимия)", "label": "Опция Лаб: Автоматическое формирование резюме по протоколу"},
    "lab_opt_full_interp": {"cat": "5. Кабинет лаборатории (Биохимия)", "label": "Опция Лаб: Полная биохимическая интерпретация протокола"},
    "lab_opt_client_db": {"cat": "5. Кабинет лаборатории (Биохимия)", "label": "Опция Лаб: Ведение собственной базы заказчиков"},
    "lab_opt_multi_profiles": {"cat": "5. Кабинет лаборатории (Биохимия)", "label": "Опция Лаб: Создание множественных профилей исследований"},
    "lab_opt_custom_groups": {"cat": "5. Кабинет лаборатории (Биохимия)", "label": "Опция Лаб: Редактирование и добавление технологических групп"},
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
    "bio_block_syndrome_diag": {"cat": "7. Модуль Биохимия крови", "label": "Блок: Синдромная диагностика метаболических нарушений"},
    "bio_block_diff_diag": {"cat": "7. Модуль Биохимия крови", "label": "Блок: Дифференциальная диагностика патологий по профилю крови"},
    "bio_func_ration_bridge": {"cat": "7. Модуль Биохимия крови", "label": "Функция: Передача синдромов в модуль коррекции рационов"},
    "bio_block_task_order": {"cat": "7. Модуль Биохимия крови", "label": "Блок: Обоснованное задание на биохимию крови и расчёт выборки (Контур 2)"},
    "bio_block_doubt_matrix": {"cat": "7. Модуль Биохимия крови", "label": "Блок: Матрица сомнения, правила исключения и дифференциальные альтернативы"},
    "bio_block_expert_cases": {"cat": "7. Модуль Биохимия крови", "label": "Блок: Аналогичные клинические случаи из базы прецедентов РБ и научная база"},
    "bio_block_bmdb_ref": {"cat": "7. Модуль Биохимия крови", "label": "Блок: Справочник метаболомных эталонов крови КРС (BMDB)"},
    "bio_func_export": {"cat": "7. Модуль Биохимия крови", "label": "Функция: Экспорт заключения в Word (.docx), PDF (.pdf), печать и ЛК"},
        "bio_block_lab_gateway": {"module": "biochem", "label": "????: ??????? ??????????? (?????? CSV ???????????, ????????? ?????? ?? ??????? ? ?????????????)", "default": False, "tiers": ["Maximum"]},
    "bio_func_lab_tpl_select": "Лаборатория: выбор шаблона бланка протокола",
    "bio_func_lab_tpl_clone": "Лаборатория: изменение / клонирование шаблона под другой вид животных",
    "bio_func_lab_tpl_upload": "Лаборатория: загрузка нового шаблона (Excel + JSON)",
    "bio_func_lab_header_fields": "Лаборатория: заполнение полей шапки и реквизитов протокола",
    "bio_func_lab_input_mode": "Лаборатория: выбор источника ввода (CSV / Ручной ввод)",
    "bio_func_lab_profiles": "Лаборатория: выбор показателей и библиотека профилей (на аккаунт/юрлицо)",
    "bio_func_lab_custom_groups": "Лаборатория: библиотека пользовательских групп и референсов (на аккаунт/юрлицо)",
    "bio_func_lab_template_gen": {"module": "biochem", "label": "?????: ????????? ?????????? Excel-????????? ?? ??????? ? ?????????? JSON-?????????", "default": False, "tiers": ["Maximum"]},
    "bio_func_pop_stats": {"module": "biochem", "label": "?????: ?????????? ?????? ?????????? ? ????????? ? ???????????? ???????? ? ????? ???????", "default": True, "tiers": ["Standard", "Pro", "Maximum"]},
    "bio_block_kb_upload": {"cat": "7. Модуль Биохимия крови", "label": "Блок: Загрузка пар Протокол + Интерпретация эксперта (Контур 1)"},

    # 8. Модуль «Составление и аудит рационов КРС»
    "rb_opt_dual_standard": {"cat": "8. Модуль Рационы КРС", "label": "Опция: Переключение стандартов (NASEM 2021 ↔ В. Г. Рядчиков 2014)"},
    "rb_func_upload_photo": {"cat": "8. Модуль Рационы КРС", "label": "Функция: Загрузка фото / скана рационной ведомости и протоколов"},
    "rb_lvl_protein_aa": {"cat": "8. Модуль Рационы КРС", "label": "Уровень 2: Глубокий расчёт белка (РРБ, НРБ, ОБ) и 9 аминокислот"},
    "rb_lvl_minerals_dcad": {"cat": "8. Модуль Рационы КРС", "label": "Уровень 3: Доступные Ca/P, КАБ (DCAD) и микроэлементы"},
    "rb_mode_biochem_fix": {"cat": "8. Модуль Рационы КРС", "label": "Режим 3: Адресная коррекция рациона под биохимию крови"},
    "rb_func_custom_feed": {"cat": "8. Модуль Рационы КРС", "label": "Функция: Конструктор своего корма хозяйства с сохранением в .jsonl"},
    "rb_func_jsonl_io": {"cat": "8. Модуль Рационы КРС", "label": "Функция: Импорт / экспорт файлов базы знаний (.jsonl)"},

    # 9. Модуль «Банк молозива»
    "cb_block_plan_calc": {"cat": "9. Модуль Банк молозива", "label": "Блок: Расчёт потребности Банка, длительности периода и дефицита"},
    "cb_block_containers": {"cat": "9. Модуль Банк молозива", "label": "Блок: Справочник и складской учёт используемой тары"},
    "cb_block_intake": {"cat": "9. Модуль Банк молозива", "label": "Блок: Приёмка молозива, контроль % Brix / IgG и печать бирки"},
    "cb_block_registry": {"cat": "9. Модуль Банк молозива", "label": "Блок: Картотека Банка и разморозка с контролем ≤ 42 °C"},
    "cb_func_dry_cow_alert": {"cat": "9. Модуль Банк молозива", "label": "Функция: Аналитика качества по донорам и сигнал о сухостое"},

    # 10. Модуль «Выпойка новорождённых телят»
    "cf_block_new_calf": {"cat": "10. Модуль Выпойка новорождённых телят", "label": "Блок: Регистрация телёнка и расчёт пошаговой схемы на период"},
    "cf_block_protocol_exec": {"cat": "10. Модуль Выпойка новорождённых телят", "label": "Блок: Пошаговая инструкция, таймеры и фотофиксация выпойки"},
    "cf_block_fpt_refractometer": {"cat": "10. Модуль Выпойка новорождённых телят", "label": "Блок: Контроль пассивного иммунитета в 24–48 ч (FPT)"},
    "cf_block_staff_kpi": {"cat": "10. Модуль Выпойка новорождённых телят", "label": "Блок: KPI-рейтинг ответственности смен и телятниц"},
    "cf_func_zcm_bridge": {"cat": "10. Модуль Выпойка новорождённых телят", "label": "Функция: Передача профиля молозивного периода в модуль ЗЦМ"},

    # 11. Модуль «Аудит схем вакцинаций КРС»
    "vac_block_colostrum_mda": {"cat": "11. Модуль Аудит схем вакцинаций", "label": "Блок: Профиль молозива (IgG) и расчёт колостральной блокады (MDA)"},
    "vac_opt_conservative": {"cat": "11. Модуль Аудит схем вакцинаций", "label": "Опция: Режим консерватора (строго по официальным инструкциям Tier 1)"},
    "vac_block_economy": {"cat": "11. Модуль Аудит схем вакцинаций", "label": "Блок: Экономический расчёт потерь и эффекта корректировки (BYN)"},
    "vac_block_lab_plan": {"cat": "11. Модуль Аудит схем вакцинаций", "label": "Блок: План ИФА-контроля иммунитета и ПЦР-скрининга возбудителей"},
    "vac_func_archive_export": {"cat": "11. Модуль Аудит схем вакцинаций", "label": "Функция: Обезличенный архив версий схем и экспорт протокола"},

    # 12. Модуль «Реестр официальных инструкций»
    "inst_func_tier2": {"cat": "12. Модуль Реестр официальных инструкций", "label": "Функция: Глубокое научное обогащение Tier 2 по возбудителю / ДВ"},
    "inst_func_hybrid_search": {"cat": "12. Модуль Реестр официальных инструкций", "label": "Функция: Гибридный поиск (FTS5 + 384-dim) по базе инструкций"},
    "inst_block_inspector": {"cat": "12. Модуль Реестр официальных инструкций", "label": "Блок: Инспектор полной карточки инструкции (Tier 1 + Tier 2)"},

    # 13. Модуль «Виртуальный ИИ-Ассистент «Биоэксперт»»
    "ai_func_macro_signs": {"cat": "13. Модуль ИИ-Ассистент «Биоэксперт»", "label": "Функция: Поиск по макроскопическим признакам патвскрытия"},
    "ai_block_sources_cite": {"cat": "13. Модуль ИИ-Ассистент «Биоэксперт»", "label": "Блок: Доказательные ссылки на карточки MF-* и первоисточники"},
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
            "bio_block_task_order", "bio_func_photo_ocr", "bio_block_syndrome_diag", "bio_block_diff_diag", "bio_block_doubt_matrix", "bio_func_ration_bridge", "bio_func_export",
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


def _render_instructions_registry_ui():
    with st.expander("💊 Реестр официальных инструкций (Вакцины / Ветпрепараты / Кормовые добавки)", expanded=False):
        import os, hashlib, subprocess, sys, importlib.util
        from kb_engine.kb_storage import ensure_jobs_schema
        _icx = ensure_jobs_schema()
        _sp_cnt = dict(_icx.execute("SELECT species_shard, COUNT(*) FROM product_instructions GROUP BY species_shard").fetchall())
        _ca = sum(_sp_cnt.values())
        st.info(f"📊 **Мультивидовой реестр инструкций (всего: {_ca}):** 🐄 КРС: **{_sp_cnt.get('cattle', 0)}** | 🐖 Свиньи: **{_sp_cnt.get('swine', 0)}** | 🐓 Птица: **{_sp_cnt.get('poultry', 0)}** | 🐑 МРС: **{_sp_cnt.get('small_ruminants', 0)}** | 🐎 Лошади: **{_sp_cnt.get('equine', 0)}** | 🐾 МДЖ/Общие: **{_sp_cnt.get('pets', 0) + _sp_cnt.get('general', 0)}**")
        _ij = _icx.execute("SELECT * FROM jobs WHERE job_id LIKE ? AND status IN (?,?,?,?,?) ORDER BY started_at DESC LIMIT 1", ('INST_BATCH_%', 'running', 'queued', 'paused', 'failed', 'done')).fetchone()
        if _ij:
            _ist = _ij["status"]; _icv = int(_ij["cur_vol"] or 0); _itv = max(1, int(_ij["tot_vols"] or 1))
            _c1, _c2 = st.columns([4, 1])
            if _ist in ("running", "queued"):
                _c1.info(f"⚙️ **Фоновый воркер инструкций:** {_ij['step_text']}")
                if _c2.button("⏹️ Остановить", key="istop_" + _ij["job_id"]):
                    _icx.execute("UPDATE jobs SET status=? WHERE job_id=?", ("paused", _ij["job_id"])); _icx.commit(); st.rerun()
            elif _ist == 'done':
                _c1.success(f"✅ **Пакет инструкций завершён ({_icv}/{_itv}):** все результаты сохранены в реестр")
                if _c2.button("✖️ Скрыть отчёт", key="icls_" + _ij['job_id']):
                    _icx.execute("UPDATE jobs SET status='archived' WHERE job_id=?", (_ij['job_id'],)); _icx.commit(); st.rerun()
            else:
                _c1.warning(f"⏸️ **Пакет инструкций на паузе ({_icv}/{_itv}):** можно продолжить после перерыва")
                if _c2.button("▶️ Продолжить", type="primary", key="ires_" + _ij["job_id"]):
                    _icx.execute("UPDATE jobs SET status=?, heartbeat_at=? WHERE job_id=?", ("queued", time.time(), _ij["job_id"])); _icx.commit()
                    subprocess.Popen([sys.executable, "-m", "kb_engine.inst_worker"], cwd=os.path.dirname(os.path.abspath(__file__)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08004000); st.rerun()
            st.progress(min(1.0, _icv / _itv))
            if _ij["log_json"]: st.markdown("\n\n".join(json.loads(_ij["log_json"])))
            if _ist in ("running", "queued"):
                _el_m = round((datetime.now() - datetime.fromisoformat(_ij["started_at"])).total_seconds() / 60.0, 2)
                st.caption(f"⏱️ Прошло: {_el_m:.2f} мин | Автообновление шагов каждые 2.5 сек...")
                time.sleep(2.5); st.rerun()
        _s1, _s2 = st.columns([2, 2])
        _icat = _s1.selectbox("Категория группы", ["auto", "vaccine", "vet_drug", "feed_additive"], format_func=lambda x: {"auto": "🤖 Автоопределение (смешанная пачка)", "vaccine": "💉 Вакцина", "vet_drug": "💊 Ветпрепарат", "feed_additive": "🌾 Кормовая добавка"}[x], key="inst_cat_sel")
        _it2 = _s2.checkbox("🧬 Глубокая аналитика возбудителя/ДВ (Tier 2)", value=True, key="inst_t2_chk")
        _busy = bool(_ij and _ij["status"] in ("running", "queued"))
        _iups = None if _busy else st.file_uploader("Загрузить одну или пачку инструкций (PDF, DOCX, TXT, JPG/PNG):", type=["pdf", "docx", "txt", "jpg", "png"], accept_multiple_files=True, key=f"inst_file_up_{st.session_state.get('_inst_up_ver', 0)}")
        if _iups:
            _sig = (tuple((u.name, u.size) for u in _iups), bool(_it2))
            if st.session_state.get("_inst_xr_sig") != _sig:
                _sp_i = importlib.util.spec_from_file_location("instruction_parser", os.path.join(os.path.dirname(os.path.abspath(__file__)), "kb_engine", "instruction_parser.py"))
                _md_i = importlib.util.module_from_spec(_sp_i); _sp_i.loader.exec_module(_md_i)
                _xt = []; _nq = []; _tm = 0.0; _tud = 0.0; _tuo = 0.0
                _xpb = st.progress(0.0, text=f"🔍 Предварительный рентген пачки (0/{len(_iups)})...")
                for _xi, _uf in enumerate(_iups, 1):
                    _xpb.progress(_xi / len(_iups), text=f"🔍 Рентген пачки [{_xi}/{len(_iups)}]: чтение {_uf.name}...")
                    _fb = _uf.getvalue(); _pgs = extract_pages_from_uploaded_doc(_uf)
                    _rt = chr(10).join([p.get("text", "") for p in _pgs])
                    _gname = _md_i.guess_trade_name_from_text(_rt, _uf.name)
                    _ex = _md_i.find_existing_instruction(_icx, _rt, _uf.name)
                    if _ex:
                        _xt.append({"Файл": _uf.name, "Распознанный препарат": _ex[1], "Статус": f"✅ В базе ({_ex[0]})", "Стр.": len(_pgs), "OCR %": 0, "Мин": 0.0, "Днём USD/BYN": "0 / 0", "Льгота USD/BYN": "0 / 0"})
                    else:
                        _xr = _md_i.probe_instruction_xray(_fb, _uf.name, use_tier2=_it2); _mn = round(_xr["est_sec"] / 60.0, 2)
                        _tm += _mn; _tud += _xr["usd_day"]; _tuo += _xr["usd_off"]; _nq.append((_uf.name, _fb))
                        _xt.append({"Файл": _uf.name, "Распознанный препарат": _gname, "Статус": "🆕 Новый", "Стр.": _xr["pages"], "OCR %": _xr["ocr_pct"], "Мин": _mn, "Днём USD/BYN": f"{_xr['usd_day']:.4f} / {_xr['byn_day']:.3f}", "Льгота USD/BYN": f"{_xr['usd_off']:.4f} / {_xr['byn_off']:.3f}"})
                _xpb.empty()
                st.session_state["_inst_xr_sig"] = _sig
                st.session_state["_inst_xr_data"] = (_xt, _nq, _tm, _tud, _tuo)
            _xt, _nq, _tm, _tud, _tuo = st.session_state["_inst_xr_data"]
            if st.button("🧹 Очистить окно загрузки", key="btn_clr_inst_up"):
                st.session_state["_inst_up_ver"] = st.session_state.get("_inst_up_ver", 0) + 1
                st.session_state.pop("_inst_xr_sig", None)
                st.rerun()
            st.dataframe(_xt, use_container_width=True)
            from kb_engine.deepseek_pricing import estimate_batch_cache_economics, render_pricing_memo_markdown
            _iec = estimate_batch_cache_economics(max(1, len(_nq)) * (2 if _it2 else 1), 320, 1500, 900 if _it2 else 550)
            st.info(f"📊 **Итого новых ({len(_nq)} из {len(_iups)}):** ⏱️ ~{round(_tm, 1)} мин | Батчей: **{_iec['batches']}** | Доля Cache Hit ($0.028/1M): **{_iec['hit_pct']}%** | К оплате с кэшем: **~{_iec['with_cache_usd']:.3f} USD (~{_iec['with_cache_byn']:.2f} BYN)** | Экономия на кэше: **~{_iec['saved_usd']:.3f} USD (~{_iec['saved_byn']:.2f} BYN, -{_iec['save_pct']}%)**")
            if _nq and st.button(f"🚀 Запустить в фоне ({len(_nq)} шт.)", type="primary", key="btn_inst_bg"):
                _bid = "INST_BATCH_" + datetime.now().strftime("%y%m%d_%H%M%S")
                _bd = Path("backups/_inst_queue") / _bid; _bd.mkdir(parents=True, exist_ok=True); _fl = []
                for _fn, _fb in _nq:
                    _fp = _bd / _fn; _fp.write_bytes(_fb); _fl.append({"name": _fn, "path": str(_fp)})
                _icx.execute("INSERT INTO jobs (job_id, file_path, file_name, file_hash, source_name, targets_json, status, cur_vol, tot_vols, step_text, started_at, updated_at, heartbeat_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (_bid, str(_bd), f"Пакет инструкций ({len(_fl)} шт.)", _bid, _icat, json.dumps({"files": _fl, "category": _icat, "tier2": _it2}, ensure_ascii=False), "queued", 0, len(_fl), "В очереди...", datetime.now().isoformat(), datetime.now().isoformat(), time.time()))
                _icx.commit()
                st.session_state.pop("_inst_xr_sig", None)
                st.session_state["_inst_up_ver"] = st.session_state.get("_inst_up_ver", 0) + 1
                subprocess.Popen([sys.executable, "-m", "kb_engine.inst_worker"], cwd=os.path.dirname(os.path.abspath(__file__)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08004000)
                st.rerun()
        _paused_t2 = _icx.execute("SELECT job_id, step_text FROM jobs WHERE job_id LIKE 'INST_BATCH_T2_%' AND status='paused' ORDER BY updated_at DESC LIMIT 1").fetchone()
        if _paused_t2 and not st.session_state.get("_t2_snoozed"):
            _pc1, _pc2, _pc3 = st.columns([3.5, 1.3, 1.0])
            _pc1.warning(f"⏸️ **Незавершённая актуализация Tier 2 v2.0:** {_paused_t2[1]}")
            if _pc2.button("▶️ Продолжить", type="primary", key="btn_t2_resume_top", use_container_width=True):
                _icx.execute("UPDATE jobs SET status='queued', updated_at=?, heartbeat_at=? WHERE job_id=?", (datetime.now().isoformat(), time.time(), _paused_t2[0]))
                _icx.commit()
                subprocess.Popen([sys.executable, "-m", "kb_engine.inst_worker"], cwd=os.path.dirname(os.path.abspath(__file__)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08004000)
                st.rerun()
            if _pc3.button("⏭️ Позже", key="btn_t2_snooze", use_container_width=True):
                st.session_state["_t2_snoozed"] = True; st.rerun()

        with st.expander("🧬 Регламентный аудит и актуализация научной аналитики Tier 2 v2.0 (патогенез, сероварианты, окно вакцинации)", expanded=True):
            _sp_t2 = importlib.util.spec_from_file_location("instruction_parser", os.path.join(os.path.dirname(os.path.abspath(__file__)), "kb_engine", "instruction_parser.py"))
            _md_t2 = importlib.util.module_from_spec(_sp_t2); _sp_t2.loader.exec_module(_md_t2)
            _t2_st = _md_t2.get_tier2_audit_counts(_icx)
            _tc1, _tc2, _tc3, _tc4 = st.columns([1.6, 1.2, 1.2, 1.2])
            _t2_mode = _tc1.selectbox("Режим актуализации:", ["upgrade_v2 — Дообогатить до Tier 2 v2.0", "monthly_refresh — Ежемесячная ревизия (> 30 дн.)"], key="t2_aud_mode").split(" ")[0]
            _t2_lim_lbl = _tc2.selectbox("Объём пакета:", ["Вся очередь (все)", "25 шт. (тест)", "100 шт.", "250 шт."], key="t2_aud_lim")
            _t2_lim = 0 if "Вся" in _t2_lim_lbl else int(re.search(r"\d+", _t2_lim_lbl).group(0))
            _t2_win_lbl = _tc3.selectbox("Окно времени:", ["Без ограничений", "15 мин", "30 мин", "60 мин"], key="t2_aud_win")
            _t2_win = 0 if "Без" in _t2_win_lbl else int(_t2_win_lbl.split(" ")[0])
            _q_cnt = (_t2_st["need_v2"] + _t2_st["stale_30d"]) if _t2_mode == "monthly_refresh" else _t2_st["need_v2"]
            _run_cnt = _q_cnt if (_t2_lim == 0 or _t2_lim > _q_cnt) else _t2_lim
            from kb_engine.deepseek_pricing import estimate_batch_cache_economics
            _ec_t2 = estimate_batch_cache_economics(max(1, _run_cnt), 1050, 650, 950)
            _est_m = round(_run_cnt * 18.5 / 60.0, 1)
            _fin_dt = datetime.now() + timedelta(minutes=_est_m)
            st.caption(f"📊 Всего в реестре: **{_t2_st['total']}** | Ожидают Tier 2 v2.0: **{_t2_st['need_v2']}** | Старше 30 дней: **{_t2_st['stale_30d']}** | К запуску: **{_run_cnt} шт.** (~{_est_m} мин, финиш ~**{_fin_dt.strftime('%H:%M')} Минск**) | С горячим кэшем ($0.028/1M): **~{_ec_t2['with_cache_usd']:.3f} USD / {_ec_t2['with_cache_byn']:.2f} BYN** (экономия **-{_ec_t2['save_pct']}%**)")
            if _tc4.button("🚀 Запустить в фоне", type="primary", disabled=(_busy or _run_cnt == 0), key="btn_run_t2_bg", use_container_width=True):
                _t2_jid = "INST_BATCH_T2_" + datetime.now().strftime("%y%m%d_%H%M%S")
                _icx.execute("INSERT INTO jobs (job_id, file_path, file_name, file_hash, source_name, targets_json, status, cur_vol, tot_vols, step_text, started_at, updated_at, heartbeat_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (_t2_jid, "tier2_audit", f"Актуализация Tier 2 v2.0 ({_run_cnt} шт.)", _t2_jid, "tier2_audit", json.dumps({"task": "tier2_audit", "mode": _t2_mode, "limit": _t2_lim, "max_minutes": _t2_win}, ensure_ascii=False), "queued", 0, max(1, _run_cnt), "В очереди...", datetime.now().isoformat(), datetime.now().isoformat(), time.time()))
                _icx.commit()
                subprocess.Popen([sys.executable, "-m", "kb_engine.inst_worker"], cwd=os.path.dirname(os.path.abspath(__file__)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08004000)
                st.rerun()

        _sq = st.text_input("🔎 Гибридный поиск по Реестру инструкций (FTS5 + 384-dim: название, ДВ/штамм, доза, каренция, патогенез):", key="inst_hyb_q")
        if _sq:
            _sp_s = importlib.util.spec_from_file_location("instruction_parser", os.path.join(os.path.dirname(os.path.abspath(__file__)), "kb_engine", "instruction_parser.py"))
            _md_s = importlib.util.module_from_spec(_sp_s); _sp_s.loader.exec_module(_md_s)
            st.dataframe(_md_s.search_instructions_hybrid(_sq), use_container_width=True)
        _ri = _icx.execute("SELECT inst_id, category, trade_name, species_shard, vaccine_type, antigens_or_inn, approval_date, valid_until FROM product_instructions ORDER BY created_at DESC LIMIT 30").fetchall()
        if _ri:
            st.dataframe([dict(r) for r in _ri], use_container_width=True)
            _sid = st.selectbox("🔍 Инспектор карточки (Tier 1 + Tier 2):", [r[0] + " — " + r[2] for r in _ri], key="inst_insp_sel").split(" — ")[0]
            _det = _icx.execute("SELECT * FROM product_instructions WHERE inst_id=?", (_sid,)).fetchone()
            if _det:
                _t2d = json.loads(_det["tier2_scientific_json"] or "{}") if _det["tier2_scientific_json"] else {}
                if isinstance(_t2d, dict) and _t2d.get("tier2_version") == "2.0":
                    with st.expander("🧬 Аналитическая матрица Tier 2 v2.0 (Патогенез, сероварианты, окно вакцинации)", expanded=True):
                        from kb_engine.clinical_humanizer import humanize_tier2_sections as _hum_t2
                        _ht2 = _hum_t2(_t2d, lang=st.session_state.get("ui_lang", "ru"))
                        for _lbl, _k2 in [("Патогенез и тропизм", "pathogenesis_and_tropism"), ("Оптимальное окно вакцинации", "optimal_vaccination_window"), ("Сероварианты и перекрёстная защита", "serovariants_and_cross_protection"), ("Пути передачи и их разрыв", "transmission_and_interruption"), ("Ассоциативные инфекции", "associative_infections_logic"), ("Граница источников", "grounding_boundary")]:
                            if _ht2.get(_k2):
                                st.markdown(f"#### {_lbl}")
                                st.markdown(_ht2[_k2])
                with st.expander("📋 Официальная инструкция (Tier 1 — ключевые параметры)", expanded=False):
                    st.markdown(f"- **Препарат:** {_det['trade_name']} | **Вид:** `{_det['species_shard']}` | **РУ:** `{_det['reg_number'] or 'не указан'}`")
                    st.markdown(f"- **Состав / ДВ / Штаммы:** {_det['antigens_or_inn']}")
                    st.markdown(f"- **Показания:** {_det['indications']}")
                    st.markdown(f"- **Доза и схема:** {_det['dose']} | {_det['regimen']} (путь: {_det['route']})")
                    st.markdown(f"- **Сроки ожидания (каренция):** молоко — **{_det['withdrawal_milk_days']} дн.**, мясо — **{_det['withdrawal_meat_days']} дн.**")
                with st.expander("🛠️ Технический JSON карточки (для разработчика)", expanded=False):
                    st.json(dict(_det))

def _render_global_active_jobs():
    return  # Отображается в единой верхней панели конвейера (без дублирования)
    from kb_engine.kb_storage import ensure_jobs_schema, sweep_stale_jobs
    cx = ensure_jobs_schema()
    sweep_stale_jobs(60.0, cx)
    rows = cx.execute("SELECT * FROM jobs WHERE status IN (?,?) ORDER BY started_at DESC", ("running", "queued")).fetchall()
    if not rows: return
    for r in rows:
        if str(r['job_id']).startswith('BATCH_'): continue
        cv, tv = int(r["cur_vol"] or 0), max(1, int(r["tot_vols"] or 1))
        c1, c2 = st.columns([4, 1])
        c1.info("⚙️ **Активный фоновый процесс:** " + str(r["file_name"]) + " — " + str(r["step_text"] or "в очереди"))
        if c2.button("⏹️ Остановить", key="gstop_" + str(r["job_id"])):
            cx.execute("UPDATE jobs SET status=? WHERE job_id=?", ("paused", r["job_id"]))
            cx.commit(); st.rerun()
        st.progress(min(1.0, cv / tv))
        if r["log_json"]:
            lgs = json.loads(r["log_json"])
            if lgs:
                with st.expander(f"📋 Журнал всех завершённых томов ({len(lgs)} шт.)", expanded=True):
                    st.markdown("\n\n".join(lgs))

def _render_bg_job_monitor(f_hash: str):
    from kb_engine.kb_storage import ensure_jobs_schema, sweep_stale_jobs
    cx = ensure_jobs_schema()
    sweep_stale_jobs(180.0, cx)
    row = cx.execute("SELECT * FROM jobs WHERE file_hash=? ORDER BY started_at DESC LIMIT 1", (f_hash,)).fetchone()
    if not row: return
    st_j = row["status"]
    if st_j in ("queued", "running"):
        cv, tv = int(row["cur_vol"] or 0), max(1, int(row["tot_vols"] or 1))
        st.progress(min(1.0, cv / tv))
        st.info("⚙️ Фоновый воркер: " + str(row["step_text"] or "в очереди..."))
    elif st_j == "completed":
        st.success("✅ Фоновая обработка завершена!")
        if row["storage_diff_json"]: st.caption("💾 Изменение файлов БД (Было -> Стало): " + " | ".join(json.loads(row["storage_diff_json"])))
    elif st_j == "failed":
        st.error("❌ Ошибка фонового воркера: " + str(row["error_text"] or "таймаут"))
    if row["log_json"]:
        lgs = json.loads(row["log_json"])
        if lgs: st.info("📋 **Журнал фонового воркера:**\n\n" + "\n\n".join(lgs))

def _ensure_bg_worker_started():
    import sys, time, subprocess
    now_t = time.time()
    if now_t - float(st.session_state.get("_last_worker_chk_ts", 0.0)) < 45.0:
        return True
    st.session_state["_last_worker_chk_ts"] = now_t
    try:
        _hb = Path("backups/_job_queue/worker_heartbeat.ts")
        _alive = False
        if _hb.exists():
            _pts = _hb.read_text(encoding="utf-8").strip().split("|")
            if len(_pts) >= 3 and (now_t - float(_pts[2])) < 45.0:
                _alive = True
        if not _alive:
            subprocess.Popen([sys.executable, "worker.py"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    except Exception:
        pass
    return True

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
    if not user.get("contract_paid_active", False):
        if feature_key in ("ui_show_sidebar_logo", "ui_show_watermark"):
            return True
        if feature_key == "mod_client_cabinet":
            return "mod_client_cabinet" in user.get("features", [])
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
    from kb_engine.i18n import SUPPORTED_LANGS, t as _tr
    cur_l = current_user.get("ui_lang") or st.session_state.get("ui_lang", "ru")
    if cur_l not in SUPPORTED_LANGS: cur_l = "ru"
    st.session_state["ui_lang"] = cur_l
    role_names = {"superadmin": "Суперадмин", "admin": "Администратор", "user": "Пользователь"}
    st.sidebar.markdown(f"**{_tr('user_lbl', cur_l)}:** `{current_user['username']}` ({role_names.get(current_user['role'], current_user['role'])})")
    sel_l = st.sidebar.selectbox(_tr("lang_lbl", cur_l), list(SUPPORTED_LANGS.keys()), index=list(SUPPORTED_LANGS.keys()).index(cur_l), format_func=lambda k: SUPPORTED_LANGS[k], key="sb_lang_sel")
    if sel_l != cur_l:
        udb_l = load_users_db(); un_l = current_user["username"]
        if un_l in udb_l:
            udb_l[un_l]["ui_lang"] = sel_l; save_users_db(udb_l)
        st.session_state["ui_lang"] = sel_l
        if "auth_user" in st.session_state: st.session_state["auth_user"]["ui_lang"] = sel_l
        st.rerun()
    if st.sidebar.button(_tr("logout_btn", cur_l), use_container_width=True):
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
    users_db = load_users_db()
    BRANDING_DIR.mkdir(exist_ok=True)
    st.sidebar.markdown("### ⚙️ Разделы Суперадмина")
    sa_sec = st.sidebar.radio(
        "Выберите раздел управления:",
        [
            "👥 Пользователи и права",
            "🏢 Реквизиты ООО и Архив",
            "🏷️ Прейскурант № 1 и Скидки",
            "🧾 Налоги, Расходы и Прибыль",
            "📈 Аналитика по клиентам и выручке",
            "⚖️ Договоры, Шлюз и Правки",
            "📦 Пакеты, Почта и Реестр",
            "📚 Шаблоны и Архив бланков",
            "📊 Журнал входов и аналитика",
            "⏱️ Учёт R&D и Стоимость актива",
            "🔬 Лаборатория знаний (Пилот RAG)",
        ],
        key="sa_sidebar_nav_sec",
    )
    st.markdown(f"<div class='top-sticky-module-title'>⚙️ Кабинет Суперадмина — {sa_sec}</div>", unsafe_allow_html=True)
    if st.session_state.get("rbac_save_notice"):
        st.success(st.session_state.pop("rbac_save_notice"))

    if sa_sec == "👥 Пользователи и права":
        col_create, col_manage = st.columns([1, 1.5])
    if sa_sec == "👥 Пользователи и права":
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

            st.selectbox("Тип субъекта (лимит рабочих мест)", ["legal", "individual"], format_func=lambda x: "🏢 Юридическое лицо / Лаборатория (2 аккаунта по умолчанию, 1-й Админ)" if x == "legal" else "👤 Физическое лицо (1 аккаунт)", key="sa_new_subj_type")
            st.text_input("Код организации (org_id, для привязки 2-го и доп. сотрудников юрлица)", key="sa_new_org_id")
            if st.button("Создать пользователя", type="primary", use_container_width=True):
                if not new_login or " " in new_login:
                    st.error("Укажите корректный логин без пробелов.")
                elif new_login in users_db:
                    st.error(f"Логин '{new_login}' уже существует.")
                elif len(chosen_password) < 4:
                    st.error("Пароль должен содержать минимум 4 символа.")
                else:
                    _sub_type = st.session_state.get("sa_new_subj_type", "legal")
                    _org_key = (st.session_state.get("sa_new_org_id", "") or new_login).strip()
                    _org_peers = [u for u, r in users_db.items() if str(r.get("org_id","")) == _org_key]
                    _inh_logo = next((users_db[p].get("sidebar_logo") for p in _org_peers if users_db[p].get("sidebar_logo") and users_db[p].get("sidebar_logo") != "ЛогоДП.png"), "ЛогоДП.png")
                    init_feats = list(dict.fromkeys(["mod_client_cabinet"] + list(DEFAULT_ROLE_FEATURES[new_role])))
                    users_db[new_login] = {
                        "role": new_role,
                        "full_name": new_fullname or new_login,
                        "password_hash": hash_password(chosen_password),
                        "blocked": False,
                        "contract_paid_active": False,
                        "features": init_feats,
                        "ui_lang": "ru",
                        "sidebar_logo": _inh_logo,
                        "watermark_logo": "ЛогоДП.png",
                        "subject_type": _sub_type,
                        "org_id": _org_key,
                        "is_org_admin": (_sub_type == "legal" and len(_org_peers) == 0),
                        "seats_included": (2 if _sub_type == "legal" else 1),
                    }
                    save_users_db(users_db)
                    from audit_logger import add_crm_task, upsert_client_profile
                    from doc_workflow_engine import CLIENT_ARCHIVES_DIR
                    (CLIENT_ARCHIVES_DIR / new_login).mkdir(parents=True, exist_ok=True)
                    upsert_client_profile(new_login, {"org_name": new_fullname or new_login})
                    add_crm_task(new_login, new_fullname or new_login, "2026-12-10", "Высокий", "Подписать договор и выставить первый счёт", "Автозадача при регистрации нового клиента")
                    st.success(f"Создан `{new_login}`! Личный кабинет сформирован автоматически (рабочие модули откроются после оплаты/демо). Пароль: `{chosen_password}`")
                    st.session_state.pop("sa_gen_pass", None)

    if sa_sec == "👥 Пользователи и права":
      with col_manage:
        with st.container(border=True):
            st.subheader("Настройка прав, логотипов, блокировки и пароля")
            target_uname = st.selectbox("Выберите учётную запись", list(users_db.keys()))
            t_rec = users_db[target_uname]
            from kb_engine.i18n import SUPPORTED_LANGS as _SL_ED
            _cur_ul = t_rec.get("ui_lang", "ru") if t_rec.get("ui_lang") in _SL_ED else "ru"
            new_ui_lang = st.selectbox("🌐 Язык интерфейса аккаунта (RU / EN):", list(_SL_ED.keys()), index=list(_SL_ED.keys()).index(_cur_ul), format_func=lambda k: _SL_ED[k], key=f"sa_ulang_{target_uname}")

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
                from kb_engine.kb_storage import ensure_jobs_schema as _ejs_u
                _has_active_job = bool(_ejs_u().execute("SELECT 1 FROM jobs WHERE job_id NOT LIKE 'INST_BATCH_%' AND status IN (?,?)", ("running", "queued")).fetchone())
                up_sb = None if _has_active_job else st.file_uploader("Загрузить логотип для левой панели (PNG/JPG)", key=f"up_sb_{target_uname}")
                if up_sb is not None:
                    dest_sb = BRANDING_DIR / f"{target_uname}_sidebar_{up_sb.name}"
                    dest_sb.write_bytes(up_sb.read())
                    users_db[target_uname]["sidebar_logo"] = str(dest_sb)
                    _oid = str(users_db[target_uname].get("org_id") or "")
                    if _oid:
                        for _pu, _pr in users_db.items():
                            if str(_pr.get("org_id") or "") == _oid: _pr["sidebar_logo"] = str(dest_sb)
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
                            _fm = FEATURE_CATALOG.get(k_item)
                            st.markdown(f"- {_fm['label'] if isinstance(_fm, dict) else str(_fm or k_item)}")

            st.markdown("**Ручная настройка отдельных модулей, блоков и опций:**")
            current_feats = set(t_rec.get("features", []))
            updated_feats: List[str] = []
            by_cat: Dict[str, List[str]] = {}
            for f_key, f_meta in FEATURE_CATALOG.items():
                _c_name = f_meta.get("cat", "Дополнительные модули и опции") if isinstance(f_meta, dict) else "Дополнительные модули и опции"
                by_cat.setdefault(_c_name, []).append(f_key)

            for cat_title, keys_in_cat in by_cat.items():
                st.markdown(f"<div style='color:#8b0000; font-weight:700; font-size:1.02rem; margin-top:10px; margin-bottom:4px;'>{cat_title}</div>", unsafe_allow_html=True)
                for f_key in keys_in_cat:
                    _fm = FEATURE_CATALOG.get(f_key)
                    _lbl = _fm.get("label", str(f_key)) if isinstance(_fm, dict) else str(_fm or f_key)
                    if st.checkbox(_lbl, value=(f_key in current_feats), key=f"chk_{target_uname}_{f_key}"):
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
                users_db[target_uname]["ui_lang"] = new_ui_lang
                users_db[target_uname]["contract_paid_active"] = paid_act_in
                users_db[target_uname]["features"] = updated_feats
                try:
                    save_users_db(users_db)
                    st.session_state["rbac_save_notice"] = f"✅ Настройки для `{target_uname}` успешно сохранены в базе ({len(updated_feats)} из {len(ALL_FEATURE_KEYS)} опций активны)."
                except Exception as _save_e:
                    st.error(f"❌ Ошибка сохранения настроек для `{target_uname}`: {_save_e}")
                st.rerun()

    elif sa_sec == "📊 Журнал входов и аналитика":
        st.subheader("🧭 Воронка ИИ-Консьержа (рекомендации модулей и запросы на подключение)")
        try:
            from kb_engine.concierge_engine import ensure_concierge_schema
            _ccx = ensure_concierge_schema()
            _cev = _ccx.execute("SELECT ts, user_login, rule_id, target_mod, event_type, lang, query_preview FROM concierge_funnel_events WHERE source_name NOT LIKE 'PILOT_%' ORDER BY id DESC LIMIT 30").fetchall()
            if _cev: st.dataframe([{"Дата": r[0][:16], "Пользователь": r[1], "Мост": r[2], "Модуль": r[3], "Событие": r[4], "Язык": r[5], "Запрос": r[6]} for r in _cev], use_container_width=True, hide_index=True)
            else: st.caption("Событий ИИ-Консьержа пока нет — появятся автоматически при консультациях пользователей.")
        except Exception: pass
        st.subheader("📊 Журнал входов и аналитика интереса пользователей (30 последних сессий)")
        from audit_logger import fetch_recent_sessions
        import pandas as pd

        sessions_data = fetch_recent_sessions(limit=30)
        if not sessions_data:
            st.info("Записей входов пока нет. Они появятся автоматически при входе и работе пользователей.")
        else:
            df_log = pd.DataFrame(sessions_data)
            st.dataframe(df_log, use_container_width=True, hide_index=True)
            mod_counts: Dict[str, int] = {}
            for row in sessions_data:
                if row["Использованные модули"] != "—":
                    for m in row["Использованные модули"].split(", "):
                        mod_counts[m] = mod_counts.get(m, 0) + 1
            if mod_counts:
                st.markdown("**Рейтинг востребованности модулей (по последним 30 входам):**")
                st.dataframe(pd.DataFrame([{"Модуль платформы": k, "Количество сессий": v} for k, v in sorted(mod_counts.items(), key=lambda x: -x[1])]), use_container_width=True, hide_index=True)

    elif sa_sec == "🏢 Реквизиты ООО и Архив":
        import pandas as pd
        from audit_logger import fetch_company_documents, save_company_document
        from doc_workflow_engine import COMPANY_DOCS_DIR, detect_scanned_doc_category, load_executor_cfg, save_executor_cfg
        ex_cfg = load_executor_cfg()

        st.subheader("🏢 Карточка Исполнителя, полномочия подписанта и ответственное лицо")
        ec1, ec2, ec3 = st.columns([2, 1, 1])
        ex_cfg["org_name"] = ec1.text_input("Наименование Исполнителя *:", value=ex_cfg.get("org_name", ""))
        ex_cfg["unp"] = ec2.text_input("УНП *:", value=ex_cfg.get("unp", ""))
        ex_cfg["okpo"] = ec3.text_input("ОКПО (при наличии):", value=ex_cfg.get("okpo", ""))

        ec4, ec5 = st.columns([2.2, 1.3])
        ex_cfg["legal_address"] = ec4.text_input("Юридический адрес *:", value=ex_cfg.get("legal_address", ""))
        ex_cfg["phone_fax"] = ec5.text_input("Телефон / факс:", value=ex_cfg.get("phone_fax", ""))

        ec6, ec7, ec8, ec9 = st.columns([1.4, 1.2, 1.4, 0.8])
        ex_cfg["iban"] = ec6.text_input("Расчётный счёт (IBAN) *:", value=ex_cfg.get("iban", ""))
        ex_cfg["bank_name"] = ec7.text_input("Наименование банка *:", value=ex_cfg.get("bank_name", ""))
        ex_cfg["bank_address"] = ec8.text_input("Адрес банка *:", value=ex_cfg.get("bank_address", ""))
        ex_cfg["bic"] = ec9.text_input("БИК *:", value=ex_cfg.get("bic", ""))

        sp1, sp2, sp3 = st.columns([1.1, 1.5, 1.4])
        ex_cfg["signer_role"] = sp1.text_input("Должность подписанта:", value=ex_cfg.get("signer_role", "Директор"))
        ex_cfg["director_name"] = sp2.text_input("ФИО подписанта (пусто = под заполнение):", value=ex_cfg.get("director_name", ""))
        ex_cfg["director_basis"] = sp3.radio("Действует на основании:", ["Устава", "Доверенности"], index=1 if "доверенност" in str(ex_cfg.get("director_basis", "")).lower() else 0, horizontal=True)
        if ex_cfg["director_basis"] == "Доверенности":
            pd1, pd2 = st.columns(2)
            ex_cfg["poa_num"] = pd1.text_input("Номер доверенности:", value=ex_cfg.get("poa_num", ""), placeholder="№ 13")
            ex_cfg["poa_date"] = pd2.text_input("Дата доверенности:", value=ex_cfg.get("poa_date", ""), placeholder="06.10.2025")

        ap1, ap2 = st.columns(2)
        ex_cfg["approver_login"] = ap1.selectbox("Ответственное лицо для согласования договоров/скидок/счетов:", list(users_db.keys()), index=list(users_db.keys()).index(ex_cfg.get("approver_login", "superadmin")) if ex_cfg.get("approver_login") in users_db else 0)
        ex_cfg["admin_email"] = ap2.text_input("Официальный e-mail Исполнителя:", value=ex_cfg.get("admin_email", ""))

        if st.button("💾 Сохранить реквизиты и полномочия Исполнителя", type="primary", key="sa_save_ex_cfg"):
            save_executor_cfg(ex_cfg)
            st.success("✅ Реквизиты Исполнителя, адрес банка и основание полномочий сохранены!")
            st.rerun()

        st.markdown("---")
        st.subheader("🗂️ Архив учредительных и разрешительных документов ООО")
        up_exec_doc = st.file_uploader("Загрузить скан документа ООО (Устав, Свидетельство ЕГР, Уведомление УСН, Доверенность):", type=["pdf", "jpg", "jpeg", "png", "docx"], key="sa_up_exdoc")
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

    elif sa_sec == "🏷️ Прейскурант № 1 и Скидки":
        import pandas as pd
        from datetime import datetime as _dt_pl, timedelta as _td_pl
        from audit_logger import add_crm_task, archive_document_item, fetch_client_contracts, fetch_client_discounts, fetch_client_profile, fetch_price_list, save_client_discount, save_price_list_item, upsert_doc_registry
        from doc_workflow_engine import CLIENT_ARCHIVES_DIR, COMPANY_DOCS_DIR, build_docx_bytes, build_pdf_bytes, get_effective_price_list, load_executor_cfg, render_add_agreement_text, render_pricelist_doc_text, render_printable_html, save_executor_cfg

        ex_cfg = load_executor_cfg()
        plist_cur = get_effective_price_list(fetch_price_list(), FEATURE_CATALOG)
        active_sale = set(ex_cfg.get("active_sale_items") or ["mod_zcm", "extra_user_seat"])
        st.subheader(f"🏷️ Прейскурант отпускных цен № {ex_cfg.get('pricelist_num', '1')} (действует с {ex_cfg.get('pricelist_approved_date') or 'не утверждён'})")

        pc_top1, pc_top2 = st.columns([1, 2])
        ex_cfg["pricelist_num"] = pc_top1.text_input("Номер Прейскуранта:", value=ex_cfg.get("pricelist_num", "1"))
        if pc_top2.button("✅ Согласовать и утвердить Прейскурант № 1 от текущей даты (с архивацией старого и выгрузкой .docx / .pdf)", type="primary", use_container_width=True):
            if ex_cfg.get("pricelist_approved_date"):
                archive_document_item("Прейскурант", f"Прейскурант № {ex_cfg['pricelist_num']} от {ex_cfg['pricelist_approved_date']}", render_pricelist_doc_text(ex_cfg, plist_cur), "Заменён новой редакцией")
            today_str = _dt_pl.now().strftime("%d.%m.%Y")
            ex_cfg["pricelist_approved_date"] = today_str
            save_executor_cfg(ex_cfg)
            pl_txt = render_pricelist_doc_text(ex_cfg, plist_cur)
            pl_dir = COMPANY_DOCS_DIR / "02_Прейскуранты_и_Приказы"
            pl_dir.mkdir(parents=True, exist_ok=True)
            docx_p = pl_dir / f"Preiskurant_{ex_cfg['pricelist_num']}_{today_str}.docx"
            pdf_p = pl_dir / f"Preiskurant_{ex_cfg['pricelist_num']}_{today_str}.pdf"
            docx_p.write_bytes(build_docx_bytes(f"Прейскурант № {ex_cfg['pricelist_num']}", pl_txt))
            pdf_p.write_bytes(build_pdf_bytes(f"Прейскурант № {ex_cfg['pricelist_num']}", pl_txt))
            for u_k, u_v in users_db.items():
                if u_v.get("role") != "superadmin":
                    cp = fetch_client_profile(u_k)
                    upsert_doc_registry({"username": u_k, "org_name": cp.get("org_name", u_k), "unp": cp.get("unp", ""), "doc_type": "Приложение № 1 (Прейскурант)", "doc_num": f"№ {ex_cfg['pricelist_num']}", "doc_date": today_str, "edo_status": "Утверждён и направлен клиенту", "paper_status": "Ожидает включения в почтовый пакет", "copies_count": 2, "file_path": str(pdf_p)})
            st.success(f"✅ Прейскурант № {ex_cfg['pricelist_num']} от {today_str} утверждён в .docx и .pdf и направлен клиентам!")
            st.rerun()

        pl_txt_now = render_pricelist_doc_text(ex_cfg, plist_cur)
        dl_p1, dl_p2, dl_p3 = st.columns(3)
        dl_p1.download_button("📥 Скачать Word (.docx)", data=build_docx_bytes("Прейскурант № 1", pl_txt_now), file_name=f"Preiskurant_{ex_cfg.get('pricelist_num','1')}.docx", use_container_width=True)
        dl_p2.download_button("📄 Скачать PDF (.pdf)", data=build_pdf_bytes("Прейскурант № 1", pl_txt_now), file_name=f"Preiskurant_{ex_cfg.get('pricelist_num','1')}.pdf", mime="application/pdf", use_container_width=True)
        dl_p3.download_button("🖨️ Распечатать (HTML)", data=render_printable_html("Прейскурант № 1", pl_txt_now).encode("utf-8"), file_name=f"Preiskurant_{ex_cfg.get('pricelist_num','1')}.html", mime="text/html", use_container_width=True)

        st.markdown("**Отметьте галочками позиции, готовые к продаже (только они попадут в коммерческий Прейскурант):**")
        new_active_sale = []
        for ik, imeta in plist_cur.items():
            pc0, pc1, pc2, pc3 = st.columns([0.5, 2.2, 1, 0.8])
            if pc0.checkbox("В продаже", value=(ik in active_sale), key=f"pl_act_{ik}", label_visibility="collapsed"):
                new_active_sale.append(ik)
            pc1.markdown(f"**{imeta['title']}** {'🟢 *в продаже*' if ik in active_sale else '⚪ *в разработке*'}")
            new_p = pc2.number_input("База без НДС (BYN)", 0.0, 10000.0, float(imeta["base_price_byn"]), 10.0, key=f"pl_p_{ik}")
            if pc3.button("Сохранить", key=f"pl_btn_{ik}"):
                archive_document_item("Цена Прейскуранта", imeta["title"], f"Старая цена: {imeta['base_price_byn']} BYN -> Новая: {new_p} BYN", "Изменение цены")
                save_price_list_item(ik, imeta["item_type"], imeta["title"], new_p)
                st.rerun()
        if st.button("💾 Сохранить состав продаваемых модулей в Прейскуранте", key="sa_save_sale_items"):
            ex_cfg["active_sale_items"] = new_active_sale
            save_executor_cfg(ex_cfg)
            st.success(f"✅ В коммерческий Прейскурант включено позиций: {len(new_active_sale)} шт.")
            st.rerun()

        st.markdown("---")
        st.subheader("🎁 Согласование и утверждение скидки (автогенерация пакета документов)")
        sd1, sd2, sd3 = st.columns([1.3, 1.7, 1])
        d_user = sd1.selectbox("Клиент (или для всех):", ["__ALL__"] + [u for u in users_db if u != "superadmin"], format_func=lambda u: "🌟 Общая акция для всех" if u == "__ALL__" else u, key="sa_d_user")
        d_item = sd2.selectbox("Модуль / Мост:", ["__ALL_ITEMS__"] + list(plist_cur.keys()), format_func=lambda k: "Все модули и мосты" if k == "__ALL_ITEMS__" else plist_cur[k]["title"], key="sa_d_item")
        d_pct = sd3.number_input("Скидка (%):", 1.0, 90.0, 15.0, 1.0, key="sa_d_pct")
        sd4, sd5, sd6 = st.columns(3)
        d_from = sd4.text_input("Действует ОТ (ГГГГ-ММ-ДД):", value="2026-12-08", key="sa_d_from")
        d_to = sd5.text_input("Действует ДО (ГГГГ-ММ-ДД):", value="2027-03-31", key="sa_d_to")
        d_mode = sd6.selectbox("Документ-основание:", ["Дополнительное соглашение", "Счёт-протокол (акционный)"], key="sa_d_mode")
        d_num = st.text_input("Номер Доп. соглашения / Приказа об акции:", value="ДС-1", key="sa_d_num")
        if st.button("✅ Согласовать и утвердить скидку + сформировать пакет документов", type="primary", key="sa_d_save"):
            today_iso = _dt_pl.now().strftime("%Y-%m-%d")
            save_client_discount(d_user, d_item, d_pct, d_from.strip(), d_to.strip(), d_mode, d_num.strip())
            targets = [u for u in users_db if u != "superadmin"] if d_user == "__ALL__" else [d_user]
            item_lbl = "Все модули и мосты" if d_item == "__ALL_ITEMS__" else plist_cur[d_item]["title"]
            disc_desc = f"Скидка {d_pct:.0f}% на «{item_lbl}» в период с {d_from} по {d_to} ({d_mode} № {d_num})."
            for tu in targets:
                cp = fetch_client_profile(tu)
                c_list = fetch_client_contracts(tu)
                c_num_ref = c_list[0]["contract_num"] if c_list else "основному Договору"
                c_dt_ref = c_list[0]["contract_date"] if c_list else today_iso
                agr_txt = render_add_agreement_text(d_num, today_iso, c_num_ref, c_dt_ref, ex_cfg, cp, disc_desc)
                ad = CLIENT_ARCHIVES_DIR / tu / _dt_pl.now().strftime("%Y-%m")
                ad.mkdir(parents=True, exist_ok=True)
                p_pdf = ad / f"DopSoglashenie_{d_num}_{tu}.pdf"
                p_doc = ad / f"DopSoglashenie_{d_num}_{tu}.docx"
                p_pdf.write_bytes(build_pdf_bytes(f"Доп. соглашение № {d_num}", agr_txt))
                p_doc.write_bytes(build_docx_bytes(f"Доп. соглашение № {d_num}", agr_txt))
                upsert_doc_registry({"username": tu, "org_name": cp.get("org_name", tu), "unp": cp.get("unp", ""), "doc_type": d_mode, "doc_num": d_num, "doc_date": today_iso, "sent_at": today_iso, "sent_emails": cp.get("emails", ""), "edo_status": "Утверждено, ожидается скан от клиента", "paper_status": "Ожидается оригинал почтой", "copies_count": 2, "file_path": str(p_pdf), "notes": disc_desc})
                add_crm_task(tu, cp.get("org_name", tu), today_iso, "Высокий", f"Получить скан и оригинал {d_mode} № {d_num}", disc_desc)
            st.success(f"✅ Скидка утверждена! Автоматически сформированы .docx и .pdf для {len(targets)} контрагент(ов), записаны в Реестр и поставлены задачи!")
            st.rerun()

    elif sa_sec == "🧾 Налоги, Расходы и Прибыль":
        import pandas as pd
        from audit_logger import fetch_monthly_packages, fetch_staff_members, upsert_staff_member
        from doc_workflow_engine import calc_rb_payroll_from_net, load_executor_cfg, save_executor_cfg

        ex_cfg = load_executor_cfg()
        st.subheader("👷 1. Штат, Аутсорс и Разовый наём (обратный расчёт от суммы на руки)")
        with st.expander("➕ Добавить / обновить сотрудника, аутсорс или разового специалиста", expanded=False):
            hc1, hc2, hc3 = st.columns([1.4, 1.3, 1.1])
            h_fio = hc1.text_input("ФИО специалиста *:", key="hr_fio")
            h_role = hc2.text_input("Должность / вид услуг *:", key="hr_role")
            h_type = hc3.selectbox("Форма занятости:", ["Штат", "Аутсорс (ежемесячный ГПХ)", "Разовый наём (ГПХ)"], key="hr_type")
            hc4, hc5, hc6, hc7 = st.columns(4)
            h_rate = hc4.selectbox("Ставка:", [1.0, 0.75, 0.5, 0.25], index=0, key="hr_rate")
            h_net = hc5.number_input("База НА РУКИ за 1.0 ставку (BYN):", 0.0, 50000.0, 1000.0, 50.0, key="hr_net")
            h_bon = hc6.number_input("Премия НА РУКИ (+BYN):", 0.0, 20000.0, 0.0, 25.0, key="hr_bon")
            h_pen = hc7.number_input("Депремирование / удержание (−BYN):", 0.0, 20000.0, 0.0, 25.0, key="hr_pen")
            hv1, hv2 = st.columns(2)
            h_vac = hv1.number_input("Остаток дней отпуска:", 0, 60, 24, 1, key="hr_vac")
            h_sick = hv2.number_input("Дней больничного в текущем мес.:", 0, 31, 0, 1, key="hr_sick")
            if st.button("💾 Добавить в расчёт ФОТ и налоговой базы", type="primary", key="hr_add_btn") and h_fio.strip():
                upsert_staff_member({"full_name": h_fio.strip(), "role_title": h_role.strip() or "Специалист", "emp_type": h_type, "rate_share": h_rate, "base_net_byn": h_net, "bonus_net_byn": h_bon, "penalty_net_byn": h_pen, "vacation_days_left": h_vac, "sick_days_month": h_sick, "active": 1})
                st.success(f"✅ Специалист `{h_fio}` добавлен в расчёт ФОТ и налоговой базы!")
                st.rerun()

        staff_list = fetch_staff_members(True)
        tot_net_staff = tot_gross_staff = tot_fszn_staff = tot_cost_staff = 0.0
        if staff_list:
            s_rows = []
            for sm in staff_list:
                c_p = calc_rb_payroll_from_net(sm["base_net_byn"], sm["rate_share"], sm["bonus_net_byn"], sm["penalty_net_byn"], sm["emp_type"], float(ex_cfg.get("fszn_rate_pct", 34.6)))
                tot_net_staff += c_p["net_hand"]; tot_gross_staff += c_p["gross"]; tot_fszn_staff += c_p["fszn_company"]; tot_cost_staff += c_p["total_cost"]
                s_rows.append({"ФИО": sm["full_name"], "Должность": sm["role_title"], "Тип": sm["emp_type"], "Ставка": sm["rate_share"], "На руки (BYN)": c_p["net_hand"], "Начислено (BYN)": c_p["gross"], "ПН 13% + 1%": round(c_p["income_tax_13"] + c_p["fszn_worker_1"], 2), "ФСЗН+страх наним.": c_p["fszn_company"], "Затраты в базу (BYN)": c_p["total_cost"], "Отпуск (дн.)": sm["vacation_days_left"], "Больн. (дн.)": sm["sick_days_month"]})
            st.dataframe(pd.DataFrame(s_rows), use_container_width=True, hide_index=True)

        st.markdown("---")
        st.subheader("🧾 2. Детальный расчёт расходов, налогов и чистой прибыли за месяц (РБ)")
        from datetime import datetime as _dt_tx
        from audit_logger import fetch_doc_registry
        reg_tx = fetch_doc_registry()
        all_pkgs = fetch_monthly_packages()
        months_pool = sorted({d["doc_date"][:7] for d in reg_tx if len(d.get("doc_date", "")) >= 7} | {_dt_tx.now().strftime("%Y-%m")}, reverse=True)
        sel_ym = st.selectbox("Отчётный месяц (ГГГГ-ММ) для расчёта по загруженным платёжным поручениям:", months_pool, key="sa_tax_ym")

        pp_month = [d for d in reg_tx if d["doc_date"].startswith(sel_ym) and ("Платёж" in d["doc_type"] or "Оплата" in d["edo_status"])]
        rev_pp_fact = round(sum(float(d.get("amount_byn", 0.0)) for d in pp_month), 2)
        unclosed_pp = [d for d in pp_month if not any(a["username"] == d["username"] and a["doc_date"].startswith(sel_ym) and "Акт" in a["doc_type"] and "Подписан" in a["edo_status"] for a in reg_tx)]
        st.info(f"💳 **Фактическая выручка за `{sel_ym}` по загруженным платёжным поручениям:** **{rev_pp_fact:.2f} BYN** ({len(pp_month)} п/п, вкл. предоплату по незакрытым Актам: {len(unclosed_pp)} шт.).")
        if unclosed_pp:
            st.warning("⚠️ **Предоплата поступила, но закрывающий Акт ещё не подписан:** " + ", ".join(f"{x['org_name'] or x['username']} ({x['amount_byn']:.2f} BYN)" for x in unclosed_pp))
        rev_sim = st.number_input("Выручка для расчёта налогов за месяц (BYN — по умолчанию факт по платёжным поручениям):", 0.0, 500000.0, float(rev_pp_fact), 100.0, key=f"sa_tax_rev_{sel_ym}")
        ex1, ex2, ex3, ex4 = st.columns(4)
        ex_cfg["rent_byn"] = ex1.number_input("Аренда офиса / юр. адреса", 0.0, 20000.0, float(ex_cfg.get("rent_byn", 350.0)), 10.0)
        ex_cfg["utilities_byn"] = ex2.number_input("Коммуналка, связь, интернет", 0.0, 10000.0, float(ex_cfg.get("utilities_byn", 90.0)), 10.0)
        ex_cfg["hosting_byn"] = ex3.number_input("Серверы / хостинг РБ", 0.0, 10000.0, float(ex_cfg.get("hosting_byn", 65.0)), 10.0)
        ex_cfg["accounting_byn"] = ex4.number_input("Бухгалтерия (аутсорс)", 0.0, 10000.0, float(ex_cfg.get("accounting_byn", 200.0)), 10.0)
        ex5, ex6, ex7 = st.columns(3)
        ex_cfg["bank_rko_byn"] = ex5.number_input("Банковское РКО", 0.0, 5000.0, float(ex_cfg.get("bank_rko_byn", 55.0)), 5.0)
        ex_cfg["other_exp_byn"] = ex6.number_input("Прочие расходы", 0.0, 10000.0, float(ex_cfg.get("other_exp_byn", 50.0)), 10.0)
        ex_cfg["fszn_rate_pct"] = ex7.number_input("ФСЗН + Белгосстрах (%)", 0.0, 50.0, float(ex_cfg.get("fszn_rate_pct", 34.6)), 0.1)

        opex = round(float(ex_cfg["rent_byn"]) + float(ex_cfg["utilities_byn"]) + float(ex_cfg["hosting_byn"]) + float(ex_cfg["accounting_byn"]) + float(ex_cfg["bank_rko_byn"]) + float(ex_cfg["other_exp_byn"]), 2)
        tot_costs = round(opex + tot_cost_staff, 2)
        usn_tax = round(rev_sim * float(ex_cfg.get("usn_rate_pct", 6.0)) / 100.0, 2)
        prof_usn = max(0.0, round(rev_sim - usn_tax - tot_costs, 2))
        div_tax_usn = round(prof_usn * float(ex_cfg.get("div_tax_pct", 13.0)) / 100.0, 2)
        hand_usn = round((prof_usn - div_tax_usn) + tot_net_staff, 2)

        vat_r = float(ex_cfg.get("vat_rate_pct", 20.0))
        vat_out = round(rev_sim * vat_r / (100.0 + vat_r), 2)
        prof_base_osn = max(0.0, round(rev_sim - vat_out - tot_costs, 2))
        prof_tax_osn = round(prof_base_osn * float(ex_cfg.get("profit_tax_pct", 20.0)) / 100.0, 2)
        net_prof_osn = max(0.0, round(prof_base_osn - prof_tax_osn, 2))
        div_tax_osn = round(net_prof_osn * float(ex_cfg.get("div_tax_pct", 13.0)) / 100.0, 2)
        hand_osn = round((net_prof_osn - div_tax_osn) + tot_net_staff, 2)

        st.dataframe(pd.DataFrame([
            {"Статья расчёта": "1. Выручка от клиентов (BYN)", "УСН без НДС": f"{rev_sim:.2f}", "ОСН с НДС": f"{rev_sim:.2f}"},
            {"Статья расчёта": f"2. Исходящий НДС ({vat_r:.0f}%)", "УСН без НДС": "0.00", "ОСН с НДС": f"−{vat_out:.2f}"},
            {"Статья расчёта": "3. Хозрасходы (аренда, коммуналка, сервер, бухгалтер, РКО, прочее)", "УСН без НДС": f"−{opex:.2f}", "ОСН с НДС": f"−{opex:.2f}"},
            {"Статья расчёта": f"4. ФОТ штат/аутсорс ({tot_gross_staff:.2f}) + ФСЗН/страх ({tot_fszn_staff:.2f})", "УСН без НДС": f"−{tot_cost_staff:.2f}", "ОСН с НДС": f"−{tot_cost_staff:.2f}"},
            {"Статья расчёта": "5. Налог УСН (6%) / Налог на прибыль ОСН (20%)", "УСН без НДС": f"−{usn_tax:.2f}", "ОСН с НДС": f"−{prof_tax_osn:.2f}"},
            {"Статья расчёта": "6. Чистая прибыль к распределению", "УСН без НДС": f"{prof_usn:.2f}", "ОСН с НДС": f"{net_prof_osn:.2f}"},
            {"Статья расчёта": "7. Налог с дивидендов (13%)", "УСН без НДС": f"−{div_tax_usn:.2f}", "ОСН с НДС": f"−{div_tax_osn:.2f}"},
            {"Статья расчёта": "8. ИТОГО ЧИСТЫМИ НА РУКИ (дивиденды + чистая ЗП штата)", "УСН без НДС": f"{hand_usn:.2f} BYN", "ОСН с НДС": f"{hand_osn:.2f} BYN"},
        ]), use_container_width=True, hide_index=True)

        st.markdown(
            "#### 📅 Календарь обязательных налоговых сроков РБ\n\n"
            "• **Ежемесячно (не позднее дня выплаты заработной платы):** уплата обязательных страховых взносов в ФСЗН (34% за счёт организации + 1% из з/п сотрудника).\n\n"
            "• **Ежемесячно (не позднее дня выплаты заработной платы):** перечисление в бюджет подоходного налога с физических лиц (13% с начисленной з/п).\n\n"
            "• **Ежеквартально (не позднее 1-го числа месяца, следующего за отчётным кварталом):** уплата страховых взносов в Белгосстрах (0,1%–0,6% от ФОТ).\n\n"
            "• **Ежеквартально (декларация до 20-го числа, уплата налога до 22-го числа):** расчёт и уплата налога при УСН (либо НДС и налога на прибыль при ОСН) — до **22 апреля**, **22 июля**, **22 октября** и **22 января**.\n\n"
            "• **При распределении дивидендов (не позднее дня перечисления дивидендов учредителю):** удержание и уплата подоходного налога с дивидендов (13%)."
        )
        st.markdown("---")
        st.markdown(
            "*Расшифровка сокращений и аббревиатур:*  \n"
            "*• **УСН** — упрощённая система налогообложения (глава 32 Налогового кодекса Республики Беларусь).*  \n"
            "*• **ОСН** — общая система налогообложения (с уплатой НДС и налога на прибыль).*  \n"
            "*• **НДС** — налог на добавленную стоимость.*  \n"
            "*• **ФОТ** — фонд оплаты труда (начисленная заработная плата до удержания налогов).*  \n"
            "*• **ФСЗН** — Фонд социальной защиты населения Министерства труда и социальной защиты Республики Беларусь.*  \n"
            "*• **РКО** — расчётно-кассовое обслуживание в банке.*  \n"
            "*• **BYN** — официальная денежная единица Республики Беларусь (белорусский рубль).*  \n"
            "*• **УНП** — учётный номер плательщика.*  \n"
            "*• **ОКПО** — Общегосударственный классификатор предприятий и организаций.*  \n"
            "*• **IBAN** — международный номер банковского счёта.*  \n"
            "*• **БИК** — банковский идентификационный код.*  \n"
            "*• **ЭДО / ЭЦП** — электронный документооборот / электронная цифровая подпись.*"
        )

    elif sa_sec == "⚖️ Договоры, Шлюз и Правки":
        import pandas as pd
        from datetime import datetime as _dt_gw
        from audit_logger import add_contract_revision, add_crm_task, fetch_client_profile, fetch_contract_revisions, fetch_doc_registry, has_signed_contract_for_invoice, update_contract_revision, upsert_doc_registry
        from doc_workflow_engine import CLIENT_ARCHIVES_DIR, detect_scanned_doc_category

        st.subheader("📥 Единый шлюз загрузки сканов и оригиналов (автораспределение и снятие блокеров)")
        gw_u = st.selectbox("Контрагент (логин):", [u for u in users_db if u != "superadmin"] or list(users_db.keys()), key="sa_gw_u")
        gw_file = st.file_uploader("Загрузите скан договора, акта, доп. соглашения, платёжки или квитанции Белпочты:", type=["pdf", "jpg", "jpeg", "png", "docx"], key="sa_gw_file")
        gw_c1, gw_c2 = st.columns([1.4, 1])
        gw_track = gw_c1.text_input("Номер документа / трек-код почты (при наличии):", key="sa_gw_track")
        gw_amt = gw_c2.number_input("Сумма документа / платёжного поручения (BYN):", 0.0, 500000.0, 0.0, 50.0, key="sa_gw_amt")
        if gw_file is not None and st.button("🚀 Загрузить в шлюз и запустить автоматический процесс", type="primary", key="sa_gw_run"):
            cat_d, det_lbl = detect_scanned_doc_category(gw_file.name)
            cp = fetch_client_profile(gw_u)
            today_iso = _dt_gw.now().strftime("%Y-%m-%d")
            ad = CLIENT_ARCHIVES_DIR / gw_u / _dt_gw.now().strftime("%Y-%m")
            ad.mkdir(parents=True, exist_ok=True)
            sp = ad / f"{cat_d}_{gw_file.name}"
            sp.write_bytes(gw_file.read())
            if cat_d == "Договор":
                upsert_doc_registry({"username": gw_u, "org_name": cp.get("org_name", gw_u), "unp": cp.get("unp", ""), "doc_type": "Договор", "doc_num": gw_track or f"БЭ-{today_iso}", "doc_date": today_iso, "edo_status": "Подписан скан (ЭДО)", "paper_status": "Ожидается оригинал почтой", "copies_count": 2, "file_path": str(sp), "notes": f"Скан загружен {today_iso} — открыто право выставления Счёта"})
                add_crm_task(gw_u, cp.get("org_name", gw_u), today_iso, "Высокий", "Выставить Счёт на оплату (подписанный договор получен)", f"Файл: {sp.name}")
            elif cat_d == "Оплата":
                users_db[gw_u]["contract_paid_active"] = True
                save_users_db(users_db)
                upsert_doc_registry({"username": gw_u, "org_name": cp.get("org_name", gw_u), "unp": cp.get("unp", ""), "doc_type": "Платёжное поручение", "doc_num": gw_track or "ПП", "doc_date": today_iso, "edo_status": "Оплата подтверждена", "paper_status": "Не требуется", "copies_count": 1, "file_path": str(sp), "amount_byn": gw_amt})
            elif cat_d == "Почта":
                upsert_doc_registry({"username": gw_u, "org_name": cp.get("org_name", gw_u), "unp": cp.get("unp", ""), "doc_type": "Почтовая квитанция", "doc_num": gw_track or "Квитанция", "doc_date": today_iso, "edo_status": "Отправлено почтой", "paper_status": "Квитанция прикреплена", "copies_count": 1, "postal_track": gw_track, "file_path": str(sp)})
            else:
                upsert_doc_registry({"username": gw_u, "org_name": cp.get("org_name", gw_u), "unp": cp.get("unp", ""), "doc_type": det_lbl, "doc_num": gw_track or gw_file.name, "doc_date": today_iso, "edo_status": "Подписан скан (ЭДО)", "paper_status": "Оригинал получен", "copies_count": 2, "file_path": str(sp)})
            st.success(f"✅ Шлюз распознал документ как «{det_lbl}», сохранил в архив и обновил Реестр!")
            st.rerun()

        st.markdown("---")
        st.subheader("⚡ Исключение для руководителя: Счёт без подписанного договора")
        ex_u = st.selectbox("Контрагент для предварительного счёта:", [u for u in users_db if u != "superadmin"] or list(users_db.keys()), key="sa_ex_u")
        ok_inv, dt_inv, msg_inv = has_signed_contract_for_invoice(ex_u)
        st.info(f"**Статус ворот для `{ex_u}`:** {msg_inv}")
        if not ok_inv:
            ex_reason = st.text_input("Причина выставления счёта без договора (согласование руководителя):", placeholder="Согласовано директором (оплата по счёту-протоколу)", key="sa_ex_rsn")
            if st.button("⚡ Разрешить выставление Счёта без договора (согласование руководителя)", key="sa_ex_btn") and ex_reason.strip():
                cp = fetch_client_profile(ex_u)
                t_iso = _dt_gw.now().strftime("%Y-%m-%d")
                upsert_doc_registry({"username": ex_u, "org_name": cp.get("org_name", ex_u), "unp": cp.get("unp", ""), "doc_type": "Договор", "doc_num": "БЕЗ-ДОГОВОРА", "doc_date": t_iso, "edo_status": "Согласовано без договора руководителем", "paper_status": "По счёту-протоколу", "copies_count": 1, "notes": ex_reason.strip()})
                st.success("✅ Разрешение зафиксировано в Реестре! Теперь можно сформировать Счёт.")
                st.rerun()

        st.markdown("---")
        st.subheader("⚖️ Согласование правок договоров клиентов")
        all_revs = fetch_contract_revisions()
        pending_revs = [r for r in all_revs if "На согласовании" in r["status"]]
        if not pending_revs:
            st.info("Договоров с новыми правками от клиентов на согласовании нет.")
        else:
            sel_rv_i = st.selectbox("Договор с правками:", range(len(pending_revs)), format_func=lambda i: f"v{pending_revs[i]['version_num']} | {pending_revs[i]['username']} | № {pending_revs[i]['contract_num']}")
            rv_obj = pending_revs[sel_rv_i]
            st.warning(rv_obj["risk_comments"])
            st.markdown(rv_obj["diff_html"], unsafe_allow_html=True)
            c_rep = st.text_area("Комментарий / встречная редакция:", key=f"sa_cnt_{rv_obj['rev_id']}")
            b1, b2, b3 = st.columns(3)
            if b1.button("✅ Принять правки", key=f"rv_ok_{rv_obj['rev_id']}", use_container_width=True): update_contract_revision(rv_obj["rev_id"], "Принято Исполнителем", c_rep or "Согласовано."); st.rerun()
            if b2.button("✏️ Встречная редакция", key=f"rv_cnt_{rv_obj['rev_id']}", use_container_width=True): update_contract_revision(rv_obj["rev_id"], "Направлена встречная редакция", c_rep); add_contract_revision(rv_obj["username"], rv_obj["contract_num"], rv_obj["version_num"] + 1, "Исполнитель", "На согласовании клиента", rv_obj["contract_text"], "", "", c_rep); st.rerun()
            if b3.button("❌ Отклонить", key=f"rv_rej_{rv_obj['rev_id']}", use_container_width=True): update_contract_revision(rv_obj["rev_id"], "Отклонено", c_rep or "Отклонено."); st.rerun()

    elif sa_sec == "📦 Пакеты, Почта и Реестр":
        import pandas as pd
        from datetime import datetime as _dt_pk
        from audit_logger import fetch_client_discounts, fetch_client_profile, fetch_doc_registry, fetch_monthly_packages, fetch_price_list, has_signed_contract_for_invoice, upsert_doc_registry, upsert_monthly_package
        from doc_workflow_engine import CLIENT_ARCHIVES_DIR, build_docx_bytes, build_invoice_and_act_html, build_pdf_bytes, calculate_client_tariff_breakdown, get_effective_price_list, load_executor_cfg

        ex_cfg = load_executor_cfg()
        plist_cur = get_effective_price_list(fetch_price_list(), FEATURE_CATALOG)
        st.subheader("📦 Формирование Счёта / Акта (с проверкой ворот подписанного договора)")
        pk_c1, pk_c2, pk_c3 = st.columns(3)
        pk_user = pk_c1.selectbox("Клиент:", [u for u in users_db if u != "superadmin"] or list(users_db.keys()), key="sa_pk_u")
        pk_ym = pk_c2.text_input("Период (ГГГГ-ММ):", value="2026-12", key="sa_pk_ym")
        pk_paid = pk_c3.checkbox("Оплата поступила", value=False, key="sa_pk_paid")
        ok_gate, gate_dt, gate_msg = has_signed_contract_for_invoice(pk_user)
        if not ok_gate:
            st.error(f"⛔ **Блокировка выставления Счёта:** {gate_msg}")
        elif st.button("🚀 Сформировать Счёт и Акт (.docx + .pdf + печать) и записать в Реестр", type="primary", key="sa_pk_gen"):
            cp = fetch_client_profile(pk_user)
            t_c = calculate_client_tariff_breakdown(users_db[pk_user].get("features", []), FEATURE_CATALOG, plist_cur, fetch_client_discounts(pk_user), ex_cfg.get("tax_mode", "USN_NO_VAT"))
            t_iso = _dt_pk.now().strftime("%Y-%m-%d")
            inv_n, act_n, c_n = f"СЧ-{pk_user.upper()}-{pk_ym}", f"АКТ-{pk_user.upper()}-{pk_ym}", f"БЭ-{_dt_pk.now().year}/{cp.get('unp') or pk_user.upper()}-001"
            ad = CLIENT_ARCHIVES_DIR / pk_user / pk_ym
            ad.mkdir(parents=True, exist_ok=True)
            inv_h, inv_t = build_invoice_and_act_html("INVOICE", inv_n, t_iso, pk_ym, c_n, ex_cfg, cp, t_c)
            act_h, act_t = build_invoice_and_act_html("ACT", act_n, t_iso, pk_ym, c_n, ex_cfg, cp, t_c)
            (ad / f"Schet_{pk_ym}.html").write_text(inv_h, encoding="utf-8")
            (ad / f"Schet_{pk_ym}.docx").write_bytes(build_docx_bytes(f"Счёт № {inv_n}", inv_t))
            inv_pdf = ad / f"Schet_{pk_ym}.pdf"; inv_pdf.write_bytes(build_pdf_bytes(f"Счёт № {inv_n}", inv_t))
            (ad / f"Akt_{pk_ym}.html").write_text(act_h, encoding="utf-8")
            (ad / f"Akt_{pk_ym}.docx").write_bytes(build_docx_bytes(f"Акт № {act_n}", act_t))
            act_pdf = ad / f"Akt_{pk_ym}.pdf"; act_pdf.write_bytes(build_pdf_bytes(f"Акт № {act_n}", act_t))
            upsert_monthly_package({"username": pk_user, "period_ym": pk_ym, "contract_num": c_n, "invoice_num": inv_n, "invoice_amount": t_c["total_payable"], "paid_confirmed": 1 if pk_paid else 0, "act_num": act_n, "invoice_file_path": str(inv_pdf), "act_file_path": str(act_pdf)})
            upsert_doc_registry({"username": pk_user, "org_name": cp.get("org_name", pk_user), "unp": cp.get("unp", ""), "doc_type": "Счёт на оплату", "doc_num": inv_n, "doc_date": t_iso, "sent_at": t_iso, "sent_emails": cp.get("emails", ""), "edo_status": "Оплачен" if pk_paid else "Отправлен, ожидает оплаты", "paper_status": "1 экз. для печати", "copies_count": 1, "file_path": str(inv_pdf)})
            upsert_doc_registry({"username": pk_user, "org_name": cp.get("org_name", pk_user), "unp": cp.get("unp", ""), "doc_type": "Акт сдачи-приёмки", "doc_num": act_n, "doc_date": t_iso, "sent_at": t_iso, "sent_emails": cp.get("emails", ""), "edo_status": "Направлен клиенту", "paper_status": "2 экз. для печати / Ожидается возврат оригинала", "copies_count": 2, "file_path": str(act_pdf)})
            st.success(f"✅ Пакет за {pk_ym} сформирован в .docx, .pdf и HTML и внесён в Единый Реестр!")
            st.rerun()

        st.markdown("---")
        st.subheader("📑 Единый Реестр всех документов и светофор контроля оригиналов")
        reg_all = fetch_doc_registry()
        if not reg_all:
            st.info("Реестр документов пока пуст.")
        else:
            missing_origs = [r for r in reg_all if "Ожидается" in r["paper_status"] or "ожидается" in r["edo_status"]]
            if missing_origs:
                st.warning(f"🔔 **Сигнал контроля:** не закрыто электронных сканов или бумажных оригиналов: **{len(missing_origs)} док.**")
            st.dataframe(pd.DataFrame([{"Клиент": r["org_name"] or r["username"], "УНП": r["unp"], "Документ": r["doc_type"], "№": r["doc_num"], "Дата": r["doc_date"], "ЭДО (скан)": r["edo_status"], "Бумажный оригинал": r["paper_status"], "Экз.": r["copies_count"], "Трек почты": r["postal_track"] or "—"} for r in reg_all]), use_container_width=True, hide_index=True)


    elif sa_sec == "📚 Шаблоны и Архив бланков":
        import importlib.util
        _sp_rs = importlib.util.spec_from_file_location("ref_sources_pdf_reports", "kb_engine/ref_sources_pdf_reports.py")
        _rs_mod = importlib.util.module_from_spec(_sp_rs); _sp_rs.loader.exec_module(_rs_mod)
        st.markdown("#### 📚 Динамические PDF-отчёты по фактически используемым источникам референсов")
        st.markdown("&emsp;*Отчёты формируются исключительно из фактически используемых в интерпретациях источников и автоматически актуализируются при пополнении БД.*")
        rc1, rc2 = st.columns(2)
        with rc1:
            st.download_button("📄 Скачать PDF: Общий список источников (без цифр)", data=_rs_mod.build_general_sources_pdf(), file_name="BioExpert_General_Reference_Sources.pdf", mime="application/pdf", use_container_width=True, key="dl_pdf_gen_src")
        with rc2:
            st.download_button("📊 Скачать PDF: Расширенный реестр с цифрами по группам", data=_rs_mod.build_detailed_sources_pdf(), file_name="BioExpert_Detailed_Reference_Registry.pdf", mime="application/pdf", use_container_width=True, key="dl_pdf_det_src")
        st.divider()
        import pandas as pd
        from audit_logger import archive_document_item, fetch_archived_items, fetch_price_list
        from doc_workflow_engine import build_docx_bytes, build_pdf_bytes, get_effective_price_list, get_templates_library, load_executor_cfg, render_printable_html

        ex_cfg = load_executor_cfg()
        plist_cur = get_effective_price_list(fetch_price_list(), FEATURE_CATALOG)
        tpl_lib = get_templates_library(ex_cfg, plist_cur)

        tab_act_tpl, tab_arch_tpl = st.tabs(["📄 АКТУАЛЬНЫЕ ШАБЛОНЫ ДОКУМЕНТОВ (WORD / PDF / ПЕЧАТЬ)", "🗄️ АРХИВ НЕАКТУАЛЬНЫХ И ЗАМЕНЁННЫХ ДОКУМЕНТОВ"])
        with tab_act_tpl:
            cats = list(dict.fromkeys(v["cat"] for v in tpl_lib.values()))
            for cat_name in cats:
                st.markdown(f"#### 📂 {cat_name}")
                for tk, tmeta in tpl_lib.items():
                    if tmeta["cat"] != cat_name:
                        continue
                    with st.expander(f"📝 {tmeta['title']}", expanded=False):
                        st.text_area("Текст шаблона:", value=tmeta["text"], height=220, key=f"tpl_v_{tk}")
                        b1, b2, b3, b4 = st.columns(4)
                        b1.download_button("📥 Word (.docx)", data=build_docx_bytes(tmeta["title"], tmeta["text"]), file_name=f"{tk}.docx", use_container_width=True, key=f"dl_w_{tk}")
                        b2.download_button("📄 PDF (.pdf)", data=build_pdf_bytes(tmeta["title"], tmeta["text"]), file_name=f"{tk}.pdf", mime="application/pdf", use_container_width=True, key=f"dl_p_{tk}")
                        b3.download_button("🖨️ Печать (HTML)", data=render_printable_html(tmeta["title"], tmeta["text"]).encode("utf-8"), file_name=f"{tk}.html", mime="text/html", use_container_width=True, key=f"dl_h_{tk}")
                        if b4.button("🗄️ В архив", key=f"arc_btn_{tk}", use_container_width=True):
                            archive_document_item(cat_name, tmeta["title"], tmeta["text"], "Перемещено в архив Суперадмином")
                            st.success("Перемещено в архив!")
                            st.rerun()

        with tab_arch_tpl:
            arch_list = fetch_archived_items()
            if not arch_list:
                st.info("Архив заменённых шаблонов, прейскурантов и скидок пока пуст.")
            else:
                st.dataframe(pd.DataFrame([{"Дата архивации": a["archived_at"], "Категория": a["category"], "Документ": a["title"], "Причина": a["reason"]} for a in arch_list]), use_container_width=True, hide_index=True)
                sel_a = st.selectbox("Выберите архивный документ для просмотра, выгрузки или печати:", range(len(arch_list)), format_func=lambda i: f"{arch_list[i]['archived_at']} | {arch_list[i]['title']}")
                a_obj = arch_list[sel_a]
                st.text_area("Содержимое архивного документа:", value=a_obj["content_text"], height=220, key=f"arc_txt_{a_obj['arch_id']}")
                ab1, ab2, ab3 = st.columns(3)
                ab1.download_button("📥 Архив Word (.docx)", data=build_docx_bytes(a_obj["title"], a_obj["content_text"]), file_name=f"archive_{a_obj['arch_id']}.docx", use_container_width=True)
                ab2.download_button("📄 Архив PDF (.pdf)", data=build_pdf_bytes(a_obj["title"], a_obj["content_text"]), file_name=f"archive_{a_obj['arch_id']}.pdf", mime="application/pdf", use_container_width=True)
                ab3.download_button("🖨️ Печать архива (HTML)", data=render_printable_html(a_obj["title"], a_obj["content_text"]).encode("utf-8"), file_name=f"archive_{a_obj['arch_id']}.html", mime="text/html", use_container_width=True)

    elif sa_sec == "📈 Аналитика по клиентам и выручке":
        import pandas as pd
        from datetime import datetime as _dt_an
        from audit_logger import fetch_client_profile, fetch_doc_registry, fetch_price_list
        from doc_workflow_engine import get_effective_price_list

        st.subheader("📈 Коммерческая аналитика по клиентам, купленным модулям и выручке")
        reg_docs = fetch_doc_registry()
        plist_an = get_effective_price_list(fetch_price_list(), FEATURE_CATALOG)
        months_an = sorted({d["doc_date"][:7] for d in reg_docs if len(d.get("doc_date", "")) >= 7} | {_dt_an.now().strftime("%Y-%m")}, reverse=True)
        an_ym = st.selectbox("Выберите отчётный месяц (ГГГГ-ММ):", months_an, key="sa_an_ym")

        cli_rows = []
        mod_rev_map: Dict[str, Dict[str, Any]] = {}
        tot_rev_m = tot_rev_all = 0.0

        for u_login, u_data in users_db.items():
            if u_data.get("role") == "superadmin":
                continue
            cp = fetch_client_profile(u_login)
            org_lbl = cp.get("org_name") or u_data.get("full_name", u_login)
            unp_lbl = cp.get("unp") or "—"
            u_feats = set(u_data.get("features", []))
            bought_mods = [plist_an[mk]["title"] for mk in plist_an if mk.startswith("mod_") and mk in u_feats]

            u_pps = [d for d in reg_docs if d["username"] == u_login and ("Платёж" in d["doc_type"] or "Оплата" in d["edo_status"])]
            rev_m = round(sum(float(d.get("amount_byn", 0.0)) for d in u_pps if d["doc_date"].startswith(an_ym)), 2)
            rev_all = round(sum(float(d.get("amount_byn", 0.0)) for d in u_pps), 2)
            tot_rev_m += rev_m; tot_rev_all += rev_all

            has_act_m = any(d["username"] == u_login and d["doc_date"].startswith(an_ym) and "Акт" in d["doc_type"] and "Подписан" in d["edo_status"] for d in reg_docs)
            act_st = "✅ Закрыт" if has_act_m else ("⚠️ Оплачен, Акт не закрыт" if rev_m > 0 else "—")
            cli_rows.append({
                "Предприятие": org_lbl, "Логин": u_login, "УНП": unp_lbl,
                "Купленные модули": ", ".join(bought_mods) or "Нет активных",
                "Кол-во модулей": len(bought_mods),
                f"Выручка за {an_ym} (BYN)": rev_m,
                "Всего принесено денег (BYN)": rev_all,
                f"Статус пакета {an_ym}": act_st,
            })
            for bm in bought_mods:
                mod_rev_map.setdefault(bm, {"clients": 0, "rev_m": 0.0, "rev_all": 0.0})
                mod_rev_map[bm]["clients"] += 1
                mod_rev_map[bm]["rev_m"] += round(rev_m / max(1, len(bought_mods)), 2)
                mod_rev_map[bm]["rev_all"] += round(rev_all / max(1, len(bought_mods)), 2)

        k1, k2, k3 = st.columns(3)
        k1.metric("Активных клиентов (аккаунтов)", f"{len(cli_rows)}")
        k2.metric(f"Выручка за {an_ym} (по п/п)", f"{tot_rev_m:,.2f} BYN".replace(",", " "))
        k3.metric("Общая выручка за всё время", f"{tot_rev_all:,.2f} BYN".replace(",", " "))

        if cli_rows:
            st.markdown("**1. Сводная ведомость по клиентам, модулям и платежам:**")
            st.dataframe(pd.DataFrame(cli_rows), use_container_width=True, hide_index=True)
        if mod_rev_map:
            st.markdown("**2. Доходность по модулям платформы:**")
            st.dataframe(pd.DataFrame([{"Модуль платформы": k, "Клиентов": v["clients"], f"Выручка {an_ym} (BYN)": round(v["rev_m"], 2), "Всего выручка (BYN)": round(v["rev_all"], 2)} for k, v in mod_rev_map.items()]), use_container_width=True, hide_index=True)

    elif sa_sec == "⏱️ Учёт R&D и Стоимость актива":
        import pandas as pd
        import importlib.util
        _sp_rd = importlib.util.spec_from_file_location("rd_effort_tracker", "kb_engine/rd_effort_tracker.py")
        _rd_mod = importlib.util.module_from_spec(_sp_rd); _sp_rd.loader.exec_module(_rd_mod)
        compute_live_rd_metrics, save_ready_modules, refresh_rd_valuation_with_deepseek = _rd_mod.compute_live_rd_metrics, _rd_mod.save_ready_modules, _rd_mod.refresh_rd_valuation_with_deepseek
        from pilot_kb_lab import USD_TO_BYN as _RD_FX
        st.markdown("### ⏱️ Учёт R&D-часов и Рыночная оценка актива «Биоэксперт»")
        st.markdown("&emsp;*Живой трекер учитывает все коммиты, растущую базу знаний, прямые затраты DeepSeek API и разделяет стоимость на фактически работающие модули и идею/архитектуру проекта.*")
        _mod_map = {k: v["label"].replace("Модуль: ", "") for k, v in FEATURE_CATALOG.items() if k.startswith("mod_")}
        _rd = compute_live_rd_metrics(_mod_map, _RD_FX)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Всего R&D часов", f"{_rd['total_hours']} ч", f"Готово: {_rd['ready_hours']} ч | В работе: {_rd['concept_hours']} ч")
        c2.metric("База знаний (фактов / метрик)", f"{_rd['kb_cards']} / {_rd['kb_metrics']}", f"API: ${_rd['api_usd']:.4f} ({_rd['api_byn']:.2f} BYN)")
        c3.metric("Факт работающего (США / РФ)", f"${_rd['markets']['us']['fact_usd']:,.0f} / ${_rd['markets']['ru']['fact_usd']:,.0f}", "По отмеченным модулям + БД")
        c4.metric("Идея и архитектура (США / РФ)", f"${_rd['markets']['us']['idea_usd']:,.0f} / ${_rd['markets']['ru']['idea_usd']:,.0f}", "Заложенные модули и IP")
        st.markdown("#### 🧩 Статус готовности модулей и индивидуальный учёт часов")
        st.markdown("&emsp;*Отметьте галочкой модули, которые закончены и работают как задумано — они учитываются в фактической стоимости, а остальные в оценке идеи и архитектуры.*")
        _new_ready = []
        for idx_r in range(0, len(_rd["mod_cards"]), 3):
            cols_m = st.columns(3)
            for c_m, mc in zip(cols_m, _rd["mod_cards"][idx_r:idx_r+3]):
                with c_m:
                    chk = st.checkbox(f"{mc['title']} ({mc['hours']} ч)", value=mc["is_ready"], key=f"rd_chk_{mc['key']}")
                    if chk: _new_ready.append(mc["key"])
        if set(_new_ready) != {m["key"] for m in _rd["mod_cards"] if m["is_ready"]}:
            save_ready_modules(_new_ready); st.rerun()
        st.markdown("#### 🌍 Сравнительная оценка стоимости на рынках РФ, ЕС и США (Факт + Идея)")
        st.markdown("&emsp;*Консервативная оценка ранней стадии MVP (as-is): РФ $28/ч (коэфф. ×1.15, $0.60/факт БД), ЕС $55/ч (коэфф. ×1.25, $1.20/факт БД), США $85/ч (коэфф. ×1.35, $1.80/факт БД). Незавершённые модули учитываются с дисконтом 50%, в БД учтены только факты, прошедшие ИИ-аудит и контроль качества.*")
        mc1, mc2, mc3 = st.columns(3)
        for col, mk in zip((mc1, mc2, mc3), ("ru", "eu", "us")):
            md = _rd["markets"][mk]
            with col:
                st.info(f"**{md['label']}**\n\n• Факт работающего + БД: **${md['fact_usd']:,.0f}** ({md['fact_byn']:,.0f} BYN)\n\n• Идея, архитектура и R&D: **${md['idea_usd']:,.0f}** ({md['idea_byn']:,.0f} BYN)\n\n• Итого контур: **${md['tot_usd']:,.0f}** ({md['tot_byn']:,.0f} BYN)")
        if st.button("🤖 Объективная рыночная переоценка через DeepSeek (по аналогам, ~0.002 USD)", key="btn_ds_rd_val"):
            refresh_rd_valuation_with_deepseek(load_deepseek_api_key(), _rd); st.rerun()
        if _rd.get("ai_note"): st.success(f"**Объективное резюме DeepSeek ({_rd.get('updated_at','')}):** {_rd['ai_note']}")
        st.markdown("#### 📈 Линия тренда роста стоимости проекта по неделям")
        st.markdown("&emsp;*Динамика отражает еженедельный прирост кодовой базы и наполнение ядра знаний, прошедшего ИИ-аудит и контроль качества.*")
        st.line_chart(pd.DataFrame(_rd["trend"]).set_index("Неделя")[["РФ/СНГ ($)", "Европа ЕС ($)", "США ($)"]])
    elif sa_sec == "🔬 Лаборатория знаний (Пилот RAG)":
        st.markdown("#### 🔬 Научный портал: Боевая фабрика знаний `knowledge_core/`")
        try:
            import threading as _th_bk
            if not st.session_state.get("_daily_bk_dispatched"):
                st.session_state["_daily_bk_dispatched"] = True
                from pilot_kb_lab import ensure_daily_kb_backup
                _th_bk.Thread(target=ensure_daily_kb_backup, daemon=True).start()
            _ensure_bg_worker_started()
        except Exception: pass
        ds_key = load_deepseek_api_key()
        led = get_total_token_ledger_summary()
        bal = fetch_deepseek_account_balance(ds_key) if ds_key else None

        bm1, bm2, bm3, bm4, bm5, bm6 = st.columns([1.2, 1.2, 1.2, 1.2, 1.2, 0.8])
        bm1.metric("💳 Баланс DeepSeek", f"${bal['usd']:.2f}" if bal else ("🟢 Активен" if ds_key else "🔴 Нет ключа"), f"🟢 Активен ({bal['byn']:.2f} BYN)" if bal else "API ключ")
        bm2.metric("📅 Расход за сегодня", f"${led.get('day_usd', 0.0):.2f}", f"{led.get('day_byn', 0.0):.2f} BYN")
        bm3.metric("📆 За 7 дней", f"${led.get('week_usd', 0.0):.2f}", f"{led.get('week_byn', 0.0):.2f} BYN")
        bm4.metric("🗓️ За 30 дней", f"${led.get('month_usd', 0.0):.2f}", f"{led.get('month_byn', 0.0):.2f} BYN")
        bm5.metric("∑ За всё время", f"${led.get('all_usd', 0.0):.2f}", f"{int(led.get('all_tokens', 0)):,} ток.".replace(",", " "))
        if bm6.button("🔄 Обновить", key="btn_refresh_ds_bal", help="Запросить актуальный остаток DeepSeek API"):
            try:
                from kb_engine.deepseek_pricing import sync_ds_pricing_from_web; sync_ds_pricing_from_web(force=True)
            except Exception: pass
            try: fetch_deepseek_account_balance.clear()
            except Exception: pass
            st.rerun()

        key_badge = "🟢 Ключ активен (контакт с DeepSeek API установлен)" if ds_key else "🔴 Требуется API-ключ"
        from kb_engine.deepseek_pricing import render_pricing_memo_markdown as _rpm_vis
        with st.expander("💡 Памятка по актуальным тарифам DeepSeek API (24/7) и экономии до 90% на Context Caching", expanded=False):
            st.markdown(_rpm_vis())
        with st.expander(f"⚙️ Настройки ключа DeepSeek (.env), модели и потоков | {key_badge}", expanded=not bool(ds_key)):
            k1, k2 = st.columns([1.4, 1.2])
            up_env = k1.file_uploader("Загрузить .env с флешки:", type=["env", "txt"], key="rag_env_up")
            if up_env is not None and save_env_key_locally(up_env.getvalue()):
                st.rerun()
            man_k = k2.text_input("Или вставьте ключ (sk-...):", type="password", key="rag_man_key")
            if k2.button("💾 Сохранить ключ", key="rag_save_k_btn") and man_k.strip():
                save_env_key_locally(man_k.strip())
                st.rerun()
            m1, m2, m3 = st.columns([1.4, 0.9, 1.3])
            routing_mode = m1.selectbox("Режим выбора модели:", ["auto", "deepseek-chat", "deepseek-reasoner"], format_func=lambda x: "🤖 Авто-маршрутизация (chat ↔ reasoner)" if x == "auto" else x, key="rag_ds_mod")
            ds_workers = m2.slider("Потоков:", 1, 8, 4, key="rag_ds_wrk")
            rag_src_man = m3.text_input("Резервное имя (для сканов без титула):", placeholder="Автоопределение из файла", key="rag_src_man")
        if ds_key:
            routing_mode = st.session_state.get("rag_ds_mod", "auto")
            ds_workers = st.session_state.get("rag_ds_wrk", 4)
            rag_src_man = st.session_state.get("rag_src_man", "")

        from kb_engine.kb_storage import ensure_jobs_schema as _ejs_top
        _tj_cx = _ejs_top()
        _act_j = _tj_cx.execute("SELECT job_id, file_path, status, cur_vol, tot_vols, step_text, started_at, heartbeat_at FROM jobs WHERE status IN ('queued','running') ORDER BY updated_at DESC LIMIT 1").fetchone()
        if not _act_j:
            _act_j = _tj_cx.execute("SELECT job_id, file_path, status, cur_vol, tot_vols, step_text, started_at, heartbeat_at FROM jobs WHERE job_id LIKE 'BATCH_%' AND job_id != ? ORDER BY updated_at DESC LIMIT 1", (str(st.session_state.get("_dismissed_batch_id", "")),)).fetchone()
        if _act_j:
            _jid_t, _jfp_t, _jst_t, _jcur_t, _jtot_t, _jstep_t, _jstart_t, _jhb_t = _act_j
            _rep_f = Path(str(_jfp_t)).parent / "report.json"
            _rep_d = json.loads(_rep_f.read_text(encoding="utf-8")) if _rep_f.exists() else {}
            if _jst_t in ("queued", "running"):
                _pg_done = int(_rep_d.get("pgs_done") or 0)
                _pg_tot = max(1, int(_rep_d.get("tot_pgs") or 1))
                _cur_f_pgs = int(_rep_d.get("cur_file_pgs") or 0)
                try:
                    _el_min = max(0.1, (datetime.now() - datetime.fromisoformat(str(_jstart_t))).total_seconds() / 60.0)
                except Exception:
                    _el_min = 0.5
                _eff_pgs = min(float(_pg_tot), float(_pg_done) + min(float(_cur_f_pgs) * 0.9, _el_min / 0.85)) if _pg_done == 0 else float(_pg_done)
                _frac = min(0.99, max(0.02, _eff_pgs / _pg_tot)) if _rep_d else min(1.0, max(0.02, float(_jcur_t or 0) / max(1, int(_jtot_t or 1))))
                _lag_s = time.time() - float(_jhb_t or time.time())
                _st_lbl = "🟢 Воркер активно работает" if _lag_s < 35 else ("🟡 Идёт глубокий анализ документа..." if _lag_s < 150 else "🔴 Процесс приостановлен")
                _lr = _tj_cx.execute("SELECT log_json FROM jobs WHERE job_id=?", (_jid_t,)).fetchone(); _j_logs = json.loads(_lr[0] or "[]") if (_lr and _lr[0]) else []
                _v_mins = [float(m) for lg in _j_logs for m in re.findall(r"время\s+([0-9.]+)\s+мин", str(lg)) if float(m) > 3.5]
                from pilot_kb_lab import load_doc_checkpoints
                _ck_all = load_doc_checkpoints()
                _done_set = next((set(v.get("done_vols") or []) for v in _ck_all.values() if str(v.get("file_name","")) and str(v.get("file_name","")) in str(_jfp_t or "")), set())
                _rem_vols = list(range(int(_jcur_t or 1) + 1, int(_jtot_t or 1) + 1))
                _revisit_n = sum(1 for _v in _rem_vols if _v in _done_set)
                _fresh_n = len(_rem_vols) - _revisit_n
                _fresh_mins = [m for m in _v_mins if m >= 8.0]
                _cur_v_el = next((float(m) for m in re.findall(r'прошло\s+([0-9.]+)\s+мин', str(_jstep_t or ''))), 0.0)
                _cur_v_rem = next((float(m) for m in re.findall(r'осталось\s+~?([0-9.]+)\s+мин', str(_jstep_t or ''))), 0.0)
                _is_ocr_now = ("OCR" in str(_jstep_t or "") or "Tesseract" in str(_jstep_t or "") or any(x > 10.0 for x in _v_mins) or (_cur_v_el + _cur_v_rem) > 12.0)
                _def_rate = round(_cur_v_el + _cur_v_rem, 1) if (_cur_v_el + _cur_v_rem) > 12.0 else (21.5 if (_is_ocr_now or _el_min > 7.5) else 4.5)
                _fresh_rate = (sum(_fresh_mins[-3:]) / len(_fresh_mins[-3:])) if _fresh_mins else _def_rate
                _avg_v = ((_revisit_n * 2.5 + _fresh_n * _fresh_rate) / max(1, len(_rem_vols))) if _rem_vols else _def_rate
                import importlib as _imp_e, pilot_kb_lab as _pkl_e
                if not hasattr(_pkl_e, "estimate_job_eta"):
                    _pkl_e = _imp_e.reload(_pkl_e)
                _est_eta_fn = _pkl_e.estimate_job_eta
                _rem_v_cnt = max(0, int(_jtot_t or 1) - int(_jcur_t or 0))
                _rem_p_est = _rem_v_cnt * 20
                if _fresh_mins:
                    _rem_min = max(0.5, round(_est_eta_fn(0, 0, completed_vol_mins=_fresh_mins, rem_vols_count=_rem_v_cnt) - _cur_v_el, 1))
                elif _rep_d and _pg_done > 0:
                    _rem_min = max(0.5, round(max(0.0, _pg_tot - _pg_done) * (_el_min / max(1.0, _pg_done)), 1))
                else:
                    _rem_min = max(0.5, round(_est_eta_fn(0 if _is_ocr_now else _rem_p_est, _rem_p_est if _is_ocr_now else 0) - _cur_v_el, 1))
                _fin_hm = (datetime.now() + timedelta(minutes=_rem_min)).strftime("%H:%M")
                _eta_txt = f"{'Файлов' if _rep_d else 'Томов'}: {_jcur_t}/{_jtot_t} (~{int(_eff_pgs)}/{_pg_tot} стр.) | Прошло: {round(_el_min, 1)} мин | Осталось: ~{_rem_min} мин (финиш ~{_fin_hm} Минск)"
                st.info(f"⚙️ **Фоновый конвейер (`{_jid_t}`):** {_jstep_t} — {_st_lbl}")
                _mc1, _mc2, _mc3 = st.columns([3.2, 1.0, 1.0])
                _mc1.progress(_frac, text=_eta_txt)
                if _mc2.button("🔄 Обновить статус", key="btn_top_job_ref", use_container_width=True): st.rerun()
                if _mc3.button("⏹️ Остановить", key="btn_top_job_stop", use_container_width=True):
                    _tj_cx.execute("UPDATE jobs SET status='paused', updated_at=? WHERE job_id=?", (datetime.now().isoformat(), _jid_t))
                    _tj_cx.commit(); st.rerun()
            elif _jst_t == "done":
                _dc1, _dc2 = st.columns([4.0, 1.0])
                _dc1.success(f"✅ **Последний пакет завершён (`{_jid_t}`):** {_jstep_t}")
                if _dc2.button("✖️ Скрыть отчёт", key="btn_dismiss_batch_rep", use_container_width=True):
                    _tj_cx.execute("UPDATE jobs SET status='archived' WHERE job_id LIKE 'BATCH_%' AND status='done'")
                    _tj_cx.commit(); st.rerun()
                if _rep_d.get("rows"):
                    with st.expander(f"📊 Подробный отчёт по пакету ({len(_rep_d['rows'])} файл. — разрез по файлам, источникам и полноте выгрузки)", expanded=False):
                        import pandas as _pd_rep
                        st.markdown("**1. Сводка по обработанным файлам и полноте извлечения:**")
                        _df_r = _pd_rep.DataFrame([{"Файл": x["file"], "Полезн. стр.": x["pages"], "Извлечено карт.": x["extracted"], "Сохранено в БД": x["saved"], "Числовых норм": x["metrics"], "Полнота (%)": f"{x.get('completeness', 100)}%", "Время (мин)": x["min"], "Расход ($)": x["usd"], "Статус": ("⚠️ Низкая полнота" if x.get("weak") else "✅ Норма")} for x in _rep_d["rows"]])
                        st.dataframe(_df_r, use_container_width=True, hide_index=True)
                        _all_srcs = [s for x in _rep_d["rows"] for s in (x.get("sources") or [])]
                        if _all_srcs:
                            st.markdown("**2. Разрез по извлечённым первоисточникам (`sources`):**")
                            _df_s = _pd_rep.DataFrame([{"Первоисточник": s["source"], "Файл пакета": s["file"], "Карточек": s["cards"], "Числовых норм": s["metrics"]} for s in _all_srcs])
                            st.dataframe(_df_s, use_container_width=True, hide_index=True)
                        _weak_files = [x for x in _rep_d["rows"] if x.get("weak") and Path(x.get("path", "")).exists()]
                        if _weak_files and st.button(f"🔄 Допрогнать слабые файлы через OCR/Reasoner ({len(_weak_files)} шт.)", key="btn_retry_weak_batch"):
                            _wb_dir = Path("backups/_job_queue") / ("BATCH_WEAK_" + datetime.now().strftime("%H%M%S"))
                            _wb_dir.mkdir(parents=True, exist_ok=True)
                            _wb_list = [{"path": x["path"], "name": x["file"], "useful_pages": x["pages"]} for x in _weak_files]
                            (_wb_dir / "manifest.json").write_text(json.dumps({"files": _wb_list, "source_name": "Допрогон слабых файлов пакета", "save_brands": True, "routing_mode": "reasoner", "workers": 4}, ensure_ascii=False), encoding="utf-8")
                            _wjid = "BATCH_WEAK_" + datetime.now().strftime("%H%M%S")
                            _tj_cx.execute("INSERT OR REPLACE INTO jobs (job_id, file_path, file_name, file_hash, source_name, targets_json, save_brands, ai_audit, status, cur_vol, tot_vols, step_text, started_at, updated_at, heartbeat_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (_wjid, str(_wb_dir / "manifest.json"), f"Допрогон ({len(_wb_list)} файл.)", _wjid, "Допрогон слабых файлов", "[]", 1, 1, "queued", 0, len(_wb_list), f"Допрогон {len(_wb_list)} слабых файлов...", datetime.now().isoformat(), datetime.now().isoformat(), time.time()))
                            _tj_cx.commit(); _ensure_bg_worker_started(); st.rerun()


        if st.session_state.get("rag_ds_result"):
            st.error(f"🔔 **Напоминание Суперадмину:** у вас есть **{len(st.session_state['rag_ds_result']['cards'])}** извлечённых карточек, которые **ещё не сохранены** в `knowledge_core/`!")

        st.markdown("""<style>
        [class*="st-key-ana_core_exp"] [data-testid="stExpander"] details > summary,
        [class*="st-key-ana_core_exp"] [data-testid="stExpander"] summary {
            background: linear-gradient(135deg, #f3e8ff, #ede9fe) !important;
            border: 1.5px solid #c4b5fd !important; color: #4c1d95 !important; border-radius: 10px !important;
        }
        [class*="st-key-cmp_b"] button[kind="secondary"] {
            background: #f3e8ff !important; border: 1.5px solid #c4b5fd !important;
            color: #4c1d95 !important; font-weight: 600 !important;
        }
        [class*="st-key-cmp_b"] button[kind="primary"] {
            background: linear-gradient(135deg, #5b21b6, #7c3aed) !important;
            border: 1.5px solid #5b21b6 !important; color: #ffffff !important; font-weight: 700 !important;
        }
        </style>""", unsafe_allow_html=True)
        with st.container(key="ana_core_exp"):
            with st.expander("📊 Аналитика ядра, экономика по источникам и файлы БД (Было -> Стало)", expanded=False):
                from kb_engine.kb_storage import get_kb_conn, get_kb_storage_snapshot, ensure_jobs_schema
                _dcx = ensure_jobs_schema(get_kb_conn())
                _per = st.radio("Период отчёта", ["Сегодня", "7 дней", "30 дней", "Год", "Всё время"], horizontal=True, index=4, key="kb_stat_per")
                _days_map = {"Сегодня": 1, "7 дней": 7, "30 дней": 30, "Год": 365, "Всё время": 9999}
                _cut = (datetime.now() - timedelta(days=_days_map[_per])).isoformat()
                _st_rows = _dcx.execute("SELECT status, COUNT(*) cnt FROM cards GROUP BY status").fetchall()
                _tr_rows = _dcx.execute("SELECT source_tier, COUNT(*) cnt FROM cards GROUP BY source_tier").fetchall()
                _c1, _c2 = st.columns(2)
                _c1.markdown("**Качество карточек (status):** " + " | ".join(f"{r[0]}: {f'{int(r[1]):,}'.replace(',', ' ')}" for r in _st_rows))
                _c2.markdown("**Уровни доказательности (Tier):** " + " | ".join(f"{r[0]}: {f'{int(r[1]):,}'.replace(',', ' ')}" for r in _tr_rows))
                _runs = _dcx.execute("SELECT ts, source_name, pages, cards_added, elapsed_sec, cost_usd, completeness_pct, storage_diff_json FROM ingest_runs WHERE ts >= ? AND source_name NOT LIKE 'PILOT_%' ORDER BY id DESC LIMIT 20", (_cut,)).fetchall()
                if _runs:
                    st.dataframe([{"Дата": r[0][:16], "Источник": r[1][:45], "Стр.": r[2], "Карт.": (f"{int(r[3]):,}".replace(",", " ") if r[3] is not None else "—"), "Время (с)": (f"{float(r[4]):,.1f}".replace(",", " ") if r[4] is not None else "—"), "Расход ($)": r[5], "Полнота (%)": r[6]} for r in _runs], use_container_width=True)
                    if _runs[0][7]: st.caption("💾 Последнее изменение файлов БД: " + " | ".join(re.sub(r"[0-9]{4,}(?:\.[0-9]+)?", lambda m: f"{float(m.group(0)):,.1f}".replace(",", " ") if "." in m.group(0) else f"{int(m.group(0)):,}".replace(",", " "), s) for s in json.loads(_runs[0][7])))
                @st.cache_data(ttl=60, show_spinner=False)
                def _cached_dt_dash():
                    from kb_engine.kb_storage import get_digital_twins_dashboard_data
                    return get_digital_twins_dashboard_data()
                _dt = _cached_dt_dash()
                if True:
                    import importlib, kb_engine.kb_storage as _kbs_re
                    importlib.reload(_kbs_re)
                    _cached_dt_dash.clear()
                    _dt = _kbs_re.get_digital_twins_dashboard_data()
                _sh_icons = {"cattle": "🐄", "swine": "🐖", "poultry": "🐔", "small_ruminants": "🐑", "equine": "🐎", "pets": "🐕", "general": "🌐"}
                _rk = _dt.get("ranks") or dict()
                st.markdown("#### 📊 Компас базы знаний: 5 разрядов активов платформы")
                st.dataframe([
                    {"Разряд базы знаний": "1. Научные карточки (cards)", "Всего в БД": f"{_rk.get('cards_total', 0):,}".replace(",", " "), "Подтверждено / Активно": f"{int(_rk.get('cards_verified', 0)):,}".replace(",", " ") + " (confirmed + part.)", "Ориентир (Этап 1)": "98 280 (7 слоёв × 14 040)", "Назначение": "Фактологическое и патогенетическое ядро RAG"},
                    {"Разряд базы знаний": "2. Числовые референсы и пороги (metrics)", "Всего в БД": f"{_rk.get('metrics_total', 0):,}".replace(",", " "), "Подтверждено / Активно": "Шлюз MetricResolver", "Ориентир (Этап 1)": "84 000 (7 слоёв × 12 000)", "Назначение": "Нормы крови, КЩС, PBPK Kp, MRL, рационы"},
                    {"Разряд базы знаний": "3. Клинические гипотезы (Матрица сомнения)", "Всего в БД": _rk.get("hypotheses_active", 0), "Подтверждено / Активно": f"{_rk.get('hypothesis_pairs', 0)} симм. пар A↔B", "Ориентир (Этап 1)": "120 активных гипотез", "Назначение": "Дифференциальная диагностика по стадиям"},
                    {"Разряд базы знаний": "4. Официальные инструкции (препараты)", "Всего в БД": _rk.get("instructions_total", 0), "Подтверждено / Активно": f"{_rk.get('instructions_total', 0)} (Tier 2 v2.0)", "Ориентир (Этап 1)": "1 000 препаратов", "Назначение": "Подбор АДВ, доз, каренции и противопоказаний"},
                    {"Разряд базы знаний": "5. Клинические и пат.-анат. кейсы (cases)", "Всего в БД": _rk.get("cases_total", 0), "Подтверждено / Активно": "Верифицированные разборы", "Ориентир (Этап 1)": "500 эталонных кейсов", "Назначение": "Валидация на реальных хозяйствах"},
                ], use_container_width=True, hide_index=True)
                st.markdown("#### 🧬 Цифровые двойники по видам")
                for _sk, _sinfo in _dt["shards"].items():
                    _cnt_s, _tgt_s, _pct_s = _sinfo.get("verified", 0), _sinfo["target"], _sinfo["pct"]
                    _unv_s = max(0, _sinfo["total"] - _cnt_s)
                    _st_lbl = "🟢 Насыщенный двойник" if _pct_s >= 70.0 else ("🟡 Базовый минимум" if _pct_s >= 25.0 else "🔴 Начальное наполнение")
                    st.caption("Единый стандарт: 13 систем × 6 уровней = 78 узлов | цель: 14 040 карт. + 12 000 метрик на вид") if _sk == "cattle" else None
                    st.progress(min(1.0, _cnt_s / max(1, _tgt_s)), text=f"{_sh_icons.get(_sk, '')} **{_sinfo['label']}**: **{f'{_cnt_s:,}'.replace(',', ' ')} / {f'{_tgt_s:,}'.replace(',', ' ')}** карт. ({_pct_s}%) — {_st_lbl} | всего в БД: **{f'{_sinfo["total"]:,}'.replace(',', ' ')}** (на сверке/конфл.: **{f'{_unv_s:,}'.replace(',', ' ')}**) | 📏 метрик: **{f'{_sinfo.get("metrics", 0):,}'.replace(',', ' ')} / 12 000** | 🧩 узлов глубины: **{_sinfo.get('nodes_closed', 0)} / {_sinfo.get('nodes_total', 78)}**")
                _sh_keys = list(_dt["shards"].keys())
                _sel_sk = st.selectbox("Выберите вид для детального анализа глубины и пробелов:", _sh_keys, format_func=lambda x: f"{_sh_icons.get(x, '')} {_dt['shards'][x]['label']}", key="dt_shard_sel")
                _sys_map = _dt["systems_by_shard"][_sel_sk]
                _lvl_map = (_dt.get("levels_by_shard") or dict()).get(_sel_sk, dict())
                _gen_sys = _dt["systems_by_shard"]["general"] if _sel_sk != "general" else dict()
                _gen_lvl = _dt["levels_by_shard"]["general"] if _sel_sk != "general" else dict()
                _ctab = st.session_state.setdefault("cmp_active_tab", 0)
                _bc1, _bc2, _bc3 = st.columns(3)
                if _bc1.button("🧬 13 систем организма", key="cmp_b0", type="primary" if _ctab == 0 else "secondary", use_container_width=True): st.session_state["cmp_active_tab"] = 0; st.rerun()
                if _bc2.button("🔬 6 уровней организации", key="cmp_b1", type="primary" if _ctab == 1 else "secondary", use_container_width=True): st.session_state["cmp_active_tab"] = 1; st.rerun()
                if _bc3.button("📖 Методология и принципы компаса", key="cmp_b2", type="primary" if _ctab == 2 else "secondary", use_container_width=True): st.session_state["cmp_active_tab"] = 2; st.rerun()
                if _ctab == 0:
                    _rows_s, _defs = list(), list()
                    for _sn, _sd in _sys_map.items():
                        _p = _sd["pct"]
                        _fl = "🔴 Критический пробел (<25%)" if _p < 25.0 else ("🟡 Базовый минимум (25–69%)" if _p < 70.0 else "🟢 Насыщено (≥70%)")
                        if _p < 25.0: _defs.append(_sn)
                        _rows_s.append({"Система организма / контур": _sn, "Видовых карт": f"{_sd['count']:,}".replace(",", " "), "Подтверждено": f"{_sd['verified']:,}".replace(",", " "), "Общий слой": (f"{_gen_sys.get(_sn, dict()).get('count', 0):,}".replace(",", " ") if _sel_sk != "general" else "—"), "Цель (6 ур. × 180)": f"{_sd['target']:,}".replace(",", " "), "Покрытие (%)": _p, "Статус": _fl})
                    st.dataframe(_rows_s, use_container_width=True, hide_index=True)
                    if _defs: st.caption("🎯 Приоритетные пробелы (< 25% видового покрытия): " + ", ".join(_defs))
                    _gp1, _gp2 = st.columns([2.2, 1.3], vertical_alignment="bottom")
                    _all_sys_ord = _defs + [k for k in _sys_map.keys() if k not in _defs]
                    _gap_org = _gp1.selectbox("🔭 Подобрать литературу для закрытия пробела (система):", _all_sys_ord, format_func=lambda s: f"🔴 {s}" if s in _defs else s, key="rag_gap_sys_sel")
                    if _gp2.button("🔭 Подобрать первоисточники (DeepSeek)", key="rag_gen_gap_btn", type="primary", use_container_width=True):
                        if not ds_key: st.error("Подключите DEEPSEEK_API_KEY!")
                        else:
                            with st.spinner("Подбираем фундаментальные первоисточники..."):
                                add_r = generate_literature_recommendations_for_gap(_dt["shards"][_sel_sk]["label"], _gap_org, ds_key)
                                st.success(f"✅ В Реестр источников добавлено рекомендаций: **{add_r}**!"); st.rerun()
                elif _ctab == 1:
                    _rows_l = list()
                    for _ln, _ld in _lvl_map.items():
                        _pl = _ld["pct"]
                        _fll = "🔴 Критический пробел (<25%)" if _pl < 25.0 else ("🟡 Базовый минимум (25–69%)" if _pl < 70.0 else "🟢 Насыщено (≥70%)")
                        _rows_l.append({"Уровень организации живого": _ln, "Видовых карт": f"{_ld['count']:,}".replace(",", " "), "Подтверждено": f"{_ld['verified']:,}".replace(",", " "), "Общий слой": (f"{_gen_lvl.get(_ln, dict()).get('count', 0):,}".replace(",", " ") if _sel_sk != "general" else "—"), "Цель (13 сист. × 180)": f"{_ld['target']:,}".replace(",", " "), "Покрытие (%)": _pl, "Статус": _fll})
                    st.dataframe(_rows_l, use_container_width=True, hide_index=True)
                else:
                    st.markdown("""**1. Принцип равноправия видов и матрица `13 систем × 6 уровней = 78 узлов`:**
Биологическая сложность не зависит от хозяйственной значимости вида: ко всем 6 видам (КРС, Свиньи, Птица, МРС, Лошади, МДЖ) применяется единый стандарт глубины по **13 направлениям** (включая нервную, эндокринную, опорно-двигательную и покровную системы) на **6 иерархических уровнях** (организменный, системный, органный, тканевый, клеточный, молекулярно-биохимический).

**2. Научно-инженерное обоснование целевых цифр:**
* **Карточки (`180` уникальных верифицированных карточек на узел × `78` узлов = `14 040` карт./вид):** каждый узел объединяет 4 вектора: *Физиология/норма* по 6–8 возрастным/продуктивным фазам (~30 карт.), *Патогенез, клиника и патанатомия* по 12–18 основным синдромам (~75 карт.), *Диагностика и маркеры* (~35 карт.) и *Терапия/PBPK/профилактика* (~40 карт.). Выбор среднего порога насыщения `180` вместо искусственного максимума (`500+`) обусловлен работой семантического дедупликатора (`Jaccard >= 0.75` и косинусное сходство `> 0.90`): после ~14 000 уникальных атомарных фактов на вид новые источники начинают дублировать уже записанные тезисы.
* **Числовые референсы (`12 000` метрик на вид):** рассчитываются из ~500 измеряемых параметров организма по 13 системам (биохимия, гематология, гормоны, микроэлементы, КЩС, физиология, `Kp` PBPK, `MRL`, нормы рационов) × ~24 возрастных, физиологических, стадийных и литературных среза.
* **Гипотезы «Матрицы сомнения» (`120` активных гипотез):** обеспечивают дифференциальную диагностику основных метаболических, органных и инфекционных синдромов с симметричными парами альтернатив `A ↔ B`.
* **Шкала честных статусов готовности:** `🔴 Критический пробел (< 25%)` — требуется первоочередная загрузка профильной литературы; `🟡 Базовый минимум (25–69%)` — рабочая опора для консультаций, нужно углубление; `🟢 Насыщено (≥ 70%)` — полноценный промышленный контур. Видовой слой никогда не смешивается с общим слоем `General`.""")
            _snap = get_kb_storage_snapshot()
            st.caption("🗄️ Текущий вес файлов ядра: " + " | ".join(f"{k}: {f"{float(v['kb']):,.1f}".replace(",", " ")} КБ" for k, v in _snap.items()))
            from kb_engine.cloud_sync_pack import get_cloud_sync_status
            _cs = get_cloud_sync_status()
            _ico = {"green": "🟢", "yellow": "🟡", "red": "🔴"}.get(_cs.get("status", "green"), "🟢")
            st.caption(f"{_ico} Облачный слепок (Вариант В): **{_cs.get('gz_mb', 0)} МБ** (порог 🟢 < 70 МБ / 🔴 > 85 МБ, режим: `{_cs.get('mode', 'git')}`)")

        _render_global_active_jobs()
        from kb_engine.kb_storage import ensure_jobs_schema as _ejs_u
        _has_active_job = bool(_ejs_u().execute("SELECT 1 FROM jobs WHERE status IN (?,?)", ("running", "queued")).fetchone())
        _ug_gen = int(st.session_state.get("rag_up_gen", 0))
        _upc1, _upc2 = st.columns([3.2, 1.0])
        up_files = None if _has_active_job else _upc1.file_uploader("Загрузить научный источник или пачку сканов (PDF, DOCX, XLSX/CSV, HTML, TXT, фото/сканы JPG/PNG/TIFF/GIF):", accept_multiple_files=True, key=f"rag_up_file_{_ug_gen}")
        if not _has_active_job:
            _upc2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            if _upc2.button("🗑️ Очистить файлы", key="btn_clr_rag_files", use_container_width=True):
                st.session_state["rag_up_gen"] = _ug_gen + 1
                st.session_state.pop("rag_ds_result", None)
                st.rerun()
        if up_files:
            up_files = sorted(up_files, key=lambda f: [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", f.name)])
            up_rag_doc = up_files[0]
            doc_label = up_rag_doc.name if len(up_files) == 1 else f"{up_rag_doc.name} (+ ещё {len(up_files)-1} файл.)"
            batch_sig = hashlib.md5("|".join(f"{f.name}:{f.size}" for f in up_files).encode("utf-8")).hexdigest()
            cached_pkg = st.session_state.get("rag_parsed_cache")
            if cached_pkg and cached_pkg.get("sig") == batch_sig:
                pages, scan = cached_pkg["pages"], cached_pkg["scan"]
            else:
                import time as _tm
                from kb_engine.multiformat_loader import load_document_pages
                file_items = [(f.name, f.getvalue()) for f in up_files]
                if len(file_items) == 1 and file_items[0][0].lower().endswith(".pdf"):
                    from pilot_kb_lab import probe_large_pdf_plan, process_pdf_volume_with_audit, get_volume_coverage_report
                    _p_cache = st.session_state.get("rag_pdf_plan_cache") or {}
                    if _p_cache.get("sig") == batch_sig:
                        _plan = _p_cache["plan"]
                    else:
                        _plan = probe_large_pdf_plan(file_items[0][1], file_items[0][0], 20)
                        st.session_state["rag_pdf_plan_cache"] = {"sig": batch_sig, "plan": _plan}
                    if _plan["total_pages"] >= 20:
                        _tot_v = len(_plan["volumes"])
                        _done_set = set(_plan["done_vols"])
                        from kb_engine.kb_storage import ensure_jobs_schema as _ejs
                        _is_busy = bool(st.session_state.get("vol_pipe_running", False)) or bool(_ejs().execute("SELECT 1 FROM jobs WHERE file_hash=? AND status IN (?,?)", (_plan["file_hash"], "queued", "running")).fetchone())
                        if 0 < len(_done_set) < _tot_v:
                            st.warning(f"⏸️ **Источник частично обработан:** готово **{len(_done_set)} из {_tot_v} томов**, в базе сохранено **{_plan['saved_cards']} карт.** Доступно продолжение с места прерывания (**Том {min(set(range(1, _tot_v+1)) - _done_set)}/{_tot_v}**).")
                            _rem_cnt = max(0, _tot_v - len(_done_set))
                            _v_times = [float(m) for lg in st.session_state.get("vol_run_log", []) for m in re.findall(r"время\s+([0-9.]+)\s+мин", str(lg)) if float(m) > 4.0]
                            _v_usds = [float(u) for lg in st.session_state.get("vol_run_log", []) for u in re.findall(r"расход\s+([0-9.]+)\s+USD", str(lg)) if float(u) > 0]
                            _live_min = round(_rem_cnt * min(sum(_v_times)/len(_v_times), 16.5), 1) if _v_times else _plan["est_total_min"]
                            _live_usd = round(_rem_cnt * (sum(_v_usds)/len(_v_usds)), 3) if _v_usds else _plan["est_total_usd"]
                            st.caption(f"⏱️ Прогноз остатка (адаптивно): ~{_live_min:.1f} мин | 💰 Смета остатка (DeepSeek 24/7 + Cache): ~{_live_usd:.3f} USD (~{_live_usd*3.25:.2f} BYN) | Без кэша: ~{_plan['est_off_usd']:.2f} USD (~{_plan['est_off_byn']:.2f} BYN).")
                        else:
                            _t_tag = f"⚡ Единый тариф DeepSeek 24/7 с Context Caching (без кэша: ~{_plan.get('est_off_usd', _plan['est_off_byn']/3.25):.2f} USD / {_plan['est_off_byn']:.2f} BYN)"
                            st.info(f"📦 **Автономный конвейер крупного PDF `{file_items[0][0]}` ({_plan['total_pages']} стр. -> {_tot_v} томов, OCR: {_plan.get('ocr_pct',0)}%):** готово: **{len(_done_set)}/{_tot_v}** | По этому файлу в БД: **{_plan['saved_cards']} карт.** | Время: **~{_plan.get('est_total_min',0)} мин** | Полная смета: **~{_plan.get('est_total_usd', _plan['est_total_byn']/3.25):.3f} USD ({_plan['est_total_byn']:.2f} BYN)** — {_t_tag}")
                        _x1_key = f"xray1_{_plan.get('file_hash', file_items[0][0])}"
                        if _x1_key not in st.session_state:
                            if len(file_items[0][1]) > 8_000_000 and str(file_items[0][0]).lower().endswith(".pdf"):
                                import pymupdf as _pm_xr
                                _doc_xr = _pm_xr.open(stream=file_items[0][1], filetype="pdf")
                                _fast_pgs = []
                                for _pi_x in range(len(_doc_xr)):
                                    _tx_x = (_doc_xr[_pi_x].get_text("text") or "").strip()
                                    _fast_pgs.append({"page": _pi_x + 1, "text": _tx_x, "layer": "text" if len(_tx_x) >= 40 else "ocr"})
                                st.session_state[_x1_key] = prescan_document_value_and_cost(_fast_pgs, file_items[0][1], file_items[0][0], 0)
                            else:
                                _s_p1 = load_document_pages(file_items[0][0], file_items[0][1])
                                st.session_state[_x1_key] = prescan_document_value_and_cost(_s_p1, file_items[0][1], file_items[0][0], 0)
                        _s_sc1 = st.session_state[_x1_key]
                        if _s_sc1.get("domain_warning"):
                            st.error(_s_sc1["domain_warning"])
                        _ocr_n1 = f" (в т.ч. OCR: {len(_s_sc1['ocr_pages'])} стр.)" if _s_sc1.get("ocr_pages") else ""
                        st.info(
                            f"🔍 **Предварительный рентген файла `{file_items[0][0]}` (0 токенов):**\n\n"
                            f"• **Язык документа:** {_s_sc1['language']}\n\n"
                            f"• **Полезных страниц:** {len(_s_sc1['useful_pages'])} из {_s_sc1['total_pages']}{_ocr_n1}\n\n"
                            f"• **Индекс научной плотности и ценности:** {_s_sc1['value_score_pct']}% (обнаружено {_s_sc1['metrics_detected']} числовых показателей)\n\n"
                            f"• **Прогноз времени (полный конвейер с аудитом и БД):** ~{_plan.get('est_total_min', 0)} мин\n\n"
                            f"• **Ожидаемая стоимость (с учётом аудита и кэша):** ~{_plan.get('est_total_usd', _plan['est_total_byn']/3.25):.3f} USD ({_plan['est_total_byn']:.2f} BYN)"
                        )
                        _bib_k = f"bib_title_{batch_sig}"
                        _bib_try_k = f"bib_tried_{batch_sig}"
                        if not st.session_state.get(_bib_try_k) and ds_key:
                            from pilot_kb_lab import detect_document_biblio_title as _dbt
                            st.session_state[_bib_k] = _dbt(file_items[0][1], file_items[0][0], ds_key)
                            st.session_state[_bib_try_k] = True
                        _auto_bib = st.session_state.get(_bib_k, "")
                        _inh_clean = _plan["inherited_source"] if (_plan.get("inherited_source") and _plan["inherited_source"] != _plan["file_name"]) else ""
                        _bs1, _bs2 = st.columns([4.4, 1.1], vertical_alignment="bottom")
                        _v_src = _bs1.text_input("📚 Название источника для всех томов", value=_auto_bib or _inh_clean or rag_src_man.strip() or _plan["file_name"], disabled=_is_busy, key="vol_src_inp")
                        if _bs2.button("🔄 Определить заново", key="vol_bib_retry_btn", disabled=(_is_busy or not ds_key), use_container_width=True):
                            st.session_state.pop(_bib_k, None); st.session_state.pop(_bib_try_k, None); st.rerun()
                        _vc1, _vc2 = st.columns(2)
                        _v_br = _vc1.checkbox("🏷️ Сохранять торговые марки (brand_names)", value=True, disabled=_is_busy, key="vol_br_chk")
                        _v_aud = _vc2.checkbox("🎯 ИИ-аудит полноты с автодобором пропусков", value=True, disabled=_is_busy, key="vol_aud_chk")
                        _cov = get_volume_coverage_report(_plan["file_hash"], _plan["total_pages"], 20)
                        _low_vols = [x["vol"] for x in _cov if x["low"]]
                        with st.expander(f"📊 Аудитор полноты монографии (слабых томов: {len(_low_vols)} из {_tot_v})", expanded=False):
                            st.caption(" | ".join([f"Т.{x['vol']:02d}: {x['cards']}к/{x['metrics']}м{'⚠️' if x['low'] else ''}" for x in _cov]))
                        _rem_v = [i + 1 for i in range(_tot_v) if (i + 1) not in _done_set]
                        _c_go, _c_stop, _c_fix = st.columns([2, 1, 2])
                        from pilot_kb_lab import check_source_already_ingested as _csai
                        _dup_chk = _csai(_plan["file_hash"], _plan["file_name"], _v_src.strip())
                        _allow_re = False
                        if _dup_chk["already_processed"] and not _done_set:
                            st.error(f"🛑 **Источник уже обработан ранее:** {_dup_chk['info']}. Повторная обработка заблокирована во избежание дублей и расхода API.")
                            _allow_re = st.checkbox("⚠️ Осознанно разрешить повторную обработку этого источника", value=False, key="vol_allow_re_chk")
                        _block_dup = bool(_dup_chk["already_processed"] and not _done_set and not _allow_re)
                        _go_lbl = "⏳ Выполняется обработка..." if _is_busy else ("🛑 Уже в базе (заблокировано)" if _block_dup else (f"▶️ Продолжить с Тома {_rem_v[0]}/{_tot_v}" if _rem_v and _done_set else (f"🚀 Запустить полную обработку ({_tot_v} томов)" if _rem_v else "✅ Все тома пройдены")))
                        if _c_go.button(_go_lbl, type="primary", disabled=(_is_busy or not _rem_v or _block_dup), key="vol_go_btn"):
                            st.session_state.pop("rag_pdf_plan_cache", None)
                            st.session_state["vol_pipe_running"] = False
                            st.session_state["vol_pipe_targets"] = _rem_v
                            _qdir = Path("backups/_job_queue"); _qdir.mkdir(parents=True, exist_ok=True)
                            _qpath = _qdir / (_plan["file_hash"] + ".pdf"); _qpath.write_bytes(file_items[0][1])
                            from kb_engine.kb_storage import ensure_jobs_schema
                            _jcx = ensure_jobs_schema()
                            _jid = "JOB_" + _plan["file_hash"] + "_" + datetime.now().strftime('%H%M%S')
                            _jcx.execute("INSERT OR REPLACE INTO jobs (job_id, file_path, file_name, file_hash, source_name, targets_json, save_brands, ai_audit, status, cur_vol, tot_vols, step_text, started_at, updated_at, heartbeat_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (_jid, str(_qpath), doc_label, _plan["file_hash"], _v_src.strip() or doc_label, json.dumps(_rem_v), int(_v_br), int(_v_aud), "queued", len(_done_set), _tot_v, "Поставлено в очередь...", datetime.now().isoformat(), datetime.now().isoformat(), time.time()))
                            _jcx.commit(); _ensure_bg_worker_started()
                            st.session_state["vol_pipe_stop"] = False; st.session_state["vol_run_log"] = []
                            st.rerun()
                        if _c_stop.button("⏹️ Пауза / Стоп", disabled=(not _is_busy), key="vol_stop_btn"):
                            from kb_engine.kb_storage import ensure_jobs_schema; _scx = ensure_jobs_schema(); _scx.execute("UPDATE jobs SET status=? WHERE file_hash=? AND status IN (?,?)", ("paused", _plan["file_hash"], "queued", "running")); _scx.commit()

                            st.session_state["vol_pipe_stop"] = True
                            st.warning("⏹️ Запрошена остановка: конвейер остановится сразу после завершения текущего тома.")
                        pass

                        if _low_vols and len(_done_set) == _tot_v:
                            if _c_fix.button(f"🎯 Допрогнать слабые тома ({len(_low_vols)} шт.) через Tesseract 5", disabled=_is_busy, key="vol_fix_low_btn"):
                                import sqlite3 as _sq
                                from pilot_kb_lab import save_doc_checkpoint, load_doc_checkpoints
                                _ck_all = load_doc_checkpoints().get(_plan["file_hash"], {})
                                _ck_all["inherited_source"] = _v_src.strip()
                                save_doc_checkpoint(_plan["file_hash"], _ck_all)
                                with _sq.connect("rag_llm_cache.sqlite") as _cx:
                                    _cx.execute("DELETE FROM llm_cache")
                                st.session_state["vol_pipe_running"] = True
                                st.session_state["vol_pipe_targets"] = _low_vols
                                st.session_state["vol_pipe_stop"] = False; st.session_state["vol_run_log"] = []
                                st.rerun()
                        if _is_busy and ds_key:
                            _targets = st.session_state.get("vol_pipe_targets", [])
                            _vp = st.progress(0, text="Инициализация автономного конвейера...")
                            _step_box = st.empty()
                            for _k, _vi in enumerate(_targets, 1):
                                from pilot_kb_lab import load_doc_checkpoints as _ldc
                                if _vi in set(_ldc().get(_plan["file_hash"], {}).get("done_vols", [])): continue
                                from pilot_kb_lab import load_doc_checkpoints as _ldc
                                if _vi in set(_ldc().get(_plan["file_hash"], {}).get("done_vols", [])): continue
                                if st.session_state.get("vol_pipe_stop"):
                                    break
                                _ps, _pe = _plan["volumes"][_vi - 1]
                                def _upd_step(s_no, s_tot, s_msg):
                                    _vp.progress(((_k - 1) + (s_no - 1) / s_tot) / max(1, len(_targets)), text=f"⚙️ Том {_vi}/{_tot_v} (стр. {_ps}–{_pe}) [{_k}/{len(_targets)}]")
                                    _step_box.info(f"🔄 **Шаг {s_no}/{s_tot}:** {s_msg}")
                                _vr = process_pdf_volume_with_audit(file_items[0][1], file_items[0][0], _vi, _ps, _pe, ds_key, routing_mode, 4, _v_src.strip(), _v_br, _v_aud, step_cb=_upd_step)
                                _ic = "🟢" if _vr["recall_pct"] >= 85 else ("🟡" if _vr["recall_pct"] >= 60 else "🔴")
                                st.session_state.setdefault("vol_run_log", []).append(f"{_ic} **Том {_vi}/{_tot_v} (стр. {_ps}-{_pe}):** +{_vr['saved']} карт., полнота {_vr['recall_pct']}%, расход ")
                            if st.session_state.get("vol_run_log"):
                                st.info("📋 **Журнал обработки томов:**\n\n" + "\n\n".join(st.session_state["vol_run_log"]))
                            st.session_state["vol_pipe_running"] = False
                            st.session_state["vol_pipe_stop"] = False; st.session_state["vol_run_log"] = []
                            st.rerun()
                        st.stop()
                _bib_k = f"bib_title_{batch_sig}"
                if _bib_k not in st.session_state and ds_key:
                    from pilot_kb_lab import detect_document_biblio_title as _dbt
                    st.session_state[_bib_k] = _dbt(file_items[0][1], file_items[0][0], ds_key)
                raw_b = b"".join(b for _, b in file_items)
                pbar = st.progress(0, text=f"🔍 Распознавание и санитарный разбор: 0 из {len(file_items)}...")
                t0 = _tm.time()
                res_lists = []
                for idx, (fname, fbytes) in enumerate(file_items, 1):
                    res_lists.append(load_document_pages(fname, fbytes))
                    el = _tm.time() - t0
                    eta = round((el / idx) * (len(file_items) - idx))
                    pbar.progress(idx / len(file_items), text=f"🔍 Распознавание и разбор: {idx} из {len(file_items)} (прошло {int(el)}с, осталось ~{eta}с)...")
                pbar.empty()
                pages = []
                for sub in res_lists:
                    for pg in (sub or []):
                        pg["page"] = len(pages) + 1
                        pages.append(pg)
                scan = prescan_document_value_and_cost(pages, raw_b, doc_label, 0)
                st.session_state["rag_parsed_cache"] = {"sig": batch_sig, "pages": pages, "scan": scan, "res_lists": res_lists}
            eff_workers = int(scan.get("recommended_workers") or ds_workers)
            if scan["dup_warning"]:
                st.error(scan["dup_warning"])
            if scan.get("domain_warning"):
                st.error(scan["domain_warning"])
            ocr_note = f" (в т.ч. OCR: {len(scan['ocr_pages'])} стр.)" if scan["ocr_pages"] else ""
            if scan["unreadable_scans"]:
                st.warning(f"⚠️ На страницах {scan['unreadable_scans']} отсутствует текстовый слой (требуется Tesseract OCR или повторный скан).")
            file_items = [(f.name, f.getvalue()) for f in up_files]
            res_lists = (st.session_state.get("rag_parsed_cache") or {}).get("res_lists") or []
            _per_file_lines = ""
            if len(file_items) > 1 and len(res_lists) == len(file_items):
                _pf_parts = []
                for (_fn_i, _), _sub_i in zip(file_items, res_lists):
                    _u_i = sum(1 for _p in (_sub_i or []) if len(str(_p.get("text") or "").strip()) >= 120)
                    _pf_parts.append(f"`{_fn_i}`: {_u_i}/{len(_sub_i or [])} пол. стр.")
                _per_file_lines = "• **Состав пакета:** " + " · ".join(_pf_parts) + "\n\n"
            _hdr_xray = f"пакета ({len(file_items)} файл.)" if len(file_items) > 1 else f"файла `{doc_label}`"
            st.info(
                f"🔍 **Предварительный рентген {_hdr_xray} (0 токенов):**\n\n"
                f"{_per_file_lines}"
                f"• **Язык документа:** {scan['language']}\n\n"
                f"• **Полезных страниц (итого):** {len(scan['useful_pages'])} из {scan['total_pages']}{ocr_note}\n\n"
                f"• **Индекс научной плотности и ценности:** {scan['value_score_pct']}% (обнаружено {scan['metrics_detected']} числовых показателей)\n\n"
                f"• **Прогноз времени (полный конвейер с аудитом и БД):** ~{max(1.0, round(len(scan['useful_pages']) * 0.85, 1))} мин\n\n"
                f"• **Ожидаемая стоимость (с учётом аудита и кэша):** ~{scan['est_usd']:.3f} USD ({scan['est_byn']:.2f} BYN)"
            )
            from kb_engine.deepseek_pricing import estimate_batch_cache_economics, render_pricing_memo_markdown
            _sb_n = max(1, (len(scan['useful_pages']) + 4) // 5)
            _sec_ec = estimate_batch_cache_economics(_sb_n, 950, 2100, 1200)
            st.caption(f"⚡ Экономика кэша пакета: батчей **{_sec_ec['batches']}** | Cache Hit ($0.028/1M): **{_sec_ec['hit_pct']}%** | С кэшем: **~{_sec_ec['with_cache_usd']:.3f} USD (~{_sec_ec['with_cache_byn']:.2f} BYN)** vs без кэша ~{_sec_ec['no_cache_usd']:.3f} USD (экономия **~{_sec_ec['saved_usd']:.3f} USD / ~{_sec_ec['saved_byn']:.2f} BYN**)")
            save_brands_opt = st.checkbox("🏷️ Извлекать и сохранять торговые марки препаратов (brand_names) отдельно от МНН", value=True, key="rag_save_brands_chk")
            file_items = [(f.name, f.getvalue()) for f in up_files]
            _use_bg_batch = (len(scan["useful_pages"]) >= 20 or len(file_items) >= 2)
            _bc_l, _bc_r = st.columns([1.3, 1.0]) if _use_bg_batch else (st.container(), None)
            if _use_bg_batch and _bc_l.button(f"⚙️ Запустить пакетную обработку в фоне ({len(file_items)} файл. / {len(scan['useful_pages'])} стр. — автономно)", type="primary", disabled=bool(st.session_state.get("rag_ds_result") or _has_active_job), key="rag_run_bg_batch_btn", use_container_width=True):
                if not ds_key:
                    st.error("⚠️ Сначала подключите DEEPSEEK_API_KEY!")
                else:
                    _bdir = Path("backups/_job_queue") / ("BATCH_" + batch_sig[:12])
                    _bdir.mkdir(parents=True, exist_ok=True)
                    _man_list = []
                    for _fi, (_fn, _fb) in enumerate(file_items):
                        _fp = _bdir / f"{_fi:03d}_{_fn}"
                        _fp.write_bytes(_fb)
                        _pg_est = max(1, len(res_lists[_fi])) if _fi < len(res_lists) else 1
                        _man_list.append({"path": str(_fp), "name": _fn, "useful_pages": _pg_est})
                    (_bdir / "manifest.json").write_text(json.dumps({"files": _man_list, "source_name": (rag_src_man.strip() or st.session_state.get(f"bib_title_{batch_sig}", "") or doc_label), "save_brands": bool(save_brands_opt), "routing_mode": routing_mode, "workers": eff_workers}, ensure_ascii=False), encoding="utf-8")
                    from kb_engine.kb_storage import ensure_jobs_schema
                    _jcx = ensure_jobs_schema()
                    _jid = "BATCH_" + batch_sig[:12] + "_" + datetime.now().strftime("%H%M%S")
                    _jcx.execute("INSERT OR REPLACE INTO jobs (job_id, file_path, file_name, file_hash, source_name, targets_json, save_brands, ai_audit, status, cur_vol, tot_vols, step_text, started_at, updated_at, heartbeat_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (_jid, str(_bdir / "manifest.json"), doc_label, batch_sig[:12], (rag_src_man.strip() or st.session_state.get(f"bib_title_{batch_sig}", "") or doc_label), "[]", int(save_brands_opt), 1, "queued", 0, len(_man_list), f"Пакет из {len(_man_list)} файлов поставлен в очередь...", datetime.now().isoformat(), datetime.now().isoformat(), time.time()))
                    _jcx.commit(); _ensure_bg_worker_started()
                    st.session_state["rag_up_gen"] = int(st.session_state.get("rag_up_gen", 0)) + 1
                    st.rerun()
            _fast_col = _bc_r if _bc_r is not None else _bc_l
            if _fast_col.button("⚡ Быстрый разбор в браузере (для малых файлов)", type=("secondary" if _use_bg_batch else "primary"), disabled=bool(st.session_state.get("rag_ds_result") or _has_active_job), key="rag_run_ds_btn", use_container_width=True):
                if not ds_key:
                    st.error("⚠️ Сначала подключите DEEPSEEK_API_KEY!")
                elif scan["useful_pages"]:
                    with st.spinner(f"Извлекаем знания ({routing_mode}) в {eff_workers} потока..."):
                        st.session_state["rag_ds_result"] = run_deepseek_multithreaded_extraction(scan, ds_key, routing_mode, eff_workers, (rag_src_man.strip() or st.session_state.get(f"bib_title_{batch_sig}", "") or doc_label), save_brands=save_brands_opt)
                        st.rerun()

        res_ds = st.session_state.get("rag_ds_result")
        if res_ds:
            from pilot_kb_lab import compute_source_completeness_index
            _ci = compute_source_completeness_index(scan if "scan" in locals() else {"useful_pages": list(), "total_pages": 1}, res_ds.get("cards") or [])
            st.info(f"📊 **Индекс полноты источника:** {_ci['badge']} ({_ci['pct']}%) — извлечено {_ci['cards']} карт. и {_ci['metrics']} метрик с {_ci['pages']} стр.")
            cards_cur = res_ds["cards"]
            green_c = [c for c in cards_cur if c.get("audit_status") == "green"]
            yellow_c = [c for c in cards_cur if c.get("audit_status") != "green"]
            st.success(
                f"✅ **Готово!** Всего карточек: **{len(cards_cur)}** (🟢 Авто-верифицировано: **{len(green_c)}**, 🟡 Требуют внимания: **{len(yellow_c)}**) | "
                f"Полнота цифр: **{res_ds['recall_pct']}%** | Потоки: chat={res_ds['stats']['chat_batches']}, reasoner={res_ds['stats']['reasoner_batches']}, кэш={res_ds['stats']['cache_hits']} | Расход: **${res_ds['stats']['usd']:.5f} ({res_ds['stats']['byn']:.4f} BYN)**"
            )
            act_c1, act_c2, act_c3 = st.columns(3)
            if act_c1.button(f"⚡ Утвердить и сохранить ВСЕ ({len(cards_cur)} шт.) в БД", type="primary", key="rag_commit_all_now", use_container_width=True):
                _pb_s = st.progress(0, text="Сохранение карточек в knowledge_core/...")
                _t0_s = time.time()
                _tot_s = max(1, len(cards_cur))
                _n_add_t, _n_mrg_t = 0, 0
                for _bi in range(0, _tot_s, 20):
                    _chunk = cards_cur[_bi:_bi+20]
                    for _cc in _chunk:
                        _cc["audit_status"] = "green"
                    _na, _nm = save_verified_cards_to_kb(_chunk, res_ds.get("scan_meta"))
                    _n_add_t += _na; _n_mrg_t += _nm
                    _done_s = min(_tot_s, _bi + len(_chunk))
                    _el_s = max(0.1, time.time() - _t0_s)
                    _rem_s = round((_tot_s - _done_s) * (_el_s / _done_s), 1)
                    _pb_s.progress(_done_s / _tot_s, text=f"Сохранено {_done_s} из {_tot_s} карт. | Прошло: {round(_el_s,1)} с | Осталось: ~{_rem_s} с")
                st.session_state.pop("rag_ds_result", None)
                st.session_state["rag_up_gen"] = int(st.session_state.get("rag_up_gen", 0)) + 1
                st.session_state["rag_dedup_notice"] = f"✅ В `knowledge_core/` записано новых: **{_n_add_t}**, объединено дублей: **{_n_mrg_t}**! Очередь файлов очищена."
                st.rerun()
            if green_c and act_c2.button(f"🟢 Сохранить зелёные ({len(green_c)} шт.)", key="rag_commit_green", use_container_width=True):
                n_add, n_mrg = save_verified_cards_to_kb(green_c, res_ds.get("scan_meta"))
                res_ds["cards"] = yellow_c
                if not yellow_c:
                    st.session_state.pop("rag_ds_result", None)
                    st.session_state["rag_up_gen"] = int(st.session_state.get("rag_up_gen", 0)) + 1
                st.session_state["rag_dedup_notice"] = f"✅ В `knowledge_core/` записано новых: **{n_add}**, объединено дублей: **{n_mrg}**!"
                st.rerun()
            if yellow_c:
                est_y_sec = round(max(4.0, (len(yellow_c) / max(1, ds_workers)) * 12.0), 1)
                if act_c3.button(f"🧠 Проверить жёлтые ({len(yellow_c)} шт. | ~{est_y_sec} с)", key="rag_batch_yellow_rsn", use_container_width=True):
                    _pb_y = st.progress(0, text=f"Проверка {len(yellow_c)} карточек через Reasoner...")
                    _t0_y = time.time()
                    _fixed_all = []
                    _tot_y = len(yellow_c)
                    for _yi in range(0, _tot_y, max(1, ds_workers)):
                        _ych = yellow_c[_yi:_yi+max(1, ds_workers)]
                        _fixed_all.extend(verify_all_yellow_cards_batch(_ych, ds_key, len(_ych)))
                        _dy = min(_tot_y, _yi + len(_ych))
                        _ely = max(0.5, time.time() - _t0_y)
                        _remy = round((_tot_y - _dy) * (_ely / _dy), 1)
                        _finy = (datetime.now() + timedelta(seconds=_remy)).strftime("%H:%M:%S")
                        _pb_y.progress(_dy / _tot_y, text=f"Проверено {_dy} из {_tot_y} карт. | Прошло: {round(_ely,1)} с | Осталось: ~{_remy} с (финиш ~{_finy} Минск)")
                    res_ds["cards"] = green_c + _fixed_all
                    st.rerun()

            with st.expander(f"📋 Просмотр извлечённых карточек ({len(cards_cur)} шт. | 🟢 {len(green_c)} / 🟡 {len(yellow_c)})", expanded=False):
                for idx_y, yc in enumerate(list(yellow_c)):
                    with st.expander(f"🟡 {yc['mf_id']} | {yc['species']} — {yc.get('audit_reason', '')}", expanded=False):
                        st.markdown(format_text_with_abbr_tooltips(yc["fact_summary"]), unsafe_allow_html=True)
                        if yc.get("modern_standard_note"):
                            st.warning(yc["modern_standard_note"])
                        st.caption(f"Цитата: *{yc.get('exact_quote', '')}* | Источник: {', '.join(yc['sources'])}")
                        yb1, yb2, yb3 = st.columns(3)
                        if yb1.button("✅ Утвердить", key=f"y_ok_{yc['mf_id']}_{idx_y}", use_container_width=True):
                            save_verified_cards_to_kb([yc], res_ds.get("scan_meta"))
                            res_ds["cards"] = [x for x in res_ds["cards"] if x["mf_id"] != yc["mf_id"]]
                            st.rerun()
                        if yb2.button("🧠 Проверить Reasoner", key=f"y_rsn_{yc['mf_id']}_{idx_y}", use_container_width=True):
                            with st.spinner("Проверка по фактам..."):
                                fixed_yc = verify_yellow_card_with_reasoner(yc, ds_key)
                                res_ds["cards"] = [fixed_yc if x["mf_id"] == yc["mf_id"] else x for x in res_ds["cards"]]
                                st.rerun()
                        if yb3.button("🗑️ Отклонить", key=f"y_del_{yc['mf_id']}_{idx_y}", use_container_width=True):
                            res_ds["cards"] = [x for x in res_ds["cards"] if x["mf_id"] != yc["mf_id"]]
                            st.rerun()

            if res_ds.get("recommended_sources"):
                with st.expander("🔭 Рекомендуемые первоисточники из списка литературы для расширения базы знаний", expanded=False):
                    for rs in res_ds["recommended_sources"]:
                        st.markdown(f"• **{rs.get('citation', '')}** — {rs.get('why_valuable', '')}  \n  *Запрос для поиска:* `{rs.get('search_query', '')}`")

        st.markdown("---")
        if st.session_state.get("rag_dedup_notice"):
            st.success(st.session_state.pop("rag_dedup_notice"))

        backlog_items = load_recommended_sources_backlog()
        mand_items = [x for x in backlog_items if x.get("priority") == "mandatory_standard"]
        rec_items = [x for x in backlog_items if x.get("priority") != "mandatory_standard"]
        in_search_cnt = sum(1 for x in backlog_items if x.get("status") == "В поиске")
        done_cnt = len(backlog_items) - in_search_cnt
        with st.expander("📑 Отчёты по обработанным источникам (детальные сводки по каждому файлу)", expanded=False):
            from kb_engine.kb_storage import get_kb_conn, ensure_jobs_schema
            _rcx = ensure_jobs_schema(get_kb_conn())
            _ir_rows = _rcx.execute("SELECT id, ts, source_name, file_name, pages, cards_added, metrics_added, elapsed_sec, cost_usd, cost_byn, completeness_pct, storage_diff_json FROM ingest_runs WHERE file_name IS NOT NULL AND file_name != '' AND (COALESCE(cards_added,0) > 0 OR COALESCE(cost_usd,0) > 0) ORDER BY id DESC LIMIT 50").fetchall()
            _jb_map = {r[0]: (r[1], r[2], r[3], r[4], r[5], r[6]) for r in _rcx.execute("SELECT file_name, job_id, status, cur_vol, tot_vols, updated_at, storage_diff_json FROM jobs WHERE status IN ('completed','done','archived') ORDER BY rowid DESC").fetchall()}
            if not _ir_rows:
                st.info("Завершённых прогонов по файлам пока нет.")
            else:
                _opts = [f"#{r[0]} · {r[3]} ({str(r[1])[:16].replace('T',' ')} · +{r[5] or 0} карт.)" for r in _ir_rows]
                _tgt_rid = st.session_state.get("bf_target_run_id")
                if _tgt_rid is not None:
                    _m_idx = next((idx_r for idx_r, rr in enumerate(_ir_rows) if rr[0] == _tgt_rid), 0)
                    st.session_state["sel_ingest_report_idx"] = _m_idx
                def _on_rep_sel_chg():
                    st.session_state.pop("bf_target_run_id", None)
                    st.session_state["bf_quotes_busy"] = False
                _sel_idx = st.selectbox("Выберите обработанный источник:", range(len(_opts)), format_func=lambda i: _opts[i], key="sel_ingest_report_idx", on_change=_on_rep_sel_chg)
                _r = _ir_rows[_sel_idx]
                if st.session_state.get("bf_target_run_id") != _r[0]:
                    st.session_state["bf_quotes_busy"] = False
                _fn_r = str(_r[3] or "")
                _jb = _jb_map.get(_fn_r)
                _jid_s = f"{_jb[0]}, " if _jb else ""
                _vols_s = f"{_jb[2]}/{_jb[3]} томов, " if (_jb and _jb[3]) else ""
                _fin_ts = str((_jb[4] if _jb else _r[1]) or "")[:19].replace("T", " в ")
                _sn_r = str(_r[2] or "").strip()
                _q_pat = f"%{_sn_r[:42]}%" if len(_sn_r) >= 8 else f"%{_fn_r.replace('.pdf','')[:40]}%"
                _c_cnt_db = _rcx.execute("SELECT COUNT(*) FROM cards WHERE sources_json LIKE ?", (_q_pat,)).fetchone()[0]
                _m_cnt_db = _rcx.execute("SELECT COUNT(*) FROM metrics WHERE mf_id IN (SELECT mf_id FROM cards WHERE sources_json LIKE ?)", (_q_pat,)).fetchone()[0]
                _diff_raw = _r[11] or (_jb[5] if _jb else None)
                _layer_parts = []
                if _diff_raw:
                    try:
                        _d_list = json.loads(_diff_raw) if isinstance(_diff_raw, str) else _diff_raw
                        _l_names = {"kb_nutrition_tech.jsonl": "кормление и технология", "kb_cattle_pathology.jsonl": "патология КРС", "kb_physiology_biochem.jsonl": "физиология и биохимия", "kb_infectious_amr.jsonl": "инфекции/AMR", "kb_other_species.jsonl": "другие виды"}
                        for _dl in (_d_list or []):
                            for _k_fn, _k_ru in _l_names.items():
                                if _k_fn in str(_dl) and "(+" in str(_dl):
                                    _delta_n = str(_dl).split("(+")[-1].rstrip(")")
                                    if _delta_n != "0":
                                        _layer_parts.append(f"{_k_ru} +{_delta_n}")
                    except Exception:
                        pass
                _layers_str = ", ".join(_layer_parts) if _layer_parts else "распределение зафиксировано в базе знаний"
                _usd_v = float(_r[8] or 0.0)
                _byn_v = float(_r[9] or round(_usd_v * 3.25, 4))
                _rec_v = int(_r[10] or 0)
                st.success(
                    f"**Сводка по источнику «{_r[2] or _fn_r}» (`{_jid_s}{_fn_r}`)**\n\n"
                    f"• **Статус:** `{_jb[1] if _jb else 'completed'}` ({_vols_s}стр. 1–{_r[4] or '?'}, завершено {_fin_ts}).\n\n"
                    f"• **Результат:** извлечено **+{_r[5] or 0}** карточек (по этому источнику в БД: **{_c_cnt_db}** карт. и **{_m_cnt_db}** количественных показателей), средняя полнота извлечения **{_rec_v}%**.\n\n"
                    f"• **Распределение по тематическим слоям:** {_layers_str}.\n\n"
                    f"• **Расход:** **${_usd_v:.4f}** (**{_byn_v:.4f} BYN**)."
                )
                from pilot_kb_lab import find_local_pdf_for_source, backfill_quotes_from_local_pdf, load_deepseek_api_key as _ld_k_bf
                _loc_pdf = find_local_pdf_for_source(_sn_r, _fn_r)
                _no_q_cnt = _rcx.execute("SELECT COUNT(*) FROM cards WHERE sources_json LIKE ? AND LENGTH(TRIM(COALESCE(exact_quote,''))) < 15 AND COALESCE(quality_notes,'') NOT LIKE '%quote_not_found%'", (_q_pat,)).fetchone()[0]
                if st.session_state.get("bf_quotes_msg") and st.session_state.get("bf_quotes_msg_id") == _r[0]:
                    if st.session_state.get("bf_quotes_is_err"): st.error(st.session_state["bf_quotes_msg"])
                    else: st.success(st.session_state["bf_quotes_msg"])
                if _no_q_cnt > 0:
                    _bf_busy = bool(st.session_state.get("bf_quotes_busy", False)) and (st.session_state.get("bf_target_run_id") == _r[0])
                    _est_bm, _est_bu = max(0.2, round(_no_q_cnt * 0.005, 1)), round(_no_q_cnt * 0.00012, 4)
                    _up_bf_pdf = None
                    if not _loc_pdf:
                        _up_bf_pdf = st.file_uploader(f"Укажите PDF-файл источника для добора {_no_q_cnt} цитат:", type=["pdf"], key=f"bf_up_pdf_{_r[0]}")
                        if _up_bf_pdf is not None:
                            _q_dir = Path("backups/_job_queue"); _q_dir.mkdir(parents=True, exist_ok=True)
                            _saved_p = _q_dir / _up_bf_pdf.name
                            _saved_p.write_bytes(_up_bf_pdf.getvalue())
                            _loc_pdf = str(_saved_p)
                    if _loc_pdf:
                        if st.button("⏳ Идёт доизвлечение оригинальных цитат..." if _bf_busy else f"📎 Доизвлечь оригинальные цитаты из PDF ({_no_q_cnt} карт. · ~{_est_bm} мин · ~${_est_bu:.4f})", disabled=_bf_busy, key=f"bf_q_btn_{_r[0]}"):
                            st.session_state["bf_target_run_id"] = _r[0]
                            st.session_state["bf_quotes_busy"] = True
                            st.rerun()
                        if _bf_busy:
                            import time as _tm_bf
                            _t0_bf, _tot_upd, _tot_usd, _rem_c, _err_bf = _tm_bf.time(), 0, 0.0, int(_no_q_cnt), ""
                            with st.status(f"📎 Доизвлечение оригинальных цитат из PDF ({_no_q_cnt} карт.)...", expanded=True) as _st_bf:
                                _pb_bf = st.progress(0.0, text=f"Запуск обработки (осталось {_rem_c} карт.)...")
                                for _ in range(200):
                                    if (_tm_bf.time() - _t0_bf) > 1500: break
                                    _bf_res = backfill_quotes_from_local_pdf(_ld_k_bf(), _sn_r, _fn_r, max_pages_batch=8)
                                    if _bf_res.get("error"): _err_bf = str(_bf_res["error"]); break
                                    _tot_upd += int(_bf_res.get("updated", 0)); _tot_usd += float(_bf_res.get("usd", 0.0))
                                    _rem_c = int(_bf_res.get("remaining_cards", 0))
                                    _done_c = max(0, int(_no_q_cnt) - _rem_c)
                                    _el_m = (_tm_bf.time() - _t0_bf) / 60.0
                                    _eta_m = (_el_m / max(1, _done_c)) * _rem_c if _done_c > 0 else _est_bm
                                    _pb_bf.progress(min(1.0, _done_c / max(1, int(_no_q_cnt))), text=f"Обработано {_done_c}/{_no_q_cnt} · найдено цитат: {_tot_upd} · прошло {_el_m:.1f} мин (осталось ~{_eta_m:.1f} мин) · ${_tot_usd:.4f}")
                                    if int(_bf_res.get("pages_done", 0)) <= 0 or _rem_c <= 0: break
                                _st_bf.update(label="✅ Доизвлечение цитат завершено" if not _err_bf else f"⚠️ Ошибка: {_err_bf}", state="error" if _err_bf else "complete", expanded=False)
                            st.session_state["bf_quotes_busy"] = False
                            st.session_state["bf_quotes_msg_id"] = _r[0]
                            st.session_state["bf_quotes_is_err"] = bool(_err_bf)
                            st.session_state["bf_quotes_msg"] = f"Ошибка доизвлечения: {_err_bf}" if _err_bf else f"Готово за {round((_tm_bf.time()-_t0_bf)/60.0, 1)} мин: добавлено оригинальных цитат {_tot_upd}, не найдено/осталось {_rem_c}, расход ${_tot_usd:.4f}."
                            st.rerun()
        kc_files = sorted(KC_DIR.glob("kb_*.jsonl"))
        try:
            from kb_engine.kb_storage import get_kb_conn as _gkc_i
            _icx = _gkc_i()
            _db_c = _icx.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
            _db_m = _icx.execute("SELECT COUNT(*) FROM metrics").fetchone()[0]
        except Exception:
            _db_c, _db_m = len(kb_all), 0
        from kb_engine.hypothesis_review_ui import render_hypothesis_review_workbench
        import importlib as _imp_h, kb_engine.hypothesis_review_ui as _hrui; _imp_h.reload(_hrui); _hrui.render_hypothesis_review_workbench()
        @st.fragment
        def _render_autopilot_v2_panel():
            from kb_engine.autopilot_core import control_daemon_proc, get_effective_budget, load_all_proc_states, load_budget_cfg, save_budget_cfg
            _bcfg = load_budget_cfg(); _pstates = load_all_proc_states()
            _d_ids = ['daemon_1', 'daemon_2', 'daemon_3']
            _run_n = sum(1 for x in _d_ids if _pstates.get(x, {}).get('status') == 'running')
            _stp_n = sum(1 for x in _d_ids if _pstates.get(x, {}).get('status') == 'stopped')
            _h_sc = json.loads(Path('knowledge_core/kb_validator_report.json').read_text(encoding='utf-8-sig')).get('health_score', 100.0) if Path('knowledge_core/kb_validator_report.json').exists() else 100.0
            _eb0 = get_effective_budget('worker')
            _errs = [f"{x}: {_pstates.get(x,{}).get('task_title','')}" for x in _d_ids if 'Ошибка' in str(_pstates.get(x,{}).get('task_title',''))]
            with st.container(border=True):
                _g1, _g2, _g3, _g4 = st.columns([3.0, 1.0, 1.0, 1.0], vertical_alignment='center')
                _g1.markdown(f'**🤖 Сводка Автопилота Ядра 2.0** · Индекс здоровья БД: **{_h_sc}%** 🟢  \nАктивно демонов: **{_run_n} из 3** · Расход за сутки: **{_eb0["total_spent_usd"]:.4f} / {_eb0["total_cap_usd"]:.2f} USD**')
                if _g2.button('▶️ Все 3', key='ap_all_start', disabled=(_run_n == 3), use_container_width=True):
                    for _x in _d_ids: control_daemon_proc(_x, 'start')
                    st.rerun(scope='fragment')
                if _g3.button('⏸️ Пауза 3', key='ap_all_pause', disabled=(_run_n == 0), use_container_width=True):
                    for _x in _d_ids: control_daemon_proc(_x, 'pause')
                    st.rerun(scope='fragment')
                if _g4.button('⏹️ Стоп 3', key='ap_all_stop', disabled=(_stp_n == 3), use_container_width=True):
                    for _x in _d_ids: control_daemon_proc(_x, 'stop')
                    st.rerun()
                if _errs: st.error('⚠️ ' + ' | '.join(_errs))
            with st.container(border=True):
                st.markdown('#### 🤖 Автопилот Ядра 2.0 (3 специализированных демона · Приоритетный бюджет и Zero-Loss)')
                def _on_tot_cap_chg():
                    _nt = float(st.session_state.get('ap_cap_tot', 10.0))
                    _c = load_budget_cfg()
                    _os = max(0.01, sum(float(_c.get(k, 0.0)) for k in ('worker_daily_usd', 'daemon_1_daily_usd', 'daemon_2_daily_usd', 'daemon_3_daily_usd')))
                    _k = _nt / _os
                    _vals = [round(float(_c.get(k, d)) * _k, 2) for k, d in (('worker_daily_usd',5.0),('daemon_1_daily_usd',1.0),('daemon_2_daily_usd',2.5),('daemon_3_daily_usd',1.5))]
                    _vals[0] = round(_nt - sum(_vals[1:]), 2)
                    for _sk, _ck, _sv in (('ap_cap_w','worker_daily_usd',_vals[0]),('ap_cap_d1','daemon_1_daily_usd',_vals[1]),('ap_cap_d2','daemon_2_daily_usd',_vals[2]),('ap_cap_d3','daemon_3_daily_usd',_vals[3])):
                        st.session_state[_sk] = _sv; _c[_ck] = _sv
                    _c['total_daily_cap_usd'] = round(_nt, 2); save_budget_cfg(_c)
                def _on_p_cap_chg():
                    _c = load_budget_cfg()
                    _nw, _nd1, _nd2, _nd3 = [round(float(st.session_state.get(k, _c.get(ck, d))), 2) for k, ck, d in (('ap_cap_w','worker_daily_usd',5.0),('ap_cap_d1','daemon_1_daily_usd',1.0),('ap_cap_d2','daemon_2_daily_usd',2.5),('ap_cap_d3','daemon_3_daily_usd',1.5))]
                    _nt = round(_nw + _nd1 + _nd2 + _nd3, 2)
                    st.session_state['ap_cap_tot'] = _nt
                    _c.update({'total_daily_cap_usd': _nt, 'worker_daily_usd': _nw, 'daemon_1_daily_usd': _nd1, 'daemon_2_daily_usd': _nd2, 'daemon_3_daily_usd': _nd3})
                    save_budget_cfg(_c)
                _s_p = round(sum(float(_bcfg.get(k, 0.0)) for k in ('worker_daily_usd', 'daemon_1_daily_usd', 'daemon_2_daily_usd', 'daemon_3_daily_usd')), 2)
                _t_c = round(float(_bcfg.get('total_daily_cap_usd', 10.0)), 2)
                if abs(_s_p - _t_c) > 0.02 and _s_p > 0:
                    _k0 = _t_c / _s_p
                    _v0 = [round(float(_bcfg.get(k, d)) * _k0, 2) for k, d in (('worker_daily_usd',5.0),('daemon_1_daily_usd',1.0),('daemon_2_daily_usd',2.5),('daemon_3_daily_usd',1.5))]
                    _v0[0] = round(_t_c - sum(_v0[1:]), 2)
                    for _sk, _ck, _sv in (('ap_cap_w','worker_daily_usd',_v0[0]),('ap_cap_d1','daemon_1_daily_usd',_v0[1]),('ap_cap_d2','daemon_2_daily_usd',_v0[2]),('ap_cap_d3','daemon_3_daily_usd',_v0[3])):
                        st.session_state[_sk] = _sv; _bcfg[_ck] = _sv
                    save_budget_cfg(_bcfg)
                _bc = st.columns(5, vertical_alignment='bottom')
                _bc[0].number_input('Общий потолок $/сут', min_value=0.5, max_value=200.0, value=float(_bcfg.get('total_daily_cap_usd', 10.0)), step=0.5, key='ap_cap_tot', on_change=_on_tot_cap_chg)
                _bc[1].number_input('P1 Воркер $/сут', min_value=0.0, max_value=200.0, value=float(_bcfg.get('worker_daily_usd', 5.0)), step=0.5, key='ap_cap_w', on_change=_on_p_cap_chg)
                _bc[2].number_input('P2 Демон №1 $/сут', min_value=0.0, max_value=200.0, value=float(_bcfg.get('daemon_1_daily_usd', 1.0)), step=0.25, key='ap_cap_d1', on_change=_on_p_cap_chg)
                _bc[3].number_input('P3 Демон №2 $/сут', min_value=0.0, max_value=200.0, value=float(_bcfg.get('daemon_2_daily_usd', 2.5)), step=0.25, key='ap_cap_d2', on_change=_on_p_cap_chg)
                _bc[4].number_input('P4 Демон №3 $/сут', min_value=0.0, max_value=200.0, value=float(_bcfg.get('daemon_3_daily_usd', 1.5)), step=0.25, key='ap_cap_d3', on_change=_on_p_cap_chg)
                _cs0 = _pstates.get('daemon_classifier', {})
                _cc1, _cc2, _cc3, _cb1 = st.columns([3.2, 2.3, 1.4, 1.56], vertical_alignment='center')
                _cc1.markdown(f"**🧭 Демон №0: Классификатор таксономии и графа** (`{_cs0.get('status', 'completed')}`)")
                _cc1.caption(str(_cs0.get('task_title') or 'Детерминированная разметка 33 655 карт. и графа causal_links (0 API)')[:85])
                _cdn, _ctt = int(_cs0.get('done') or 33655), max(1, int(_cs0.get('total') or 33655))
                _cc2.progress(min(1.0, _cdn / _ctt), text=f"{_cdn}/{_ctt} · 0.0000 USD (локально)")
                _cc3.markdown("Расход: **0.0000 USD**  \nТариф: **0 API**")
                if _cb1.button('▶️ Обновить граф', key='ap_run_cls0', help='Запустить детерминированную классификацию (0 USD)', use_container_width=True):
                    import importlib.util as _iu; _sp0 = _iu.spec_from_file_location('daemon_classifier', Path(__file__).resolve().parent / 'daemon_classifier.py'); _dc0 = _iu.module_from_spec(_sp0); _sp0.loader.exec_module(_dc0); _dc0.run_classification(); st.rerun(scope='fragment')
                for _did, _dname in [('daemon_1', '🧹 Демон №1: Санитар БД и Цитаты'), ('daemon_2', '⚖️ Демон №2: ИИ-Арбитр карточек (95%+)'), ('daemon_3', '🧠 Демон №3: Синтезатор гипотез и Здоровья')]:
                    _ds = _pstates.get(_did, {}); _dst = str(_ds.get('status') or 'stopped'); _eb = get_effective_budget(_did)
                    _ico = {'running': '🟢', 'paused_user': '⏸️', 'stopped': '⏹️', 'yielding': '🟡', 'paused_budget': '🔴'}.get(_dst, '⚪')
                    _c1, _c2, _c3, _b1, _b2, _b3 = st.columns([3.2, 2.3, 1.4, 0.52, 0.52, 0.52], vertical_alignment='center')
                    _c1.markdown(f"**{_ico} {_dname}** (`{_dst}`)")
                    _c1.caption(str(_ds.get('task_title') or 'Ожидание')[:85])
                    _dn, _tt = int(_ds.get('done') or 0), max(1, int(_ds.get('total') or 1))
                    _c2.progress(min(1.0, _dn / _tt), text=f"{_dn}/{_tt} · ETA ~{_ds.get('eta_min',0)} мин · ~{float(_ds.get('est_rem_usd',0)):.3f} USD")
                    _c3.markdown(f"Расход: **{_eb['spent_usd']:.4f} USD**  \nДоступно: **{_eb['eff_rem_usd']:.2f} USD**")
                    if _b1.button('▶️', key=f'ap_st_{_did}', help='Запустить', disabled=(_dst == 'running'), use_container_width=True): control_daemon_proc(_did, 'start'); st.rerun(scope='fragment')
                    if _b2.button('⏸️', key=f'ap_pa_{_did}', help='Пауза', disabled=(_dst not in ('running', 'yielding')), use_container_width=True): control_daemon_proc(_did, 'pause'); st.rerun(scope='fragment')
                    if _b3.button('⏹️', key=f'ap_sp_{_did}', help='Остановить', disabled=(_dst == 'stopped'), use_container_width=True): control_daemon_proc(_did, 'stop'); st.rerun(scope='fragment')
                with st.expander("📊 Калькулятор чистоты Ядра (95%+) и Монитор распределения по видам и направлениям", expanded=False):
                    import pandas as _pd_db
                    from kb_engine.kb_health_dashboard import compute_kb_dashboard_data
                    _kd = compute_kb_dashboard_data()
                    _fi = lambda v: f"{int(v):,}".replace(",", " ")
                    _k1, _k2, _k3, _k4 = st.columns(4)
                    _k1.metric("Текущая чистота Ядра", f"{_kd['purity']:.2f}%", f"Цель: 95.00% (шаг +{max(0.0, 95.0 - _kd['purity']):.2f}%)")
                    _k2.metric("Время до 95%+ чистоты", f"~{int(_kd['tot_min']//60)} ч {int(_kd['tot_min']%60)} мин", f"~{_kd['days_est']:.2f} сут при текущем потолке")
                    _k3.metric("Бюджет до 95%+ чистоты", f"${_kd['tot_usd']:.2f} USD", f"~{_kd['tot_byn']:.2f} BYN")
                    _k4.metric("Активное Ядро", f"{_fi(_kd['act'])} карт.", f"Confirmed: {_fi(_kd['conf'])} | Tier-1: {_fi(_kd['t1'])}")
                    _s1, _s2, _s3, _s4 = st.columns(4)
                    _s1.metric("Числовые метрики", _fi(sum(_kd['m_kinds'].values())), f"Lab: {_fi(_kd['m_kinds'].get('lab_reference',0))} | Drug: {_fi(_kd['m_kinds'].get('drug_dosage',0))} | Feed: {_fi(_kd['m_kinds'].get('nutrition_norm',0))}")
                    _s2.metric("Клинические гипотезы", f"{_fi(_kd['hyps'].get('active',0))} active", f"Draft: {_fi(_kd['hyps'].get('draft',0))} | Архив: {_fi(_kd['hyps'].get('archived',0))}")
                    _s3.metric("Альтернативные пары", f"{_fi(_kd['alts'])} пар", "Связанные клин. протоколы")
                    _s4.metric("Реестр инструкций", f"{_fi(_kd['insts'])} преп.", "Изолирован от научной БД")
                    _df_calc = _pd_db.DataFrame([
                        {"Контур": "🧹 Демон №1 (Цитаты PDF)", "Остаток очереди": f"{_fi(_kd['q_rem'])} карт.", "Время": f"~{_kd['min_d1']:.2f} мин", "Бюджет": f"${_kd['usd_d1']:.2f}"},
                        {"Контур": "⚖️ Демон №2 (Арбитр 3 потока)", "Остаток очереди": f"{_fi(_kd['arb_rem'])} карт.", "Время": f"~{_kd['min_d2']:.2f} мин", "Бюджет": f"${_kd['usd_d2']:.2f}"},
                        {"Контур": "🧠 Демон №3 (Гипотезы + Таблицы)", "Остаток очереди": f"{_fi(_kd['d_hyp'])} гип. + {_fi(_kd['pdf_rem'])} PDF", "Время": f"~{_kd['min_d3']:.2f} мин", "Бюджет": f"${_kd['usd_d3']:.2f}"},
                    ])
                    st.dataframe(_df_calc, use_container_width=True, hide_index=True)
                    st.markdown("**🐾 Распределение по видам животных**")
                    st.dataframe(_pd_db.DataFrame([{k: v for k, v in r.items() if k != "_sort"} for r in _kd["sp_rows"]]), use_container_width=True, hide_index=True, column_config={"Confirmed %": st.column_config.ProgressColumn("Confirmed %", min_value=0, max_value=100, format="%.2f%%")})
                    st.markdown("**🧭 Распределение по научным направлениям**")
                    st.dataframe(_pd_db.DataFrame([{k: v for k, v in r.items() if k != "_sort"} for r in _kd["rt_rows"]]), use_container_width=True, hide_index=True, column_config={"Confirmed %": st.column_config.ProgressColumn("Confirmed %", min_value=0, max_value=100, format="%.2f%%")})
        _render_autopilot_v2_panel()
        st.markdown("""<style>
        [class*="st-key-kb_audit_exp"] [data-testid="stExpander"] details > summary,
        [class*="st-key-kb_audit_exp"] [data-testid="stExpander"] summary {
            background: linear-gradient(135deg, #fefce8, #fef3c7) !important;
            border: 1.5px solid #fcd34d !important; color: #78350f !important; border-radius: 10px !important;
        }
        </style>""", unsafe_allow_html=True)
        with st.container(key="kb_audit_exp"):
            with st.expander("🗂️ Верификация БД, внешний экспертный аудит и поиск по Единой базе знаний", expanded=False):
                import importlib.util as _ilu; _sp_ea = _ilu.spec_from_file_location('external_audit_excel', str(Path(__file__).resolve().parent / 'kb_engine' / 'external_audit_excel.py')); _ea = _ilu.module_from_spec(_sp_ea); _sp_ea.loader.exec_module(_ea); calc_audit_sample_metrics, query_audit_pool, build_audit_excel_bytes, parse_and_apply_audit_excel = _ea.calc_audit_sample_metrics, _ea.query_audit_pool, _ea.build_audit_excel_bytes, _ea.parse_and_apply_audit_excel
                st.markdown("#### 🧑‍⚕️ Независимый внешний экспертный аудит (ведомость Excel с расчётом репрезентативности)")
                ac1, ac2, ac3, ac4 = st.columns(4)
                _sc_opts = {"📚 Научные карточки знаний": "cards", "💊 Инструкции препаратов (MF-INST)": "inst", "🌐 Все записи базы": "all"}
                au_sc_lbl = ac1.selectbox("Контур базы:", list(_sc_opts.keys()), key="ext_au_sc")
                _st_opts = {"🔴 conflict — Расхождения / уточнения": "conflict", "🟡 unverified — На сверке (сканы/иностр.)": "unverified", "🟠 quarantine — Карантин авто-контроля": "quarantine_review", "🔵 partially_confirmed — Частично подтвержд.": "partially_confirmed", "🟢 confirmed — Подтверждённые (контроль)": "confirmed", "⚪ Все статусы": "Все"}
                au_st_lbl = ac2.selectbox("Статус карточек для аудита:", list(_st_opts.keys()), key="ext_au_st")
                au_st = _st_opts[au_st_lbl]
                au_sh_map = {"Все": "Все", "🐄 КРС": "cattle", "🐖 Свиньи": "swine", "🐔 Птица": "poultry", "🐑 МРС": "small_ruminants", "🐎 Лошади": "equine", "🐕🐈 МДЖ": "pets", "🌐 Общий слой": "general"}
                au_sh_lbl = ac3.selectbox("Видовой срез:", list(au_sh_map.keys()), key="ext_au_sh")
                au_q = ac4.text_input("Тематический фильтр:", placeholder="кетоз, кальций...", key="ext_au_q")
                st.caption("Легенда статусов: 🔴 **conflict** — авто-аудит выявил расхождение или неполноту цитаты | 🟡 **unverified** — реферат без дословной цитаты или требующий проверки OCR | 🟠 **quarantine** — сбой числовых границ | 🔵 **partially_confirmed** — частично подтверждено | 🟢 **confirmed** — верифицировано")
                _pool = query_audit_pool("knowledge_core/kb.sqlite", au_st, au_sh_map[au_sh_lbl], au_q, _sc_opts[au_sc_lbl])
                _m_auto = calc_audit_sample_metrics(len(_pool), 0)
                rc1, rc2, rc3 = st.columns(3)
                rc1.metric("Пул карточек по фильтру (N)", f"{len(_pool):,}".replace(",", " "), f"реком. 95% ДИ: {_m_auto['rec_n']} шт.")
                au_custom_n = rc2.number_input("Количество карточек в ведомость (ручной ввод):", min_value=0, max_value=max(1, len(_pool)), value=int(_m_auto["rec_n"]), step=5, key="ext_au_n")
                _m_cur = calc_audit_sample_metrics(len(_pool), int(au_custom_n))
                rc3.metric("Репрезентативность выборки", f"{_m_cur['rep_pct']}% ({_m_cur['use_n']} из {len(_pool)})", f"погрешность ±{_m_cur['err_pct']}% (95% ДИ)")
                if _pool:
                    _xl_bytes = build_audit_excel_bytes(_pool, _m_cur["use_n"], {"shard": au_sh_lbl, "status": au_st, "rep_pct": _m_cur["rep_pct"], "err_pct": _m_cur["err_pct"]})
                    dc1, dc2 = st.columns([1.4, 1.2], gap="medium")
                    dc1.download_button("📥 Скачать ведомость внешнего аудита (.xlsx)", data=_xl_bytes, file_name=f"Audit_KB_{au_sh_map[au_sh_lbl]}_{au_st}_{_m_cur['use_n']}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="secondary", use_container_width=True, key="ext_au_dl")
                    if au_st in ("conflict", "unverified", "partially_confirmed"):
                        _rsn_scope = f"{au_st}_{au_sh_map[au_sh_lbl]}"
                        if st.session_state.get("rsn_last_summary") and st.session_state.get("rsn_last_scope") == _rsn_scope:
                            st.success(st.session_state["rsn_last_summary"])
                        _rem_pool = [x for x in _pool if not str(x.get("quality_notes") or "").startswith("reasoner_keep_final:")]
                        _lim_key = f"rsn_zero_lim_{au_st}_{au_sh_map[au_sh_lbl]}"
                        _zero_locked = bool(st.session_state.get(_lim_key) == len(_pool) and len(_pool) > 0) or (len(_rem_pool) == 0 and len(_pool) > 0)
                        _arb_busy = bool(st.session_state.get("rsn_arb_busy", False))
                        _arb_n = min(len(_rem_pool) if _rem_pool else len(_pool), int(au_custom_n) if int(au_custom_n) > 0 else 24)
                        _est_am = max(0.2, round(_arb_n * 0.03, 1))
                        _btn_lbl = "⏳ Выполняется ИИ-арбитраж..." if _arb_busy else (f"🛑 Достигнут предел автообработки ({len(_pool)} карт. — без изменений)" if _zero_locked else f"🤖 ИИ-арбитр Reasoner ({_arb_n} шт. · ~{_est_am} мин)")
                        _rsn_clicked = dc2.button(_btn_lbl, type="primary", disabled=(_zero_locked or _arb_busy), use_container_width=True, key="ext_au_rsn_btn")
                        if _zero_locked and not _arb_busy:
                            st.warning(f"🛑 **Достигнут предел автоматического арбитража:** прогон по этому срезу завершился без изменений (**0** подтверждено, **0** в архив — сколько ушло в обработку, столько и осталось: **{len(_pool)}** карт.). **Дальнейшие запуски автоматической обработки не дадут результата.** Скачайте ведомость Excel выше для проставления ручных вердиктов.")
                        if _rsn_clicked and not _arb_busy:
                            st.session_state["rsn_arb_busy"] = True
                            st.rerun()
                        if _arb_busy:
                            import time as _tm_c
                            _cb = st.progress(0.0); _cs = st.empty()
                            _done_c, _s_ok, _s_dep, _s_kp, _t0_c = 0, 0, 0, 0, _tm_c.time()
                            try:
                                while _done_c < _arb_n:
                                    _cs.info(f"⏳ Арбитраж Reasoner: проверено **{_done_c} из {_arb_n}** (✅ {_s_ok} | 🗑️ {_s_dep} | 🟡 {_s_kp})...")
                                    from pilot_kb_lab import audit_kb_conflicts_and_unverified_with_reasoner
                                    _rc = audit_kb_conflicts_and_unverified_with_reasoner(ds_key, target_status=au_st, batch_size=min(12, _arb_n - _done_c), species_shard=au_sh_map[au_sh_lbl])
                                    if _rc["checked"] <= 0: break
                                    _done_c += _rc["checked"]; _s_ok += _rc["confirmed"]; _s_dep += _rc["deprecated"]; _s_kp += _rc["kept"]
                                    _cb.progress(min(1.0, _done_c / max(1, _arb_n)))
                                if _done_c > 0 and (_s_ok + _s_dep) == 0:
                                    st.session_state[_lim_key] = len(_pool)
                                else:
                                    st.session_state.pop(_lim_key, None)
                                st.session_state["rsn_last_scope"] = _rsn_scope
                                st.session_state["rsn_last_summary"] = f"🏁 Готово за {(_tm_c.time()-_t0_c)/60.0:.1f} мин! Проверено: {_done_c} · ✅ Подтверждено: {_s_ok} · 🗑️ В архив: {_s_dep} · 🟡 Вручную: {_s_kp}"
                            finally:
                                st.session_state["rsn_arb_busy"] = False
                            st.rerun()
                up_au = st.file_uploader("📤 Загрузить заполненную экспертом ведомость (.xlsx) для применения вердиктов:", type=["xlsx"], key="ext_au_up")
                if up_au is not None:
                    _prev = parse_and_apply_audit_excel(up_au.getvalue(), "knowledge_core/kb.sqlite", apply_now=False)
                    st.info(f"Найдено заполненных вердиктов: **{_prev['total_filled']}** | ✅ Подтвердить: **{_prev['confirmed']}** | 🗑️ В архив: **{_prev['deprecated']}** | 🟡 Уточнить: **{_prev['clarify']}**")
                    if _prev["total_filled"] > 0 and st.button("✅ Применить вердикты внешнего эксперта в БД", type="primary", use_container_width=True, key="ext_au_apply"):
                        parse_and_apply_audit_excel(up_au.getvalue(), "knowledge_core/kb.sqlite", apply_now=True)
                        st.success(f"Готово! Применено вердиктов: {_prev['total_filled']}. Компас базы знаний обновлён!"); st.rerun()
                st.divider()
                st.markdown(f"**📚 Быстрый поиск и инспектор Единой базы знаний `knowledge_core/kb.sqlite` (карточек: {f'{_db_c:,}'.replace(',', ' ')} | числовых норм: {f'{_db_m:,}'.replace(',', ' ')})**")
                ms_st = get_kb_maintenance_state()
                _new_since = max(0, int(ms_st.get("cards_since") or 0))
                _need_dd = _new_since >= 500
                _w_busy = False
                try:
                    import sqlite3 as _sq_dd, time as _tm_dd
                    _cx_dd = _sq_dd.connect(str(KC_DIR / "kb.sqlite"), timeout=3)
                    _r_dd = _cx_dd.execute("SELECT 1 FROM jobs WHERE status='running' AND (? - COALESCE(heartbeat_at, 0)) < 180 LIMIT 1", (_tm_dd.time(),)).fetchone()
                    _w_busy = bool(_r_dd)
                    _cx_dd.close()
                except Exception:
                    pass
                _est_dd_min = max(0.1, round((int(_db_c) / 10000.0) ** 2 * 0.75, 1))
                ic1, ic2 = st.columns([2.0, 1.0], vertical_alignment="bottom")
                if kc_files:
                    layer_opts = ["📚 Все слои сразу (единый просмотр)"] + [f.name for f in kc_files]
                    sel_layer = ic1.selectbox("Просмотреть структуру слоя (.jsonl):", layer_opts, key="rag_layer_insp")
                    _ns_fmt = f"{_new_since:,}".replace(",", " ")
                    _sub_dd = "(ожидает завершения воркера)" if _w_busy else (f"(+{_ns_fmt} новых — пора!)" if _need_dd else f"(+{_ns_fmt} / 500)")
                    _dd_lbl = f"🧹 Склеить семантические дубли\n{_sub_dd}"
                    _dd_help = f"С последней проверки ({ms_st.get('last_dedup_at', '—')}) добавлено {_ns_fmt} карт. Ориентир времени по базе ({int(_db_c):,} карт.): ~{_est_dd_min} мин."
                    if ic2.button(_dd_lbl, key="rag_dedup_btn", type="primary" if (_need_dd and not _w_busy) else "secondary", disabled=_w_busy, help=_dd_help, use_container_width=True):
                        _dd_bar = st.progress(0.0)
                        _dd_stat = st.empty()
                        def _on_dd_prog(cur_i, tot_i, rem_i, el_s):
                            _pct = min(1.0, cur_i / max(1, tot_i))
                            _dd_bar.progress(_pct)
                            _el_m = el_s / 60.0
                            _rem_m = max(0.0, (_el_m / max(0.02, _pct)) - _el_m) if _pct >= 0.05 else _est_dd_min
                            _dd_stat.caption(f"⏳ Проверено **{cur_i:,}** из **{tot_i:,}** карт. | Склеено дублей: **{rem_i}** | прошло {_el_m:.1f} мин, осталось ~{_rem_m:.1f} мин")
                        left_n, rem_n = deduplicate_semantic_kb(ds_key, progress_cb=_on_dd_prog)
                        st.session_state["rag_dedup_notice"] = f"✅ Дедупликация по всей базе выполнена: склеено похожих карточек {rem_n}, осталось {left_n}."
                        st.rerun()
                _insp_mode = st.radio("Режим инспектора:", ["📚 Научные карточки знаний", "📊 Числовые нормы и метрики (metrics)"], horizontal=True, key="rag_insp_mode")
                if _insp_mode == "📚 Научные карточки знаний":
                    sq1, sq2, sq3 = st.columns(3)
                    q_str = sq1.text_input("Поисковый запрос (RU / EN):", placeholder="жировая дистрофия, NEFA, BHB...", key="rag_q_str")
                    f_sp = sq2.selectbox("Вид:", ["Все", "КРС", "Телята", "Свиньи", "Птица", "МРС", "Мелкие домашние", "Общая"], key="rag_f_sp")
                    f_lvl = sq3.selectbox("Уровень:", ["Все", "Молекулярный", "Клеточный", "Тканевой", "Органный", "Системный", "Организменный"], key="rag_f_lvl")
                    for h in search_pilot_kb(q_str, f_sp, f_lvl)[:15]:
                        st.markdown(f"- **`{h.get('mf_id', str())}`** ({h.get('species', 'Все виды')} | *{', '.join(h.get('bio_levels') or list())}* | **{h.get('chain_role', '')}**): {h.get('fact_summary', '')} *(Источники: {', '.join(h.get('sources') or list())})*")
                else:
                    mc1, mc2, mc3, mc4 = st.columns([1.4, 1.0, 1.1, 1.0])
                    m_q = mc1.text_input("Показатель (analyte):", placeholder="calcium, glucose, bhb, lysine...", key="rag_m_q").strip()
                    _m_sh_map = {"Все": "", "🐄 КРС": "cattle", "🐖 Свиньи": "swine", "🐔 Птица": "poultry", "🐑 МРС": "small_ruminants", "🐎 Лошади": "equine", "🐕 МДЖ": "pets", "🌾 Корма": "feeds_raw", "🌐 Общая": "general"}
                    m_sh_lbl = mc2.selectbox("Видовой срез:", list(_m_sh_map.keys()), key="rag_m_sh")
                    m_mod = mc3.selectbox("Профильный модуль:", ["Все", "biochem_cattle", "rations_cattle", "lactation_milk", "colostrum_krs", "general_norms"], key="rag_m_mod")
                    m_st = mc4.selectbox("Статус нормы:", ["Все", "confirmed", "partially_confirmed", "unverified", "conflict", "deprecated"], key="rag_m_st")
                    import sqlite3 as _sq_m, pandas as _pd_m
                    _cx_m = _sq_m.connect(str(KC_DIR / "kb.sqlite"), timeout=5)
                    _wq, _wp = ["1=1"], []
                    if m_q:
                        _wq.append("(LOWER(analyte_canon) LIKE ? OR LOWER(source_table) LIKE ?)")
                        _wp.extend([f"%{m_q.lower()}%", f"%{m_q.lower()}%"])
                    if _m_sh_map[m_sh_lbl]:
                        _wq.append("species_shard=?"); _wp.append(_m_sh_map[m_sh_lbl])
                    if m_mod != "Все":
                        _wq.append("module_code=?"); _wp.append(m_mod)
                    if m_st != "Все":
                        _wq.append("status=?"); _wp.append(m_st)
                    _where_s = " AND ".join(_wq)
                    _tot_found = _cx_m.execute(f"SELECT COUNT(*) FROM metrics WHERE {_where_s}", _wp).fetchone()[0]
                    _m_rows = _cx_m.execute(f"SELECT analyte_canon, species, age_group, min_val, max_val, exact_val, unit, condition, status, source_name, mf_id FROM metrics WHERE {_where_s} ORDER BY CASE status WHEN 'confirmed' THEN 1 WHEN 'partially_confirmed' THEN 2 WHEN 'unverified' THEN 3 ELSE 4 END, id DESC LIMIT 100", _wp).fetchall()
                    _cx_m.close()
                    st.caption(f"Найдено числовых норм по фильтру: **{_tot_found:,}** (показаны первые {len(_m_rows)} шт.)".replace(",", " "))
                    if _m_rows:
                        _df_m = _pd_m.DataFrame(_m_rows, columns=["Показатель", "Вид", "Группа", "Мин", "Макс", "Точно", "Ед. изм.", "Условие", "Статус", "Источник", "ID карточки"])
                        st.dataframe(_df_m, use_container_width=True, hide_index=True)

def render_instructions_registry_page():
    st.markdown("## 💊 Реестр официальных инструкций (Вакцины / Ветпрепараты / Кормовые добавки)")
    import urllib.request
    from kb_engine.kb_storage import get_kb_conn
    _kcx = get_kb_conn()
    _ak = load_deepseek_api_key()
    _kc1, _kc2, _kc3, _kc4 = st.columns([1.6, 2.6, 1.5, 1.0])
    _bal_txt = "Не проверен"; _key_st = "🔴 Не задан" if not _ak else "🟢 Активен"
    if _ak:
        try:
            _rq = urllib.request.Request("https://api.deepseek.com/user/balance", headers={"Authorization": f"Bearer {_ak}", "User-Agent": "Mozilla/5.0"})
            with _requests_urlopen(_rq, timeout=8) as _rs: _bd = json.loads(_rs.read().decode("utf-8"))
            from kb_engine.deepseek_pricing import render_pricing_memo_markdown as _rpm_reg
            with st.expander("💡 Памятка по актуальным тарифам DeepSeek API (24/7) и экономии до 90% на Context Caching", expanded=False):
                st.markdown(_rpm_reg())
            _bis = _bd.get("balance_infos") or []
            _cny = sum(float(x.get("total_balance") or 0) for x in _bis if x.get("currency") == "CNY")
            _usd = sum(float(x.get("total_balance") or 0) for x in _bis if x.get("currency") == "USD")
            _bu = round(_usd + (_cny / 7.25), 2)
            _bal_txt = f"{_bu:.2f} USD / {_cny:.2f} CNY (~{_bu*3.25:.2f} BYN)"
            _key_st = "🟢 Активен" if _bd.get("is_available", True) else "🟡 Баланс 0"
        except Exception: _key_st = "🟡 Ошибка связи"
    _ir = _kcx.execute("SELECT COUNT(*), COALESCE(SUM(cost_usd),0), COALESCE(SUM(cost_byn),0) FROM ingest_runs WHERE source_name LIKE ?", ("[Инструкция]%",)).fetchone()
    _tot_ds = _kcx.execute("SELECT COALESCE(SUM(cost_usd),0), COALESCE(SUM(cost_byn),0) FROM ingest_runs").fetchone()
    _kc1.metric("Ключ DeepSeek API", _key_st, _bal_txt)
    _kc2.metric("Общий расход DeepSeek (Портал + Реестр)", f"{float(_tot_ds[0]):.2f} USD / {float(_tot_ds[1]):.2f} BYN", f"В т.ч. Реестр: {float(_ir[1]):.2f} USD")
    _uniq_cnt = _kcx.execute("SELECT COUNT(*) FROM product_instructions").fetchone()[0]
    _kc3.metric("Уникальных в реестре", f"{int(_uniq_cnt)} шт.", f"Всего прогонов: {int(_ir[0])}")
    if _kc4.button("🔄 Обновить", key="btn_ref_ikpi"): st.rerun()
    _render_instructions_registry_ui()
