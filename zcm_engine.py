import math
from typing import Any, Dict, Tuple

# Расширенные сырьевые профили белка ЗЦМ (8 вариантов)
ZCM_PROTEIN_SOURCES = {
    "100% молочный белок (СОМ + сывороточный концентрат WPC)": {
        "dig_1_14": 0.95, "dig_15_30": 0.97, "dig_31_plus": 0.98,
        "osm_factor": 1.00, "risk_note": "Эталонная створаживаемость химозином и максимальная усвояемость с 1-го дня.",
    },
    "Молочный белок + сладкая сухая сыворотка (лактоза > 48%)": {
        "dig_1_14": 0.93, "dig_15_30": 0.95, "dig_31_plus": 0.96,
        "osm_factor": 1.08, "risk_note": "Хорошая усвояемость, но повышенная доля сывороточной золы и лактозы поднимает осмоляльность.",
    },
    "Молочный + деминерализованная сыворотка (D70/D90)": {
        "dig_1_14": 0.95, "dig_15_30": 0.97, "dig_31_plus": 0.98,
        "osm_factor": 0.92, "risk_note": "Сниженная осмотическая нагрузка на кишечник; оптимально для новорождённых и ослабленных телят.",
    },
    "Молочный + гидролизат пшеничного белка (растворимый)": {
        "dig_1_14": 0.83, "dig_15_30": 0.90, "dig_31_plus": 0.94,
        "osm_factor": 1.14, "risk_note": "Не створаживается в сычуге; короткие пептиды повышают осмоляльность раствора.",
    },
    "Молочный + концентрат соевого белка (SPC, до 20%)": {
        "dig_1_14": 0.76, "dig_15_30": 0.86, "dig_31_plus": 0.92,
        "osm_factor": 1.07, "risk_note": "До 14-го дня активность протеаз к сое низкая — возможен разжиженный стул.",
    },
    "Молочный + изолят соевого белка (SPI, очищенный)": {
        "dig_1_14": 0.81, "dig_15_30": 0.89, "dig_31_plus": 0.94,
        "osm_factor": 1.05, "risk_note": "Очищен от антипитательных факторов (ингибиторов трипсина), усваивается лучше SPC.",
    },
    "Молочный + картофельный / гороховый протеин": {
        "dig_1_14": 0.72, "dig_15_30": 0.83, "dig_31_plus": 0.90,
        "osm_factor": 1.10, "risk_note": "Рекомендуется вводить в рацион телят старше 21 дня.",
    },
    "Высокая доля растительных белков (соя/пшеница/горох > 35%)": {
        "dig_1_14": 0.60, "dig_15_30": 0.74, "dig_31_plus": 0.85,
        "osm_factor": 1.18, "risk_note": "Высокий риск осмотической и ферментативной диареи у телят младше 3 недель.",
    },
}

# Расширенные сырьевые профили жира ЗЦМ (6 вариантов)
ZCM_FAT_SOURCES = {
    "Молочный жир + кокосовое масло (премиум)": {"dig_1_14": 0.96, "dig_15_30": 0.98, "dig_31_plus": 0.98, "fat_osm": 1.00},
    "Кокосовое + пальмовое масло (спрей-сушка, лецитин)": {"dig_1_14": 0.92, "dig_15_30": 0.95, "dig_31_plus": 0.96, "fat_osm": 1.02},
    "Пальмовое + рапсовое / соевое масло (эмульгированное)": {"dig_1_14": 0.88, "dig_15_30": 0.92, "dig_31_plus": 0.95, "fat_osm": 1.04},
    "Кокосовое масло + говяжий / свиной жир (смешанный)": {"dig_1_14": 0.84, "dig_15_30": 0.90, "dig_31_plus": 0.94, "fat_osm": 1.05},
    "Животный жир (говяжий / свиной) + эмульгаторы": {"dig_1_14": 0.78, "dig_15_30": 0.87, "dig_31_plus": 0.92, "fat_osm": 1.07},
    "Негомогенизированные растительные жиры (грубая эмульсия)": {"dig_1_14": 0.70, "dig_15_30": 0.81, "dig_31_plus": 0.88, "fat_osm": 1.10},
}

# Физиологическое состояние телёнка
CALF_HEALTH_STATES = {
    "Здоровый (нормальный водно-солевой баланс)": {
        "me_mult": 1.00, "max_osm": 450.0, "crit_osm": 500.0, "dig_penalty": 0.00,
        "note": "Стандартный порог безопасной осмоляльности: 300–450 мОсм/кг H₂O.",
    },
    "Период адаптации / перегруппировка / вакцинация": {
        "me_mult": 1.08, "max_osm": 420.0, "crit_osm": 470.0, "dig_penalty": 0.03,
        "note": "Повышен расход энергии (+8%), желательно удерживать осмоляльность ≤ 420 мОсм/кг.",
    },
    "Лёгкая диарея / риск обезвоживания (стул разжижен)": {
        "me_mult": 1.12, "max_osm": 380.0, "crit_osm": 430.0, "dig_penalty": 0.10,
        "note": "Усвояемость снижена на 10%. Осмоляльность выпойки не должна превышать 380–400 мОсм/кг!",
    },
    "Острая диарея / сгущение крови (требуется регидратация)": {
        "me_mult": 1.18, "max_osm": 340.0, "crit_osm": 390.0, "dig_penalty": 0.18,
        "note": "КРИТИЧНО: избегать гипертонических смесей (> 350 мОсм/кг) и растительных белков!",
    },
}

STARTER_PRESETS = {
    "Престартер гранулированный (экструдированный, 20% СП)": {"dm_pct": 88.0, "cp_pct": 20.0, "me_mj_kg": 12.2, "starch_pct": 34.0, "dig_age_shift": 0},
    "Стартер КР-1 стандарт (18% СП)": {"dm_pct": 88.0, "cp_pct": 18.0, "me_mj_kg": 11.5, "starch_pct": 30.0, "dig_age_shift": 7},
    "Пользовательский комбикорм (ввести вручную)": {"dm_pct": 88.0, "cp_pct": 19.0, "me_mj_kg": 11.8, "starch_pct": 32.0, "dig_age_shift": 3},
}

ELECTROLYTE_PRESETS = {
    "Не добавлять электролит": {"dose_g_L": 0.0, "nacl_g_100g": 0.0, "kcl_g_100g": 0.0, "nahco3_g_100g": 0.0, "glucose_g_100g": 0.0, "glycine_g_100g": 0.0, "price_byn_kg": 0.0},
    "Регидратант стандарт (глюкоза + NaCl + KCl + сода)": {"dose_g_L": 25.0, "nacl_g_100g": 8.5, "kcl_g_100g": 3.0, "nahco3_g_100g": 6.5, "glucose_g_100g": 68.0, "glycine_g_100g": 8.0, "price_byn_kg": 18.0},
    "Регидратант с глицином (бессодовый, щадящий для сычуга)": {"dose_g_L": 22.0, "nacl_g_100g": 8.5, "kcl_g_100g": 3.0, "nahco3_g_100g": 0.0, "glucose_g_100g": 68.5, "glycine_g_100g": 16.0, "price_byn_kg": 24.0},
    "Пользовательский электролит (ввести состав в граммах)": {"dose_g_L": 20.0, "nacl_g_100g": 8.5, "kcl_g_100g": 3.0, "nahco3_g_100g": 6.0, "glucose_g_100g": 66.0, "glycine_g_100g": 8.5, "price_byn_kg": 20.0},
}

def get_age_digestibility(age_days: int, prot_src: str, fat_src: str, health_state: str = "Здоровый (нормальный водно-солевой баланс)") -> Tuple[float, float]:
    """Возвращает переваримость белка и жира ЗЦМ с учётом возраста, сырьевого состава и здоровья телёнка."""
    p_info = ZCM_PROTEIN_SOURCES[prot_src]
    f_info = ZCM_FAT_SOURCES[fat_src]
    pen = CALF_HEALTH_STATES.get(health_state, {}).get("dig_penalty", 0.0)
    if age_days <= 14:
        d_cp, d_fat = p_info["dig_1_14"], f_info["dig_1_14"]
    elif age_days <= 30:
        d_cp, d_fat = p_info["dig_15_30"], f_info["dig_15_30"]
    else:
        d_cp, d_fat = p_info["dig_31_plus"], f_info["dig_31_plus"]
    return max(0.40, d_cp - pen), max(0.45, d_fat - pen)


def elec_grams_to_mmol_100g(elec_cfg: Dict[str, float]) -> Dict[str, float]:
    """Переводит состав электролита из граммов на 100 г порошка в ммоль и мОсм."""
    nacl_g = float(elec_cfg.get("nacl_g_100g", 9.0))
    kcl_g = float(elec_cfg.get("kcl_g_100g", 3.0))
    nahco3_g = float(elec_cfg.get("nahco3_g_100g", 6.5))
    gluc_g = float(elec_cfg.get("glucose_g_100g", 65.0))
    gly_g = float(elec_cfg.get("glycine_g_100g", 8.0))

    na_mmol = (nacl_g / 58.44) * 1000.0 + (nahco3_g / 84.01) * 1000.0
    k_mmol = (kcl_g / 74.55) * 1000.0
    cl_mmol = (nacl_g / 58.44) * 1000.0 + (kcl_g / 74.55) * 1000.0
    hco3_mmol = (nahco3_g / 84.01) * 1000.0
    total_mosm_100g = na_mmol + k_mmol + cl_mmol + hco3_mmol + gluc_g * 5.551 + gly_g * 13.32
    return {
        "na_mmol": round(na_mmol, 1),
        "k_mmol": round(k_mmol, 1),
        "cl_mmol": round(cl_mmol, 1),
        "hco3_mmol": round(hco3_mmol, 1),
        "total_mosm_100g": round(total_mosm_100g, 1),
    }


