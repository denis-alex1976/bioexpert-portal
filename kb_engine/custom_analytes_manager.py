
class _ReqResp:
    def __init__(self, r): self._r = r; self.status = r.status_code
    def read(self): return self._r.content
    def __enter__(self): return self
    def __exit__(self, *a): self._r.close()

def _requests_urlopen(req, timeout=55):
    import requests
    hdrs = dict(req.header_items()) if hasattr(req, "header_items") else {}
    hdrs.setdefault("User-Agent", "BioExpertPortal/1.0")
    if getattr(req, "data", None) is not None:
        r = requests.post(req.full_url, data=req.data, headers=hdrs, timeout=timeout)
    else:
        r = requests.get(req.full_url, headers=hdrs, timeout=timeout)
    r.raise_for_status()
    return _ReqResp(r)

import json, os, urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Set

REG_PATH = Path("knowledge_core/custom_analytes_registry.json")
DIS_PATH = Path("knowledge_core/disabled_analytes.json")

def get_disabled_analytes() -> Set[str]:
    if not DIS_PATH.exists(): return set()
    try:
        arr = json.loads(DIS_PATH.read_text(encoding="utf-8"))
        return {str(x).strip().upper() for x in arr if str(x).strip()}
    except Exception: return set()

def set_analyte_enabled(code: str, enabled: bool) -> None:
    c_up = str(code or "").strip().upper()
    if not c_up: return
    dis = get_disabled_analytes()
    if enabled: dis.discard(c_up)
    else: dis.add(c_up)
    DIS_PATH.parent.mkdir(parents=True, exist_ok=True)
    DIS_PATH.write_text(json.dumps(sorted(dis), ensure_ascii=False, indent=2), encoding="utf-8")

def load_custom_analytes(only_active: bool = True) -> Dict[str, Dict[str, Any]]:
    if not REG_PATH.exists(): return {}
    try:
        data = json.loads(REG_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict): return {}
        if not only_active: return data
        dis = get_disabled_analytes()
        return {k: v for k, v in data.items() if isinstance(v, dict) and v.get("status") == "active" and k.upper() not in dis}
    except Exception: return {}

def save_custom_analyte_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    c_up = str(entry.get("code") or "").strip().upper()
    if not c_up: raise ValueError("Empty analyte code")
    fn = str(entry.get("full_name_ru") or c_up).strip()
    reg = load_custom_analytes(only_active=False)
    all_al = sorted({c_up.lower(), fn.lower()} | {str(a).strip().lower() for a in (entry.get("aliases") or []) if str(a).strip()})
    clean = {
        "code": c_up, "full_name_ru": fn, "unit": str(entry.get("unit") or "").strip(),
        "ref_min": entry.get("ref_min"), "ref_max": entry.get("ref_max"),
        "plausible_min": float(entry.get("plausible_min") if entry.get("plausible_min") is not None else 0.0),
        "plausible_max": float(entry.get("plausible_max") if entry.get("plausible_max") is not None else 10000.0),
        "low_meaning_ru": str(entry.get("low_meaning_ru") or "").strip(),
        "high_meaning_ru": str(entry.get("high_meaning_ru") or "").strip(),
        "aliases": all_al, "status": str(entry.get("status") or "pending_review"),
        "updated_at": datetime.now().isoformat(),
    }
    reg[c_up] = clean
    REG_PATH.parent.mkdir(parents=True, exist_ok=True)
    REG_PATH.write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")
    return clean

def draft_new_analyte_with_llm(code: str, full_name_ru: str = "", unit_hint: str = "") -> Dict[str, Any]:
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    c_up = str(code or "").strip().upper()
    base = {"code": c_up, "full_name_ru": full_name_ru or c_up, "unit": unit_hint, "ref_min": None, "ref_max": None, "plausible_min": 0.0, "plausible_max": 10000.0, "low_meaning_ru": "", "high_meaning_ru": "", "aliases": [c_up.lower()], "status": "pending_review"}
    if not api_key: return save_custom_analyte_entry(base)
    sys_p = 'Veterinary clinical biochemist (cattle). Return ONLY JSON with keys: full_name_ru, unit, ref_min (float|null), ref_max (float|null), plausible_min (float), plausible_max (float), low_meaning_ru, high_meaning_ru, aliases (list). Strictly based on Kaneko/Kondrakhin. If threshold is not established, return null, never invent numbers!'
    usr_p = f"Cattle blood analyte: code={c_up}, name={full_name_ru}, unit={unit_hint}"
    req = urllib.request.Request("https://deepseek.com", data=json.dumps({"model": "deepseek-chat", "temperature": 0.0, "response_format": {"type": "json_object"}, "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}]}).encode("utf-8"), headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})
    try:
        with _requests_urlopen(req, timeout=25) as resp:
            pj = json.loads(json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"])
        base.update({k: pj[k] for k in ("full_name_ru", "unit", "ref_min", "ref_max", "plausible_min", "plausible_max", "low_meaning_ru", "high_meaning_ru", "aliases") if k in pj and pj[k] is not None})
    except Exception: pass
    return save_custom_analyte_entry(base)
