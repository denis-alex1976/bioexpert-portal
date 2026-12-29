import base64
import json
import math
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import threading as _thr_ds
from kb_engine.deepseek_pricing import sync_ds_pricing_from_web as _sync_ds_pr
_thr_ds.Thread(target=_sync_ds_pr, daemon=True).start()

from audit_logger import ensure_session_started, log_activity, save_client_report
from client_cabinet_module import render_client_cabinet_module
from biochem_module import render_biochem_module
from ration_builder_module import render_ration_builder_module
from amr_module import render_amr_module
from feed_budget_module import render_feed_budget_module
from auth_rbac import (
    has_access,
    render_superadmin_cabinet,
    render_user_badge_sidebar,
    require_login,
)
import importlib
import zcm_engine as _zcm_eng_mod
import zcm_ingredients as _zcm_ing_mod
importlib.reload(_zcm_eng_mod)
importlib.reload(_zcm_ing_mod)

from load_pbpk_db import FoodAnimalPBPKDatabase
from zcm_engine import (
    CALF_HEALTH_STATES,
    ELECTROLYTE_PRESETS,
    STARTER_PRESETS,
    ZCM_FAT_SOURCES,
    ZCM_PROTEIN_SOURCES,
    build_weekly_weaning_schedule,
    elec_grams_to_mmol_100g,
    evaluate_zcm_ration,
    find_optimal_feeding_strategies,
    optimize_full_ration_portfolio,
    optimize_zcm_addition,
)
from zcm_ingredients import (
    DEFAULT_INGREDIENTS,
    DEFAULT_STARTER_INGREDIENTS,
    RAW_MATERIAL_CLASSES,
    auto_build_ingredient_profile,
    compute_recipe_composition,
    compute_starter_composition,
    delete_electrolyte_recipe,
    delete_ingredient_item,
    can_delete_record,
    delete_starter_ingredient,
    delete_starter_recipe,
    delete_zcm_recipe,
    load_ingredients_db,
    publish_zcm_recipe,
    load_saved_electrolytes,
    load_saved_recipes,
    load_saved_starters,
    load_starter_ingredients,
    save_electrolyte_recipe,
    save_ingredient_item,
    save_starter_ingredient,
    save_starter_recipe,
    save_zcm_recipe,
)

try:
    from kb_maintenance_daemon import ensure_maintenance_daemon_running
    ensure_maintenance_daemon_running("Автозапуск при старте портала")
except Exception:
    pass

st.set_page_config(page_title="Биоэксперт — Единая платформа", layout="wide")

