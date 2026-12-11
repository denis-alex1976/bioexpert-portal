import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

DB_DIR = Path("feeding_db")
FEEDS_JSONL = DB_DIR / "feeds_composition.jsonl"
NASEM_JSONL = DB_DIR / "norms_nasem_2021.jsonl"
RYAD_JSONL = DB_DIR / "norms_ryadchikov.jsonl"
RULES_JSONL = DB_DIR / "biochem_feed_rules.jsonl"

# Эталонные рационы по технологическим группам КРС (Приложения 5–13 Рядчикова, кг натуры/гол/сут)
GROUP_RATION_PRESETS: Dict[str, Dict[str, Any]] = {
    "Новотельные / раздой (0–21 дн. лактации)": {
        "stage_code": "FRESH", "bw_kg": 650.0, "milk_kg": 35.0, "fat_pct": 3.8, "prot_pct": 3.2, "lact_week": 2, "preg_days": 0, "adg_kg": -0.5,
        "feeds": {
            "Силос кукурузный (восковой спелости, 35% СВ)": 13.5,
            "Сенаж люцерновый (45–50% СВ)": 5.5,
            "Сено люцерновое (85% СВ)": 1.6,
            "Кукуруза зерно / дерть (88% СВ)": 4.2,
            "Отруби пшеничные (89% СВ)": 0.4,
            "Патока / меласса свекловичная (77% СВ)": 0.55,
            "Шрот соевый (90% СВ)": 3.8,
            "Жмых подсолнечный (90% СВ)": 0.70,
            "Жир защищённый (кальциевые соли ЖК, 99% СВ)": 0.50,
            "Премикс витаминно-минеральный КРС (1%, 98% СВ)": 0.20,
            "Мел кормовой (CaCO₃, 100% СВ)": 0.20,
            "Соль поваренная NaCl (100% СВ)": 0.12,
            "Сода питьевая NaHCO₃ (буфер рубца, 100% СВ)": 0.15,
        },
    },
    "Пик / разгар лактации (22–120 дн. лактации)": {
        "stage_code": "LACT_PEAK", "bw_kg": 650.0, "milk_kg": 38.0, "fat_pct": 3.6, "prot_pct": 3.2, "lact_week": 10, "preg_days": 0, "adg_kg": 0.0,
        "feeds": {
            "Силос кукурузный (восковой спелости, 35% СВ)": 15.0,
            "Сенаж люцерновый (45–50% СВ)": 6.0,
            "Сено люцерновое (85% СВ)": 2.0,
            "Кукуруза зерно / дерть (88% СВ)": 3.5,
            "Пшеница зерно / дерть (88% СВ)": 1.5,
            "Ячмень зерно / дерть (88% СВ)": 1.5,
            "Патока / меласса свекловичная (77% СВ)": 0.75,
            "Шрот соевый (90% СВ)": 2.6,
            "Жмых подсолнечный (90% СВ)": 1.8,
            "Отруби пшеничные (89% СВ)": 0.5,
            "Премикс витаминно-минеральный КРС (1%, 98% СВ)": 0.22,
            "Мел кормовой (CaCO₃, 100% СВ)": 0.20,
            "Соль поваренная NaCl (100% СВ)": 0.13,
        },
    },
    "Середина и спад лактации (121–305 дн. лактации)": {
        "stage_code": "LACT_MID", "bw_kg": 650.0, "milk_kg": 24.0, "fat_pct": 3.9, "prot_pct": 3.3, "lact_week": 24, "preg_days": 140, "adg_kg": 0.25,
        "feeds": {
            "Силос кукурузный (восковой спелости, 35% СВ)": 14.5,
            "Сенаж люцерновый (45–50% СВ)": 6.0,
            "Сено люцерновое (85% СВ)": 1.5,
            "Отруби пшеничные (89% СВ)": 0.9,
            "Кукуруза зерно / дерть (88% СВ)": 3.5,
            "Жом свекловичный сухой (88% СВ)": 1.0,
            "Шрот соевый (90% СВ)": 2.4,
            "Патока / меласса свекловичная (77% СВ)": 0.5,
            "Жмых подсолнечный (90% СВ)": 0.55,
            "Премикс витаминно-минеральный КРС (1%, 98% СВ)": 0.18,
            "Соль поваренная NaCl (100% СВ)": 0.09,
            "Мел кормовой (CaCO₃, 100% СВ)": 0.18,
        },
    },
    "Сухостой 1 — ранний сухостой (60–22 дн. до отёла)": {
        "stage_code": "DRY_1", "bw_kg": 680.0, "milk_kg": 0.0, "fat_pct": 0.0, "prot_pct": 0.0, "lact_week": 0, "preg_days": 245, "adg_kg": 0.1,
        "feeds": {
            "Силос кукурузный (молочно-воск. спелости, 30% СВ)": 14.0,
            "Сенаж злаково-бобовый (45% СВ)": 5.5,
            "Сено злаковое (85% СВ)": 4.0,
            "Солома пшеничная / ячменная (90% СВ)": 0.8,
            "Жмых подсолнечный (90% СВ)": 0.5,
            "Премикс витаминно-минеральный КРС (1%, 98% СВ)": 0.12,
            "Соль поваренная NaCl (100% СВ)": 0.02,
        },
    },
    "Сухостой 2 — транзитный период (21–0 дн. до отёла)": {
        "stage_code": "DRY_2", "bw_kg": 700.0, "milk_kg": 0.0, "fat_pct": 0.0, "prot_pct": 0.0, "lact_week": 0, "preg_days": 270, "adg_kg": 0.1,
        "feeds": {
            "Силос кукурузный (молочно-воск. спелости, 30% СВ)": 11.5,
            "Сенаж злаково-бобовый (45% СВ)": 4.0,
            "Сено злаковое (85% СВ)": 1.0,
            "Кукуруза зерно / дерть (88% СВ)": 2.1,
            "Жом свекловичный сухой (88% СВ)": 0.3,
            "Шрот соевый (90% СВ)": 1.7,
            "Жмых подсолнечный (90% СВ)": 0.4,
            "Анионная соль (Хлорид / Сульфат аммония для Сухостоя 2, 100% СВ)": 0.18,
            "Премикс витаминно-минеральный КРС (1%, 98% СВ)": 0.12,
            "Мел кормовой (CaCO₃, 100% СВ)": 0.10,
        },
    },
    "Ремонтные тёлки (10–14 мес., привес 800 г/сут)": {
        "stage_code": "HEIFER_350D", "bw_kg": 330.0, "milk_kg": 0.0, "fat_pct": 0.0, "prot_pct": 0.0, "lact_week": 0, "preg_days": 0, "adg_kg": 0.80,
        "feeds": {
            "Силос кукурузный (молочно-воск. спелости, 30% СВ)": 4.5,
            "Сенаж люцерновый (45–50% СВ)": 2.2,
            "Сено люцерновое (85% СВ)": 1.5,
            "Отруби пшеничные (89% СВ)": 0.5,
            "Шрот соевый (90% СВ)": 0.45,
            "Жмых подсолнечный (90% СВ)": 0.45,
            "Кукуруза зерно / дерть (88% СВ)": 0.55,
            "Ячмень зерно / дерть (88% СВ)": 0.35,
            "Премикс витаминно-минеральный КРС (1%, 98% СВ)": 0.08,
            "Соль поваренная NaCl (100% СВ)": 0.025,
            "Мел кормовой (CaCO₃, 100% СВ)": 0.015,
        },
    },
}


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    out: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def _rb_cur_auth() -> Tuple[str, str]:
    try:
        import streamlit as st
        u = st.session_state.get("auth_user") or {}
        return str(u.get("username") or "superadmin"), str(u.get("role") or "user")
    except Exception:
        return "superadmin", "superadmin"


