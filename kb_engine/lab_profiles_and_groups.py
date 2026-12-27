import json, sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

DB_PATH = Path("knowledge_core/kb.sqlite")
CALC_ONLY_CODES = {"CA_ION", "AST_ALT_RATIO", "CA_P_RATIO", "AG_RATIO", "GLOB", "ATHERO_INDEX", "UREA_CREA_RATIO", "BIL_I"}
ANALYTE_CATALOG = [('AST', 'GOT', 'Аспартатаминотрасфераза (АСТ)', 'Аспартатаминотрасфераза (АСТ)'), ('ALT', 'GPT', 'Аланинаминотрансфераза (АЛТ)', 'Аланинаминотрансфераза (АЛТ)'), ('GGT', 'GGT', 'Гамма-глутамилтранспептидаза (ГГТ)', 'Гамма-глутамилтранспептидаза (ГГТ)'), ('BIL_T', 'BIL', 'Билирубин общий', 'Билирубин общий'), ('BIL_D', 'BILD', 'Билирубин прямой', 'Билирубин прямой'), ('AMYL', 'AMYL', 'Альфа-амилаза', 'Альфа-амилаза'), ('LIPA', 'LIPA', 'Липаза', 'Липаза'), ('CHOL', 'CHOL', 'Холестерин', 'Холестерин'), ('TRIG', 'TRI', 'Триглицериды', 'Триглицериды'), ('CREA', 'KREA', 'Креатинин', 'Креатинин'), ('UREA', 'HST', 'Мочевина', 'Мочевина'), ('NA', 'NA', 'Натрий', 'Натрий'), ('K', 'K', 'Калий', 'Калий'), ('CA', 'CA', 'Кальций', 'Кальций'), ('CA_ION', 'CAI', 'Кальций ионизированный', 'Кальций ионизированный'), ('MG', 'MG', 'Магний', 'Магний'), ('CL', 'CL', 'Хлор', 'Хлор'), ('P', 'PO4', 'Фосфор неорганический', 'Фосфор неорганический'), ('FE', 'FE', 'Железо', 'Железо'), ('GLU', 'GLU', 'Глюкоза', 'Глюкоза'), ('TP', 'GE', 'Общий белок', 'Общий белок'), ('ALB', 'ALB', 'Альбумины', 'Альбумины'), ('CU', 'CUVB', 'Медь', 'Медь'), ('ZN', 'ZNVB', 'Цинк', 'Цинк'), ('ALK_RES', 'ABVS', 'Резервная щелочность', 'Резервная щелочность'), ('HDL', 'HDL', 'Холестерин липопротеинов высокой плотности', 'Холестерин липопротеинов высокой плотности'), ('LDL', 'LDL', 'Холестерин липопротеинов низкой плотности', 'Холестерин липопротеинов низкой плотности'), ('LDH', 'LDHT', 'Лактатдегидрогеназа (ЛДГ)', 'Лактатдегидрогеназа (ЛДГ)'), ('ALP', 'AP', 'Щелочная фосфотаза (ЩФ)', 'Щелочная фосфотаза (ЩФ)'), ('NEFA', 'NEFS', 'Неэтерифицированные жирные кислоты', 'Неэтерифицированные жирные кислоты'), ('CRP', 'CRP', 'С-реактивный белок высокочувствительный', 'С-реактивный белок высокочувствительный'), ('CK', 'CK', 'Креатинкиназа', 'Креатинкиназа'), ('CKMB', 'CKMB', 'Креатинкиназа-МВ', 'Креатинкиназа-МВ'), ('URIC_ACID', 'UA', 'Мочевая кислота', 'Мочевая кислота'), ('PAM', 'PAM', 'Панкреатическая амилаза', 'Панкреатическая амилаза'), ('CORTISOL', 'CORT', 'Кортизол', 'Кортизол'), ('PROGESTERONE', 'PROG', 'Прогестерон', 'Прогестерон'), ('PTH', 'PTHI', 'Паратгормон', 'Паратгормон'), ('T4', 'T4', 'Т4 (Тироксин общий)', 'Т4 (Тироксин общий)'), ('ESTRADIOL', 'E3G', 'Эстроген (эстрадиол)', 'Эстроген (эстрадиол)'), ('VIT_D', 'VITD', 'Витамин D общий', 'Витамин D общий'), ('VIT_B12', 'VITB12', 'Витамин В12', 'Витамин В12')]

