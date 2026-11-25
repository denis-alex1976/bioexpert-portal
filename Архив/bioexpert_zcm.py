import math
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from load_pbpk_db import FoodAnimalPBPKDatabase

st.set_page_config(page_title="Биоэксперт: ЗЦМ и кормление телят", layout="wide")

# Профили качества цельного молока (СТБ 1598-2006 / ТР ТС 033/2011)
MILK_GRADES = {
    "Сорт Экстра (СТБ 1598)": {
        "fat_pct": 3.80, "protein_pct": 3.25, "lactose_pct": 4.75, "ash_pct": 0.72,
        "brix_est": 10.67, "risk": "low",
        "note": "Низкая бакобсемененность (≤ 100 тыс./см³) и соматика (≤ 300 тыс./см³). Оптимально для выпойки.",
    },
    "Высший сорт": {
        "fat_pct": 3.60, "protein_pct": 3.10, "lactose_pct": 4.65, "ash_pct": 0.72,
        "brix_est": 10.22, "risk": "low",
        "note": "Стандартное товарное молоко (соматика ≤ 500 тыс./см³). Требует пастеризации при выпойке телятам.",
    },
    "Несортовое молоко (повыш. кислотность / КМАФАнМ)": {
        "fat_pct": 3.40, "protein_pct": 2.95, "lactose_pct": 4.40, "ash_pct": 0.73,
        "brix_est": 9.63, "risk": "medium",
        "note": "ВНИМАНИЕ: повышенная бактериальная обсемененность. Обязательна пастеризация (60 °C, 60 мин) и подкисление.",
    },
    "Молоко маститных коров (маститное / лечебное)": {
        "fat_pct": 3.10, "protein_pct": 2.80, "lactose_pct": 3.90, "ash_pct": 0.85,
        "brix_est": 8.80, "risk": "high",
        "note": "ОПАСНОСТЬ: высокий риск патогенов (Staph. aureus, E. coli) и остатков антибиотиков (рост резистентности). Не рекомендуется тёлочкам-ремонту!",
    },
}

# Стандартные рецептуры сухих ЗЦМ (на 100% натурального порошка, влажность ~4%)
ZCM_PRESETS = {
    "ЗЦМ Стартер 24/20 (24% протеин, 20% жир — 0–30 дней)": {"dm_pct": 96.0, "cp_pct": 24.0, "fat_pct": 20.0, "lactose_pct": 44.0, "ash_pct": 8.0},
    "ЗЦМ Стандарт 22/18 (22% протеин, 18% жир — 15–60 дней)": {"dm_pct": 96.0, "cp_pct": 22.0, "fat_pct": 18.0, "lactose_pct": 48.0, "ash_pct": 8.0},
    "ЗЦМ Эконом 20/16 (20% протеин, 16% жир — с 30 дня)": {"dm_pct": 95.5, "cp_pct": 20.0, "fat_pct": 16.0, "lactose_pct": 51.0, "ash_pct": 8.5},
    "Пользовательский состав ЗЦМ (ввести с этикетки / фото)": {"dm_pct": 96.0, "cp_pct": 23.0, "fat_pct": 19.0, "lactose_pct": 46.0, "ash_pct": 8.0},
}

@st.cache_resource
def load_calf_physiology():
    db = FoodAnimalPBPKDatabase(data_dir=".")
    db.load_master()
    calves_prof = db.get_pbpk_profile("pbpk_cattle_calves")
    return db, calves_prof

db, CALVES_PROF = load_calf_physiology()

def lin2020_reference_bw(age_days: float) -> float:
    """Эталонная кривая роста КРС из файла s006 (Lin et al., 2020, полином 4-й степени)."""
    t = max(0.0, float(age_days))
    return 41.04 + 0.5584 * t + 0.001787 * (t ** 2) - 1.549e-6 * (t ** 3) - 1.332e-9 * (t ** 4)