def calculate_osmolality_mosm_kg(
    milk_lactose_g: float,
    milk_ash_g: float,
    milk_cp_g: float,
    zcm_lactose_g: float,
    zcm_ash_g: float,
    zcm_cp_g: float,
    zcm_fat_g: float,
    prot_osm_factor: float,
    fat_osm_factor: float,
    elec_cfg: Dict[str, float],
    elec_g_L: float,
    water_kg_in_L: float,
) -> float:
    if water_kg_in_L <= 0.1:
        return 0.0

    osm_lactose = (milk_lactose_g + zcm_lactose_g) * 2.921
    osm_minerals = (milk_ash_g + zcm_ash_g) * 8.20
    osm_milk_soluble_salts = 60.0 if milk_lactose_g > 10.0 else 0.0
    osm_peptides = osm_milk_soluble_salts + (milk_cp_g * 0.12 + zcm_cp_g * 0.22 * prot_osm_factor)
    osm_fat_emulsion = zcm_fat_g * 0.12 * fat_osm_factor

    el_ions = elec_grams_to_mmol_100g(elec_cfg)
    osm_elec = (elec_g_L / 100.0) * el_ions["total_mosm_100g"]

    total_mosm = osm_lactose + osm_minerals + osm_peptides + osm_fat_emulsion + osm_elec
    return round(total_mosm / water_kg_in_L, 1)