# Базовые стили таблиц и цветовых заголовков блоков (абзацев)
st.markdown(
    """
    <style>
    .bio-table { width: 100%; border-collapse: collapse; margin-bottom: 1rem; font-size: 0.92rem; }
    .bio-table th { background-color: #f0f2f6; color: #1f2937; font-weight: 600; padding: 10px 8px; border: 1px solid #d1d5db; text-align: center !important; vertical-align: middle !important; }
    .bio-table td { padding: 9px 8px; border: 1px solid #e5e7eb; text-align: center !important; vertical-align: middle !important; }
    .block-banner-green { background: linear-gradient(90deg, #ecfdf5 0%, #f0fdf4 100%); border-left: 5px solid #16a34a; padding: 8px 14px; border-radius: 6px; font-weight: 700; color: #14532d; margin-bottom: 10px; }
    .block-banner-blue { background: linear-gradient(90deg, #eff6ff 0%, #f8fafc 100%); border-left: 5px solid #2563eb; padding: 8px 14px; border-radius: 6px; font-weight: 700; color: #1e3a8a; margin-bottom: 10px; }
    .block-banner-amber { background: linear-gradient(90deg, #fffbeb 0%, #fefce8 100%); border-left: 5px solid #d97706; padding: 8px 14px; border-radius: 6px; font-weight: 700; color: #78350f; margin-bottom: 10px; }
    .block-sep { border: 0; border-top: 2px solid #cbd5e1; margin: 22px 0 22px 0; }
    .rec-callout { background-color: #f0fdf4; border: 1px solid #86efac; border-left: 5px solid #16a34a; color: #14532d; padding: 10px 14px; border-radius: 6px; margin-top: 8px; font-size: 0.92rem; }
    h1, h2, h3, [data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 { color: #8b0000 !important; }
    [data-testid="stSidebar"] .stRadio label p, [data-testid="stCheckbox"] label p, [data-testid="stExpander"] summary p { color: #8b0000 !important; font-weight: 600 !important; }
    /* Эффектное выделение вкладок (Tabs) через стандартный WAI-ARIA role="tablist" / role="tab" */
    [role="tablist"] {
        gap: 10px !important;
        background-color: #f3e8ff !important;
        padding: 8px 10px !important;
        border-radius: 10px !important;
        border: 1.5px solid #c084fc !important;
    }
    [role="tab"] {
        background-color: #e9d5ff !important;
        color: #581c87 !important;
        border-radius: 8px !important;
        padding: 10px 18px !important;
        border: 1.5px solid #a855f7 !important;
        text-transform: uppercase !important;
        font-weight: 800 !important;
    }
    [role="tab"] * {
        color: #581c87 !important;
        font-weight: 800 !important;
        font-size: 0.95rem !important;
        text-transform: uppercase !important;
        letter-spacing: 0.4px !important;
    }
    [role="tab"][aria-selected="true"] {
        background: linear-gradient(90deg, #7e22ce 0%, #581c87 100%) !important;
        border-color: #3b0764 !important;
        box-shadow: 0 3px 8px rgba(88, 28, 135, 0.35) !important;
    }
    [role="tab"][aria-selected="true"] * {
        color: #ffffff !important;
    }
    /* Уровень 1: Плашки выбора модулей в главном меню сайдбара — строго одинаковые по ширине и высоте */
    [data-testid="stSidebar"] [role="radiogroup"],
    [data-testid="stSidebar"] [role="radiogroup"] > div {
        width: 100% !important;
        display: flex !important;
        flex-direction: column !important;
        gap: 6px !important;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label {
        width: 100% !important;
        box-sizing: border-box !important;
        min-height: 44px !important;
        display: flex !important;
        align-items: center !important;
        background: linear-gradient(90deg, #fff1f2 0%, #ffe4e6 100%);
        border: 1px solid #fda4af;
        border-left: 5px solid #8b0000;
        border-radius: 8px;
        padding: 8px 12px !important;
        margin: 0 !important;
        transition: all 0.15s ease;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label p {
        line-height: 1.25 !important;
        margin: 0 !important;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
        background: linear-gradient(90deg, #8b0000 0%, #6b0000 100%) !important;
        border-color: #450a0a !important;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p {
        color: #ffffff !important;
    }
    /* Уровень 3: Плашки сворачиваемых блоков (Expander) — иерархия по зонам */
    [data-testid="stSidebar"] [data-testid="stExpander"] summary {
        background: linear-gradient(90deg, #eff6ff 0%, #dbeafe 100%) !important;
        border: 1px solid #93c5fd !important;
        border-left: 5px solid #2563eb !important;
        border-radius: 8px !important;
        padding: 8px 12px !important;
    }
    [data-testid="stSidebar"] [data-testid="stExpander"] summary p {
        color: #1e3a8a !important;
        font-weight: 700 !important;
    }
    /* Кнопка сброса сценария (вне колонок) — строго по центру (только stBaseButton-secondary, не затрагивая selectbox!) */
    [data-testid="stSidebar"] [data-testid="stExpander"] button[data-testid="baseButton-secondary"],
    [data-testid="stSidebar"] [data-testid="stExpander"] button[data-testid="stBaseButton-secondary"] {
        display: flex !important;
        justify-content: center !important;
        align-items: center !important;
        text-align: center !important;
        width: 100% !important;
    }
    /* Все 12 кнопок сценариев внутри 2-колоночной сетки — строго по левому краю */
    [data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stHorizontalBlock"] button[data-testid="baseButton-secondary"],
    [data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stHorizontalBlock"] button[data-testid="stBaseButton-secondary"] {
        justify-content: flex-start !important;
        text-align: left !important;
        padding-left: 10px !important;
        padding-right: 8px !important;
    }
    [data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stHorizontalBlock"] button[data-testid="baseButton-secondary"] > div,
    [data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stHorizontalBlock"] button[data-testid="stBaseButton-secondary"] > div,
    [data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stHorizontalBlock"] button[data-testid="baseButton-secondary"] p,
    [data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stHorizontalBlock"] button[data-testid="stBaseButton-secondary"] p {
        display: flex !important;
        justify-content: flex-start !important;
        text-align: left !important;
        width: 100% !important;
        margin: 0 !important;
        white-space: nowrap !important;
    }
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] summary {
        background: linear-gradient(90deg, #f1f5f9 0%, #e2e8f0 100%) !important;
        border: 1px solid #94a3b8 !important;
        border-left: 5px solid #334155 !important;
        border-radius: 8px !important;
        padding: 10px 14px !important;
    }
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] summary p {
        color: #1e293b !important;
        font-weight: 700 !important;
        font-size: 0.96rem !important;
    }
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] [data-testid="stExpander"] summary {
        background: linear-gradient(90deg, #fffbeb 0%, #fef3c7 100%) !important;
        border: 1.5px solid #f59e0b !important;
        border-left: 6px solid #d97706 !important;
        border-radius: 8px !important;
    }
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] [data-testid="stExpander"] summary p {
        color: #78350f !important;
        font-weight: 800 !important;
    }
    /* Фиксированный заголовок активного модуля по центру верхней шапки в одну строку */
    .top-sticky-module-title {
        position: fixed;
        top: 14px;
        left: calc(50% + 140px);
        transform: translateX(-50%);
        z-index: 999991;
        background: linear-gradient(90deg, #fff1f2 0%, #ffe4e6 100%);
        color: #8b0000;
        border: 1.5px solid #fda4af;
        border-left: 6px solid #8b0000;
        border-right: 6px solid #8b0000;
        border-radius: 9px;
        padding: 6px 22px;
        font-weight: 900;
        font-size: 1.18rem;
        letter-spacing: 0.6px;
        text-transform: uppercase;
        white-space: nowrap;
        box-shadow: 0 3px 10px rgba(139, 0, 0, 0.16);
        pointer-events: none;
    }
    /* Ровная сетка из 5 одинаковых светофорных KPI-плиток */
    .kpi-grid-5 {
        display: grid;
        grid-template-columns: repeat(5, minmax(0, 1fr));
        gap: 12px;
        align-items: stretch;
        margin: 10px 0 14px 0;
    }
    .kpi-card {
        border-radius: 10px;
        padding: 12px 14px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        min-height: 104px;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.06);
        border: 1.5px solid #cbd5e1;
        border-left-width: 6px;
    }
    .kpi-ok { background: linear-gradient(135deg, #f0fdf4 0%, #dcfce7 100%); border-color: #86efac; border-left-color: #16a34a; color: #14532d; }
    .kpi-warn { background: linear-gradient(135deg, #fefce8 0%, #fef9c3 100%); border-color: #fde047; border-left-color: #ca8a04; color: #713f12; }
    .kpi-bad { background: linear-gradient(135deg, #fef2f2 0%, #fee2e2 100%); border-color: #fca5a5; border-left-color: #dc2626; color: #7f1d1d; }
    .kpi-title { font-size: 0.80rem; font-weight: 700; opacity: 0.92; margin-bottom: 4px; min-height: 2.2em; line-height: 1.15; }
    .kpi-val { font-size: 1.42rem; font-weight: 900; line-height: 1.15; margin-bottom: 5px; }
    .kpi-sub { font-size: 0.77rem; font-weight: 600; opacity: 0.92; }
    .block-container {
        padding-top: 3.2rem !important;
    }
    /* Служебные кнопки внизу левого сайдбара (вне экспандеров) */
    [data-testid="stSidebar"] [data-testid="stVerticalBlock"] > div:not([data-testid="stExpander"]) button {
        font-weight: 700 !important;
        justify-content: center !important;
        text-align: center !important;
        border-radius: 8px !important;
    }
    div.st-key-sb_btn_apply_path_a button {
        background: linear-gradient(90deg, #16a34a 0%, #15803d 100%) !important;
        border: 1.5px solid #14532d !important;
        color: #ffffff !important;
        white-space: pre-line !important;
        line-height: 1.25 !important;
        padding-top: 8px !important;
        padding-bottom: 8px !important;
    }
    div.st-key-sb_btn_revert_opt button {
        background: linear-gradient(90deg, #2563eb 0%, #1d4ed8 100%) !important;
        border: 1.5px solid #1e3a8a !important;
        color: #ffffff !important;
    }
    div.st-key-sb_btn_zcm_to_biochem button {
        background: linear-gradient(90deg, #fff1f2 0%, #ffe4e6 100%) !important;
        border: 1.5px solid #e11d48 !important;
        color: #881337 !important;
    }
    div.st-key-sb_btn_zcm_to_fb button {
        background: linear-gradient(90deg, #f0fdf4 0%, #dcfce7 100%) !important;
        border: 1.5px solid #15803d !important;
        color: #14532d !important;
    }
    div.st-key-sb_btn_reset_all_zcm button {
        background: linear-gradient(90deg, #fffbeb 0%, #fef3c7 100%) !important;
        border: 1.5px solid #f59e0b !important;
        color: #92400e !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

def apply_user_branding(user_rec: dict) -> None:
    """Отображает персональный логотип панели и водяной знак без конфликта с React DOM."""
    if has_access("ui_show_sidebar_logo"):
        sb_path = Path(user_rec.get("sidebar_logo", "ЛогоДП.png"))
        if sb_path.exists():
            st.sidebar.image(str(sb_path), use_container_width=True)
            st.sidebar.caption("DP-аналитика • Система «Биоэксперт»")

    if has_access("ui_show_watermark"):
        wm_path = Path(user_rec.get("watermark_logo", "ЛогоДП.png"))
        if wm_path.exists():
            b64_wm = base64.b64encode(wm_path.read_bytes()).decode("utf-8")
            st.markdown(
                f"""
                <div style="position:fixed; top:50%; left:58%; transform:translate(-50%,-50%);
                            width:480px; height:480px; background-image:url('data:image/png;base64,{b64_wm}');
                            background-repeat:no-repeat; background-position:center; background-size:contain;
                            opacity:0.06; pointer-events:none; z-index:0;"></div>
                """,
                unsafe_allow_html=True,
            )

import re as _re_fmt

def fmt_num(val: float | int, dec: int = 2) -> str:
    """Форматирует число с пробелами между разрядами (например: 12 450.50)."""
    if dec == 0:
        return f"{int(round(val)):,}".replace(",", " ")
    return f"{float(val):,.{dec}f}".replace(",", " ")

def _format_thousands_html(html_str: str) -> str:
    """Разделяет на разряды 4+ значные числа в HTML-таблицах, не разрывая календарные годы (1990–2035)."""
    def _repl_num(m):
        raw_int = m.group(1)
        dec_part = m.group(2) or ""
        if not dec_part and len(raw_int) == 4 and 1990 <= int(raw_int) <= 2035:
            return raw_int
        return f"{int(raw_int):,}".replace(",", " ") + dec_part

    parts = _re_fmt.split(r"(<[^>]+>)", html_str)
    for idx_p in range(0, len(parts), 2):
        parts[idx_p] = _re_fmt.sub(
            r"(?<![\d.,-])(\d{4,})(?:([.,]\d+))?",
            _repl_num,
            parts[idx_p],
        )
    return "".join(parts)

ZCM_ABBREVIATIONS = {
    "PBPK": "РВРК (Physiologically Based Pharmacokinetic model — физиологически обоснованная фармакокинетическая модель организма телёнка, Lin et al., 2020)",
    "РВРК": "физиологически обоснованная фармакокинетическая модель организма телёнка (PBPK, Lin et al., 2020)",
    "SID": "разница сильных ионов ([Na⁺] + [K⁺] − [Cl⁻], мЭкв/л) — показатель ощелачивающей способности электролита (оптимум 60–80 мЭкв/л по Constable, 2009)",
    "ЗЦМ": "заменитель цельного молока",
    "СВ": "сухое вещество",
    "ПСВ": "потребление сухого вещества (выпойка + стартер)",
    "СП": "сырой протеин",
    "ПП": "переваримый (усвояемый) протеин",
    "ОЭ": "обменная энергия",
    "с/с": "среднесуточный",
    "ЖМ": "живая масса",
    "НКТ": "нижняя критическая температура среды (+15 °C до 21 дн., +5 °C старше 21 дн.)",
    "СОМ": "сухое обезжиренное молоко",
    "WPC": "концентрат сывороточных белков (Whey Protein Concentrate)",
    "SPC": "концентрат соевого белка (Soy Protein Concentrate)",
    "БРК": "болезни респираторного комплекса телят (бронхопневмония)",
    "ЖКТ": "желудочно-кишечный тракт",
    "ЛЖК": "летучие жирные кислоты",
    "НЭЖК": "неэстерифицированные жирные кислоты",
    "ОЦК": "объём циркулирующей крови (~6.9–7.8% ЖМ по РВРК Lin et al., 2020)",
    "Ht": "гематокрит (норма у телят 28–38%; > 38% — сгущение крови при обезвоживании, < 28% — анемия)",
    "Перфузия": "интенсивность кровоснабжения (прохождения крови через капилляры) слизистой кишечника и органов",
    "Гипоосмоляльность": "низкая концентрация солей/сахаров (< 280 мОсм/кг H₂O) — тормозит сычужное створаживание казеина",
    "Гиперосмоляльность": "избыточная концентрация ЗЦМ/солей (> 450 мОсм/кг H₂O) — вытягивает воду из крови в кишечник (неинфекционная осмотическая диарея)",
    "ОАК": "общий клинический анализ крови в модуле «ОАК КРС» (Ht, эритроциты, гемоглобин, MCV/MCH для диагностики вида анемии)",
    "ИФА": "иммуноферментный анализ (общие колостральные IgG и специфические антитела)",
    "IgG": "иммуноглобулины класса G (колостральные антитела)",
    "КМАФАнМ": "количество мезофильных аэробных и факультативно-анаэробных микроорганизмов",
}

_ABBR_PATTERN = _re_fmt.compile(
    r"(?<![А-Яа-яЁёA-Za-z0-9_/*])(" + "|".join(_re_fmt.escape(k) for k in sorted(ZCM_ABBREVIATIONS.keys(), key=len, reverse=True)) + r")(?![А-Яа-яЁёA-Za-z0-9_*])"
)

def mark_abbreviations_html(html_str: str) -> str:
    """Добавляет звёздочку (*) и всплывающую подсказку строго в текстовых узлах HTML, не затрагивая теги и атрибуты."""
    parts = _re_fmt.split(r"(<[^>]+>)", html_str)
    for idx_p in range(0, len(parts), 2):
        if not parts[idx_p]:
            continue
        parts[idx_p] = _ABBR_PATTERN.sub(
            lambda m: f'<span title="{m.group(1)} — {ZCM_ABBREVIATIONS[m.group(1)]}" style="cursor:help;">{m.group(1)}*</span>',
            parts[idx_p],
        )
    return "".join(parts)

def render_zcm_abbreviations_footer() -> None:
    """Выводит внизу страницы полупрозрачным чёрным курсивом базу всех используемых сокращений."""
    items_str = "; ".join(f"<b>{k}*</b> — {v}" for k, v in ZCM_ABBREVIATIONS.items())
    st.markdown(
        f"""
        <div style="margin-top:26px; padding-top:12px; border-top:1px solid rgba(15, 23, 42, 0.16);
                    color:rgba(15, 23, 42, 0.56); font-style:italic; font-size:0.81rem; line-height:1.45;">
            <b>База сокращений, используемых в расчётах и таблицах:</b> {items_str}.
        </div>
        """,
        unsafe_allow_html=True,
    )

def _nbsp_html_text_nodes(html_str: str) -> str:
    """Применяет nbsp_units только к видимым текстовым узлам HTML, не затрагивая атрибуты тегов."""
    parts = _re_fmt.split(r"(<[^>]+>)", html_str)
    for idx_p in range(0, len(parts), 2):
        if parts[idx_p]:
            parts[idx_p] = nbsp_units(parts[idx_p])
    return "".join(parts)

def render_centered_table(df: pd.DataFrame) -> None:
    raw_html = df.to_html(index=False, classes="bio-table", escape=False)
    st.markdown(mark_abbreviations_html(_format_thousands_html(_nbsp_html_text_nodes(raw_html))), unsafe_allow_html=True)

def color_badge(text: str, status: str) -> str:
    styles = {
        "ok": "background-color:#dcfce7; color:#166534; font-weight:700; padding:4px 10px; border-radius:6px; display:inline-block;",
        "warn": "background-color:#fef9c3; color:#854d0e; font-weight:700; padding:4px 10px; border-radius:6px; display:inline-block;",
        "bad": "background-color:#fee2e2; color:#991b1b; font-weight:700; padding:4px 10px; border-radius:6px; display:inline-block;",
    }
    return f"<span style='{styles.get(status, '')}'>{text}</span>"

def nbsp_units(text: str) -> str:
    """Адаптивно группирует текст по смысловым фразам (до запятой/точки/скобок) с учётом реальной ширины контейнера."""
    clean = text.replace("<br/>", " ").replace("<br>", " ")
    clean = clean.replace(" × ", "\u00a0×\u00a0").replace(" / ", "\u00a0/\u00a0")
    clean = clean.replace("≤ ", "≤\u00a0").replace("≥ ", "≥\u00a0")
    clean = _re_fmt.sub(
        r"([≤≥]?\s*\d+(?:[.,–-]\d+)?)\s*(л/сут|кг/сут|г/сут|г/л|л|г|кг|мл|мг|дн\.|сут|ч|мес\.|гол\.|°C|мОсм/кг|мОсм|BYN|%|Brix|ЖМ\*?|СВ\*?|ОЭ\*?|СП\*?)",
        lambda m: "<span style='white-space:nowrap;'>" + m.group(1).replace(" ", "\u00a0") + "\u00a0" + m.group(2) + "</span>",
        clean,
    )
    clean = _re_fmt.sub(
        r"\(([^()]{1,42})\)",
        lambda m: "<span style='white-space:nowrap;'>(" + m.group(1).replace(" ", "\u00a0") + ")</span>",
        clean,
    )
    return clean

def hint_green(text: str) -> None:
    st.markdown(
        f"<div style='color:#1b7e34; font-size:0.84rem; margin-top:-0.45rem; margin-bottom:0.6rem; line-height:1.35;'>✔ {nbsp_units(text)}</div>",
        unsafe_allow_html=True,
    )

@st.cache_resource
def init_core_data():
    db = FoodAnimalPBPKDatabase(data_dir=".")
    db.load_master()
    db.load_all_files(strict=False)
    drugs = json.loads(Path("drugs_catalog.json").read_text(encoding="utf-8"))
    return db, drugs

CURRENT_USER = require_login()
ensure_session_started(
    CURRENT_USER["username"],
    CURRENT_USER.get("full_name", ""),
    CURRENT_USER.get("role", "user"),
)
apply_user_branding(CURRENT_USER)
render_user_badge_sidebar(CURRENT_USER)
from kb_engine.i18n import apply_safe_ui_i18n as _apply_i18n
_apply_i18n(st, CURRENT_USER.get("ui_lang") or st.session_state.get("ui_lang", "ru"))
db, DRUG_DATABASE = init_core_data()

nav_items = []
if has_access("mod_client_cabinet"):
    nav_items.append("👤 Личный кабинет")
if has_access("mod_colostrum_bank"):
    nav_items.append("🧊 Банк молозива")
if has_access("mod_colostrum_feeding"):
    nav_items.append("🍼 Выпойка новорождённых телят")
if has_access("mod_zcm"):
    nav_items.append("🥛 ЗЦМ и кормление телят")
if has_access("mod_feed_budget"):
    nav_items.append("🌾 Кормовой бюджет стада")
if has_access("mod_amr"):
    nav_items.append("💊 Антибиотики (EUCAST)")
if has_access("mod_biochem"):
    nav_items.append("🩸 Биохимия крови КРС")
if has_access("mod_vac_audit"):
    nav_items.append("💉 Аудит схем вакцинаций")
if has_access("mod_ration_builder"):
    nav_items.append("🐄 Рационы и аудит КРС")
if has_access("mod_pbpk"):
    nav_items.append("🧬 PBPK и сроки ожидания")
if has_access("mod_b2c_assistant"):
    nav_items.append("🤖 ИИ-Ассистент «Биоэксперт»")
if has_access("mod_inst_registry"):
    nav_items.append("💊 Реестр инструкций")
if CURRENT_USER.get("role") == "superadmin":
    nav_items.append("⚙️ Кабинет Суперадмина")

if not nav_items:
    st.warning("Для вашей учётной записи не включён ни один модуль. Обратитесь к Суперадмину.")
    st.stop()

if "force_nav_section" in st.session_state and st.session_state["force_nav_section"] in nav_items:
    st.session_state["nav_radio_idx"] = nav_items.index(st.session_state.pop("force_nav_section"))
from kb_engine.i18n import t as _tr_nav
_nav_lang = CURRENT_USER.get("ui_lang") or st.session_state.get("ui_lang", "ru")
_nav_map_en = {"👤 Личный кабинет": "nav_cabinet", "🧊 Банк молозива": "nav_col_bank", "🍼 Выпойка новорождённых телят": "nav_col_feed", "🥛 ЗЦМ и кормление телят": "nav_zcm", "🌾 Кормовой бюджет стада": "nav_feed_bud", "💊 Антибиотики (EUCAST)": "nav_amr", "🩸 Биохимия крови КРС": "nav_biochem", "💉 Аудит схем вакцинаций": "nav_vac", "🐄 Рационы и аудит КРС": "nav_ration", "🧬 ПБФК и сроки ожидания": "nav_pbpk", "🤖 ИИ-Ассистент «Биоэксперт»": "nav_b2c", "📋 Реестр инструкций": "nav_inst"}
active_section = st.sidebar.radio(_tr_nav("nav_title", _nav_lang), nav_items, index=st.session_state.get("nav_radio_idx", 0), format_func=lambda x: _tr_nav(_nav_map_en[x], _nav_lang) if x in _nav_map_en else x)
log_activity(module_name=active_section)
st.sidebar.markdown("---")

MILK_GRADES = {
    "Сорт Экстра (СТБ 1598)": {"fat_pct": 3.80, "protein_pct": 3.25, "lactose_pct": 4.75, "ash_pct": 0.72, "brix_est": 10.67, "risk": "low", "is_market": True, "note": "Эталонное товарное молоко."},
    "Высший сорт": {"fat_pct": 3.60, "protein_pct": 3.10, "lactose_pct": 4.65, "ash_pct": 0.72, "brix_est": 10.22, "risk": "low", "is_market": True, "note": "Товарное молоко."},
    "Несортовое молоко (повыш. кислотность / КМАФАнМ)": {"fat_pct": 3.40, "protein_pct": 2.95, "lactose_pct": 4.40, "ash_pct": 0.73, "brix_est": 9.63, "risk": "medium", "is_market": False, "note": "ВНИМАНИЕ: обязательна пастеризация (60 °C, 60 мин)."},
    "Молоко маститных коров (маститное / лечебное)": {"fat_pct": 3.10, "protein_pct": 2.80, "lactose_pct": 3.90, "ash_pct": 0.85, "brix_est": 8.80, "risk": "high", "is_market": False, "note": "ОПАСНОСТЬ: риск патогенов и остатков антибиотиков!"},
}

ZCM_BASE_PRESETS = {
    "ЗЦМ Стартер 24/20 (молочный)": {"dm_pct": 96.0, "cp_pct": 24.0, "fat_pct": 20.0, "lactose_pct": 44.0, "ash_pct": 8.0, "fiber_pct": 0.2, "prot_src": "100% молочный белок (СОМ + сывороточный концентрат WPC)", "fat_src": "Молочный жир + кокосовое масло (премиум)", "price": 7.80},
    "ЗЦМ Стандарт 22/18 (с соевым концентратом)": {"dm_pct": 96.0, "cp_pct": 22.0, "fat_pct": 18.0, "lactose_pct": 48.0, "ash_pct": 8.0, "fiber_pct": 1.2, "prot_src": "Молочный + концентрат соевого белка (SPC, до 20%)", "fat_src": "Кокосовое + пальмовое масло (спрей-сушка, лецитин)", "price": 6.10},
    "ЗЦМ Эконом 20/16 (растительный)": {"dm_pct": 95.5, "cp_pct": 20.0, "fat_pct": 16.0, "lactose_pct": 51.0, "ash_pct": 8.5, "fiber_pct": 2.8, "prot_src": "Высокая доля растительных белков (соя/пшеница/горох > 35%)", "fat_src": "Животный жир (говяжий / свиной) + эмульгаторы", "price": 4.90},
    "Ручной ввод питательности ЗЦМ": {"dm_pct": 96.0, "cp_pct": 23.0, "fat_pct": 19.0, "lactose_pct": 46.0, "ash_pct": 8.0, "fiber_pct": 0.5, "prot_src": "100% молочный белок (СОМ + сывороточный концентрат WPC)", "fat_src": "Кокосовое + пальмовое масло (спрей-сушка, лецитин)", "price": 6.50},
}

def lin2020_ref_bw(age_days: float) -> float:
    t = max(0.0, float(age_days))
    return 41.04 + 0.5584 * t + 0.001787 * (t ** 2) - 1.549e-6 * (t ** 3) - 1.332e-9 * (t ** 4)

def render_raw_recipe_builder(prefix: str) -> dict | None:
    """Синий блок конструктора сырьевых компонентов с сохранением нового сырья в базу."""
    with st.container(border=True):
        st.markdown("<div class='block-banner-blue'>🧪 Конструктор сырьевых компонентов ЗЦМ (%)</div>", unsafe_allow_html=True)
        ing_db = load_ingredients_db()
        all_ings = list(ing_db.keys())

        with st.expander("➕ Добавить новый сырьевой компонент в справочник (сохраняется в базу)"):
            new_ing_name = st.text_input("Название нового сырья", key=f"{prefix}_ning_n")
            new_ing_cls = st.selectbox("Класс сырья (авторасчёт переваримости и осмоляльности)", list(RAW_MATERIAL_CLASSES.keys()), key=f"{prefix}_ning_c")
            ci1, ci2, ci3 = st.columns(3)
            in_cp = ci1.number_input("Белок % (-1 = авто)", -1.0, 95.0, -1.0, 0.5, key=f"{prefix}_ning_cp")
            in_fat = ci2.number_input("Жир % (-1 = авто)", -1.0, 95.0, -1.0, 0.5, key=f"{prefix}_ning_fat")
            in_lac = ci3.number_input("Лактоза % (-1 = авто)", -1.0, 95.0, -1.0, 0.5, key=f"{prefix}_ning_lac")
            ci4, ci5 = st.columns(2)
            in_ash = ci4.number_input("Зола % (-1 = авто)", -1.0, 90.0, -1.0, 0.5, key=f"{prefix}_ning_ash")
            in_dm = ci5.number_input("СВ % (-1 = авто)", -1.0, 99.5, -1.0, 0.5, key=f"{prefix}_ning_dm")
            st.caption("Оставьте -1 для показателей, которых нет в сертификате — заполнятся автоматически с примечанием.")
            if st.button("💾 Сохранить сырьевой компонент в базу", key=f"{prefix}_ning_btn"):
                if new_ing_name.strip():
                    prof = auto_build_ingredient_profile(
                        new_ing_name.strip(), new_ing_cls,
                        None if in_cp < 0 else in_cp, None if in_fat < 0 else in_fat,
                        None if in_lac < 0 else in_lac, None if in_ash < 0 else in_ash, None if in_dm < 0 else in_dm,
                    )
                    save_ingredient_item(new_ing_name.strip(), prof)
                    st.session_state["last_save_msg"] = f"✅ Сырьевой компонент «{new_ing_name.strip()}» успешно сохранён в базу данных!"
                    st.rerun()

        custom_ings_list = [k for k in all_ings if k not in DEFAULT_INGREDIENTS and can_delete_record(ing_db[k], is_builtin=False)]
        if custom_ings_list:
            with st.expander("🗑️ Удалить добавленный сырьевой компонент (доступны только ваши или права Админа)"):
                del_ing_sel = st.selectbox(
                    "Выберите сырьё для удаления",
                    custom_ings_list,
                    format_func=lambda x: f"{x} [автор: {ing_db[x].get('created_by', 'superadmin')}]",
                    key=f"{prefix}_del_ing_s",
                )
                if st.button("Удалить выбранное сырьё", key=f"{prefix}_del_ing_btn"):
                    if delete_ingredient_item(del_ing_sel):
                        st.session_state["last_save_msg"] = f"🗑️ Сырьевой компонент «{del_ing_sel}» удалён из базы."
                        st.rerun()

        default_ings = [x for x in ["Молочная сыворотка подсырная сухая", "Молочно-жировой концентрат (пальмовое и кокосовое масло)", "Соевая мука полножирная термообработанная", "Льняной жмых (микронизированный)"] if x in all_ings]
        chosen_ings = st.multiselect("Выберите компоненты в составе ЗЦМ:", all_ings, default=default_ings, key=f"{prefix}_ms_ings")
        if not chosen_ings:
            return None

        comp_list = []
        def_shares = [40.0, 25.0, 20.0, 15.0]
        for idx_c, ing_name in enumerate(chosen_ings):
            sh_val = st.number_input(f"Массовая доля (%): {ing_name}", 0.0, 100.0, def_shares[idx_c] if idx_c < len(def_shares) else 10.0, 1.0, key=f"{prefix}_sh_{ing_name}")
            if sh_val > 0:
                comp_list.append({"name": ing_name, "share_pct": sh_val})

        tot_sh = sum(x["share_pct"] for x in comp_list)
        if abs(tot_sh - 100.0) > 0.1:
            st.warning(f"Сумма долей: **{tot_sh:.1f}%** (нормализуется к 100% автоматически).")

        comp_res = compute_recipe_composition(comp_list, ing_db)
        if comp_res:
            comp_res["components"] = comp_list
            st.markdown(f"**Разнос белка:** {comp_res['protein_breakdown_str']}")
            st.markdown(f"**Разнос жира:** {comp_res['fat_breakdown_str']}")
            st.markdown(f"<div style='font-size:0.83rem; color:#1f2937; background:#ffffff; padding:8px; border:1px solid #dbeafe; border-radius:6px;'>{comp_res['summary_notes']}</div>", unsafe_allow_html=True)
        return comp_res

def render_zcm_editor_rbac(prefix: str, title: str, default_idx: int) -> dict:
    """Зелёный визуально обособленный блок параметров ЗЦМ с сохранением любой рецептуры в базу."""
    with st.expander(st.session_state.get("zcm_dom_salt", "") + f"🥛 {title}", expanded=bool(st.session_state.get("zcm_exp_all_top", False))):
        saved_recs = load_saved_recipes()
        combined_presets = dict(ZCM_BASE_PRESETS)
        for r_k, r_v in saved_recs.items():
            clean_rk = r_k.lstrip("⭐ ").strip()
            combined_presets[f"⭐ {clean_rk}"] = {
                "dm_pct": r_v["dm_pct"], "cp_pct": r_v["cp_pct"], "fat_pct": r_v["fat_pct"],
                "lactose_pct": r_v["lactose_pct"], "ash_pct": r_v["ash_pct"], "fiber_pct": r_v.get("fiber_pct", 0.8),
                "prot_src": r_v.get("prot_src", "100% молочный белок (СОМ + сывороточный концентрат WPC)"),
                "fat_src": r_v.get("fat_src", "Кокосовое + пальмовое масло (спрей-сушка, лецитин)"),
                "price": r_v.get("price", 6.40),
                "custom_dig_1_14": r_v["dig_1_14"], "custom_dig_15_30": r_v["dig_15_30"],
                "custom_dig_31_plus": r_v["dig_31_plus"], "custom_osm_factor": r_v["osm_factor"],
                "summary_notes": r_v.get("summary_notes", ""),
                "protein_breakdown_str": r_v.get("protein_breakdown_str", ""),
                "fat_breakdown_str": r_v.get("fat_breakdown_str", ""),
                "components": r_v.get("components", []),
                "raw_recipe_key": r_k,
            }

        p_names = list(combined_presets.keys())
        p_sel = st.selectbox("Рецептура ЗЦМ из базы", p_names, index=min(default_idx, len(p_names) - 1), key=f"{prefix}_pr")
        p_def = combined_presets[p_sel]
        selected_zcm_clean = p_sel.lstrip("⭐ ").strip()

        if "raw_recipe_key" in p_def:
            rec_meta_full = saved_recs.get(p_def["raw_recipe_key"], {})
            rec_owner = rec_meta_full.get("created_by", "superadmin")
            rec_glob = rec_meta_full.get("is_global", True)
            scope_lbl = "Общий эталон" if rec_glob else "Личный рецепт автора"
            st.caption(f"👤 Автор: **{rec_owner}** • Статус: **{scope_lbl}**")
            if p_def.get("protein_breakdown_str"):
                st.markdown(f"**Сырьевая основа белка (из базы):** {p_def['protein_breakdown_str']}")
            if p_def.get("fat_breakdown_str"):
                st.markdown(f"**Сырьевая основа жира (из базы):** {p_def['fat_breakdown_str']}")
            if p_def.get("summary_notes"):
                st.markdown(f"<div style='font-size:0.84rem; color:#1f2937; background:#f0fdf4; border-left:4px solid #16a34a; padding:8px; border-radius:6px; margin-bottom:8px;'>{p_def['summary_notes']}</div>", unsafe_allow_html=True)

            act_c1, act_c2 = st.columns(2)
            if can_delete_record(rec_meta_full, is_builtin=False):
                if act_c1.button(f"🗑️ Удалить «{selected_zcm_clean}»", key=f"{prefix}_del_rec_btn", use_container_width=True):
                    if delete_zcm_recipe(p_def["raw_recipe_key"]):
                        st.session_state["last_save_msg"] = f"🗑️ Рецептура ЗЦМ «{selected_zcm_clean}» удалена из базы."
                        st.rerun()
            else:
                act_c1.caption("🔒 Эталонный рецепт защищён от удаления")

            if CURRENT_USER.get("role") == "superadmin" and not rec_glob:
                if act_c2.button("⭐ Опубликовать для всех", key=f"{prefix}_pub_rec_btn", use_container_width=True):
                    if publish_zcm_recipe(p_def["raw_recipe_key"]):
                        st.session_state["last_save_msg"] = f"⭐ Рецепт «{selected_zcm_clean}» опубликован для всех пользователей!"
                        st.rerun()
        is_manual = (p_sel == "Ручной ввод питательности ЗЦМ")

        if has_access("zcm_func_upload_label"):
            up_img = st.file_uploader("Скан / фото этикетки ЗЦМ", type=["jpg", "jpeg", "png"], key=f"{prefix}_img")
            if up_img is not None:
                st.image(up_img, caption=f"Этикетка ({selected_zcm_clean})", use_container_width=True)

        use_builder = st.checkbox("🧪 Собрать / редактировать по сырьевым компонентам (%)", value=False, key=f"{prefix}_use_bld") if has_access("zcm_block_raw_sources") else False
        built_comp = render_raw_recipe_builder(prefix) if use_builder else None

        prot_list = list(ZCM_PROTEIN_SOURCES.keys())
        fat_list = list(ZCM_FAT_SOURCES.keys())
        if not use_builder and "raw_recipe_key" not in p_def and (has_access("zcm_block_raw_sources") or is_manual):
            prot_src = st.selectbox("Сырьевая основа белка", prot_list, index=prot_list.index(p_def["prot_src"]), key=f"{prefix}_ps")
            hint_green(ZCM_PROTEIN_SOURCES[prot_src]["risk_note"])
            fat_src = st.selectbox("Сырьевая основа жира", fat_list, index=fat_list.index(p_def["fat_src"]), key=f"{prefix}_fs")
        else:
            prot_src, fat_src = p_def["prot_src"], p_def["fat_src"]

        src_vals = built_comp if built_comp else p_def
        sig_key = f"{prefix}_sig"
        cur_sig = f"{p_sel}|{use_builder}|{src_vals['cp_pct']}|{src_vals['fat_pct']}|{src_vals['lactose_pct']}"
        if st.session_state.get(sig_key) != cur_sig:
            st.session_state[sig_key] = cur_sig
            for fld, d_val in [("cp", src_vals["cp_pct"]), ("fat", src_vals["fat_pct"]), ("prc", p_def["price"]), ("lac", src_vals["lactose_pct"]), ("ash", src_vals["ash_pct"]), ("dm", src_vals["dm_pct"]), ("fib", p_def.get("fiber_pct", 0.5))]:
                st.session_state[f"{prefix}_{fld}"] = float(d_val)

        c1, c2, c3 = st.columns(3)
        cp_pct = c1.number_input("Сырой протеин (%)", 10.0, 40.0, float(src_vals["cp_pct"]), 0.5, key=f"{prefix}_cp")
        fat_pct = c2.number_input("Сырой жир (%)", 5.0, 35.0, float(src_vals["fat_pct"]), 0.5, key=f"{prefix}_fat")
        price_kg = c3.number_input("Цена ЗЦМ (BYN/кг)", 0.5, 30.0, float(p_def["price"]), 0.1, key=f"{prefix}_prc") if has_access("zcm_tab_economy") else float(p_def["price"])

        c4, c5, c6, c7 = st.columns(4)
        lact_pct = c4.number_input("Лактоза (%)", 15.0, 75.0, float(src_vals["lactose_pct"]), 0.5, key=f"{prefix}_lac")
        ash_pct = c5.number_input("Сырая зола (%)", 2.0, 20.0, float(src_vals["ash_pct"]), 0.2, key=f"{prefix}_ash")
        fiber_pct = c6.number_input("Сырая клетчатка (%)", 0.0, 12.0, float(p_def.get("fiber_pct", 0.5)), 0.1, key=f"{prefix}_fib")
        dm_pct = c7.number_input("Сухое вещество (%)", 88.0, 99.5, float(src_vals["dm_pct"]), 0.5, key=f"{prefix}_dm")

        # Сохранение нового ЗЦМ: поле пустое, с курсивной подсказкой "введите название нового ЗЦМ"
        st.markdown("<div style='font-style:italic; color:#475569; font-size:0.84rem; margin-top:4px;'>Введите название нового ЗЦМ для сохранения в базу:</div>", unsafe_allow_html=True)
        cs_name, cs_btn = st.columns([2, 1])
        save_zcm_title = cs_name.text_input("Название нового ЗЦМ", value="", placeholder="введите название нового ЗЦМ", label_visibility="collapsed", key=f"{prefix}_save_title")
        if cs_btn.button("💾 Сохранить ЗЦМ в базу", key=f"{prefix}_save_zcm_btn", use_container_width=True):
            if save_zcm_title.strip():
                p_meta = ZCM_PROTEIN_SOURCES[prot_src]
                rec_payload = {
                    "cp_pct": cp_pct, "fat_pct": fat_pct, "lactose_pct": lact_pct,
                    "ash_pct": ash_pct, "fiber_pct": fiber_pct, "dm_pct": dm_pct, "price": price_kg,
                    "prot_src": prot_src, "fat_src": fat_src,
                    "dig_1_14": built_comp["dig_1_14"] if built_comp else p_meta["dig_1_14"],
                    "dig_15_30": built_comp["dig_15_30"] if built_comp else p_meta["dig_15_30"],
                    "dig_31_plus": built_comp["dig_31_plus"] if built_comp else p_meta["dig_31_plus"],
                    "osm_factor": built_comp["osm_factor"] if built_comp else p_meta["osm_factor"],
                    "protein_breakdown_str": built_comp["protein_breakdown_str"] if built_comp else prot_src,
                    "fat_breakdown_str": built_comp["fat_breakdown_str"] if built_comp else fat_src,
                    "summary_notes": built_comp["summary_notes"] if built_comp else ZCM_PROTEIN_SOURCES[prot_src]["risk_note"],
                    "components": built_comp.get("components", []) if built_comp else [],
                }
                save_zcm_recipe(save_zcm_title.strip(), rec_payload)
                st.session_state["last_save_msg"] = f"✅ Рецептура ЗЦМ «{save_zcm_title.strip()}» успешно сохранена в базу!"
                st.rerun()

        active_display_name = save_zcm_title.strip() if save_zcm_title.strip() else (f"Мой ЗЦМ №{prefix[-1]}" if is_manual else selected_zcm_clean)
        out_cfg = {
            "name": active_display_name,
            "prot_src": prot_src, "fat_src": fat_src,
            "protein_breakdown_str": built_comp["protein_breakdown_str"] if built_comp else p_def.get("protein_breakdown_str", ""),
            "cp_pct": cp_pct, "fat_pct": fat_pct, "lactose_pct": lact_pct,
            "ash_pct": ash_pct, "fiber_pct": fiber_pct, "dm_pct": dm_pct, "price_byn_kg": price_kg,
        }
        for extra_k in ("custom_dig_1_14", "custom_dig_15_30", "custom_dig_31_plus", "custom_osm_factor"):
            if built_comp and extra_k.replace("custom_", "") in built_comp:
                out_cfg[extra_k] = built_comp[extra_k.replace("custom_", "")]
            elif extra_k in p_def:
                out_cfg[extra_k] = p_def[extra_k]
        return out_cfg

def render_starter_block(age_days: int) -> tuple[float, dict]:
    """Блок стартерного комбикорма с конструктором сырья, загрузкой фото, сохранением и удалением из базы."""
    saved_st = load_saved_starters()
    combined_st = dict(STARTER_PRESETS)
    for sk, sv in saved_st.items():
        clean_sk = sk.lstrip("⭐ ").strip()
        combined_st[f"⭐ {clean_sk}"] = {**sv, "raw_st_key": sk}

    st_name = st.selectbox("Вид комбикорма", list(combined_st.keys()))
    st_def = combined_st[st_name]
    if "raw_st_key" in st_def:
        if st_def.get("summary_notes"):
            st.markdown(f"<div style='font-size:0.8rem; background:#f8fafc; padding:6px; border-left:3px solid #2563eb; margin-bottom:6px;'>{st_def['summary_notes']}</div>", unsafe_allow_html=True)
        if st.button(f"🗑️ Удалить комбикорм «{st_name.lstrip('⭐ ')}»", key="del_st_rec"):
            if delete_starter_recipe(st_def["raw_st_key"]):
                st.session_state["last_save_msg"] = f"🗑️ Рецепт комбикорма «{st_name.lstrip('⭐ ')}» удалён."
                st.rerun()

    if has_access("zcm_func_upload_label"):
        st_img = st.file_uploader("Фото этикетки комбикорма", type=["jpg", "jpeg", "png"], key="st_img")
        if st_img is not None:
            st.image(st_img, caption="Этикетка комбикорма", use_container_width=True)

    use_st_bld = st.checkbox("🧪 Конструктор сырья комбикорма (%)", value=False, key="use_st_bld") if has_access("zcm_func_starter_builder") else False
    built_st = None
    if use_st_bld:
        st_ing_db = load_starter_ingredients()
        with st.expander(st.session_state.get("zcm_dom_salt", "") + "➕ Добавить сырьё комбикорма в базу"):
            ns_n = st.text_input("Название сырья", key="ns_ing_n")
            ns_cp = st.number_input("Белок %", 0.0, 90.0, 15.0, 0.5, key="ns_ing_cp")
            ns_fat = st.number_input("Жир %", 0.0, 50.0, 3.0, 0.5, key="ns_ing_fat")
            ns_fib = st.number_input("Клетчатка %", 0.0, 45.0, 6.0, 0.5, key="ns_ing_fib")
            ns_me = st.number_input("ОЭ (МДж/кг)", 4.0, 16.0, 12.0, 0.1, key="ns_ing_me")
            if st.button("Сохранить сырьё стартера", key="ns_ing_btn") and ns_n.strip():
                save_starter_ingredient(ns_n.strip(), {"cp": ns_cp, "fat": ns_fat, "fiber": ns_fib, "starch": 25.0, "me": ns_me, "dig_1_14": 0.65, "dig_15_30": 0.80, "dig_31_plus": 0.90, "note": "Пользовательское сырьё комбикорма."})
                st.session_state["last_save_msg"] = f"✅ Сырьё комбикорма «{ns_n.strip()}» сохранено!"
                st.rerun()

        cust_st_ings = [k for k in st_ing_db if k not in DEFAULT_STARTER_INGREDIENTS]
        if cust_st_ings:
            del_si = st.selectbox("Удалить сырьё стартера", cust_st_ings, key="del_si_sel")
            if st.button("🗑️ Удалить сырьё", key="del_si_btn") and delete_starter_ingredient(del_si):
                st.rerun()

        sel_si = st.multiselect("Компоненты комбикорма:", list(st_ing_db.keys()), default=list(st_ing_db.keys())[:3], key="ms_st_ings")
        st_comps = []
        for idx_s, sn in enumerate(sel_si):
            sh = st.number_input(f"Доля %: {sn}", 0.0, 100.0, [45.0, 30.0, 25.0][idx_s] if idx_s < 3 else 10.0, 1.0, key=f"st_sh_{sn}")
            if sh > 0:
                st_comps.append({"name": sn, "share_pct": sh})
        built_st = compute_starter_composition(st_comps, st_ing_db)
        if built_st:
            st.markdown(f"<div style='font-size:0.8rem; background:#f8fafc; padding:6px; border-radius:5px;'>{built_st['summary_notes']}</div>", unsafe_allow_html=True)

    src_st = built_st if built_st else st_def
    starter_kg_day = st.number_input("Поедаемость стартера (кг/сут)", 0.0, 3.5, float(st.session_state.get("zcm_st_kg", 0.20 if age_days > 10 else 0.0)), 0.05, key="zcm_st_kg")
    rec_st = "0.05–0.15 кг" if age_days <= 14 else ("0.25–0.70 кг/сут" if age_days <= 35 else "1.0–2.5 кг/сут")
    hint_green(f"Норма поедаемости в {age_days} дн.: <b>{rec_st}</b> <i>(NASEM, 2021)</i>")
    st_cp = st.number_input("Протеин стартера (%)", 12.0, 30.0, float(src_st["cp_pct"]), 0.5)
    st_me = st.number_input("ОЭ стартера (МДж/кг)", 8.0, 15.0, float(src_st["me_mj_kg"]), 0.1)

    new_st_title = st.text_input("Название нового стартера для базы", value="", placeholder="введите название комбикорма", key="save_st_name")
    if st.button("💾 Сохранить комбикорм в базу", key="save_st_btn") and new_st_title.strip():
        payload_st = {"cp_pct": st_cp, "me_mj_kg": st_me, "dig_age_shift": st_def.get("dig_age_shift", 3)}
        if built_st:
            payload_st.update(built_st)
        save_starter_recipe(new_st_title.strip(), payload_st)
        st.session_state["last_save_msg"] = f"✅ Комбикорм «{new_st_title.strip()}» сохранён в базу!"
        st.rerun()

    out_st = {"cp_pct": st_cp, "me_mj_kg": st_me, "dig_age_shift": st_def.get("dig_age_shift", 3)}
    for dk in ("dig_1_14", "dig_15_30", "dig_31_plus"):
        if src_st and dk in src_st:
            out_st[dk] = src_st[dk]
    return starter_kg_day, out_st


def render_electrolyte_block() -> tuple[dict, float]:
    """Блок электролитов: ввод в граммах на 100 г, расчёт осмоляльности раствора на заданный объём воды и сравнение с нормой."""
    saved_el = load_saved_electrolytes()
    combined_el = dict(ELECTROLYTE_PRESETS)
    for ek, ev in saved_el.items():
        clean_ek = ek.lstrip("⭐ ").strip()
        combined_el[f"⭐ {clean_ek}"] = {**ev, "raw_el_key": ek}

    el_name = st.selectbox("Электролит / регидратант", list(combined_el.keys()))
    el_def = dict(combined_el[el_name])
    if "raw_el_key" in el_def:
        if st.button(f"🗑️ Удалить электролит «{el_name.lstrip('⭐ ')}»", key="del_el_btn"):
            if delete_electrolyte_recipe(el_def["raw_el_key"]):
                st.session_state["last_save_msg"] = f"🗑️ Электролит «{el_name.lstrip('⭐ ')}» удалён."
                st.rerun()

    if has_access("zcm_func_upload_label"):
        el_img = st.file_uploader("Фото / скан этикетки электролита", type=["jpg", "jpeg", "png"], key="el_img")
        if el_img is not None:
            st.image(el_img, caption="Этикетка электролита", use_container_width=True)

    way_mode = st.radio(
        "Способ применения электролита:",
        ["В отдельной тёплой воде через 2 ч после молока (рекомендуется)", "Растворить непосредственно в молоке / ЗЦМ (режим аудита ошибок фермы)"],
        key="el_way_mode",
    )
    st.caption(
        "ℹ️ *Справка: второй режим оставлен специально для аудита типовой ошибки на фермах (добавления порошка прямо в ведро с молоком/ЗЦМ) — "
        "чтобы наглядно показать рост осмоляльности (> 450 мОсм/кг) и риск срыва створаживания казеина в сычуге. "
        "В молоке допустимы только специальные бессодовые электролиты (без NaHCO₃) и лишь при разведении смеси водой (< 280 мОсм/кг).*"
    )
    in_water_mode = (way_mode.startswith("В отдельной"))
    el_def["in_water_mode"] = in_water_mode

    if in_water_mode:
        EL_METHODS = {
            "Сосковая поилка (+38…+40 °C — норма до 28–35 дн.)": "nipple",
            "Открытое ведро (риск сброса соды в рубец)": "bucket",
        }
        el_m_lbl = st.selectbox("Способ выпойки водного электролита", list(EL_METHODS.keys()), key="zcm_el_method")
        el_def["elec_method"] = EL_METHODS[el_m_lbl]
        water_v = st.number_input("Объём тёплой воды для растворения (л/сут)", 0.5, 4.0, float(el_def.get("water_vol_L", 1.5)), 0.25)
        el_def["water_vol_L"] = water_v
        elec_g_L = st.number_input("Доза сухого порошка электролита на 1 л воды (г/л)", 0.0, 50.0, float(el_def["dose_g_L"]), 1.0)
        tot_el_g = round(water_v * elec_g_L, 1)
        eq = elec_grams_to_mmol_100g(el_def)
        sol_osm = round((elec_g_L / 100.0) * eq["total_mosm_100g"], 1) if elec_g_L > 0 else 0.0
        sol_sid = round((elec_g_L / 100.0) * (eq["na_mmol"] + eq["k_mmol"] - eq["cl_mmol"]), 1) if elec_g_L > 0 else 0.0
        if elec_g_L > 0:
            osm_st_txt = "✅ НОРМА (300–400 мОсм/кг)" if 290.0 <= sol_osm <= 410.0 else ("⚠️ НИЖЕ НОРМЫ (< 290 мОсм/кг — гипотонический)" if sol_osm < 290.0 else "🔴 ВЫШЕ НОРМЫ (> 410 мОсм/кг — гипертонический)")
            sid_st_txt = "✅ оптимум 60–80 мЭкв/л" if 55.0 <= sol_sid <= 85.0 else ("⚠️ низкий SID < 55 (слабо устраняет ацидоз)" if sol_sid < 55.0 else "⚠️ высокий SID > 85")
            hint_green(
                f"Навеска на {water_v:.2f} л воды: <b>{tot_el_g} г сухого порошка электролита</b>. Осмоляльность: "
                f"<b>{sol_osm} мОсм/кг H₂O</b> ({osm_st_txt}) | <b>SID: {sol_sid} мЭкв/л</b> ({sid_st_txt}) <i>(Constable, 2009)</i>."
            )
            if el_def["elec_method"] == "bucket" and float(el_def.get("nahco3_g_100g", 0.0)) > 0.5:
                st.warning("⚠️ Содовый электролит (NaHCO₃) при выпойке из открытого ведра до 35 дн. попадает в рубец, защелачивает его (pH > 7.2) и подавляет микрофлору рубца. Поите из соски или используйте ацетатный электролит!")
    else:
        elec_g_L = st.number_input("Добавка порошка в молоко / ЗЦМ (г/л)", 0.0, 50.0, float(el_def["dose_g_L"]), 1.0)
        if elec_g_L > 0:
            if float(el_def.get("nahco3_g_100g", 0.0)) > 0.5:
                st.warning("⚠️ Внимание: бикарбонат натрия (NaHCO₃) в молоке нейтрализует кислоту сычуга (pH > 5.5) и срывает створаживание казеина. Переведите электролит в отдельную воду через 2 ч после молока!")
            else:
                hint_green("Выбран бессодовый электролит (без NaHCO₃): не нарушает кислотность сычуга, контролируйте итоговую осмоляльность смеси (≤ 450 мОсм/кг).")

    if el_name != "Не добавлять электролит":
        with st.expander(st.session_state.get("zcm_dom_salt", "") + "🧪 Состав электролита (в граммах на 100 г порошка) и сохранение", expanded=("Пользовательский" in el_name)):
            el_def["nacl_g_100g"] = st.number_input("Хлорид натрия NaCl (г / 100 г)", 0.0, 40.0, float(el_def.get("nacl_g_100g", 8.5)), 0.5)
            el_def["kcl_g_100g"] = st.number_input("Хлорид калия KCl (г / 100 г)", 0.0, 20.0, float(el_def.get("kcl_g_100g", 3.0)), 0.5)
            el_def["nahco3_g_100g"] = st.number_input("Бикарбонат натрия NaHCO₃ (г / 100 г)", 0.0, 30.0, float(el_def.get("nahco3_g_100g", 6.0)), 0.5)
            el_def["glucose_g_100g"] = st.number_input("Глюкоза / декстроза (г / 100 г)", 0.0, 85.0, float(el_def.get("glucose_g_100g", 66.0)), 1.0)
            el_def["glycine_g_100g"] = st.number_input("Глицин (г / 100 г)", 0.0, 30.0, float(el_def.get("glycine_g_100g", 8.5)), 0.5)
            el_def["price_byn_kg"] = st.number_input("Цена электролита (BYN/кг)", 0.0, 150.0, float(el_def.get("price_byn_kg", 20.0)), 1.0)
            el_def["dose_g_L"] = elec_g_L

            eq = elec_grams_to_mmol_100g(el_def)
            opt_dose_g_L = round((340.0 / max(1.0, eq["total_mosm_100g"])) * 100.0, 1)
            hint_green(
                f"Эквиваленты (на 100 г): <b>Na⁺ {eq['na_mmol']} ммоль</b>, <b>K⁺ {eq['k_mmol']} ммоль</b>, "
                f"<b>Cl⁻ {eq['cl_mmol']} ммоль</b>, <b>HCO₃⁻ {eq['hco3_mmol']} ммоль</b>. "
                f"Оптимальная навеска данного рецепта для 340 мОсм/кг: <b>{opt_dose_g_L} г/л воды</b>."
            )

            new_el_name = st.text_input("Название нового электролита", value="", placeholder="введите название электролита", key="save_el_name")
            if st.button("💾 Сохранить электролит в базу", key="save_el_btn") and new_el_name.strip():
                save_electrolyte_recipe(new_el_name.strip(), el_def)
                st.session_state["last_save_msg"] = f"✅ Электролит «{new_el_name.strip()}» сохранён в базу!"
                st.rerun()

    return el_def, elec_g_L

def page_zcm():
    st.markdown("<div class='top-sticky-module-title'>🥛 Биоэксперт: ЗЦМ и кормление телят</div>", unsafe_allow_html=True)
    if "zcm_dom_salt" not in st.session_state:
        import uuid
        st.session_state["zcm_dom_salt"] = "\u200b" * (1 + (uuid.uuid4().int % 7))
    _salt = st.session_state["zcm_dom_salt"]
    _main_blk = [0]
    def next_main(lbl: str) -> str:
        _main_blk[0] += 1
        return f"{_salt}Блок {_main_blk[0]}. {lbl}"
    _sb_step = [0]
    def next_sb(title: str) -> str:
        _sb_step[0] += 1
        return f"{_sb_step[0]}. {title}"

    _ZCM_PERSIST_KEYS = [
        "zcm_age", "_last_zcm_age", "zcm_bw_val", "zcm_hstate_arch", "zcm_temp", "zcm_adg",
        "zcm_bio_lvl", "zcm_mgrade", "zcm_fday", "zcm_vmeal", "zcm_st_kg", "zcm_col_brix",
        "zcm_col_vol", "z1_pr", "z1_cp", "z1_fat", "z1_prc", "z1_lac", "z1_ash", "z1_fib", "z1_dm",
        "opt1_g", "opt2_g", "reason1", "reason2", "zcm_opt_done", "zcm_active_sc_title", "zcm_active_sc_desc",
    ]
    if "_pending_zcm_path_a" in st.session_state:
        _pend_pa = st.session_state.pop("_pending_zcm_path_a")
        st.session_state.update(_pend_pa)
        st.session_state["zcm_persist_state"] = {k: st.session_state[k] for k in _ZCM_PERSIST_KEYS if k in st.session_state}

    if "zcm_persist_state" in st.session_state:
        for _pk, _pv in st.session_state["zcm_persist_state"].items():
            if _pk not in st.session_state:
                st.session_state[_pk] = _pv

    def _apply_zcm_scenario(sc_title: str, sc_desc: str, params: dict) -> None:
        if "zcm_hstate" in params:
            params["zcm_hstate_arch"] = params.pop("zcm_hstate")
        st.session_state.update(params)
        st.session_state["_last_zcm_age"] = params["zcm_age"]
        st.session_state["zcm_active_sc_title"] = sc_title
        st.session_state["zcm_active_sc_desc"] = sc_desc
        st.session_state.pop("zcm_before_opt_snapshot", None)
        if "zcm_opt_done" not in params:
            st.session_state.pop("zcm_opt_done", None)
        st.session_state.pop("reason2", None)
        st.session_state["zcm_persist_state"] = {k: st.session_state[k] for k in _ZCM_PERSIST_KEYS if k in st.session_state}
        st.rerun()

    _h_keys = [k for k in CALF_HEALTH_STATES.keys() if str(k).strip()]
    _h_norm = next(iter(_h_keys))
    _h_diar = next((k for k in _h_keys if "диарея" in k.lower()), _h_keys[-1])
    _h_adapt = next((k for k in _h_keys if "адаптац" in k.lower() or "реконвал" in k.lower()), _h_keys[min(1, len(_h_keys) - 1)])
    _m_keys = list(MILK_GRADES.keys())
    _m_norm = next(iter(_m_keys))
    _m_low = next((k for k in _m_keys if "Несортовое" in k), _m_keys[-2])
    if not isinstance(st.session_state.get("zcm_hstate"), str) or st.session_state.get("zcm_hstate") not in _h_keys:
        st.session_state["zcm_hstate"] = _h_norm
    if not isinstance(st.session_state.get("zcm_mgrade"), str) or st.session_state.get("zcm_mgrade") not in _m_keys:
        st.session_state["zcm_mgrade"] = _m_norm

    with st.sidebar:
        if has_access("zcm_block_quick_scenarios"):
            _m_mast = next((k for k in _m_keys if "мастит" in k.lower()), _m_low)
            with st.expander(st.session_state.get("zcm_dom_salt", "") + "⚡ Быстрые сценарии в 1 клик", expanded=False):
                sc1, sc2 = st.columns(2)
                if sc1.button("🟢 Старт 7 дн.", use_container_width=True, key="pr_sc_7"):
                    _apply_zcm_scenario(
                        "🟢 Старт 7 дн. (2 × 2.5 л)",
                        "7 дн., ЖМ* 45.0 кг, +14 °C, 2-кратная выпойка по 2.5 л (5.0 л/сут), престартер 0.05 кг/сут.",
                        {"zcm_age": 7, "zcm_bw_val": 45.0, "zcm_temp": 14, "zcm_adg": 700, "zcm_fday": 2, "zcm_vmeal": 2.5, "zcm_st_kg": 0.05, "zcm_hstate": _h_norm, "zcm_mgrade": _m_norm, "zcm_col_brix": 24.5, "zcm_col_vol": 3.5},
                    )
                if sc2.button("🟢 Рост 28 дн.", use_container_width=True, key="pr_sc_28"):
                    _apply_zcm_scenario(
                        "🟢 Интенсивный рост (28 дн.)",
                        "28 дн., ЖМ* 58.0 кг, +12 °C, 3-кратная выпойка по 2.5 л (7.5 л/сут), стартер 0.45 кг/сут, цель 900 г/сут.",
                        {"zcm_age": 28, "zcm_bw_val": 58.0, "zcm_temp": 12, "zcm_adg": 900, "zcm_fday": 3, "zcm_vmeal": 2.5, "zcm_st_kg": 0.45, "zcm_hstate": _h_norm, "zcm_mgrade": _m_norm, "zcm_col_brix": 24.0, "zcm_col_vol": 3.5},
                    )
                sc3, sc4 = st.columns(2)
                if sc3.button("🟢 Отъём 50 дн.", use_container_width=True, key="pr_sc_wean"):
                    _apply_zcm_scenario(
                        "🟢 Подготовка к отъёму (50 дн.)",
                        "50 дн., ЖМ* 73.0 кг, +10 °C, 2-кратная выпойка по 2.25 л, стартер 1.35 кг/сут — проверка готовности рубца.",
                        {"zcm_age": 50, "zcm_bw_val": 73.0, "zcm_temp": 10, "zcm_adg": 900, "zcm_fday": 2, "zcm_vmeal": 2.25, "zcm_st_kg": 1.35, "zcm_hstate": _h_norm, "zcm_mgrade": _m_norm, "zcm_col_brix": 24.0, "zcm_col_vol": 3.5},
                    )
                if sc4.button("🟡 Мороз −10°C", use_container_width=True, key="pr_sc_cold"):
                    _apply_zcm_scenario(
                        "🟡 Холодовой стресс (−10 °C)",
                        "15 дн., ЖМ* 49.5 кг, −10 °C в телятнике (ниже НКТ* +15 °C), 3 × 2.5 л, стартер 0.25 кг/сут.",
                        {"zcm_age": 15, "zcm_bw_val": 49.5, "zcm_temp": -10, "zcm_adg": 750, "zcm_fday": 3, "zcm_vmeal": 2.5, "zcm_st_kg": 0.25, "zcm_hstate": _h_norm, "zcm_mgrade": _m_norm, "zcm_col_brix": 24.0, "zcm_col_vol": 3.5},
                    )
                sc5, sc6 = st.columns(2)
                if sc5.button("🟡 Жара +28°C", use_container_width=True, key="pr_sc_heat"):
                    _apply_zcm_scenario(
                        "🟡 Летний тепловой стресс (+28 °C)",
                        "22 дн., ЖМ* 54.0 кг, +28 °C в телятнике, 3 × 2.5 л, стартер 0.35 кг/сут — потеря влаги и потребность в воде.",
                        {"zcm_age": 22, "zcm_bw_val": 54.0, "zcm_temp": 28, "zcm_adg": 800, "zcm_fday": 3, "zcm_vmeal": 2.5, "zcm_st_kg": 0.35, "zcm_hstate": _h_norm, "zcm_mgrade": _m_norm, "zcm_col_brix": 24.0, "zcm_col_vol": 3.5},
                    )
                if sc6.button("🟡 Иммун. яма", use_container_width=True, key="pr_sc_imm"):
                    _apply_zcm_scenario(
                        "🟡 Иммунная яма (21 дн., слаб. молозиво)",
                        "21 дн. (фаза распада IgG*), молозиво 19.5% Brix / 2.5 л, 3 × 2.5 л, стартер 0.35 кг/сут — защита от БРК*.",
                        {"zcm_age": 21, "zcm_bw_val": 53.0, "zcm_temp": 10, "zcm_adg": 750, "zcm_fday": 3, "zcm_vmeal": 2.5, "zcm_st_kg": 0.35, "zcm_hstate": _h_adapt, "zcm_mgrade": _m_norm, "zcm_col_brix": 19.5, "zcm_col_vol": 2.5},
                    )
                sc7, sc8 = st.columns(2)
                if sc7.button("🔴 Недокорм 2×2л", use_container_width=True, key="pr_sc_under"):
                    _apply_zcm_scenario(
                        "🔴 Недокорм (2-кратная выпойка по 2.0 л)",
                        "14 дн., ЖМ* 49.0 кг, 2 × 2.0 л (4.0 л/сут), острый дефицит ОЭ* и протеина, падение привесов (< 350 г/сут).",
                        {"zcm_age": 14, "zcm_bw_val": 49.0, "zcm_temp": 12, "zcm_adg": 800, "zcm_fday": 2, "zcm_vmeal": 2.0, "zcm_st_kg": 0.10, "zcm_hstate": _h_norm, "zcm_mgrade": _m_norm, "zcm_col_brix": 24.0, "zcm_col_vol": 3.5, "opt1_g": 0, "zcm_opt_done": True},
                    )
                if sc8.button("🔴 Перепой 2×4.5л", use_container_width=True, key="pr_sc_over"):
                    _apply_zcm_scenario(
                        "🔴 Аудит ошибки: перепой 2 × 4.5 л",
                        "18 дн., ЖМ* 51.0 кг, 2 выпойки по 4.5 л (превышение лимита сычуга 8.5% ЖМ*) → заброс молока в рубец.",
                        {"zcm_age": 18, "zcm_bw_val": 51.0, "zcm_temp": 12, "zcm_adg": 800, "zcm_fday": 2, "zcm_vmeal": 4.5, "zcm_st_kg": 0.15, "zcm_hstate": _h_norm, "zcm_mgrade": _m_low, "zcm_col_brix": 24.0, "zcm_col_vol": 3.5},
                    )
                sc9, sc10 = st.columns(2)
                if sc9.button("🔴 Диарея 12 дн.", use_container_width=True, key="pr_sc_diar"):
                    _apply_zcm_scenario(
                        "🔴 Острая диарея (12 дн.)",
                        "12 дн., ЖМ* 46.5 кг, щадящая выпойка 3 × 1.75 л, стартер 0.0 кг/сут, режим «Диарея».",
                        {"zcm_age": 12, "zcm_bw_val": 46.5, "zcm_temp": 12, "zcm_adg": 550, "zcm_fday": 3, "zcm_vmeal": 1.75, "zcm_st_kg": 0.0, "zcm_hstate": _h_diar, "zcm_mgrade": _m_norm, "zcm_col_brix": 21.0, "zcm_col_vol": 3.0},
                    )
                if sc10.button("🔴 Мастит. молоко", use_container_width=True, key="pr_sc_mast"):
                    _apply_zcm_scenario(
                        "🔴 Выпойка маститным молоком (16 дн.)",
                        "16 дн., ЖМ* 50.0 кг, выпойка молоком маститных коров (3 × 2.5 л) — высокий риск энтеротоксикоза и остатков АДВ.",
                        {"zcm_age": 16, "zcm_bw_val": 50.0, "zcm_temp": 12, "zcm_adg": 750, "zcm_fday": 3, "zcm_vmeal": 2.5, "zcm_st_kg": 0.20, "zcm_hstate": _h_adapt, "zcm_mgrade": _m_mast, "zcm_col_brix": 23.0, "zcm_col_vol": 3.5},
                    )
                sc11, sc12 = st.columns(2)
                if sc11.button("🔴 Ранний отъём 35д", use_container_width=True, key="pr_sc_earl"):
                    _apply_zcm_scenario(
                        "🔴 Аудит ошибки: ранний отъём в 35 дн.",
                        "35 дн., ЖМ* 61.0 кг, резкое сокращение выпойки (2 × 1.5 л) при поедании стартера всего 0.40 кг/сут (< 1.5 кг).",
                        {"zcm_age": 35, "zcm_bw_val": 61.0, "zcm_temp": 12, "zcm_adg": 850, "zcm_fday": 2, "zcm_vmeal": 1.5, "zcm_st_kg": 0.40, "zcm_hstate": _h_norm, "zcm_mgrade": _m_norm, "zcm_col_brix": 24.0, "zcm_col_vol": 3.5},
                    )
                if sc12.button("🔴 Дефицит воды", use_container_width=True, key="pr_sc_wat"):
                    _apply_zcm_scenario(
                        "🔴 Дефицит воды и осмоляльность (> 480 мОсм/кг)",
                        "14 дн., ЖМ* 49.0 кг, густая смесь (3 × 2.5 л, 105 г/л ЗЦМ*) без свободной воды — риск гипертонической диареи и нужда в водном электролите.",
                        {"zcm_age": 14, "zcm_bw_val": 49.0, "zcm_temp": 15, "zcm_adg": 800, "zcm_fday": 3, "zcm_vmeal": 2.5, "zcm_st_kg": 0.20, "zcm_hstate": _h_adapt, "zcm_mgrade": _m_norm, "zcm_col_brix": 24.0, "zcm_col_vol": 3.5, "opt1_g": 105, "reason1": "⚠️ Установлена тестовая избыточная доза <b>105 г/л</b> (осмоляльность > 480 мОсм/кг) для демонстрации гипертонической диареи. Нажмите <b>«🚀 РАСЧЁТ ОПТИМАЛЬНОЙ НОРМЫ ЗЦМ»</b> или зелёную кнопку оптимизации в сайдбаре.", "zcm_opt_done": True},
                    )
                if st.button("🔄 Сбросить сценарий (эталон 14 дн.)", use_container_width=True, key="pr_sc_reset"):
                    st.session_state.update({"zcm_age": 14, "_last_zcm_age": 14, "zcm_bw_val": 49.2, "zcm_temp": 12, "zcm_adg": 800, "zcm_fday": 3, "zcm_vmeal": 2.5, "zcm_st_kg": 0.20, "zcm_hstate_arch": _h_norm, "zcm_mgrade": _m_norm, "zcm_col_brix": 24.0, "zcm_col_vol": 3.5})
                    for _k_clr in ("zcm_active_sc_title", "zcm_active_sc_desc", "zcm_opt_done", "zcm_before_opt_snapshot"):
                        st.session_state.pop(_k_clr, None)
                    if "zcm_persist_state" in st.session_state:
                        for _k_clr in ("zcm_active_sc_title", "zcm_active_sc_desc", "zcm_opt_done"):
                            st.session_state["zcm_persist_state"].pop(_k_clr, None)
                    st.rerun()

                if "zcm_active_sc_title" in st.session_state:
                    sc_t_clean = nbsp_units(st.session_state["zcm_active_sc_title"])
                    sc_d_clean = nbsp_units(st.session_state["zcm_active_sc_desc"])
                    st.markdown(
                        f"<div style='color:#1b7e34; font-style:italic; font-size:0.81rem; margin-top:6px; line-height:1.48;'>"
                        f"✔ Активен сценарий:<br/>"
                        f"<b>{sc_t_clean}</b><br/>"
                        f"{sc_d_clean}<br/>"
                        f"🟢 Физиологические этапы<br/>"
                        f"🟡🔴 Полевые риски и аудит ошибок<br/>"
                        f"Любые поля ниже можно менять вручную.</div>",
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        "<div style='color:#1b7e34; font-style:italic; font-size:0.81rem; margin-top:6px; line-height:1.45;'>"
                        "✔ 🟢 Физиологические этапы<br/>"
                        "🟡🔴 Полевые риски и аудит ошибок<br/>"
                        "Нажмите кнопку для автонастройки телёнка и подбора кормов из базы.</div>",
                        unsafe_allow_html=True,
                    )

        with st.expander(st.session_state.get("zcm_dom_salt", "") + next_sb("Телёнок и состояние"), expanded=False):
            is_group_age_range = False
            if has_access("zcm_func_age_range"):
                grp_mode = st.radio("Комплектование секции:", ["Один возраст (однородная группа)", "Сборная группа (диапазон возрастов ОТ — ДО)"], key="zcm_grp_mode")
                is_group_age_range = grp_mode.startswith("Сборная")

            if is_group_age_range:
                age_min_d, age_max_d = st.slider("Возрастной коридор в группе (дней: ОТ — ДО)", 1, 90, st.session_state.get("zcm_age_rng", (10, 24)), key="zcm_age_rng")
                age_days = int(age_min_d)  # Пороги безопасности ЖКТ/сычуга считаются строго по младшим в секции
                age_spread = int(age_max_d - age_min_d)
                bw_young = round(lin2020_ref_bw(age_min_d), 1)
                bw_old = round(lin2020_ref_bw(age_max_d), 1)
                ref_bw = round((bw_young + bw_old) / 2.0, 1)
                if st.session_state.get("_last_zcm_age") != (age_min_d, age_max_d):
                    st.session_state["_last_zcm_age"] = (age_min_d, age_max_d)
                    st.session_state["zcm_bw_val"] = bw_young
                bw_kg = st.number_input("Живая масса младших в группе (кг)", 25.0, 180.0, float(st.session_state.get("zcm_bw_val", bw_young)), 0.5, key="zcm_bw_val")
                if age_spread > 14:
                    hint_green(f"⚠️ Разбежка в группе <b>{age_spread} дн. (> 14 дн.)</b>: младшие ({age_min_d} дн., {bw_young} кг) и старшие ({age_max_d} дн., {bw_old} кг) — высокий риск перезаражения и недокорма старших!")
                else:
                    hint_green(f"Группа <b>{age_min_d}–{age_max_d} дн.</b> (разбежка {age_spread} дн. ≤ 14 дн.): безопасность по младшим ({bw_young} кг), старшие ({bw_old} кг) добирают энергию стартером.")
            else:
                age_min_d = age_max_d = age_days = st.slider("Возраст телёнка (дней)", 1, 90, st.session_state.get("zcm_age", 14), key="zcm_age")
                age_spread = 0
                ref_bw = round(lin2020_ref_bw(age_days), 1)
                if st.session_state.get("_last_zcm_age") != age_days:
                    st.session_state["_last_zcm_age"] = age_days
                    st.session_state["zcm_bw_val"] = ref_bw
                bw_kg = st.number_input("Живая масса (кг)", 25.0, 180.0, float(st.session_state.get("zcm_bw_val", ref_bw)), 0.5, key="zcm_bw_val")
                hint_green(f"Эталон в {age_days} дн.: <b>{ref_bw} кг</b> <i>(Lin et al., 2020 — s006)</i>")

            health_state = st.selectbox("Физиологическое состояние телёнка", list(CALF_HEALTH_STATES.keys()), key="zcm_hstate_arch")
            h_meta = CALF_HEALTH_STATES[health_state]
            hint_green(f"Лимит осмоляльности: <b>≤ {h_meta['max_osm']:.0f} мОсм/кг</b>. {h_meta['note']}")

            temp_c = st.slider("Температура в телятнике (°C)", -15, 30, st.session_state.get("zcm_temp", 12), key="zcm_temp")
            lct_val = 15 if age_days < 21 else 5
            hint_green(f"НКТ для {age_days} дн.: <b>+{lct_val} °C</b> <i>(NASEM, 2021)</i>")

            target_adg = st.slider("Целевой с/с привес (г/сут)", 300, 1200, st.session_state.get("zcm_adg", 800), 50, key="zcm_adg")
            rec_adg_str = "650–800 г/сут" if age_days <= 30 else "850–1050 г/сут"
            hint_green(f"Рекомендуемый привес: <b>{rec_adg_str}</b> <i>(NASEM, 2021)</i>")

            bio_mult_val = 1.00
            if has_access("zcm_func_biosecurity"):
                BIO_LEVELS = {
                    "🟢 Изолированная площадка / «пусто — занято» (низкий фон)": (
                        1.00,
                        "Отдельная ферма выращивания или изолированные боксы с обязательной мойкой, дезинфекцией и санитарным разрывом ≥ 7 дней (давление среды ×1.00).",
                    ),
                    "🟡 Единая площадка МТФ с дойным стадом (умеренный фон)": (
                        1.25,
                        "Телятник расположен на территории основной МТФ с дойным стадом, стандартная санация секций, возможен перенос через инвентарь и персонал (давление среды ×1.25).",
                    ),
                    "🔴 Непрерывный поток / циркуляция инфекций на МТФ (высокий фон)": (
                        1.55,
                        "Размещение на одной площадке с родильным отделением без санитарного разрыва секций, стационарная циркуляция криптоспоридий, рота-/коронавируса и БРК* (давление среды ×1.55).",
                    ),
                }
                bio_label = st.selectbox("Инфекционный фон и биобезопасность площадки", list(BIO_LEVELS.keys()), key="zcm_bio_lvl")
                bio_mult_val, bio_desc_txt = BIO_LEVELS[bio_label]
                hint_green(f"{bio_desc_txt} <i>(Lago et al., 2006; McGuirk, 2008)</i>")

        milk_grade_name = "Сорт Экстра (СТБ 1598)"
        m_grade = MILK_GRADES[milk_grade_name]
        milk_fat, milk_prot, milk_lact = float(m_grade["fat_pct"]), float(m_grade["protein_pct"]), float(m_grade["lactose_pct"])
        milk_dm = round(milk_fat + milk_prot + milk_lact + m_grade["ash_pct"], 2)

        if has_access("zcm_block_milk_base"):
          with st.expander(st.session_state.get("zcm_dom_salt", "") + next_sb("Основа выпойки (Молоко)"), expanded=False):
            if has_access("zcm_func_milk_grade"):
                milk_grade_name = st.selectbox("Сорт / категория молока", _m_keys, key="zcm_mgrade")
                m_grade = MILK_GRADES[milk_grade_name]
                milk_fat, milk_prot, milk_lact = float(m_grade["fat_pct"]), float(m_grade["protein_pct"]), float(m_grade["lactose_pct"])
                milk_dm = round(milk_fat + milk_prot + milk_lact + m_grade["ash_pct"], 2)

            hint_green(
                f"Эталон <b>{milk_grade_name}</b>: Жир <b>{m_grade['fat_pct']:.2f}%</b>, "
                f"Белок <b>{m_grade['protein_pct']:.2f}%</b>, Базовое СВ <b>{round(m_grade['fat_pct'] + m_grade['protein_pct'] + m_grade['lactose_pct'] + m_grade['ash_pct'], 2)}%</b> "
                f"(Brix ≈ {m_grade['brix_est']}%) <i>(СТБ 1598-2006)</i>"
            )

            modes = []
            if has_access("zcm_func_refractometer"):
                modes.append("По рефрактометру (% Brix)")
            if has_access("zcm_func_milk_fat_prot"):
                modes.append("По жиру % и белку %")
            if modes:
                modes.append("Стандарт сорта")
                milk_mode = st.radio("Ввод качества молока:", modes)
                if milk_mode == "По рефрактометру (% Brix)":
                    brix_val = st.number_input("Показание рефрактометра (% Brix)", 5.0, 20.0, float(m_grade["brix_est"]), 0.1)
                    milk_dm = round(brix_val + 1.85, 2)
                    sc = milk_dm / (m_grade["fat_pct"] + m_grade["protein_pct"] + m_grade["lactose_pct"] + m_grade["ash_pct"])
                    milk_fat, milk_prot, milk_lact = round(m_grade["fat_pct"] * sc, 2), round(m_grade["protein_pct"] * sc, 2), round(m_grade["lactose_pct"] * sc, 2)
                    hint_green(f"СВ молока: <b>{milk_dm}%</b>. Цель смеси: <b>11.7–13.7% Brix (13.5–15.5% СВ)</b> <i>(McGuirk, 2015)</i>")
                elif milk_mode == "По жиру % и белку %":
                    milk_fat = st.number_input("Жир в молоке (%)", 1.5, 6.5, float(m_grade["fat_pct"]), 0.05)
                    milk_prot = st.number_input("Белок в молоке (%)", 2.0, 5.0, float(m_grade["protein_pct"]), 0.05)
                    milk_lact = float(m_grade["lactose_pct"])
                    milk_dm = round(milk_fat + milk_prot + milk_lact + m_grade["ash_pct"], 2)
                    hint_green(f"Расчётное СВ: <b>{milk_dm}%</b> (Brix ≈ <b>{round(max(5.0, milk_dm - 1.85), 2)}%</b>)")

        milk_cfg = {"dm_pct": milk_dm, "fat_pct": milk_fat, "protein_pct": milk_prot, "lactose_pct": milk_lact, "ash_pct": m_grade["ash_pct"]}

        with st.expander(st.session_state.get("zcm_dom_salt", "") + next_sb("Режим выпойки"), expanded=False):
            feedings_day = st.selectbox("Кратность выпойки (раз/сут)", [2, 3, 4], index=[2, 3, 4].index(st.session_state.get("zcm_fday", 3)), key="zcm_fday")
            vol_meal_L = st.number_input("Объём одной выпойки (л)", 1.0, 6.0, float(st.session_state.get("zcm_vmeal", 2.5)), 0.25, key="zcm_vmeal")
            FEED_METHODS = {
                "Сосковая поилка / сосковое ведро (оптимально)": "nipple",
                "Автопоилка / молочное такси с соской": "auto",
                "Открытое ведро без соски (риск сброса в рубец)": "bucket",
            }
            f_meth_lbl = st.selectbox("Способ выпойки молочной смеси (молоко + ЗЦМ)", list(FEED_METHODS.keys()), key="zcm_fmethod")
            f_meth_code = FEED_METHODS[f_meth_lbl]
            if f_meth_code == "bucket" and age_days <= 28:
                hint_green("⚠️ До 28–35 дн. выпойка смеси из открытого ведра у 25–45% телят не смыкает пищеводный жёлоб → сброс молока в рубец (Dirksen et al., 1985)!")
            mix_temp_in = st.slider("Температура смеси при раздаче (°C)", 32.0, 42.0, float(st.session_state.get("zcm_mtemp", 39.0)), 0.5, key="zcm_mtemp")
            if mix_temp_in < 37.0:
                hint_green(f"⚠️ Остывшая смесь (<b>+{mix_temp_in:.1f} °C < 37 °C</b>): спазм сосудов ЖКТ и неполное смыкание пищеводного жёлоба!")
            elif mix_temp_in > 41.0:
                hint_green(f"⚠️ Перегретая смесь (<b>+{mix_temp_in:.1f} °C > 41 °C</b>): риск ожога слизистой и денатурации белка!")
            else:
                hint_green(f"Оптимальная температура выпойки (<b>+{mix_temp_in:.1f} °C</b>, коридор 38–40 °C).")

            abom_g = round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Abomasum", bw_kg) * 1000)
            safe_meal = round(bw_kg * 0.085, 2)
            hint_green(f"Макс. безопасная выпойка: <b>≤ {safe_meal} л</b> (пустой сычуг = {abom_g} г) <i>(Lin et al., 2020 — s007)</i>")

        if has_access("zcm_block_starter"):
            with st.expander(st.session_state.get("zcm_dom_salt", "") + next_sb("Стартерный комбикорм"), expanded=False):
                starter_kg_day, starter_cfg = render_starter_block(age_days)
        else:
            starter_kg_day, starter_cfg = 0.0, {"cp_pct": 20.0, "me_mj_kg": 12.0, "dig_age_shift": 0}

        if has_access("zcm_block_electrolyte"):
            with st.expander(st.session_state.get("zcm_dom_salt", "") + next_sb("Электролиты и регидратация"), expanded=False):
                el_def, elec_g_L = render_electrolyte_block()
        else:
            el_def, elec_g_L = dict(ELECTROLYTE_PRESETS["Не добавлять электролит"]), 0.0

        if has_access("zcm_tab_economy"):
            with st.expander(st.session_state.get("zcm_dom_salt", "") + next_sb("Экономика и поголовье"), expanded=False):
                n_calves = st.number_input("Количество телят (гол.)", 1, 2000, 50, 5)
                period_days = st.number_input("Расчётный период (дней)", 1, 120, 30, 5)
                p_mkt = st.number_input("Цена товарного молока (BYN/л)", 0.20, 5.00, 1.35, 0.05)
                p_low = st.number_input("Оценка несортового (BYN/л)", 0.00, 3.00, 0.45, 0.05)
                p_st = st.number_input("Цена комбикорма (BYN/кг)", 0.20, 5.00, 1.45, 0.05)
                p_live = st.number_input("Цена 1 кг живой массы телёнка (BYN/кг)", 2.00, 25.00, 9.50, 0.50)
        else:
            n_calves, period_days, p_mkt, p_low, p_st, p_live = 1, 30, 1.35, 0.45, 1.45, 9.50

        col_bridge = st.session_state.get("colostrum_to_zcm_bridge")
        if col_bridge:
            col_brix = 20.0 if col_bridge.get("fpt_fail_cnt", 0) > 0 else 25.0
            col_vol = 3.0 if col_bridge.get("gold_hour_pct", 100) < 80 else 4.0
            st.sidebar.caption(f"🔗 Мост из модуля Выпойки ({col_bridge.get('farm_name')}): Золотой час {col_bridge.get('gold_hour_pct', 100):.0f}%, ср. белок сыворотки {col_bridge.get('avg_serum_tp', 0):.1f} г/дл.")
        elif has_access("zcm_block_colostrum"):
            col_lvl = st.sidebar.selectbox("Фон колострального иммунитета (0–3 дн.):", ["🟢 Высокий (≥24% Brix, 3.5–4 л)", "🟡 Средний (21–23% Brix, 3 л)", "🔴 Слабый / иммунная яма (<21% Brix)"], key="zcm_col_lvl_sel")
            col_brix, col_vol = (25.0, 4.0) if col_lvl.startswith("🟢") else ((22.0, 3.0) if col_lvl.startswith("🟡") else (19.5, 2.5))
        else:
            col_brix, col_vol = 24.0, 3.5

    _calf_pbpk_prof = db.get_pbpk_profile("pbpk_cattle_calves")
    _pbpk_phys_dict = {
        "blood_L": round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Blood", bw_kg), 2),
        "hematocrit_pct": float(_calf_pbpk_prof["systemic"]["Hematocrit_pct"]["mean"]),
        "abomasum_g": round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Abomasum", bw_kg) * 1000),
        "liver_g": round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Liver", bw_kg) * 1000),
        "kidneys_g": round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Kidneys", bw_kg) * 1000),
        "cardiac_output_lh": round(_calf_pbpk_prof["systemic"]["Cardiac_Output_L_h_kg"]["mean"] * bw_kg, 1),
    }
    econ_cfg = {
        "is_market_milk": m_grade["is_market"], "milk_risk": m_grade.get("risk", "low"),
        "feeding_method": f_meth_code, "mix_temp_c": float(mix_temp_in),
        "price_market_milk": p_mkt, "price_lowgrade_milk": p_low, "price_starter_kg": p_st, "price_live_kg": p_live,
        "n_calves": int(n_calves), "period_days": int(period_days), "colostrum_brix": float(col_brix),
        "colostrum_vol_L": float(col_vol), "biosecurity_mult": float(bio_mult_val),
    }

    # Априори открыт только ОДИН ЗЦМ; сравнение со вторым включается галочкой по желанию
    if "zcm_dom_salt" not in st.session_state:
        import uuid
        st.session_state["zcm_dom_salt"] = "\u200b" * (1 + (uuid.uuid4().int % 5))
    expand_all_zcm = st.checkbox("📂 Развернуть все блоки расчёта и аналитики", value=False, key="zcm_exp_all_top")
    can_compare_role = has_access("zcm_opt_zcm2_compare")
    has_compare = st.checkbox("⚖️ Включить сравнение со вторым вариантом ЗЦМ (ЗЦМ №1 против ЗЦМ №2)", value=False) if can_compare_role else False
    if has_compare:
        col_z1, col_z2 = st.columns(2)
        with col_z1:
            zcm1_cfg = render_zcm_editor_rbac("z1", next_main("Вариант ЗЦМ №1"), 0)
        with col_z2:
            zcm2_cfg = render_zcm_editor_rbac("z2", next_main("Вариант ЗЦМ №2 (сравнение)"), 1)
    else:
        zcm1_cfg = render_zcm_editor_rbac("z1", next_main("Параметры ЗЦМ"), 0)
        zcm2_cfg = None

    if "last_save_msg" in st.session_state:
        msg_ok = st.session_state.pop("last_save_msg")
        st.toast(msg_ok)
        st.markdown(f"<div class='rec-callout'><b>{msg_ok}</b></div>", unsafe_allow_html=True)

    # Сворачиваемый блок расчёта и подбора дозы ЗЦМ
    st.session_state.setdefault("opt1_g", 45)
    st.session_state.setdefault("opt2_g", 45)

    with st.expander(next_main("⚡ Автоподбор и регулировка нормы ввода ЗЦМ (г/л молока)"), expanded=expand_all_zcm):
        if has_access("zcm_func_auto_optimize"):
            calc_clicked = st.button("🚀 РАСЧЁТ ОПТИМАЛЬНОЙ НОРМЫ ЗЦМ", type="primary", use_container_width=True)
            if calc_clicked or "zcm_opt_done" not in st.session_state:
                o1, _, rsn1 = optimize_zcm_addition(age_days, bw_kg, temp_c, target_adg, milk_cfg, zcm1_cfg, starter_cfg, starter_kg_day, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg, health_state)
                st.session_state["opt1_g"], st.session_state["reason1"] = o1, rsn1
                st.session_state["zcm_opt_done"] = True
            if has_compare and zcm2_cfg and (calc_clicked or "reason2" not in st.session_state):
                o2, _, rsn2 = optimize_zcm_addition(age_days, bw_kg, temp_c, target_adg, milk_cfg, zcm2_cfg, starter_cfg, starter_kg_day, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg, health_state)
                st.session_state["opt2_g"], st.session_state["reason2"] = o2, rsn2

        if has_compare and zcm2_cfg:
            cs1, cs2 = st.columns(2)
            dose1_g = cs1.slider(f"Норма ввода {zcm1_cfg['name']} (г/л)", 0, 120, int(st.session_state.get("opt1_g", 45)), 5)
            dose2_g = cs2.slider(f"Норма ввода {zcm2_cfg['name']} (г/л)", 0, 120, int(st.session_state.get("opt2_g", 45)), 5)
            if has_access("zcm_func_auto_optimize"):
                cs1.markdown(f"<div class='rec-callout'>{st.session_state.get('reason1', '')}</div>", unsafe_allow_html=True)
                cs2.markdown(f"<div class='rec-callout'>{st.session_state.get('reason2', '')}</div>", unsafe_allow_html=True)
        else:
            dose1_g = st.slider(f"Норма ввода {zcm1_cfg['name']} (г/л)", 0, 120, int(st.session_state["opt1_g"]), 5)
            dose2_g = 0
            if has_access("zcm_func_auto_optimize"):
                st.markdown(f"<div class='rec-callout'>{st.session_state.get('reason1', '')}</div>", unsafe_allow_html=True)

    r1 = evaluate_zcm_ration(age_days, bw_kg, temp_c, target_adg, milk_cfg, zcm1_cfg, float(dose1_g), starter_cfg, starter_kg_day, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg, health_state, _pbpk_phys_dict)
    r2 = evaluate_zcm_ration(age_days, bw_kg, temp_c, target_adg, milk_cfg, zcm2_cfg, float(dose2_g), starter_cfg, starter_kg_day, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg, health_state) if (has_compare and zcm2_cfg) else None
    _gi_diar_max = max([v for k, v in r1["syndromes_map"].items() if k.startswith(("1.", "2.", "3.", "4.", "5.", "6."))] or [r1["diarrhea_risk_pct"]])
    
    shown_adg = r1.get("effective_adg_g", r1["pred_adg_g"])
    adg_ratio = shown_adg / max(1.0, float(target_adg))
    c_adg = "kpi-ok" if adg_ratio >= 0.97 else ("kpi-warn" if adg_ratio >= 0.85 else "kpi-bad")
    c_diar = "kpi-ok" if r1["diarrhea_risk_pct"] <= 15.0 else ("kpi-warn" if r1["diarrhea_risk_pct"] <= 30.0 else "kpi-bad")
    c_osm = "kpi-ok" if (13.5 <= r1["mix_dm_pct"] <= r1["max_safe_dm_pct"] and 280.0 <= r1["osmolality"] <= r1["max_safe_osm"]) else ("kpi-bad" if (r1["mix_dm_pct"] > r1["max_safe_dm_pct"] + 0.4 or r1["osmolality"] > r1["crit_osm"] or r1["osmolality"] < 280.0) else "kpi-warn")
    c_cost = "kpi-ok" if r1["cost_per_kg_gain"] <= r1["ctrl_cost_per_kg_gain"] else ("kpi-warn" if r1["cost_per_kg_gain"] <= r1["ctrl_cost_per_kg_gain"] * 1.12 else "kpi-bad")
    eff_byn = r1.get("net_combined_effect_byn", r1["total_combined_effect_byn"])
    c_eff = "kpi-ok" if eff_byn >= 0 else ("kpi-warn" if eff_byn >= -250 else "kpi-bad")
    adg_sub_note = f" (потенц. {fmt_num(r1['pred_adg_g'], 0)})" if r1.get("adg_loss_g_day", 0) > 15 else f" ({adg_ratio*100:.0f}%)"

    st.markdown(
        f"""
        <div class="kpi-grid-5">
            <div class="kpi-card {c_adg}">
                <div class="kpi-title">🎯 Прогноз с/с* привеса<br/>&nbsp;</div>
                <div class="kpi-val">{fmt_num(shown_adg, 0)} г/сут</div>
                <div class="kpi-sub">Цель: {fmt_num(target_adg, 0)} г/сут{adg_sub_note}</div>
            </div>
            <div class="kpi-card {c_diar}">
                <div class="kpi-title">🛡️ Риск диареи<br/>и энтерита</div>
                <div class="kpi-val">{fmt_num(r1['diarrhea_risk_pct'], 1)}%</div>
                <div class="kpi-sub">Сохранность: {fmt_num(r1['expected_herd_survival_pct'], 1)}%</div>
            </div>
            <div class="kpi-card {c_osm}">
                <div class="kpi-title">🧪 СВ* и осмоляльность<br/>смеси</div>
                <div class="kpi-val">{fmt_num(r1['mix_dm_pct'], 2)}% СВ*</div>
                <div class="kpi-sub">{fmt_num(r1['osmolality'], 1)} мОсм/кг (до {r1['max_safe_osm']:.0f})</div>
            </div>
            <div class="kpi-card {c_cost}">
                <div class="kpi-title">💰 Себестоимость<br/>1 кг привеса</div>
                <div class="kpi-val">{fmt_num(r1['cost_per_kg_gain'], 2)} BYN/кг</div>
                <div class="kpi-sub">Кормодень: {fmt_num(r1['total_cost_day'], 2)} BYN/гол</div>
            </div>
            <div class="kpi-card {c_eff}">
                <div class="kpi-title">📈 Эффект группы<br/>({fmt_num(n_calves, 0)} гол.)</div>
                <div class="kpi-val">{fmt_num(eff_byn, 0)} BYN</div>
                <div class="kpi-sub">За период {period_days} дн.</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if "zcm_active_sc_title" in st.session_state:
        _all_zcm_pool = {k: v for k, v in ZCM_BASE_PRESETS.items() if k != "Ручной ввод питательности ЗЦМ"}
        for _rk, _rv in load_saved_recipes().items():
            _all_zcm_pool[f"⭐ {_rk.lstrip('⭐ ').strip()}"] = {**_rv, "price_byn_kg": _rv.get("price", 6.4), "custom_dig_1_14": _rv["dig_1_14"], "custom_dig_15_30": _rv["dig_15_30"], "custom_dig_31_plus": _rv["dig_31_plus"], "custom_osm_factor": _rv["osm_factor"]}
        _best_z_name, _best_z_dose, _best_z_score, _best_z_eval = None, 0, -1e9, None
        for _zn, _zc in _all_zcm_pool.items():
            _z_in = {**_zc, "name": _zn, "price_byn_kg": _zc.get("price_byn_kg", _zc.get("price", 6.5))}
            _og, _, _ = optimize_zcm_addition(age_days, bw_kg, temp_c, target_adg, milk_cfg, _z_in, starter_cfg, starter_kg_day, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg, health_state)
            _ev = evaluate_zcm_ration(age_days, bw_kg, temp_c, target_adg, milk_cfg, _z_in, float(_og), starter_cfg, starter_kg_day, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg, health_state)
            _ev_eff_adg = _ev.get("effective_adg_g", _ev["pred_adg_g"])
            _sc_val = (_ev_eff_adg / max(1.0, target_adg)) * 100.0 - _ev["diarrhea_risk_pct"] * 2.2 - max(0.0, 90.0 - _ev["dig_cp_pct"]) * 2.5
            if _sc_val > _best_z_score:
                _best_z_score, _best_z_name, _best_z_dose, _best_z_eval = _sc_val, _zn, _og, _ev

        _all_st_pool = {**STARTER_PRESETS, **{f"⭐ {k.lstrip('⭐ ').strip()}": v for k, v in load_saved_starters().items()}}
        _best_st_name = max(_all_st_pool.keys(), key=lambda k: _all_st_pool[k]["cp_pct"] + _all_st_pool[k]["me_mj_kg"] - (_all_st_pool[k].get("dig_age_shift", 3) if age_days <= 21 else 0))
        _rec_st_dose = 0.0 if "диарея" in health_state.lower() else (0.10 if age_days <= 14 else (0.45 if age_days <= 30 else 1.45))

        _all_el_pool = {k: v for k, v in {**ELECTROLYTE_PRESETS, **load_saved_electrolytes()}.items() if k != "Не добавлять электролит"}
        _best_el_name = next(iter(_all_el_pool.keys()), "Изотонический электролит")
        _eq_b = elec_grams_to_mmol_100g(_all_el_pool[_best_el_name]) if _all_el_pool else {"total_mosm_100g": 1500.0}
        _best_el_g = round((340.0 / max(1.0, _eq_b["total_mosm_100g"])) * 100.0, 1)

        _has_valid_zcm = (_best_z_eval is not None and _best_z_eval["diarrhea_risk_pct"] <= 22.0 and _best_z_eval["dig_cp_pct"] >= 86.0)
        _zcm_rec_line = (
            f"<b>🥛 ЗЦМ* из базы:</b> «{_best_z_name}» — норма ввода <b>{_best_z_dose} г/л</b> (прогноз привеса {fmt_num(_best_z_eval['pred_adg_g'], 0)} г/сут, риск диареи {_best_z_eval['diarrhea_risk_pct']}%, СВ* {_best_z_eval['mix_dm_pct']}%)."
            if _has_valid_zcm else
            f"<b>⚠️ ЗЦМ* в базе не найден для безопасного покрытия:</b> текущий лучший «{_best_z_name}» даёт риск {_best_z_eval['diarrhea_risk_pct']}% / переваримость {_best_z_eval['dig_cp_pct']}%. "
            f"<b>Требуется ввести/закупить:</b> ЗЦМ* 100% молочный (СОМ* + WPC*), СП* 23–25%, жир 18–20% (кокосовое/молочное масло), клетчатка ≤ 0.5%, ввод 45–55 г/л."
        )
        _milk_rec_line = (
            "<b>🍶 Молоко-основа:</b> только Сорт Экстра / Высший (или пастеризованное при 60 °C 60 мин), кратность <b>"
            f"{3 if age_days <= 21 or 'диарея' in health_state.lower() else 2} раз/сут × {min(round(bw_kg * 0.08, 2), 2.5)} л</b>."
        )
        _st_rec_line = (
            f"<b>🌾 Стартер из базы:</b> «{_best_st_name}» ({_all_st_pool[_best_st_name]['cp_pct']}% СП*, {_all_st_pool[_best_st_name]['me_mj_kg']} МДж/кг) — <b>{_rec_st_dose:.2f} кг/сут</b>"
            + (" (на период острой диареи исключить до стабилизации стула)." if _rec_st_dose == 0 else " + постоянный доступ к чистой воде.")
        )
        _el_rec_line = (
            f"<b>💧 Электролит из базы:</b> «{_best_el_name}» — <b>{_best_el_g} г/л</b> в <b>1.5–2.0 л отдельной тёплой воды (+38 °C)</b> через 2 ч после молока"
            + (" (обязательно при диарее / стрессе)." if ("диарея" in health_state.lower() or temp_c < 0 or age_days <= 25) else " (профилактически при смене корма / жаре).")
        )
        st.markdown(
            f"""
            <div class="rec-callout" style="margin-bottom:12px;">
                <b>📋 Рекомендации по подбору кормов из базы под сценарий «{st.session_state['zcm_active_sc_title']}»:</b>
                <ul style="margin-top:6px; margin-bottom:0;">
                    <li>{_zcm_rec_line}</li>
                    <li>{_milk_rec_line}</li>
                    <li>{_st_rec_line}</li>
                    <li>{_el_rec_line}</li>
                </ul>
            </div>
            """,
            unsafe_allow_html=True,
        )

    def status_pct(pct: float, is_protein: bool = False, dig_cp: float = 95.0) -> str:
        if pct < 95.0:
            return "bad"
        if is_protein and dig_cp < 85.0 and pct > 112.0:
            return "bad"
        if is_protein and dig_cp < 85.0 and pct > 105.0:
            return "warn"
        if pct > 125.0:
            return "bad"
        if pct < 99.0 or pct > 115.0:
            return "warn"
        return "ok"

    def status_osm(osm: float, max_lim: float, crit_lim: float) -> str:
        if osm > crit_lim:
            return "bad"
        if osm > max_lim:
            return "warn"
        return "ok"

    def status_dm(dm: float, max_dm_lim: float) -> str:
        if dm > max_dm_lim or dm < 12.5:
            return "bad"
        if dm > (max_dm_lim - 0.3) or dm < 13.5:
            return "warn"
        return "ok"

    z_tabs = ["📊 Питательность и баланс"]
    if has_access("zcm_tab_economy"):
        z_tabs.append("💰 Экономика и структура затрат")
    if has_access("zcm_tab_growth_phys"):
        z_tabs.append("📈 Прогноз роста и физиология")
    if has_access("zcm_tab_summary_conclusion"):
        z_tabs.append("📋 Заключение и выводы")

    created_tabs = st.tabs(z_tabs)
    t_idx = 0

    with created_tabs[t_idx]:
        with st.expander(next_main("📊 Сводный баланс питания, графики и физиологическая безопасность смеси"), expanded=expand_all_zcm):
            st.caption(f"Физиологическая норма СВ для данного возраста/состояния: 13.5–{r1['max_safe_dm_pct']}% СВ (McGuirk, 2015; NASEM, 2021). 🟢 Норма; 🟡 Погранично; 🔴 Риск.")

            def _fmt_risk_badges_multiline(res_d: dict) -> str:
                import operator as _op_s
                s_sorted = sorted(res_d["syndromes_map"].items(), key=_op_s.itemgetter(1), reverse=True)
                elev = [(k.split(". ", 1)[-1], round(v, 1)) for k, v in s_sorted if v > 15.0]
                if not elev:
                    top_k, top_v = next(iter(s_sorted))
                    elev = [(top_k.split(". ", 1)[-1], round(top_v, 1))]
                lines_html = []
                for name, val in elev:
                    st_c = "ok" if val <= 15.0 else ("warn" if val <= 30.0 else "bad")
                    lines_html.append(f"<div style='margin:3px 0;'>{color_badge(f'{val:.1f}% — {name}', st_c)}</div>")
                return "".join(lines_html)

            rows_c = [
            {"Показатель": "Добавка сухого ЗЦМ (г/л молока)", zcm1_cfg["name"]: f"<b>{dose1_g} г/л</b>"},
            {"Показатель": f"Сухое вещество смеси (коридор 13.5–{r1['max_safe_dm_pct']}% СВ)", zcm1_cfg["name"]: color_badge(f"{r1['mix_dm_pct']}%", status_dm(r1["mix_dm_pct"], r1["max_safe_dm_pct"]))},
            {"Показатель": "Контроль рефрактометра смеси (% Brix)", zcm1_cfg["name"]: f"{r1['mix_brix']}% Brix"},
            {"Показатель": f"Усвояемость белка / жира в {age_days} дн. (транзит белка: {r1['undig_cp_g_day']} г/сут)", zcm1_cfg["name"]: color_badge(f"{r1['dig_cp_pct']}% / {r1['dig_fat_pct']}%", "ok" if r1["dig_cp_pct"] >= 85 else "bad")},
            {"Показатель": "Обменная энергия 1 л смеси (МДж ОЭ/л)", zcm1_cfg["name"]: f"{r1['me_per_L']} МДж/л"},
            {"Показатель": "Обеспеченность переваримой энергией (поддержание + рост) / Потребность", zcm1_cfg["name"]: color_badge(f"{r1['me_sup']} / {r1['me_req']} МДж ({r1['me_pct']}%)", status_pct(r1["me_pct"]))},
            {"Показатель": "Обеспеченность усвояемым протеином (поддержание + рост) / Потребность", zcm1_cfg["name"]: color_badge(f"{r1['cp_sup']} / {r1['cp_req']} г ({r1['cp_pct']}%)", status_pct(r1["cp_pct"], True, r1["dig_cp_pct"]))},
            {"Показатель": "Прогноз с/с привеса с учётом здоровья (г/сут)", zcm1_cfg["name"]: color_badge(f"{shown_adg:.0f} г/сут (цель {target_adg}{adg_sub_note})", "ok" if shown_adg >= target_adg * 0.97 else ("warn" if shown_adg >= target_adg * 0.85 else "bad"))},
            {"Показатель": "Конверсия сухого вещества (FCR, кг СВ / 1 кг привеса)", zcm1_cfg["name"]: color_badge(f"{r1.get('fcr_dm_kg_per_gain', 1.6):.2f} кг СВ/кг (норма 1.45–1.80)", "ok" if r1.get("fcr_dm_kg_per_gain", 1.6) <= 1.85 else ("warn" if r1.get("fcr_dm_kg_per_gain", 1.6) <= 2.15 else "bad"))},
            {"Показатель": "Ведущие риски патологий (синдромы > 15% по убыванию / макс.)", zcm1_cfg["name"]: _fmt_risk_badges_multiline(r1)},
            ]
            if has_access("zcm_block_osmolality"):
                rows_c.insert(3, {"Показатель": f"Осмоляльность смеси (лимит ≤ {r1['max_safe_osm']:.0f} мОсм/кг)", zcm1_cfg["name"]: color_badge(f"{r1['osmolality']} мОсм/кг", status_osm(r1["osmolality"], r1["max_safe_osm"], r1["crit_osm"]))})
            if has_access("zcm_block_dmi_weaning"):
                rows_c.append({"Показатель": f"Общее сухое вещество ПСВ (выпойка {r1['dmi_liquid_kg']} + стартер {r1['dmi_starter_kg']} кг) / Норма", zcm1_cfg["name"]: color_badge(f"{r1['dmi_total_kg']} / {r1['dmi_req_kg']} кг СВ ({r1['dmi_pct_bw_fact']}% ЖМ)", "ok" if r1["dmi_total_kg"] >= r1["dmi_req_kg"] * 0.92 else "warn")})
                rows_c.append({"Показатель": f"Доля стартера в общем СВ ({r1['starter_share_dmi_pct']}%) и готовность к отъёму", zcm1_cfg["name"]: color_badge(r1["weaning_status"], r1["weaning_code"])})

            if r2:
                vals2 = [
                    f"<b>{dose2_g} г/л</b>",
                    color_badge(f"{r2['mix_dm_pct']}%", status_dm(r2["mix_dm_pct"], r2["max_safe_dm_pct"])),
                    f"{r2['mix_brix']}% Brix",
                    color_badge(f"{r2['dig_cp_pct']}% / {r2['dig_fat_pct']}%", "ok" if r2["dig_cp_pct"] >= 85 else "bad"),
                    f"{r2['me_per_L']} МДж/л",
                    color_badge(f"{r2['me_sup']} / {r2['me_req']} МДж ({r2['me_pct']}%)", status_pct(r2["me_pct"])),
                    color_badge(f"{r2['cp_sup']} / {r2['cp_req']} г ({r2['cp_pct']}%)", status_pct(r2["cp_pct"], True, r2["dig_cp_pct"])),
                    color_badge(f"{r2['pred_adg_g']:.0f} г/сут (цель {target_adg})", "ok" if r2["pred_adg_g"] >= target_adg * 0.97 else "bad"),
                    _fmt_risk_badges_multiline(r2),
                ]
                if has_access("zcm_block_osmolality"):
                    vals2.insert(3, color_badge(f"{r2['osmolality']} мОсм/кг", status_osm(r2["osmolality"], r2["max_safe_osm"], r2["crit_osm"])))
                for row_dict, v2 in zip(rows_c, vals2):
                    row_dict[zcm2_cfg["name"]] = v2

            render_centered_table(pd.DataFrame(rows_c))

            v_col1, v_col2 = st.columns(2)
            with v_col1:
                cats = ["Обменная энергия (ОЭ)", "Усвояемый протеин", "Целевой привес (ADG)"]
                adg1_pct = round(r1["pred_adg_g"] / target_adg * 100.0, 1)
                fig_bal = go.Figure()
                fig_bal.add_trace(go.Bar(
                name=zcm1_cfg["name"], x=cats, y=[r1["me_pct"], r1["cp_pct"], adg1_pct],
                marker_color="#16a34a" if adg1_pct >= 97 else "#dc2626",
                hovertemplate="%{x}<br>" + zcm1_cfg["name"] + ": <b>%{y:.1f}% от нормы</b><extra></extra>",
                    ))
            if r2:
                adg2_pct = round(r2["pred_adg_g"] / target_adg * 100.0, 1)
                fig_bal.add_trace(go.Bar(
                    name=zcm2_cfg["name"], x=cats, y=[r2["me_pct"], r2["cp_pct"], adg2_pct],
                    marker_color="#2563eb",
                    hovertemplate="%{x}<br>" + zcm2_cfg["name"] + ": <b>%{y:.1f}% от нормы</b><extra></extra>",
                    ))
                fig_bal.add_hline(y=100, line_dash="dash", line_color="black", annotation_text="100% нормы")
                fig_bal.update_layout(title="Обеспеченность потребностей (% от нормы)", yaxis_title="Обеспеченность, %", barmode="group", height=350)
                st.plotly_chart(fig_bal, use_container_width=True)

            with v_col2:
                if has_access("zcm_block_osmolality"):
                    min_safe_osm = 280.0
                    osm_names = [f"Смесь: {zcm1_cfg['name']}"] + ([f"Смесь: {zcm2_cfg['name']}"] if r2 else [])
                    osm_vals = [r1["osmolality"]] + ([r2["osmolality"]] if r2 else [])
                if elec_g_L > 0 and r1["elec_in_water"]:
                    osm_names.append("Раствор электролита в воде")
                    osm_vals.append(r1["elec_water_osm"])

                    osm_colors = [
                    "#dc2626" if (v > r1["crit_osm"] or v < min_safe_osm)
                    else ("#eab308" if v > r1["max_safe_osm"] else "#16a34a")
                    for v in osm_vals
                ]
                    fig_osm = go.Figure(go.Bar(
                    x=osm_names, y=osm_vals, marker_color=osm_colors,
                    text=[f"{v} мОсм/кг" for v in osm_vals], textposition="auto",
                    hovertemplate="<b>%{x}</b><br>Осмоляльность: <b>%{y:.1f} мОсм/кг H₂O</b> (коридор 280–" + f"{r1['max_safe_osm']:.0f} мОсм/кг)<extra></extra>",
                    ))
                    fig_osm.add_hline(y=min_safe_osm, line_dash="dash", line_color="#2563eb", annotation_text="Нижняя граница (280 мОсм/кг — риск гипотонии)")
                    fig_osm.add_hline(y=r1["max_safe_osm"], line_dash="dash", line_color="orange", annotation_text=f"Верхняя норма ({r1['max_safe_osm']:.0f} мОсм/кг)")
                    fig_osm.add_hline(y=r1["crit_osm"], line_dash="dot", line_color="red", annotation_text=f"Критический порог ({r1['crit_osm']:.0f} мОсм/кг)")
                    fig_osm.update_layout(title="Осмоляльность выпойки и электролита (мОсм / кг H₂O)", yaxis_title="мОсм / кг H₂O", yaxis_range=[0, max(580, max(osm_vals) + 60)], height=360)
                    st.plotly_chart(fig_osm, use_container_width=True)
                    if min(osm_vals) < min_safe_osm:
                        st.warning(
                            f"⚠️ **Низкая (гипотоническая) осмоляльность ({min(osm_vals)} мОсм/кг < 280 мОсм/кг):** "
                        "гипотонический раствор вызывает осмотическое набухание (лизис) энтероцитов слизистой кишечника, "
                        "ускоряет транзит жидкости без котранспорта Na⁺/глюкозы и провоцирует водянистый стул."
                        )

        _blk_step = [0]
        def next_blk(t: str) -> str:
            return next_main(t)

        # --- ОПЦИЯ 1: КЛИНИКО-ФИЗИОЛОГИЧЕСКОЕ ЗАКЛЮЧЕНИЕ (12 СИНДРОМОВ С ПОДСКАЗКАМИ И ПРОГНОЗ ПОСЛЕДСТВИЙ) ---
        if has_access("zcm_block_syndromes_matrix"):
            with st.expander(next_blk(f"Клинико-физиологическое заключение: 12 синдромов и прогноз ({zcm1_cfg['name']})"), expanded=expand_all_zcm):
                SYNDROME_DETAILS = {
                "1. Несостоятельность пищеводного жёлоба («руминальное питьё»)": "Разовый объём выпойки > 8.5% ЖМ или холодная смесь (< 36 °C) раскрывают пищеводный жёлоб → молоко сбрасывается в незрелый рубец → сбраживание лактозы до молочной кислоты (pH < 5.0) → руминит и пенистая диарея.",
                "2. Тимпания сычуга и клостридиоз (энтеротоксемия)": "СВ смеси > 15.0–15.5% повышает вязкость и замедляет эвакуацию казеинового сгустка из сычуга с 3–4 ч до 6–8 ч → анаэробный стаз → размножение Clostridium perfringens (типы A/C) и вздутие сычуга.",
                "3. Срыв сычужного створаживания (гипохимозинемия)": "Добавление бикарбонатного электролита в молоко (pH > 5.5) или денатурированный белок блокируют действие химозина → отсутствие сгустка и сброс нерасщеплённого белка в кишечник.",
                "4. Гнилостная диарея и аммиачный токсикоз": "Транзит непереваренного белка (> 0.35 г/кг ЖМ/сут) в ободочную кишку → дезаминирование и декарбоксилирование микрофлорой (E. coli, Proteus) → аммиак, путресцин и кадаверин → некроз слизистой и зловонная диарея.",
                "5. Осмотическая диарея и гипернатриемическая дегидратация": "Осмоляльность > 450 мОсм/кг (или > 380 при диарее) создаёт обратный осмотический градиент → выход воды из плазмы крови в просвет кишки → водянистый понос и сгущение крови (Ht > 42%).",
                "6. Ферментативная (углеводная) диарея": "Крахмал, сахароза и некрахмалистые полисахариды (горох, пшеница) у телят < 21 дн. не расщепляются из-за низкой активности амилазы/мальтазы → брожение в толстом отделе ЖКТ с образованием ЛЖК и лактата.",
                "7. Алиментарный стеатоз печени и стеаторея": "Тугоплавкие животные жиры (говяжий/свиной) или грубая эмульсия у телят < 21 дн. плохо эмульгируются липазой → жирный белый кал; при дефиците энергии на холоде мобилизация НЭЖК вызывает жировую инфильтрацию печени.",
                "8. Метаболический D-лактатный ацидоз": "Сбраживание лактозы и крахмала бактериями (Lactobacillus) в РУБЦЕ (при сбросе молока из ведра / «руминальном питье») и в ТОЛСТОМ КИШЕЧНИКЕ (при транзитной углеводной диарее) образует D-изомер молочной кислоты. Печень телёнка почти не утилизирует D-лактат → он накапливается в крови и поражает ЦНС: угнетение, шаткость походки («пьяный телёнок»), потеря сосательного рефлекса без сильного обезвоживания (Lorenz, 2004; Constable, 2009).",
                "9. Холодовой энергетический дефицит и истощение бурого жира": "Температура в телятнике ниже НКТ (+15 °C до 21 дн.; +5 °C старше 21 дн.) без компенсации ОЭ за 24–48 ч истощает запасы бурого жира и гликогена печени → гипогликемия и остановка роста.",
                "10. Нутритивная иммуносупрессия («иммунная яма» 14–35 дн.)": "Дефицит ОЭ (< 95%) или аминокислот (лизин, метионин) в фазу распада материнских антител IgG тормозит синтез собственных иммуноглобулинов и повышает проницаемость кишечника для эндотоксинов.",
                "11. Задержка морфогенеза рубца («послеотъёмная яма»)": "Избыток выпойки (> 8.5 л или > 15.5% СВ) или позднее введение стартера (> 10 дн.) подавляют образование масляной кислоты (бутирата) → недоразвитие сосочков рубца и резкий провал привесов при отъёме.",
                "12. Алиментарная анемия и микроэлементный дефицит": "Длительная выпойка цельным молоком без премикса/стартера вызывает дефицит Fe, Cu, Se и витамина E → снижение гемоглобина, гипоксия тканей и дистрофия миокарда.",
                }

                def _badge_risk(val: float, warn_t: float = 15.0, bad_t: float = 30.0) -> str:
                    st_code = "ok" if val <= warn_t else ("warn" if val <= bad_t else "bad")
                    return color_badge(f"{val:.1f}%", st_code)

                show_syn_desc = st.checkbox("ℹ️ Показать развёрнутое патогенетическое описание каждого синдрома в таблице", value=False, key="chk_syn_desc")
                syn_rows = []
                for k_syn, v_syn in r1["syndromes_map"].items():
                        desc_txt = SYNDROME_DETAILS.get(k_syn, "")
                        safe_title = desc_txt.replace("&", "&amp;").replace("'", "&#39;").replace("<", "&lt;").replace(">", "&gt;")
                        row_item = {
                    "Клинический синдром (наведите курсор ⓘ для справки)": f"<span title='{safe_title}' style='cursor:help; border-bottom:1px dotted #475569;'>{k_syn} ⓘ</span>",
                    "Вероятность (%)": _badge_risk(v_syn, 15.0, 30.0),
                            }
                        if show_syn_desc:
                            row_item["Механизм развития и триггер"] = f"<div style='text-align:left; font-size:0.84rem;'>{desc_txt}</div>"
                        syn_rows.append(row_item)
                render_centered_table(pd.DataFrame(syn_rows))

                _gi_diar_max = max([v for k, v in r1["syndromes_map"].items() if k.startswith(("1.", "2.", "3.", "4.", "5.", "6."))] or [r1["diarrhea_risk_pct"]])
                st.markdown("**Перспектива последствий для здоровья, сохранности и пожизненной продуктивности:**")
                outcome_rows = [
                {"Показатель прогноза": "Максимальный риск ведущей патологии (по всем 12 синдромам)", "Прогнозное значение": _badge_risk(r1["diarrhea_risk_pct"], 15.0, 30.0)},
                {"Показатель прогноза": "Вероятность клинической диареи / энтерита ЖКТ (синдромы №1–№6)", "Прогнозное значение": _badge_risk(_gi_diar_max, 15.0, 30.0)},
                {"Показатель прогноза": "Восприимчивость к вторичным патогенам (E. coli, рота-/коронавирус, криптоспоридии, респираторные инфекции — БРК)", "Прогнозное значение": _badge_risk(r1["pathogen_suscept_pct"], 20.0, 40.0)},
                {
                    "Показатель прогноза": f"Водно-солевой баланс (РВРК / PBPK: ОЦК {r1['pbpk_blood_L']} л; норма Ht: 28–38%, эталон {r1['pbpk_base_ht']}%)" + (f" | SID электролита: {r1.get('elec_sid_meq_l', 0)} мЭкв/л" if elec_g_L > 0 else ""),
                    "Прогнозное значение": color_badge(
                        f"Прогноз Ht: {r1['proj_hematocrit_pct']}% ({'норма 28–38%' if 28.0 <= r1['proj_hematocrit_pct'] <= 38.0 else 'СГУЩЕНИЕ КРОВИ > 38%!'}) | Дегидратация: {r1['dehyd_pct_bw']}% ЖМ | Свободная вода: {r1['renal_water_need_L']} л/сут",
                        "ok" if r1["proj_hematocrit_pct"] <= 37.5 else ("warn" if r1["proj_hematocrit_pct"] <= 41.0 else "bad"),
                    ),
                },
                {"Показатель прогноза": "Ожидаемая сохранность телят / риск гибели (выбытия)", "Прогнозное значение": f"Сохранность: <b>{r1['expected_herd_survival_pct']}%</b> (риск выбытия: {_badge_risk(r1['mortality_risk_pct'], 3.0, 8.0)})"},
                {"Показатель прогноза": f"Потери живой массы за период ({period_days} дн. на {n_calves} гол.)", "Прогнозное значение": color_badge(f"−{r1['adg_loss_g_day']:.0f} г/сут (−{r1['group_gain_loss_kg']:.1f} кг по группе)", "ok" if r1["adg_loss_g_day"] <= 20 else ("warn" if r1["adg_loss_g_day"] <= 60 else "bad"))},
                {"Показатель прогноза": "Долгосрочный эффект: недобор молока за 1-ю лактацию (Soberon et al., 2012)", "Прогнозное значение": color_badge(f"−{r1['first_lact_milk_loss_kg']:.0f} кг молока / корову (сдвиг 1-го отёла: +{r1['calving_delay_months']} мес.)", "ok" if r1["first_lact_milk_loss_kg"] <= 150 else ("warn" if r1["first_lact_milk_loss_kg"] <= 500 else "bad"))},
                {"Показатель прогноза": "Сложность и стоимость ветеринарного лечения на 1 голову", "Прогнозное значение": f"<b>{r1['treatment_complexity']}</b>"},
                {"Показатель прогноза": f"Прогноз ветеринарных затрат на группу ({n_calves} гол., ожидается ~{r1['expected_sick_calves']} заболевших)", "Прогнозное значение": color_badge(f"{r1['vet_cost_group_byn']:.2f} BYN", "ok" if r1["vet_cost_group_byn"] == 0 else ("warn" if r1["vet_cost_group_byn"] <= 300 else "bad"))},
                ]
                render_centered_table(pd.DataFrame(outcome_rows))

                # --- ОПЦИЯ 2: СИЛЬНЫЕ СТОРОНЫ, ПОДВОДНЫЕ КАМНИ И ТОЧНЫЕ РЕКОМЕНДАЦИИ ПО КОРРЕКЦИИ РАЦИОНА ---
        if has_access("zcm_block_expert_conclusion"):
            with st.expander(next_blk(f"Анализ рациона, подводные камни и план точной коррекции ({zcm1_cfg['name']})"), expanded=expand_all_zcm):
                pros_list: list[str] = []
                cons_list: list[str] = []
                actions_list: list[str] = []
                max_dm_lim = r1["max_safe_dm_pct"]
                opt_g_sug = int(st.session_state.get("opt1_g", dose1_g))

                if r1["me_pct"] >= 98.0 and r1["cp_pct"] >= 98.0:
                    if r1["dig_cp_pct"] < 85.0 and r1["cp_pct"] > 108.0:
                        cons_list.append(
                            f"<b>КРИТИЧЕСКИЙ ПОДВОДНЫЙ КАМЕНЬ — избыток протеина ({r1['cp_pct']}% от нормы) при низкой переваримости белка ({r1['dig_cp_pct']}% в {age_days} дн.):</b> "
                            f"лишние +{round(r1['cp_sup'] - r1['cp_req'], 1)} г/сут белка при незрелости протеаз и химозина <b>не идут в рост</b>, а сбрасываются в ободочную кишку "
                            f"(<b>{r1['undig_cp_g_day']} г/сут транзитного белка</b>), где дезаминируются и декарбоксилируются гнилостной микрофлорой (<i>E. coli, Clostridium</i>) до аммиака, путресцина и кадаверина, вызывая гнилостную диарею."
                    )
                        actions_list.append(
                            f"<b>[Замена сырья / коррекция ЗЦМ]</b> Снизьте норму текущего ЗЦМ с <b>{dose1_g} г/л</b> до <b>{max(0, min(dose1_g - 15, opt_g_sug))} г/л</b> "
                            f"или замените рецептуру на <b>100% молочный белок (СОМ + WPC, клетчатка ≤ 0.8%)</b> для телят младше 21 дня."
                    )
                    else:
                        pros_list.append(f"<b>Полное покрытие потребностей роста:</b> переваримая энергия <b>{r1['me_pct']}%</b> ({r1['me_sup']}/{r1['me_req']} МДж), усвояемый протеин <b>{r1['cp_pct']}%</b> ({r1['cp_sup']}/{r1['cp_req']} г), прогноз привеса <b>{r1['pred_adg_g']:.0f} г/сут</b>.")
                else:
                    delta_g = opt_g_sug - dose1_g
                    cons_list.append(f"<b>Дефицит питательных веществ:</b> энергия <b>{r1['me_pct']}%</b>, протеин <b>{r1['cp_pct']}%</b> (лимитирующий фактор: {r1['lim_factor']}). Недобор привеса: <b>{max(0, target_adg - shown_adg):.0f} г/сут</b>.")
                    if delta_g > 0:
                        actions_list.append(f"<b>[Увеличение нормы ЗЦМ]</b> Увеличьте ввод ЗЦМ на <b>+{delta_g} г/л</b> (с {dose1_g} до <b>{opt_g_sug} г/л</b> молока) — это закроет дефицит в пределах безопасного СВ ≤ {max_dm_lim}% и без риска гнилостной диареи.")
                    else:
                        add_milk_L = round(max(0.5, (r1["me_req"] - r1["me_sup"]) / max(1.0, r1["me_per_L"])), 1)
                        actions_list.append(f"<b>[Замена ЗЦМ или увеличение объёма выпойки]</b> Дальнейшее повышение дозы текущего ЗЦМ заблокировано порогом СВ ({r1['mix_dm_pct']}% / ≤ {max_dm_lim}%) или риском гнилостной диареи в {age_days} дн. Замените ЗЦМ на <b>100% молочный (СОМ + WPC)</b> либо добавьте <b>+{add_milk_L} л/сут</b> готовой смеси (в пределах разового лимита сычуга {round(bw_kg * 0.085, 2)} л).")

                if 13.5 <= r1["mix_dm_pct"] <= max_dm_lim:
                    pros_list.append(f"<b>Оптимальное сухое вещество ({r1['mix_dm_pct']}% СВ, коридор 13.5–{max_dm_lim}%):</b> нормальная вязкость, эвакуация сгустка из сычуга за 3–4 ч <i>(McGuirk, 2015; NASEM, 2021)</i>.")
                elif r1["mix_dm_pct"] > max_dm_lim:
                    el_m_g = 0.0 if r1["elec_in_water"] else elec_g_L
                    base_g_mass = 1030.0 + el_m_g
                    base_g_dm = 1030.0 * (milk_cfg["dm_pct"] / 100.0) + el_m_g * 0.96
                    target_g_for_dm = max(0, int(round(((max_dm_lim / 100.0) * base_g_mass - base_g_dm) / max(0.1, (zcm1_cfg["dm_pct"] / 100.0) - (max_dm_lim / 100.0)) / 5.0) * 5))
                    cut_g = max(5, dose1_g - target_g_for_dm)
                    cons_list.append(
                        f"<b>ПОДВОДНЫЙ КАМЕНЬ — завышенное сухое вещество ({r1['mix_dm_pct']}% СВ при потолке ≤ {max_dm_lim}%):</b> "
                        f"густая смесь задерживается в сычуге до 6–8 ч (риск тимпании и <i>Clostridium perfringens</i>), вызывает дефицит свободной воды и подавляет поедаемость стартера."
                )
                    actions_list.append(f"<b>[Снижение концентрации]</b> Уменьшите навеску ЗЦМ на <b>−{cut_g} г/л</b> (с {dose1_g} до <b>{target_g_for_dm} г/л</b>), чтобы вернуть СВ смеси в норму <b>≤ {max_dm_lim}%</b> (≤ {round(max_dm_lim - 1.85, 1)}% Brix).")
                else:
                    cons_list.append(f"<b>Пониженное сухое вещество ({r1['mix_dm_pct']}% СВ < 13.5%):</b> повышенная доля воды ускоряет эвакуацию сыворотки из сычуга.")
                    if opt_g_sug > dose1_g:
                        target_g_low = min(opt_g_sug, int(round(((13.8 / 100.0) * 1030.0 - 1030.0 * (milk_cfg["dm_pct"] / 100.0)) / max(0.1, (zcm1_cfg["dm_pct"] / 100.0) - 0.138) / 5.0) * 5))
                        add_g = max(5, target_g_low - dose1_g)
                        actions_list.append(f"<b>[Повышение концентрации]</b> Добавьте <b>+{add_g} г/л</b> ЗЦМ (с {dose1_g} до <b>{target_g_low} г/л</b>) для приближения СВ смеси к 13.5–13.8%.")
                    else:
                        actions_list.append(f"<b>[Удержание безопасного СВ]</b> Повышение дозы текущего ЗЦМ для подъёма СВ до 13.8% не рекомендуется из-за риска транзитного белка в {age_days} дн.; для безопасного поднятия СВ до 14.0% используйте <b>100% молочный ЗЦМ (СОМ + WPC)</b>.")

                rec_st_kg = 0.15 if age_days <= 14 else (0.45 if age_days <= 30 else 1.20)
                if starter_kg_day >= rec_st_kg * 0.8 and starter_kg_day > 0:
                    pros_list.append(f"<b>Достаточное потребление стартера ({starter_kg_day:.2f} кг/сут, {starter_cfg['cp_pct']}% СП):</b> выработка бутирата стимулирует рост ворсинок рубца.")
                elif age_days > 5:
                    add_st = round(max(0.05, rec_st_kg - starter_kg_day), 2)
                    cons_list.append(f"<b>Недостаточная поедаемость стартера ({starter_kg_day:.2f} кг/сут при норме ~{rec_st_kg:.2f} кг/сут в {age_days} дн.):</b> замедляется развитие сосочков рубца.")
                    actions_list.append(f"<b>[Коррекция стартера]</b> Увеличьте дачу экструдированного престартера (19–20% СП) на <b>+{add_st:.2f} кг/сут</b> (до <b>{rec_st_kg:.2f} кг/сут</b>) и держите рядом открытое ведро с чистой водой.")

                if r1["osmolality"] < 280.0:
                    cons_list.append(f"<b>Низкая (гипотоническая) осмоляльность смеси ({r1['osmolality']} мОсм/кг < 280 мОсм/кг):</b> риск осмотического набухания энтероцитов и водянистого стула.")
                    actions_list.append("<b>[Осмотический баланс]</b> Увеличьте сухое вещество смеси до 13.8–14.5% СВ за счёт добавления ЗЦМ.")
                elif r1["osmolality"] <= r1["max_safe_osm"]:
                    pros_list.append(f"<b>Осмотическая безопасность смеси ({r1['osmolality']} мОсм/кг H₂O):</b> строго в коридоре 280–{r1['max_safe_osm']:.0f} мОсм/кг.")
                else:
                    cons_list.append(f"<b>Гипертоническая смесь ({r1['osmolality']} мОсм/кг > {r1['max_safe_osm']:.0f} мОсм/кг):</b> высокий риск осмотической диареи.")
                    actions_list.append("<b>[Снижение осмоляльности]</b> Снизьте дозу ЗЦМ на 10–15 г/л и исключите добавление солей/электролитов в молоко.")

                eq_now = elec_grams_to_mmol_100g(el_def)
                opt_el_g_L = round((340.0 / max(1.0, eq_now["total_mosm_100g"])) * 100.0, 1) if eq_now["total_mosm_100g"] > 0 else 22.0
                if elec_g_L > 0:
                    if not r1["elec_in_water"]:
                        cons_list.append("<b>КРИТИЧЕСКАЯ ОШИБКА — электролит введён в молоко:</b> нейтрализация HCl сычуга и срыв створаживания казеина.")
                        actions_list.append(f"<b>[Перенос электролита]</b> Уберите {elec_g_L:.0f} г/л электролита из молока и выпаивайте <b>{opt_el_g_L} г/л в 1.5–2.0 л отдельной тёплой воды (+38 °C)</b> через 2 часа после молока.")
                    elif r1["elec_water_osm"] < 290.0 or r1["elec_water_osm"] > 410.0:
                        cons_list.append(f"<b>Неоптимальная концентрация водного электролита ({r1['elec_water_osm']} мОсм/кг при норме 300–400 мОсм/кг).</b>")
                        actions_list.append(f"<b>[Доза электролита]</b> Измените концентрацию порошка с {elec_g_L:.0f} г/л на <b>{opt_el_g_L} г/л воды</b> (получите оптимальные 340 мОсм/кг).")
                    else:
                        pros_list.append(f"<b>Оптимальный режим регидратации ({elec_g_L:.0f} г/л в отдельной воде = {r1['elec_water_osm']} мОсм/кг):</b> не мешает сычугу и усиливает жажду (+1.2–2.0 л воды/сут).")
                elif "диарея" in health_state.lower() or "адаптации" in health_state.lower():
                    actions_list.append(f"<b>[Назначение электролита]</b> Введите <b>{opt_el_g_L} г/л</b> электролита в <b>1.5–2.0 л отдельной тёплой воды</b> через 2 часа после молока.")

                # 4.5. Связь рациона с риском респираторных инфекций (БРК) и «иммунной ямой» (14–35 дней)
                if r1["pathogen_suscept_pct"] > 22.0 or (14 <= age_days <= 35 and (r1["me_pct"] < 98.0 or r1["cp_pct"] < 98.0 or r1["diarrhea_risk_pct"] > 18.0)):
                    cons_list.append(
                        f"<b>Высокий риск респираторных инфекций (БРК — болезни респираторного комплекса, уязвимость {r1['pathogen_suscept_pct']}%):</b> "
                        f"в фазу «иммунной ямы» (14–35 дней, распад колостральных IgG) дефицит усвояемых аминокислот (лизина, метионина) тормозит синтез собственных антител, "
                        f"а эпизоды энтерита/диареи ({r1['diarrhea_risk_pct']}%) обезвоживают слизистые дыхательных путей — это повышает заболеваемость БРК в <b>2.5–3 раза</b> и снижает будущий удой за 1-ю лактацию на <b>400–800 кг</b>."
                )
                    actions_list.append(
                        "<b>[Профилактика БРК и иммунная защита]</b> Стабилизируйте состав выпойки (усвояемость белка ≥ 90%), исключите сквозняки и сырость подстилки и обеспечьте водно-солевой баланс (электролит в отдельной воде) для защиты слизистых дыхательных путей."
                )

                if m_grade.get("risk") == "high":
                    cons_list.insert(0, "<b>КРИТИЧЕСКАЯ ОПАСНОСТЬ — выпойка маститным / лечебным молоком:</b> содержит эндотоксины (<i>Staph. aureus, E. coli</i>), высокую соматику и остатки антибиотиков → срыв створаживания в сычуге, гнилостная диарея и формирование антибиотикорезистентности.")
                    actions_list.insert(0, "<b>[Запрет необработанного маститного молока]</b> Исключите выпойку маститным молоком (особенно тёлкам!) и переведите группу на <b>100% восстановленный молочный ЗЦМ (СОМ + WPC, 125–135 г/л воды)</b>.")
                elif m_grade.get("risk") == "medium":
                    cons_list.insert(0, f"<b>Несортовое молоко (повышенная кислотность / КМАФАнМ, СВ {milk_dm}%):</b> пониженная питательность и риск бактериальной контаминации ЖКТ.")
                    actions_list.insert(0, "<b>[Пастеризация молока-основы]</b> Проведите обязательную щадящую пастеризацию несортового молока (<b>+60 °C в течение 60 мин</b>) перед охлаждением до +40 °C и вводом ЗЦМ.")

                safe_meal_lim = round(bw_kg * 0.085, 2)
                if vol_meal_L > safe_meal_lim:
                    cons_list.append(f"<b>Перегрузка сычуга за 1 выпойку ({vol_meal_L:.2f} л > {safe_meal_lim} л):</b> заброс молока в рубец и бродильная диарея.")
                    actions_list.append(f"<b>[Кратность выпойки]</b> Уменьшите разовую порцию на <b>−{round(vol_meal_L - safe_meal_lim, 2)} л</b> (до ≤ {safe_meal_lim} л) и перейдите на <b>{min(4, feedings_day + 1)}-разовую выпойку</b>.")

                if f_meth_code == "bucket" and age_days <= 35:
                    cons_list.append(f"<b>Выпойка молочной смеси из открытого ведра в {age_days} дн. (риск руминального питья {r1['syndromes_map']['1. Несостоятельность пищеводного жёлоба («руминальное питьё»)']}%):</b> у 25–45% телят пищеводный жёлоб не смыкается (Dirksen et al., 1985), и 15–40% смеси попадает в незрелый рубец.")
                    actions_list.append("<b>[Техника выпойки смеси]</b> Переведите телят до 28–35 дн. на <b>сосковые поилки / сосковые вёдра</b> при температуре смеси <b>+38…+40 °C</b>.")

                if elec_g_L > 0 and r1["elec_in_water"] and r1.get("elec_method") == "bucket" and r1.get("elec_has_bicarb") and age_days <= 35:
                    cons_list.append(f"<b>Выпойка содового электролита (NaHCO₃, SID {r1.get('elec_sid_meq_l', 0)} мЭкв/л) из открытого ведра в {age_days} дн.:</b> раствор попадает в рубец, защелачивает его (pH > 7.2) и подавляет микрофлору (Constable, 2009).")
                    actions_list.append("<b>[Техника выпойки электролита]</b> Выпаивайте водный электролит до 35 дн. <b>из сосковой поилки (+38…+40 °C)</b> либо замените содовый буфер на <b>ацетатный электролит</b>.")

                if not actions_list:
                    actions_list.append("<b>[Итог]</b> Все параметры рациона находятся в оптимальной зоне. Сохраняйте температуру выпойки +38…+40 °C и доступ к чистой воде.")

                _strat_pack = find_optimal_feeding_strategies(
                    age_days, bw_kg, temp_c, target_adg, milk_cfg, zcm1_cfg,
                    starter_cfg, starter_kg_day, el_def, elec_g_L, econ_cfg, health_state
                )
                _pa = _strat_pack.get("path_a")
                _pb = _strat_pack.get("path_b")
                _paths_cards_html = ""
                if _pa:
                    _pa_ev = _pa["eval"]
                    _pa_adg = _pa_ev.get("effective_adg_g", _pa_ev["pred_adg_g"])
                    _pa_eff = _pa_ev.get("net_combined_effect_byn", _pa_ev["total_combined_effect_byn"])
                    _pa_text = (
                        f"<b>🟢 Путь А — оптимальный режим на вашем текущем ЗЦМ «{zcm1_cfg['name']}»:</b> "
                        f"перейдите на <b>{_pa['feedings']}-кратную выпойку по {_pa['vol_meal']:.2f} л</b> ({_pa['daily_milk_L']:.2f} л/сут молока, в пределах ёмкости сычуга ≤ {_strat_pack['safe_meal_L']} л), "
                        f"ввод ЗЦМ <b>{_pa['zcm_g_L']} г/л</b>, стартер <b>{_pa['starter_kg']:.2f} кг/сут</b>"
                        + (f", водный электролит <b>{_pa['elec_g_L']} г/л</b> ({_pa['elec_water_L']} л воды)" if _pa["elec_g_L"] > 0 else "")
                        + f" → реальный привес вырастет до <b>{_pa_adg:.0f} г/сут</b> (цель {target_adg}), риск диареи ЖКТ <b>{_pa['gi_max']}%</b>, чистый эффект группы: <b>{_pa_eff:+.2f} BYN</b>."
                    )
                    actions_list.append(_pa_text)
                    _paths_cards_html += (
                        f"<div style='background:linear-gradient(90deg, #ecfdf5 0%, #dcfce7 100%); border:1.5px solid #4ade80; "
                        f"border-left:6px solid #16a34a; color:#14532d; padding:11px 14px; border-radius:8px; margin-top:10px; font-size:0.93rem;'>{_pa_text}</div>"
                    )
                if _pb and (_pa is None or _pa_adg < target_adg * 0.96 or _pa["gi_max"] > 15.0):
                    _pb_ev = _pb["eval"]
                    _pb_adg = _pb_ev.get("effective_adg_g", _pb_ev["pred_adg_g"])
                    _pb_eff = _pb_ev.get("net_combined_effect_byn", _pb_ev["total_combined_effect_byn"])
                    _pb_text = (
                        f"<b>🔵 Путь Б — достижение 100% цели ({target_adg} г/сут) с 100% молочным ЗЦМ (СОМ + WPC 24/20):</b> "
                        f"выпойка <b>{_pb['feedings']} × {_pb['vol_meal']:.2f} л</b> ({_pb['daily_milk_L']:.2f} л/сут), ввод молочного ЗЦМ <b>{_pb['zcm_g_L']} г/л</b>, "
                        f"стартер <b>{_pb['starter_kg']:.2f} кг/сут</b> → реальный привес <b>{_pb_adg:.0f} г/сут</b>, риск ЖКТ <b>{_pb['gi_max']}%</b>, чистый эффект группы: <b>{_pb_eff:+.2f} BYN</b>."
                    )
                    actions_list.append(_pb_text)
                    _paths_cards_html += (
                        f"<div style='background:linear-gradient(90deg, #eff6ff 0%, #dbeafe 100%); border:1.5px solid #60a5fa; "
                        f"border-left:6px solid #2563eb; color:#1e3a8a; padding:11px 14px; border-radius:8px; margin-top:8px; font-size:0.93rem;'>{_pb_text}</div>"
                    )

                pros_html = "".join(f"<li style='margin-bottom:6px;'>{x}</li>" for x in pros_list) if pros_list else "<li>Требуется корректировка параметров рациона по пунктам ниже.</li>"
                cons_html = "".join(f"<li style='margin-bottom:6px;'>{x}</li>" for x in cons_list) if cons_list else "<li>Критических рисков и скрытых противоречий не выявлено.</li>"
                base_actions_only = [x for x in actions_list if not x.startswith(("<b>🟢 Путь А", "<b>🔵 Путь Б"))]
                act_html = "".join(f"<li style='margin-bottom:6px;'>{x}</li>" for x in base_actions_only) if base_actions_only else "<li>Используйте один из цветных вариантов оптимизации ниже.</li>"

                st.markdown(
                    f"""
                <div style="background:#ffffff; border:1px solid #cbd5e1; border-radius:8px; padding:16px 20px; margin-top:8px; line-height:1.45;">
                    <div style="color:#166534; font-weight:700; font-size:1.0rem; margin-bottom:6px;">✅ Сильные стороны рациона:</div>
                    <ul style="margin-top:0; margin-bottom:12px; color:#1f2937;">{pros_html}</ul>
                    <div style="color:#991b1b; font-weight:700; font-size:1.0rem; margin-bottom:6px;">⚠️ Подводные камни и скрытые риски:</div>
                    <ul style="margin-top:0; margin-bottom:12px; color:#1f2937;">{cons_html}</ul>
                    <div style="color:#1e3a8a; font-weight:700; font-size:1.0rem; margin-bottom:6px;">🎯 Точный план коррекции рациона:</div>
                    <ul style="margin-top:0; margin-bottom:4px; color:#1f2937;">{act_html}</ul>
                    {_paths_cards_html}
                </div>
                """,
                unsafe_allow_html=True,
                )

                with st.expander("🔗 Цепочка последствий: Нарушения в кормлении, рецептуре и технике выпойки → Болезни → Потеря будущего молока", expanded=False):
                    st.markdown(
                        "<div class='rec-callout' style='margin-bottom:10px;'>"
                        "<b>💧 Три разные жидкости в рационе телёнка и правила их выпойки (NASEM, 2021; Constable, 2003/2009; Wilms et al., 2020):</b><br/>"
                        "1. <b>Молочная смесь (молоко + сухой ЗЦМ):</b> до <b>28–35 дн.</b> должна выпаиваться <b>из сосковой поилки (+38…+40 °C)</b>, чтобы пищеводный жёлоб направил её строго в <b>сычуг</b>. "
                        "<i>Гипоосмоляльность (&lt; 280 мОсм/кг, сильное разбавление водой)</i> тормозит сычужное створаживание казеина; "
                        "<i>Гиперосмоляльность (&gt; 450 мОсм/кг, передоз ЗЦМ)</i> как насос вытягивает воду из крови (ОЦК) в кишечник → <b>неинфекционная осмотическая диарея</b> и рост Ht.<br/>"
                        "2. <b>Водный раствор электролита (отдельно через 1.5–2 ч после молока):</b> до <b>28–35 дн.</b> также выпаивается <b>из сосковой поилки (+38…+40 °C)</b> в сычуг (оптимум <b>SID 60–80 мЭкв/л</b>). "
                        "<i>Критично:</i> дешёвые содовые электролиты (NaHCO₃) при выпойке <b>из открытого ведра</b> (или после 35 дн.) попадают в <b>рубец</b>, защелачивают его (pH &gt; 7.2) и подавляют рубцовую микрофлору; при смешивании с молоком сода блокирует створаживание казеина (в отличие от ацетатных электролитов).<br/>"
                        "3. <b>Чистая свободная питьевая вода (постоянный доступ с 3–4-го дня жизни, отдельно от молока):</b> попадает напрямую в <b>рубец</b> — без неё бактерии не сбраживают стартер в масляную кислоту (бутират) для роста сосочков (Kertz et al., 1984), а почки не выводят избыток Na⁺ и Cl⁻."
                        "</div>",
                        unsafe_allow_html=True,
                    )

                    chain_df = pd.DataFrame([
                        {
                            "Ошибка на ферме (Корм / Техника)": "1. Густая смесь (> 450 мОсм/кг) или жара без свободной воды",
                            "Механизм в ЖКТ и крови": "Осмотический отток воды из плазмы (ОЦК) в кишечник → сгущение крови (Ht > 38–42%, кровь вязкая и плохо идёт в пробирку).",
                            "Клинический исход": "Неинфекционная осмотическая диарея → повреждение ворсинок → вторичный рота-/коронавирус и E. coli.",
                            "Итог для хозяйства (Научная ссылка)": "Падение привеса на 200–400 г/сут, затраты на лечение (Constable, 2009; McGuirk, 2015).",
                        },
                        {
                            "Ошибка на ферме (Корм / Техника)": "2. Выпойка смеси или содового электролита из открытого ведра / < 37 °C",
                            "Механизм в ЖКТ и крови": "У 25–45% телят жёлоб не смыкается (Dirksen et al., 1985) → 15–40% смеси или соды попадает в рубец (pH > 7.2, гибель микрофлоры).",
                            "Клинический исход": "Руминальное питьё, гнилостное брожение, D-лактатный ацидоз и торможение роста сосочков рубца.",
                            "Итог для хозяйства (Научная ссылка)": "Потеря 150–250 г/сут привеса и отставание к отъёму на 8–14 кг (NASEM, 2021).",
                        },
                        {
                            "Ошибка на ферме (Корм / Техника)": "3. Соевый/растительный ЗЦМ в возрасте ≤ 21 дн. или маститное молоко",
                            "Механизм в ЖКТ и крови": "Незрелость протеаз к глицинину сои + эндотоксины и остатки антибиотиков → транзит белка в толстый кишечник.",
                            "Клинический исход": "Гнилостная диарея, аммиачный токсикоз и дисбиоз кишечника.",
                            "Итог для хозяйства (Научная ссылка)": "Рост отхода в первые 3 недели и селекция резистентности (ВГАВМ; NASEM, 2021).",
                        },
                        {
                            "Ошибка на ферме (Корм / Техника)": "4. Дефицит энергии/протеина (холод ниже НКТ) в «иммунную яму» (14–35 дн.)",
                            "Механизм в ЖКТ и крови": "Материнские IgG распадаются (T½ ≈ 20 дн., Godden et al., 2019), а дефицит ОЭ подавляет макрофаги бронхов.",
                            "Клинический исход": "Вспышка БРК (бронхопневмонии: Mannheimia, Pasteurella, Mycoplasma, BRSV).",
                            "Итог для хозяйства (Научная ссылка)": "Поражение лёгких: минус 300–525 кг молока в 1-ю лактацию (Dunn et al., 2018; Buczinski et al., 2021).",
                        },
                        {
                            "Ошибка на ферме (Корм / Техника)": "5. Высокий старт (ОЭ/ПП ≥ 100%, свободная вода + стартер ≥ 1.5 кг/сут к отъёму)",
                            "Механизм в ЖКТ и крови": "Ускоренный рост паренхимы вымени и созревание сосочков рубца за счёт бутирата.",
                            "Клинический исход": "Здоровый телёнок, удвоение массы к 56–60 дн. без стресса отъёма.",
                            "Итог для хозяйства (Научная ссылка)": "Каждые +100 г/сут привеса до 60 дн. дают +850…+1 100 кг молока в 1-ю лактацию (Soberon et al., 2012, J. Dairy Sci.).",
                        },
                    ])
                    render_centered_table(chain_df)

                    st.markdown(
                        "<div class='rec-callout' style='margin-top:8px;'>"
                        "<b>🩺 Как ветврачу определить обезвоживание и анемию на ферме (Constable, 2003; Smith, 2015):</b><br/>"
                        "• <b>Потеря 5% ЖМ (~" + f"{round(bw_kg * 0.05, 1)}" + " л):</b> кожная складка на шее расправляется за <b>2–4 сек</b>, глаза запали на 2–3 мм, сосательный рефлекс есть, Ht ≈ 38–40% → <b>выпойка электролита (SID 60–80 мЭкв/л) из соски</b>.<br/>"
                        "• <b>Потеря 8% ЖМ (~" + f"{round(bw_kg * 0.08, 1)}" + " л):</b> кожная складка <b>5–8 сек</b>, слизистые суховатые, телёнок вялый, <b>Ht &gt; 42%</b> (кровь вязкая и плохо идёт в пробирку) → выпойка + <b>подкожные/в/в растворы</b>.<br/>"
                        "• <b>Потеря ≥ 10% ЖМ (≥ " + f"{round(bw_kg * 0.10, 1)}" + " л):</b> складка <b>&gt; 10 сек</b>, холодные уши/ноги, телёнок лежит, <b>Ht &gt; 45%</b> → экстренная <b>в/в капельница</b>.<br/>"
                        "• <b>Если Ht &lt; 28% (например, 23–26%):</b> это <b>не обезвоживание, а анемия</b> — проверьте сывороточное железо, медь и вит. B₁₂ в модуле <b>🩸 Биохимия крови КРС</b> и модуле <b>🔬 ОАК КРС</b>."
                        "</div>",
                        unsafe_allow_html=True,
                    )
                
            # --- БЛОК 6: ПОЛНОЦЕННЫЙ ОТЧЁТ СРАВНЕНИЯ РЕЗУЛЬТАТОВ ОПТИМИЗАЦИИ («БЫЛО → СТАЛО») ---
        if has_access("zcm_block_full_optimizer"):
            with st.expander(next_blk("⚖️ Сравнение результатов оптимизации («Было → Стало») и полный отчёт"), expanded=bool("zcm_before_opt_snapshot" in st.session_state or expand_all_zcm)):
                if "zcm_before_opt_snapshot" not in st.session_state:
                    st.info("Нажмите зелёную кнопку **«✨ Применить оптимальный режим»** в левом сайдбаре, чтобы автоматически оптимизировать рацион, увидеть сравнение **«Было → Стало»** по всем параметрам и выгрузить отчёт.")
                else:
                    bs = st.session_state["zcm_before_opt_snapshot"]
                    d_adg = round(shown_adg - bs["adg_g"], 0)
                    d_risk = round(r1["diarrhea_risk_pct"] - bs["diarrhea_risk_pct"], 1)
                    d_gi = round(_gi_diar_max - bs["gi_max"], 1)
                    d_surv = round(r1["expected_herd_survival_pct"] - bs["survival_pct"], 1)
                    d_cost = round(r1["cost_per_kg_gain"] - bs["cost_kg"], 2)
                    d_eff = round(eff_byn - bs["net_eff_byn"], 2)

                    k1, k2, k3, k4 = st.columns(4)
                    k1.metric("Ожидаемый с/с привеса", f"{shown_adg:.0f} г/сут", f"{d_adg:+.0f} г/сут")
                    k2.metric("Риск диареи ЖКТ / Ведущий риск", f"{_gi_diar_max:.1f}% / {r1['diarrhea_risk_pct']:.1f}%", f"{d_gi:+.1f}% ЖКТ", delta_color="inverse")
                    k3.metric("Сохранность поголовья", f"{r1['expected_herd_survival_pct']:.1f}%", f"{d_surv:+.1f}%")
                    k4.metric(f"Чистый эффект группы ({n_calves} гол.)", f"{fmt_num(eff_byn, 0)} BYN", f"{d_eff:+.2f} BYN")

                    bs_full_rows = [
                        {"Раздел": "1. Корма и выпойка", "Показатель": "Режим выпойки (кратность × разовый объём)", "Было": f"{bs['feedings']} × {bs['vol_meal']:.2f} л", "Стало": f"<b>{feedings_day} × {vol_meal_L:.2f} л</b>", "Изменение": f"{round(r1['daily_mix_L'] - bs['daily_mix_L'], 2):+.2f} л/сут"},
                        {"Раздел": "1. Корма и выпойка", "Показатель": f"Расход молока (1 гол./сут | группа {n_calves} гол. за {period_days} дн.)", "Было": f"{bs['base_milk_L_day']:.2f} л/сут ({bs['milk_group_L']:.1f} л)", "Стало": f"<b>{r1['base_milk_L_day']:.2f} л/сут ({r1['base_milk_L_group_period']:.1f} л)</b>", "Изменение": f"{round(r1['base_milk_L_group_period'] - bs['milk_group_L'], 1):+.1f} л за период"},
                        {"Раздел": "1. Корма и выпойка", "Показатель": f"ЗЦМ «{zcm1_cfg['name']}» (г/л | г/сут | группа за {period_days} дн.)", "Было": f"{bs['dose_g_L']} г/л ({bs['zcm_g_day']:.0f} г/сут | {bs['zcm_group_kg']:.1f} кг)", "Стало": f"<b>{dose1_g} г/л ({r1['zcm_g_day']:.0f} г/сут | {r1['zcm_kg_group_period']:.1f} кг)</b>", "Изменение": f"{round(r1['zcm_kg_group_period'] - bs['zcm_group_kg'], 1):+.1f} кг за период"},
                        {"Раздел": "1. Корма и выпойка", "Показатель": "Стартерный комбикорм (кг/сут) и электролит", "Было": f"{bs['starter_kg']:.2f} кг/сут | {bs['elec_g_L']} г/л", "Стало": f"<b>{starter_kg_day:.2f} кг/сут | {elec_g_L} г/л</b>", "Изменение": f"{starter_kg_day - bs['starter_kg']:+.2f} кг/сут"},
                        {"Раздел": "2. Питательность", "Показатель": "Сухое вещество смеси (% СВ) и рефрактометр (% Brix)", "Было": f"{bs['mix_dm_pct']}% СВ ({bs['mix_brix']}% Brix)", "Стало": f"<b>{r1['mix_dm_pct']}% СВ ({r1['mix_brix']}% Brix)</b>", "Изменение": f"{round(r1['mix_dm_pct'] - bs['mix_dm_pct'], 2):+.2f}% СВ"},
                        {"Раздел": "2. Питательность", "Показатель": "Осмоляльность смеси (мОсм/кг H₂O) / Усвояемость белка (%)", "Было": f"{bs['osmolality']} мОсм/кг / {bs['dig_cp_pct']}%", "Стало": f"<b>{r1['osmolality']} мОсм/кг / {r1['dig_cp_pct']}%</b>", "Изменение": f"{round(r1['osmolality'] - bs['osmolality'], 1):+.1f} мОсм/кг"},
                        {"Раздел": "2. Питательность", "Показатель": "Обеспеченность энергией (МДж ОЭ/сут и % от потребности)", "Было": f"{bs['me_sup']} / {r1['me_req']} МДж ({bs['me_pct']}%)", "Стало": color_badge(f"{r1['me_sup']} / {r1['me_req']} МДж ({r1['me_pct']}%)", "ok" if r1["me_pct"] >= 97 else "warn"), "Изменение": f"{round(r1['me_pct'] - bs['me_pct'], 1):+.1f}% ОЭ"},
                        {"Раздел": "2. Питательность", "Показатель": "Обеспеченность усвояемым протеином (г/сут и % от потребности)", "Было": f"{bs['cp_sup']} / {r1['cp_req']} г ({bs['cp_pct']}%)", "Стало": color_badge(f"{r1['cp_sup']} / {r1['cp_req']} г ({r1['cp_pct']}%)", "ok" if r1["cp_pct"] >= 97 else "warn"), "Изменение": f"{round(r1['cp_pct'] - bs['cp_pct'], 1):+.1f}% ПП"},
                        {"Раздел": "3. Клиника и прогноз", "Показатель": "Ожидаемый с/с привеса с учётом здоровья (г/сут)", "Было": f"{bs['adg_g']:.0f} г/сут (потенц. {bs['pot_adg_g']:.0f})", "Стало": color_badge(f"{shown_adg:.0f} г/сут (потенц. {r1['pred_adg_g']:.0f})", "ok" if shown_adg >= bs["adg_g"] else "bad"), "Изменение": f"<b>{d_adg:+.0f} г/сут</b>"},
                        {"Раздел": "3. Клиника и прогноз", "Показатель": "Ведущие риски патологий (синдромы > 15% / макс. риск)", "Было": bs["risk_text"], "Стало": _fmt_risk_badges_multiline(r1), "Изменение": f"<b>{d_risk:+.1f}% макс. риск</b>"},
                        {"Раздел": "3. Клиника и прогноз", "Показатель": "Риск диареи ЖКТ (№1–№6) / Уязвимость к инфекциям (БРК)", "Было": f"{bs['gi_max']:.1f}% ЖКТ / {bs['path_pct']:.1f}% БРК", "Стало": f"<b>{_gi_diar_max:.1f}% ЖКТ / {r1['pathogen_suscept_pct']:.1f}% БРК</b>", "Изменение": f"<b>{d_gi:+.1f}% ЖКТ</b>"},
                        {"Раздел": "3. Клиника и прогноз", "Показатель": "Ожидаемая сохранность поголовья / Заболеваемость группы", "Было": f"{bs['survival_pct']:.1f}% (~{bs['sick_calves']} гол.)", "Стало": color_badge(f"{r1['expected_herd_survival_pct']:.1f}% (~{r1['expected_sick_calves']} гол.)", "ok" if d_surv >= 0 else "bad"), "Изменение": f"<b>{d_surv:+.1f}% сохранность</b>"},
                        {"Раздел": "3. Клиника и прогноз", "Показатель": "Долгосрочный прогноз: недобор молока за 1-ю лактацию", "Было": f"−{bs['milk_loss_1lact']:.0f} кг / корову", "Стало": f"<b>−{r1['first_lact_milk_loss_kg']:.0f} кг / корову</b>", "Изменение": f"<b>{round(bs['milk_loss_1lact'] - r1['first_lact_milk_loss_kg'], 0):+.0f} кг/корову</b>"},
                        {"Раздел": "4. Экономика группы", "Показатель": f"Стоимость кормодня и кормов группы ({n_calves} гол., {period_days} дн.)", "Было": f"{bs['cost_day']:.2f} BYN/сут ({bs['cost_group_byn']:.2f} BYN)", "Стало": f"<b>{r1['total_cost_day']:.2f} BYN/сут ({r1['total_cost_group_period']:.2f} BYN)</b>", "Изменение": f"{round(r1['total_cost_group_period'] - bs['cost_group_byn'], 2):+.2f} BYN"},
                        {"Раздел": "4. Экономика группы", "Показатель": "Себестоимость 1 кг привеса / Ветзатраты группы", "Было": f"{bs['cost_kg']:.2f} BYN/кг | вет. {bs['vet_byn']:.2f} BYN", "Стало": color_badge(f"{r1['cost_per_kg_gain']:.2f} BYN/кг | вет. {r1['vet_cost_group_byn']:.2f} BYN", "ok" if d_cost <= 0 else "warn"), "Изменение": f"<b>{d_cost:+.2f} BYN/кг</b>"},
                        {"Раздел": "4. Экономика группы", "Показатель": "Итоговый чистый экономический эффект группы (с учётом здоровья)", "Было": f"{bs['net_eff_byn']:+.2f} BYN", "Стало": color_badge(f"{eff_byn:+.2f} BYN", "ok" if d_eff >= 0 else "bad"), "Изменение": f"<b>{d_eff:+.2f} BYN выгода</b>"},
                    ]
                    render_centered_table(pd.DataFrame(bs_full_rows))

                    fig_bs = go.Figure()
                    fig_bs.add_trace(go.Bar(name="Было (до оптимизации)", x=["Привес (г/сут)", "Риск ЖКТ (% × 10)", "Себестоимость (BYN × 10)"], y=[bs["adg_g"], bs["gi_max"] * 10.0, bs["cost_kg"] * 10.0], marker_color="#94a3b8"))
                    fig_bs.add_trace(go.Bar(name="Стало (после оптимизации)", x=["Привес (г/сут)", "Риск ЖКТ (% × 10)", "Себестоимость (BYN × 10)"], y=[shown_adg, _gi_diar_max * 10.0, r1["cost_per_kg_gain"] * 10.0], marker_color="#16a34a"))
                    fig_bs.update_layout(title="Визуализация эффекта оптимизации: «Было → Стало»", barmode="group", height=320)
                    st.plotly_chart(fig_bs, use_container_width=True)

                    # Рекомендации для внедрения на ферме
                    rec_summary_html = (
                        f"• <b>Режим выпойки и кормокухня:</b> перейти на <b>{feedings_day}-кратную выпойку по {vol_meal_L:.2f} л</b> "
                        f"(на 1 кормление на группу {n_calves} гол. подогреть <b>{r1['meal_milk_group_L']} л</b> молока до <b>+{r1['prep_temp_c']} °C</b>, "
                        f"растворить <b>{r1['meal_zcm_group_kg']} кг</b> ЗЦМ «{zcm1_cfg['name']}» из расчёта <b>{dose1_g} г/л</b>).<br/>"
                        f"• <b>Стартер и вода:</b> обеспечить поедаемость престартера <b>{starter_kg_day:.2f} кг/сут</b> и свободный доступ к чистой воде.<br/>"
                        f"• <b>Ожидаемый эффект для хозяйства:</b> прирост с/с привеса <b>{d_adg:+.0f} г/сут</b>, снижение риска диареи ЖКТ на <b>{abs(d_gi):.1f}%</b>, "
                        f"повышение сохранности на <b>{d_surv:+.1f}%</b> и дополнительный чистый экономический эффект <b>{d_eff:+.2f} BYN</b> за {period_days} дней."
                    )
                    st.markdown(f"<div class='rec-callout'><b>📋 Итоговые рекомендации и регламент внедрения:</b><br/>{rec_summary_html}</div>", unsafe_allow_html=True)

                    # Формирование полноценного HTML/PDF-отчёта и Excel (.xlsx) для скачивания и отправки
                    def_l_bs = Path(CURRENT_USER.get("sidebar_logo", "ЛогоДП.png"))
                    bs_logo_tag = f"<img src='data:image/png;base64,{base64.b64encode(def_l_bs.read_bytes()).decode('utf-8')}' style='max-height:66px; margin-right:16px;'/>" if def_l_bs.exists() else ""
                    bs_trs = "".join(
                        f"<tr><td>{r['Раздел']}</td><td>{r['Показатель']}</td><td>{_re_fmt.sub(r'<[^>]+>', '', str(r['Было']))}</td>"
                        f"<td><b>{_re_fmt.sub(r'<[^>]+>', '', str(r['Стало']))}</b></td><td><b>{_re_fmt.sub(r'<[^>]+>', '', str(r['Изменение']))}</b></td></tr>"
                        for r in bs_full_rows
                    )
                    bs_html_doc = (
                        "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'><title>Отчёт оптимизации кормления телят (Было → Стало)</title>"
                        "<style>body{font-family:Arial,sans-serif;margin:26px;color:#1f2937;line-height:1.4;} .hdr{display:flex;align-items:center;border-bottom:3px solid #8b0000;padding-bottom:10px;margin-bottom:16px;}"
                        "h1{color:#8b0000;font-size:19px;margin:0;} table{width:100%;border-collapse:collapse;font-size:12.5px;} th,td{border:1px solid #cbd5e1;padding:6px 8px;} th{background:#f1f5f9;}"
                        ".sum{background:#f0fdf4;border-left:5px solid #16a34a;padding:10px 14px;margin-top:14px;font-size:13px;} @media print{.no-print{display:none;}}</style></head><body>"
                        "<div class='no-print' style='margin-bottom:12px;'><button onclick='window.print()' style='padding:8px 16px;background:#8b0000;color:#fff;border:none;border-radius:5px;font-weight:bold;cursor:pointer;'>🖨️ Печать / Сохранить в PDF для отправки</button></div>"
                        f"<div class='hdr'>{bs_logo_tag}<div><h1>ОТЧЁТ ОПТИМИЗАЦИИ РАЦИОНА И ВЫПОЙКИ ТЕЛЯТ («БЫЛО → СТАЛО»)</h1>"
                        f"<div>Возраст: <b>{age_days} дн.</b> | ЖМ: <b>{bw_kg:.1f} кг</b> | t в телятнике: <b>+{temp_c} °C</b> | Поголовье: <b>{n_calves} гол.</b> (период {period_days} дн.) | Специалист: <b>{CURRENT_USER.get('full_name', CURRENT_USER['username'])}</b></div></div></div>"
                        "<table><tr><th>Раздел</th><th>Показатель</th><th>Было (исходный рацион)</th><th>Стало (оптимизированный рацион)</th><th>Эффект оптимизации</th></tr>"
                        f"{bs_trs}</table>"
                        f"<div class='sum'><b>Регламент внедрения и итог для хозяйства:</b><br/>{rec_summary_html}</div></body></html>"
                    )

                    import io as _io_xlsx
                    clean_df_export = pd.DataFrame([{k: _re_fmt.sub(r"<[^>]+>", "", str(v)) for k, v in row.items()} for row in bs_full_rows])
                    xlsx_buf = _io_xlsx.BytesIO()
                    with pd.ExcelWriter(xlsx_buf, engine="openpyxl") as writer:
                        clean_df_export.to_excel(writer, index=False, sheet_name="Сравнение Было-Стало")

                    dl1, dl2, dl3 = st.columns(3)
                    dl1.download_button("📥 Скачать отчёт «Было → Стало» (HTML / PDF)", data=bs_html_doc.encode("utf-8"), file_name=f"Otchet_Bylo_Stalo_ZCM_{age_days}d.html", mime="text/html", type="primary", use_container_width=True)
                    dl2.download_button("📊 Выгрузить в Excel (.xlsx)", data=xlsx_buf.getvalue(), file_name=f"Sravnenie_Bylo_Stalo_ZCM_{age_days}d.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)
                    if dl3.button("📁 Сохранить в архив Личного кабинета", key="btn_save_bs_to_lk", use_container_width=True):
                        save_client_report(
                            username=CURRENT_USER["username"], module_name="🥛 ЗЦМ и кормление телят",
                            report_title=f"Оптимизация рациона «Было → Стало» ({zcm1_cfg['name']}, {age_days} дн.)",
                            farm_name=st.session_state.get("zcm_active_sc_title", f"Группа {n_calves} гол. ({age_days} дн.)"),
                            adg_before=float(bs["adg_g"]), adg_after=float(shown_adg),
                            risk_before=float(bs["gi_max"]), risk_after=float(_gi_diar_max),
                            econ_effect_byn=float(d_eff), html_content=bs_html_doc,
                        )
                        st.toast("✅ Отчёт «Было → Стало» сохранён в ваш Личный кабинет!")

        # --- ОТКЛЮЧАЕМЫЙ БЛОК: ПАМЯТКА-КАЛЬКУЛЯТОР ДЛЯ КОРМОКУХНИ И ТЕЛЯТНИЦЫ ---
        if has_access("zcm_block_feedroom_memo"):
            with st.expander(next_blk("Памятка-калькулятор для кормокухни и телятницы (на 1 кормление)"), expanded=expand_all_zcm):
                st.caption(f"Расчёт точной загрузки на всю группу ({n_calves} гол., кратность выпойки: {feedings_day} раз/сут, объём на 1 голову: {vol_meal_L:.2f} л).")
                fk1, fk2, fk3, fk4 = st.columns(4)
                fk1.metric("1. Основа (молоко/вода) на 1 дачу", f"{r1['meal_milk_group_L']} л", f"По {vol_meal_L:.2f} л/гол")
                fk2.metric("2. Навеска сухого ЗЦМ на 1 дачу", f"{r1['meal_zcm_group_kg']} кг", f"Из расчёта {dose1_g} г/л")
                fk3.metric("3. Температура подогрева основы", f"+{r1['prep_temp_c']} °C", "Выход смеси: +39.5 °C")
                fk4.metric("4. Готовая смесь на группу", f"{r1['meal_mix_group_L']} л", f"За сутки: {round(r1['meal_mix_group_L']*feedings_day, 1)} л")
                st.markdown(
                    f"<div class='rec-callout'><b>Инструкция телятнице:</b> подогреть <b>{r1['meal_milk_group_L']} л</b> основы до <b>+{r1['prep_temp_c']} °C</b>, "
                    f"всыпать при перемешивании <b>{r1['meal_zcm_group_kg']} кг</b> сухого ЗЦМ «{zcm1_cfg['name']}» (получится <b>{r1['meal_mix_group_L']} л</b> смеси с СВ {r1['mix_dm_pct']}% / {r1['mix_brix']}% Brix) "
                    f"и выпоить при температуре <b>+38…+40 °C</b> (не ниже +37 °C).</div>",
                    unsafe_allow_html=True,
                )

        # --- ОТКЛЮЧАЕМЫЙ БЛОК: ПЕЧАТНЫЙ ПРОТОКОЛ КОНСУЛЬТАНТА С ЗАГРУЗКОЙ ЛОГОТИПА ---
        if has_access("zcm_func_print_report"):
            with st.expander(next_blk("Официальный протокол / рецепт консультанта для печати (с логотипом)"), expanded=expand_all_zcm):
                rp1, rp2 = st.columns([1.4, 1])
                farm_title = rp1.text_input("Наименование хозяйства / фермы для протокола:", value="СПК / МТФ (аудит кормления телят)", key="zcm_rep_farm")
                custom_logo_up = rp2.file_uploader("Загрузить логотип для шапки отчёта (PNG/JPG, необязательно)", type=["png", "jpg", "jpeg"], key="zcm_rep_logo")

                logo_b64 = ""
                if custom_logo_up is not None:
                    logo_b64 = base64.b64encode(custom_logo_up.getvalue()).decode("utf-8")
                else:
                    def_logo_p = Path(CURRENT_USER.get("sidebar_logo", "ЛогоДП.png"))
                    if def_logo_p.exists():
                        logo_b64 = base64.b64encode(def_logo_p.read_bytes()).decode("utf-8")

                logo_img_tag = f"<img src='data:image/png;base64,{logo_b64}' style='max-height:70px; margin-right:16px;'/>" if logo_b64 else ""
                report_html = (
                    "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'>"
                    f"<title>Протокол кормления телят — {farm_title}</title>"
                    "<style>body{font-family:Arial,sans-serif;color:#1f2937;margin:28px;line-height:1.45;}"
                    ".hdr{display:flex;align-items:center;border-bottom:3px solid #8b0000;padding-bottom:12px;margin-bottom:18px;}"
                    "h1{color:#8b0000;font-size:20px;margin:0;}h2{color:#8b0000;font-size:15px;margin-top:18px;border-bottom:1px solid #cbd5e1;padding-bottom:4px;}"
                    "table{width:100%;border-collapse:collapse;margin-top:8px;font-size:13px;}th,td{border:1px solid #cbd5e1;padding:7px 9px;text-align:left;}th{background:#f1f5f9;}"
                    ".box{background:#f8fafc;border-left:4px solid #16a34a;padding:10px 14px;margin-top:10px;font-size:13px;}@media print{.no-print{display:none;}}</style></head><body>"
                    "<div class='no-print' style='margin-bottom:14px;'><button onclick='window.print()' style='padding:8px 16px;background:#8b0000;color:#fff;border:none;border-radius:5px;cursor:pointer;font-weight:bold;'>🖨️ Распечатать или сохранить в PDF</button></div>"
                    f"<div class='hdr'>{logo_img_tag}<div><h1>ПРОТОКОЛ АУДИТА И РЕЦЕПТУРА ВЫПОЙКИ ТЕЛЯТ</h1><div>Хозяйство: <b>{farm_title}</b> | Специалист: <b>{CURRENT_USER.get('full_name', CURRENT_USER['username'])}</b></div></div></div>"
                    "<h2>1. Исходные параметры группы и режим выпойки</h2><table>"
                    f"<tr><td>Возраст / Живая масса</td><td>{age_days} дн. / {bw_kg:.1f} кг</td><td>Температура в телятнике</td><td>{temp_c} °C</td></tr>"
                    f"<tr><td>Поголовье / Период</td><td>{n_calves} гол. / {period_days} дн.</td><td>Режим выпойки</td><td>{feedings_day} раз/сут × {vol_meal_L:.2f} л</td></tr>"
                    f"<tr><td>Основа выпойки</td><td>{milk_grade_name} (СВ {milk_dm}%)</td><td>Продукт ЗЦМ и норма</td><td>{zcm1_cfg['name']} — <b>{dose1_g} г/л</b></td></tr>"
                    f"<tr><td>Стартерный комбикорм</td><td>{starter_kg_day:.2f} кг/сут ({starter_cfg['cp_pct']}% СП)</td><td>Электролит</td><td>{el_def.get('name', 'По настройке')} ({elec_g_L} г/л)</td></tr></table>"
                    "<h2>2. Питательность, общее сухое вещество (ПСВ) и безопасность</h2><table><tr><th>Показатель</th><th>Факт</th><th>Норма / Ориентир</th></tr>"
                    f"<tr><td>Концентрация СВ в смеси / Brix</td><td><b>{r1['mix_dm_pct']}% СВ</b> ({r1['mix_brix']}% Brix)</td><td>13.5 – {r1['max_safe_dm_pct']}% СВ</td></tr>"
                    f"<tr><td>Осмоляльность смеси</td><td><b>{r1['osmolality']} мОсм/кг</b></td><td>280 – {r1['max_safe_osm']:.0f} мОсм/кг</td></tr>"
                    f"<tr><td>Общее сухое вещество ПСВ (выпойка + стартер)</td><td><b>{r1['dmi_total_kg']} кг/сут</b> ({r1['dmi_pct_bw_fact']}% ЖМ)</td><td>{r1['dmi_req_kg']} кг/сут</td></tr>"
                    f"<tr><td>Обеспеченность энергией / протеином</td><td>{r1['me_pct']}% ОЭ / {r1['cp_pct']}% ПП</td><td>≥ 98% от потребности NASEM (2021)</td></tr>"
                    f"<tr><td>Прогноз с/с привеса / Риск диареи</td><td><b>{r1['pred_adg_g']:.0f} г/сут</b> / {r1['diarrhea_risk_pct']}%</td><td>Цель: {target_adg} г/сут / Риск ≤ 15%</td></tr>"
                    f"<tr><td>Готовность к отъёму</td><td colspan='2'>{r1['weaning_status']}</td></tr></table>"
                    f"<h2>3. Памятка для кормокухни (на 1 кормление на группу {n_calves} гол.) и экономика</h2><div class='box'>"
                    f"• Подогреть <b>{r1['meal_milk_group_L']} л</b> основы до <b>+{r1['prep_temp_c']} °C</b>, растворить <b>{r1['meal_zcm_group_kg']} кг</b> сухого ЗЦМ → выпоить <b>{r1['meal_mix_group_L']} л</b> смеси при +38…+40 °C.<br/>"
                    f"• Стоимость кормодня: <b>{r1['total_cost_day']:.2f} BYN/гол/сут</b> | Себестоимость 1 кг привеса: <b>{r1['cost_per_kg_gain']:.2f} BYN/кг</b> | Потребность в ЗЦМ на период: <b>{r1['zcm_kg_group_period']:.1f} кг</b>.</div></body></html>"
                )
                st.download_button(
                    "📥 Скачать официальный отчёт для печати / PDF (HTML с логотипом)",
                    data=report_html.encode("utf-8"),
                    file_name=f"Protokol_ZCM_{age_days}d.html",
                    mime="text/html",
                    type="primary",
                    use_container_width=True,
                )

        # --- ОТКЛЮЧАЕМЫЙ БЛОК: ПОШАГОВАЯ СХЕМА ВЫПОЙКИ И ОТЪЁМА ПО НЕДЕЛЯМ + ЭКОНОМИКА + ЛОГОТИП ---
        if has_access("zcm_block_weaning_schedule"):
            with st.expander(next_blk("Пошаговая программа выпойки и плавного отъёма по неделям (с экономикой)"), expanded=expand_all_zcm):
                ws1, ws2, ws3 = st.columns([1, 1, 1.3])
                wean_day_in = ws1.slider("Плановый возраст отъёма (дней)", 42, 75, 56, 7, key="zcm_wean_day")
                birth_bw_in = ws2.number_input("Масса при рождении (кг)", 28.0, 55.0, 41.0, 1.0, key="zcm_birth_bw")
                sched_logo_up = ws3.file_uploader("Логотип для бланка схемы (PNG/JPG, необязательно)", type=["png", "jpg", "jpeg"], key="zcm_sched_logo")

                sched = build_weekly_weaning_schedule(
                    wean_age_days=wean_day_in, bw_birth_kg=birth_bw_in, target_adg_g=float(r1["pred_adg_g"]),
                    milk_cfg=milk_cfg, zcm_cfg=zcm1_cfg, base_zcm_g_L=float(dose1_g),
                    starter_cfg=starter_cfg, econ_cfg=econ_cfg,
                )
                render_centered_table(pd.DataFrame(sched["rows"]))

                if has_access("zcm_tab_economy"):
                    em1, em2, em3, em4 = st.columns(4)
                    em1.metric("Масса к отъёму / Прирост", f"{sched['end_bw_kg']} кг", f"+{sched['total_gain_head_kg']} кг/гол")
                    em2.metric("Расход ЗЦМ за цикл", f"{sched['tot_zcm_head_kg']} кг/гол", f"Группа ({n_calves} гол): {sched['tot_zcm_group_kg']} кг")
                    em3.metric("Расход стартера за цикл", f"{sched['tot_st_head_kg']} кг/гол", f"Группа ({n_calves} гол): {sched['tot_st_group_kg']} кг")
                    em4.metric("Бюджет и себестоимость", f"{sched['tot_cost_head_byn']} BYN/гол", f"{sched['cost_per_kg_period']} BYN/кг привеса")

                sc_logo_b64 = ""
                if sched_logo_up is not None:
                    sc_logo_b64 = base64.b64encode(sched_logo_up.getvalue()).decode("utf-8")
                else:
                    p_def_l = Path(CURRENT_USER.get("sidebar_logo", "ЛогоДП.png"))
                    if p_def_l.exists():
                        sc_logo_b64 = base64.b64encode(p_def_l.read_bytes()).decode("utf-8")
                sc_logo_tag = f"<img src='data:image/png;base64,{sc_logo_b64}' style='max-height:64px; margin-right:14px;'/>" if sc_logo_b64 else ""
                trs_html = "".join(
                    f"<tr><td>{rw['Неделя (дни)']}</td><td>{rw['Живая масса (кг)']}</td><td><b>{rw['Режим выпойки']}</b></td>"
                    f"<td><b>{rw['Доза ЗЦМ (г/л | г/сут)']}</b></td><td>{rw['Стартер (кг/сут)']}</td><td>{rw['Регламент и контроль']}</td></tr>"
                    for rw in sched["rows"]
                )
                sched_html = (
                    "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'><title>Схема выпойки телят</title>"
                    "<style>body{font-family:Arial,sans-serif;margin:24px;color:#1f2937;} .hdr{display:flex;align-items:center;border-bottom:3px solid #8b0000;padding-bottom:10px;margin-bottom:14px;}"
                    "h1{color:#8b0000;font-size:18px;margin:0;} table{width:100%;border-collapse:collapse;font-size:12.5px;} th,td{border:1px solid #cbd5e1;padding:6px 8px;} th{background:#f1f5f9;}"
                    "@media print{.no-print{display:none;}}</style></head><body>"
                    "<div class='no-print' style='margin-bottom:10px;'><button onclick='window.print()' style='padding:7px 14px;background:#8b0000;color:#fff;border:none;border-radius:4px;font-weight:bold;cursor:pointer;'>🖨️ Печать схемы для телятника</button></div>"
                    f"<div class='hdr'>{sc_logo_tag}<div><h1>СХЕМА ВЫПОЙКИ И ОТЪЁМА ТЕЛЯТ (ОТЪЁМ В {wean_day_in} ДН.)</h1>"
                    f"<div>Продукт: <b>{zcm1_cfg['name']}</b> | Целевой привес: <b>{r1['pred_adg_g']:.0f} г/сут</b> | Затраты за цикл: <b>{sched['tot_cost_head_byn']} BYN/гол ({sched['cost_per_kg_period']} BYN/кг)</b></div></div></div>"
                    "<table><tr><th>Неделя</th><th>ЖМ (кг)</th><th>Режим выпойки</th><th>Норма ЗЦМ</th><th>Стартер</th><th>Регламент и контроль</th></tr>"
                    f"{trs_html}</table></body></html>"
                )
                st.download_button(
                    "📥 Скачать регламент выпойки по неделям для телятника (HTML / PDF с логотипом)",
                    data=sched_html.encode("utf-8"),
                    file_name=f"Shema_vypoiki_{wean_day_in}d.html",
                    mime="text/html",
                    use_container_width=True,
                )

        # --- ОТКЛЮЧАЕМЫЙ БЛОК: ЖУРНАЛ АУДИТОВ ХОЗЯЙСТВ («БЫЛО -> СТАЛО») ---
        if has_access("zcm_block_farm_history"):
            with st.expander(next_blk("Журнал аудитов хозяйств и сравнение визитов («Было → Стало»)"), expanded=expand_all_zcm):
                hist_path = Path("zcm_farm_audits.json")
                all_audits = json.loads(hist_path.read_text(encoding="utf-8")) if hist_path.exists() else []
                u_cur = CURRENT_USER["username"]
                r_cur = CURRENT_USER.get("role", "user")
                vis_audits = [a for a in all_audits if r_cur == "superadmin" or a.get("author") == u_cur]

                ha1, ha2 = st.columns([2, 1])
                audit_farm = ha1.text_input("Название хозяйства и примечание к визиту:", placeholder="СПК Восход — телятник №2 (после коррекции ЗЦМ)", key="zcm_hist_farm")
                if ha2.button("💾 Зафиксировать визит в журнал", use_container_width=True, key="zcm_hist_save"):
                    if audit_farm.strip():
                        from datetime import datetime
                        all_audits.append({
                            "id": f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{u_cur}",
                            "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
                            "author": u_cur,
                            "farm": audit_farm.strip(),
                            "age_days": age_days,
                            "zcm_name": zcm1_cfg["name"],
                            "dose_g_L": dose1_g,
                            "mix_dm_pct": r1["mix_dm_pct"],
                            "osmolality": r1["osmolality"],
                            "pred_adg_g": r1["pred_adg_g"],
                            "diarrhea_risk_pct": r1["diarrhea_risk_pct"],
                            "cost_per_kg_gain": r1["cost_per_kg_gain"],
                            "group_effect_byn": r1["total_combined_effect_byn"],
                        })
                        hist_path.write_text(json.dumps(all_audits, ensure_ascii=False, indent=2), encoding="utf-8")
                        st.session_state["last_save_msg"] = f"✅ Визит «{audit_farm.strip()}» сохранён в журнал аудитов!"
                        st.rerun()

                if len(vis_audits) >= 2:
                    labels_aud = [f"{a['date']} — {a['farm']} ({a['zcm_name']}, {a['dose_g_L']} г/л)" for a in vis_audits]
                    c_b1, c_b2 = st.columns(2)
                    idx_before = c_b1.selectbox("Визит «БЫЛО» (базовый):", range(len(vis_audits)), index=max(0, len(vis_audits) - 2), format_func=lambda i: labels_aud[i], key="zcm_cmp_b")
                    idx_after = c_b2.selectbox("Визит «СТАЛО» (контрольный):", range(len(vis_audits)), index=len(vis_audits) - 1, format_func=lambda i: labels_aud[i], key="zcm_cmp_a")
                    ab, aa = vis_audits[idx_before], vis_audits[idx_after]
                    cmp_df = pd.DataFrame([
                        {"Показатель аудита": "Продукт ЗЦМ и норма ввода", "Было": f"{ab['zcm_name']} ({ab['dose_g_L']} г/л)", "Стало": f"{aa['zcm_name']} ({aa['dose_g_L']} г/л)", "Динамика": "Обновлён рецепт"},
                        {"Показатель аудита": "Сухое вещество / Осмоляльность", "Было": f"{ab['mix_dm_pct']}% / {ab['osmolality']} мОсм", "Стало": f"{aa['mix_dm_pct']}% / {aa['osmolality']} мОсм", "Динамика": f"{round(aa['osmolality']-ab['osmolality'], 1):+.1f} мОсм"},
                        {"Показатель аудита": "Прогноз с/с привеса (г/сут)", "Было": f"{ab['pred_adg_g']:.0f} г/сут", "Стало": f"{aa['pred_adg_g']:.0f} г/сут", "Динамика": f"<b>{aa['pred_adg_g']-ab['pred_adg_g']:+.0f} г/сут</b>"},
                        {"Показатель аудита": "Интегральный риск диареи (%)", "Было": f"{ab['diarrhea_risk_pct']}%", "Стало": f"{aa['diarrhea_risk_pct']}%", "Динамика": f"<b>{round(aa['diarrhea_risk_pct']-ab['diarrhea_risk_pct'], 1):+.1f}%</b>"},
                        {"Показатель аудита": "Себестоимость 1 кг привеса (BYN)", "Было": f"{ab['cost_per_kg_gain']:.2f} BYN", "Стало": f"{aa['cost_per_kg_gain']:.2f} BYN", "Динамика": f"<b>{round(aa['cost_per_kg_gain']-ab['cost_per_kg_gain'], 2):+.2f} BYN</b>"},
                    ])
                    render_centered_table(cmp_df)
                elif vis_audits:
                    st.info("Сохраните второй визит (после корректировки рациона), чтобы сравнить динамику «Было → Стало».")

    if has_access("zcm_tab_economy"):
        t_idx += 1
        with created_tabs[t_idx]:
            e_rows = [
                {"Показатель": "Потребность в сухом ЗЦМ на 1 телёнка (г / сут)", zcm1_cfg["name"]: f"<b>{r1['zcm_g_day']:.1f} г/сут ({r1['zcm_kg_day']:.3f} кг)</b>"},
                {"Показатель": f"Суточная потребность в ЗЦМ на группу ({n_calves} гол.)", zcm1_cfg["name"]: f"<b>{r1['zcm_kg_group_day']:.2f} кг/сут</b>"},
                {"Показатель": f"Потребность в ЗЦМ за {period_days} дн. (фиксированная / с учётом роста)", zcm1_cfg["name"]: color_badge(f"{r1['zcm_kg_group_period']:.1f} кг / {r1['dyn_zcm_group_kg']:.1f} кг", "ok")},
                {"Показатель": f"Потребность в стартере за {period_days} дн. с учётом роста ЖМ (до {r1['dyn_end_bw_kg']} кг)", zcm1_cfg["name"]: f"<b>{r1['dyn_starter_group_kg']:.1f} кг</b>"},
                {"Показатель": "Стоимость кормодня на 1 телёнка (BYN / гол / сут)", zcm1_cfg["name"]: f"{r1['total_cost_day']:.2f} BYN/сут"},
                {"Показатель": f"Затраты на кормление группы за {period_days} дн. ({r1['total_cost_day']:.2f} × {n_calves} × {period_days})", zcm1_cfg["name"]: f"<b>{r1['total_cost_group_period']:.2f} BYN</b> (с учётом роста: {r1['dyn_cost_group_byn']:.2f} BYN)"},
                {"Показатель": "Конверсия сухого вещества (FCR) / Рентабельность прироста ЖМ", zcm1_cfg["name"]: color_badge(f"FCR: {r1.get('fcr_dm_kg_per_gain', 1.6):.2f} кг СВ/кг | Рентаб.: {r1.get('roi_gain_pct', 0):+.1f}%", "ok" if r1.get("roi_gain_pct", 0) >= 25 else ("warn" if r1.get("roi_gain_pct", 0) >= 0 else "bad"))},
                {"Показатель": "Себестоимость 1 кг привеса: ваш рацион vs пустое молоко", zcm1_cfg["name"]: color_badge(f"{r1['cost_per_kg_gain']:.2f} BYN/кг (против {r1['ctrl_cost_per_kg_gain']:.2f} BYN/кг)", "ok" if r1["cost_per_kg_gain"] <= r1["ctrl_cost_per_kg_gain"] else "warn")},
                {"Показатель": f"Эффект от ЗЦМ (экономия на себестоимости {r1['total_gain_group_kg']:.1f} кг привеса)", zcm1_cfg["name"]: color_badge(f"{r1['zcm_cost_saving_byn']:+.2f} BYN", "ok" if r1["zcm_cost_saving_byn"] >= 0 else "bad")},
                {"Показатель": f"Эффект от стартерного комбикорма за {period_days} дн.", zcm1_cfg["name"]: f"{r1['starter_effect_byn']:+.2f} BYN"},
                {"Показатель": "Чистый экономический результат электролита (экономия на неинфекционной осмотической диарее минус затраты на сухой порошок электролита)", zcm1_cfg["name"]: color_badge(f"{r1['elec_effect_byn']:+.2f} BYN", "ok" if r1["elec_effect_byn"] >= 0 else "warn")},
                {"Показатель": f"Суммарный экономический эффект (ЗЦМ + стартер + электролит)", zcm1_cfg["name"]: color_badge(f"{r1['total_combined_effect_byn']:+.2f} BYN", "ok" if r1["total_combined_effect_byn"] >= 0 else "bad")},
            ]
            if r2:
                v2_e = [
                    f"<b>{r2['zcm_g_day']:.1f} г/сут ({r2['zcm_kg_day']:.3f} кг)</b>",
                    f"<b>{r2['zcm_kg_group_day']:.2f} кг/сут</b>",
                    color_badge(f"{r2['zcm_kg_group_period']:.1f} кг / {r2['dyn_zcm_group_kg']:.1f} кг", "ok"),
                    f"<b>{r2['dyn_starter_group_kg']:.1f} кг</b>",
                    f"{r2['total_cost_day']:.2f} BYN/сут",
                    f"<b>{r2['total_cost_group_period']:.2f} BYN</b> (с учётом роста: {r2['dyn_cost_group_byn']:.2f} BYN)",
                    color_badge(f"{r2['cost_per_kg_gain']:.2f} BYN/кг (против {r2['ctrl_cost_per_kg_gain']:.2f} BYN/кг)", "ok" if r2["cost_per_kg_gain"] <= r2["ctrl_cost_per_kg_gain"] else "warn"),
                    color_badge(f"{r2['zcm_cost_saving_byn']:+.2f} BYN", "ok" if r2["zcm_cost_saving_byn"] >= 0 else "bad"),
                    f"{r2['starter_effect_byn']:+.2f} BYN",
                    f"{r2['elec_effect_byn']:+.2f} BYN",
                    color_badge(f"{r2['total_combined_effect_byn']:+.2f} BYN", "ok" if r2["total_combined_effect_byn"] >= 0 else "bad"),
                ]
                for rd, val in zip(e_rows, v2_e):
                    rd[zcm2_cfg["name"]] = val
            render_centered_table(pd.DataFrame(e_rows))
            if elec_g_L > 0 and r1["elec_effect_byn"] < 0:
                st.markdown(
                    f"<div class='block-banner-blue' style='margin-top:8px; font-weight:normal;'>"
                    f"<b>ℹ️ Пояснение по отрицательному значению ({r1['elec_effect_byn']:+.2f} BYN) для сухого порошка электролита:</b> "
                    f"в текущем сценарии телята здоровы, жары (&gt; +25 °C) и гиперосмоляльности (&gt; 450 мОсм/кг) нет, поэтому риск неинфекционной осмотической диареи и без электролита минимален. "
                    f"В таком режиме электролит работает только как мягкий стимулятор жажды, не окупаясь лечебной экономией. "
                    f"При жаре, перевозке, густой смеси или первых признаках диареи электролит предотвращает сгущение крови (Ht) и падёж, сразу выходя в <b>плюс (+BYN)</b>."
                    f"</div>",
                    unsafe_allow_html=True,
                )

            ec_col1, ec_col2 = st.columns(2)
            with ec_col1:
                x_names_ec = [zcm1_cfg["name"]] + ([zcm2_cfg["name"]] if r2 else [])
                fig_ec = go.Figure()
                fig_ec.add_trace(go.Bar(name="Исходное молоко", x=x_names_ec, y=[r1["cost_milk_day"]] + ([r2["cost_milk_day"]] if r2 else []), hovertemplate="<b>%{x}</b><br>Исходное молоко: <b>%{y:.2f} BYN/гол/сут</b><extra></extra>"))
                fig_ec.add_trace(go.Bar(name="Добавка ЗЦМ", x=x_names_ec, y=[r1["cost_zcm_day"]] + ([r2["cost_zcm_day"]] if r2 else []), hovertemplate="<b>%{x}</b><br>Добавка ЗЦМ: <b>%{y:.2f} BYN/гол/сут</b><extra></extra>"))
                fig_ec.add_trace(go.Bar(name="Стартер и электролит", x=x_names_ec, y=[r1["cost_starter_day"] + r1["cost_elec_day"]] + ([r2["cost_starter_day"] + r2["cost_elec_day"]] if r2 else []), hovertemplate="<b>%{x}</b><br>Стартер и электролит: <b>%{y:.2f} BYN/гол/сут</b><extra></extra>"))
                fig_ec.update_layout(title="Структура стоимости кормодня (BYN / гол / сут)", yaxis_title="BYN / гол / сут", barmode="stack", height=360)
                st.plotly_chart(fig_ec, use_container_width=True)

            with ec_col2:
                fig_ben = go.Figure()
                fig_ben.add_trace(go.Bar(
                    name="Без ЗЦМ (пустое молоко)", x=x_names_ec,
                    y=[r1["ctrl_cost_per_kg_gain"]] + ([r2["ctrl_cost_per_kg_gain"]] if r2 else []),
                    marker_color="#94a3b8",
                    hovertemplate="<b>%{x}</b><br>Себестоимость 1 кг привеса БЕЗ ЗЦМ: <b>%{y:.2f} BYN/кг</b><extra></extra>",
                ))
                fig_ben.add_trace(go.Bar(
                    name="С обогащением ЗЦМ", x=x_names_ec,
                    y=[r1["cost_per_kg_gain"]] + ([r2["cost_per_kg_gain"]] if r2 else []),
                    marker_color="#16a34a",
                    hovertemplate="<b>%{x}</b><br>Себестоимость 1 кг привеса С ЗЦМ: <b>%{y:.2f} BYN/кг</b><extra></extra>",
                ))
                fig_ben.update_layout(title="Сравнение себестоимости 1 кг привеса (BYN / кг)", yaxis_title="Себестоимость, BYN / кг привеса", barmode="group", height=360)
                st.plotly_chart(fig_ben, use_container_width=True)

            st.markdown(
                f"""
                <div class="rec-callout">
                <b>Научно-экономическое обоснование применения ЗЦМ, стартера и электролита для хозяйства:</b>
                <ul style="margin-top:6px; margin-bottom:0;">
                    <li><b>Снижение себестоимости 1 кг привеса и окупаемость:</b> обогащение молока ЗЦМ повышает концентрацию сухого вещества до оптимальных 13.5–15.0% без перегрузки сычуга лишней водой, увеличивая с/с привес с <b>{r1['ctrl_adg_g']:.0f} г/сут</b> до <b>{r1['pred_adg_g']:.0f} г/сут</b> (+{r1['extra_gain_group_kg']:.1f} кг живой массы по группе за {period_days} дн.) и снижая удельную стоимость 1 кг привеса с <b>{r1['ctrl_cost_per_kg_gain']:.2f}</b> до <b>{r1['cost_per_kg_gain']:.2f} BYN/кг</b> <i>(NASEM, 2021)</i>.</li>
                    <li><b>Эпигенетический эффект («метаболическое программирование»):</b> каждые дополнительные <b>+100 г/сут</b> среднесуточного привеса в первые 60 дней жизни обеспечивают <b>+850–1100 кг товарного молока</b> за первую лактацию будущей коровы <i>(Soberon et al., 2012, Journal of Dairy Science)</i>.</li>
                    <li><b>Раннее развитие рубца (стартерный комбикорм):</b> ферментация крахмала стартера до масляной кислоты (бутирата) стимулирует рост сосочков рубца и позволяет сократить молочный период на 7–14 дней без «послеотъёмной ямы» <i>(NASEM, 2021)</i>.</li>
                    <li><b>Профилактика обезвоживания и стимуляция питья (электролит):</b> выпойка изотонического электролита в отдельной тёплой воде через 2 часа после молока восполняет потери Na⁺/K⁺/Cl⁻, не нарушает образование сычужного сгустка и увеличивает суточное потребление воды на <b>+1.2–2.0 л/сут</b> <i>(Constable et al., 2009, J. Vet. Intern. Med.)</i>.</li>
                </ul>
                </div>
                """,
                unsafe_allow_html=True,
            )

    if has_access("zcm_tab_growth_phys"):
        t_idx += 1
        with created_tabs[t_idx]:
            days_g = np.arange(age_days, 91)
            fig_g = go.Figure()
            fig_g.add_trace(go.Scatter(x=days_g, y=[bw_kg + (r1["pred_adg_g"] / 1000.0) * (d - age_days) for d in days_g], mode="lines", name=zcm1_cfg["name"], line=dict(width=3), hovertemplate="Возраст: %{x} дн.<br>" + zcm1_cfg["name"] + ": <b>%{y:.1f} кг</b><extra></extra>"))
            if r2:
                fig_g.add_trace(go.Scatter(x=days_g, y=[bw_kg + (r2["pred_adg_g"] / 1000.0) * (d - age_days) for d in days_g], mode="lines", name=zcm2_cfg["name"], line=dict(width=3), hovertemplate="Возраст: %{x} дн.<br>" + zcm2_cfg["name"] + ": <b>%{y:.1f} кг</b><extra></extra>"))
            fig_g.add_trace(go.Scatter(x=days_g, y=[lin2020_ref_bw(d) for d in days_g], mode="lines", name="Эталон Lin et al. (2020)", line=dict(dash="dash", color="gray"), hovertemplate="Возраст: %{x} дн.<br>Эталон Lin et al. (2020): <b>%{y:.1f} кг</b><extra></extra>"))
            fig_g.update_layout(xaxis_title="Возраст, дней", yaxis_title="Живая масса, кг", height=380)
            st.plotly_chart(fig_g, use_container_width=True)

            st.subheader(f"Анатомо-физиологический паспорт телёнка (возраст {age_days} дн., масса {bw_kg:.1f} кг)")
            c_prof = db.get_pbpk_profile("pbpk_cattle_calves")
            abom_g = round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Abomasum", bw_kg) * 1000)
            rumen_g = round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Reticulorumen", bw_kg) * 1000)
            si_g = round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Small_Intestine", bw_kg) * 1000)
            li_g = round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Large_Intestine", bw_kg) * 1000)
            liver_g = round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Liver", bw_kg) * 1000)
            kidneys_g = round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Kidneys", bw_kg) * 1000)
            blood_L = round(db.calculate_organ_volume_L("pbpk_cattle_calves", "Blood", bw_kg), 2)
            co_lh = round(c_prof["systemic"]["Cardiac_Output_L_h_kg"]["mean"] * bw_kg, 1)
            hct_pct = c_prof["systemic"]["Hematocrit_pct"]["mean"]

            safe_meal_L = round(bw_kg * 0.085, 2)
            max_day_liquid_L = round(bw_kg * 0.18, 1)
            water_need_L = round(bw_kg * 0.10 + starter_kg_day * 3.5, 1)
            dehyd_5 = round(bw_kg * 0.05, 2)
            dehyd_8 = round(bw_kg * 0.08, 2)
            dehyd_10 = round(bw_kg * 0.10, 2)
            lct_now = 15 if age_days < 21 else 5
            cold_extra_mj = round(max(0, lct_now - temp_c) * 0.02 * (0.418 * ((0.94 * bw_kg) ** 0.75)), 2)

            if age_days <= 14:
                enzyme_fact = f"Активны только лактаза и химозин; секреция пепсина и амилазы < 20%. Безопасный лимит клетчатки в ЗЦМ: ≤ 0.8% (сейчас {zcm1_cfg.get('fiber_pct', 0.5)}%)."
            elif age_days <= 30:
                enzyme_fact = f"Переходная фаза: растёт активность панкреатической липазы и протеаз. Лимит клетчатки в ЗЦМ: ≤ 1.8% (сейчас {zcm1_cfg.get('fiber_pct', 0.5)}%)."
            else:
                enzyme_fact = f"Ферментная система тонкого кишечника и микрофлора рубца зрелые: допускается до 3.5% клетчатки в ЗЦМ и активное скармливание престартера."

            _hep_flow_lh = round(co_lh * 0.24, 1)
            _ren_flow_lh = round(co_lh * 0.16, 1)
            _gi_flow_lh = round(co_lh * 0.18, 1)
            _abom_rel_lim = round(bw_kg * (0.055 if "острая диарея" in health_state.lower() else 0.085) * min(1.08, max(0.90, (abom_g / max(10.0, bw_kg)) / 3.8)), 2)

            phys_passport = pd.DataFrame([
                {"Орган / Система (Источник)": "1. Сычуг и пищеводный жёлоб (Lin et al., 2020 — s007)", "Расчётный показатель": f"{abom_g} г (лимит 1 дачи: ≤ {_abom_rel_lim} л)", "Практический вывод для принятия решений": f"Аллометрический лимит разовой выпойки с учётом состояния: ≤ {_abom_rel_lim} л. При поении из открытого ведра или температуре смеси < 37 °C (сейчас +{mix_temp_in:.1f} °C) жёлоб смыкается неполностью и молоко сбрасывается в рубец."},
                {"Орган / Система (Источник)": "2. Рубец и сетка (Lin et al., 2020 — s007)", "Расчётный показатель": f"{rumen_g} г (зрелость {r1['rumen_dev_pct']:.0f}%)", "Практический вывод для принятия решений": f"Суточный лимит молочной смеси: до {max_day_liquid_L} л/сут (сверх него даётся только свободная вода и электролит). Готовность к отъёму наступает при поедании стартера ≥ 1.5 кг/сут 3 дня подряд."},
                {"Орган / Система (Источник)": "3. Тонкий кишечник и ферменты (s007 / NASEM)", "Расчётный показатель": f"{si_g} г | Усвояемость СП/жир: {r1['dig_cp_pct']}% / {r1['dig_fat_pct']}%", "Практический вывод для принятия решений": enzyme_fact},
                {"Орган / Система (Источник)": "4. Толстый кишечник и транзит белка (s007)", "Расчётный показатель": f"{li_g} г | Транзит белка: {r1['undig_cp_g_day']} г/сут", "Практический вывод для принятия решений": f"Непереваренный белок ({round(r1['undig_cp_g_day'] / max(20.0, bw_kg), 2)} г/кг ЖМ/сут, порог ≤ 0.31) и клетчатка попадают в ободочную кишку, провоцируя гнилостный токсикоз и диарею."},
                {"Орган / Система (Источник)": "5. Печень и портальный кровоток (PBPK s007/s010)", "Расчётный показатель": f"{liver_g} г | Кровоток печени: ~{_hep_flow_lh} л/ч", "Практический вывод для принятия решений": "Обеспечивает глюконеогенез и окисление жирных кислот. При дефиците ОЭ на холоде или грубых животных жирах ЗЦМ печёночный кровоток перегружается НЭЖК (риск стеатоза)."},
                {"Орган / Система (Источник)": "6. Почки и осмотическая экскреция (PBPK s007/s010)", "Расчётный показатель": f"{kidneys_g} г (кровоток ~{_ren_flow_lh} л/ч) | Вода: {r1['renal_water_need_L']} л/сут", "Практический вывод для принятия решений": f"При текущей осмоляльности смеси ({r1['osmolality']} мОсм/кг) почкам требуется минимум {r1['renal_water_need_L']} л/сут чистой тёплой воды для безопасного выведения ионов Na⁺ и Cl⁻."},
                {"Орган / Система (Источник)": "7. Кровь, ОЦК и гематокрит Ht (РВРК s007/s011; Constable)", "Расчётный показатель": f"ОЦК: {blood_L} л | Норма Ht: 28–38% (эталон РВРК {hct_pct:.1f}%) → Прогноз: {r1['proj_hematocrit_pct']}%", "Практический вывод для принятия решений": f"Прогноз Ht {r1['proj_hematocrit_pct']}% ({'норма 28–38%' if 28.0 <= r1['proj_hematocrit_pct'] <= 38.0 else 'СГУЩЕНИЕ КРОВИ!'}). При росте Ht > 38–42% кровь становится вязкой и плохо течёт в пробирку (дефицит плазмы: {r1['plasma_deficit_L']} л). Падение Ht < 28% (напр. 23%) — это анемия (проверка в Биохимии и ОАК)."},
                {"Орган / Система (Источник)": "8. Сердечный выброс и перфузия ЖКТ (PBPK s010)", "Расчётный показатель": f"СВ: {co_lh} л/ч | Кровоток ЖКТ: ~{_gi_flow_lh} л/ч", "Практический вывод для принятия решений": f"После выпойки перфузия слизистой кишечника возрастает на 35–40%. При температуре смеси +{mix_temp_in:.1f} °C {'кровоток оптимален' if mix_temp_in >= 37.5 else 'возникает спазм сосудов и падение всасывания'}."},
                {"Орган / Система (Источник)": "9. Терморегуляция и бурый жир (NASEM, 2021)", "Расчётный показатель": f"НКТ: +{lct_now} °C | Доп. расход ОЭ: {cold_extra_mj} МДж/сут", "Практический вывод для принятия решений": f"При температуре в телятнике {temp_c} °C телёнок тратит дополнительно {cold_extra_mj} МДж/сут на обогрев (эквивалент ~{round(cold_extra_mj / max(0.1, r1['me_per_L']), 2)} л готовой смеси в сутки)."},
                {"Орган / Система (Источник)": "10. Иммунный статус («иммунная яма» 14–35 дн.)", "Расчётный показатель": f"Возраст {age_days} дн. | Уязвимость к БРК: {r1['pathogen_suscept_pct']}%", "Практический вывод для принятия решений": "С 14-го по 35-й день колостральные IgG распадаются, а собственный иммунитет ещё формируется — критически важны покрытие ОЭ/ПП ≥ 98%, стабильность рецептуры и гигиена выпойки."},
                {"Орган / Система (Источник)": "11. Скелетная мускулатура и рост (PBPK s007 / NASEM)", "Расчётный показатель": f"Конверсия FCR: {r1.get('fcr_dm_kg_per_gain', 1.6):.2f} кг СВ/кг | Привес: {shown_adg:.0f} г/сут", "Практический вывод для принятия решений": f"Мышечная ткань (~38–42% ЖМ) усваивает переваримый протеин ({r1['cp_sup']}/{r1['cp_req']} г) только при достатке обменной энергии ({r1['me_pct']}%)."},
                {"Орган / Система (Источник)": "12. Фармакокинетический статус (мост PBPK / EUCAST)", "Расчётный показатель": f"Сорт молока: {milk_grade_name.split(' (')[0]}", "Практический вывод для принятия решений": "При выпойке несортовым или маститным молоком остатки АДВ вызывают дисбиоз рубца и селекцию резистентных штаммов E. coli; при лечении телёнка сроки ожидания рассчитывайте в модуле PBPK (профиль pbpk_cattle_calves)."},
            ])
            render_centered_table(phys_passport)

    # --- 4-Я ВКЛАДКА: ЕДИНОЕ УПРАВЛЕНЧЕСКОЕ ЗАКЛЮЧЕНИЕ И СВОДНЫЕ ВЫВОДЫ ---
    if has_access("zcm_tab_summary_conclusion"):
      t_idx += 1
      with created_tabs[t_idx]:
        st.subheader("📋 Сводное заключение и управленческие выводы по группе телят")

        # Если активна сборная возрастная группа (ОТ - ДО), оцениваем также старших телят в секции
        r_senior = None
        if is_group_age_range and age_max_d > age_min_d:
            bw_sen = round(lin2020_ref_bw(age_max_d), 1)
            st_sen = max(starter_kg_day, round(max(0.15, (age_max_d - 7) * 0.028), 2))
            r_senior = evaluate_zcm_ration(
                age_max_d, bw_sen, temp_c, target_adg, milk_cfg, zcm1_cfg, float(dose1_g),
                starter_cfg, st_sen, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg, health_state, _pbpk_phys_dict
            )

        if r1["diarrhea_risk_pct"] <= 15.0 and shown_adg >= target_adg * 0.96 and 13.5 <= r1["mix_dm_pct"] <= r1["max_safe_dm_pct"]:
            st.markdown("<div class='block-banner-green'>🟢 ОБЩИЙ ВЕРДИКТ: Рацион и режим выпойки сбалансированы, безопасны и обеспечивают достижение целевого привеса.</div>", unsafe_allow_html=True)
        elif r1["diarrhea_risk_pct"] > 30.0 or shown_adg < target_adg * 0.85:
            st.markdown("<div class='block-banner-amber'>🔴 ОБЩИЙ ВЕРДИКТ: Выявлены критические риски для здоровья или сильный недобор привеса — требуется немедленная коррекция по плану ниже.</div>", unsafe_allow_html=True)
        else:
            st.markdown("<div class='block-banner-blue'>🟡 ОБЩИЙ ВЕРДИКТ: Рацион рабочий, но имеются резервы повышения сохранности, привеса и прибыли (см. рекомендации ниже).</div>", unsafe_allow_html=True)

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Ожидаемый с/с привеса", f"{shown_adg:.0f} г/сут", f"Цель: {target_adg} г/сут")
        c2.metric("Конверсия корма (FCR)", f"{r1.get('fcr_dm_kg_per_gain', 1.6):.2f} кг СВ/кг", f"Рентаб. прироста: {r1.get('roi_gain_pct', 0):+.0f}%")
        c3.metric("Сохранность / Риск ЖКТ", f"{r1['expected_herd_survival_pct']:.1f}%", f"Риск ЖКТ: {_gi_diar_max:.1f}%")
        c4.metric(f"Чистый эффект ({n_calves} гол.)", f"{fmt_num(eff_byn, 0)} BYN", f"Себест.: {r1['cost_per_kg_gain']:.2f} BYN/кг")

        if is_group_age_range and r_senior is not None:
            st.markdown("#### 👥 Анализ неоднородности возрастной группы (ОТ — ДО)")
            grp_df = pd.DataFrame([
                {
                    "Подгруппа в секции": f"Младшие телята ({age_min_d} дн., ЖМ {bw_kg:.1f} кг — база безопасности)",
                    "Покрытие ОЭ / ПП": f"{r1['me_pct']}% / {r1['cp_pct']}%",
                    "Реальный привес": f"<b>{shown_adg:.0f} г/сут</b>",
                    "Риск диареи ЖКТ": color_badge(f"{_gi_diar_max:.1f}%", "ok" if _gi_diar_max <= 15 else ("warn" if _gi_diar_max <= 30 else "bad")),
                    "Технологический вывод": "Порог сычуга, СВ и переваримость белка настроены под эту группу.",
                },
                {
                    "Подгруппа в секции": f"Старшие телята ({age_max_d} дн., ЖМ {round(lin2020_ref_bw(age_max_d), 1)} кг)",
                    "Покрытие ОЭ / ПП": f"{r_senior['me_pct']}% / {r_senior['cp_pct']}%",
                    "Реальный привес": f"<b>{r_senior.get('effective_adg_g', r_senior['pred_adg_g']):.0f} г/сут</b>",
                    "Риск диареи ЖКТ": color_badge(f"{r_senior['diarrhea_risk_pct']:.1f}%", "ok" if r_senior["diarrhea_risk_pct"] <= 15 else "warn"),
                    "Технологический вывод": f"Недобор энергии на общей выпойке старшие компенсируют стартером (≥ {max(starter_kg_day, round((age_max_d - 7) * 0.028, 2)):.2f} кг/сут)." + (" ⚠️ Разбежка > 14 дн. — разделите секцию!" if age_spread > 14 else ""),
                },
            ])
            render_centered_table(grp_df)

        st.markdown("#### 🎯 Контрольные точки и цели выращивания (1–60 дней) + Лабораторный контроль")
        goals_df = pd.DataFrame([
            {
                "Возраст / Этап": "2–7 дн. (Колостральный старт)",
                "Зоотехническая цель (NASEM / Soberon)": f"Выпойка ≥ 10% ЖМ качественного молозива (≥ 22% Brix); ЖМ ~{lin2020_ref_bw(7):.1f} кг; привес ≥ 600–700 г/сут.",
                "Инструмент контроля на МТФ и в лаборатории": "Рефрактометр сыворотки крови (цель: ≥ 8.4% Brix или общий белок ≥ 55 г/л) + ИФА на общие и специфические IgG (Godden et al., 2019).",
            },
            {
                "Возраст / Этап": "14–35 дн. («Иммунная яма»)",
                "Зоотехническая цель (NASEM / Soberon)": f"Плавный рост без срыва ЖКТ; ЖМ к 35 дн. ~{lin2020_ref_bw(35):.1f} кг; защита от БРК; свободный доступ к воде и престартеру.",
                "Инструмент контроля на МТФ и в лаборатории": "Контроль Ht (норма 28–38%; при > 40% кровь густая и плохо идёт в пробирку → скрытое обезвоживание!) + Биохимия крови (альбумин, мочевина, глюкоза, АСТ).",
            },
            {
                "Возраст / Этап": "42–56 дн. (Подготовка к отъёму)",
                "Зоотехническая цель (NASEM / Soberon)": f"Поедание стартера ≥ 1.5 кг/сут 3 дня подряд (NASEM, 2021); развитые сосочки рубца; привес ≥ 800–900 г/сут.",
                "Инструмент контроля на МТФ и в лаборатории": "Биохимия крови (бета-гидроксибутират БГМК как маркер зрелости стенки рубца, Ca/P, Fe/Cu при подозрении на анемию Ht < 28%).",
            },
            {
                "Возраст / Этап": "60 дн. (Итог молочного периода)",
                "Зоотехническая цель (NASEM / Soberon)": f"Удвоение массы при рождении (~80–85 кг при с/с привесе ≥ 750–800 г/сут) → +850…+1 100 кг молока в 1-ю лактацию (Soberon et al., 2012).",
                "Инструмент контроля на МТФ и в лаборатории": "Контрольное взвешивание группы + итоговая сверка фактических привесов и конверсии корма (FCR норма 1.45–1.80 кг СВ/кг).",
            },
        ])
        render_centered_table(goals_df)

        st.markdown("#### 1. Главные выводы по текущему рациону и рискам")
        sum_bullets = [
            f"<b>Питательность и рост:</b> смесь ({feedings_day} × {vol_meal_L:.2f} л, {zcm1_cfg['name']} {dose1_g} г/л) + стартер ({starter_kg_day:.2f} кг/сут) покрывают <b>{r1['me_pct']}% ОЭ</b> и <b>{r1['cp_pct']}% ПП</b>, обеспечивая ожидаемый привес <b>{shown_adg:.0f} г/сут</b> (потенциал здорового: {r1['pred_adg_g']:.0f} г/сут) при конверсии <b>{r1.get('fcr_dm_kg_per_gain', 1.6):.2f} кг СВ/кг привеса</b>.",
            f"<b>Физиологическая безопасность и PBPK:</b> сухое вещество смеси <b>{r1['mix_dm_pct']}% СВ</b> ({r1['mix_brix']}% Brix), осмоляльность <b>{r1['osmolality']} мОсм/кг</b> (лимит ≤ {r1['max_safe_osm']:.0f}), прогноз гематокрита <b>Ht {r1['proj_hematocrit_pct']}%</b> (норма {r1['pbpk_base_ht']}%), обязательная потребность в свободной воде: <b>{r1['renal_water_need_L']} л/гол/сут</b>.",
            f"<b>Клинические риски и сохранность:</b> {r1['risk_summary_text']}. Ожидаемая сохранность группы: <b>{r1['expected_herd_survival_pct']}%</b> (прогноз заболевших: ~{r1['expected_sick_calves']} из {n_calves} гол., ветзатраты: <b>{r1['vet_cost_group_byn']:.2f} BYN</b>).",
            f"<b>Экономика группы ({n_calves} гол., {period_days} дн.):</b> стоимость кормодня <b>{r1['total_cost_day']:.2f} BYN/гол/сут</b>, себестоимость 1 кг привеса <b>{r1['cost_per_kg_gain']:.2f} BYN/кг</b>, итоговый чистый эффект с учётом здоровья и падежа: <b>{eff_byn:+.2f} BYN</b>.",
        ]
        st.markdown("<div class='rec-callout'><ul style='margin:0; padding-left:18px;'>" + "".join(f"<li style='margin-bottom:6px;'>{b}</li>" for b in sum_bullets) + "</ul></div>", unsafe_allow_html=True)

        st.markdown("#### 2. Конкретные действия и регламент для кормокухни и фермы")
        if "actions_list" in locals() and actions_list:
            st.markdown("<div style='background:#ffffff; border:1px solid #cbd5e1; border-radius:8px; padding:14px 18px;'><ul style='margin:0; padding-left:18px;'>" + "".join(f"<li style='margin-bottom:6px;'>{a}</li>" for a in actions_list) + "</ul></div>", unsafe_allow_html=True)
        st.markdown(
            f"<div class='block-banner-green' style='margin-top:10px; font-weight:normal;'><b>🧑‍🍳 Загрузка кормокухни на 1 выпойку ({n_calves} гол.):</b> "
            f"подогреть <b>{r1['meal_milk_group_L']} л</b> молока до <b>+{r1['prep_temp_c']} °C</b>, растворить <b>{r1['meal_zcm_group_kg']} кг</b> ЗЦМ «{zcm1_cfg['name']}» ({dose1_g} г/л) → раздать <b>{r1['meal_mix_group_L']} л</b> смеси при температуре <b>+38…+40 °C</b>.<br/>"
            f"<b>✅ Чек-лист контроля на МТФ:</b> 1) Рефрактометр смеси перед раздачей: <b>{r1['mix_brix']}% Brix</b> (±0.3%); "
            f"2) Температура в последнем ведре секции: <b>≥ +37.5 °C</b>; 3) Санация сосковых поилок сразу после выпойки; "
            f"4) Свободная чистая вода: <b>{r1['renal_water_need_L']} л/гол/сут</b>.</div>",
            unsafe_allow_html=True,
        )

    st.session_state["zcm_persist_state"] = {k: st.session_state[k] for k in _ZCM_PERSIST_KEYS if k in st.session_state}

    with st.sidebar:
        st.markdown("---")
        _pa_ev_chk = _pa["eval"] if _pa else None
        _pa_adg_chk = _pa_ev_chk.get("effective_adg_g", _pa_ev_chk["pred_adg_g"]) if _pa_ev_chk else shown_adg
        _pa_eff_chk = _pa_ev_chk.get("net_combined_effect_byn", _pa_ev_chk["total_combined_effect_byn"]) if _pa_ev_chk else eff_byn
        _cur_is_already_optimal = (
            shown_adg >= target_adg * 0.97
            and _gi_diar_max <= 15.0
            and 13.5 <= r1["mix_dm_pct"] <= r1["max_safe_dm_pct"]
            and r1["osmolality"] <= r1["max_safe_osm"]
        )
        _pa_improves = (
            _pa is not None
            and not _cur_is_already_optimal
            and (_pa_adg_chk > shown_adg + 10 or _pa["gi_max"] < _gi_diar_max - 2.0 or _pa_eff_chk > eff_byn + 20.0)
            and (_pa["feedings"] != feedings_day or abs(_pa["vol_meal"] - vol_meal_L) > 0.05 or _pa["zcm_g_L"] != dose1_g or _pa["starter_kg"] > starter_kg_day)
        )
        if _cur_is_already_optimal and "zcm_before_opt_snapshot" not in st.session_state:
            st.markdown("<div class='rec-callout' style='font-size:0.83rem; padding:8px 10px;'>✅ <b>Текущий рацион уже оптимален:</b> цель привеса и безопасность ЖКТ выполнены.</div>", unsafe_allow_html=True)
        elif _pa_improves:
            if st.button(f"✨ Применить оптимальный режим\n({_pa['feedings']} × {_pa['vol_meal']:.2f} л, {_pa['zcm_g_L']} г/л ЗЦМ)", use_container_width=True, key="sb_btn_apply_path_a"):
                st.session_state["zcm_before_opt_snapshot"] = {
                    "zcm_name": zcm1_cfg["name"],
                    "feedings": feedings_day,
                    "vol_meal": vol_meal_L,
                    "base_milk_L_day": r1["base_milk_L_day"],
                    "milk_group_L": r1["base_milk_L_group_period"],
                    "daily_mix_L": r1["daily_mix_L"],
                    "dose_g_L": dose1_g,
                    "zcm_g_day": r1["zcm_g_day"],
                    "zcm_group_kg": r1["zcm_kg_group_period"],
                    "starter_kg": starter_kg_day,
                    "elec_g_L": elec_g_L,
                    "mix_dm_pct": r1["mix_dm_pct"],
                    "mix_brix": r1["mix_brix"],
                    "osmolality": r1["osmolality"],
                    "dig_cp_pct": r1["dig_cp_pct"],
                    "me_sup": r1["me_sup"],
                    "me_pct": r1["me_pct"],
                    "cp_sup": r1["cp_sup"],
                    "cp_pct": r1["cp_pct"],
                    "pot_adg_g": r1["pred_adg_g"],
                    "adg_g": shown_adg,
                    "risk_text": r1["risk_summary_text"],
                    "diarrhea_risk_pct": r1["diarrhea_risk_pct"],
                    "gi_max": _gi_diar_max,
                    "path_pct": r1["pathogen_suscept_pct"],
                    "survival_pct": r1["expected_herd_survival_pct"],
                    "sick_calves": r1["expected_sick_calves"],
                    "milk_loss_1lact": r1["first_lact_milk_loss_kg"],
                    "cost_day": r1["total_cost_day"],
                    "cost_group_byn": r1["total_cost_group_period"],
                    "cost_kg": r1["cost_per_kg_gain"],
                    "vet_byn": r1["vet_cost_group_byn"],
                    "net_eff_byn": eff_byn,
                }
                st.session_state["_pending_zcm_path_a"] = {
                    "zcm_fday": _pa["feedings"],
                    "zcm_vmeal": _pa["vol_meal"],
                    "opt1_g": _pa["zcm_g_L"],
                    "zcm_st_kg": _pa["starter_kg"],
                    "reason1": f"Оптимальная норма по комплексному режиму «Путь А»: <b>{_pa['zcm_g_L']} г/л</b> при выпойке <b>{_pa['feedings']} × {_pa['vol_meal']:.2f} л</b>.",
                    "zcm_opt_done": True,
                }
                st.rerun()

        if "zcm_before_opt_snapshot" in st.session_state:
            if st.button("↩️ Вернуть исходные данные (до оптимизации)", use_container_width=True, key="sb_btn_revert_opt"):
                _rev = st.session_state.pop("zcm_before_opt_snapshot")
                st.session_state["_pending_zcm_path_a"] = {
                    "zcm_fday": _rev["feedings"],
                    "zcm_vmeal": _rev["vol_meal"],
                    "opt1_g": _rev["dose_g_L"],
                    "zcm_st_kg": _rev["starter_kg"],
                    "zcm_opt_done": True,
                }
                st.rerun()

        if has_access("zcm_func_biochem_bridge") and has_access("mod_biochem"):
            if st.button("🩸 Передать прогноз в Биохимию", use_container_width=True, key="sb_btn_zcm_to_biochem"):
                st.session_state["zcm_biochem_payload"] = {
                    "age_days": age_days,
                    "bw_kg": bw_kg,
                    "temp_c": temp_c,
                    "zcm_name": zcm1_cfg["name"],
                    "dose_g_L": dose1_g,
                    "milk_grade": milk_grade_name,
                    "starter_kg": starter_kg_day,
                    "mix_dm_pct": r1["mix_dm_pct"],
                    "osmolality": r1["osmolality"],
                    "me_pct": r1["me_pct"],
                    "cp_pct": r1["cp_pct"],
                    "undig_cp_g_day": r1["undig_cp_g_day"],
                    "pred_adg_g": r1.get("effective_adg_g", r1["pred_adg_g"]),
                    "syndromes_map": dict(r1["syndromes_map"]),
                }
                st.session_state["force_nav_section"] = "🩸 Биохимия крови КРС"
                st.rerun()

        if has_access("zcm_func_fb_bridge") and has_access("mod_feed_budget"):
            if st.button("🌾 Передать нормы в Кормовой бюджет", use_container_width=True, key="sb_btn_zcm_to_fb"):
                st.session_state["zcm_to_feed_budget_payload"] = {
                    "n_calves": int(n_calves),
                    "zcm_name": zcm1_cfg["name"],
                    "zcm_kg_day_head": r1["zcm_kg_day"],
                    "zcm_price_kg": float(zcm1_cfg["price_byn_kg"]),
                    "milk_L_day_head": r1["base_milk_L_day"],
                    "starter_kg_day_head": float(starter_kg_day),
                    "starter_price_kg": float(p_st),
                }
                st.session_state["force_nav_section"] = "🌾 Кормовой бюджет стада"
                st.rerun()

        if st.button("🧹 Сбросить все данные ЗЦМ", use_container_width=True, key="sb_btn_reset_all_zcm"):
            for _rk_del in _ZCM_PERSIST_KEYS + ["zcm_persist_state", "full_opt_res", "zcm_before_opt_snapshot"]:
                st.session_state.pop(_rk_del, None)
            st.rerun()

    if has_access("zcm_block_ai_validator"):
        _val_issues: list[str] = []
        _val_ok: list[str] = []

        if r1["me_pct"] < 95.0 or r1["cp_pct"] < 95.0:
            _val_issues.append(f"Дефицит питания по NASEM (2021): ОЭ {r1['me_pct']}%, ПП {r1['cp_pct']}% — расчётный привес ограничен до {shown_adg:.0f} г/сут.")
        else:
            _val_ok.append(f"Покрытие потребностей в энергии ({r1['me_pct']}%) и белке ({r1['cp_pct']}%) соответствует целевому привесу {target_adg} г/сут.")

        if r1["mix_dm_pct"] > r1["max_safe_dm_pct"] or r1["mix_dm_pct"] < 12.5:
            _val_issues.append(f"Концентрация СВ смеси ({r1['mix_dm_pct']}%) вышла за безопасный коридор 13.5–{r1['max_safe_dm_pct']}% СВ.")
        else:
            _val_ok.append(f"Сухое вещество смеси ({r1['mix_dm_pct']}%) и осмоляльность ({r1['osmolality']} мОсм/кг) в пределах физиологической нормы.")

        if r1["osmolality"] > r1["max_safe_osm"] or r1["osmolality"] < 280.0:
            _val_issues.append(f"Осмоляльность смеси ({r1['osmolality']} мОсм/кг) вне безопасного диапазона 280–{r1['max_safe_osm']:.0f} мОсм/кг.")

        _undig_kg_bw = r1["undig_cp_g_day"] / max(20.0, bw_kg)
        _putref_val = r1["syndromes_map"].get("4. Гнилостная диарея и аммиачный токсикоз", 0.0)
        if _undig_kg_bw <= 0.31 and _putref_val > 15.0:
            _val_issues.append(f"Требует проверки: транзит белка низкий ({_undig_kg_bw:.2f} г/кг ЖМ), но риск гнилостной диареи {_putref_val:.1f}% (> 15%).")
        else:
            _val_ok.append(f"Согласованность транзита белка ({r1['undig_cp_g_day']} г/сут = {_undig_kg_bw:.2f} г/кг ЖМ) и риска гнилостной диареи ({_putref_val:.1f}%) подтверждена.")

        _abom_lim = round(bw_kg * 0.085, 2)
        if vol_meal_L > _abom_lim:
            _val_issues.append(f"Разовая выпойка ({vol_meal_L:.2f} л) превышает ёмкость сычуга (≤ {_abom_lim} л) — высокий риск заброса в рубец.")

        if not _val_issues:
            _v_banner_cls = "rec-callout"
            _v_head = "🟢 Валидация расчётов пройдена: все формулы, физиологические пороги и прогнозы согласованы."
            _v_body = " • ".join(_val_ok)
        else:
            _v_banner_cls = "block-banner-amber"
            _v_head = f"🟡 Перекрёстный аудит выявил {len(_val_issues)} пограничных/критических замечаний:"
            _v_body = "<br/>".join(f"• {x}" for x in _val_issues)

        st.markdown(
            f"<div class='{_v_banner_cls}' style='margin-top:16px; font-weight:normal;'>"
            f"<div style='font-weight:700; margin-bottom:4px;'>{_v_head}</div>"
            f"<div style='font-size:0.86rem; line-height:1.45;'>{nbsp_units(_v_body)}</div></div>",
            unsafe_allow_html=True,
        )

        _all_12_syns_str = "; ".join(
            f"{k}: {v:.1f}%" for k, v in sorted(r1["syndromes_map"].items(), key=lambda x: -x[1])
        )
        _clean_reason1 = _re_fmt.sub(r"<[^>]+>", "", str(st.session_state.get("reason1", "")))
        _clean_actions = " | ".join(_re_fmt.sub(r"<[^>]+>", "", a) for a in actions_list) if "actions_list" in locals() else ""

        _ai_audit_prompt = (
            "РОЛЬ: Ты — независимый эксперт-верификатор по нутрициологии, клинической патофизиологии и экономике выращивания телят (стандарты NASEM 2021, McGuirk 2015, Constable 2009, Lin et al. 2020, Soberon et al. 2012).\n"
            "ЗАДАЧА: Проведи полный перекрёстный аудит расчёта и рекомендаций программы. Проверь: 1) нет ли противоречий между входными данными и расчётным привесом (потенциальным и с учётом здоровья); "
            "2) физиологически ли обоснованы все 12 клинических синдромов, риск диареи ЖКТ и восприимчивость к БРК; 3) безопасны ли сухое вещество, осмоляльность и разовый/суточный объём выпойки (ёмкость сычуга 8.5% ЖМ, суточный лимит 18% ЖМ); "
            "4) оптимальны ли предложенные программой пути повышения эффективности (Путь А и Путь Б) и корректны ли расчёты экономики группы. Дай чёткий вердикт: что верно, а что требует доработки.\n\n"
            f"1. ЖИВОТНОЕ, МОЛОЗИВО И СРЕДА:\n"
            f"- Возраст: {age_days} дн., ЖМ: {bw_kg:.1f} кг (эталон Lin et al. 2020: {ref_bw} кг), состояние: «{health_state}».\n"
            f"- Микроклимат и площадка: t в телятнике {temp_c} °C (НКТ +{lct_val} °C), биозащита: «{bio_label if has_access('zcm_func_biosecurity') else 'Стандарт'}» (множитель ×{bio_mult_val:.2f}).\n"
            f"- Молозиво (0–3 дн.): {col_brix}% Brix, выпойка {col_vol} л в первые 2 ч. Целевой с/с привес: {target_adg} г/сут.\n\n"
            f"2. ПОЛНЫЙ СОСТАВ РАЦИОНА И ЦЕНЫ:\n"
            f"- Молоко-основа: «{milk_grade_name}» (СВ {milk_dm}%, жир {milk_fat}%, белок {milk_prot}%, лактоза {milk_lact}%, товарное={m_grade['is_market']}), цена: {p_mkt if m_grade['is_market'] else p_low} BYN/л.\n"
            f"- Режим выпойки молочной смеси: {feedings_day} раз/сут × {vol_meal_L:.2f} л (базовое молоко {r1['base_milk_L_day']} л/сут → готовая молочная смесь {r1['daily_mix_L']} л/сут; лимит сычуга за 1 дачу: ≤ {round(bw_kg * 0.085, 2)} л, суточный лимит молочной смеси: ≤ {round(bw_kg * 0.18, 2)} л; свободная вода и водный электролит через 2 ч даются сверх этого объёма и не перегружают сычуг).\n"
            f"- ЗЦМ: «{zcm1_cfg['name']}» | Белок: {zcm1_cfg.get('protein_breakdown_str') or zcm1_cfg['prot_src']} | Жир: {zcm1_cfg.get('fat_breakdown_str') or zcm1_cfg['fat_src']} | "
            f"Состав: СП {zcm1_cfg['cp_pct']}%, жир {zcm1_cfg['fat_pct']}%, лактоза {zcm1_cfg['lactose_pct']}%, зола {zcm1_cfg['ash_pct']}%, клетчатка {zcm1_cfg.get('fiber_pct', 0.5)}%, СВ {zcm1_cfg['dm_pct']}%, цена {zcm1_cfg['price_byn_kg']} BYN/кг. Фактическая доза ввода: {dose1_g} г/л ({r1['zcm_g_day']} г/сут).\n"
            f"- Стартер: {starter_kg_day:.2f} кг/сут ({starter_cfg['cp_pct']}% СП, {starter_cfg['me_mj_kg']} МДж ОЭ/кг, цена {p_st} BYN/кг).\n"
            f"- Электролит: «{el_def.get('name', 'Не добавлять')}», доза {elec_g_L} г/л ({'в ' + str(el_def.get('water_vol_L', 1.5)) + ' л отдельной воды, осмоляльность р-ра ' + str(r1['elec_water_osm']) + ' мОсм/кг' if r1['elec_in_water'] else 'в молоке'}).\n\n"
            f"3. РАСЧЁТНЫЕ ПОКАЗАТЕЛИ БАЛАНСА И ФИЗИОЛОГИИ:\n"
            f"- СВ смеси: {r1['mix_dm_pct']}% (лимит ≤ {r1['max_safe_dm_pct']}%), Brix {r1['mix_brix']}%, осмоляльность смеси: {r1['osmolality']} мОсм/кг (лимит ≤ {r1['max_safe_osm']:.0f}).\n"
            f"- Общее сухое вещество ПСВ (выпойка + стартер): {r1['dmi_total_kg']} / {r1['dmi_req_kg']} кг СВ ({r1['dmi_pct_bw_fact']}% ЖМ), доля стартера в СВ: {r1['starter_share_dmi_pct']}% ({r1['weaning_status']}).\n"
            f"- Усвояемость белка / жира смеси: {r1['dig_cp_pct']}% / {r1['dig_fat_pct']}%, транзит непереваренного белка: {r1['undig_cp_g_day']} г/сут ({_undig_kg_bw:.2f} г/кг ЖМ).\n"
            f"- Покрытие ОЭ (поддержание + рост): {r1['me_sup']} / {r1['me_req']} МДж ({r1['me_pct']}%), покрытие ПП: {r1['cp_sup']} / {r1['cp_req']} г ({r1['cp_pct']}%), лимитирующий фактор: {r1['lim_factor']}.\n"
            f"- Потенциальный привес здорового: {r1['pred_adg_g']:.0f} г/сут (контроль без ЗЦМ: {r1['ctrl_adg_g']:.0f} г/сут); ожидаемый привес с учётом болезней: {shown_adg:.0f} г/сут (потери от патологий: −{r1['adg_loss_g_day']:.0f} г/сут).\n"
            f"- Все 12 клинических синдромов: {_all_12_syns_str}.\n"
            f"- Уязвимость к вторичным патогенам (БРК/ЖКТ): {r1['pathogen_suscept_pct']}%, ожидаемая сохранность: {r1['expected_herd_survival_pct']}% (летальность {r1['mortality_risk_pct']}%), недобор молока за 1-ю лактацию: −{r1['first_lact_milk_loss_kg']:.0f} кг/гол.\n\n"
            f"4. ЭКОНОМИКА ГРУППЫ ({n_calves} гол., период {period_days} дн., цена живой массы {p_live} BYN/кг):\n"
            f"- Стоимость кормодня: {r1['total_cost_day']:.2f} BYN/гол/сут | Себестоимость 1 кг привеса: {r1['cost_per_kg_gain']:.2f} BYN/кг (без ЗЦМ: {r1['ctrl_cost_per_kg_gain']:.2f} BYN/кг).\n"
            f"- Ожидается заболевших: ~{r1['expected_sick_calves']} гол. | Ветзатраты группы: {r1['vet_cost_group_byn']:.2f} BYN | Валовой эффект кормов: {r1['total_combined_effect_byn']:+.2f} BYN | Чистый эффект с учётом потерь от болезней и падежа: {eff_byn:+.2f} BYN.\n\n"
            f"5. СФОРМИРОВАННЫЕ ПРОГРАММОЙ РЕКОМЕНДАЦИИ И ПУТИ ОПТИМИЗАЦИИ:\n"
            f"- Автоподбор дозы ЗЦМ (Блок 2): {st.session_state.get('opt1_g', dose1_g)} г/л — {_clean_reason1}\n"
            f"- План коррекции и пути достижения цели (Блок 5): {_clean_actions}"
        )
        with st.expander("🤖 Промпт-пакет для независимой перепроверки расчёта в нейросети (нажмите, чтобы скопировать)", expanded=False):
            st.caption("Скопируйте этот структурированный отчёт в любую нейросеть (или подключите API) для независимого второго мнения по текущему расчёту:")
            st.code(_ai_audit_prompt, language="text")

    render_zcm_abbreviations_footer()

REGULATORS_PBPK = {"ЕАЭС (ТР ТС 021/2011)": "EAEU", "Евросоюз (EU 37/2010)": "EU", "Codex Alimentarius": "CODEX", "США (FDA 21 CFR 556)": "USA", "Консервативный порог 0.01 ppm": "DEFAULT"}
ROUTES_PBPK = {"в/м (внутримышечно)": "IM", "п/к (подкожно)": "SC", "внутрь (п/о)": "PO", "в/в (внутривенно)": "IV"}
ORGAN_RU = {"Blood": "Кровь", "Liver": "Печень", "Kidneys": "Почки", "Muscle": "Мышцы", "Skin": "Кожа", "Mammary_Gland": "Вымя", "Milk": "Молоко", "Rest_of_Body": "Остальные ткани"}

def page_pbpk():
    st.title("Биоэксперт: PBPK-симулятор и расчёт ПДК (MRL)")
    prof_map = {"КРС — Взрослый (мясной / сухостойный)": "pbpk_cattle_adult_all", "КРС — Телята": "pbpk_cattle_calves", "Свиньи (все / откорм)": "pbpk_swine_all_and_market"}
    if has_access("pbpk_block_dairy_milk"):
        prof_map = {"КРС — Дойная корова (лактация + молоко)": "pbpk_cattle_dairy_lactating", **prof_map}

    with st.sidebar:
        st.header("1. Животное")
        sp_lbl = st.selectbox("Вид и категория", list(prof_map.keys()))
        prof_id = prof_map[sp_lbl]
        def_bw = 85.0 if "calves" in prof_id else (580.0 if "dairy" in prof_id else (480.0 if "cattle" in prof_id else 100.0))
        bw = st.number_input("Масса тела (кг)", 15.0, 1200.0, def_bw, 5.0)
        hint_green(f"Типовая масса: <b>{def_bw:.0f} кг</b> <i>(Lin et al., 2020)</i>")
        m_yield = st.slider("Суточный удой (л/сут)", 5.0, 60.0, 25.0, 1.0) if prof_id == "pbpk_cattle_dairy_lactating" else 0.0
        use_mkt = st.checkbox("Откормочные свиньи (Market)", True) if "swine" in prof_id else False

        st.header("2. Препарат и инструкция")
        drug_keys = list(DRUG_DATABASE.keys())
        preset_d = st.session_state.pop("pbpk_preset_drug", None)
        def_multi = [preset_d] if (preset_d and preset_d in drug_keys) else ["Амоксициллин", "Преднизолон"]
        def_single_idx = drug_keys.index(preset_d) if (preset_d and preset_d in drug_keys) else 0
        sel_drugs = st.multiselect("Выберите АДВ (1–4 шт.)", drug_keys, default=def_multi, max_selections=4) if has_access("pbpk_opt_complex_drug") else [st.selectbox("Выберите АДВ", drug_keys, index=def_single_idx)]
        if not sel_drugs:
            st.stop()

        vol_ml_kg = st.number_input("Доза препарата (мл/кг)", 0.005, 5.0, float(DRUG_DATABASE[next(iter(sel_drugs))]["drug_dose_ml_kg"]), 0.005, format="%.3f")
        hint_green(f"Разовый объём на голову ({bw:.0f} кг): <b>{vol_ml_kg * bw:.2f} мл</b>")
        r_code = ROUTES_PBPK[st.selectbox("Способ введения", list(ROUTES_PBPK.keys()))]
        n_dos = st.slider("Количество введений", 1, 14, 5)
        int_h = st.selectbox("Интервал (ч)", [12.0, 24.0, 48.0], index=1)
        tail_d = st.slider("Наблюдение после курса (сут.)", 2, 30, 10)
        reg_code = REGULATORS_PBPK[st.selectbox("Юрисдикция ПДК", list(REGULATORS_PBPK.keys()))] if has_access("pbpk_block_regulators") else "EAEU"

        cfgs = {}
        for dn in sel_drugs:
            db_item = DRUG_DATABASE[dn]
            with st.expander(f"АДВ: {dn}"):
                conc = st.number_input(f"Содержание {dn} (мг/мл)", 0.1, 1000.0, float(db_item["conc_mg_ml"]), key=f"p_c_{dn}")
                cl_h = st.number_input("CL_hep (л/ч)", 0.0, 500.0, float(db_item["cl_hep"]), key=f"p_h_{dn}") if has_access("pbpk_func_manual_pk") else float(db_item["cl_hep"])
                cl_r = st.number_input("CL_ren (л/ч)", 0.0, 500.0, float(db_item["cl_ren"]), key=f"p_r_{dn}") if has_access("pbpk_func_manual_pk") else float(db_item["cl_ren"])
                cfgs[dn] = {"dose": conc * vol_ml_kg, "cl_h": cl_h, "cl_r": cl_r, "ka": float(db_item["ka"]), "f": float(db_item["f"])}

        run_mc = st.checkbox("Расчёт стада (Монте-Карло)", False) if has_access("pbpk_tab_monte_carlo") else False
        n_subj = st.slider("Размер стада (гол.)", 20, 200, 80, 20, disabled=not run_mc) if has_access("pbpk_tab_monte_carlo") else 50

    all_res, rows_out, last_t = {}, [], (n_dos - 1) * int_h
    for dn in sel_drugs:
        db_item, c_i = DRUG_DATABASE[dn], cfgs[dn]
        mdl = db.build_pbpk_model(prof_id, bw, ["Liver", "Kidneys", "Muscle", "Skin"], db_item["kp"], c_i["cl_h"], c_i["cl_r"], c_i["ka"], c_i["f"], use_mkt, m_yield, db_item["mp_ratio"])
        sm = db.simulate_multiple_dosing(mdl, c_i["dose"], int_h, n_dos, tail_d * 24.0, r_code)
        if prof_id == "pbpk_cattle_dairy_lactating" and m_yield > 0:
            sm["concentrations_mg_L"]["Milk"] = sm["concentrations_mg_L"]["Blood"] * db_item["mp_ratio"]
        mrl_raw = {"Muscle": 0.01, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.01, "Milk": 0.01} if reg_code == "DEFAULT" else db_item["mrl"][reg_code]
        mrl_act = {k: v for k, v in mrl_raw.items() if k in sm["concentrations_mg_L"]}
        wdt_i = db.calculate_withdrawal_time(sm, mrl_act)
        all_res[dn] = {"model": mdl, "sim": sm, "wdt": wdt_i, "mrl": mrl_act, "cfg": c_i}
        for org, inf in wdt_i.items():
            wh = round(max(0.0, inf["WDT_hours"] - last_t), 2) if inf["WDT_hours"] is not None else None
            rows_out.append({"АДВ": dn, "Доза (мг/кг)": round(c_i["dose"], 3), "Ткань / Продукт": ORGAN_RU.get(org, org), "ПДК (мг/кг)": inf["MRL_mg_kg"], "Cmax (мг/кг)": inf["Cmax_mg_kg"], "Срок ожидания (сут.)": math.ceil(wh / 24.0) if wh is not None else f"> {tail_d}"})

    p_tabs = ["📈 Кривые и ПДК"] + (["🫀 Физиология органов"] if has_access("pbpk_tab_physiology") else []) + (["🎲 Популяция (Монте-Карло)"] if has_access("pbpk_tab_monte_carlo") else [])
    pt_objs = st.tabs(p_tabs)
    with next(iter(pt_objs)):
        ins_d = st.selectbox("График для АДВ:", sel_drugs)
        rs = all_res[ins_d]
        fig = go.Figure()
        for org, arr in rs["sim"]["concentrations_mg_L"].items():
            if org != "Rest_of_Body":
                fig.add_trace(go.Scatter(x=rs["sim"]["time_h"] / 24.0, y=arr, mode="lines", name=ORGAN_RU.get(org, org)))
        fig.update_layout(xaxis_title="Сутки", yaxis_title="Концентрация, мг/кг", yaxis_type="log", height=400)
        st.plotly_chart(fig, use_container_width=True)
        df_r = pd.DataFrame(rows_out)
        render_centered_table(df_r)
        if has_access("pbpk_func_export_csv"):
            st.download_button("📥 Скачать CSV", df_r.to_csv(index=False).encode("utf-8-sig"), "pbpk_report.csv", "text/csv")

    idx_p = 0
    if has_access("pbpk_tab_physiology"):
        idx_p += 1
        with pt_objs[idx_p]:
            m0 = next(iter(all_res.values()))["model"]
            render_centered_table(pd.DataFrame([{"Орган": ORGAN_RU.get(c, c), "Объём (л)": round(m0["volumes_L"][c], 3), "Кровоток (л/ч)": round(m0["flows_L_h"].get(c, m0["cardiac_output_L_h"]), 2)} for c in m0["state_names"] if c != "Depot"]))

    if has_access("pbpk_tab_monte_carlo"):
        idx_p += 1
        with pt_objs[idx_p]:
            with st.expander("ℹ️ Справка: что такое перцентиль?", expanded=False):
                st.markdown("**50%** — медиана стада. **95% (стандарт ЕАЭС/ЕС)** — выведение у 95% поголовья. **99% (стандарт США/FDA)** — у 99% стада.")
            if run_mc:
                mc_d = st.selectbox("АДВ для Монте-Карло:", sel_drugs, key="mc_p")
                mc_out = db.simulate_monte_carlo(prof_id, ["Liver", "Kidneys", "Muscle", "Skin"], DRUG_DATABASE[mc_d]["kp"], cfgs[mc_d]["dose"], r_code, n_subj, int_h, n_dos, tail_d * 24.0, cfgs[mc_d]["cl_h"], cfgs[mc_d]["cl_r"], cfgs[mc_d]["ka"], cfgs[mc_d]["f"], use_mkt, {k: v for k, v in all_res[mc_d]["mrl"].items() if k != "Milk"})
                render_centered_table(pd.DataFrame([{"Орган": ORGAN_RU.get(o, o), "50% (сут.)": s["p50"]["WDT_days"], "95% ЕАЭС/ЕС (сут.)": s["p95"]["WDT_days"], "99% США (сут.)": s["p99"]["WDT_days"]} for o, s in mc_out["wdt_population"].items()]))

if "Личный кабинет" in active_section:
    render_client_cabinet_module()
elif "Банк молозива" in active_section:
    from colostrum_bank_module import render_colostrum_bank_module
    render_colostrum_bank_module()
elif "Выпойка новорождённых телят" in active_section:
    from colostrum_feeding_module import render_colostrum_feeding_module
    render_colostrum_feeding_module()
elif "ЗЦМ" in active_section:
    page_zcm()
elif "Кормовой бюджет" in active_section:
    render_feed_budget_module()
elif "PBPK" in active_section:
    page_pbpk()
elif "ИИ-Ассистент" in active_section:
    from b2c_assistant_module import render_b2c_assistant_module
    render_b2c_assistant_module(CURRENT_USER)
elif "Аудит схем вакцинаций" in active_section:
    import os, sys
    _root_d = os.path.dirname(os.path.abspath(__file__))
    if _root_d not in sys.path: sys.path.insert(0, _root_d)
    import os, importlib.util
    _sp = importlib.util.spec_from_file_location("vaccination_audit_module", os.path.join(os.path.dirname(os.path.abspath(__file__)), "vaccination_audit_module.py"))
    _mod = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(_mod)
    render_vaccination_audit_module = _mod.render_vaccination_audit_module
    render_vaccination_audit_module()
elif "Реестр инструкций" in active_section:
    import importlib, auth_rbac as _ar_i
    importlib.reload(_ar_i)
    _ar_i.render_instructions_registry_page()
elif "Суперадмина" in active_section:
    import importlib, auth_rbac as _ar_mod
    importlib.reload(_ar_mod)
    _ar_mod.render_superadmin_cabinet()
elif "Антибиотики" in active_section:
    render_amr_module()
elif "Биохимия" in active_section:
    render_biochem_module()
elif "Рационы" in active_section:
    render_ration_builder_module()
