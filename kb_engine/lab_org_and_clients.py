import json
from pathlib import Path
from typing import Dict, Any, List

CUST_PATH = Path("knowledge_core/lab_customers.json")
USERS_PATH = Path("users_rbac.json")

def list_lab_customers(org_key: str) -> List[Dict[str, str]]:
    if not CUST_PATH.exists(): return []
    db = json.loads(CUST_PATH.read_text(encoding="utf-8"))
    return db.get(org_key, [])

def save_lab_customer(org_key: str, name: str, unp: str = "", contact: str = "") -> None:
    if not name.strip(): return
    db = json.loads(CUST_PATH.read_text(encoding="utf-8")) if CUST_PATH.exists() else {}
    items = [x for x in db.get(org_key, []) if x.get("name") != name.strip()]
    items.append({"name": name.strip(), "unp": unp.strip(), "contact": contact.strip()})
    db[org_key] = items
    CUST_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")

def get_org_members(org_id: str, admin_login: str) -> Dict[str, Dict[str, Any]]:
    if not org_id or not USERS_PATH.exists(): return {}
    u_db = json.loads(USERS_PATH.read_text(encoding="utf-8"))
    return {u: r for u, r in u_db.items() if u != admin_login and str(r.get("org_id") or "") == org_id}

def delegate_org_member_features(admin_login: str, member_login: str, chosen_feats: List[str]) -> bool:
    u_db = json.loads(USERS_PATH.read_text(encoding="utf-8"))
    adm, mem = u_db.get(admin_login), u_db.get(member_login)
    if not adm or not mem or not adm.get("is_org_admin") or str(adm.get("org_id")) != str(mem.get("org_id")): return False
    allowed_pool = set(adm.get("features") or [])
    mem["features"] = sorted(allowed_pool.intersection(set(chosen_feats)))
    USERS_PATH.write_text(json.dumps(u_db, ensure_ascii=False, indent=2), encoding="utf-8")
    return True