def evaluate_zcm_ration(
    age_days: int,
    bw_kg: float,
    temp_c: float,
    target_adg_g: float,
    milk_cfg: Dict[str, float],
    zcm_cfg: Dict[str, Any],
    zcm_g_per_L: float,
    starter_cfg: Dict[str, float],
    starter_kg_day: float,
    elec_cfg: Dict[str, float],
    elec_g_per_L: float,
    feedings_per_day: int,
    vol_per_feeding_L: float,
    econ_cfg: Dict[str, float],
    health_state: str = "Здоровый (нормальный водно-солевой баланс)",
    pbpk_phys: Dict[str, float] | None = None,
) -> Dict[str, Any]:
    """Полный нутрициологический, физиологический (с интеграцией PBPK) и экономический расчёт рациона телёнка."""
    p_phys = pbpk_phys or {}
    pbpk_blood_L = float(p_phys.get("blood_L", round(bw_kg * 0.078, 2)))
    pbpk_base_ht = float(p_phys.get("hematocrit_pct", 33.0))
    pbpk_abom_g = float(p_phys.get("abomasum_g", round(bw_kg * 3.8, 0)))
    pbpk_liver_g = float(p_phys.get("liver_g", round(bw_kg * 28.7, 0)))
    pbpk_kidneys_g = float(p_phys.get("kidneys_g", round(bw_kg * 5.2, 0)))
    pbpk_co_lh = float(p_phys.get("cardiac_output_lh", round(bw_kg * 6.8, 1)))

    feeding_method = str(econ_cfg.get("feeding_method", "nipple"))  # nipple | bucket | auto
    mix_temp_c = float(econ_cfg.get("mix_temp_c", 39.0))
    ebw = 0.94 * bw_kg
    lct = 15.0 if age_days < 21 else 5.0
    cold_factor = 1.0 + max(0.0, (lct - temp_c) * 0.02)
    h_info = CALF_HEALTH_STATES.get(health_state, CALF_HEALTH_STATES["Здоровый (нормальный водно-солевой баланс)"])

    me_maint = 0.418 * (ebw ** 0.75) * cold_factor * h_info["me_mult"]
    adg_target_kg = target_adg_g / 1000.0
    me_gain_target = (4.184 * (0.84 * (ebw ** 0.355) * (adg_target_kg ** 1.2))) / 0.69
    me_req_total = me_maint + me_gain_target

    cp_maint = 6.25 * (0.0125 * bw_kg + 0.0045 * (bw_kg ** 0.75)) * 10.0
    cp_gain_target = (adg_target_kg * 185.0) / 0.80
    cp_req_total = cp_maint + cp_gain_target

    if "custom_dig_1_14" in zcm_cfg:
        pen = CALF_HEALTH_STATES.get(health_state, {}).get("dig_penalty", 0.0)
        raw_d = zcm_cfg["custom_dig_1_14"] if age_days <= 14 else (zcm_cfg["custom_dig_15_30"] if age_days <= 30 else zcm_cfg["custom_dig_31_plus"])
        dig_cp_zcm = max(0.40, raw_d - pen)
        dig_fat_zcm = max(0.45, (0.93 if age_days <= 14 else 0.96) - pen)
        prot_osm_f = float(zcm_cfg.get("custom_osm_factor", 1.0))
        fat_osm_f = 1.02
    else:
        dig_cp_zcm, dig_fat_zcm = get_age_digestibility(age_days, zcm_cfg["prot_src"], zcm_cfg["fat_src"], health_state)
        prot_osm_f = ZCM_PROTEIN_SOURCES[zcm_cfg["prot_src"]]["osm_factor"]
        fat_osm_f = ZCM_FAT_SOURCES[zcm_cfg["fat_src"]].get("fat_osm", 1.0)

    zcm_fiber_pct = float(zcm_cfg.get("fiber_pct", 0.5))
    fiber_limit = 0.8 if age_days <= 14 else (1.8 if age_days <= 30 else 3.5)
    fiber_excess = max(0.0, zcm_fiber_pct - fiber_limit)
    fiber_penalty = fiber_excess * (0.035 if "диарея" in health_state.lower() else 0.018)
    dig_cp_zcm = max(0.40, dig_cp_zcm - fiber_penalty)
    dig_fat_zcm = max(0.45, dig_fat_zcm - fiber_penalty * 0.8)

    milk_m_g = 1030.0
    m_dm_g = milk_m_g * (milk_cfg["dm_pct"] / 100.0)
    m_cp_g = milk_m_g * (milk_cfg["protein_pct"] / 100.0)
    m_fat_g = milk_m_g * (milk_cfg["fat_pct"] / 100.0)
    m_lact_g = milk_m_g * (milk_cfg["lactose_pct"] / 100.0)
    m_ash_g = milk_m_g * (milk_cfg["ash_pct"] / 100.0)

    z_dm_g = zcm_g_per_L * (zcm_cfg["dm_pct"] / 100.0)
    z_cp_g = zcm_g_per_L * (zcm_cfg["cp_pct"] / 100.0)
    z_fat_g = zcm_g_per_L * (zcm_cfg["fat_pct"] / 100.0)
    z_lact_g = zcm_g_per_L * (zcm_cfg["lactose_pct"] / 100.0)
    z_ash_g = zcm_g_per_L * (zcm_cfg["ash_pct"] / 100.0)

    elec_in_water = bool(elec_cfg.get("in_water_mode", True))
    elec_method = str(elec_cfg.get("elec_method", "nipple"))  # nipple | bucket
    elec_in_milk_g = 0.0 if elec_in_water else elec_g_per_L

    total_mass_g = milk_m_g + zcm_g_per_L + elec_in_milk_g
    vol_factor = 1.0 + (zcm_g_per_L + elec_in_milk_g) * 0.00065

    mix_dm_pct = ((m_dm_g + z_dm_g + elec_in_milk_g * 0.96) / total_mass_g) * 100.0
    water_kg_in_L = (total_mass_g - (m_dm_g + z_dm_g + elec_in_milk_g * 0.96)) / 1000.0

    osmolality = calculate_osmolality_mosm_kg(
        m_lact_g, m_ash_g, m_cp_g, z_lact_g, z_ash_g, z_cp_g, z_fat_g,
        prot_osm_f, fat_osm_f, elec_cfg, elec_in_milk_g, water_kg_in_L
    )
    el_ions_info = elec_grams_to_mmol_100g(elec_cfg)
    elec_water_osm = round((elec_g_per_L / 100.0) * el_ions_info["total_mosm_100g"], 1) if elec_g_per_L > 0 else 0.0
    # Разница сильных ионов SID = [Na+] + [K+] - [Cl-] (мЭкв/л, Constable 2003/2009; оптимум 60-80 мЭкв/л)
    elec_sid_meq_l = round((elec_g_per_L / 100.0) * (el_ions_info["na_mmol"] + el_ions_info["k_mmol"] - el_ions_info["cl_mmol"]), 1) if elec_g_per_L > 0 else 0.0
    elec_has_bicarb = (float(elec_cfg.get("nahco3_g_100g", 0.0)) > 0.5)

    milk_dig_pen = h_info["dig_penalty"]
    m_dig_fat = max(0.75, 0.96 - milk_dig_pen)
    m_dig_cp = max(0.75, 0.95 - milk_dig_pen)
    m_dig_lac = max(0.80, 0.98 - milk_dig_pen * 0.7)

    # Спазм сосудов слизистой сычуга/тонкого кишечника при холодной смеси (< 37 °C) снижает гиперемию ЖКТ и скорость всасывания
    cold_mix_abs_mult = max(0.86, 1.0 - max(0.0, 37.0 - mix_temp_c) * 0.022)
    me_milk_1L = ((m_fat_g * 38.9 * m_dig_fat + m_cp_g * 23.8 * m_dig_cp + m_lact_g * 16.5 * m_dig_lac) / 1000.0) * cold_mix_abs_mult
    me_zcm_1L = ((z_fat_g * 38.9 * dig_fat_zcm + z_cp_g * 23.8 * dig_cp_zcm + z_lact_g * 16.5 * 0.96) / 1000.0) * cold_mix_abs_mult
    me_elec_1L = (elec_g_per_L * (elec_cfg.get("glucose_g_100g", 0.0) / 100.0) * 15.7) / 1000.0
    me_per_L = (me_milk_1L + me_zcm_1L + me_elec_1L) / vol_factor
    eff_cp_per_L = ((m_cp_g * (m_dig_cp / 0.95) + z_cp_g * (dig_cp_zcm / 0.95)) / vol_factor) * cold_mix_abs_mult

    if "dig_1_14" in starter_cfg:
        rumen_dev_factor = starter_cfg["dig_1_14"] if age_days <= 14 else (starter_cfg["dig_15_30"] if age_days <= 30 else starter_cfg["dig_31_plus"])
    else:
        rumen_dev_factor = min(1.0, max(0.35, (age_days - starter_cfg.get("dig_age_shift", 0)) / 28.0))
    me_starter = starter_kg_day * starter_cfg["me_mj_kg"] * rumen_dev_factor
    eff_cp_starter = starter_kg_day * (starter_cfg["cp_pct"] * 10.0) * 0.75 * rumen_dev_factor

    base_milk_L_used = feedings_per_day * vol_per_feeding_L
    daily_mix_L = base_milk_L_used * vol_factor
    zcm_kg_day = (base_milk_L_used * zcm_g_per_L) / 1000.0
    elec_water_L_day = float(elec_cfg.get("water_vol_L", 1.5)) if (elec_in_water and elec_g_per_L > 0) else 0.0
    elec_kg_day = ((elec_water_L_day if elec_in_water else base_milk_L_used) * elec_g_per_L) / 1000.0

    me_supplied = daily_mix_L * me_per_L + me_starter
    cp_supplied = daily_mix_L * eff_cp_per_L + eff_cp_starter

    me_for_gain = max(0.0, me_supplied - me_maint)
    adg_me = (((me_for_gain * 0.69) / 4.184) / (0.84 * (ebw ** 0.355))) ** (1.0 / 1.2) * 1000.0 if me_for_gain > 0 else 0.0
    cp_for_gain = max(0.0, cp_supplied - cp_maint)
    adg_cp = ((cp_for_gain * 0.80) / 185.0) * 1000.0

    pred_adg_g = round(min(adg_me, adg_cp), 0)
    lim_factor = "Обменная энергия (ОЭ)" if adg_me < adg_cp else "Усвояемый протеин"

    me_ctrl = base_milk_L_used * me_milk_1L + me_starter
    cp_ctrl = base_milk_L_used * m_cp_g * (m_dig_cp / 0.95) + eff_cp_starter
    adg_me_c = (((max(0.0, me_ctrl - me_maint) * 0.69) / 4.184) / (0.84 * (ebw ** 0.355))) ** (1.0 / 1.2) * 1000.0 if me_ctrl > me_maint else 0.0
    adg_cp_c = ((max(0.0, cp_ctrl - cp_maint) * 0.80) / 185.0) * 1000.0
    ctrl_adg_g = round(min(adg_me_c, adg_cp_c), 0)

    is_market_milk = econ_cfg["is_market_milk"]
    milk_unit_price = econ_cfg["price_market_milk"] if is_market_milk else econ_cfg["price_lowgrade_milk"]
    live_weight_price = float(econ_cfg.get("price_live_kg", 9.50))

    zcm_kg_day_r = round(zcm_kg_day, 4)
    zcm_g_day_r = round(zcm_kg_day_r * 1000.0, 1)

    cost_milk_day = round(base_milk_L_used * milk_unit_price, 2)
    cost_zcm_day = round(zcm_kg_day_r * zcm_cfg["price_byn_kg"], 2)
    cost_starter_day = round(starter_kg_day * econ_cfg["price_starter_kg"], 2)
    cost_elec_day = round(elec_kg_day * elec_cfg.get("price_byn_kg", 0.0), 2)

    total_feed_cost_day = round(cost_milk_day + cost_zcm_day + cost_starter_day + cost_elec_day, 2)
    cost_per_kg_gain = round(total_feed_cost_day / (pred_adg_g / 1000.0), 2) if pred_adg_g > 50 else 0.0

    ctrl_cost_day = round(cost_milk_day + cost_starter_day, 2)
    ctrl_cost_per_kg_gain = round(ctrl_cost_day / (ctrl_adg_g / 1000.0), 2) if ctrl_adg_g > 50 else 0.0

    adg_no_st_me = (((max(0.0, (daily_mix_L * me_per_L) - me_maint) * 0.69) / 4.184) / (0.84 * (ebw ** 0.355))) ** (1.0 / 1.2) * 1000.0 if (daily_mix_L * me_per_L) > me_maint else 0.0
    adg_no_st_cp = ((max(0.0, (daily_mix_L * eff_cp_per_L) - cp_maint) * 0.80) / 185.0) * 1000.0
    pred_adg_no_starter = round(min(adg_no_st_me, adg_no_st_cp), 0)
    starter_extra_adg_g = max(0.0, pred_adg_g - pred_adg_no_starter)

    n_calves = int(econ_cfg["n_calves"])
    period_days = int(econ_cfg["period_days"])

    total_cost_group_period = round(total_feed_cost_day * n_calves * period_days, 2)
    zcm_kg_group_day = round(zcm_kg_day_r * n_calves, 2)
    zcm_kg_group_period = round(zcm_kg_group_day * period_days, 1)
    base_milk_L_group_period = round(base_milk_L_used * n_calves * period_days, 1)

    total_gain_group_kg = round((pred_adg_g / 1000.0) * n_calves * period_days, 1)
    extra_adg_g_day = max(0.0, pred_adg_g - ctrl_adg_g)
    extra_gain_group_kg = round((extra_adg_g_day / 1000.0) * n_calves * period_days, 1)

    # Эффект от ЗЦМ: на товарном молоке — экономия на себестоимости всего привеса; на несортовом — стоимость доп. привеса минус затраты на ЗЦМ
    if is_market_milk:
        zcm_cost_saving_byn = round((ctrl_cost_per_kg_gain - cost_per_kg_gain) * total_gain_group_kg, 2)
    else:
        zcm_cost_saving_byn = round(extra_gain_group_kg * live_weight_price - (cost_zcm_day * n_calves * period_days), 2)
    starter_gain_kg_period = round((starter_extra_adg_g / 1000.0) * n_calves * period_days, 1)
    starter_effect_byn = round(starter_gain_kg_period * live_weight_price - (cost_starter_day * n_calves * period_days), 2)
    elec_effect_byn = round((n_calves * (period_days / 7.0) * 3.20 - (cost_elec_day * n_calves * period_days)), 2) if elec_g_per_L > 0 else 0.0
    total_combined_effect_byn = round(zcm_cost_saving_byn + max(0.0, starter_effect_byn) + max(0.0, elec_effect_byn), 2)

    dyn_bw = float(bw_kg)
    dyn_zcm_kg_total = 0.0
    dyn_starter_kg_total = 0.0
    dyn_milk_L_total = 0.0
    dyn_cost_total = 0.0
    for d_step in range(period_days):
        cur_age = age_days + d_step
        wean_mult = 1.0 if cur_age <= 45 else max(0.4, 1.0 - (cur_age - 45) * 0.025)
        day_milk_L = base_milk_L_used * wean_mult
        day_zcm_kg = (day_milk_L * zcm_g_per_L) / 1000.0
        auto_starter_kg = max(starter_kg_day, round(max(0.0, (cur_age - 7) * 0.025 * (dyn_bw / 50.0)), 2))
        day_cost = day_milk_L * milk_unit_price + day_zcm_kg * zcm_cfg["price_byn_kg"] + auto_starter_kg * econ_cfg["price_starter_kg"] + cost_elec_day

        dyn_milk_L_total += day_milk_L
        dyn_zcm_kg_total += day_zcm_kg
        dyn_starter_kg_total += auto_starter_kg
        dyn_cost_total += day_cost
        dyn_bw += (pred_adg_g / 1000.0)

    # --- ПОТРЕБНОСТЬ В ОБЩЕМ СУХОМ ВЕЩЕСТВЕ (ПСВ, кг/сут), ГОТОВНОСТЬ К ОТЪЁМУ И КОРМОКУХНЯ ---
    dmi_liquid_kg = round((base_milk_L_used * m_dm_g + zcm_kg_day * 1000.0 * (zcm_cfg["dm_pct"] / 100.0) + elec_in_milk_g * base_milk_L_used * 0.96) / 1000.0, 3)
    dmi_starter_kg = round(starter_kg_day * (starter_cfg.get("dm_pct", 88.0) / 100.0), 3)
    dmi_total_kg = round(dmi_liquid_kg + dmi_starter_kg, 3)
    dmi_target_pct_bw = min(3.0, 1.95 + max(0, age_days - 7) * 0.018)
    dmi_req_kg = round(bw_kg * (dmi_target_pct_bw / 100.0), 2)
    dmi_pct_bw_fact = round((dmi_total_kg / max(15.0, bw_kg)) * 100.0, 2)
    starter_share_dmi_pct = round((dmi_starter_kg / max(0.05, dmi_total_kg)) * 100.0, 1)

    if starter_kg_day >= 1.5 and age_days >= 49:
        weaning_status = "Готов к плавному отъёму (стартер ≥ 1.5 кг/сут, рубец сформирован)"
        weaning_code = "ok"
    elif starter_kg_day >= 0.8 and age_days >= 35:
        weaning_status = "Переходная фаза к отъёму (наращивайте стартер до 1.5 кг/сут 3 дня подряд)"
        weaning_code = "warn"
    else:
        weaning_status = "Рано для отъёма (основу энергии и белка обеспечивает жидкая выпойка)"
        weaning_code = "bad"

    meal_milk_group_L = round(vol_per_feeding_L * n_calves, 1)
    meal_zcm_group_kg = round((vol_per_feeding_L * zcm_g_per_L * n_calves) / 1000.0, 2)
    meal_mix_group_L = round(meal_milk_group_L * vol_factor, 1)
    prep_temp_c = round(39.5 + (zcm_g_per_L / 1030.0) * (39.5 - 20.0) * 0.45 + 2.5, 1)

    # --- ПОЛНАЯ КЛИНИКО-ПАТОГЕНЕТИЧЕСКАЯ МОДЕЛЬ (12 СИНДРОМОВ И ПЕРСПЕКТИВА ПОСЛЕДСТВИЙ) ---
    max_safe_dm_pct = 15.0 if ("диарея" in health_state.lower() or "адаптации" in health_state.lower() or age_days <= 14) else 15.5
    undig_cp_g_day = round(base_milk_L_used * (z_cp_g * max(0.0, 1.0 - dig_cp_zcm) + m_cp_g * max(0.0, 1.0 - m_dig_cp)), 1)

    # Фактическая массовая доля сухого вещества ЗЦМ в жидкой смеси (при дозе 0 г/л равна строго 0.0)
    zcm_dm_share = (z_dm_g / max(1.0, m_dm_g + z_dm_g)) if zcm_g_per_L > 0 else 0.0
    eff_dig_cp_mix = (m_cp_g * m_dig_cp + z_cp_g * dig_cp_zcm) / max(1.0, m_cp_g + z_cp_g)
    eff_dig_fat_mix = (m_fat_g * m_dig_fat + z_fat_g * dig_fat_zcm) / max(1.0, m_fat_g + z_fat_g)

    base_risk = 42.0 if "лёгкая диарея" in health_state.lower() else (72.0 if "острая диарея" in health_state.lower() else (10.0 if "адаптации" in health_state.lower() else 3.0))
    age_mult = 1.35 if age_days <= 14 else (1.15 if age_days <= 25 else 0.85)
    is_acute_diar = ("острая диарея" in health_state.lower())
    # Аллометрическая поправка ёмкости сычуга через массу пустого сычуга из PBPK (эталон 3.8 г/кг ЖМ)
    abom_rel_factor = min(1.08, max(0.90, (pbpk_abom_g / max(10.0, bw_kg)) / 3.8))
    safe_meal_vol = bw_kg * (0.055 if is_acute_diar else 0.085) * abom_rel_factor
    soft_meal_vol = bw_kg * (0.048 if is_acute_diar else 0.078) * abom_rel_factor
    me_ratio = me_supplied / max(0.1, me_req_total)
    cp_ratio = cp_supplied / max(1.0, cp_req_total)

    # Влияние техники выпойки (открытое ведро до 28 дн. не смыкает жёлоб у 25–45% телят, Dirksen et al., 1985) и температуры смеси (< 37 °C)
    bucket_groove_pen = 18.5 if (feeding_method == "bucket" and age_days <= 28) else (8.5 if (feeding_method == "bucket" and age_days <= 42) else 0.0)
    cold_groove_pen = max(0.0, (37.0 - mix_temp_c) * 4.8)
    hot_burn_pen = max(0.0, (mix_temp_c - 41.0) * 6.0)
    s_rumen_drink = round(min(94.0, max(1.5, 2.0 + bucket_groove_pen + cold_groove_pen + hot_burn_pen + max(0.0, (vol_per_feeding_L - soft_meal_vol) * 52.0) + max(0.0, (vol_per_feeding_L - safe_meal_vol) * 85.0))), 1)
    s_tympany = round(min(92.0, max(1.5, 2.0 + max(0.0, (mix_dm_pct - max_safe_dm_pct) * 19.0 * age_mult) + max(0.0, fiber_excess * 14.0 * zcm_dm_share))), 1)
    bicarb_g_in_L = (elec_g_per_L * float(elec_cfg.get("nahco3_g_100g", 0.0)) / 100.0) if (not elec_in_water and elec_g_per_L > 0) else 0.0
    elec_curd_pen = (bicarb_g_in_L * 18.0) if bicarb_g_in_L > 0.05 else (5.0 if (not elec_in_water and elec_g_per_L > 0) else 0.0)
    s_curd_fail = round(min(92.0, max(2.0, 2.0 + elec_curd_pen + max(0.0, (0.91 - eff_dig_cp_mix) * 145.0 * (0.4 + 0.6 * zcm_dm_share)))), 1)

    undig_g_per_kg = undig_cp_g_day / max(20.0, bw_kg)
    putref_thresh = 0.31 if age_days <= 21 else 0.42
    s_putrefactive = max(0.0, (undig_g_per_kg - putref_thresh) * 175.0 * age_mult) + (max(0.0, (cp_ratio - 1.05) * 95.0) if eff_dig_cp_mix < 0.88 else 0.0)
    s_putrefactive = round(min(95.0, max(2.0, base_risk * 0.55 + s_putrefactive)), 1)

    heat_stress_osm = max(0.0, (temp_c - 25.0) * 4.5) if not (elec_in_water and elec_g_per_L > 0) else max(0.0, (temp_c - 25.0) * 1.5)
    milk_risk_lvl = str(econ_cfg.get("milk_risk", "low"))
    mastitis_gi_pen = 26.0 if milk_risk_lvl == "high" else (8.0 if milk_risk_lvl == "medium" else 0.0)
    if mastitis_gi_pen > 0:
        s_putrefactive = round(min(95.0, s_putrefactive + mastitis_gi_pen), 1)
        s_curd_fail = round(min(92.0, s_curd_fail + mastitis_gi_pen * 0.75), 1)

    s_osmotic = max(0.0, (osmolality - h_info["max_osm"]) * 0.50) + max(0.0, (mix_dm_pct - max_safe_dm_pct) * 7.0) + heat_stress_osm
    if elec_in_water and elec_g_per_L > 0 and 280.0 <= elec_water_osm <= 420.0:
        s_osmotic = max(0.0, s_osmotic - 8.0)
    s_osmotic = round(min(95.0, max(2.0, base_risk * 0.50 + s_osmotic)), 1)

    non_milk_carb_pen = max(0.0, (0.93 - dig_cp_zcm) * 210.0 * zcm_dm_share) if age_days <= 21 else 0.0
    s_carb_diarrhea = round(min(90.0, max(1.5, 2.0 + non_milk_carb_pen + max(0.0, fiber_excess * 18.0 * zcm_dm_share))), 1)

    fat_maldig = max(0.0, (0.90 - eff_dig_fat_mix) * 180.0 * age_mult * (0.35 + 0.65 * zcm_dm_share))
    cold_lipid_stress = max(0.0, (lct - temp_c) * 1.4) if me_ratio < 0.96 else 0.0
    s_steatosis = round(min(85.0, max(1.5, 2.0 + fat_maldig + cold_lipid_stress)), 1)

    # Сброс содового электролита из ведра в рубец защелачивает рубец (pH > 7.2) и подавляет микрофлору
    bicarb_rumen_pen = 14.0 if (elec_g_per_L > 0 and elec_in_water and elec_has_bicarb and elec_method == "bucket" and age_days <= 35) else 0.0
    s_dlactate = round(min(88.0, max(1.0, bicarb_rumen_pen + (s_rumen_drink * 0.35 + s_carb_diarrhea * 0.30 + (12.0 if "диарея" in health_state.lower() else 0.0)))), 1)
    cold_gap = max(0.0, lct - temp_c)
    if cold_gap > 0:
        cold_base = cold_gap * (0.75 if me_ratio >= 1.0 else 2.4)
        s_cold_deficit = round(min(92.0, max(2.0, cold_base + max(0.0, (0.98 - me_ratio) * 125.0))), 1)
    else:
        s_cold_deficit = 1.5

    bio_mult = float(econ_cfg.get("biosecurity_mult", 1.0))
    bio_pen = (bio_mult - 1.0) * 26.0
    # Инфекционное давление среды усиливает только реально превышающий норму (>8%) риск диареи, не создавая ложных срабатываний на чистом рационе
    if s_putrefactive > 8.0:
        s_putrefactive = round(min(95.0, 8.0 + (s_putrefactive - 8.0) * (1.0 + (bio_mult - 1.0) * 0.55)), 1)
    if s_osmotic > 8.0:
        s_osmotic = round(min(95.0, 8.0 + (s_osmotic - 8.0) * (1.0 + (bio_mult - 1.0) * 0.35)), 1)

    colostrum_brix = float(econ_cfg.get("colostrum_brix", 24.0))
    colostrum_vol = float(econ_cfg.get("colostrum_vol_L", 3.5))
    colostrum_pen = 0.0
    if colostrum_brix < 22.0:
        colostrum_pen += (22.0 - colostrum_brix) * 4.5
    if colostrum_vol < 3.0:
        colostrum_pen += (3.0 - colostrum_vol) * 6.0
    imm_window = (14.0 if 14 <= age_days <= 35 else 4.0) + colostrum_pen + bio_pen
    nutr_def_pen = max(0.0, (0.96 - me_ratio) * 120.0) + max(0.0, (0.96 - cp_ratio) * 120.0)
    s_immunosupp = round(min(94.0, max(3.0, imm_window + nutr_def_pen + max(0.0, s_putrefactive - 5.0) * 0.25)), 1)

    no_starter_pen = max(0.0, (age_days - 7) * 1.4) if starter_kg_day < 0.05 else max(0.0, (0.25 - starter_kg_day) * 45.0) if age_days > 14 else 0.0
    high_milk_supp = max(0.0, (daily_mix_L - 8.5) * 8.0) + max(0.0, (mix_dm_pct - 15.5) * 10.0)
    s_rumen_delay = round(min(94.0, max(2.0, 3.0 + no_starter_pen + high_milk_supp + bicarb_rumen_pen * 0.85)), 1)

    pure_milk_iron_pen = 18.0 if (zcm_g_per_L < 15.0 and starter_kg_day < 0.15 and age_days > 28) else 3.0
    age_iron_drain = max(0.0, (age_days - 28) * 0.5) if (zcm_g_per_L < 15.0 and starter_kg_day < 0.25) else 0.0
    s_anemia = round(min(75.0, max(2.0, pure_milk_iron_pen + age_iron_drain)), 1)

    syndromes_map = {
        "1. Несостоятельность пищеводного жёлоба («руминальное питьё»)": s_rumen_drink,
        "2. Тимпания сычуга и клостридиоз (энтеротоксемия)": s_tympany,
        "3. Срыв сычужного створаживания (гипохимозинемия)": s_curd_fail,
        "4. Гнилостная диарея и аммиачный токсикоз": s_putrefactive,
        "5. Осмотическая диарея и гипернатриемическая дегидратация": s_osmotic,
        "6. Ферментативная (углеводная) диарея": s_carb_diarrhea,
        "7. Алиментарный стеатоз печени и стеаторея": s_steatosis,
        "8. Метаболический D-лактатный ацидоз": s_dlactate,
        "9. Холодовой энергетический дефицит и истощение бурого жира": s_cold_deficit,
        "10. Нутритивная иммуносупрессия («иммунная яма» 14–35 дн.)": s_immunosupp,
        "11. Задержка морфогенеза рубца («послеотъёмная яма»)": s_rumen_delay,
        "12. Алиментарная анемия и микроэлементный дефицит": s_anemia,
    }
    sorted_syndromes = sorted(syndromes_map.items(), key=lambda item: (-item[1], item[0]))
    overall_top_syndrome, overall_top_syndrome_pct = sorted_syndromes[0]
    main_risk_driver = overall_top_syndrome
    diarrhea_risk_pct = round(overall_top_syndrome_pct, 1)

    # Все синдромы, попавшие в жёлтую (>15%) и красную (>30%) зоны, в порядке убывания (без номеров)
    elevated_syndromes = [
        (k.split(". ", 1)[-1], round(v, 1))
        for k, v in sorted_syndromes
        if v > 15.0
    ]
    if elevated_syndromes:
        risk_summary_text = "; ".join(f"{v:.1f}% — {name}" for name, v in elevated_syndromes)
    else:
        risk_summary_text = f"{diarrhea_risk_pct:.1f}% — {overall_top_syndrome.split('. ', 1)[-1]}"

    # Кумулятивный эффект всех синдромов в жёлтой/красной зоне (>15%) на потери привеса, сохранность и экономику
    extra_syndromes_burden = sum(max(0.0, v - 15.0) for _, v in sorted_syndromes[1:])
    combined_morbidity_pct = round(min(96.0, diarrhea_risk_pct + extra_syndromes_burden * 0.35), 1)

    risk_excess = max(0.0, combined_morbidity_pct - 15.0) / 100.0
    adg_loss_g_day = round(pred_adg_g * risk_excess * 0.45, 0)
    group_gain_loss_kg = round((adg_loss_g_day / 1000.0) * n_calves * period_days, 1)

    effective_adg_g = max(150.0, pred_adg_g - adg_loss_g_day)
    adg_gap_vs_target = max(0.0, target_adg_g - effective_adg_g)
    first_lact_milk_loss_kg = round((adg_gap_vs_target / 100.0) * 950.0, 0)
    calving_delay_months = round((adg_gap_vs_target / 100.0) * 0.65, 1)

    # Синергизм иммуносупрессии (№10) и желудочно-кишечных/метаболических синдромов (№1–№8)
    max_gi_met_risk = max(s_rumen_drink, s_tympany, s_curd_fail, s_putrefactive, s_osmotic, s_carb_diarrhea, s_steatosis, s_dlactate)
    imm_gi_synergy = 1.0 + (
        min(0.45, ((s_immunosupp - 15.0) / 50.0) * ((max_gi_met_risk - 15.0) / 50.0) * 0.85)
        if (s_immunosupp > 15.0 and max_gi_met_risk > 15.0) else 0.0
    )

    pathogen_suscept_pct = round(min(95.0, max(6.0, (s_immunosupp * 0.65 + combined_morbidity_pct * 0.35) * (1.0 + (imm_gi_synergy - 1.0) * 0.4))), 1)
    age_leth_mult = 1.6 if age_days <= 14 else (1.1 if age_days <= 28 else 0.65)
    mortality_risk_pct = round(min(48.0, max(0.5, (combined_morbidity_pct * 0.15 + s_tympany * 0.18 + s_dlactate * 0.14) * age_leth_mult * 0.45 * imm_gi_synergy)), 1)
    expected_herd_survival_pct = round(100.0 - mortality_risk_pct, 1)

    if diarrhea_risk_pct <= 15.0 and max(syndromes_map.values()) <= 18.0:
        treatment_complexity = "Низкая (лечение не требуется; плановая профилактика)"
        vet_cost_est_byn = 0.0
    elif diarrhea_risk_pct <= 32.0:
        treatment_complexity = "Умеренная (коррекция рецептуры + оральные электролиты + пробиотики, ~15 BYN/гол)"
        vet_cost_est_byn = 15.0
    elif diarrhea_risk_pct <= 55.0:
        treatment_complexity = "Высокая (курс антибиотиков + НПВС + регидратация + период ожидания по PBPK, ~52 BYN/гол)"
        vet_cost_est_byn = 52.0
    else:
        treatment_complexity = "Критическая (интенсивная в/в инфузия, антибактериальная/антитоксическая терапия, риск падежа, ~105 BYN/гол)"
        vet_cost_est_byn = 105.0

    # Интеграция PBPK-гемодинамики, ОЦК, гематокрита (Ht) и почечной потребности в свободной воде
    dehyd_pct_bw = (
        (6.5 if is_acute_diar else (3.5 if "лёгкая диарея" in health_state.lower() else 0.0))
        + max(0.0, (osmolality - h_info["max_osm"]) * 0.025)
        + max(0.0, (temp_c - 25.0) * 0.25)
    )
    if elec_in_water and elec_g_per_L > 0 and 280.0 <= elec_water_osm <= 420.0:
        dehyd_pct_bw = max(0.0, dehyd_pct_bw - 2.2)
    dehyd_pct_bw = round(min(11.5, dehyd_pct_bw), 1)
    plasma_deficit_L = round((bw_kg * (dehyd_pct_bw / 100.0)) * 0.35, 2)
    proj_hematocrit_pct = round(min(52.0, pbpk_base_ht * (pbpk_blood_L / max(0.8, pbpk_blood_L - plasma_deficit_L))), 1)
    renal_water_need_L = round(max(0.5, (bw_kg * 0.09) + starter_kg_day * 3.5 + max(0.0, (osmolality - 350.0) * 0.008) + max(0.0, (temp_c - 20.0) * 0.12)), 2)

    fcr_dm_kg_per_gain = round(dmi_total_kg / max(0.10, effective_adg_g / 1000.0), 2)
    roi_gain_pct = round(((live_weight_price - cost_per_kg_gain) / max(0.1, cost_per_kg_gain)) * 100.0, 1) if cost_per_kg_gain > 0 else 0.0

    expected_sick_calves = round(n_calves * (combined_morbidity_pct / 100.0), 1)
    vet_cost_group_byn = round(expected_sick_calves * vet_cost_est_byn, 2)
    disease_gain_loss_byn = round(group_gain_loss_kg * live_weight_price, 2)
    mortality_loss_byn = round(n_calves * (mortality_risk_pct / 100.0) * bw_kg * live_weight_price, 2)
    net_combined_effect_byn = round(total_combined_effect_byn - vet_cost_group_byn - disease_gain_loss_byn - mortality_loss_byn, 2)

    return {
        "elec_sid_meq_l": elec_sid_meq_l,
        "elec_has_bicarb": elec_has_bicarb,
        "elec_method": elec_method,
        "fcr_dm_kg_per_gain": fcr_dm_kg_per_gain,
        "roi_gain_pct": roi_gain_pct,
        "pbpk_blood_L": round(pbpk_blood_L, 2),
        "pbpk_base_ht": round(pbpk_base_ht, 1),
        "proj_hematocrit_pct": proj_hematocrit_pct,
        "dehyd_pct_bw": dehyd_pct_bw,
        "plasma_deficit_L": plasma_deficit_L,
        "renal_water_need_L": renal_water_need_L,
        "pbpk_abom_g": round(pbpk_abom_g, 0),
        "pbpk_liver_g": round(pbpk_liver_g, 0),
        "pbpk_kidneys_g": round(pbpk_kidneys_g, 0),
        "pbpk_co_lh": round(pbpk_co_lh, 1),
        "potential_adg_g": pred_adg_g,
        "effective_adg_g": round(effective_adg_g, 0),
        "net_combined_effect_byn": net_combined_effect_byn,
        "mix_dm_pct": round(mix_dm_pct, 2),
        "dmi_liquid_kg": dmi_liquid_kg,
        "dmi_starter_kg": dmi_starter_kg,
        "dmi_total_kg": dmi_total_kg,
        "dmi_req_kg": dmi_req_kg,
        "dmi_pct_bw_fact": dmi_pct_bw_fact,
        "starter_share_dmi_pct": starter_share_dmi_pct,
        "weaning_status": weaning_status,
        "weaning_code": weaning_code,
        "meal_milk_group_L": meal_milk_group_L,
        "meal_zcm_group_kg": meal_zcm_group_kg,
        "meal_mix_group_L": meal_mix_group_L,
        "prep_temp_c": prep_temp_c,
        "expected_sick_calves": expected_sick_calves,
        "vet_cost_group_byn": vet_cost_group_byn,
        "max_safe_dm_pct": max_safe_dm_pct,
        "undig_cp_g_day": undig_cp_g_day,
        "diarrhea_risk_pct": diarrhea_risk_pct,
        "main_risk_driver": main_risk_driver,
        "risk_summary_text": risk_summary_text,
        "combined_morbidity_pct": combined_morbidity_pct,
        "overall_top_syndrome": overall_top_syndrome,
        "overall_top_syndrome_pct": overall_top_syndrome_pct,
        "syndromes_map": syndromes_map,
        "adg_loss_g_day": adg_loss_g_day,
        "group_gain_loss_kg": group_gain_loss_kg,
        "first_lact_milk_loss_kg": first_lact_milk_loss_kg,
        "calving_delay_months": calving_delay_months,
        "pathogen_suscept_pct": pathogen_suscept_pct,
        "mortality_risk_pct": mortality_risk_pct,
        "expected_herd_survival_pct": expected_herd_survival_pct,
        "treatment_complexity": treatment_complexity,
        "vet_cost_est_byn": vet_cost_est_byn,
        "mix_brix": round(max(5.0, mix_dm_pct - 1.85), 2),
        "osmolality": osmolality,
        "elec_water_osm": elec_water_osm,
        "elec_in_water": elec_in_water,
        "max_safe_osm": h_info["max_osm"],
        "crit_osm": h_info["crit_osm"],
        "me_per_L": round(me_per_L, 2),
        "cp_per_L": round(eff_cp_per_L, 1),
        "dig_cp_pct": round(eff_dig_cp_mix * 100.0, 1),
        "dig_fat_pct": round(eff_dig_fat_mix * 100.0, 1),
        "rumen_dev_pct": round(rumen_dev_factor * 100.0, 0),
        "daily_mix_L": round(daily_mix_L, 2),
        "base_milk_L_day": round(base_milk_L_used, 2),
        "zcm_kg_day": zcm_kg_day_r,
        "zcm_g_day": zcm_g_day_r,
        "me_req": round(me_req_total, 2),
        "me_sup": round(me_supplied, 2),
        "me_pct": round((me_supplied / me_req_total) * 100.0, 1) if me_req_total > 0 else 100.0,
        "cp_req": round(cp_req_total, 1),
        "cp_sup": round(cp_supplied, 1),
        "cp_pct": round((cp_supplied / cp_req_total) * 100.0, 1) if cp_req_total > 0 else 100.0,
        "pred_adg_g": pred_adg_g,
        "ctrl_adg_g": ctrl_adg_g,
        "extra_adg_g_day": extra_adg_g_day,
        "lim_factor": lim_factor,
        "cost_milk_day": cost_milk_day,
        "cost_zcm_day": cost_zcm_day,
        "cost_starter_day": cost_starter_day,
        "cost_elec_day": cost_elec_day,
        "total_cost_day": total_feed_cost_day,
        "cost_per_kg_gain": cost_per_kg_gain,
        "ctrl_cost_per_kg_gain": ctrl_cost_per_kg_gain,
        "zcm_cost_saving_byn": zcm_cost_saving_byn,
        "starter_effect_byn": starter_effect_byn,
        "elec_effect_byn": elec_effect_byn,
        "total_combined_effect_byn": total_combined_effect_byn,
        "extra_gain_group_kg": extra_gain_group_kg,
        "total_cost_group_period": total_cost_group_period,
        "total_gain_group_kg": total_gain_group_kg,
        "zcm_kg_group_day": zcm_kg_group_day,
        "zcm_kg_group_period": zcm_kg_group_period,
        "base_milk_L_group_period": base_milk_L_group_period,
        "dyn_end_bw_kg": round(dyn_bw, 1),
        "dyn_zcm_group_kg": round(dyn_zcm_kg_total * n_calves, 1),
        "dyn_starter_group_kg": round(dyn_starter_kg_total * n_calves, 1),
        "dyn_milk_group_L": round(dyn_milk_L_total * n_calves, 1),
        "dyn_cost_group_byn": round(dyn_cost_total * n_calves, 2),
    }