def load_feeds_from_jsonl() -> Dict[str, Dict[str, Any]]:
    uname, role = _rb_cur_auth()
    rows = _read_jsonl(FEEDS_JSONL)
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        if "name" not in r:
            continue
        owner = r.get("created_by") or "superadmin"
        is_glob = bool(r.get("is_global", True)) if "created_by" not in r else bool(r.get("is_global", False))
        rec = {**r, "created_by": owner, "is_global": is_glob}
        if role == "superadmin" or is_glob or owner == uname:
            out[r["name"]] = rec
    return out


def append_feed_to_jsonl(record: Dict[str, Any]) -> None:
    uname, role = _rb_cur_auth()
    rec = dict(record)
    rec["created_by"] = uname
    rec["is_global"] = role in ("superadmin", "admin")
    DB_DIR.mkdir(exist_ok=True)
    with FEEDS_JSONL.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def delete_custom_feed_from_jsonl(feed_name: str) -> bool:
    uname, role = _rb_cur_auth()
    rows = _read_jsonl(FEEDS_JSONL)
    new_rows: List[Dict[str, Any]] = []
    deleted = False
    for r in rows:
        if r.get("name") == feed_name:
            owner = r.get("created_by") or "superadmin"
            is_builtin = "created_by" not in r
            if not is_builtin and (role == "superadmin" or owner == uname):
                deleted = True
                continue
        new_rows.append(r)
    if deleted:
        with FEEDS_JSONL.open("w", encoding="utf-8") as f:
            for r in new_rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return deleted


