import re
import json
from datetime import datetime
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DICT_PATH = Path("knowledge_core/clinical_dictionaries.json")
DB_PATH = Path("knowledge_core/kb.sqlite")


CANON_SYNONYMS_CI = {
    "beta_hydroxybutyrate": "bhb", "nonesterified_fatty_acids": "nefa", "non_esterified_fatty_acids": "nefa",
    "calcium": "ca", "magnesium": "mg", "phosphorus_inorganic": "p", "inorganic_phosphorus": "p", "phosphate": "p",
    "sodium": "na", "potassium": "k", "zinc": "zn", "copper": "cu", "selenium": "se", "cobalt": "co",
    "total_protein": "tp", "albumin": "alb", "glucose": "glucose", "immunoglobulins": "igg", "immunoglobulin": "igg",
    "immunoglobulin_g": "igg", "vitamin_a": "retinol", "beta_carotene": "serum_carotene", "carotene": "serum_carotene", "bil_t": "bilirubin", "total_bilirubin": "bilirubin", "vitamin_b12": "vitamin_b12", "cyanocobalamin": "vitamin_b12",
    "alpha_tocopherol": "vitamin_e", "tocopherol": "vitamin_e", "ascorbic_acid": "vitamin_c", "pyridoxine": "vitamin_b6",
}

def normalize_biochem_metric_and_matrix(raw_metric: str) -> tuple[str, str]:
    s = str(raw_metric or "").strip().lower().replace("-", "_").replace(" ", "_")
    if s.startswith("colostrum_") or s.endswith("_colostrum"): return s, "colostrum"
    if s.startswith("milk_") or s.endswith("_milk") or s == "mun": return s, "milk"
    if s.startswith("liver_") or s.endswith("_liver") or s.startswith("hepatic_"): return s, "liver"
    if s.startswith("rumen_") or s.endswith("_rumen") or s.startswith("urine_") or s.endswith("_urine"): return s, "rumen_or_urine"
    base = re.sub(r"^(?:(?:serum|blood|plasma)_)+", "", s)
    base = re.sub(r"(?:_(?:serum|blood|plasma))+$", "", base)
    canon = CANON_SYNONYMS_CI.get(base, base)
    return canon, "serum"

def load_clinical_dictionaries() -> Dict[str, Any]:
    if DICT_PATH.exists():
        return json.loads(DICT_PATH.read_text(encoding="utf-8"))
    return {"version": "1.0.0", "valid_modules": [], "condition_context": {}, "context_adjust": {}, "mandatory_group": {}, "signal_code": {}}

def _as_list(val: Any) -> List[Any]:
    if isinstance(val, list):
        return val
    if isinstance(val, str) and val.strip():
        try:
            res = json.loads(val)
            return res if isinstance(res, list) else []
        except Exception:
            return []
    return []