def calculate_calf_requirements_nasem(bw_kg: float, age_days: float, temp_c: float, target_adg_g: float) -> dict:
    """
    Расчёт суточной потребности телёнка в обменной энергии (МДж ОЭ) и сыром протеине (г/сут)
    по уравнениям NASEM (2021) с учётом термонейтральной зоны.
    """
    ebw = 0.94 * bw_kg
    # Термонейтральная зона: для телят < 21 дня порог +15 °C, старше 21 дня порог +5 °C
    lct = 15.0 if age_days < 21 else 5.0
    cold_factor = 1.0 + max(0.0, (lct - temp_c) * 0.02)

    # Поддерживающая потребность в ОЭ (МДж/сут)
    me_maint_mj = 0.418 * (ebw ** 0.75) * cold_factor
    # Потребность в ОЭ на прирост (МДж/сут) при заданном среднесуточном привесе (кг/сут)
    adg_kg = target_adg_g / 1000.0
    me_gain_mj = (4.184 * (0.84 * (ebw ** 0.355) * (adg_kg ** 1.2))) / 0.69 if adg_kg > 0 else 0.0
    me_total_mj = me_maint_mj + me_gain_mj

    # Потребность в сыром протеине (г/сут): поддержание + отложение в теле (биол. ценность молочного белка ~0.80)
    cp_maint_g = 6.25 * (0.0125 * bw_kg + 0.0045 * (bw_kg ** 0.75)) * 10.0
    cp_gain_g = (adg_kg * 185.0) / 0.80 if adg_kg > 0 else 0.0
    cp_total_g = cp_maint_g + cp_gain_g

    return {
        "me_maint_mj": me_maint_mj,
        "me_total_mj": me_total_mj,
        "cp_maint_g": cp_maint_g,
        "cp_total_g": cp_total_g,
        "cold_stress_pct": round((cold_factor - 1.0) * 100.0, 1),
    }
st.title("Биоэксперт: ЗЦМ и кормление телят")
st.markdown(
    "Расчёт обогащения цельного молока сухим ЗЦМ, контроля рефрактометра (% Brix), "
    "питательной ценности смеси и прогнозирования привесов телят (на базе **Lin et al., 2020** и **NASEM**)."
)