def publish_feed_in_jsonl(feed_name: str) -> bool:
    _, role = _rb_cur_auth()
    if role != "superadmin":
        return False
    rows = _read_jsonl(FEEDS_JSONL)
    updated = False
    for r in rows:
        if r.get("name") == feed_name:
            r["is_global"] = True
            updated = True
    if updated:
        with FEEDS_JSONL.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return updated


def load_standard_norms(standard: str, stage_code: str) -> Dict[str, Any]:
    path = NASEM_JSONL if standard == "NASEM_2021" else RYAD_JSONL
    rows = _read_jsonl(path)
    for r in rows:
        if r.get("stage_code") == stage_code:
            return r
    return rows[0] if rows else {}


def load_biochem_feed_rules() -> List[Dict[str, Any]]:
    return _read_jsonl(RULES_JSONL)

def calculate_requirements_dual(
    standard: str, stage_code: str, bw_kg: float, milk_kg: float, fat_pct: float,
    prot_pct: float, lact_week: int, preg_days: int, adg_kg: float
) -> Dict[str, Any]:
    """Расчёт потребностей по выбранному стандарту: NASEM_2021 или RYADCHIKOV_2014."""
    norm_row = load_standard_norms(standard, stage_code)
    ebw = bw_kg ** 0.75

    if milk_kg > 0:
        m4 = (fat_pct * milk_kg) / 4.0
        w_adj = 1.0 - math.exp(-0.192 * (max(1, lact_week) + 3.67))
        dmi_req = (0.372 * m4 + 0.0968 * ebw) * w_adj
    else:
        dmi_req = bw_kg * (0.0175 if stage_code == "DRY_2" else (0.0195 if stage_code == "DRY_1" else 0.024))

    # Обменная энергия (МДж/сут): в NASEM 2021 поддержание на ~18% выше, чем в NRC-2001/Рядчикове
    maint_k = 0.635 if standard == "NASEM_2021" else 0.540
    me_maint = maint_k * ebw
    nel_milk = (0.389 * fat_pct + 0.229 * prot_pct + 0.80) if milk_kg > 0 else 0.0
    me_milk = nel_milk * (1.52 if standard == "NASEM_2021" else 1.61) * milk_kg
    me_preg = (((2.0 * 0.00159 * preg_days - 0.0352) / 0.14) * 4.184) if preg_days >= 190 else 0.0
    me_bw = (adg_kg * 20.5) if adg_kg < 0 else (adg_kg * 32.0)
    me_req = max(35.0, me_maint + me_milk + me_preg + me_bw)

    # Обменный белок ОБ (г/сут) и Сырой белок СБ (г/сут)
    mp_maint = 4.1 * (bw_kg ** 0.50) + 0.3 * (bw_kg ** 0.60) + (1.9 * 6.25 * dmi_req * 0.4) / 0.67
    mp_eff = 0.69 if standard == "NASEM_2021" else 0.67
    mp_milk = ((milk_kg * prot_pct * 10.0 * 0.95) / mp_eff) if milk_kg > 0 else 0.0
    fetus_adg = 670.0 * ((0.0625 * bw_kg) / 45.0) if preg_days >= 190 else 0.0
    mp_preg = ((fetus_adg * 0.19) / 0.33) if preg_days >= 190 else 0.0
    mp_bw = (adg_kg * 139.7) if adg_kg < 0 else (adg_kg * 236.8)
    mp_req = max(350.0, mp_maint + mp_milk + mp_preg + mp_bw)
    cp_req = mp_req / (0.64 if standard == "NASEM_2021" else 0.65)

    # 9 незаменимых аминокислот (г/сут; NASEM 2021 Табл. 21-3 или пропорция к ОБ)
    eaa_base = norm_row.get("eaa_g_day") or {}
    scale_mp = mp_req / 2800.0
    eaa_req = {
        "His": round(eaa_base.get("His", 73) * scale_mp, 1),
        "Ile": round(eaa_base.get("Ile", 152) * scale_mp, 1),
        "Leu": round(eaa_base.get("Leu", 254) * scale_mp, 1),
        "Lys": round(eaa_base.get("Lys", 216) * scale_mp, 1),
        "Met": round(eaa_base.get("Met", 69) * scale_mp, 1),
        "Phe": round(eaa_base.get("Phe", 157) * scale_mp, 1),
        "Thr": round(eaa_base.get("Thr", 143) * scale_mp, 1),
        "Trp": round(eaa_base.get("Trp", 35) * scale_mp, 1),
        "Val": round(eaa_base.get("Val", 168) * scale_mp, 1),
    }

    # Доступные Ca и P (г/сут, стр. 287–288)
    ca_preg = (0.02456 * math.exp((0.05581 - 0.00007 * preg_days) * preg_days) - 0.02456 * math.exp((0.05581 - 0.00007 * (preg_days - 1)) * (preg_days - 1))) if preg_days >= 190 else 0.0
    ca_avail_req = 0.031 * bw_kg + 1.3 * milk_kg + max(0.0, ca_preg)
    p_preg = (0.02743 * math.exp((0.05527 - 0.000075 * preg_days) * preg_days) - 0.02743 * math.exp((0.05527 - 0.000075 * (preg_days - 1)) * (preg_days - 1))) if preg_days >= 190 else 0.0
    p_avail_req = 1.0 * dmi_req + 0.002 * bw_kg + 0.9 * milk_kg + max(0.0, p_preg)

    return {
        "standard": standard,
        "norm_row": norm_row,
        "dmi_req": round(dmi_req, 2),
        "me_req": round(me_req, 1),
        "mp_req": round(mp_req, 0),
        "cp_req": round(cp_req, 0),
        "eaa_req": eaa_req,
        "ca_avail_req": round(ca_avail_req, 1),
        "p_avail_req": round(p_avail_req, 1),
        "dcad_target_kg": norm_row.get("dcad_meq_kg", 150),
    }


