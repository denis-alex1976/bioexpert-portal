import json
from pathlib import Path

DB_DIR = Path("feeding_db")
DB_DIR.mkdir(exist_ok=True)

# Полный справочник кормов и минеральных добавок (в 1 кг СВ; Прил. 1–4 Рядчикова + Табл. 19 NASEM 2021)
feeds_records = [
    {
        "id": "corn_silage_30", "name": "Силос кукурузный (молочно-воск. спелости, 30% СВ)", "type": "roughage",
        "dm_pct": 30.0, "me_mj": 9.6, "nel_mj": 6.1, "cp_g": 90.0, "rup_pct_cp": 36.0, "rup_dig": 0.70,
        "ndf_g": 500.0, "adf_g": 300.0, "ee_g": 40.0, "ash_g": 46.0, "nfc_g": 324.0, "starch_g": 120.0, "sugar_g": 90.0,
        "ca_g": 2.9, "ca_bio": 0.30, "p_g": 2.4, "p_bio": 0.64, "mg_g": 1.9, "k_g": 13.0, "na_g": 0.1, "cl_g": 3.0, "s_g": 1.4,
        "cu_mg": 6.0, "co_mg": 0.05, "i_mg": 0.05, "fe_mg": 157.0, "mn_mg": 46.0, "se_mg": 0.04, "zn_mg": 29.0,
        "eaa_rup_pct": {"His": 1.79, "Ile": 3.34, "Leu": 8.59, "Lys": 2.51, "Met": 1.53, "Phe": 3.83, "Thr": 3.19, "Trp": 0.44, "Val": 4.47},
        "price_byn_t": 65.0,
    },
    {
        "id": "corn_silage_35", "name": "Силос кукурузный (восковой спелости, 35% СВ)", "type": "roughage",
        "dm_pct": 35.0, "me_mj": 9.8, "nel_mj": 6.3, "cp_g": 85.0, "rup_pct_cp": 38.0, "rup_dig": 0.72,
        "ndf_g": 445.0, "adf_g": 275.0, "ee_g": 35.0, "ash_g": 40.0, "nfc_g": 407.0, "starch_g": 210.0, "sugar_g": 45.0,
        "ca_g": 2.6, "ca_bio": 0.30, "p_g": 2.5, "p_bio": 0.64, "mg_g": 1.6, "k_g": 11.0, "na_g": 0.1, "cl_g": 1.7, "s_g": 1.0,
        "cu_mg": 6.0, "co_mg": 0.05, "i_mg": 0.05, "fe_mg": 92.0, "mn_mg": 36.0, "se_mg": 0.04, "zn_mg": 23.0,
        "eaa_rup_pct": {"His": 1.79, "Ile": 3.34, "Leu": 8.59, "Lys": 2.51, "Met": 1.53, "Phe": 3.83, "Thr": 3.19, "Trp": 0.44, "Val": 4.47},
        "price_byn_t": 72.0,
    },
    {
        "id": "alfalfa_haylage", "name": "Сенаж люцерновый (45–50% СВ)", "type": "roughage",
        "dm_pct": 48.0, "me_mj": 9.4, "nel_mj": 5.9, "cp_g": 165.0, "rup_pct_cp": 24.0, "rup_dig": 0.65,
        "ndf_g": 460.0, "adf_g": 280.0, "ee_g": 36.0, "ash_g": 100.0, "nfc_g": 239.0, "starch_g": 15.0, "sugar_g": 16.0,
        "ca_g": 17.0, "ca_bio": 0.30, "p_g": 2.1, "p_bio": 0.64, "mg_g": 2.6, "k_g": 25.0, "na_g": 0.6, "cl_g": 6.2, "s_g": 2.4,
        "cu_mg": 7.7, "co_mg": 0.65, "i_mg": 0.10, "fe_mg": 735.0, "mn_mg": 65.0, "se_mg": 0.20, "zn_mg": 25.0,
        "eaa_rup_pct": {"His": 1.69, "Ile": 3.87, "Leu": 6.24, "Lys": 4.40, "Met": 1.37, "Phe": 4.18, "Thr": 3.83, "Trp": 0.94, "Val": 5.00},
        "price_byn_t": 95.0,
    },
    {
        "id": "grass_legume_haylage", "name": "Сенаж злаково-бобовый (45% СВ)", "type": "roughage",
        "dm_pct": 45.0, "me_mj": 9.2, "nel_mj": 5.8, "cp_g": 142.0, "rup_pct_cp": 26.0, "rup_dig": 0.66,
        "ndf_g": 510.0, "adf_g": 310.0, "ee_g": 32.0, "ash_g": 92.0, "nfc_g": 224.0, "starch_g": 10.0, "sugar_g": 28.0,
        "ca_g": 9.5, "ca_bio": 0.30, "p_g": 3.1, "p_bio": 0.64, "mg_g": 2.4, "k_g": 22.0, "na_g": 0.3, "cl_g": 6.0, "s_g": 2.3,
        "cu_mg": 9.0, "co_mg": 0.25, "i_mg": 0.08, "fe_mg": 350.0, "mn_mg": 75.0, "se_mg": 0.09, "zn_mg": 22.0,
        "eaa_rup_pct": {"His": 1.71, "Ile": 3.54, "Leu": 6.49, "Lys": 3.84, "Met": 1.36, "Phe": 4.13, "Thr": 3.79, "Trp": 1.24, "Val": 4.68},
        "price_byn_t": 85.0,
    },
    {
        "id": "alfalfa_hay", "name": "Сено люцерновое (85% СВ)", "type": "roughage",
        "dm_pct": 85.0, "me_mj": 8.2, "nel_mj": 5.1, "cp_g": 155.0, "rup_pct_cp": 20.0, "rup_dig": 0.70,
        "ndf_g": 396.0, "adf_g": 312.0, "ee_g": 21.0, "ash_g": 100.0, "nfc_g": 323.0, "starch_g": 10.0, "sugar_g": 24.0,
        "ca_g": 15.2, "ca_bio": 0.30, "p_g": 2.6, "p_bio": 0.64, "mg_g": 3.0, "k_g": 25.3, "na_g": 0.1, "cl_g": 7.4, "s_g": 2.5,
        "cu_mg": 9.0, "co_mg": 0.45, "i_mg": 0.10, "fe_mg": 286.0, "mn_mg": 35.0, "se_mg": 0.20, "zn_mg": 24.0,
        "eaa_rup_pct": {"His": 1.95, "Ile": 4.22, "Leu": 7.35, "Lys": 5.08, "Met": 1.56, "Phe": 4.78, "Thr": 4.37, "Trp": 1.50, "Val": 5.23},
        "price_byn_t": 180.0,
    },
    {
        "id": "grass_hay", "name": "Сено злаковое (85% СВ)", "type": "roughage",
        "dm_pct": 85.0, "me_mj": 7.8, "nel_mj": 4.8, "cp_g": 106.0, "rup_pct_cp": 27.0, "rup_dig": 0.65,
        "ndf_g": 600.0, "adf_g": 395.0, "ee_g": 26.0, "ash_g": 72.0, "nfc_g": 196.0, "starch_g": 10.0, "sugar_g": 58.0,
        "ca_g": 5.3, "ca_bio": 0.30, "p_g": 2.0, "p_bio": 0.64, "mg_g": 2.0, "k_g": 20.1, "na_g": 0.4, "cl_g": 5.0, "s_g": 2.1,
        "cu_mg": 5.8, "co_mg": 0.10, "i_mg": 0.08, "fe_mg": 512.0, "mn_mg": 64.0, "se_mg": 0.06, "zn_mg": 20.0,
        "eaa_rup_pct": {"His": 1.63, "Ile": 3.32, "Leu": 6.22, "Lys": 3.48, "Met": 1.30, "Phe": 3.92, "Thr": 3.60, "Trp": 1.24, "Val": 4.51},
        "price_byn_t": 140.0,
    },
    {
        "id": "wheat_straw", "name": "Солома пшеничная / ячменная (90% СВ)", "type": "roughage",
        "dm_pct": 90.0, "me_mj": 5.8, "nel_mj": 3.5, "cp_g": 45.0, "rup_pct_cp": 32.0, "rup_dig": 0.70,
        "ndf_g": 740.0, "adf_g": 505.0, "ee_g": 17.0, "ash_g": 71.0, "nfc_g": 128.0, "starch_g": 5.0, "sugar_g": 22.0,
        "ca_g": 3.8, "ca_bio": 0.30, "p_g": 0.9, "p_bio": 0.64, "mg_g": 1.3, "k_g": 14.2, "na_g": 1.2, "cl_g": 6.0, "s_g": 1.1,
        "cu_mg": 6.0, "co_mg": 0.04, "i_mg": 0.05, "fe_mg": 172.0, "mn_mg": 67.0, "se_mg": 0.04, "zn_mg": 16.0,
        "eaa_rup_pct": {"His": 1.64, "Ile": 1.78, "Leu": 3.25, "Lys": 3.25, "Met": 1.19, "Phe": 2.08, "Thr": 3.25, "Trp": 1.42, "Val": 2.67},
        "price_byn_t": 60.0,
    },
    {
        "id": "corn_grain", "name": "Кукуруза зерно / дерть (88% СВ)", "type": "concentrate",
        "dm_pct": 88.0, "me_mj": 13.1, "nel_mj": 8.6, "cp_g": 95.0, "rup_pct_cp": 38.0, "rup_dig": 0.90,
        "ndf_g": 95.0, "adf_g": 34.0, "ee_g": 42.0, "ash_g": 15.0, "nfc_g": 753.0, "starch_g": 680.0, "sugar_g": 35.0,
        "ca_g": 0.3, "ca_bio": 0.60, "p_g": 2.8, "p_bio": 0.70, "mg_g": 1.1, "k_g": 3.8, "na_g": 0.3, "cl_g": 0.4, "s_g": 1.4,
        "cu_mg": 4.0, "co_mg": 0.05, "i_mg": 0.05, "fe_mg": 37.0, "mn_mg": 11.0, "se_mg": 0.30, "zn_mg": 17.0,
        "eaa_rup_pct": {"His": 3.13, "Ile": 3.31, "Leu": 11.20, "Lys": 2.84, "Met": 2.13, "Phe": 4.62, "Thr": 3.55, "Trp": 0.72, "Val": 4.02},
        "price_byn_t": 540.0,
    },
    {
        "id": "barley_grain", "name": "Ячмень зерно / дерть (88% СВ)", "type": "concentrate",
        "dm_pct": 88.0, "me_mj": 12.2, "nel_mj": 7.9, "cp_g": 124.0, "rup_pct_cp": 21.0, "rup_dig": 0.85,
        "ndf_g": 208.0, "adf_g": 72.0, "ee_g": 22.0, "ash_g": 29.0, "nfc_g": 617.0, "starch_g": 570.0, "sugar_g": 29.0,
        "ca_g": 0.6, "ca_bio": 0.60, "p_g": 3.5, "p_bio": 0.70, "mg_g": 1.5, "k_g": 4.5, "na_g": 0.5, "cl_g": 1.3, "s_g": 1.4,
        "cu_mg": 5.0, "co_mg": 0.09, "i_mg": 0.08, "fe_mg": 74.0, "mn_mg": 15.0, "se_mg": 0.22, "zn_mg": 27.0,
        "eaa_rup_pct": {"His": 2.25, "Ile": 3.59, "Leu": 6.82, "Lys": 3.59, "Met": 1.79, "Phe": 4.78, "Thr": 3.35, "Trp": 1.04, "Val": 4.78},
        "price_byn_t": 460.0,
    },
    {
        "id": "wheat_grain", "name": "Пшеница зерно / дерть (88% СВ)", "type": "concentrate",
        "dm_pct": 88.0, "me_mj": 13.0, "nel_mj": 8.5, "cp_g": 130.0, "rup_pct_cp": 23.0, "rup_dig": 0.95,
        "ndf_g": 134.0, "adf_g": 44.0, "ee_g": 23.0, "ash_g": 20.0, "nfc_g": 693.0, "starch_g": 670.0, "sugar_g": 30.0,
        "ca_g": 0.4, "ca_bio": 0.60, "p_g": 3.9, "p_bio": 0.70, "mg_g": 1.1, "k_g": 3.2, "na_g": 0.1, "cl_g": 0.5, "s_g": 1.2,
        "cu_mg": 8.0, "co_mg": 0.04, "i_mg": 0.05, "fe_mg": 51.0, "mn_mg": 37.0, "se_mg": 0.28, "zn_mg": 26.0,
        "eaa_rup_pct": {"His": 2.20, "Ile": 3.40, "Leu": 6.50, "Lys": 2.75, "Met": 1.58, "Phe": 4.50, "Thr": 2.90, "Trp": 1.10, "Val": 4.30},
        "price_byn_t": 490.0,
    },
    {
        "id": "wheat_bran", "name": "Отруби пшеничные (89% СВ)", "type": "concentrate",
        "dm_pct": 89.0, "me_mj": 10.6, "nel_mj": 6.8, "cp_g": 173.0, "rup_pct_cp": 18.0, "rup_dig": 0.75,
        "ndf_g": 425.0, "adf_g": 155.0, "ee_g": 43.0, "ash_g": 63.0, "nfc_g": 296.0, "starch_g": 190.0, "sugar_g": 70.0,
        "ca_g": 1.6, "ca_bio": 0.60, "p_g": 8.0, "p_bio": 0.70, "mg_g": 2.6, "k_g": 9.5, "na_g": 0.4, "cl_g": 0.4, "s_g": 2.5,
        "cu_mg": 12.0, "co_mg": 0.10, "i_mg": 0.07, "fe_mg": 105.0, "mn_mg": 89.0, "se_mg": 0.75, "zn_mg": 100.0,
        "eaa_rup_pct": {"His": 2.60, "Ile": 3.20, "Leu": 6.10, "Lys": 3.80, "Met": 1.50, "Phe": 3.90, "Thr": 3.20, "Trp": 1.40, "Val": 4.60},
        "price_byn_t": 360.0,
    },
    {
        "id": "soybean_meal", "name": "Шрот соевый (90% СВ)", "type": "concentrate",
        "dm_pct": 90.0, "me_mj": 13.3, "nel_mj": 8.7, "cp_g": 480.0, "rup_pct_cp": 36.0, "rup_dig": 0.93,
        "ndf_g": 150.0, "adf_g": 91.0, "ee_g": 17.0, "ash_g": 62.0, "nfc_g": 291.0, "starch_g": 17.0, "sugar_g": 107.0,
        "ca_g": 3.2, "ca_bio": 0.60, "p_g": 6.5, "p_bio": 0.70, "mg_g": 2.7, "k_g": 19.6, "na_g": 0.1, "cl_g": 0.5, "s_g": 4.3,
        "cu_mg": 20.0, "co_mg": 0.10, "i_mg": 0.10, "fe_mg": 202.0, "mn_mg": 29.0, "se_mg": 0.32, "zn_mg": 50.0,
        "eaa_rup_pct": {"His": 2.77, "Ile": 4.56, "Leu": 7.81, "Lys": 6.27, "Met": 1.45, "Phe": 5.26, "Thr": 3.98, "Trp": 1.27, "Val": 4.69},
        "price_byn_t": 1450.0,
    },
    {
        "id": "sunflower_cake", "name": "Жмых подсолнечный (90% СВ)", "type": "concentrate",
        "dm_pct": 90.0, "me_mj": 12.2, "nel_mj": 7.9, "cp_g": 365.0, "rup_pct_cp": 18.0, "rup_dig": 0.90,
        "ndf_g": 450.0, "adf_g": 285.0, "ee_g": 82.0, "ash_g": 64.0, "nfc_g": 39.0, "starch_g": 28.0, "sugar_g": 90.0,
        "ca_g": 4.3, "ca_bio": 0.60, "p_g": 10.0, "p_bio": 0.70, "mg_g": 5.6, "k_g": 9.5, "na_g": 0.2, "cl_g": 0.9, "s_g": 2.7,
        "cu_mg": 21.0, "co_mg": 0.10, "i_mg": 0.10, "fe_mg": 225.0, "mn_mg": 37.0, "se_mg": 0.45, "zn_mg": 60.0,
        "eaa_rup_pct": {"His": 2.60, "Ile": 4.09, "Leu": 6.41, "Lys": 3.56, "Met": 2.29, "Phe": 4.62, "Thr": 3.72, "Trp": 1.19, "Val": 4.95},
        "price_byn_t": 880.0,
    },
    {
        "id": "rapeseed_meal", "name": "Шрот / жмых рапсовый (90% СВ)", "type": "concentrate",
        "dm_pct": 90.0, "me_mj": 11.8, "nel_mj": 7.6, "cp_g": 385.0, "rup_pct_cp": 35.0, "rup_dig": 0.75,
        "ndf_g": 345.0, "adf_g": 206.0, "ee_g": 55.0, "ash_g": 78.0, "nfc_g": 137.0, "starch_g": 24.0, "sugar_g": 47.0,
        "ca_g": 6.5, "ca_bio": 0.60, "p_g": 10.0, "p_bio": 0.70, "mg_g": 4.8, "k_g": 11.5, "na_g": 0.8, "cl_g": 1.0, "s_g": 7.5,
        "cu_mg": 6.0, "co_mg": 0.10, "i_mg": 0.10, "fe_mg": 135.0, "mn_mg": 45.0, "se_mg": 1.05, "zn_mg": 62.0,
        "eaa_rup_pct": {"His": 2.80, "Ile": 3.93, "Leu": 7.09, "Lys": 5.62, "Met": 2.04, "Phe": 4.06, "Thr": 4.42, "Trp": 1.30, "Val": 5.09},
        "price_byn_t": 840.0,
    },
    {
        "id": "beet_pulp_dry", "name": "Жом свекловичный сухой (88% СВ)", "type": "concentrate",
        "dm_pct": 88.0, "me_mj": 9.8, "nel_mj": 6.3, "cp_g": 100.0, "rup_pct_cp": 70.0, "rup_dig": 0.80,
        "ndf_g": 408.0, "adf_g": 220.0, "ee_g": 11.0, "ash_g": 73.0, "nfc_g": 592.0, "starch_g": 5.0, "sugar_g": 86.0,
        "ca_g": 10.0, "ca_bio": 0.60, "p_g": 1.0, "p_bio": 0.70, "mg_g": 2.2, "k_g": 9.2, "na_g": 3.0, "cl_g": 1.7, "s_g": 3.1,
        "cu_mg": 11.0, "co_mg": 0.10, "i_mg": 0.05, "fe_mg": 611.0, "mn_mg": 56.0, "se_mg": 0.09, "zn_mg": 22.0,
        "eaa_rup_pct": {"His": 2.50, "Ile": 3.50, "Leu": 6.00, "Lys": 3.50, "Met": 1.00, "Phe": 3.60, "Thr": 3.80, "Trp": 1.00, "Val": 4.80},
        "price_byn_t": 420.0,
    },
    {
        "id": "molasses", "name": "Патока / меласса свекловичная (77% СВ)", "type": "concentrate",
        "dm_pct": 77.0, "me_mj": 12.2, "nel_mj": 7.9, "cp_g": 78.0, "rup_pct_cp": 16.0, "rup_dig": 0.40,
        "ndf_g": 0.0, "adf_g": 0.0, "ee_g": 4.0, "ash_g": 100.0, "nfc_g": 818.0, "starch_g": 0.0, "sugar_g": 716.0,
        "ca_g": 1.5, "ca_bio": 0.60, "p_g": 0.2, "p_bio": 0.70, "mg_g": 2.9, "k_g": 60.6, "na_g": 14.8, "cl_g": 0.0, "s_g": 6.0,
        "cu_mg": 22.0, "co_mg": 0.10, "i_mg": 0.05, "fe_mg": 87.0, "mn_mg": 66.0, "se_mg": 0.05, "zn_mg": 18.0,
        "eaa_rup_pct": {"His": 1.0, "Ile": 2.0, "Leu": 3.0, "Lys": 1.5, "Met": 0.5, "Phe": 1.5, "Thr": 1.5, "Trp": 0.4, "Val": 2.5},
        "price_byn_t": 450.0,
    },
    {
        "id": "protected_fat", "name": "Жир защищённый (кальциевые соли ЖК, 99% СВ)", "type": "concentrate",
        "dm_pct": 99.0, "me_mj": 35.8, "nel_mj": 23.5, "cp_g": 0.0, "rup_pct_cp": 0.0, "rup_dig": 0.0,
        "ndf_g": 0.0, "adf_g": 0.0, "ee_g": 840.0, "ash_g": 160.0, "nfc_g": 0.0, "starch_g": 0.0, "sugar_g": 0.0,
        "ca_g": 90.0, "ca_bio": 0.85, "p_g": 0.0, "p_bio": 0.0, "mg_g": 0.0, "k_g": 0.0, "na_g": 0.0, "cl_g": 0.0, "s_g": 0.0,
        "cu_mg": 0.0, "co_mg": 0.0, "i_mg": 0.0, "fe_mg": 0.0, "mn_mg": 0.0, "se_mg": 0.0, "zn_mg": 0.0,
        "eaa_rup_pct": {}, "price_byn_t": 3400.0,
    },
    {
        "id": "chalk", "name": "Мел кормовой (CaCO₃, 100% СВ)", "type": "mineral",
        "dm_pct": 100.0, "me_mj": 0.0, "nel_mj": 0.0, "cp_g": 0.0, "rup_pct_cp": 0.0, "rup_dig": 0.0,
        "ndf_g": 0.0, "adf_g": 0.0, "ee_g": 0.0, "ash_g": 1000.0, "nfc_g": 0.0, "starch_g": 0.0, "sugar_g": 0.0,
        "ca_g": 380.0, "ca_bio": 0.75, "p_g": 0.0, "p_bio": 0.0, "mg_g": 0.0, "k_g": 0.0, "na_g": 0.0, "cl_g": 0.0, "s_g": 0.0,
        "cu_mg": 0.0, "co_mg": 0.0, "i_mg": 0.0, "fe_mg": 0.0, "mn_mg": 0.0, "se_mg": 0.0, "zn_mg": 0.0,
        "eaa_rup_pct": {}, "price_byn_t": 240.0,
    },
    {
        "id": "mcp", "name": "Монокальцийфосфат / Дикальцийфосфат (97% СВ)", "type": "mineral",
        "dm_pct": 97.0, "me_mj": 0.0, "nel_mj": 0.0, "cp_g": 0.0, "rup_pct_cp": 0.0, "rup_dig": 0.0,
        "ndf_g": 0.0, "adf_g": 0.0, "ee_g": 0.0, "ash_g": 1000.0, "nfc_g": 0.0, "starch_g": 0.0, "sugar_g": 0.0,
        "ca_g": 164.0, "ca_bio": 0.95, "p_g": 216.0, "p_bio": 0.80, "mg_g": 0.0, "k_g": 0.0, "na_g": 0.0, "cl_g": 0.0, "s_g": 12.0,
        "cu_mg": 0.0, "co_mg": 0.0, "i_mg": 0.0, "fe_mg": 0.0, "mn_mg": 0.0, "se_mg": 0.0, "zn_mg": 0.0,
        "eaa_rup_pct": {}, "price_byn_t": 2100.0,
    },
    {
        "id": "nacl", "name": "Соль поваренная NaCl (100% СВ)", "type": "mineral",
        "dm_pct": 100.0, "me_mj": 0.0, "nel_mj": 0.0, "cp_g": 0.0, "rup_pct_cp": 0.0, "rup_dig": 0.0,
        "ndf_g": 0.0, "adf_g": 0.0, "ee_g": 0.0, "ash_g": 1000.0, "nfc_g": 0.0, "starch_g": 0.0, "sugar_g": 0.0,
        "ca_g": 0.0, "ca_bio": 0.0, "p_g": 0.0, "p_bio": 0.0, "mg_g": 0.0, "k_g": 0.0, "na_g": 393.4, "cl_g": 606.6, "s_g": 0.0,
        "cu_mg": 0.0, "co_mg": 0.0, "i_mg": 0.0, "fe_mg": 0.0, "mn_mg": 0.0, "se_mg": 0.0, "zn_mg": 0.0,
        "eaa_rup_pct": {}, "price_byn_t": 320.0,
    },
    {
        "id": "nahco3", "name": "Сода питьевая NaHCO₃ (буфер рубца, 100% СВ)", "type": "mineral",
        "dm_pct": 100.0, "me_mj": 0.0, "nel_mj": 0.0, "cp_g": 0.0, "rup_pct_cp": 0.0, "rup_dig": 0.0,
        "ndf_g": 0.0, "adf_g": 0.0, "ee_g": 0.0, "ash_g": 1000.0, "nfc_g": 0.0, "starch_g": 0.0, "sugar_g": 0.0,
        "ca_g": 0.0, "ca_bio": 0.0, "p_g": 0.0, "p_bio": 0.0, "mg_g": 0.0, "k_g": 0.0, "na_g": 270.0, "cl_g": 0.0, "s_g": 0.0,
        "cu_mg": 0.0, "co_mg": 0.0, "i_mg": 0.0, "fe_mg": 0.0, "mn_mg": 0.0, "se_mg": 0.0, "zn_mg": 0.0,
        "eaa_rup_pct": {}, "price_byn_t": 1450.0,
    },
    {
        "id": "anionic_salt", "name": "Анионная соль (Хлорид / Сульфат аммония для Сухостоя 2, 100% СВ)", "type": "mineral",
        "dm_pct": 100.0, "me_mj": 0.0, "nel_mj": 0.0, "cp_g": 1341.0, "rup_pct_cp": 0.0, "rup_dig": 0.0,
        "ndf_g": 0.0, "adf_g": 0.0, "ee_g": 0.0, "ash_g": 1000.0, "nfc_g": 0.0, "starch_g": 0.0, "sugar_g": 0.0,
        "ca_g": 0.0, "ca_bio": 0.0, "p_g": 0.0, "p_bio": 0.0, "mg_g": 0.0, "k_g": 0.0, "na_g": 0.0, "cl_g": 220.0, "s_g": 180.0,
        "cu_mg": 0.0, "co_mg": 0.0, "i_mg": 0.0, "fe_mg": 0.0, "mn_mg": 0.0, "se_mg": 0.0, "zn_mg": 0.0,
        "eaa_rup_pct": {}, "price_byn_t": 1850.0,
    },
    {
        "id": "premix_cattle", "name": "Премикс витаминно-минеральный КРС (1%, 98% СВ)", "type": "mineral",
        "dm_pct": 98.0, "me_mj": 4.0, "nel_mj": 2.5, "cp_g": 70.0, "rup_pct_cp": 20.0, "rup_dig": 0.70,
        "ndf_g": 170.0, "adf_g": 60.0, "ee_g": 10.0, "ash_g": 650.0, "nfc_g": 100.0, "starch_g": 0.0, "sugar_g": 0.0,
        "ca_g": 20.0, "ca_bio": 0.85, "p_g": 10.0, "p_bio": 0.80, "mg_g": 25.0, "k_g": 2.0, "na_g": 1.5, "cl_g": 1.0, "s_g": 12.0,
        "cu_mg": 1200.0, "co_mg": 25.0, "i_mg": 60.0, "fe_mg": 1500.0, "mn_mg": 3000.0, "se_mg": 30.0, "zn_mg": 5500.0,
        "vit_a_iu": 600000, "vit_d_iu": 150000, "vit_e_iu": 3500,
        "eaa_rup_pct": {}, "price_byn_t": 4800.0,
    },
]