def validate_hypothesis_payload(
    hyp: Dict[str, Any],
    mode: str = "strict",
    db_path: Path = DB_PATH,
    dicts: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, List[str]]:
    """
    Двухрежимный валидатор гипотезы:
      - mode='strict': для фабрики знаний (ошибка блокирует запись)
      - mode='advisory': для ревью эксперта (возвращает замечания, разрешая черновик draft)
    """
    dicts = dicts or load_clinical_dictionaries()
    errs: List[str] = []

    for req in ("hypothesis_id", "title_json", "species_shard", "age_group", "condition_context", "core_signs_json", "refuting_json", "missing_hints_json", "source_mf_ids_json", "ruleset_version"):
        if not hyp.get(req):
            errs.append(f"Отсутствует обязательное поле: {req}")

    _st = str(hyp.get("status") or "draft").strip()
    _cd_s = str(hyp.get("code") or "").strip()
    if _cd_s and (_cd_s in (dicts.get("signal_code") or {}) or _cd_s.startswith("sig_")):
        errs.append(f"Коллизия пространств имён: signal_code '{_cd_s}' нельзя использовать в поле code гипотезы")
    if _cd_s and not _cd_s.startswith("hyp_"):
        errs.append(f"Код гипотезы должен начинаться с префикса 'hyp_': '{_cd_s}'")
    if _st == "active" and not _cd_s:
        errs.append("Поле code обязательно при переводе гипотезы в статус active")
    cond = str(hyp.get("condition_context") or "")
    if cond and cond not in (dicts.get("condition_context") or {}):
        errs.append(f"Неизвестный condition_context: '{cond}'")

    core = _as_list(hyp.get("core_signs_json"))
    supp = _as_list(hyp.get("supporting_json"))
    refut = _as_list(hyp.get("refuting_json"))
    mhints = _as_list(hyp.get("missing_hints_json"))
    sigs = _as_list(hyp.get("signals_out_json"))
    srcs = _as_list(hyp.get("source_mf_ids_json"))

    if not core:
        errs.append("core_signs_json не может быть пустым")
    if not refut:
        errs.append("refuting_json не может быть пустым (система должна уметь сомневаться)")
    if not mhints:
        errs.append("missing_hints_json должен содержать хотя бы 1 подсказку для дифференциации")
    if not srcs:
        errs.append("source_mf_ids_json не может быть пустым (защита от галлюцинаций)")

    valid_mg = dicts.get("mandatory_group") or {}
    valid_ca = dicts.get("context_adjust") or {}
    valid_mods = set(dicts.get("valid_modules") or [])
    valid_sc = dicts.get("signal_code") or {}
    dict_metrics = {str(m).lower().replace(" ", "_") for g in valid_mg.values() for m in (g.get("metrics") or [])}

    for item in core:
        mg = item.get("mandatory_group")
        if not mg or mg not in valid_mg:
            errs.append(f"Недопустимый mandatory_group в core_signs: '{mg}'")
        ca = item.get("context_adjust")
        if ca and ca not in valid_ca:
            errs.append(f"Недопустимый context_adjust в core_signs: '{ca}'")
        if item.get("direction") not in ("up", "down", "any"):
            errs.append(f"Недопустимое направление direction: '{item.get('direction')}'")

    for s in sigs:
        sc = s.get("signal_code")
        if sc and sc not in valid_sc:
            errs.append(f"Неизвестный signal_code в signals_out_json: '{sc}'")
        tm = s.get("target_module")
        if tm and valid_mods and tm not in valid_mods:
            errs.append(f"Неизвестный target_module в signals_out_json: '{tm}'")

    # Семантическая сверка ссылок с БД kb.sqlite
    if db_path.exists():
        cx = sqlite3.connect(db_path, timeout=10)
        try:
            for mf in srcs:
                if not cx.execute("SELECT 1 FROM cards WHERE mf_id=?", (str(mf),)).fetchone():
                    errs.append(f"Ссылка на несуществующую карточку в cards: '{mf}'")
            for item in core:
                met = str(item.get("metric") or "").strip()
                canon_m, mat = normalize_biochem_metric_and_matrix(met)
                if mat != "serum":
                    errs.append(f"Матрица показателя '{met}' ('{mat}') не относится к биохимии крови ('serum')")
                elif canon_m and canon_m not in dict_metrics:
                    if not cx.execute("SELECT 1 FROM metrics WHERE LOWER(analyte_canon)=LOWER(?)", (canon_m,)).fetchone():
                        errs.append(f"Показатель '{met}' (канон: '{canon_m}') отсутствует в справочнике и в metrics.analyte_canon")
            for sp_item in supp:
                if sp_item.get("role") == "early_transition":
                    t_to = str(sp_item.get("transition_to") or "").strip()
                    h_days = sp_item.get("horizon_days")
                    if not isinstance(h_days, int) or h_days <= 0:
                        errs.append(f"Некорректный horizon_days для перехода: {h_days}")
                    if not t_to or not cx.execute("SELECT 1 FROM hypotheses WHERE hypothesis_id=? AND status='active'", (t_to,)).fetchone():
                        errs.append(f"Цель перехода transition_to='{t_to}' не найдена среди active гипотез")
        finally:
            cx.close()

    is_ok = (len(errs) == 0) if mode == "strict" else True
    return is_ok, errs