with st.sidebar:
    st.header("1. Параметры телёнка и среды")
    age_days = st.slider("Возраст телёнка (дней)", min_value=1, max_value=90, value=14)
    ref_bw = round(lin2020_reference_bw(age_days), 1)
    bw_kg = st.number_input("Текущая живая масса (кг)", min_value=25.0, max_value=180.0, value=ref_bw, step=0.5)
    st.caption(f"Эталонная масса по Lin et al. (2020) в {age_days} дн.: **{ref_bw} кг**")
    temp_c = st.slider("Температура в телятнике (°C)", min_value=-15, max_value=30, value=12)
    target_adg = st.slider("Целевой среднесуточный привес (г/сут)", min_value=300, max_value=1200, value=800, step=50)

    st.header("2. Исходное молоко (основа выпойки)")
    milk_grade_name = st.selectbox("Сорт / категория исходного молока", list(MILK_GRADES.keys()))
    m_grade = MILK_GRADES[milk_grade_name]

    milk_input_mode = st.radio("Контроль качества исходного молока:", [
        "По рефрактометру (% Brix)",
        "По анализатору молока (жир % и белок %)",
        "Стандартные значения выбранного сорта",
    ])

    if milk_input_mode == "По рефрактометру (% Brix)":
        brix_val = st.number_input("Показание рефрактометра (% Brix)", min_value=5.0, max_value=20.0, value=float(m_grade["brix_est"]), step=0.1)
        # Калибровка для цельного молока: СВ (%) ≈ Brix (%) + 1.85
        milk_dm_pct = round(brix_val + 1.85, 2)
        scale_dm = milk_dm_pct / (m_grade["fat_pct"] + m_grade["protein_pct"] + m_grade["lactose_pct"] + m_grade["ash_pct"])
        milk_fat = round(m_grade["fat_pct"] * scale_dm, 2)
        milk_prot = round(m_grade["protein_pct"] * scale_dm, 2)
        milk_lact = round(m_grade["lactose_pct"] * scale_dm, 2)
        st.caption(f"Расчётное сухое вещество молока: **{milk_dm_pct}% СВ**")
    elif milk_input_mode == "По анализатору молока (жир % и белок %)":
        milk_fat = st.number_input("Жир в молоке (%)", min_value=1.5, max_value=6.5, value=float(m_grade["fat_pct"]), step=0.05)
        milk_prot = st.number_input("Белок в молоке (%)", min_value=2.0, max_value=5.0, value=float(m_grade["protein_pct"]), step=0.05)
        milk_lact = float(m_grade["lactose_pct"])
        milk_dm_pct = round(milk_fat + milk_prot + milk_lact + m_grade["ash_pct"], 2)
        brix_val = round(max(5.0, milk_dm_pct - 1.85), 2)
        st.caption(f"Расчётное СВ: **{milk_dm_pct}%** (ожидаемый Brix ≈ {brix_val}%)")
    else:
        milk_fat = float(m_grade["fat_pct"])
        milk_prot = float(m_grade["protein_pct"])
        milk_lact = float(m_grade["lactose_pct"])
        milk_dm_pct = round(milk_fat + milk_prot + milk_lact + m_grade["ash_pct"], 2)
        brix_val = float(m_grade["brix_est"])

    st.header("3. Обогащение сухим ЗЦМ")
    zcm_preset_name = st.selectbox("Рецептура ЗЦМ", list(ZCM_PRESETS.keys()))
    z_base = ZCM_PRESETS[zcm_preset_name]

    uploaded_label = st.file_uploader("Загрузить скан / фото этикетки ЗЦМ (JPG, PNG)", type=["jpg", "jpeg", "png"])
    if uploaded_label is not None:
        st.image(uploaded_label, caption="Загруженная этикетка ЗЦМ", use_container_width=True)
        try:
            import pytesseract
            from PIL import Image
            ocr_text = pytesseract.image_to_string(Image.open(uploaded_label), lang="rus+eng")
            if ocr_text.strip():
                with st.expander("Распознанный текст с этикетки (OCR)"):
                    st.text(ocr_text[:1000])
        except Exception:
            st.caption("Фото этикетки прикреплено к сессии. Проверьте или скорректируйте состав ЗЦМ ниже:")

    zcm_cp = st.number_input("Сырой протеин в ЗЦМ (%)", min_value=15.0, max_value=32.0, value=float(z_base["cp_pct"]), step=0.5)
    zcm_fat = st.number_input("Сырой жир в ЗЦМ (%)", min_value=10.0, max_value=26.0, value=float(z_base["fat_pct"]), step=0.5)
    zcm_lact = float(z_base["lactose_pct"])
    zcm_dm = float(z_base["dm_pct"])

    zcm_add_g_per_L = st.slider("Добавка порошка ЗЦМ на 1 л молока (г/л)", min_value=0, max_value=120, value=45, step=5)

    st.header("4. Режим выпойки телёнка")
    feedings_per_day = st.selectbox("Количество выпоек в сутки", [2, 3, 4], index=1)
    vol_per_feeding_L = st.number_input("Объём одной выпойки (л)", min_value=1.0, max_value=6.0, value=2.5, step=0.25)
    starter_intake_kg = st.number_input("Поедаемость стартерного комбикорма (кг/сут)", min_value=0.0, max_value=3.0, value=0.15 if age_days > 10 else 0.0, step=0.05)
# =========================================================================
# РАСЧЁТ ПИТАТЕЛЬНОЙ ЦЕННОСТИ ОБОГАЩЁННОЙ СМЕСИ (МОЛОКО + ЗЦМ)
# =========================================================================
milk_density = 1.030  # кг/л
milk_mass_g = 1000.0 * milk_density
zcm_mass_g = float(zcm_add_g_per_L)
total_mix_mass_g = milk_mass_g + zcm_mass_g
# Объём готовой смеси увеличивается незначительно (~0.65 мл на 1 г порошка ЗЦМ)
mix_vol_factor = 1.0 + (zcm_mass_g * 0.00065)

