import json
from pathlib import Path

DB_DIR = Path("feeding_db")
DB_DIR.mkdir(exist_ok=True)

# 1. Нормативы NASEM 2021 (Таблицы 21-1, 21-2, 21-3, стр. 471–473; концентрации в % или мг/кг или МЕ/кг СВ)
# Коэффициент перевода: 1 Мкал = 4.184 МДж
nasem_records = [
    {
        "standard": "NASEM_2021", "breed": "Holstein", "stage_code": "HEIFER_100D",
        "label": "Ремонтные тёлки Голштинские (100 дн., ЖМ 120 кг, привес 0.7 кг/сут)",
        "bw_kg": 120, "adg_kg": 0.7, "dmi_kg": 3.9, "me_mj_kg": round(2.26 * 4.184, 2), "nel_mj_kg": 0.0,
        "rdp_pct": 10.0, "rup_pct": 6.6, "cp_pct": 16.6, "mp_pct": 9.5,
        "ndf_min_pct": 25.0, "ndf_max_pct": 33.0, "fndf_min_pct": 19.0, "starch_max_pct": 20.0,
        "ca_pct": 0.58, "p_pct": 0.32, "mg_pct": 0.14, "k_pct": 0.51, "na_pct": 0.17, "cl_pct": 0.14, "s_pct": 0.20,
        "dcad_meq_kg": 39, "cu_mg_kg": 16, "co_mg_kg": 0.20, "i_mg_kg": 0.69, "fe_mg_kg": 61, "mn_mg_kg": 49, "se_mg_kg": 0.3, "zn_mg_kg": 47,
        "vit_a_iu_kg": 3390, "vit_d_iu_kg": 924, "vit_e_iu_kg": 49,
    },
    {
        "standard": "NASEM_2021", "breed": "Holstein", "stage_code": "HEIFER_350D",
        "label": "Ремонтные тёлки Голштинские (350 дн., ЖМ 330 кг, привес 0.8 кг/сут)",
        "bw_kg": 330, "adg_kg": 0.8, "dmi_kg": 8.5, "me_mj_kg": round(1.95 * 4.184, 2), "nel_mj_kg": 0.0,
        "rdp_pct": 10.0, "rup_pct": 2.6, "cp_pct": 12.6, "mp_pct": 6.8,
        "ndf_min_pct": 25.0, "ndf_max_pct": 33.0, "fndf_min_pct": 19.0, "starch_max_pct": 20.0,
        "ca_pct": 0.44, "p_pct": 0.21, "mg_pct": 0.12, "k_pct": 0.54, "na_pct": 0.16, "cl_pct": 0.13, "s_pct": 0.20,
        "dcad_meq_kg": 45, "cu_mg_kg": 15, "co_mg_kg": 0.20, "i_mg_kg": 0.53, "fe_mg_kg": 24, "mn_mg_kg": 38, "se_mg_kg": 0.3, "zn_mg_kg": 36,
        "vit_a_iu_kg": 4698, "vit_d_iu_kg": 1281, "vit_e_iu_kg": 68,
    },
    {
        "standard": "NASEM_2021", "breed": "Holstein", "stage_code": "DRY_1",
        "label": "Сухостой 1 Голштинские (60–21 дн. до отёла, ЖМ 740 кг)",
        "bw_kg": 740, "adg_kg": 0.1, "dmi_kg": 13.9, "me_mj_kg": round(1.93 * 4.184, 2), "nel_mj_kg": round(1.28 * 4.184, 2),
        "rdp_pct": 10.0, "rup_pct": 1.9, "cp_pct": 11.9, "mp_pct": 5.2,
        "ndf_min_pct": 25.0, "ndf_max_pct": 50.0, "fndf_min_pct": 22.0, "starch_max_pct": 20.0,
        "ca_pct": 0.31, "p_pct": 0.19, "mg_pct": 0.13, "k_pct": 0.62, "na_pct": 0.16, "cl_pct": 0.13, "s_pct": 0.20,
        "dcad_meq_kg": 66, "cu_mg_kg": 18, "co_mg_kg": 0.20, "i_mg_kg": 0.51, "fe_mg_kg": 13, "mn_mg_kg": 38, "se_mg_kg": 0.3, "zn_mg_kg": 30,
        "vit_a_iu_kg": 5850, "vit_d_iu_kg": 1595, "vit_e_iu_kg": 85,
    },
    {
        "standard": "NASEM_2021", "breed": "Holstein", "stage_code": "DRY_2",
        "label": "Сухостой 2 — транзитный период Голштинские (< 21 дн. до отёла, ЖМ 740 кг)",
        "bw_kg": 740, "adg_kg": 0.1, "dmi_kg": 12.3, "me_mj_kg": round(2.25 * 4.184, 2), "nel_mj_kg": round(1.49 * 4.184, 2),
        "rdp_pct": 10.0, "rup_pct": 4.3, "cp_pct": 14.3, "mp_pct": 6.7,
        "ndf_min_pct": 25.0, "ndf_max_pct": 45.0, "fndf_min_pct": 22.0, "starch_max_pct": 20.0,
        "ca_pct": 0.39, "p_pct": 0.21, "mg_pct": 0.14, "k_pct": 0.69, "na_pct": 0.17, "cl_pct": 0.14, "s_pct": 0.20,
        "dcad_meq_kg": -100, "cu_mg_kg": 19, "co_mg_kg": 0.20, "i_mg_kg": 0.54, "fe_mg_kg": 15, "mn_mg_kg": 43, "se_mg_kg": 0.3, "zn_mg_kg": 32,
        "vit_a_iu_kg": 6630, "vit_d_iu_kg": 1810, "vit_e_iu_kg": 181,
    },
    {
        "standard": "NASEM_2021", "breed": "Holstein", "stage_code": "FRESH",
        "label": "Новотельные / раздой Голштинские (20 дн. лакт., ЖМ 700 кг, удой 53 кг, жир 3.7%, белок 2.8%)",
        "bw_kg": 700, "milk_kg": 53.0, "fat_pct": 3.7, "prot_pct": 2.8, "dmi_kg": 25.8,
        "me_mj_kg": round(2.58 * 4.184, 2), "nel_mj_kg": round(1.70 * 4.184, 2),
        "rdp_pct": 10.0, "rup_pct": 7.5, "cp_pct": 17.5, "mp_pct": 10.9,
        "ndf_min_pct": 25.0, "ndf_max_pct": 33.0, "fndf_min_pct": 19.0, "starch_max_pct": 30.0,
        "ca_pct": 0.64, "p_pct": 0.39, "mg_pct": 0.18, "k_pct": 1.10, "na_pct": 0.23, "cl_pct": 0.34, "s_pct": 0.20,
        "dcad_meq_kg": 157, "cu_mg_kg": 10, "co_mg_kg": 0.20, "i_mg_kg": 0.47, "fe_mg_kg": 21, "mn_mg_kg": 31, "se_mg_kg": 0.3, "zn_mg_kg": 66,
        "vit_a_iu_kg": 3687, "vit_d_iu_kg": 1085, "vit_e_iu_kg": 22,
        "eaa_g_day": {"His": 73, "Ile": 152, "Leu": 254, "Lys": 216, "Met": 69, "Phe": 157, "Thr": 143, "Trp": 35, "Val": 168},
    },
    {
        "standard": "NASEM_2021", "breed": "Holstein", "stage_code": "LACT_PEAK",
        "label": "Пик лактации Голштинские (100 дн. лакт., ЖМ 700 кг, удой 55 кг, жир 3.5%, белок 2.8%)",
        "bw_kg": 700, "milk_kg": 55.0, "fat_pct": 3.5, "prot_pct": 2.8, "dmi_kg": 29.4,
        "me_mj_kg": round(2.73 * 4.184, 2), "nel_mj_kg": round(1.80 * 4.184, 2),
        "rdp_pct": 10.0, "rup_pct": 7.4, "cp_pct": 17.4, "mp_pct": 10.2,
        "ndf_min_pct": 25.0, "ndf_max_pct": 33.0, "fndf_min_pct": 19.0, "starch_max_pct": 30.0,
        "ca_pct": 0.60, "p_pct": 0.37, "mg_pct": 0.18, "k_pct": 1.00, "na_pct": 0.22, "cl_pct": 0.32, "s_pct": 0.20,
        "dcad_meq_kg": 135, "cu_mg_kg": 8, "co_mg_kg": 0.20, "i_mg_kg": 0.42, "fe_mg_kg": 19, "mn_mg_kg": 28, "se_mg_kg": 0.3, "zn_mg_kg": 62,
        "vit_a_iu_kg": 3303, "vit_d_iu_kg": 952, "vit_e_iu_kg": 19,
        "eaa_g_day": {"His": 79, "Ile": 164, "Leu": 273, "Lys": 232, "Met": 74, "Phe": 169, "Thr": 155, "Trp": 38, "Val": 181},
    },
    {
        "standard": "NASEM_2021", "breed": "Holstein", "stage_code": "LACT_MID",
        "label": "Середина / спад лактации Голштинские (200 дн. лакт., ЖМ 700 кг, удой 43 кг, жир 3.8%, белок 3.3%)",
        "bw_kg": 700, "milk_kg": 43.0, "fat_pct": 3.8, "prot_pct": 3.3, "dmi_kg": 27.4,
        "me_mj_kg": round(2.60 * 4.184, 2), "nel_mj_kg": round(1.73 * 4.184, 2),
        "rdp_pct": 10.0, "rup_pct": 7.5, "cp_pct": 17.5, "mp_pct": 10.1,
        "ndf_min_pct": 25.0, "ndf_max_pct": 33.0, "fndf_min_pct": 19.0, "starch_max_pct": 30.0,
        "ca_pct": 0.58, "p_pct": 0.35, "mg_pct": 0.17, "k_pct": 0.99, "na_pct": 0.21, "cl_pct": 0.29, "s_pct": 0.20,
        "dcad_meq_kg": 137, "cu_mg_kg": 10, "co_mg_kg": 0.20, "i_mg_kg": 0.41, "fe_mg_kg": 16, "mn_mg_kg": 27, "se_mg_kg": 0.3, "zn_mg_kg": 61,
        "vit_a_iu_kg": 3103, "vit_d_iu_kg": 1021, "vit_e_iu_kg": 20,
        "eaa_g_day": {"His": 72, "Ile": 149, "Leu": 249, "Lys": 212, "Met": 68, "Phe": 154, "Thr": 142, "Trp": 34, "Val": 165},
    },
]

