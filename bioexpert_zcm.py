import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from load_pbpk_db import FoodAnimalPBPKDatabase
from zcm_engine import (
    ELECTROLYTE_PRESETS,
    STARTER_PRESETS,
    ZCM_FAT_SOURCES,
    ZCM_PROTEIN_SOURCES,
    evaluate_zcm_ration,
    optimize_zcm_addition,
)

st.set_page_config(page_title="Биоэксперт: ЗЦМ и кормление телят", layout="wide")

# Глобальный CSS для центрирования всех ячеек и заголовков таблиц по горизонтали и вертикали
st.markdown(
    """
    <style>
    [data-testid="stDataFrame"] td, [data-testid="stDataFrame"] th,
    .stTable td, .stTable th, table td, table th {
        text-align: center !important;
        vertical-align: middle !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

def render_centered_table(df: pd.DataFrame) -> None:
    """Отображает таблицу с гарантированным центрированием по вертикали и горизонтали."""
    styled = df.style.set_properties(**{"text-align": "center", "vertical-align": "middle"}).set_table_styles(
        [{"selector": "th", "props": [("text-align", "center"), ("vertical-align", "middle")]}]
    )
    st.dataframe(styled, use_container_width=True, hide_index=True)

MILK_GRADES = {
    "Сорт Экстра (СТБ 1598)": {"fat_pct": 3.80, "protein_pct": 3.25, "lactose_pct": 4.75, "ash_pct": 0.72, "brix_est": 10.67, "risk": "low", "is_market": True, "note": "Эталонное товарное молоко (соматика ≤ 300 тыс./см³)."},
    "Высший сорт": {"fat_pct": 3.60, "protein_pct": 3.10, "lactose_pct": 4.65, "ash_pct": 0.72, "brix_est": 10.22, "risk": "low", "is_market": True, "note": "Товарное молоко (соматика ≤ 500 тыс./см³)."},
    "Несортовое молоко (повыш. кислотность / КМАФАнМ)": {"fat_pct": 3.40, "protein_pct": 2.95, "lactose_pct": 4.40, "ash_pct": 0.73, "brix_est": 9.63, "risk": "medium", "is_market": False, "note": "ВНИМАНИЕ: повышенная бакобсемененность. Обязательна пастеризация (60 °C, 60 мин)."},
    "Молоко маститных коров (маститное / лечебное)": {"fat_pct": 3.10, "protein_pct": 2.80, "lactose_pct": 3.90, "ash_pct": 0.85, "brix_est": 8.80, "risk": "high", "is_market": False, "note": "ОПАСНОСТЬ: высокий риск патогенов и антибиотиков. Не выпаивать ремонтным тёлочкам!"},
}

ZCM_BASE_PRESETS = {
    "ЗЦМ Стартер 24/20 (молочный)": {"dm_pct": 96.0, "cp_pct": 24.0, "fat_pct": 20.0, "lactose_pct": 44.0, "ash_pct": 8.0, "prot_src": "100% молочный белок (СОМ + сывороточный белок)", "fat_src": "Кокосовое + пальмовое масло (гомогенизированное)", "price": 7.80},
    "ЗЦМ Стандарт 22/18 (с соевым изолятом)": {"dm_pct": 96.0, "cp_pct": 22.0, "fat_pct": 18.0, "lactose_pct": 48.0, "ash_pct": 8.0, "prot_src": "Молочный + концентрат соевого белка (SPC)", "fat_src": "Кокосовое + пальмовое масло (гомогенизированное)", "price": 6.10},
    "ЗЦМ Эконом 20/16 (растительный)": {"dm_pct": 95.5, "cp_pct": 20.0, "fat_pct": 16.0, "lactose_pct": 51.0, "ash_pct": 8.5, "prot_src": "Высокая доля растительных белков (соя / горох > 30%)", "fat_src": "Животный жир (говяжий / свиной) + эмульгаторы", "price": 4.90},
}

@st.cache_resource
def load_calf_db():
    db = FoodAnimalPBPKDatabase(data_dir=".")
    db.load_master()
    return db, db.get_pbpk_profile("pbpk_cattle_calves")

db, CALVES_PROF = load_calf_db()

def lin2020_ref_bw(age_days: float) -> float:
    t = max(0.0, float(age_days))
    return 41.04 + 0.5584 * t + 0.001787 * (t ** 2) - 1.549e-6 * (t ** 3) - 1.332e-9 * (t ** 4)

st.title("Биоэксперт: ЗЦМ и кормление телят")
st.markdown("Автоматизированный подбор нормы ЗЦМ, контроль осмоляльности, усвояемости по возрасту и экономики выращивания.")

def render_zcm_editor(prefix: str, title: str, default_preset_idx: int) -> dict:
    st.subheader(title)
    p_names = list(ZCM_BASE_PRESETS.keys())
    p_sel = st.selectbox(f"Базовая рецептура ({title})", p_names, index=default_preset_idx, key=f"{prefix}_pr")
    p_def = ZCM_BASE_PRESETS[p_sel]

    up_img = st.file_uploader(f"Скан / фото этикетки ({title})", type=["jpg", "jpeg", "png"], key=f"{prefix}_img")
    if up_img is not None:
        st.image(up_img, caption=f"Этикетка {title}", use_container_width=True)

    prot_list = list(ZCM_PROTEIN_SOURCES.keys())
    fat_list = list(ZCM_FAT_SOURCES.keys())
    prot_src = st.selectbox("Сырьевая основа белка", prot_list, index=prot_list.index(p_def["prot_src"]), key=f"{prefix}_ps")
    fat_src = st.selectbox("Сырьевая основа жира", fat_list, index=fat_list.index(p_def["fat_src"]), key=f"{prefix}_fs")

    c1, c2, c3 = st.columns(3)
    cp_pct = c1.number_input("Сырой протеин (%)", 15.0, 32.0, float(p_def["cp_pct"]), 0.5, key=f"{prefix}_cp")
    fat_pct = c2.number_input("Сырой жир (%)", 10.0, 26.0, float(p_def["fat_pct"]), 0.5, key=f"{prefix}_fat")
    price_kg = c3.number_input("Цена ЗЦМ (BYN/кг)", 0.5, 30.0, float(p_def["price"]), 0.1, key=f"{prefix}_prc")

    c4, c5, c6 = st.columns(3)
    lact_pct = c4.number_input("Лактоза (%)", 25.0, 60.0, float(p_def["lactose_pct"]), 0.5, key=f"{prefix}_lac")
    ash_pct = c5.number_input("Сырая зола (%)", 4.0, 14.0, float(p_def["ash_pct"]), 0.2, key=f"{prefix}_ash")
    dm_pct = c6.number_input("Сухое вещество (%)", 92.0, 99.0, float(p_def["dm_pct"]), 0.5, key=f"{prefix}_dm")

    return {
        "name": f"{title} ({p_sel.split('(')[0].strip()})",
        "prot_src": prot_src, "fat_src": fat_src,
        "cp_pct": cp_pct, "fat_pct": fat_pct, "lactose_pct": lact_pct,
        "ash_pct": ash_pct, "dm_pct": dm_pct, "price_byn_kg": price_kg,
    }

with st.sidebar:
    st.header("1. Телёнок и микроклимат")
    age_days = st.slider("Возраст телёнка (дней)", 1, 90, 14)
    ref_bw = round(lin2020_ref_bw(age_days), 1)
    bw_kg = st.number_input("Живая масса (кг)", 25.0, 180.0, ref_bw, 0.5)
    temp_c = st.slider("Температура в телятнике (°C)", -15, 30, 12)
    target_adg = st.slider("Целевой с/с привес (г/сут)", 300, 1200, 800, 50)

    st.header("2. Основа выпойки (Молоко)")
    milk_grade_name = st.selectbox("Сорт / категория молока", list(MILK_GRADES.keys()))
    m_grade = MILK_GRADES[milk_grade_name]
    milk_mode = st.radio("Ввод качества молока:", ["По рефрактометру (% Brix)", "По жиру % и белку %", "Стандарт сорта"])

    if milk_mode == "По рефрактометру (% Brix)":
        brix_val = st.number_input("Показание рефрактометра (% Brix)", 5.0, 20.0, float(m_grade["brix_est"]), 0.1)
        milk_dm = round(brix_val + 1.85, 2)
        sc = milk_dm / (m_grade["fat_pct"] + m_grade["protein_pct"] + m_grade["lactose_pct"] + m_grade["ash_pct"])
        milk_fat, milk_prot, milk_lact = round(m_grade["fat_pct"] * sc, 2), round(m_grade["protein_pct"] * sc, 2), round(m_grade["lactose_pct"] * sc, 2)
    elif milk_mode == "По жиру % и белку %":
        milk_fat = st.number_input("Жир в молоке (%)", 1.5, 6.5, float(m_grade["fat_pct"]), 0.05)
        milk_prot = st.number_input("Белок в молоке (%)", 2.0, 5.0, float(m_grade["protein_pct"]), 0.05)
        milk_lact = float(m_grade["lactose_pct"])
        milk_dm = round(milk_fat + milk_prot + milk_lact + m_grade["ash_pct"], 2)
        brix_val = round(max(5.0, milk_dm - 1.85), 2)
    else:
        milk_fat, milk_prot, milk_lact = float(m_grade["fat_pct"]), float(m_grade["protein_pct"]), float(m_grade["lactose_pct"])
        milk_dm = round(milk_fat + milk_prot + milk_lact + m_grade["ash_pct"], 2)
        brix_val = float(m_grade["brix_est"])

    milk_cfg = {"dm_pct": milk_dm, "fat_pct": milk_fat, "protein_pct": milk_prot, "lactose_pct": milk_lact, "ash_pct": m_grade["ash_pct"]}

    st.header("3. Режим выпойки")
    feedings_day = st.selectbox("Кратность выпойки (раз/сут)", [2, 3, 4], index=1)
    vol_meal_L = st.number_input("Объём одной выпойки (л)", 1.0, 6.0, 2.5, 0.25)

    st.header("4. Стартерный комбикорм")
    st_name = st.selectbox("Вид комбикорма", list(STARTER_PRESETS.keys()))
    st_def = STARTER_PRESETS[st_name]
    st_img = st.file_uploader("Фото этикетки комбикорма", type=["jpg", "jpeg", "png"], key="st_img")
    if st_img is not None:
        st.image(st_img, caption="Этикетка комбикорма", use_container_width=True)
    starter_kg_day = st.number_input("Поедаемость стартера (кг/сут)", 0.0, 3.5, 0.20 if age_days > 10 else 0.0, 0.05)
    st_cp = st.number_input("Протеин стартера (%)", 14.0, 26.0, float(st_def["cp_pct"]), 0.5)
    st_me = st.number_input("ОЭ стартера (МДж/кг)", 9.5, 14.0, float(st_def["me_mj_kg"]), 0.1)
    starter_cfg = {"cp_pct": st_cp, "me_mj_kg": st_me, "dig_age_shift": st_def["dig_age_shift"]}

    st.header("5. Электролиты в выпойку")
    el_name = st.selectbox("Электролит / регидратант", list(ELECTROLYTE_PRESETS.keys()))
    el_def = dict(ELECTROLYTE_PRESETS[el_name])
    elec_g_L = st.number_input("Ввод электролита (г/л молока)", 0.0, 50.0, float(el_def["dose_g_L"]), 1.0)
    if el_name == "Пользовательский электролит (ввести состав)":
        el_def["na_mmol_100g"] = st.number_input("Na+ (ммоль/100г)", 0.0, 400.0, 155.0)
        el_def["k_mmol_100g"] = st.number_input("K+ (ммоль/100г)", 0.0, 200.0, 40.0)
        el_def["cl_mmol_100g"] = st.number_input("Cl- (ммоль/100г)", 0.0, 300.0, 120.0)
        el_def["glucose_g_100g"] = st.number_input("Глюкоза / декстроза (г/100г)", 0.0, 80.0, 52.0)
        el_def["price_byn_kg"] = st.number_input("Цена электролита (BYN/кг)", 0.0, 100.0, 20.0)

    st.header("6. Экономика и поголовье")
    n_calves = st.number_input("Количество телят в группе (гол.)", 1, 2000, 50, 5)
    period_days = st.number_input("Расчётный период (дней)", 1, 120, 30, 5)
    price_market_milk = st.number_input("Цена товарного молока (BYN/л)", 0.20, 5.00, 1.35, 0.05)
    price_lowgrade_milk = st.number_input("Оценка несортового/маститного (BYN/л)", 0.00, 3.00, 0.45, 0.05)
    price_starter_kg = st.number_input("Цена комбикорма (BYN/кг)", 0.20, 5.00, 1.45, 0.05)

econ_cfg = {
    "is_market_milk": m_grade["is_market"],
    "price_market_milk": price_market_milk,
    "price_lowgrade_milk": price_lowgrade_milk,
    "price_starter_kg": price_starter_kg,
    "n_calves": int(n_calves),
    "period_days": int(period_days),
}

if m_grade["risk"] == "high":
    st.error(m_grade["note"])
elif m_grade["risk"] == "medium":
    st.warning(m_grade["note"])

col_z1, col_z2 = st.columns(2)
with col_z1:
    zcm1_cfg = render_zcm_editor("z1", "Вариант ЗЦМ №1", default_preset_idx=0)
with col_z2:
    zcm2_cfg = render_zcm_editor("z2", "Вариант ЗЦМ №2 (сравнение)", default_preset_idx=1)

st.markdown("---")
calc_clicked = st.button("🚀 РАСЧЁТ ОПТИМАЛЬНОЙ НОРМЫ ЗЦМ, ОСМОЛЯЛЬНОСТИ И ЭКОНОМИКИ", type="primary", use_container_width=True)

if calc_clicked or "zcm_opt_done" not in st.session_state:
    opt1_g, res1_opt, reason1 = optimize_zcm_addition(
        age_days, bw_kg, temp_c, target_adg, milk_cfg, zcm1_cfg, starter_cfg, starter_kg_day, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg
    )
    opt2_g, res2_opt, reason2 = optimize_zcm_addition(
        age_days, bw_kg, temp_c, target_adg, milk_cfg, zcm2_cfg, starter_cfg, starter_kg_day, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg
    )
    st.session_state["zcm_opt_done"] = True
    st.session_state["opt1_g"] = opt1_g
    st.session_state["opt2_g"] = opt2_g
    st.session_state["reason1"] = reason1
    st.session_state["reason2"] = reason2

c_s1, c_s2 = st.columns(2)
dose1_g = c_s1.slider(f"Норма ввода {zcm1_cfg['name']} (г/л молока)", 0, 120, int(st.session_state["opt1_g"]), 5)
dose2_g = c_s2.slider(f"Норма ввода {zcm2_cfg['name']} (г/л молока)", 0, 120, int(st.session_state["opt2_g"]), 5)

c_s1.success(st.session_state["reason1"])
c_s2.info(st.session_state["reason2"])

r1 = evaluate_zcm_ration(age_days, bw_kg, temp_c, target_adg, milk_cfg, zcm1_cfg, float(dose1_g), starter_cfg, starter_kg_day, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg)
r2 = evaluate_zcm_ration(age_days, bw_kg, temp_c, target_adg, milk_cfg, zcm2_cfg, float(dose2_g), starter_cfg, starter_kg_day, el_def, elec_g_L, feedings_day, vol_meal_L, econ_cfg)

# Предупреждения по осмоляльности (норма 300-450 мОсм/кг, >500 мОсм/кг - высокий риск осмотической диареи)
for tag, r_item in [("ЗЦМ №1", r1), ("ЗЦМ №2", r2)]:
    if r_item["osmolality"] > 500.0:
        st.error(f"КРИТИЧЕСКАЯ ОСМОЛЯЛЬНОСТЬ ({tag}): **{r_item['osmolality']} мОсм/кг H₂O** (> 500 мОсм/кг)! Высокий риск осмотической диареи и язвы сычуга.")
    elif r_item["osmolality"] > 450.0:
        st.warning(f"ПОВЫШЕННАЯ ОСМОЛЯЛЬНОСТЬ ({tag}): **{r_item['osmolality']} мОсм/кг H₂O** (верхняя граница нормы 450 мОсм/кг). Обязателен свободный доступ к воде.")

# Выбор лучшего варианта по сочетанию выполнения плана привеса и себестоимости 1 кг привеса
winner = zcm1_cfg["name"] if (r1["pred_adg_g"] >= target_adg and (r2["pred_adg_g"] < target_adg or r1["cost_per_kg_gain"] <= r2["cost_per_kg_gain"])) else (
    zcm2_cfg["name"] if r2["pred_adg_g"] >= target_adg else (zcm1_cfg["name"] if r1["pred_adg_g"] >= r2["pred_adg_g"] else zcm2_cfg["name"])
)
st.success(f"🏆 **Рекомендуемый вариант по сочетанию привеса, усвояемости и экономики:** **{winner}**")

tab1, tab2, tab3 = st.tabs(["⚖️ Сравнение ЗЦМ №1 и ЗЦМ №2 (Питательность и осмоляльность)", "💰 Экономика на голову и группу телят", "📈 Прогноз роста и физиология (s006–s011)"])

with tab1:
    df_comp = pd.DataFrame([
        {"Показатель": "Рекомендуемая добавка ЗЦМ (г/л молока)", zcm1_cfg["name"]: f"{dose1_g} г/л", zcm2_cfg["name"]: f"{dose2_g} г/л", "Норма / Ориентир": "30 – 80 г/л"},
        {"Показатель": "Сухое вещество готовой смеси (% СВ)", zcm1_cfg["name"]: f"{r1['mix_dm_pct']}%", zcm2_cfg["name"]: f"{r2['mix_dm_pct']}%", "Норма / Ориентир": "13.5 – 15.5%"},
        {"Показатель": "Контроль рефрактометра смеси (% Brix)", zcm1_cfg["name"]: f"{r1['mix_brix']}%", zcm2_cfg["name"]: f"{r2['mix_brix']}%", "Норма / Ориентир": "11.7 – 13.7%"},
        {"Показатель": "Осмоляльность смеси (мОсм / кг воды)", zcm1_cfg["name"]: f"{r1['osmolality']}", zcm2_cfg["name"]: f"{r2['osmolality']}", "Норма / Ориентир": "300 – 450 мОсм/кг"},
        {"Показатель": "Усвояемость белка ЗЦМ в возрасте " + f"{age_days} дн.", zcm1_cfg["name"]: f"{r1['dig_cp_pct']}%", zcm2_cfg["name"]: f"{r2['dig_cp_pct']}%", "Норма / Ориентир": "≥ 90% до 14 дн."},
        {"Показатель": "Усвояемость жира ЗЦМ в возрасте " + f"{age_days} дн.", zcm1_cfg["name"]: f"{r1['dig_fat_pct']}%", zcm2_cfg["name"]: f"{r2['dig_fat_pct']}%", "Норма / Ориентир": "≥ 92%"},
        {"Показатель": "Обменная энергия 1 л смеси (МДж ОЭ/л)", zcm1_cfg["name"]: r1["me_per_L"], zcm2_cfg["name"]: r2["me_per_L"], "Норма / Ориентир": "3.2 – 3.8 МДж/л"},
        {"Показатель": "Усвояемый протеин в 1 л смеси (г/л)", zcm1_cfg["name"]: r1["cp_per_L"], zcm2_cfg["name"]: r2["cp_per_L"], "Норма / Ориентир": "42 – 52 г/л"},
        {"Показатель": "Поступление ОЭ / Потребность (МДж/сут)", zcm1_cfg["name"]: f"{r1['me_sup']} / {r1['me_req']}", zcm2_cfg["name"]: f"{r2['me_sup']} / {r2['me_req']}", "Норма / Ориентир": "≥ 100%"},
        {"Показатель": "Поступление белка / Потребность (г/сут)", zcm1_cfg["name"]: f"{r1['cp_sup']} / {r1['cp_req']}", zcm2_cfg["name"]: f"{r2['cp_sup']} / {r2['cp_req']}", "Норма / Ориентир": "≥ 100%"},
        {"Показатель": "Прогноз среднесуточного привеса (г/сут)", zcm1_cfg["name"]: f"{r1['pred_adg_g']:.0f} г/сут", zcm2_cfg["name"]: f"{r2['pred_adg_g']:.0f} г/сут", "Норма / Ориентир": f"Цель: {target_adg} г/сут"},
    ])
    render_centered_table(df_comp)

with tab2:
    st.subheader(f"Экономический расчёт на 1 голову и группу ({n_calves} гол. за {period_days} дн.)")
    df_econ = pd.DataFrame([
        {"Экономический показатель": "Стоимость исходного молока (BYN/гол/сут)", zcm1_cfg["name"]: r1["cost_milk_day"], zcm2_cfg["name"]: r2["cost_milk_day"]},
        {"Экономический показатель": "Стоимость добавки ЗЦМ (BYN/гол/сут)", zcm1_cfg["name"]: r1["cost_zcm_day"], zcm2_cfg["name"]: r2["cost_zcm_day"]},
        {"Экономический показатель": "Стоимость стартера и электролита (BYN/гол/сут)", zcm1_cfg["name"]: round(r1["cost_starter_day"] + r1["cost_elec_day"], 2), zcm2_cfg["name"]: round(r2["cost_starter_day"] + r2["cost_elec_day"], 2)},
        {"Экономический показатель": "Итого стоимость кормодня (BYN/гол/сут)", zcm1_cfg["name"]: r1["total_cost_day"], zcm2_cfg["name"]: r2["total_cost_day"]},
        {"Экономический показатель": "Себестоимость 1 кг привеса (BYN / кг)", zcm1_cfg["name"]: f"{r1['cost_per_kg_gain']} BYN", zcm2_cfg["name"]: f"{r2['cost_per_kg_gain']} BYN"},
        {"Экономический показатель": "Экономия против чистого товарного молока (BYN/гол/сут)", zcm1_cfg["name"]: f"{r1['savings_head_day']:+.2f} BYN", zcm2_cfg["name"]: f"{r2['savings_head_day']:+.2f} BYN"},
        {"Экономический показатель": f"Затраты на всю группу ({n_calves} гол. × {period_days} дн.)", zcm1_cfg["name"]: f"{r1['total_cost_group_period']:.2f} BYN", zcm2_cfg["name"]: f"{r2['total_cost_group_period']:.2f} BYN"},
        {"Экономический показатель": f"Валовой привес группы за {period_days} дн. (кг)", zcm1_cfg["name"]: f"{r1['total_gain_group_kg']} кг", zcm2_cfg["name"]: f"{r2['total_gain_group_kg']} кг"},
        {"Экономический показатель": f"Экономия бюджета на группу за {period_days} дн. (BYN)", zcm1_cfg["name"]: f"{r1['savings_group_period']:+.2f} BYN", zcm2_cfg["name"]: f"{r2['savings_group_period']:+.2f} BYN"},
        {"Экономический показатель": f"Высвобождено товарного молока для реализации (л)", zcm1_cfg["name"]: f"{r1['saved_market_milk_group_L']} л", zcm2_cfg["name"]: f"{r2['saved_market_milk_group_L']} л"},
    ])
    render_centered_table(df_econ)

with tab3:
    days_grid = np.arange(age_days, 91)
    bw_p1 = [bw_kg + (r1["pred_adg_g"] / 1000.0) * (d - age_days) for d in days_grid]
    bw_p2 = [bw_kg + (r2["pred_adg_g"] / 1000.0) * (d - age_days) for d in days_grid]
    bw_ref = [lin2020_ref_bw(d) for d in days_grid]

    fig_g = go.Figure()
    fig_g.add_trace(go.Scatter(x=days_grid, y=bw_p1, mode="lines", name=f"Прогноз: {zcm1_cfg['name']}", line=dict(color="forestgreen", width=3)))
    fig_g.add_trace(go.Scatter(x=days_grid, y=bw_p2, mode="lines", name=f"Прогноз: {zcm2_cfg['name']}", line=dict(color="royalblue", width=3)))
    fig_g.add_trace(go.Scatter(x=days_grid, y=bw_ref, mode="lines", name="Эталон Lin et al. (2020) s006", line=dict(color="gray", dash="dash", width=2)))
    fig_g.update_layout(xaxis_title="Возраст телёнка, дней", yaxis_title="Живая масса, кг", height=430, hovermode="x unified")
    st.plotly_chart(fig_g, use_container_width=True)

    max_safe_meal = round(bw_kg * 0.085, 2)
    df_phys = pd.DataFrame([
        {"Физиологический показатель (база s007–s011)": "Масса пустого сычуга (s007)", "Значение": f"{db.calculate_organ_volume_L('pbpk_cattle_calves', 'Abomasum', bw_kg)*1000:.0f} г (безопасная разовая выпойка ≤ {max_safe_meal} л)"},
        {"Физиологический показатель (база s007–s011)": "Степень функциональной зрелости рубца для комбикорма", "Значение": f"{r1['rumen_dev_pct']:.0f}% (в возрасте {age_days} дн.)"},
        {"Физиологический показатель (база s007–s011)": "Сердечный выброс и объём крови (s007, s010)", "Значение": f"{CALVES_PROF['systemic']['Cardiac_Output_L_h_kg']['mean']*bw_kg:.1f} л/ч | {db.calculate_organ_volume_L('pbpk_cattle_calves', 'Blood', bw_kg):.2f} л"},
    ])
    render_centered_table(df_phys)
    try:
        from kb_engine.kb_platform_bridge import query_verified_evidence as _qve_zcm
        _ev_zcm = _qve_zcm("телят рубец", species_shard="cattle", lifecycle_stage="calf_weaning", limit=3)
        if _ev_zcm:
            with st.expander(f"📚 Физиология пищеварения телят из Единой базы знаний ({len(_ev_zcm)} факт.)", expanded=False):
                for _ez in _ev_zcm:
                    st.markdown(f"- **`{_ez['mf_id']}`** [Ур. **{_ez.get('evidence_grade','C')}**]: {_ez['fact_summary']}")
    except Exception:
        pass