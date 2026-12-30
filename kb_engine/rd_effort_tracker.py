import json, subprocess
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List

SNAP_PATH = Path("knowledge_core/rd_valuation_snapshot.json")
_GIT_CACHE: Dict[str, Any] = {}
DEF_RATES = {
    "ru": {"label": "🇷🇺 Российский рынок (РФ / СНГ)", "hour_usd": 28.0, "ip_mult": 1.15, "card_usd": 0.60},
    "eu": {"label": "🇪🇺 Европейский рынок (ЕС)", "hour_usd": 55.0, "ip_mult": 1.25, "card_usd": 1.20},
    "us": {"label": "🇺🇸 Американский рынок (США)", "hour_usd": 85.0, "ip_mult": 1.35, "card_usd": 1.80},
}
DEFAULT_READY = ["mod_zcm", "core_rag", "core_portal"]

def save_ready_modules(ready_keys: List[str]) -> None:
    snap = json.loads(SNAP_PATH.read_text(encoding="utf-8")) if SNAP_PATH.exists() else {}
    snap["ready_modules"] = list(dict.fromkeys(ready_keys))
    SNAP_PATH.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")

def _classify_file_module(fp: str) -> str:
    f = fp.lower()
    if any(k in f for k in ("biochem", "lab_profiles", "lab_libraries", "lab_gateway", "expert_reference")): return "mod_biochem"
    if any(k in f for k in ("zcm", "colostrum")): return "mod_zcm"
    if any(k in f for k in ("pbpk", "jvp-43", "drugs_catalog", "swine_pbpk")): return "mod_pbpk"
    if any(k in f for k in ("ration", "feed", "starter_ingredients")): return "mod_feeding"
    if any(k in f for k in ("amr", "vaccination")): return "mod_amr"
    if any(k in f for k in ("pilot_kb_lab", "worker.py", "kb_engine/", "knowledge_core/")): return "core_rag"
    return "core_portal"
def compute_live_rd_metrics(mod_titles: Dict[str, str], usd_to_byn: float = 3.25) -> Dict[str, Any]:
    _head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, creationflags=0x08000000).strip()
    if _GIT_CACHE.get("head") != _head:
        _GIT_CACHE["head"] = _head
        _GIT_CACHE["raw"] = subprocess.check_output(["git", "log", "--reverse", "--pretty=format:COMMIT|%ct|%s", "--numstat"], text=True, encoding="utf-8", errors="replace", creationflags=0x08000000)
    raw = _GIT_CACHE["raw"]
    commits, cur = [], None
    for ln in raw.splitlines():
        if ln.startswith("COMMIT|"):
            if cur: commits.append(cur)
            p_l = ln.split("|", 2); cur = {"ts": int(p_l[1]), "msg": p_l[2], "files": []}
        elif "\t" in ln and cur is not None:
            pts = ln.split("\t")
            if len(pts) == 3: cur["files"].append((pts[2], (int(pts[0]) if pts[0].isdigit() else 0) + (int(pts[1]) if pts[1].isdigit() else 0)))
    if cur: commits.append(cur)
    all_keys = list(mod_titles.keys()) + ["core_rag", "core_portal"]
    titles_full = dict(mod_titles) | {"core_rag": "Ядро знаний RAG и OCR-конвейер", "core_portal": "Портал, права доступа, документы и экономика"}
    mod_hours: Dict[str, float] = {k: 0.0 for k in all_keys}
    weekly: Dict[str, float] = {}
    prev_ts = None
    for c in commits:
        gap = (c["ts"] - prev_ts) / 3600.0 if prev_ts else 1.5
        hrs = round(min(2.2, max(0.45, gap * 0.85)) if gap <= 4.0 else 1.45, 2); prev_ts = c["ts"]
        wk = datetime.fromtimestamp(c["ts"]).strftime("%Y-W%W")
        weekly[wk] = round(weekly.get(wk, 0.0) + hrs, 2)
        weights: Dict[str, int] = {}
        for fp, chg in c["files"]:
            mk = _classify_file_module(fp); weights[mk] = weights.get(mk, 0) + max(1, chg)
        if not weights: weights["core_portal"] = 1
        tot_w = sum(weights.values())
        for mk, w in weights.items(): mod_hours[mk] = round(mod_hours.get(mk, 0.0) + hrs * (w / tot_w), 2)
    api_usd, kb_cards, kb_metrics = 0.0, 0, 0
    try:
        from kb_engine.kb_storage import get_kb_conn
        cx = get_kb_conn()
        api_usd = float(cx.execute("SELECT COALESCE(SUM(est_usd), 0) FROM ingest_runs").fetchone()[0] or 0.0)
        kb_metrics = int(cx.execute("SELECT COUNT(*) FROM kb_metrics_index").fetchone()[0] or 0)
    except Exception: pass
    for jf in Path("knowledge_core").glob("kb_*.jsonl"):
        for ln in jf.read_text(encoding="utf-8").splitlines():
            if ln.strip() and '"quarantine_review"' not in ln: kb_cards += 1
    snap = json.loads(SNAP_PATH.read_text(encoding="utf-8")) if SNAP_PATH.exists() else {}
    rates = snap.get("rates") or DEF_RATES
    ready_set = set(snap.get("ready_modules") if "ready_modules" in snap else DEFAULT_READY)
    tot_h = round(sum(mod_hours.values()), 1)
    ready_h = round(sum(mod_hours[k] for k in mod_hours if k in ready_set), 1)
    concept_h = round(max(0.0, tot_h - ready_h), 1)
    markets = {}
    for mk, cfg in rates.items():
        kb_asset_usd = round(kb_cards * float(cfg.get("card_usd", 0.6)) + kb_metrics * 0.15, 0)
        fact_usd = round(ready_h * float(cfg["hour_usd"]) + kb_asset_usd + api_usd, 0)
        idea_usd = round(concept_h * float(cfg["hour_usd"]) * 0.5 + ready_h * float(cfg["hour_usd"]) * (float(cfg["ip_mult"]) - 1.0), 0)
        tot_usd = fact_usd + idea_usd
        markets[mk] = {"label": cfg["label"], "hour_usd": cfg["hour_usd"], "ip_mult": cfg["ip_mult"], "fact_usd": fact_usd, "fact_byn": round(fact_usd * usd_to_byn, 0), "idea_usd": idea_usd, "idea_byn": round(idea_usd * usd_to_byn, 0), "tot_usd": tot_usd, "tot_byn": round(tot_usd * usd_to_byn, 0)}
    cum_h, trend_rows = 0.0, []
    wk_list = sorted(weekly.keys())
    for idx_w, wk in enumerate(wk_list, 1):
        cum_h = round(cum_h + weekly[wk], 1)
        kb_s = (idx_w / max(1, len(wk_list))) ** 1.35
        trend_rows.append({"Неделя": wk, "РФ/СНГ ($)": round(cum_h * rates["ru"]["hour_usd"] * rates["ru"]["ip_mult"] + markets["ru"]["fact_usd"] * 0.25 * kb_s), "Европа ЕС ($)": round(cum_h * rates["eu"]["hour_usd"] * rates["eu"]["ip_mult"] + markets["eu"]["fact_usd"] * 0.25 * kb_s), "США ($)": round(cum_h * rates["us"]["hour_usd"] * rates["us"]["ip_mult"] + markets["us"]["fact_usd"] * 0.25 * kb_s)})
    mod_cards = [{"key": k, "title": titles_full.get(k, k), "hours": mod_hours.get(k, 0.0), "is_ready": k in ready_set} for k in all_keys]
    return {"commits": len(commits), "total_hours": tot_h, "ready_hours": ready_h, "concept_hours": concept_h, "kb_cards": kb_cards, "kb_metrics": kb_metrics, "api_usd": round(api_usd, 4), "api_byn": round(api_usd * usd_to_byn, 2), "mod_cards": mod_cards, "markets": markets, "trend": trend_rows, "ai_note": snap.get("ai_note", ""), "updated_at": snap.get("updated_at", "")}