def validate_signal_payload(sig: Dict[str, Any], db_path: Path = DB_PATH, dicts: Optional[Dict[str, Any]] = None) -> Tuple[bool, List[str]]:
    dicts = dicts or load_clinical_dictionaries()
    errs: List[str] = []
    sc = str(sig.get("signal_code") or "")
    if sc not in (dicts.get("signal_code") or {}):
        errs.append(f"Неизвестный signal_code: '{sc}'")
    sq = str(sig.get("sampling_quality") or "unknown")
    if sq not in ("random", "unknown", "biased"):
        errs.append(f"Недопустимый sampling_quality: '{sq}'")
    if sq in ("unknown", "biased") and not str(sig.get("confidence_note") or "").strip():
        errs.append("confidence_note обязателен при sampling_quality in ('unknown', 'biased')")
    hid = str(sig.get("hypothesis_id") or "")
    if db_path.exists() and hid:
        cx = sqlite3.connect(db_path, timeout=10)
        if not cx.execute("SELECT 1 FROM hypotheses WHERE hypothesis_id=? AND status='active'", (hid,)).fetchone():
            errs.append(f"Гипотеза '{hid}' не найдена среди active")
        cx.close()
    return (len(errs) == 0), errs



def _register_metric_candidate(cx: sqlite3.Connection, canon_m: str, raw_m: str, matrix: str, mf_ids: list[str]) -> None:
    now_i = datetime.now().isoformat()
    if matrix != "serum":
        mod_map = {"colostrum": "colostrum_krs", "milk": "lactation_milk", "rumen_or_urine": "rations_cattle", "liver": "necropsy_cattle"}
        row = cx.execute("SELECT occurrences, sample_mf_ids_json FROM out_of_scope_metrics WHERE canon_metric=?", (canon_m,)).fetchone()
        if row:
            mfs = sorted(set(json.loads(row[1] or "[]")) | set(mf_ids))[:20]
            cx.execute("UPDATE out_of_scope_metrics SET occurrences=?, sample_mf_ids_json=?, updated_at=? WHERE canon_metric=?", (int(row[0]) + 1, json.dumps(mfs, ensure_ascii=False), now_i, canon_m))
        else:
            cx.execute("INSERT INTO out_of_scope_metrics VALUES (?,?,1,?,?,?)", (canon_m, matrix, json.dumps(sorted(set(mf_ids))[:20], ensure_ascii=False), mod_map.get(matrix, "future_module"), now_i))
        return
    row = cx.execute("SELECT raw_examples_json, occurrences, sample_mf_ids_json FROM pending_metrics WHERE canon_metric=?", (canon_m,)).fetchone()
    if row:
        exs = sorted(set(json.loads(row[0] or "[]")) | {raw_m})[:10]
        mfs = sorted(set(json.loads(row[2] or "[]")) | set(mf_ids))[:20]
        cx.execute("UPDATE pending_metrics SET raw_examples_json=?, occurrences=?, sample_mf_ids_json=?, updated_at=? WHERE canon_metric=?", (json.dumps(exs, ensure_ascii=False), int(row[1]) + 1, json.dumps(mfs, ensure_ascii=False), now_i, canon_m))
    else:
        cx.execute("INSERT INTO pending_metrics VALUES (?,?,1,?,'pending',?,?,?,?)", (canon_m, json.dumps([raw_m], ensure_ascii=False), json.dumps(sorted(set(mf_ids))[:20], ensure_ascii=False), canon_m.upper(), "ммоль/л", "mineral_markers", now_i))