def optimize_zcm_addition(
    age_days: int,
    bw_kg: float,
    temp_c: float,
    target_adg_g: float,
    milk_cfg: Dict[str, float],
    zcm_cfg: Dict[str, Any],
    starter_cfg: Dict[str, float],
    starter_kg_day: float,
    elec_cfg: Dict[str, float],
    elec_g_per_L: float,
    feedings_per_day: int,
    vol_per_feeding_L: float,
    econ_cfg: Dict[str, float],
    health_state: str = "Здоровый (нормальный водно-солевой баланс)",
) -> Tuple[int, Dict[str, Any], str]:
    """Подбирает оптимальную дозу ЗЦМ (0..120 г/л) с учётом реального привеса (с поправкой на здоровье), рисков ЖКТ и экономики."""
    h_info = CALF_HEALTH_STATES.get(health_state, CALF_HEALTH_STATES["Здоровый (нормальный водно-солевой баланс)"])
    max_osm_limit = h_info["max_osm"] - 20.0
    max_dm_limit = 15.0 if ("диарея" in health_state.lower() or "адаптации" in health_state.lower() or age_days <= 14) else 15.5

    base_eval = evaluate_zcm_ration(
        age_days, bw_kg, temp_c, target_adg_g, milk_cfg, zcm_cfg, 0.0,
        starter_cfg, starter_kg_day, elec_cfg, elec_g_per_L, feedings_per_day, vol_per_feeding_L, econ_cfg, health_state
    )
    base_gi_max = max([v for k, v in base_eval["syndromes_map"].items() if k.startswith(("1.", "2.", "3.", "4.", "5.", "6."))] or [0.0])

    best_g = 0
    best_eval = base_eval
    best_score = float("inf")
    limited_by_gi = False

    for cand_g in range(0, 125, 5):
        res = evaluate_zcm_ration(
            age_days, bw_kg, temp_c, target_adg_g, milk_cfg, zcm_cfg, float(cand_g),
            starter_cfg, starter_kg_day, elec_cfg, elec_g_per_L, feedings_per_day, vol_per_feeding_L, econ_cfg, health_state
        )
        if res["osmolality"] > max_osm_limit or res["mix_dm_pct"] > max_dm_limit:
            continue

        gi_max = max([v for k, v in res["syndromes_map"].items() if k.startswith(("1.", "2.", "3.", "4.", "5.", "6."))] or [0.0])
        is_mast_milk = (str(econ_cfg.get("milk_risk", "low")) == "high")
        # Жёсткий клинический фильтр: добавка ЗЦМ не должна провоцировать диарею (> 20%, а при маститном молоке до 21 дн. запрещена соевая нагрузка)
        if cand_g > 0 and (gi_max > max(20.0, base_gi_max + 3.0) or (is_mast_milk and age_days <= 21 and res["dig_cp_pct"] < 92.0 and cand_g > 15)):
            limited_by_gi = True
            continue

        eff_adg = res.get("effective_adg_g", res["pred_adg_g"])
        deficit_adg = max(0.0, target_adg_g - eff_adg)
        gi_penalty = max(0.0, gi_max - 15.0) * 35.0
        score = deficit_adg * 6.0 + gi_penalty + res["cost_per_kg_gain"] * 2.0
        if score < best_score:
            best_score = score
            best_g = cand_g
            best_eval = res

    eff_best = best_eval.get("effective_adg_g", best_eval["pred_adg_g"])
    gi_best = max([v for k, v in best_eval["syndromes_map"].items() if k.startswith(("1.", "2.", "3.", "4.", "5.", "6."))] or [0.0])

    if best_g == 0 and best_eval["mix_dm_pct"] > max_dm_limit - 0.3:
        reason = (
            f"Добавка ЗЦМ ограничена <b>0 г/л</b>: исходное молоко ({best_eval['mix_dm_pct']}% СВ) при добавлении порошка "
            f"превышает физиологический потолок сухого вещества (<b>≤ {max_dm_limit}% СВ</b> по McGuirk, 2015 / NASEM, 2021) "
            f"или лимит осмоляльности (<b>≤ {max_osm_limit:.0f} мОсм/кг</b>)."
        )
    elif limited_by_gi and eff_best < target_adg_g:
        reason = (
            f"Безопасная добавка данного ЗЦМ ограничена <b>{best_g} г/л</b> (привеса с учётом здоровья: <b>{eff_best:.0f} г/сут</b>, "
            f"риск диареи ЖКТ: <b>{gi_best:.1f}%</b>): более высокая доза вызывает избыток транзитного непереваренного белка "
            f"({best_eval['undig_cp_g_day']} г/сут) в возрасте {age_days} дн. и резкий рост гнилостной диареи. "
            f"Для безопасного выхода на {target_adg_g} г/сут замените ЗЦМ на <b>100% молочный (СОМ + WPC)</b> или увеличьте объём выпойки."
        )
    elif eff_best >= target_adg_g * 0.98:
        reason = (
            f"Оптимальная доза <b>{best_g} г/л</b> обеспечивает реальный привес <b>{eff_best:.0f} г/сут</b> (цель {target_adg_g} г/сут) "
            f"при строгом соблюдении физиологических границ: СВ смеси <b>{best_eval['mix_dm_pct']}%</b> (лимит ≤ {max_dm_limit}%), "
            f"осмоляльность <b>{best_eval['osmolality']} мОсм/кг</b> (лимит ≤ {max_osm_limit:.0f}), риск ЖКТ <b>{gi_best:.1f}%</b> и себестоимость <b>{best_eval['cost_per_kg_gain']} BYN/кг</b>."
        )
    else:
        reason = (
            f"Максимально безопасная добавка <b>{best_g} г/л</b> (ограничена потолком сухого вещества <b>{best_eval['mix_dm_pct']}% / ≤ {max_dm_limit}% СВ</b> "
            f"по McGuirk, 2015 / NASEM, 2021; реальный привес: <b>{eff_best:.0f} г/сут</b>, риск ЖКТ: <b>{gi_best:.1f}%</b>). "
            f"Для выхода на {target_adg_g} г/сут без риска диареи увеличьте суточный объём выпойки (в пределах ёмкости сычуга) или долю престартера."
        )

    return best_g, best_eval, reason