def _conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(str(DB_PATH))
    cx.execute("CREATE TABLE IF NOT EXISTS lab_analyte_profiles (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, owner_user TEXT, org_name TEXT, profile_name TEXT, target_group TEXT, codes_json TEXT)")
    cols = [r[1] for r in cx.execute("PRAGMA table_info(lab_analyte_profiles)").fetchall()]
    if "target_group" not in cols: cx.execute("ALTER TABLE lab_analyte_profiles ADD COLUMN target_group TEXT DEFAULT ''")
    cx.execute("CREATE TABLE IF NOT EXISTS lab_custom_groups (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, owner_user TEXT, org_name TEXT, client_label TEXT, group_name TEXT, base_group TEXT, refs_json TEXT)")
    return cx

def get_full_analyte_catalog():
    out = [{"canon": c, "short": s, "full": f, "domain": d} for c, s, f, d in ANALYTE_CATALOG if c not in CALC_ONLY_CODES]
    seen = {x["canon"] for x in out}
    try:
        cx = _conn()
        if cx.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='custom_analytes_registry'").fetchone():
            for r in cx.execute("SELECT canon_code, short_name, full_name, metabolic_domain FROM custom_analytes_registry WHERE status='approved'").fetchall():
                if r[0] and r[0] not in seen and r[0] not in CALC_ONLY_CODES:
                    out.append({"canon": r[0], "short": r[1] or r[0], "full": r[2] or r[0], "domain": r[3] or r[2] or r[0]}); seen.add(r[0])
        cx.close()
    except Exception: pass
    return out

def explain_profile_metabolic_coverage(selected_codes, group_name=""):
    in_cat = {x["canon"]: x for x in get_full_analyte_catalog()}
    c_cat = {x["canon"]: x for x in get_calc_analyte_catalog()}
    all_m = {**in_cat, **c_cat}
    uniq = list(dict.fromkeys([c for c in (selected_codes or list()) if c in all_m]))
    if not uniq: return "<i>Выберите показатели выше — здесь отобразятся охваченные стороны обмена и их значимость для выбранной технологической группы.</i>"
    n_in = sum(1 for c in uniq if c in in_cat); n_calc = sum(1 for c in uniq if c in c_cat)
    out = [f"<i><b>Всего в составе: {len(uniq)} {_plural_pok(len(uniq))} (входных: {n_in}, расчётных: {n_calc}):</b> " + ", ".join(all_m[c]["short"] for c in uniq) + "</i>"]
    if group_name and not group_name.startswith("—"):
        out.append(f"<i><b>Значимость для группы «{group_name}»:</b> контроль белково-энергетического, минерального и органного гомеостаза, раннее выявление субклинических нарушений и оценка сбалансированности рациона для данной фазы.</i>")
    else:
        out.append("<i><b>Режим профиля:</b> универсальный (без привязки к конкретной технологической группе).</i>")
    return "<br/>".join(out)

def save_lab_profile(owner_user, org_name, profile_name, codes, target_group=""):
    cx = _conn(); cx.execute("DELETE FROM lab_analyte_profiles WHERE owner_user=? AND profile_name=?", (owner_user or "guest", profile_name.strip()))
    cx.execute("INSERT INTO lab_analyte_profiles (created_at, owner_user, org_name, profile_name, target_group, codes_json) VALUES (?,?,?,?,?,?)", (datetime.now().strftime("%d.%m.%Y %H:%M"), owner_user or "guest", org_name or "", profile_name.strip(), target_group or "", json.dumps(codes, ensure_ascii=False))); cx.commit(); cx.close()

def list_lab_profiles(owner_user, org_name=""):
    cx = _conn(); rows = cx.execute("SELECT id, created_at, owner_user, org_name, profile_name, target_group, codes_json FROM lab_analyte_profiles WHERE owner_user=? OR (org_name<>'' AND org_name=?) ORDER BY id DESC", (owner_user or "guest", org_name or "")).fetchall(); cx.close()
    return [{"id": r[0], "created_at": r[1], "owner_user": r[2], "org_name": r[3], "profile_name": r[4], "target_group": r[5] or "", "codes": json.loads(r[6] or "[]")} for r in rows]