def evaluate_ration_full(
    ration_kg_nat: Dict[str, float],
    feeds_db: Dict[str, Dict[str, Any]],
    req: Dict[str, Any],
    stage_code: str,
) -> Dict[str, Any]:
    """Полный расчёт питательности рациона по 3 уровням глубины и поиск триггеров биохимии."""
    tot_nat_kg = 0.0
    tot_dmi_kg = 0.0
    rough_dmi_kg = 0.0
    rough_ndf_g = 0.0
    tot_me = 0.0
    tot_cp = 0.0
    tot_rdp = 0.0
    tot_rup = 0.0
    mp_from_rup = 0.0
    eaa_from_rup = {k: 0.0 for k in ("His", "Ile", "Leu", "Lys", "Met", "Phe", "Thr", "Trp", "Val")}

    tot_ndf = 0.0
    tot_adf = 0.0
    tot_ee = 0.0
    tot_nfc = 0.0
    tot_starch = 0.0
    tot_sugar = 0.0

    ca_tot = 0.0
    ca_avail = 0.0
    p_tot = 0.0
    p_avail = 0.0
    mg_tot = 0.0
    k_tot = 0.0
    na_tot = 0.0
    cl_tot = 0.0
    s_tot = 0.0

    micro_tot = {"cu_mg": 0.0, "co_mg": 0.0, "i_mg": 0.0, "fe_mg": 0.0, "mn_mg": 0.0, "se_mg": 0.0, "zn_mg": 0.0}
    cost_byn = 0.0

    for fname, nat_kg in ration_kg_nat.items():
        if nat_kg <= 0 or fname not in feeds_db:
            continue
        f = feeds_db[fname]
        dmi = nat_kg * (f["dm_pct"] / 100.0)
        tot_nat_kg += nat_kg
        tot_dmi_kg += dmi
        if f["type"] == "roughage":
            rough_dmi_kg += dmi
            rough_ndf_g += dmi * f["ndf_g"]

        tot_me += dmi * f["me_mj"]
        cp_i = dmi * f["cp_g"]
        rup_i = cp_i * (f["rup_pct_cp"] / 100.0)
        rdp_i = cp_i - rup_i
        dig_rup = rup_i * f["rup_dig"]

        tot_cp += cp_i
        tot_rup += rup_i
        tot_rdp += rdp_i
        mp_from_rup += dig_rup

        eaa_map = f.get("eaa_rup_pct") or {}
        for aa in eaa_from_rup:
            eaa_from_rup[aa] += dig_rup * (eaa_map.get(aa, 0.0) / 100.0)

        tot_ndf += dmi * f["ndf_g"]
        tot_adf += dmi * f["adf_g"]
        tot_ee += dmi * f["ee_g"]
        tot_nfc += dmi * f["nfc_g"]
        tot_starch += dmi * f.get("starch_g", 0.0)
        tot_sugar += dmi * f.get("sugar_g", 0.0)

        ca_i = dmi * f["ca_g"]
        p_i = dmi * f["p_g"]
        ca_tot += ca_i
        p_tot += p_i
        ca_avail += ca_i * f.get("ca_bio", 0.45)
        p_avail += p_i * f.get("p_bio", 0.68)

        mg_tot += dmi * f["mg_g"]
        k_tot += dmi * f["k_g"]
        na_tot += dmi * f["na_g"]
        cl_tot += dmi * f["cl_g"]
        s_tot += dmi * f["s_g"]

        for mk in micro_tot:
            micro_tot[mk] += dmi * f.get(mk, 0.0)

        cost_byn += (nat_kg / 1000.0) * f.get("price_byn_t", 0.0)

    safe_dmi = max(0.5, tot_dmi_kg)
    mcp_actual = min(tot_me * 10.2, tot_rdp * 0.765)
    mp_total = mcp_actual * 0.64 + mp_from_rup

    # Профиль 9 незаменимых аминокислот микробного белка (% от истинного МСБ)
    mcp_eaa_pct = {"His": 2.0, "Ile": 5.7, "Leu": 8.1, "Lys": 8.1, "Met": 2.5, "Phe": 5.1, "Thr": 5.8, "Trp": 1.3, "Val": 6.2}
    eaa_total = {aa: round(mcp_actual * 0.80 * (mcp_eaa_pct[aa] / 100.0) + eaa_from_rup[aa], 1) for aa in eaa_from_rup}

    # DCAD в мЭкв / кг СВ (NASEM 2021, Табл. 21-1)
    na_g_kg = na_tot / safe_dmi
    k_g_kg = k_tot / safe_dmi
    cl_g_kg = cl_tot / safe_dmi
    s_g_kg = s_tot / safe_dmi
    dcad_meq_kg = round(((na_g_kg / 23.0) + (k_g_kg / 39.0) - (cl_g_kg / 35.5) - (s_g_kg / 16.0)) * 1000.0, 0)

    ndf_pct = round((tot_ndf / (safe_dmi * 1000.0)) * 100.0, 1)
    fndf_pct = round((rough_ndf_g / (safe_dmi * 1000.0)) * 100.0, 1)
    adf_pct = round((tot_adf / (safe_dmi * 1000.0)) * 100.0, 1)
    nfc_pct = round((tot_nfc / (safe_dmi * 1000.0)) * 100.0, 1)
    starch_pct = round((tot_starch / (safe_dmi * 1000.0)) * 100.0, 1)
    sugar_pct = round((tot_sugar / (safe_dmi * 1000.0)) * 100.0, 1)
    ee_pct = round((tot_ee / (safe_dmi * 1000.0)) * 100.0, 1)
    rough_pct = round((rough_dmi_kg / safe_dmi) * 100.0, 1)

    # Поиск сработавших триггеров из feeding_db/biochem_feed_rules.jsonl
    matched_patterns: List[str] = []
    if tot_me < req["me_req"] * 0.94:
        matched_patterns.append("KETOSIS_RISK")
    if ndf_pct < 27.5 or fndf_pct < 18.5 or nfc_pct > 43.5 or starch_pct > 29.0:
        matched_patterns.append("OSTEODYSTROPHY_ACIDOSIS_SUBCLINICAL")
    if tot_rdp > (tot_me * 10.2) / 0.765 + 230.0:
        matched_patterns.append("HYPERUREMIA_REPRO")
    if stage_code == "DRY_2" and dcad_meq_kg > 20.0:
        matched_patterns.append("HYPOCALCEMIA_PARESIS_RISK")
    if ee_pct > 6.5:
        matched_patterns.append("HEPATODYSTROPHY_INITIAL")

    return {
        "tot_nat_kg": round(tot_nat_kg, 2),
        "tot_dmi_kg": round(tot_dmi_kg, 2),
        "rough_pct": rough_pct,
        "conc_pct": round(100.0 - rough_pct, 1),
        "tot_me": round(tot_me, 1),
        "me_density": round(tot_me / safe_dmi, 2),
        "tot_cp": round(tot_cp, 0),
        "cp_pct": round((tot_cp / (safe_dmi * 1000.0)) * 100.0, 1),
        "tot_rdp": round(tot_rdp, 0),
        "tot_rup": round(tot_rup, 0),
        "mp_total": round(mp_total, 0),
        "eaa_total": eaa_total,
        "ndf_pct": ndf_pct,
        "fndf_pct": fndf_pct,
        "adf_pct": adf_pct,
        "nfc_pct": nfc_pct,
        "starch_pct": starch_pct,
        "sugar_pct": sugar_pct,
        "sugar_cp_ratio": round(tot_sugar / max(1.0, tot_cp), 2),
        "ee_pct": ee_pct,
        "ca_tot": round(ca_tot, 1),
        "ca_avail": round(ca_avail, 1),
        "p_tot": round(p_tot, 1),
        "p_avail": round(p_avail, 1),
        "ca_p_ratio": round(ca_tot / max(1.0, p_tot), 2),
        "mg_pct": round((mg_tot / (safe_dmi * 1000.0)) * 100.0, 2),
        "k_pct": round((k_tot / (safe_dmi * 1000.0)) * 100.0, 2),
        "na_pct": round((na_tot / (safe_dmi * 1000.0)) * 100.0, 2),
        "cl_pct": round((cl_tot / (safe_dmi * 1000.0)) * 100.0, 2),
        "s_pct": round((s_tot / (safe_dmi * 1000.0)) * 100.0, 2),
        "dcad_meq_kg": dcad_meq_kg,
        "micro_per_kg_dm": {k: round(v / safe_dmi, 2) for k, v in micro_tot.items()},
        "cost_byn": round(cost_byn, 2),
        "matched_patterns": matched_patterns,
    }