def refresh_rd_valuation_with_deepseek(api_key: str, metrics: Dict[str, Any]) -> Dict[str, Any]:
    from pilot_kb_lab import _call_deepseek_single_batch
    sys_p = "Ты — независимый эксперт по оценке AgTech/VetTech/BioTech IT-проектов. СТРОГО ЗАПРЕЩЕНО преувеличивать и придумывать цифры: опирайся на реальные аналоги (Herdwatch, DairyComp 305, IDEXX VetConnect PLUS, AMTS.Cattle, Certara Simcyp), учитывая долю реально завершённых модулей (is_ready=true) против пилотных (is_ready=false) и масштаб верифицированной базы знаний. В ai_note обязательно укажи рыночные аналоги и степень завершённости. Оцени фактическую стоимость работающих модулей + базы знаний и стоимость идеи/архитектуры платформы Биоэксперт на рынках РФ, ЕС и США. Верни ТОЛЬКО JSON: {\"rates\": {\"ru\": {\"label\": \"🇷🇺 Российский рынок (РФ / СНГ)\", \"hour_usd\": 50, \"ip_mult\": 1.7, \"card_usd\": 2.0}, \"eu\": {\"label\": \"🇪🇺 Европейский рынок (ЕС)\", \"hour_usd\": 105, \"ip_mult\": 2.2, \"card_usd\": 3.8}, \"us\": {\"label\": \"🇺🇸 Американский рынок (США)\", \"hour_usd\": 160, \"ip_mult\": 2.7, \"card_usd\": 5.5}}, \"ai_note\": \"Краткое экспертное обоснование (2-3 предложения)\"}."
    res, _ = _call_deepseek_single_batch(json.dumps({"ready_hours": metrics["ready_hours"], "concept_hours": metrics["concept_hours"], "kb_cards": metrics["kb_cards"], "kb_metrics": metrics["kb_metrics"], "modules": metrics["mod_cards"]}, ensure_ascii=False), api_key, "deepseek-chat", sys_p)
    if isinstance(res, dict) and "rates" in res:
        snap = json.loads(SNAP_PATH.read_text(encoding="utf-8")) if SNAP_PATH.exists() else {}
        snap["rates"] = res["rates"]; snap["ai_note"] = res.get("ai_note", ""); snap["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        SNAP_PATH.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    return res