def save_custom_tech_group(owner_user, org_name, client_label, group_name, base_group, refs_dict):
    cx = _conn(); cx.execute("DELETE FROM lab_custom_groups WHERE owner_user=? AND group_name=?", (owner_user or "guest", group_name.strip()))
    cx.execute("INSERT INTO lab_custom_groups (created_at, owner_user, org_name, client_label, group_name, base_group, refs_json) VALUES (?,?,?,?,?,?,?)", (datetime.now().strftime("%d.%m.%Y"), owner_user or "guest", org_name or "", client_label or owner_user or "Пользователь", group_name.strip(), base_group, json.dumps(refs_dict, ensure_ascii=False))); cx.commit(); cx.close()

def list_custom_tech_groups(owner_user, org_name=""):
    cx = _conn(); rows = cx.execute("SELECT id, created_at, owner_user, org_name, client_label, group_name, base_group, refs_json FROM lab_custom_groups WHERE owner_user=? OR (org_name<>'' AND org_name=?) ORDER BY id DESC", (owner_user or "guest", org_name or "")).fetchall(); cx.close()
    return [{"id": r[0], "created_at": r[1], "owner_user": r[2], "org_name": r[3], "client_label": r[4], "group_name": r[5], "base_group": r[6], "refs": json.loads(r[7] or "{}")} for r in rows]

CODE_ALIASES = {"GOT": "AST", "GPT": "ALT", "BIL": "BIL_T", "BILD": "BIL_D", "TRI": "TRIG", "KREA": "CREA", "HST": "UREA", "CAI": "CA_ION", "PO4": "P", "GE": "TP"}

def resolve_recommended_ref(canon_code: str, base_group: str, group_refs_map: dict):
    c_up = str(canon_code or "").upper(); c_alt = CODE_ALIASES.get(c_up, c_up)
    b_refs = group_refs_map.get(base_group, {})
    for k in (c_up, c_alt):
        rv = b_refs.get(k)
        if isinstance(rv, (list, tuple)) and len(rv) >= 2 and (rv[0] is not None or rv[1] is not None):
            src = rv[3] if len(rv) > 3 and rv[3] else "Научное ядро Биоэксперт (Kaneko / Merck Vet Manual)"
            return (float(rv[0]) if rv[0] is not None else None, float(rv[1]) if rv[1] is not None else None, src)
    try:
        cfg_p = Path("bio-expert_core/config.json")
        if cfg_p.exists():
            rr = json.loads(cfg_p.read_text(encoding="utf-8")).get("reference_ranges") or {}
            for k in (c_up, c_alt, c_up.lower(), c_alt.lower()):
                v = rr.get(k)
                if isinstance(v, dict) and ("min" in v or "max" in v):
                    src = v.get("source") or "Справочник биохимии КРС (Kaneko et al., 2008)"
                    return (float(v["min"]) if v.get("min") is not None else None, float(v["max"]) if v.get("max") is not None else None, src)
    except Exception: pass
    try:
        tpl_p = Path("knowledge_core/protocol_templates/cattle_biochemistry_protocol_v1.json")
        if tpl_p.exists():
            t_obj = json.loads(tpl_p.read_text(encoding="utf-8"))
            for sec in ("standard_analytes", "additional_analytes"):
                for it in t_obj.get(sec, []):
                    if str(it.get("canon", "")).upper() in (c_up, c_alt) and (it.get("ref_min") is not None or it.get("ref_max") is not None):
                        return (float(it["ref_min"]) if it.get("ref_min") is not None else None, float(it["ref_max"]) if it.get("ref_max") is not None else None, it.get("ref_source") or "Эталонный справочник лаборатории КРС")
    except Exception: pass
    try:
        cx = _conn()
        if cx.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='custom_analytes_registry'").fetchone():
            r = cx.execute("SELECT ref_min, ref_max, ref_source FROM custom_analytes_registry WHERE UPPER(canon_code) IN (?,?) AND status='approved'", (c_up, c_alt)).fetchone()
            if r and (r[0] is not None or r[1] is not None):
                cx.close(); return (float(r[0]) if r[0] is not None else None, float(r[1]) if r[1] is not None else None, r[2] or "Реестр Суперадмина Биоэксперт")
        cx.close()
    except Exception: pass
    return (None, None, "Требует уточнения для данной группы")
PROTOCOL_INDICATIVE_DISCLAIMER = "Внимание: применены общие ориентировочные референсные интервалы для КРС. Для точной клинической интерпретации рекомендуется использовать референсные интервалы конкретной лаборатории-исполнителя или технологической группы."