mix_dm_g = milk_mass_g * (milk_dm_pct / 100.0) + zcm_mass_g * (zcm_dm / 100.0)
mix_cp_g = milk_mass_g * (milk_prot / 100.0) + zcm_mass_g * (zcm_cp / 100.0)
mix_fat_g = milk_mass_g * (milk_fat / 100.0) + zcm_mass_g * (zcm_fat / 100.0)
mix_lact_g = milk_mass_g * (milk_lact / 100.0) + zcm_mass_g * (zcm_lact / 100.0)

mix_dm_pct = round((mix_dm_g / total_mix_mass_g) * 100.0, 2)
mix_brix_target = round(mix_dm_pct - 1.85, 2)
# Обменная энергия (МДж/кг СВ): жир ~38.9 МДж/кг, протеин ~23.8 МДж/кг, лактоза ~16.5 МДж/кг, переваримость ~93%
me_per_L_mj = ((mix_fat_g * 38.9 + mix_cp_g * 23.8 + mix_lact_g * 16.5) / 1000.0) * 0.93 / mix_vol_factor
cp_per_L_g = mix_cp_g / mix_vol_factor
fat_per_L_g = mix_fat_g / mix_vol_factor

# Суточное потребление с выпойкой и стартером (стартер ~11.8 МДж ОЭ/кг, 190 г СП/кг)
daily_milk_L = feedings_per_day * vol_per_feeding_L
me_supplied_mj = daily_milk_L * me_per_L_mj + starter_intake_kg * 11.8
cp_supplied_g = daily_milk_L * cp_per_L_g + starter_intake_kg * 190.0

# Потребности телёнка и прогноз реального среднесуточного привеса (ADG)
req = calculate_calf_requirements_nasem(bw_kg, age_days, temp_c, target_adg)
ebw = 0.94 * bw_kg

# Доступная энергия и белок сверх поддержания -> прогнозируемый привес
me_avail_gain = max(0.0, me_supplied_mj - req["me_maint_mj"])
adg_energy_g = (((me_avail_gain * 0.69) / 4.184) / (0.84 * (ebw ** 0.355))) ** (1.0 / 1.2) * 1000.0 if me_avail_gain > 0 else 0.0
cp_avail_gain = max(0.0, cp_supplied_g - req["cp_maint_g"])
adg_protein_g = ((cp_avail_gain * 0.80) / 185.0) * 1000.0

predicted_adg_g = round(min(adg_energy_g, adg_protein_g), 0)
limiting_factor = "Энергия (МДж ОЭ)" if adg_energy_g < adg_protein_g else "Сырой протеин (белок)"

# Контроль физиологической ёмкости сычуга из вашей базы s007 (0.38% ЖМ)
abomasum_kg = db.calculate_organ_volume_L("pbpk_cattle_calves", "Abomasum", bw_kg)
max_safe_meal_L = round(bw_kg * 0.085, 2)  # Безопасный максимум одной выпойки = 8.5% от ЖМ

# =========================================================================
# ПРЕДУПРЕЖДЕНИЯ ВЕТЕРИНАРНОЙ БЕЗОПАСНОСТИ И ТЕХНОЛОГИИ ВЫПОЙКИ
# =========================================================================
if m_grade["risk"] == "high":
    st.error(m_grade["note"])
elif m_grade["risk"] == "medium":
    st.warning(m_grade["note"])

if mix_dm_pct > 16.5:
    st.error(
        f"ОПАСНОСТЬ ОСМОТИЧЕСКОЙ ДИАРЕИ: Сухое вещество готовой смеси составляет **{mix_dm_pct}%** (норма 13.5–15.5%). "
        f"Уменьшите добавку ЗЦМ до **{max(0, int((15.0 - milk_dm_pct) * 11))} г/л** или обеспечьте постоянный доступ к тёплой воде."
    )