def apply_biochem_corrections_to_ration(
    ration_kg_nat: Dict[str, float], feeds_db: Dict[str, Dict[str, Any]], syndromes: List[str], stage_code: str,
) -> Tuple[Dict[str, float], List[str]]:
    """Адресная перебалансировка доз рациона под выявленные синдромы биохимии крови."""
    new_r = dict(ration_kg_nat)
    notes: List[str] = []

    def _add_feed(substr: str, delta_kg: float, max_kg: float) -> Optional[str]:
        for fn in feeds_db:
            if substr.lower() in fn.lower():
                cur = float(new_r.get(fn, 0.0))
                new_r[fn] = round(min(max_kg, max(0.0, cur + delta_kg)), 2)
                return fn
        return None

    if "KETOSIS_RISK" in syndromes or "HEPATODYSTROPHY_INITIAL" in syndromes:
        f_fat = _add_feed("жир защищ", 0.25, 0.70)
        f_corn = _add_feed("кукуруза зерно", 0.60, 5.50)
        notes.append(f"Энергодефицит / гепатодистрофия: увеличена плотность ОЭ ({f_fat or 'защищённый жир'} +0.25 кг, {f_corn or 'зерно'} +0.6 кг).")

    if "OSTEODYSTROPHY_ACIDOSIS_SUBCLINICAL" in syndromes:
        f_soda = _add_feed("сода питьевая", 0.15, 0.25)
        f_hay = _add_feed("сено", 0.80, 5.00)
        notes.append(f"Ацидозная остеодистрофия: введён буфер рубца ({f_soda or 'NaHCO₃'} +0.15 кг) и структурная клетчатка ({f_hay or 'сено'} +0.8 кг).")

    if "HYPOCALCEMIA_PARESIS_RISK" in syndromes:
        if stage_code == "DRY_2":
            f_an = _add_feed("анионная соль", 0.12, 0.28)
            notes.append(f"Риск пареза в Сухостое 2: увеличена доза анионной соли ({f_an or 'DCAD-соль'} +0.12 кг) для закисления DCAD до −100 мЭкв/кг СВ.")
        else:
            f_ca = _add_feed("мел кормовой", 0.08, 0.35)
            notes.append(f"Гипокальциемия в лактации: увеличена дача кальция ({f_ca or 'мел кормовой'} +0.08 кг).")

    if "ANEMIA_IRON_DEFICIENCY" in syndromes:
        f_pr = _add_feed("премикс", 0.05, 0.35)
        notes.append(f"Алиментарная анемия: увеличена норма витаминно-минерального премикса ({f_pr or 'премикс'} +50 г/сут).")

    return new_r, notes


