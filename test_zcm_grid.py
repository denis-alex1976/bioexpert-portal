import itertools
import math
import time
import traceback
from zcm_engine import (
    CALF_HEALTH_STATES,
    ELECTROLYTE_PRESETS,
    STARTER_PRESETS,
    evaluate_zcm_ration,
    find_optimal_feeding_strategies,
)

def run_full_stress_audit():
    t0 = time.time()
    ages = [4, 10, 18, 28, 42, 55]
    temps = [-12, 6, 16, 29]
    healths = list(CALF_HEALTH_STATES.keys())
    bios = [1.0, 1.25, 1.55]
    milks = [
        {"name": "Экстра", "dm_pct": 12.52, "fat_pct": 3.80, "protein_pct": 3.25, "lactose_pct": 4.75, "ash_pct": 0.72, "is_market": True, "risk": "low"},
        {"name": "Несортовое", "dm_pct": 11.48, "fat_pct": 3.40, "protein_pct": 2.95, "lactose_pct": 4.40, "ash_pct": 0.73, "is_market": False, "risk": "medium"},
        {"name": "Маститное", "dm_pct": 10.65, "fat_pct": 3.10, "protein_pct": 2.80, "lactose_pct": 3.90, "ash_pct": 0.85, "is_market": False, "risk": "high"},
    ]
    zcms = [
        {"name": "Молочный 24/20", "dm_pct": 96.0, "cp_pct": 24.0, "fat_pct": 20.0, "lactose_pct": 44.0, "ash_pct": 8.0, "fiber_pct": 0.2, "prot_src": "100% молочный белок (СОМ + сывороточный концентрат WPC)", "fat_src": "Молочный жир + кокосовое масло (премиум)", "price_byn_kg": 7.80},
        {"name": "Вилейский Стандарт", "dm_pct": 94.97, "cp_pct": 21.42, "fat_pct": 18.21, "lactose_pct": 41.69, "ash_pct": 7.21, "fiber_pct": 1.4, "prot_src": "Высокая доля растительных белков (соя/пшеница/горох > 35%)", "fat_src": "Молочный жир + кокосовое масло (премиум)", "price_byn_kg": 7.20},
        {"name": "Эконом 20/16", "dm_pct": 95.5, "cp_pct": 20.0, "fat_pct": 16.0, "lactose_pct": 51.0, "ash_pct": 8.5, "fiber_pct": 2.8, "prot_src": "Высокая доля растительных белков (соя/пшеница/горох > 35%)", "fat_src": "Животный жир (говяжий / свиной) + эмульгаторы", "price_byn_kg": 4.90},
    ]
    doses = [0, 15, 40, 85]
    feed_modes = [(2, 2.0), (3, 2.5), (2, 4.5)]
    starters = [
        (0.0, STARTER_PRESETS["Престартер гранулированный (экструдированный, 20% СП)"]),
        (0.25, {"dm_pct": 88.0, "cp_pct": 14.5, "me_mj_kg": 9.8, "dig_age_shift": 10}),
        (1.55, STARTER_PRESETS["Стартер КР-1 стандарт (18% СП)"]),
    ]

    elec_std = dict(ELECTROLYTE_PRESETS["Регидратант стандарт (глюкоза + NaCl + KCl + сода)"])
    elec_water_nipple = {**elec_std, "in_water_mode": True, "water_vol_L": 1.5, "elec_method": "nipple"}
    elec_water_bucket = {**elec_std, "in_water_mode": True, "water_vol_L": 1.5, "elec_method": "bucket"}
    elec_milk = {**elec_std, "in_water_mode": False}
    elecs = [(elec_water_nipple, 0.0), (elec_water_nipple, 22.0), (elec_water_bucket, 22.0), (elec_milk, 25.0)]
    tech_modes = [("nipple", 39.0), ("bucket", 39.0), ("bucket", 34.5)]

    total = 0
    failures = []
    tech_risk_deltas = []

    print("Запуск расширенного аудита (1 119 744 комбинаций + связка PBPK + техника выпойки + SID)...")
    for age, temp, h_state, bio, m_cfg, z_cfg, dose, (f_cnt, v_meal), (st_kg, st_cfg), (el_cfg, el_g), (f_meth, m_temp) in itertools.product(
        ages, temps, healths, bios, milks, zcms, doses, feed_modes, starters, elecs, tech_modes
    ):
        total += 1
        bw = round(41.04 + 0.56 * age, 1)
        pbpk_phys = {
            "blood_L": round(bw * 0.078, 2),
            "hematocrit_pct": 33.0,
            "abomasum_g": round(bw * 3.8),
            "liver_g": round(bw * 28.7),
            "kidneys_g": round(bw * 5.2),
            "cardiac_output_lh": round(bw * 6.8, 1),
        }
        econ = {
            "is_market_milk": m_cfg["is_market"],
            "milk_risk": m_cfg["risk"],
            "feeding_method": f_meth,
            "mix_temp_c": m_temp,
            "price_market_milk": 1.35,
            "price_lowgrade_milk": 0.45,
            "price_starter_kg": 1.45,
            "price_live_kg": 9.50,
            "n_calves": 50,
            "period_days": 30,
            "colostrum_brix": 24.0,
            "colostrum_vol_L": 3.5,
            "biosecurity_mult": bio,
        }
        r = evaluate_zcm_ration(
            age, bw, temp, 800.0, m_cfg, z_cfg, float(dose),
            st_cfg, st_kg, el_cfg, el_g, f_cnt, v_meal, econ, h_state, pbpk_phys
        )
        syn = r["syndromes_map"]

        # 1. Математическая целостность + новые метрики PBPK и FCR
        if (
            any(math.isnan(v) or math.isinf(v) for v in (r["pred_adg_g"], r["effective_adg_g"], r["osmolality"], r["mix_dm_pct"], r["proj_hematocrit_pct"], r["fcr_dm_kg_per_gain"]))
            or r["effective_adg_g"] < 0
            or not (30.0 <= r["proj_hematocrit_pct"] <= 55.0)
            or r["fcr_dm_kg_per_gain"] <= 0
        ):
            failures.append((total, "NaN/Inf или выход Ht/FCR за границы", age, temp, h_state, z_cfg["name"], dose))

        # 2. Чистое молоко через соску при +39°C не даёт ложных диагнозов
        if dose == 0 and m_cfg["risk"] == "low" and h_state.startswith("Здоровый") and el_g == 0 and f_cnt == 3 and f_meth == "nipple":
            if syn["4. Гнилостная диарея и аммиачный токсикоз"] > 15.0 or syn["1. Несостоятельность пищеводного жёлоба («руминальное питьё»)"] > 15.0:
                failures.append((total, "Ложный диагноз на чистом молоке", age, temp, bio))

        # 3. Выпойка из открытого ведра до 28 дн. (даже при +39°C) обязана выводить руминальное питьё из зелёной зоны (> 15%)
        if f_meth == "bucket" and age <= 28:
            tech_risk_deltas.append(syn["1. Несостоятельность пищеводного жёлоба («руминальное питьё»)"])
            if syn["1. Несостоятельность пищеводного жёлоба («руминальное питьё»)"] <= 15.0:
                failures.append((total, "Не сработала поправка на открытое ведро до 28 дн.", age, bw, m_temp))

        # 3б. Проверка расчёта SID (мЭкв/л) при вводе содового электролита
        if el_g > 0 and el_cfg.get("nahco3_g_100g", 0) > 0 and r["elec_sid_meq_l"] <= 0:
            failures.append((total, f"Некорректный SID={r['elec_sid_meq_l']} для содового электролита", age, el_g))

        # 4. Сгущение крови (гематокрит Ht > 37%) при острой диарее без водного электролита
        if "острая диарея" in h_state.lower() and el_g == 0 and r["proj_hematocrit_pct"] <= 37.0:
            failures.append((total, f"Занижен прогноз гематокрита Ht={r['proj_hematocrit_pct']}% при острой диарее", age, bw))

        # 5. Маститное молоко обязано давать риск ЖКТ > 25%
        if m_cfg["risk"] == "high" and syn["4. Гнилостная диарея и аммиачный токсикоз"] <= 25.0:
            failures.append((total, "Низкий риск ЖКТ на маститном молоке", age, dose))

    opt_checks = 0
    for age in (7, 14, 28, 48):
        for temp in (-10, 6, 28):
            for m_cfg in milks:
                opt_checks += 1
                bw = round(41.04 + 0.56 * age, 1)
                econ = {"is_market_milk": m_cfg["is_market"], "milk_risk": m_cfg["risk"], "feeding_method": "nipple", "mix_temp_c": 39.0, "price_market_milk": 1.35, "price_lowgrade_milk": 0.45, "price_starter_kg": 1.45, "price_live_kg": 9.50, "n_calves": 50, "period_days": 30, "colostrum_brix": 24.0, "colostrum_vol_L": 3.5, "biosecurity_mult": 1.0}
                base_chk = evaluate_zcm_ration(age, bw, temp, 800.0, m_cfg, zcms[0], 30.0, starters[0][1], 0.20, elec_water_nipple, 0.0, 3, 2.5, econ, "Здоровый (нормальный водно-солевой баланс)")
                st_pack = find_optimal_feeding_strategies(age, bw, temp, 800.0, m_cfg, zcms[1], starters[0][1], 0.15, elec_water_nipple, 0.0, econ, "Здоровый (нормальный водно-солевой баланс)")
                pb = st_pack["path_b"]
                if pb:
                    if pb["feedings"] > 3 or (age >= 42 and pb["daily_milk_L"] > 5.05) or pb["eval"]["osmolality"] > 435.0:
                        failures.append(("OPT", "Нарушение ограничений оптимизатора", age, temp))
                pa_base = find_optimal_feeding_strategies(age, bw, temp, 800.0, m_cfg, zcms[0], starters[0][1], 0.20, elec_water_nipple, 0.0, econ, "Здоровый (нормальный водно-солевой баланс)")["path_a"]
                if pa_base and base_chk["effective_adg_g"] >= 800.0:
                    if age < 42 and pa_base["eval"]["effective_adg_g"] < base_chk["effective_adg_g"] - 30.0:
                        failures.append(("OPT", "Оптимизатор необоснованно урезал сбалансированный рацион до отъёма", age, temp, base_chk["effective_adg_g"], pa_base["eval"]["effective_adg_g"]))
                    elif age >= 42 and pa_base["eval"]["effective_adg_g"] < 800.0:
                        failures.append(("OPT", "Оптимизатор в фазу отъёма (≥42 дн.) опустил привес ниже цели 800 г/сут", age, temp, pa_base["eval"]["effective_adg_g"]))

    dt = round(time.time() - t0, 2)
    avg_tech_risk = round(sum(tech_risk_deltas) / max(1, len(tech_risk_deltas)), 1)
    print(f"\n=== РАСШИРЕННЫЙ АУДИТ ZCM + PBPK ЗАВЕРШЁН за {dt} сек ===")
    print(f"Проверено комбинаций рациона: {total} | Проверок оптимизатора: {opt_checks}")
    print(f"Средний выявляемый риск руминального питья при нарушении техники (ведро +34.5°C): {avg_tech_risk}%")
    print(f"Обнаружено нарушений инвариантов: {len(failures)}")
    for f in failures[:15]:
        print("  ❌", f)
    if not failures:
        print("  ✅ ВСЕ 100% КОМБИНАЦИЙ (ВКЛЮЧАЯ PBPK-ГЕМОДИНАМИКУ, FCR И ТЕХНИКУ ВЫПОЙКИ) ПРОШЛИ БЕЗ ЕДИНОГО ОТКЛОНЕНИЯ!")

if __name__ == "__main__":
    try:
        run_full_stress_audit()
    except Exception:
        traceback.print_exc()
    input("\nНажмите Enter, чтобы закрыть окно...")