elif mix_dm_pct < 12.5:
    st.warning(
        f"НИЗКАЯ ПЛОТНОСТЬ СМЕСИ: Сухое вещество всего **{mix_dm_pct}%**. Рекомендуется добавить "
        f"**{int((14.5 - milk_dm_pct) * 11)} г/л** сухого ЗЦМ для доведения до 14.5% СВ."
    )

if vol_per_feeding_L > max_safe_meal_L:
    st.warning(
        f"РИСК ЗАБРОСА В РУБЕЦ: Объём одной выпойки (**{vol_per_feeding_L:.2f} л**) превышает безопасный порог 8.5% ЖМ "
        f"(**{max_safe_meal_L:.2f} л** для телёнка {bw_kg:.0f} кг; масса пустого сычуга по s007 = {abomasum_kg*1000:.0f} г). "
        f"Увеличьте кратность выпойки до {feedings_per_day + 1} раз/сут."
    )

# =========================================================================
# ВЕРХНИЕ МЕТРИКИ И ВКЛАДКИ
# =========================================================================
c1, c2, c3, c4 = st.columns(4)
c1.metric("СВ готовой смеси (контроль Brix)", f"{mix_dm_pct}% СВ", f"Brix смеси ≈ {mix_brix_target}%")
c2.metric("Питательность 1 л смеси", f"{me_per_L_mj:.2f} МДж ОЭ", f"Белок {cp_per_L_g:.1f} г/л | Жир {fat_per_L_g:.1f} г/л")
c3.metric("Суточная выпойка", f"{daily_milk_L:.1f} л/сут", f"{feedings_per_day} × {vol_per_feeding_L:.2f} л")
c4.metric("Прогноз привеса (ADG)", f"{predicted_adg_g:.0f} г/сут", f"Цель: {target_adg} г/сут")

tab1, tab2, tab3 = st.tabs(["📊 Баланс питания и состав смеси", "📈 Прогноз роста телёнка (до 90 дней)", "🫀 Физиология телёнка (база s006–s011)"])

with tab1:
    st.subheader("Сравнение исходного молока и обогащённой смеси (молоко + ЗЦМ)")
    df_mix = pd.DataFrame([
        {"Показатель": "Сухое вещество (% СВ)", "Исходное молоко": milk_dm_pct, "Смесь (Молоко + ЗЦМ)": mix_dm_pct, "Целевой коридор": "13.5 – 15.5%"},
        {"Показатель": "Показание рефрактометра (% Brix)", "Исходное молоко": brix_val, "Смесь (Молоко + ЗЦМ)": mix_brix_target, "Целевой коридор": "11.7 – 13.7% Brix"},
        {"Показатель": "Сырой протеин (г/л)", "Исходное молоко": round(milk_prot * 10.3, 1), "Смесь (Молоко + ЗЦМ)": round(cp_per_L_g, 1), "Целевой коридор": "42 – 52 г/л"},
        {"Показатель": "Сырой жир (г/л)", "Исходное молоко": round(milk_fat * 10.3, 1), "Смесь (Молоко + ЗЦМ)": round(fat_per_L_g, 1), "Целевой коридор": "40 – 50 г/л"},
        {"Показатель": "Обменная энергия (МДж ОЭ / л)", "Исходное молоко": round(((milk_fat*38.9 + milk_prot*23.8 + milk_lact*16.5)*10.3/1000)*0.93, 2), "Смесь (Молоко + ЗЦМ)": round(me_per_L_mj, 2), "Целевой коридор": "3.2 – 3.8 МДж/л"},
    ])
    st.dataframe(df_mix, use_container_width=True, hide_index=True)

    st.subheader(f"Суточный баланс питательных веществ (возраст {age_days} дн., вес {bw_kg:.1f} кг, t = {temp_c} °C)")
    if req["cold_stress_pct"] > 0:
        st.caption(f"Учтён холодовой стресс: затраты на поддержание увеличены на **+{req['cold_stress_pct']}%**.")
    df_bal = pd.DataFrame([
        {"Нутриент": "Обменная энергия (МДж ОЭ / сут)", "Потребность (на цель)": round(req["me_total_mj"], 2), "Поступает с рационом": round(me_supplied_mj, 2), "Обеспеченность (%)": round(me_supplied_mj / req["me_total_mj"] * 100, 1)},
        {"Нутриент": "Сырой протеин (г / сут)", "Потребность (на цель)": round(req["cp_total_g"], 1), "Поступает с рационом": round(cp_supplied_g, 1), "Обеспеченность (%)": round(cp_supplied_g / req["cp_total_g"] * 100, 1)},
    ])
    st.dataframe(df_bal, use_container_width=True, hide_index=True)
    st.info(f"**Лимитирующий фактор роста:** {limiting_factor}. Прогнозируемый среднесуточный привес: **{predicted_adg_g:.0f} г/сут**.")