# 2. Нормативы В.Г. Рядчикова (2014, Табл. 18.1 и Приложения 5–13; концентрации в СВ)
ryadchikov_records = [
    {
        "standard": "RYADCHIKOV_2014", "stage_code": "DRY_1",
        "label": "Сухостой 1 (60–20 дн. до отёла, ЖМ 580–600 кг, BCS=3, Прил. 6/10)",
        "bw_kg": 600, "dmi_kg": 12.0, "me_mj_kg": 8.5, "cp_pct": 10.8, "rdp_pct": 8.3, "rup_pct": 2.5,
        "ndf_min_pct": 45.0, "ndf_max_pct": 52.0, "adf_min_pct": 30.0, "nfc_max_pct": 30.0,
        "ca_pct": 0.45, "ca_avail_pct": 0.156, "p_pct": 0.23, "p_avail_pct": 0.147, "mg_pct": 0.16, "nacl_pct": 0.12,
        "dcad_meq_kg": 150,
    },
    {
        "standard": "RYADCHIKOV_2014", "stage_code": "DRY_2",
        "label": "Сухостой 2 — транзитный период (21–0 дн. до отёла, ЖМ 600 кг, Прил. 5)",
        "bw_kg": 600, "dmi_kg": 11.0, "me_mj_kg": 10.8, "cp_pct": 14.0, "rdp_pct": 9.1, "rup_pct": 4.9,
        "ndf_min_pct": 38.0, "ndf_max_pct": 42.0, "adf_min_pct": 24.0, "nfc_max_pct": 39.4,
        "ca_pct": 0.54, "ca_avail_pct": 0.25, "p_pct": 0.305, "p_avail_pct": 0.19, "mg_pct": 0.20, "nacl_pct": 0.30,
        "dcad_meq_kg": -100,
    },
    {
        "standard": "RYADCHIKOV_2014", "stage_code": "FRESH",
        "label": "Новотельные / раздой (0–21 дн. после отёла, ЖМ 600 кг, удой 30 кг, жир 3.6–3.9%, белок 3.3%, Табл. 18.1)",
        "bw_kg": 600, "milk_kg": 30.0, "fat_pct": 3.6, "prot_pct": 3.3, "dmi_kg": 15.7,
        "me_mj_kg": 12.9, "cp_pct": 21.2, "mp_pct": 13.8, "rdp_pct": 14.2, "rup_pct": 7.0,
        "ndf_min_pct": 25.0, "ndf_max_pct": 33.0, "adf_min_pct": 17.0, "nfc_max_pct": 44.0,
        "ca_pct": 0.76, "ca_avail_pct": 0.40, "p_pct": 0.42, "p_avail_pct": 0.31, "mg_pct": 0.28,
        "k_pct": 1.20, "na_pct": 0.36, "cl_pct": 0.38, "s_pct": 0.20, "dcad_meq_kg": 300,
        "co_mg_kg": 0.11, "cu_mg_kg": 16, "i_mg_kg": 0.80, "fe_mg_kg": 19, "mn_mg_kg": 21, "se_mg_kg": 0.3, "zn_mg_kg": 65,
        "vit_a_iu_kg": 7000, "vit_d_iu_kg": 2000, "vit_e_iu_kg": 40,
    },
    {
        "standard": "RYADCHIKOV_2014", "stage_code": "LACT_PEAK",
        "label": "Пик лактации (22–120 дн. после отёла, ЖМ 600 кг, удой 30 кг, жир 3.6%, белок 3.3%, Табл. 18.1)",
        "bw_kg": 600, "milk_kg": 30.0, "fat_pct": 3.6, "prot_pct": 3.3, "dmi_kg": 19.8,
        "me_mj_kg": 10.7, "cp_pct": 16.8, "mp_pct": 11.4, "rdp_pct": 11.2, "rup_pct": 5.6,
        "ndf_min_pct": 25.0, "ndf_max_pct": 33.0, "adf_min_pct": 17.0, "nfc_max_pct": 44.0,
        "ca_pct": 0.65, "ca_avail_pct": 0.27, "p_pct": 0.34, "p_avail_pct": 0.23, "mg_pct": 0.18,
        "k_pct": 1.02, "na_pct": 0.22, "cl_pct": 0.25, "s_pct": 0.20, "dcad_meq_kg": 300,
        "co_mg_kg": 0.11, "cu_mg_kg": 11, "i_mg_kg": 0.55, "fe_mg_kg": 14, "mn_mg_kg": 14, "se_mg_kg": 0.3, "zn_mg_kg": 45,
        "vit_a_iu_kg": 5000, "vit_d_iu_kg": 1500, "vit_e_iu_kg": 24,
    },
    {
        "standard": "RYADCHIKOV_2014", "stage_code": "LACT_MID",
        "label": "Середина / спад лактации (121–305 дн., ЖМ 600 кг, удой 20 кг, жир 3.6–3.9%, белок 3.3%, Табл. 18.1)",
        "bw_kg": 600, "milk_kg": 20.0, "fat_pct": 3.6, "prot_pct": 3.3, "dmi_kg": 16.7,
        "me_mj_kg": 9.8, "cp_pct": 14.7, "mp_pct": 9.6, "rdp_pct": 10.3, "rup_pct": 4.4,
        "ndf_min_pct": 25.0, "ndf_max_pct": 33.0, "adf_min_pct": 17.0, "nfc_max_pct": 44.0,
        "ca_pct": 0.63, "ca_avail_pct": 0.27, "p_pct": 0.31, "p_avail_pct": 0.22, "mg_pct": 0.17,
        "k_pct": 1.00, "na_pct": 0.22, "cl_pct": 0.24, "s_pct": 0.20, "dcad_meq_kg": 300,
        "ca_pct": 0.63, "ca_avail_pct": 0.27, "p_pct": 0.31, "p_avail_pct": 0.22, "mg_pct": 0.17,
        "k_pct": 1.00, "na_pct": 0.22, "cl_pct": 0.24, "s_pct": 0.20, "dcad_meq_kg": 300,
        "co_mg_kg": 0.11, "cu_mg_kg": 11, "i_mg_kg": 0.60, "fe_mg_kg": 12, "mn_mg_kg": 14, "se_mg_kg": 0.3, "zn_mg_kg": 40,
        "vit_a_iu_kg": 5000, "vit_d_iu_kg": 1500, "vit_e_iu_kg": 28,
    },
]

with (DB_DIR / "norms_nasem_2021.jsonl").open("w", encoding="utf-8") as f:
    for r in nasem_records:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")

with (DB_DIR / "norms_ryadchikov.jsonl").open("w", encoding="utf-8") as f:
    for r in ryadchikov_records:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")

print("✅ Созданы feeding_db/norms_nasem_2021.jsonl и feeding_db/norms_ryadchikov.jsonl")