CATTLE_GENERAL_INDICATIVE_REFS = {
    "AST": (45.0, 110.0, "U/L"), "ALT": (11.0, 40.0, "U/L"), "GGT": (6.0, 32.0, "U/L"), "BIL_T": (0.1, 8.6, "umol/L"), "BIL_D": (0.0, 3.4, "umol/L"),
    "AMYL": (40.0, 160.0, "U/L"), "LIPA": (10.0, 65.0, "U/L"), "CHOL": (2.0, 5.2, "mmol/L"), "TRIG": (0.1, 0.5, "mmol/L"), "CREA": (60.0, 150.0, "umol/L"),
    "UREA": (2.5, 6.8, "mmol/L"), "NA": (132.0, 152.0, "mmol/L"), "K": (3.9, 5.8, "mmol/L"), "CA": (2.10, 2.75, "mmol/L"), "CA_ION": (1.05, 1.35, "mmol/L"),
    "MG": (0.75, 1.20, "mmol/L"), "CL": (95.0, 110.0, "mmol/L"), "P": (1.40, 2.30, "mmol/L"), "FE": (15.0, 32.0, "umol/L"), "GLU": (2.3, 4.1, "mmol/L"),
    "TP": (62.0, 82.0, "g/L"), "ALB": (28.0, 39.0, "g/L"), "CU": (9.0, 20.0, "umol/L"), "ZN": (12.0, 24.0, "umol/L"), "ALK_RES": (46.0, 62.0, "vol% CO2"),
    "HDL": (1.2, 3.5, "mmol/L"), "LDL": (0.4, 1.8, "mmol/L"), "LDH": (690.0, 1450.0, "U/L"), "ALP": (35.0, 180.0, "U/L"), "NEFA": (0.05, 0.40, "mmol/L"),
    "CRP": (0.5, 15.0, "mg/L"), "CK": (40.0, 250.0, "U/L"), "CKMB": (5.0, 45.0, "U/L"), "URIC_ACID": (20.0, 85.0, "umol/L"), "PAM": (15.0, 80.0, "U/L"),
    "CORTISOL": (10.0, 65.0, "nmol/L"), "PROGESTERONE": (0.5, 25.0, "nmol/L"), "PTH": (15.0, 65.0, "pg/mL"), "T4": (45.0, 95.0, "nmol/L"),
    "ESTRADIOL": (10.0, 90.0, "pmol/L"), "VIT_D": (30.0, 100.0, "ng/mL"), "VIT_B12": (200.0, 900.0, "pg/mL"),
}

def get_cattle_general_indicative_refs() -> Dict[str, Dict[str, Any]]:
    return {k: {"min": v[0], "max": v[1], "unit": v[2], "source_label": "Общие ориентировочные референсы КРС"} for k, v in CATTLE_GENERAL_INDICATIVE_REFS.items()}

def get_protocol_header_logo(user_rec: Dict[str, Any]):
    sb = str((user_rec or {}).get("sidebar_logo") or "")
    if not sb or "ЛогоДП" in sb or not Path(sb).exists(): return None
    return sb


CALC_CATALOG = [
    {"canon": "CA_ION", "short": "CAI", "full": "Кальций ионизированный (расчётный/гибридный)", "requires": ["CA", "ALB"]},
    {"canon": "AG_RATIO", "short": "ALBGQ", "full": "Альбумин-глобулиновый коэффициент (A/G)", "requires": ["TP", "ALB"]},
    {"canon": "AST_ALT_RATIO", "short": "KORI", "full": "Коэффициент де Ритиса (АСТ/АЛТ)", "requires": ["AST", "ALT"]},
    {"canon": "UREA_CREA_RATIO", "short": "UREA/CREA", "full": "Соотношение мочевина / креатинин", "requires": ["UREA", "CREA"]},
    {"canon": "CA_P_RATIO", "short": "CAPO4P", "full": "Кальций-фосфорное соотношение (Ca/P)", "requires": ["CA", "P"]},
    {"canon": "ATHERO_INDEX", "short": "LHQ", "full": "Индекс атерогенности ((ОХС - ЛПВП) / ЛПВП)", "requires": ["CHOL", "HDL"]},
    {"canon": "BIL_I", "short": "BILI", "full": "Билирубин непрямой (общий - прямой)", "requires": ["BIL_T", "BIL_D"]},
    {"canon": "GLOB", "short": "GLO", "full": "Глобулины (общий белок - альбумины)", "requires": ["TP", "ALB"]},
]