def compute_ration_optimality_index(eval_res: Dict[str, Any], target_adg_g: float) -> float:
    """Рассчитывает интегральный индекс близости рациона к физиологическому, продуктивному и экономическому идеалу (0..100%)."""
    # 1. Продуктивность с учётом здоровья (до 30 баллов)
    eff_adg_v = eval_res.get("effective_adg_g", eval_res["pred_adg_g"])
    adg_ratio = min(1.05, eff_adg_v / max(100.0, target_adg_g))
    score_prod = max(0.0, 30.0 - abs(1.0 - adg_ratio) * 65.0)

    # 2. Здоровье и физиологическая безопасность (до 45 баллов — приоритет сохранности над разгоном привеса)
    dm_val = eval_res["mix_dm_pct"]
    max_dm = eval_res["max_safe_dm_pct"]
    dm_pen = 0.0 if (13.5 <= dm_val <= max_dm) else (abs(dm_val - (13.5 if dm_val < 13.5 else max_dm)) * 15.0)
    osm_val = eval_res["osmolality"]
    osm_pen = 0.0 if (280.0 <= osm_val <= eval_res["max_safe_osm"]) else (abs(osm_val - (280.0 if osm_val < 280.0 else eval_res["max_safe_osm"])) * 0.45)
    risk_pen = max(0.0, (eval_res["diarrhea_risk_pct"] - 8.0) * 1.35)
    score_health = max(0.0, 45.0 - dm_pen - osm_pen - risk_pen)

    # 3. Развитие ЖКТ и сохранность (до 15 баллов)
    rumen_pen = max(0.0, (eval_res["syndromes_map"].get("11. Задержка морфогенеза рубца («послеотъёмная яма»)", 5.0) - 12.0) * 0.35)
    score_dev = max(0.0, 15.0 - rumen_pen)

    # 4. Экономическая эффективность (до 15 баллов)
    econ_gain = eval_res["ctrl_cost_per_kg_gain"] - eval_res["cost_per_kg_gain"]
    score_econ = min(15.0, max(3.0, 9.0 + econ_gain * 3.5))

    return round(min(100.0, max(5.0, score_prod + score_health + score_dev + score_econ)), 1)