# Матрица двусторонних связей: Синдром биохимии крови <-> Дисбаланс рациона <-> Коррекция (Рядчиков / NASEM 2021 / Петровский)
rules_records = [
    {
        "pattern_code": "OSTEODYSTROPHY_ACIDOSIS_SUBCLINICAL",
        "biochem_signs": ["Снижение Ca:P (< 1.5)", "Гиперфосфатемия", "Снижение резервной щёлочности"],
        "ration_causes": ["НДК < 28% СВ или НДК грубых кормов < 19% СВ", "Избыток крахмала (> 28% СВ) / НСУ (> 43% СВ)", "Избыток отрубей / зерна при дефиците Ca"],
        "ration_actions": [
            "Снизить долю легкоферментируемых концентратов (ячмень/пшеница) на 1.0–1.5 кг/сут;",
            "Увеличить структурную клетчатку (сено/сенаж с резкой 3–5 см) до НДК ≥ 30–32% СВ;",
            "Ввести буферную смесь: сода питьевая NaHCO₃ 150–200 г + оксид магния 40–50 г/гол/сут;",
            "Выровнять доступный Ca : P до 1.6–1.8 : 1 добавлением кормового мела (80–150 г/сут).",
        ],
    },
    {
        "pattern_code": "HEPATODYSTROPHY_INITIAL",
        "biochem_signs": ["Гиперферментемия АСТ/ГГТ", "Гипербилирубинемия", "Гипоальбуминемия", "Снижение общего Ca при норме Ca²⁺"],
        "ration_causes": ["Отрицательный энергетический баланс в раздой", "Избыток сырого жира (> 6.5% СВ)", "Микотоксины в силосе/сенаже или жмыхах"],
        "ration_actions": [
            "Ограничить сырой жир в рационе до ≤ 5.5–6.0% СВ (исключить необработанные масличные);",
            "Повысить глюкогенную энергию (сухая кукурузная дерть, пропиленгликоль 200–250 мл/сут);",
            "Ввести гепатопротекторы в премикс: защищённый холин (60 г/сут) + защищённый метионин (15–20 г/сут);",
            "Добавить адсорбент микотоксинов и проверить поражённые слои силосной траншеи.",
        ],
    },
    {
        "pattern_code": "KETOSIS_RISK",
        "biochem_signs": ["Гипогликемия (< 3.3 ммоль/л)", "Рост БГМК (BHB > 1.0)", "Рост НЭЖК (> 0.4)", "Гипокреатининемия («высыхание»)"],
        "ration_causes": ["Дефицит ОЭ/ЧЭЛ (> 6% от нормы)", "Низкое потребление СВ в первые 3 недели лактации", "Ожирение в сухостое (BCS > 3.75)"],
        "ration_actions": [
            "Повысить концентрацию ОЭ до 11.8–12.5 МДж/кг СВ за счёт кукурузы и защищённых жиров (до 0.4–0.5 кг);",
            "В Сухостое 1 снизить ОЭ до 8.5–9.0 МДж/кг СВ (ввод соломы 1.5–2.0 кг) для профилактики ожирения перед отёлом;",
            "Обеспечить баланс усвояемого метионина и лизина для транспорта липопротеинов из печени.",
        ],
    },
    {
        "pattern_code": "HYPOCALCEMIA_PARESIS_RISK",
        "biochem_signs": ["Гипокальциемия (< 2.4 ммоль/л)", "Снижение ионизированного Ca²⁺ (< 1.1)", "Гипомагниемия"],
        "ration_causes": ["Высокий калий (K > 1.2% СВ) и положительный КАБ/DCAD (> +100 мЭкв/кг) в Сухостое 2", "Дефицит магния (< 0.35% СВ в транзитном периоде)"],
        "ration_actions": [
            "В Сухостое 2 (21–0 дн. до отёла) исключить корма с высоким калием (люцерновый сенаж, патоку) и соду;",
            "Ввести анионные соли (хлорид/сульфат аммония или магния) до целевого DCAD = −100 мЭкв/кг СВ (контроль pH мочи 6.2–6.8);",
            "Сразу после отёла перевести корову на рацион с высоким КАБ (+250…+350 мЭкв/кг) и доступным Ca ≥ 0.75% СВ.",
        ],
    },
    {
        "pattern_code": "HYPERUREMIA_REPRO",
        "biochem_signs": ["Гиперуремия (> 6.7 ммоль/л)", "Снижение А/Г коэффициента", "Яловость / тихая охота"],
        "ration_causes": ["Избыток расщепляемого в рубце протеина РРБ (> 11.5% СВ) при дефиците легкодоступных углеводов"],
        "ration_actions": [
            "Снизить долю высокорасщепляемого протеина (зелёная трава/бобовый сенаж без баланса энергии, карбамид);",
            "Заменить часть подсолнечного жмыха на соевый шрот с высоким транзитным белком НРБ (RUP);",
            "Добавить легкоферментируемые углеводы (дерть ячменя/кукурузы, меласса) для связывания аммиака в микробный белок.",
        ],
    },
]

with (DB_DIR / "feeds_composition.jsonl").open("w", encoding="utf-8") as f:
    for r in feeds_records:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")

with (DB_DIR / "biochem_feed_rules.jsonl").open("w", encoding="utf-8") as f:
    for r in rules_records:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")

print("✅ Созданы feeding_db/feeds_composition.jsonl и feeding_db/biochem_feed_rules.jsonl")