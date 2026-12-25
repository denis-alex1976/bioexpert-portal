import hashlib, json, sqlite3, zlib
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

DB_PATH = Path("knowledge_core/kb.sqlite")

def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(str(DB_PATH))
    cx.execute("""CREATE TABLE IF NOT EXISTS biochem_doc_archive (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, owner_user TEXT, org_name TEXT, client_type TEXT,
        protocol_no TEXT, sum_doc_no TEXT, int_doc_no TEXT, act_doc_no TEXT, samples_cnt INTEGER,
        groups_json TEXT, syndromes_json TEXT, sha256_excel TEXT, sha256_summary TEXT, sha256_full TEXT, sha256_act TEXT,
        snapshot_zlib BLOB, delivery_channels_json TEXT)""")
    return cx

def save_archive_package(owner_user: str, org_name: str, client_type: str, protocol_obj: Dict[str, Any], docs_pack: Dict[str, Any], excel_bytes: bytes = b"", delivery_info: Dict[str, str] = None) -> int:
    now_s = datetime.now().isoformat(timespec="seconds")
    meta = (protocol_obj or {}).get("metadata") or {}; animals = (protocol_obj or {}).get("animals") or []
    groups = sorted({str(a.get("group") or "") for a in animals if a.get("group")})
    syns = (docs_pack.get("meta") or {}).get("syndromes") or []
    snap = zlib.compress(json.dumps({"metadata": meta, "animals": animals}, ensure_ascii=False).encode("utf-8"), level=6)
    h_xls = hashlib.sha256(excel_bytes).hexdigest() if excel_bytes else ""
    h_sum = hashlib.sha256(docs_pack.get("summary_pdf") or b"").hexdigest()
    h_full = hashlib.sha256(docs_pack.get("full_pdf") or b"").hexdigest()
    h_act = hashlib.sha256(docs_pack.get("act_pdf") or b"").hexdigest()
    deliv_log = [{"ts": now_s, "channels": delivery_info}] if delivery_info else []
    cx = _conn()
    cur = cx.execute("INSERT INTO biochem_doc_archive (created_at, owner_user, org_name, client_type, protocol_no, sum_doc_no, int_doc_no, act_doc_no, samples_cnt, groups_json, syndromes_json, sha256_excel, sha256_summary, sha256_full, sha256_act, snapshot_zlib, delivery_channels_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (now_s, owner_user or "guest", org_name or meta.get("applicant") or "", client_type or "individual", str(meta.get("protocol_no") or "?/?"), docs_pack.get("summary_no", ""), docs_pack.get("full_no", ""), docs_pack.get("act_no", ""), len(animals), json.dumps(groups, ensure_ascii=False), json.dumps(syns, ensure_ascii=False), h_xls, h_sum, h_full, h_act, snap, json.dumps(deliv_log, ensure_ascii=False)))
    rid = int(cur.lastrowid); cx.commit(); cx.close(); return rid

def append_archive_delivery(archive_id: int, delivery_info: Dict[str, str]) -> None:
    if not archive_id or not delivery_info: return
    cx = _conn()
    row = cx.execute("SELECT delivery_channels_json FROM biochem_doc_archive WHERE id=?", (int(archive_id),)).fetchone()
    arr = json.loads(row[0] or "[]") if row else []
    arr.append({"ts": datetime.now().isoformat(timespec="seconds"), "channels": delivery_info})
    cx.execute("UPDATE biochem_doc_archive SET delivery_channels_json=? WHERE id=?", (json.dumps(arr, ensure_ascii=False), int(archive_id)))
    cx.commit(); cx.close()

def list_archive_records(owner_user: str, is_superadmin: bool = False, limit: int = 100) -> List[Dict[str, Any]]:
    cx = _conn()
    q = "SELECT id, created_at, owner_user, org_name, client_type, protocol_no, sum_doc_no, int_doc_no, act_doc_no, samples_cnt, groups_json, syndromes_json, sha256_excel, sha256_summary, sha256_full, sha256_act, delivery_channels_json FROM biochem_doc_archive " + ("" if is_superadmin else "WHERE owner_user=? ") + "ORDER BY id DESC LIMIT ?"
    rows = cx.execute(q, (int(limit),) if is_superadmin else (owner_user or "guest", int(limit))).fetchall()
    cx.close()
    cols = ["id", "created_at", "owner_user", "org_name", "client_type", "protocol_no", "sum_doc_no", "int_doc_no", "act_doc_no", "samples_cnt", "groups_json", "syndromes_json", "sha256_excel", "sha256_summary", "sha256_full", "sha256_act", "delivery_channels_json"]
    return [dict(zip(cols, r)) for r in rows]

def restore_archive_protocol(archive_id: int) -> Dict[str, Any]:
    cx = _conn()
    row = cx.execute("SELECT snapshot_zlib FROM biochem_doc_archive WHERE id=?", (int(archive_id),)).fetchone()
    cx.close()
    return json.loads(zlib.decompress(row[0]).decode("utf-8")) if (row and row[0]) else {}