def approve_pending_metrics_and_revalidate(approvals: list[dict], db_path: str = "knowledge_core/kb.sqlite") -> dict:
    dp = Path("knowledge_core/clinical_dictionaries.json")
    d = json.loads(dp.read_text(encoding="utf-8"))
    ma, mg = d.setdefault("metric_aliases", {}), d.setdefault("mandatory_group", {})
    cx = sqlite3.connect(db_path, timeout=15)
    now_i = datetime.now().isoformat()
    for ap in approvals:
        cm = str(ap["canon_metric"]).strip().lower()
        if ap.get("action") in ("reject_out_of_scope", "rare_hormone"):
            is_rare = (ap.get("action") == "rare_hormone")
            mat_tag = "rare_hormone_not_in_routine_panel" if is_rare else "non_blood_clinical"
            mod_tag = "endocrine_special_panel" if is_rare else "out_of_scope"
            cx.execute("UPDATE pending_metrics SET status=?, updated_at=? WHERE canon_metric=?", (mat_tag, now_i, cm))
            cx.execute("INSERT OR REPLACE INTO out_of_scope_metrics VALUES (?,?,1,'[]',?,?)", (cm, mat_tag, mod_tag, now_i))
            for hid_u, cs_u in cx.execute("SELECT hypothesis_id, core_signs_json FROM hypotheses WHERE status='needs_dictionary_update'").fetchall():
                if any(normalize_biochem_metric_and_matrix(x.get("metric"))[0] == cm for x in json.loads(cs_u or "[]")):
                    cx.execute("UPDATE hypotheses SET status='out_of_scope', updated_at=? WHERE hypothesis_id=?", (now_i, hid_u))
            continue
        grp = ap.get("mandatory_group") or "mineral_markers"
        ma[cm] = {"biochem_code": ap.get("biochem_code") or cm.upper(), "unit": ap.get("unit") or "ммоль/л", "matrix": "serum", "reference_source": "expert_pending_queue"}
        if grp in mg and cm not in mg[grp]["metrics"]: mg[grp]["metrics"].append(cm)
        cx.execute("UPDATE pending_metrics SET status='approved', biochem_code=?, unit=?, mandatory_group=?, updated_at=? WHERE canon_metric=?", (ma[cm]["biochem_code"], ma[cm]["unit"], grp, now_i, cm))
    dp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    cx.commit()
    promoted = 0
    for r in cx.execute("SELECT hypothesis_id, code, title_json, species_shard, age_group, condition_context, core_signs_json, supporting_json, refuting_json, missing_hints_json, signals_out_json, source_mf_ids_json FROM hypotheses WHERE status='needs_dictionary_update'").fetchall():
        pay = {"code": r[1], "title_json": json.loads(r[2]), "species_shard": r[3], "age_group": r[4], "condition_context": r[5], "core_signs_json": json.loads(r[6]), "supporting_json": json.loads(r[7]), "refuting_json": json.loads(r[8]), "missing_hints_json": json.loads(r[9]), "signals_out_json": json.loads(r[10]), "source_mf_ids_json": json.loads(r[11])}
        if validate_hypothesis_payload(pay, mode="strict", db_path=Path(db_path), dicts=d)[0]:
            cx.execute("UPDATE hypotheses SET status='draft', dict_version=?, updated_at=? WHERE hypothesis_id=?", (d.get("version"), now_i, r[0])); promoted += 1
    cx.commit(); cx.close()
    return {"approved_metrics": sum(1 for a in approvals if a.get("action") != "reject_out_of_scope"), "promoted_to_draft": promoted}

HYPOTHESIS_MODULES: Dict[str, str] = {
    "biochem_cattle": "🧪 Биохимия крови КРС",
    "repro_cattle": "🐄 Воспроизводство и гинекология КРС",
    "rations_cattle": "🌾 Рационы и кормление КРС",
    "colostrum_krs": "🥛 Молозиво и неонатология телят",
    "lactation_milk": "🍼 Лактация, молоко и маститы",
    "necropsy_cattle": "🔬 Патанатомия и вскрытие",
}