def optimize_ration_linprog(
    feeds_db: Dict[str, Dict[str, Any]], req: Dict[str, Any], stage_code: str, current_ration: Dict[str, float],
) -> Optional[Dict[str, float]]:
    """Оптимизирует дозы кормов на минимум стоимости (BYN/сут) при соблюдении норм СВ, ОЭ, ОБ и НДК."""
    from scipy.optimize import linprog

    cand_names = [fn for fn, v in current_ration.items() if v > 0 and fn in feeds_db]
    if len(cand_names) < 3:
        cand_names = list(feeds_db.keys())

    c_cost, bounds = [], []
    row_dm, row_me, row_mp, row_ndf, row_rough_dm = [], [], [], [], []
    for fn in cand_names:
        f = feeds_db[fn]
        dm_k = f["dm_pct"] / 100.0
        c_cost.append(f.get("price_byn_t", 0.0) / 1000.0)
        max_b = 25.0 if f["type"] == "roughage" else (6.5 if f["type"] == "concentrate" else 0.35)
        bounds.append((0.0, max_b))
        row_dm.append(dm_k)
        row_me.append(dm_k * f["me_mj"])
        cp_k = dm_k * f["cp_g"]
        rup_k = cp_k * (f["rup_pct_cp"] / 100.0)
        rdp_k = cp_k - rup_k
        row_mp.append(rdp_k * 0.765 * 0.64 + rup_k * f["rup_dig"])
        row_ndf.append(dm_k * (f["ndf_g"] / 1000.0))
        row_rough_dm.append(dm_k if f["type"] == "roughage" else 0.0)

    dmi_t = req["dmi_req"]
    ndf_min_frac = 0.36 if stage_code.startswith("DRY") else 0.28
    # A_ub * x <= b_ub
    A_ub = [
        row_dm,                                                     # СВ <= 1.05 * dmi_t
        [-x for x in row_dm],                                       # СВ >= 0.92 * dmi_t
        [-x for x in row_me],                                       # ОЭ >= 0.98 * me_req
        [-x for x in row_mp],                                       # ОБ >= 0.97 * mp_req
        [ndf_min_frac * row_dm[i] - row_ndf[i] for i in range(len(cand_names))],  # НДК >= ndf_min_frac * СВ
        [0.45 * row_dm[i] - row_rough_dm[i] for i in range(len(cand_names))],     # Грубые >= 45% СВ
    ]
    b_ub = [dmi_t * 1.05, -dmi_t * 0.92, -req["me_req"] * 0.98, -req["mp_req"] * 0.97, 0.0, 0.0]

    res_lp = linprog(c=c_cost, A_ub=A_ub, b_ub=b_ub, bounds=bounds, method="highs")
    if not res_lp.success:
        return None
    opt_r = {k: 0.0 for k in feeds_db}
    for fn, val_x in zip(cand_names, res_lp.x):
        if val_x > 0.01:
            opt_r[fn] = round(float(val_x), 2)
    return opt_r