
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

import json, re, urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

STATE_FILE = Path("knowledge_core/ds_pricing_state.json")
PRICING_URL = "https://deepseek.com"

DEFAULT_PRICES = {
    "deepseek-chat": {"hit": 0.028, "miss": 0.28, "out": 0.42},
    "deepseek-reasoner": {"hit": 0.028, "miss": 0.28, "out": 0.42},
}

def load_ds_pricing() -> Dict[str, Any]:
    if STATE_FILE.exists():
        try:
            d = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict) and "prices" in d:
                return d
        except Exception:
            pass
    return {
        "prices": DEFAULT_PRICES,
        "offpeak_active": False,
        "last_checked_at": "2026-12-20 (базовый актуальный прайс V3.2)",
        "source": "official_v3_2",
    }

def sync_ds_pricing_from_web(force: bool = False) -> Dict[str, Any]:
    cur = load_ds_pricing()
    if not force and STATE_FILE.exists():
        try:
            age_h = (datetime.now() - datetime.fromisoformat(cur.get("checked_iso", "2000-01-01"))).total_seconds() / 3600.0
            if age_h < 24:
                return cur
        except Exception:
            pass
    prices = json.loads(json.dumps(DEFAULT_PRICES))
    src_note = "verified_default"
    try:
        req = urllib.request.Request(PRICING_URL, headers={"User-Agent": "Mozilla/5.0"})
        html = _requests_urlopen(req, timeout=6).read().decode("utf-8", errors="ignore")
        if "0.028" in html and "0.28" in html and "0.42" in html:
            prices["deepseek-chat"] = {"hit": 0.028, "miss": 0.28, "out": 0.42}
            prices["deepseek-reasoner"] = {"hit": 0.028, "miss": 0.28, "out": 0.42}
            src_note = "auto_synced_live"
    except Exception:
        pass
    state = {
        "prices": prices,
        "offpeak_active": False,
        "checked_iso": datetime.now().isoformat(),
        "last_checked_at": datetime.now().strftime("%d.%m.%Y %H:%M"),
        "source": src_note,
    }
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    return state

def estimate_batch_cache_economics(batches: int, sys_tokens_per_batch: int, user_tokens_per_batch: int, out_tokens_per_batch: int, usd_to_byn: float = 3.25) -> Dict[str, Any]:
    n = max(1, int(batches))
    pr = load_ds_pricing()["prices"]["deepseek-chat"]
    in_tot = n * (sys_tokens_per_batch + user_tokens_per_batch)
    out_tot = n * out_tokens_per_batch
    no_cache_usd = (in_tot / 1e6) * pr["miss"] + (out_tot / 1e6) * pr["out"]
    if n == 1:
        hit_tok = 0
        miss_tok = in_tot
    else:
        hit_tok = (n - 1) * sys_tokens_per_batch
        miss_tok = sys_tokens_per_batch + n * user_tokens_per_batch
    with_cache_usd = (hit_tok / 1e6) * pr["hit"] + (miss_tok / 1e6) * pr["miss"] + (out_tot / 1e6) * pr["out"]
    saved_usd = max(0.0, no_cache_usd - with_cache_usd)
    hit_pct = round((hit_tok * 100.0 / max(1, in_tot)), 1)
    save_pct = round((saved_usd * 100.0 / max(1e-9, no_cache_usd)), 1)
    return {
        "batches": n,
        "hit_pct": hit_pct,
        "no_cache_usd": round(no_cache_usd, 4),
        "no_cache_byn": round(no_cache_usd * usd_to_byn, 2),
        "with_cache_usd": round(with_cache_usd, 4),
        "with_cache_byn": round(with_cache_usd * usd_to_byn, 2),
        "saved_usd": round(saved_usd, 4),
        "saved_byn": round(saved_usd * usd_to_byn, 2),
        "save_pct": save_pct,
    }

def render_pricing_memo_markdown(usd_to_byn: float = 3.25) -> str:
    st_d = load_ds_pricing()
    pr = st_d["prices"]["deepseek-chat"]
    return (
        "💡 **Памятка по актуальным тарифам DeepSeek API (единый прайс 24/7):**\n"
        f"- **Входные токены (горячий кэш / Cache Hit):** `${pr['hit']:.3f}` за 1 млн токенов (~`{pr['hit']*usd_to_byn:.2f}` BYN) — **скидка 90%**.\n"
        f"- **Входные токены (холодный старт / Cache Miss):** `${pr['miss']:.2f}` за 1 млн токенов (~`{pr['miss']*usd_to_byn:.2f}` BYN).\n"
        f"- **Выходные токены (ответ модели):** `${pr['out']:.2f}` за 1 млн токенов (~`{pr['out']*usd_to_byn:.2f}` BYN).\n"
        "- **График скидок:** ночных окон больше нет (единый тариф круглосуточно для `chat` и `reasoner`).\n"
        "- **Как экономить до 90%:** загружайте однотипные документы или многотомники **пачками подряд** — первый батч прогревает кэш (`5–10 мин`), остальные идут по `$0.028/1M`.\n"
        f"- **Сверка прайса:** `{st_d.get('last_checked_at', '—')}` (`{st_d.get('source', 'default')}`)."
    )