with tab2:
    st.subheader("Прогноз динамики живой массы телёнка до 90-дневного возраста")
    days_grid = np.arange(age_days, 91)
    bw_proj = [bw_kg + (predicted_adg_g / 1000.0) * (d - age_days) for d in days_grid]
    bw_ref_curve = [lin2020_reference_bw(d) for d in days_grid]

    fig_g = go.Figure()
    fig_g.add_trace(go.Scatter(x=days_grid, y=bw_proj, mode="lines", name="Прогноз по вашему рациону (кг)", line=dict(color="forestgreen", width=3)))
    fig_g.add_trace(go.Scatter(x=days_grid, y=bw_ref_curve, mode="lines", name="Эталонная кривая КРС (Lin et al., 2020 — s006)", line=dict(color="gray", dash="dash", width=2)))
    fig_g.update_layout(xaxis_title="Возраст телёнка, дней", yaxis_title="Живая масса, кг", height=450, hovermode="x unified")
    st.plotly_chart(fig_g, use_container_width=True)
    st.metric("Ожидаемая живая масса к 90-му дню (отъём)", f"{bw_proj[-1]:.1f} кг", f"Эталон Lin et al. (2020): {bw_ref_curve[-1]:.1f} кг")

with tab3:
    st.subheader("Анатомо-физиологические показатели телёнка (из базы s007–s011)")
    co_calf = CALVES_PROF["systemic"]["Cardiac_Output_L_h_kg"]["mean"] * bw_kg
    hct_calf = CALVES_PROF["systemic"]["Hematocrit_pct"]["mean"]
    df_anat = pd.DataFrame([
        {"Показатель": "Сердечный выброс (s010)", "Значение": f"{co_calf:.1f} л/ч ({CALVES_PROF['systemic']['Cardiac_Output_L_h_kg']['mean']:.2f} л/ч/кг)"},
        {"Показатель": "Объём циркулирующей крови (s007)", "Значение": f"{db.calculate_organ_volume_L('pbpk_cattle_calves', 'Blood', bw_kg):.2f} л (6.91% ЖМ)"},
        {"Показатель": "Гематокрит (s011)", "Значение": f"{hct_calf:.1f}%"},
        {"Показатель": "Масса сычуга (s007)", "Значение": f"{db.calculate_organ_volume_L('pbpk_cattle_calves', 'Abomasum', bw_kg)*1000:.0f} г (безопасная выпойка ≤ {max_safe_meal_L:.2f} л)"},
        {"Показатель": "Масса рубца и сетки (s007)", "Значение": f"{db.calculate_organ_volume_L('pbpk_cattle_calves', 'Reticulorumen', bw_kg)*1000:.0f} г"},
        {"Показатель": "Масса печени (s007)", "Значение": f"{db.calculate_organ_volume_L('pbpk_cattle_calves', 'Liver', bw_kg):.2f} л (2.87% ЖМ)"},
    ])
    st.dataframe(df_anat, use_container_width=True, hide_index=True)