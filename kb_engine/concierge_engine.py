import json, re, sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional
from kb_engine.kb_storage import get_kb_conn

SEED_BRIDGES = [
    ("BR-CALF-COL", r"молозив|выпойк|новорожден|новорождён|понос|диаре|colostrum|calf|scour", "mod_colostrum_feeding", ["mod_colostrum_bank", "mod_zcm"],
     "Модуль «Выпойка новорождённых телят» (в связке с Банком молозива и ЗЦМ)",
     "«Newborn Calf Feeding» module (bridged with Colostrum Bank & Milk Replacer)",
     "Рассчитает индивидуальный график выпойки, потребление IgG и переход на ЗЦМ/стартер с контролем привесов.",
     "Calculates individual colostrum/milk feeding schedules, IgG intake, and weaning transition to milk replacer."),
    ("BR-ZCM-BUD", r"зцм|заменител|кормов|бюджет|расход корм|заготовк|milk replacer|feed budget|forage", "mod_feed_budget", ["mod_zcm", "mod_ration_builder"],
     "Модуль «Кормовой бюджет и экономика стада» (в связке с ЗЦМ и Рационами)",
     "«Herd Feed Budget & Economics» module (bridged with Calf Nutrition & Rations)",
     "Спрогнозирует потребность в кормах и ЗЦМ на всё поголовье с учётом графика отёлов и стоимости рационов.",
     "Forecasts herd-wide feed and milk replacer demand based on calving dynamics and ration costs."),
    ("BR-AMR-MRL", r"антибиотик|мастит|резистент|чувствительн|каренц|ожидан|молоко|мясо|antibiotic|mastitis|withdrawal|mrl", "mod_amr", ["mod_pbpk", "mod_inst_registry"],
     "Модуль «Подбор антибиотиков (EUCAST)» + «PBPK и сроки ожидания (MRL)»",
     "«Antibiotics Selector (EUCAST)» + «PBPK & Withdrawal Periods (MRL)»",
     "Подберёт действующее вещество по чувствительности патогена и автоматически рассчитает безопасные сроки ожидания по молоку и мясу.",
     "Selects active substances by pathogen susceptibility and calculates safe milk/meat withdrawal periods."),
    ("BR-VAC-INST", r"вакцин|иммунизац|схем|титр|вспышк|серовариант|штамм|vaccin|immuniz|strain|outbreak", "mod_vac_audit", ["mod_inst_registry"],
     "Модуль «Аудит и оптимизация схем вакцинаций» + «Реестр официальных инструкций»",
     "«Vaccination Scheme Audit» + «Official Instructions Registry»",
     "Проверит совместимость вакцин, возраст ввода с учётом колострального иммунитета и сверит дозы по 629 официальным инструкциям.",
     "Audits vaccine compatibility, optimal administration windows (MDA), and dosages across 629 official instructions."),
    ("BR-BIO-RAT", r"биохим|кров|кетоз|ацидоз|печен|гепатоз|рацион|протеин|энерг|удой|biochem|ketosis|acidosis|ration", "mod_biochem", ["mod_ration_builder", "mod_feed_budget"],
     "Модуль «Биохимия крови и диагностика кормления» + «Аудит рационов КРС»",
     "«Blood Biochemistry & Nutritional Diagnostics» + «Cattle Rations Audit»",
     "Сопоставит лабораторные показатели крови с дисбалансом энергии/протеина в рационе и предложит точную коррекцию.",
     "Correlates blood lab markers with dietary energy/protein imbalances and suggests targeted ration adjustments."),
]

def ensure_concierge_schema(cx: Optional[sqlite3.Connection] = None) -> sqlite3.Connection:
    cx = cx or get_kb_conn()
    cx.executescript(
        "CREATE TABLE IF NOT EXISTS problem_module_map (rule_id TEXT PRIMARY KEY, pattern_rx TEXT, target_mod TEXT, bridge_mods_json TEXT, title_ru TEXT, title_en TEXT, pitch_ru TEXT, pitch_en TEXT);"
        "CREATE TABLE IF NOT EXISTS concierge_funnel_events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, user_login TEXT, rule_id TEXT, target_mod TEXT, event_type TEXT, lang TEXT, query_preview TEXT);"
    )
    for row in SEED_BRIDGES:
        cx.execute("INSERT OR IGNORE INTO problem_module_map VALUES (?,?,?,?,?,?,?,?)", (row[0], row[1], row[2], json.dumps(row[3]), row[4], row[5], row[6], row[7]))
    cx.commit()
    return cx

def match_concierge_bridge(query_text: str, user_access_fn, lang: str = "ru") -> Optional[Dict[str, Any]]:
    q = (query_text or "").lower()
    if not q.strip():
        return None
    cx = ensure_concierge_schema()
    for r in cx.execute("SELECT rule_id, pattern_rx, target_mod, bridge_mods_json, title_ru, title_en, pitch_ru, pitch_en FROM problem_module_map").fetchall():
        if re.search(r[1], q, flags=re.I):
            tmod = r[2]
            has_mod = bool(user_access_fn(tmod))
            return {
                "rule_id": r[0],
                "target_mod": tmod,
                "bridge_mods": json.loads(r[3] or "[]"),
                "has_access": has_mod,
                "title": r[5] if lang == "en" else r[4],
                "pitch": r[7] if lang == "en" else r[6],
            }
    return None

def log_concierge_event(user_login: str, rule_id: str, target_mod: str, event_type: str, lang: str = "ru", query_preview: str = "") -> None:
    try:
        cx = ensure_concierge_schema()
        cx.execute("INSERT INTO concierge_funnel_events (ts, user_login, rule_id, target_mod, event_type, lang, query_preview) VALUES (?,?,?,?,?,?,?)", (datetime.now().isoformat(), user_login, rule_id, target_mod, event_type, lang, (query_preview or "")[:140]))
        cx.commit()
    except Exception:
        pass