def _auto_repair_hypothesis_dict(h: Dict[str, Any], dicts: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(h)
    valid_ca, valid_sc, valid_mg = dicts.get("context_adjust") or {}, dicts.get("signal_code") or {}, dicts.get("mandatory_group") or {}
    def_mg = next(iter(valid_mg.keys()), "energy_markers")
    det_mod = str(out.get("module_code") or "").strip()
    m_map = {"colostrum": "colostrum_krs", "milk": "lactation_milk", "rumen_or_urine": "rations_cattle", "liver": "necropsy_cattle"}
    rep_core = []
    for item in _as_list(out.get("core_signs_json")):
        if not isinstance(item, dict): continue
        it = dict(item)
        if not det_mod:
            _, mt = normalize_biochem_metric_and_matrix(it.get("metric"))
            if mt in m_map: det_mod = m_map[mt]
        if it.get("mandatory_group") not in valid_mg: it["mandatory_group"] = def_mg
        if str(it.get("direction") or "") not in ("up", "down"): it["direction"] = "up"
        ca = str(it.get("context_adjust") or "").strip()
        if ca and ca not in valid_ca:
            if not it.get("threshold_hint"): it["threshold_hint"] = ca
            lc = ca.lower()
            if out.get("condition_context") in ("", "general", None):
                if any(k in lc for k in ("-7", "-14", "-21", "prepartum", "dry")): out["condition_context"] = "transition_before_calving"
                elif any(k in lc for k in ("dim", "wk 1", "1-14", "postpartum", "early")): out["condition_context"] = "transition_after_calving"
            it["context_adjust"] = None
        rep_core.append(it)
    out["core_signs_json"] = rep_core
    out["module_code"] = det_mod or "biochem_cattle"
    rep_sigs = []
    for s in _as_list(out.get("signals_out_json")):
        if not isinstance(s, dict): continue
        sd = dict(s)
        sc = str(sd.get("signal_code") or "").strip()
        if sc and sc not in valid_sc:
            ls = sc.lower()
            mp = "sig_energy_deficit_group" if any(k in ls for k in ("ketos", "energ", "gluc", "neb", "nefa", "bhb")) else (
                "sig_hepatic_load_group" if any(k in ls for k in ("hepat", "liver", "ast", "bil")) else (
                    "sig_acidosis_risk_group" if any(k in ls for k in ("acid", "rumen", "ph")) else "sig_vitamin_mineral_deficit_group"))
            if mp in valid_sc:
                sd["rationale"] = f"[{sc}] {sd.get('rationale') or ''}".strip(); sd["signal_code"] = mp
        if sd.get("target_module") not in set(dicts.get("valid_modules") or []): sd["target_module"] = "rations_cattle"
        rep_sigs.append(sd)
    out["signals_out_json"] = rep_sigs
    out["supporting_json"] = [x if isinstance(x, dict) else {"metric": str(x), "direction": "abnormal", "weight": 0.2} for x in _as_list(out.get("supporting_json"))]
    out["refuting_json"] = [x if isinstance(x, dict) else {"metric": str(x), "condition": "normal", "penalty": 0.3} for x in _as_list(out.get("refuting_json"))]
    return out

def save_extracted_hypotheses_to_kb(
    hyp_list: List[Dict[str, Any]],
    db_path: Path = DB_PATH,
    ruleset_version: str = "v2.0",
) -> Tuple[int, int]:
    """
    Сохраняет извлечённые фабрикой знаний гипотезы по 3 веткам:
      1) Тот же code что и active -> draft с тем же code + запись в conflicts (hypothesis_update_candidate)
      2) Другой code, но пересечение core_signs с active в том же контексте -> draft + conflicts (hypothesis_alternative_candidate)
      3) Новый code без противоречий -> обычный draft
    Возвращает (added_count, rejected_count).
    """
    import hashlib
    from datetime import datetime
    if not hyp_list or not db_path.exists():
        return 0, 0
    dicts = load_clinical_dictionaries()
    dict_ver = str(dicts.get("version") or "1.0.0")
    rej_dir = Path("backups/_draft_rejects")
    cx = sqlite3.connect(db_path, timeout=15)
    added, rejected = 0, 0
    now_iso = datetime.now().isoformat()
    try:
        for raw_h in hyp_list:
            h = _auto_repair_hypothesis_dict(raw_h, dicts)
            h.setdefault("ruleset_version", ruleset_version)
            h.setdefault("dict_version", dict_ver)
            h.setdefault("status", "draft")
            h.setdefault("updated_at", now_iso)
            if isinstance(h.get("title"), dict) and not h.get("title_json"):
                h["title_json"] = json.dumps(h["title"], ensure_ascii=False)
            elif isinstance(h.get("title_json"), dict):
                h["title_json"] = json.dumps(h["title_json"], ensure_ascii=False)
            code = str(h.get("code") or "").strip().lower()
            mod_c = str(h.get("module_code") or "biochem_cattle").strip()
            if not h.get("hypothesis_id"):
                h["hypothesis_id"] = f"hyp_{code}_{datetime.now().strftime('%y%m%d%H%M%S%f')[:16]}"
            canon_blob = json.dumps({"code": code, "sp": h.get("species_shard"), "ctx": h.get("condition_context"), "core": h.get("core_signs_json"), "ref": h.get("refuting_json")}, sort_keys=True, ensure_ascii=False)
            c_hash = hashlib.sha256(canon_blob.encode("utf-8")).hexdigest()[:24]
            # Идемпотентность: если такой кандидат уже есть в БД, пропускаем
            if cx.execute("SELECT 1 FROM hypotheses WHERE content_hash=? AND status IN ('active', 'draft', 'needs_dictionary_update', 'out_of_scope')", (c_hash,)).fetchone():
                continue
            ok, errs = validate_hypothesis_payload(h, mode="strict", db_path=Path(db_path), dicts=dicts)
            non_ser = mod_c != "biochem_cattle" and all("не относится к биохимии крови" in e or "отсутствует в справочнике" in e for e in errs)
            if not ok and not non_ser:
                mfs_h = [str(m) for m in _as_list(h.get("source_mf_ids_json"))]
                only_mm = all(("отсутствует в справочнике" in e or "не относится к биохимии крови" in e) for e in errs) and len(errs) > 0
                if only_mm and code.startswith("hyp_"):
                    dm_now = {str(x).lower().replace(" ", "_") for g in (dicts.get("mandatory_group") or {}).values() for x in (g.get("metrics") or [])}
                    for item in _as_list(h.get("core_signs_json")):
                        rm = str(item.get("metric") or "").strip(); cm, mt = normalize_biochem_metric_and_matrix(rm)
                        if mt != "serum" or cm not in dm_now: _register_metric_candidate(cx, cm, rm, mt, mfs_h)
                    nst = "needs_dictionary_update"
                    cx.execute("""INSERT INTO hypotheses (hypothesis_id, code, content_hash, title_json, species_shard, age_group, condition_context, core_signs_json, supporting_json, refuting_json, missing_hints_json, signals_out_json, source_mf_ids_json, dict_version, ruleset_version, status, updated_at, module_code) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (h["hypothesis_id"], code, c_hash, str(h["title_json"]), str(h.get("species_shard") or "cattle"), str(h.get("age_group") or "all"), str(h["condition_context"]), json.dumps(_as_list(h.get("core_signs_json")), ensure_ascii=False), json.dumps(_as_list(h.get("supporting_json")), ensure_ascii=False), json.dumps(_as_list(h.get("refuting_json")), ensure_ascii=False), json.dumps(_as_list(h.get("missing_hints_json")), ensure_ascii=False), json.dumps(_as_list(h.get("signals_out_json")), ensure_ascii=False), json.dumps(mfs_h, ensure_ascii=False), dict_ver, ruleset_version, nst, now_iso, mod_c))
                    added += 1; continue
                rejected += 1
                rej_dir.mkdir(parents=True, exist_ok=True)
                (rej_dir / f"rej_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.json").write_text(json.dumps({"errors": errs, "payload": h}, ensure_ascii=False, indent=2), encoding="utf-8")
                cx.execute("INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?,?,?,?)", (now_iso, "hypothesis_draft_rejected", ruleset_version, json.dumps({"code": code, "reasons": errs[:3], "source_mf_ids": _as_list(h.get("source_mf_ids_json"))[:5], "input_hash": c_hash}, ensure_ascii=False)))
                continue

            core_str = json.dumps(_as_list(h.get("core_signs_json")), ensure_ascii=False)
            supp_str = json.dumps(_as_list(h.get("supporting_json")), ensure_ascii=False)
            ref_str = json.dumps(_as_list(h.get("refuting_json")), ensure_ascii=False)
            mh_str = json.dumps(_as_list(h.get("missing_hints_json")), ensure_ascii=False)
            sig_str = json.dumps(_as_list(h.get("signals_out_json")), ensure_ascii=False)
            src_str = json.dumps(_as_list(h.get("source_mf_ids_json")), ensure_ascii=False)

            # Проверка 3 веток относительно active гипотез
            act_same = cx.execute("SELECT hypothesis_id FROM hypotheses WHERE code=? AND status='active'", (code,)).fetchone()
            cx.execute("""
                INSERT INTO hypotheses (hypothesis_id, code, content_hash, title_json, species_shard, age_group, condition_context, core_signs_json, supporting_json, refuting_json, missing_hints_json, signals_out_json, source_mf_ids_json, dict_version, ruleset_version, status, updated_at, module_code)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'draft',?,?)
            """, (h["hypothesis_id"], code, c_hash, str(h["title_json"]), str(h["species_shard"]), str(h["age_group"]), str(h["condition_context"]), core_str, supp_str, ref_str, mh_str, sig_str, src_str, dict_ver, ruleset_version, now_iso, mod_c))

            if act_same:
                # Ветка 1: тот же code -> кандидат на обновление active гипотезы
                cx.execute("INSERT INTO conflicts (mf_id, conflict_with_id, conflict_type, detail, created_at) VALUES (?,?,?,?,?)", (h["hypothesis_id"], act_same[0], "hypothesis_update_candidate", f"Новый кандидат для active гипотезы code={code}", now_iso))
            else:
                # Ветка 2: другой code, проверяем пересечение core_signs в том же виде и контексте
                new_core_pairs = {(str(x.get("metric") or "").lower(), str(x.get("direction") or "")) for x in _as_list(h.get("core_signs_json"))}
                for other_id, other_code, other_core_j in cx.execute("SELECT hypothesis_id, code, core_signs_json FROM hypotheses WHERE status='active' AND species_shard=? AND condition_context=? AND code!=?", (str(h["species_shard"]), str(h["condition_context"]), code)).fetchall():
                    oth_pairs = {(str(x.get("metric") or "").lower(), str(x.get("direction") or "")) for x in _as_list(other_core_j)}
                    if new_core_pairs and (new_core_pairs & oth_pairs):
                        cx.execute("INSERT INTO conflicts (mf_id, conflict_with_id, conflict_type, detail, created_at) VALUES (?,?,?,?,?)", (h["hypothesis_id"], other_id, "hypothesis_alternative_candidate", f"Пересечение core_signs ({code} <-> {other_code}) — кандидат в альтернативы на ревью", now_iso))
            added += 1
        cx.commit()
    finally:
        cx.close()
    return added, rejected

def auto_extract_metrics_from_cards(cards: List[Dict[str, Any]], db_path: Path = DB_PATH) -> int:
    if not cards or not db_path.exists(): return 0
    _rx = re.compile(r"\b(NEFA|BHBA|BHB|Ca|Calcium|Mg|Magnesium|Glucose|GLU|AST|ALT|GGT|Bilirubin|Cholesterol|Triglycerides|Urea|Creatinine|TP|Albumin|Globulin|IgG|P|Phosphorus)\b[^.;\n]{0,35}?(?:([<>]=?|\u2265|\u2264)\s*(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*[\u2013\u2014-]\s*(\d+(?:[.,]\d+)?))\s*(mmol/L|mEq/L|umol/L|\u03bcmol/L|mg/dL|g/L|U/L|IU/L)", re.I)
    _cmap = {"bhba": "bhb", "calcium": "ca", "magnesium": "mg", "glucose": "glu", "phosphorus": "p", "total protein": "tp", "bilirubin": "bilirubin_total", "triglycerides": "triglycerides"}
    cx = sqlite3.connect(str(db_path), timeout=10)
    added = 0
    for c in cards:
        mf = str(c.get("mf_id") or "").strip()
        txt = f"{c.get('fact_summary') or ''} {c.get('exact_quote') or ''}"
        if not mf or not txt.strip(): continue
        for m in _rx.finditer(txt):
            raw_a = m.group(1).lower()
            ac = _cmap.get(raw_a, raw_a)
            op, v_s, v1, v2, un = m.group(2), m.group(3), m.group(4), m.group(5), m.group(6).replace("μ", "u")
            mn, mx = None, None
            if v1 and v2:
                mn, mx = float(v1.replace(",", ".")), float(v2.replace(",", "."))
            elif v_s:
                val = float(v_s.replace(",", "."))
                if op in ("<", "<=", "≤"): mx = val
                else: mn = val
            if mn is None and mx is None: continue
            ex = cx.execute("SELECT 1 FROM metrics WHERE mf_id=? AND analyte_canon=? AND unit=? AND IFNULL(min_val,-1)=IFNULL(?,-1) AND IFNULL(max_val,-1)=IFNULL(?,-1)", (mf, ac, un, mn, mx)).fetchone()
            if not ex:
                cx.execute("INSERT INTO metrics (mf_id, analyte_canon, species, age_group, condition, unit, min_val, max_val, exact_val, source_table, status, source_tier) VALUES (?,?,'cattle','adult','card_auto_extracted',?,?,?,NULL,'card_text','unverified',?)", (mf, ac, un, mn, mx, str(c.get("source_tier") or "tier_2")))
                added += 1
    cx.commit(); cx.close()
    return added