def optimize_full_ration_portfolio(
    age_days: int,
    bw_kg: float,
    temp_c: float,
    target_adg_g: float,
    milk_cfg: Dict[str, float],
    zcm_cfg: Dict[str, Any],
    cur_zcm_g_L: float,
    starter_cfg: Dict[str, float],
    cur_starter_kg: float,
    elec_cfg: Dict[str, float],
    cur_elec_g_L: float,
    feedings_per_day: int,
    vol_per_feeding_L: float,
    econ_cfg: Dict[str, float],
    health_state: str,
) -> Dict[str, Any]:
    """Подбирает идеальные нормы выбранных компонентов и моделирует улучшение (%) при замене сырья."""
    cur_eval = evaluate_zcm_ration(
        age_days, bw_kg, temp_c, target_adg_g, milk_cfg, zcm_cfg, cur_zcm_g_L,
        starter_cfg, cur_starter_kg, elec_cfg, cur_elec_g_L, feedings_per_day, vol_per_feeding_L, econ_cfg, health_state
    )
    cur_index = compute_ration_optimality_index(cur_eval, target_adg_g)

    safe_meal_lim = round(bw_kg * 0.085, 2)
    best_feedings = feedings_per_day
    best_vol_meal = vol_per_feeding_L
    if vol_per_feeding_L > safe_meal_lim:
        best_feedings = min(4, feedings_per_day + 1)
        best_vol_meal = round(min(safe_meal_lim, (feedings_per_day * vol_per_feeding_L) / best_feedings), 2)

    opt_starter_kg = cur_starter_kg
    if age_days > 5:
        rec_st = 0.15 if age_days <= 14 else (0.45 if age_days <= 30 else 1.25)
        opt_starter_kg = max(cur_starter_kg, rec_st)

    opt_elec_cfg = dict(elec_cfg)
    opt_elec_g_L = cur_elec_g_L
    if cur_elec_g_L > 0 or "диарея" in health_state.lower() or "адаптации" in health_state.lower():
        opt_elec_cfg["in_water_mode"] = True
        opt_elec_cfg["water_vol_L"] = float(elec_cfg.get("water_vol_L", 1.5))
        eq = elec_grams_to_mmol_100g(opt_elec_cfg)
        opt_elec_g_L = round((340.0 / max(1.0, eq["total_mosm_100g"])) * 100.0, 1) if eq["total_mosm_100g"] > 0 else 22.0

    best_opt_eval = None
    best_opt_index = -1.0
    best_opt_g = int(cur_zcm_g_L)

    for cand_g in range(0, 125, 5):
        ev = evaluate_zcm_ration(
            age_days, bw_kg, temp_c, target_adg_g, milk_cfg, zcm_cfg, float(cand_g),
            starter_cfg, opt_starter_kg, opt_elec_cfg, opt_elec_g_L, best_feedings, best_vol_meal, econ_cfg, health_state
        )
        idx_val = compute_ration_optimality_index(ev, target_adg_g)
        if idx_val > best_opt_index:
            best_opt_index = idx_val
            best_opt_g = cand_g
            best_opt_eval = ev

    ideal_zcm_cfg = {
        "name": "Эталон (100% молочный белок + кокосовый жир, клетчатка 0.2%)",
        "prot_src": "100% молочный белок (СОМ + сывороточный концентрат WPC)",
        "fat_src": "Молочный жир + кокосовое масло (премиум)",
        "cp_pct": 24.0, "fat_pct": 20.0, "lactose_pct": 44.0, "ash_pct": 8.0, "fiber_pct": 0.2, "dm_pct": 96.0,
        "price_byn_kg": zcm_cfg["price_byn_kg"],
    }
    ideal_starter_cfg = {"cp_pct": 20.0, "me_mj_kg": 12.2, "dig_age_shift": 0}
    best_ideal_eval = None
    best_ideal_index = -1.0
    best_ideal_g = best_opt_g

    for cand_g in range(0, 125, 5):
        ev_id = evaluate_zcm_ration(
            age_days, bw_kg, temp_c, target_adg_g, milk_cfg, ideal_zcm_cfg, float(cand_g),
            ideal_starter_cfg, opt_starter_kg, opt_elec_cfg, opt_elec_g_L, best_feedings, best_vol_meal, econ_cfg, health_state
        )
        idx_id = compute_ration_optimality_index(ev_id, target_adg_g)
        if idx_id > best_ideal_index:
            best_ideal_index = idx_id
            best_ideal_g = cand_g
            best_ideal_eval = ev_id

    replacements = []
    if best_opt_eval["dig_cp_pct"] < 88.0:
        replacements.append(
            f"Заменить белково-жировую основу ЗЦМ («{zcm_cfg['name']}», усвояемость {best_opt_eval['dig_cp_pct']}%) "
            f"на **100% молочный белок (СОМ + WPC) с кокосовым/молочным жиром и клетчаткой ≤ 0.5%** в дозе **{best_ideal_g} г/л**."
        )
    if starter_cfg["cp_pct"] < 19.5 or opt_starter_kg > cur_starter_kg:
        replacements.append(
            f"Установить поедаемость **экструдированного престартера (20% СП, 12.2 МДж ОЭ)** на уровне **{opt_starter_kg:.2f} кг/сут** "
            f"(сейчас {cur_starter_kg:.2f} кг/сут, {starter_cfg['cp_pct']}% СП)."
        )
    if (cur_elec_g_L > 0 and not elec_cfg.get("in_water_mode", True)) or ("диарея" in health_state.lower() and cur_elec_g_L == 0):
        replacements.append(
            f"Выпаивать **изотонический электролит ({opt_elec_g_L} г/л в {opt_elec_cfg.get('water_vol_L', 1.5)} л отдельной тёплой воды через 2 ч после молока)**."
        )
    if best_feedings != feedings_per_day or abs(best_vol_meal - vol_per_feeding_L) > 0.05:
        replacements.append(
            f"Изменить режим выпойки на **{best_feedings} раза/сут по {best_vol_meal:.2f} л** (вместо {feedings_per_day} × {vol_per_feeding_L:.2f} л) для исключения перегрузки сычуга."
        )

    return {
        "cur_eval": cur_eval,
        "cur_index": cur_index,
        "opt_g": best_opt_g,
        "opt_starter_kg": opt_starter_kg,
        "opt_elec_g_L": opt_elec_g_L,
        "opt_elec_water_L": float(opt_elec_cfg.get("water_vol_L", 1.5)),
        "opt_feedings": best_feedings,
        "opt_vol_meal": best_vol_meal,
        "opt_eval": best_opt_eval,
        "opt_index": best_opt_index,
        "ideal_g": best_ideal_g,
        "ideal_eval": best_ideal_eval,
        "ideal_index": best_ideal_index,
        "gain_from_dosing_pct": round(max(0.0, best_opt_index - cur_index), 1),
        "gain_from_replacement_pct": round(max(0.0, best_ideal_index - cur_index), 1),
        "replacements": replacements,
    }


