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
    elec_water = {**elec_std, "in_water_mode": True, "water_vol_L": 1.5}
    elec_milk = {**elec_std, "in_water_mode": False}
    elecs = [(elec_water, 0.0), (elec_water, 22.0), (elec_milk, 25.0)]

    total = 0
    failures = []

    print("Запуск проверки комбинаций zcm_engine.py...")
    for age, temp, h_state, bio, m_cfg, z_cfg, dose, (f_cnt, v_meal), (st_kg, st_cfg), (el_cfg, el_g) in itertools.product(
        ages, temps, healths, bios, milks, zcms, doses, feed_modes, starters, elecs
    ):
        total += 1
        bw = round(41.04 + 0.56 * age, 1)
        econ = {
            "is_market_milk": m_cfg["is_market"],
            "milk_risk": m_cfg["risk"],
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
            st_cfg, st_kg, el_cfg, el_g, f_cnt, v_meal, econ, h_state
        )
        syn = r["syndromes_map"]

        if any(math.isnan(v) or math.isinf(v) for v in (r["pred_adg_g"], r["effective_adg_g"], r["osmolality"], r["mix_dm_pct"])) or r["effective_adg_g"] < 0:
            failures.append((total, "NaN/Inf или отрицательный привес", age, temp, h_state, z_cfg["name"], dose))

        if dose == 0 and m_cfg["risk"] == "low" and h_state.startswith("Здоровый") and el_g == 0 and f_cnt == 3:
            if syn["4. Гнилостная диарея и аммиачный токсикоз"] > 15.0:
                failures.append((total, f"Ложная гнилостная диарея {syn['4. Гнилостная диарея и аммиачный токсикоз']}% на чистом молоке", age, temp, bio))

        if v_meal == 4.5 and bw <= 52.0 and syn["1. Несостоятельность пищеводного жёлоба («руминальное питьё»)"] <= 15.0:
            failures.append((total, f"Не сработал перепой сычуга при 4.5л на {bw}кг", age, bw))

        if not el_cfg.get("in_water_mode", True) and el_g >= 20.0 and syn["3. Срыв сычужного створаживания (гипохимозинемия)"] <= 15.0:
            failures.append((total, "Не сработал срыв створаживания от содового электролита в молоке", age, dose))

        if m_cfg["risk"] == "high" and syn["4. Гнилостная диарея и аммиачный токсикоз"] <= 25.0:
            failures.append((total, "Низкий риск ЖКТ на маститном молоке", age, dose))

    opt_checks = 0
    for age in (7, 14, 28, 48):
        for temp in (-10, 6, 28):
            for m_cfg in milks:
                opt_checks += 1
                bw = round(41.04 + 0.56 * age, 1)
                econ = {"is_market_milk": m_cfg["is_market"], "milk_risk": m_cfg["risk"], "price_market_milk": 1.35, "price_lowgrade_milk": 0.45, "price_starter_kg": 1.45, "price_live_kg": 9.50, "n_calves": 50, "period_days": 30, "colostrum_brix": 24.0, "colostrum_vol_L": 3.5, "biosecurity_mult": 1.0}
                st_pack = find_optimal_feeding_strategies(age, bw, temp, 800.0, m_cfg, zcms[1], starters[0][1], 0.15, elec_water, 0.0, econ, "Здоровый (нормальный водно-солевой баланс)")
                pb = st_pack["path_b"]
                if pb:
                    if pb["feedings"] > 3:
                        failures.append(("OPT", f"Превышено 3 выпойки: {pb['feedings']}", age, temp))
                    if age >= 42 and pb["daily_milk_L"] > 5.05:
                        failures.append(("OPT", f"Не ограничен объём молока при отъёме: {pb['daily_milk_L']}л", age))
                    if pb["eval"]["osmolality"] > 435.0:
                        failures.append(("OPT", f"Осмоляльность выше запаса прочности: {pb['eval']['osmolality']}", age, temp))

    dt = round(time.time() - t0, 2)
    print(f"\n=== АУДИТ ZCM_ENGINE ЗАВЕРШЁН за {dt} сек ===")
    print(f"Проверено комбинаций рациона: {total} | Проверок оптимизатора: {opt_checks}")
    print(f"Обнаружено нарушений инвариантов: {len(failures)}")
    for f in failures[:15]:
        print("  ❌", f)
    if not failures:
        print("  ✅ ВСЕ 100% КОМБИНАЦИЙ ПРОШЛИ ПРОВЕРКУ БЕЗ ЕДИНОГО ОТКЛОНЕНИЯ!")

if __name__ == "__main__":
    try:
        run_full_stress_audit()
    except Exception:
        traceback.print_exc()
    input("\nНажмите Enter, чтобы закрыть окно...")