def get_calc_analyte_catalog():
    return list(CALC_CATALOG)

def check_profile_overlaps_and_calc_hints(picked_profs: List[Dict[str, Any]], extra_codes: List[str], calc_codes: List[str]):
    cat_map = {x["canon"]: x["short"] for x in get_full_analyte_catalog()}
    calc_map = {x["canon"]: x for x in CALC_CATALOG}
    code_sources = {}
    for pr in picked_profs:
        pname = pr.get("profile_name") or "Профиль"
        for c in (pr.get("codes") or []):
            code_sources.setdefault(c, []).append(pname)
    overlaps = {c: plist for c, plist in code_sources.items() if len(plist) > 1}
    overlap_msg = ""
    if overlaps:
        parts = [f"{cat_map.get(c, c)} ({' + '.join(pl)})" for c, pl in overlaps.items()]
        overlap_msg = f"Пересечение профилей по показателям ({len(overlaps)} шт.): {', '.join(parts)}. Дубли заблокированы и не попадут в протокол повторно; рекомендуем оставить один базовый профиль и добрать недостающие тесты одиночными показателями."
    combined_input = set(code_sources.keys()) | set(extra_codes or [])
    calc_hints = []
    for cc in (calc_codes or []):
        meta_c = calc_map.get(cc)
        if meta_c:
            miss = [cat_map.get(r, r) for r in meta_c["requires"] if r not in combined_input]
            if miss:
                calc_hints.append(f"Для расчёта {meta_c['short']} ({meta_c['full']}) добавьте входные показатели: {', '.join(miss)}.")
    return {"has_overlap": bool(overlaps), "overlaps": overlaps, "overlap_msg": overlap_msg, "combined_codes": list(dict.fromkeys(list(code_sources.keys()) + list(extra_codes or []))), "calc_hints": calc_hints}

def get_general_indicative_ref_row(canon_code: str):
    c_up = str(canon_code or "").upper()
    g_map = get_cattle_general_indicative_refs()
    if c_up in g_map:
        return (g_map[c_up]["min"], g_map[c_up]["max"], "Общие ориентировочные референсы КРС")
    return (None, None, "Не задан (введите свой диапазон)")


def _plural_pok(n: int) -> str:
    m10, m100 = abs(int(n)) % 10, abs(int(n)) % 100
    if 11 <= m100 <= 14: return "показателей"
    if m10 == 1: return "показатель"
    if 2 <= m10 <= 4: return "показателя"
    return "показателей"

def clean_profile_base_name(raw_name: str) -> str:
    import re
    return re.sub(r"\s*\(\s*\d+\s*показател[а-я]*\s*\)\s*$", "", str(raw_name or "").strip(), flags=re.I).strip()

def format_profile_label(profile_name: str, codes: List[str]) -> str:
    base = clean_profile_base_name(profile_name)
    cnt = len(list(dict.fromkeys(codes or list())))
    return f"{base} ({cnt} {_plural_pok(cnt)})"

def find_similar_profiles(owner_user: str, org_name: str, codes: List[str]) -> Dict[str, Any]:
    s_new = set(codes or list())
    short_m = {x["canon"]: x["short"] for x in (get_full_analyte_catalog() + get_calc_analyte_catalog())}
    exact, similar = None, list()
    for pr in list_lab_profiles(owner_user, org_name):
        s_old = set(pr.get("codes") or list())
        if not s_old or not s_new: continue
        if s_new == s_old:
            exact = pr
            break
        inter = s_new & s_old
        union = s_new | s_old
        pct = round(len(inter) * 100.0 / len(union)) if union else 0
        if pct >= 60:
            same_lbl = [short_m.get(c, c) for c in sorted(inter)]
            diff_lbl = [short_m.get(c, c) for c in sorted(s_new ^ s_old)]
            similar.append({"profile": pr, "pct": pct, "same": same_lbl, "diff": diff_lbl})
    similar.sort(key=lambda x: x["pct"], reverse=True)
    return {"exact": exact, "similar": similar}

def delete_lab_profile(profile_id: int) -> None:
    cx = _conn()
    cx.execute("DELETE FROM lab_analyte_profiles WHERE id=?", (int(profile_id),))
    cx.commit(); cx.close()

def delete_custom_tech_group(group_id: int) -> None:
    cx = _conn()
    cx.execute("DELETE FROM lab_custom_groups WHERE id=?", (int(group_id),))
    cx.commit(); cx.close()