def build_weekly_weaning_schedule(
    wean_age_days: int,
    bw_birth_kg: float,
    target_adg_g: float,
    milk_cfg: Dict[str, float],
    zcm_cfg: Dict[str, Any],
    base_zcm_g_L: float,
    starter_cfg: Dict[str, float],
    econ_cfg: Dict[str, float],
) -> Dict[str, Any]:
    """Формирует пошаговый регламент выпойки и плавного отъёма по неделям (1–10 нед.) с экономикой."""
    n_weeks = max(6, min(11, math.ceil((wean_age_days + 7) / 7)))
    is_mkt = econ_cfg["is_market_milk"]
    p_milk = econ_cfg["price_market_milk"] if is_mkt else econ_cfg["price_lowgrade_milk"]
    p_zcm = float(zcm_cfg["price_byn_kg"])
    p_st = float(econ_cfg["price_starter_kg"])
    n_calves = int(econ_cfg["n_calves"])

    rows = []
    cur_bw = float(bw_birth_kg)
    tot_milk_head = tot_zcm_head = tot_st_head = tot_cost_head = 0.0

    for w in range(1, n_weeks + 1):
        d_start = (w - 1) * 7 + 1
        d_end = w * 7
        mid_day = (d_start + d_end) // 2

        if mid_day <= 7:
            feedings, vol_meal, zcm_dose, st_kg = 3, 2.0, min(base_zcm_g_L, 35.0), 0.05
            phase_note = "Адаптация сычуга, ввод воды и престартера с 4-го дня"
        elif mid_day <= wean_age_days - 14:
            feedings = 3 if mid_day <= 28 else 2
            daily_target_L = min(round(cur_bw * 0.14, 1), 7.5)
            vol_meal = round(daily_target_L / feedings, 2)
            zcm_dose = float(base_zcm_g_L)
            st_kg = round(max(0.10, (mid_day - 7) * 0.024), 2)
            phase_note = "Интенсивный молочный рост, развитие ворсинок рубца"
        elif mid_day <= wean_age_days - 7:
            feedings, vol_meal, zcm_dose = 2, 2.25, round(base_zcm_g_L * 0.85, 0)
            st_kg = round(max(0.85, (mid_day - 7) * 0.028), 2)
            phase_note = "Шаг 1 плавного отъёма: сокращение порции выпойки на 25–30%"
        elif mid_day <= wean_age_days:
            feedings, vol_meal, zcm_dose = 1, 2.5, round(base_zcm_g_L * 0.70, 0)
            st_kg = round(max(1.35, (mid_day - 7) * 0.032), 2)
            phase_note = "Шаг 2 отъёма: 1 выпойка утром, контроль поедания стартера ≥ 1.5 кг/сут"
        else:
            feedings, vol_meal, zcm_dose = 0, 0.0, 0.0
            st_kg = round(max(1.85, (mid_day - 7) * 0.035), 2)
            phase_note = "Послеотъёмный период: 100% стартер + чистая вода + качественное сено"

        day_milk_L = round(feedings * vol_meal, 2)
        day_zcm_kg = round((day_milk_L * zcm_dose) / 1000.0, 3)
        day_cost = round(day_milk_L * p_milk + day_zcm_kg * p_zcm + st_kg * p_st, 2)

        tot_milk_head += day_milk_L * 7
        tot_zcm_head += day_zcm_kg * 7
        tot_st_head += st_kg * 7
        tot_cost_head += day_cost * 7

        rows.append({
            "Неделя (дни)": f"Нед. {w} ({d_start}–{d_end} дн.)",
            "Живая масса (кг)": round(cur_bw, 1),
            "Режим выпойки": f"{feedings} × {vol_meal:.2f} л ({day_milk_L:.1f} л/сут)" if feedings > 0 else "Снят с выпойки (0 л)",
            "Доза ЗЦМ (г/л | г/сут)": f"{zcm_dose:.0f} г/л ({day_zcm_kg*1000:.0f} г)" if feedings > 0 else "0 г",
            "Стартер (кг/сут)": f"{st_kg:.2f} кг",
            "Стоимость дня (BYN/гол)": f"{day_cost:.2f} BYN",
            "Регламент и контроль": phase_note,
        })
        cur_bw += (target_adg_g / 1000.0) * 7

    total_gain_head = round(cur_bw - bw_birth_kg, 1)
    cost_per_kg_period = round(tot_cost_head / max(1.0, total_gain_head), 2)

    return {
        "rows": rows,
        "end_bw_kg": round(cur_bw, 1),
        "total_gain_head_kg": total_gain_head,
        "tot_milk_head_L": round(tot_milk_head, 1),
        "tot_zcm_head_kg": round(tot_zcm_head, 1),
        "tot_st_head_kg": round(tot_st_head, 1),
        "tot_cost_head_byn": round(tot_cost_head, 2),
        "cost_per_kg_period": cost_per_kg_period,
        "tot_zcm_group_kg": round(tot_zcm_head * n_calves, 1),
        "tot_st_group_kg": round(tot_st_head * n_calves, 1),
        "tot_cost_group_byn": round(tot_cost_head * n_calves, 2),
    }


def find_optimal_feeding_strategies(
    age_days: int,
    bw_kg: float,
    temp_c: float,
    target_adg_g: float,
    milk_cfg: Dict[str, float],
    zcm_cfg: Dict[str, Any],
    starter_cfg: Dict[str, float],
    starter_kg_day: float,
    elec_cfg: Dict[str, float],
    elec_g_per_L: float,
    econ_cfg: Dict[str, float],
    health_state: str,
) -> Dict[str, Any]:
    """
    Проактивно подбирает оптимальную кратность выпойки (2/3/4 раз), разовый объём (л), дозу ЗЦМ (г/л)
    и стартер для достижения target_adg_g с учётом ёмкости сычуга (≤ 8.5% ЖМ), качества молока и экономики.
    """
    h_info = CALF_HEALTH_STATES.get(health_state, CALF_HEALTH_STATES["Здоровый (нормальный водно-солевой баланс)"])
    max_osm_lim = h_info["max_osm"] - 20.0
    max_dm_lim = 15.0 if ("диарея" in health_state.lower() or "адаптации" in health_state.lower() or age_days <= 14) else 15.5
    safe_meal_L = round(bw_kg * 0.082, 2)
    # С 42-го дня жизни выпойку молока не наращиваем (подготовка к отъёму за счёт стартера, NASEM 2021)
    max_day_L = min(round(bw_kg * 0.18, 2), 5.0) if age_days >= 42 else round(bw_kg * 0.18, 2)

    rec_starter = starter_kg_day
    if "острая диарея" in health_state.lower():
        rec_starter = 0.0
    elif age_days > 5:
        min_st = 0.15 if age_days <= 14 else (0.45 if age_days <= 30 else (1.55 if age_days >= 45 else 1.15))
        rec_starter = max(starter_kg_day, min_st)

    rec_elec_cfg = dict(elec_cfg)
    rec_elec_g = elec_g_per_L
    if elec_g_per_L > 0 or "диарея" in health_state.lower() or "адаптации" in health_state.lower() or temp_c < 0:
        rec_elec_cfg["in_water_mode"] = True
        rec_elec_cfg["water_vol_L"] = float(elec_cfg.get("water_vol_L", 1.5))
        eq_i = elec_grams_to_mmol_100g(rec_elec_cfg)
        rec_elec_g = round((340.0 / max(1.0, eq_i["total_mosm_100g"])) * 100.0, 1) if eq_i["total_mosm_100g"] > 0 else 22.0

    def _search_best_for_zcm(target_zcm: Dict[str, Any]) -> Dict[str, Any]:
        best_pack = None
        best_obj = -1e12
        for f_cnt in (2, 3):
            # Ограничение автоматической оптимизации: не более 3 выпоек в сутки (4 выпойки доступны только в ручном режиме)
            min_v = 1.5
            max_v = min(safe_meal_L, round(max_day_L / f_cnt, 2))
            if max_v < min_v:
                continue
            steps = int(round((max_v - min_v) / 0.05)) + 1
            for s_i in range(steps):
                v_meal = round(min_v + s_i * 0.05, 2)
                for g_dose in range(0, 115, 5):
                    ev = evaluate_zcm_ration(
                        age_days, bw_kg, temp_c, target_adg_g, milk_cfg, target_zcm, float(g_dose),
                        starter_cfg, rec_starter, rec_elec_cfg, rec_elec_g, f_cnt, v_meal, econ_cfg, health_state
                    )
                    if ev["daily_mix_L"] > max_day_L or ev["osmolality"] > max_osm_lim or ev["mix_dm_pct"] > max_dm_lim:
                        continue
                    gi_max = max([v for k, v in ev["syndromes_map"].items() if k.startswith(("1.", "2.", "3.", "4.", "5.", "6."))] or [0.0])
                    is_mast_m = (str(econ_cfg.get("milk_risk", "low")) == "high")
                    if g_dose > 0 and (gi_max > (32.0 if is_mast_m else 22.0) or (is_mast_m and age_days <= 21 and ev["dig_cp_pct"] < 92.0 and g_dose > 15)):
                        continue
                    eff_adg = ev.get("effective_adg_g", ev["pred_adg_g"])
                    # Штрафуем ТОЛЬКО недобор ниже цели; безопасный рост выше цели (при зелёном ЖКТ и выгодной себестоимости) поощряется!
                    adg_deficit = max(0.0, target_adg_g - eff_adg)
                    adg_bonus = max(0.0, eff_adg - target_adg_g) * 0.35
                    low_dm_pen = max(0.0, 13.0 - ev["mix_dm_pct"]) * 18.0
                    obj = (
                        -adg_deficit * 14.0
                        + adg_bonus
                        - max(0.0, gi_max - 15.0) * 65.0
                        - max(0.0, ev["diarrhea_risk_pct"] - 15.0) * 35.0
                        - low_dm_pen
                        + ev.get("net_combined_effect_byn", 0.0) * 0.15
                        - (25.0 if (f_cnt == 2 and age_days <= 14 and v_meal > bw_kg * 0.072) else 0.0)
                    )
                    if obj > best_obj:
                        best_obj = obj
                        best_pack = {
                            "feedings": f_cnt,
                            "vol_meal": v_meal,
                            "daily_milk_L": round(f_cnt * v_meal, 2),
                            "zcm_g_L": g_dose,
                            "starter_kg": rec_starter,
                            "elec_g_L": rec_elec_g,
                            "elec_water_L": float(rec_elec_cfg.get("water_vol_L", 1.5)),
                            "gi_max": round(gi_max, 1),
                            "eval": ev,
                        }
        return best_pack

    path_current_zcm = _search_best_for_zcm(zcm_cfg)
    dairy_zcm = {
        "name": "Эталон 100% молочный ЗЦМ (СОМ + WPC 24/20)",
        "prot_src": "100% молочный белок (СОМ + сывороточный концентрат WPC)",
        "fat_src": "Молочный жир + кокосовое масло (премиум)",
        "cp_pct": 24.0, "fat_pct": 20.0, "lactose_pct": 44.0, "ash_pct": 8.0, "fiber_pct": 0.2, "dm_pct": 96.0,
        "price_byn_kg": max(6.80, float(zcm_cfg.get("price_byn_kg", 6.5))),
    }
    path_dairy_zcm = _search_best_for_zcm(dairy_zcm)
    return {
        "path_a": path_current_zcm,
        "path_b": path_dairy_zcm,
        "safe_meal_L": safe_meal_L,
        "max_day_L": max_day_L,
    }