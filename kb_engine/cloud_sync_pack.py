from kb_engine.kb_storage import ensure_runtime_tables
import os, json, gzip, time, shutil, hashlib, sqlite3, subprocess, urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

KC_DIR = Path("knowledge_core")
LOCAL_DB = KC_DIR / "kb.sqlite"
CLOUD_GZ = KC_DIR / "kb_cloud.sqlite.gz"
MANIFEST_PATH = KC_DIR / "kb_cloud_manifest.json"
GREEN_MAX_MB = 70.0
YELLOW_MAX_MB = 85.0

def get_cloud_sync_status() -> Dict[str, Any]:
    if MANIFEST_PATH.exists():
        try:
            d = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {"status": "green", "gz_mb": 0.0, "raw_mb": 0.0, "mode": "git", "green_max_mb": GREEN_MAX_MB, "yellow_max_mb": YELLOW_MAX_MB}

def _try_upload_s3(gz_path: Path) -> str:
    ep = os.getenv("CLOUD_KB_S3_ENDPOINT", "").strip()
    bkt = os.getenv("CLOUD_KB_S3_BUCKET", "").strip()
    ak = os.getenv("CLOUD_KB_S3_KEY", "").strip()
    sk = os.getenv("CLOUD_KB_S3_SECRET", "").strip()
    pub = os.getenv("CLOUD_KB_PUBLIC_URL", "").strip()
    if not (ep and bkt and ak and sk and pub):
        return ""
    try:
        import boto3
        s3 = boto3.client("s3", endpoint_url=ep, aws_access_key_id=ak, aws_secret_access_key=sk)
        s3.upload_file(str(gz_path), bkt, "kb_cloud.sqlite.gz")
        return pub.rstrip("/") + "/kb_cloud.sqlite.gz"
    except Exception as e:
        print(f"[WARN] S3 upload failed: {e}")
        return ""

def build_cloud_snapshot() -> Dict[str, Any]:
    KC_DIR.mkdir(parents=True, exist_ok=True)
    if not LOCAL_DB.exists():
        print("[ERROR] knowledge_core/kb.sqlite not found!")
        return {"status": "error"}
    tmp_db = KC_DIR / "_tmp_cloud_pack.sqlite"
    if tmp_db.exists():
        tmp_db.unlink()
    src = sqlite3.connect(str(LOCAL_DB))
    src.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    dst = sqlite3.connect(str(tmp_db))
    src.backup(dst)
    src.close()
    for tbl in ("card_embeddings", "instruction_embeddings", "audit_log", "jobs", "ingest_runs", "conflicts"):
        dst.execute(f"DROP TABLE IF EXISTS [{tbl}]")
    try:
        dst.execute("DELETE FROM hypotheses WHERE status='archived'")
    except Exception:
        pass
    for vtbl in ("cards_fts", "instructions_fts"):
        dst.execute(f"DROP TABLE IF EXISTS [{vtbl}]")
    try:
        dst.execute("UPDATE cards SET raw_ocr = '' WHERE raw_ocr != ''")
    except Exception:
        pass
    cards_cnt = dst.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
    inst_cnt = 0
    try:
        inst_cnt = dst.execute("SELECT COUNT(*) FROM product_instructions").fetchone()[0]
    except Exception:
        pass
    dst.execute("UPDATE product_instructions SET full_text_segmented_json = '{}'")
    dst.commit()
    dst.execute("VACUUM")
    dst.close()

    raw_mb = round(tmp_db.stat().st_size / 1048576.0, 2)
    h = hashlib.sha256()
    with open(tmp_db, "rb") as f_in, gzip.open(CLOUD_GZ, "wb", compresslevel=9) as f_out:
        while True:
            chunk = f_in.read(1048576)
            if not chunk:
                break
            h.update(chunk)
            f_out.write(chunk)
    tmp_db.unlink(missing_ok=True)
    gz_mb = round(CLOUD_GZ.stat().st_size / 1048576.0, 2)
    sha = h.hexdigest()[:16]

    if gz_mb < GREEN_MAX_MB:
        st, mode, s3_url = "green", "git", ""
        print(f"[GREEN] Cloud snapshot OK: {gz_mb} MB (raw {raw_mb} MB) | limit {GREEN_MAX_MB} MB")
    elif gz_mb <= YELLOW_MAX_MB:
        st, mode, s3_url = "yellow", "git", ""
        print(f"[YELLOW] Warning: cloud snapshot is {gz_mb} MB (approaching {YELLOW_MAX_MB} MB threshold, prepare S3/R2 keys)")
    else:
        st = "red"
        subprocess.run(["git", "rm", "--cached", "-f", str(CLOUD_GZ)], capture_output=True, creationflags=0x08000000)
        s3_url = _try_upload_s3(CLOUD_GZ)
        if s3_url:
            mode = "s3"
            print(f"[RED->S3] Auto-switched to S3/R2 ({gz_mb} MB > {YELLOW_MAX_MB} MB): {s3_url}")
        else:
            mode = "blocked_no_s3"
            print(f"[RED ALERT] Snapshot {gz_mb} MB > {YELLOW_MAX_MB} MB! Excluded from Git. Set CLOUD_KB_S3_* in .env to auto-upload.")

    manifest = {
        "status": st,
        "gz_mb": gz_mb,
        "raw_mb": raw_mb,
        "cards_cnt": cards_cnt,
        "inst_cnt": inst_cnt,
        "sha256": sha,
        "mode": mode,
        "s3_url": s3_url,
        "green_max_mb": GREEN_MAX_MB,
        "yellow_max_mb": YELLOW_MAX_MB,
        "updated_at": datetime.now().isoformat(),
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest

def _rebuild_search_indexes(cx: sqlite3.Connection) -> None:
    import numpy as np
    from kb_engine.hybrid_search import _get_text_vec
    cx.executescript(
        "CREATE VIRTUAL TABLE IF NOT EXISTS cards_fts USING fts5(mf_id UNINDEXED, species, fact_summary, exact_quote, pathogenesis_chain, clinical_signs, macroscopic_findings);"
        "CREATE TABLE IF NOT EXISTS card_embeddings (mf_id TEXT PRIMARY KEY, vec BLOB);"
        "CREATE VIRTUAL TABLE IF NOT EXISTS instructions_fts USING fts5(inst_id UNINDEXED, trade_name, antigens_or_inn, indications, route, dose, regimen, complications, full_blob);"
        "CREATE TABLE IF NOT EXISTS instruction_embeddings (inst_id TEXT PRIMARY KEY, vec BLOB);"
    )
    cx.execute("DELETE FROM cards_fts")
    cx.execute("DELETE FROM card_embeddings")
    for r in cx.execute("SELECT mf_id, species, fact_summary, exact_quote, pathogenesis_chain, clinical_signs, macroscopic_findings FROM cards").fetchall():
        cx.execute("INSERT INTO cards_fts VALUES (?,?,?,?,?,?,?)", tuple(r[i] or "" for i in range(7)))
        txt = f"{r[1] or ''} {r[2] or ''} {r[4] or ''}"
        vb = _get_text_vec(txt, dim=384).astype(np.float32).tobytes()
        cx.execute("INSERT OR REPLACE INTO card_embeddings VALUES (?,?)", (r[0], vb))
    try:
        cx.execute("DELETE FROM instructions_fts")
        cx.execute("DELETE FROM instruction_embeddings")
        for r in cx.execute("SELECT inst_id, trade_name, antigens_or_inn, indications, route, dose, regimen, complications, tier2_json FROM product_instructions").fetchall():
            blob = f"{r[1] or ''} {r[2] or ''} {r[3] or ''} {r[4] or ''} {r[5] or ''} {r[6] or ''} {r[7] or ''} {r[8] or ''}"
            cx.execute("INSERT INTO instructions_fts VALUES (?,?,?,?,?,?,?,?,?)", (r[0], r[1] or "", r[2] or "", r[3] or "", r[4] or "", r[5] or "", r[6] or "", r[7] or "", blob))
            vb = _get_text_vec(blob[:2000], 384).astype(np.float32).tobytes()
            cx.execute("INSERT OR REPLACE INTO instruction_embeddings VALUES (?,?)", (r[0], vb))
    except Exception:
        pass
    cx.commit()

def restore_cloud_snapshot_if_needed(db_path: Path = LOCAL_DB) -> None:
    if db_path != LOCAL_DB:
        return
    sha_marker = KC_DIR / ".cloud_applied_sha"
    if db_path.exists() and not sha_marker.exists():
        return
    mf = get_cloud_sync_status()
    target_sha = str(mf.get("sha256") or "").strip()
    cur_sha = sha_marker.read_text(encoding="utf-8").strip() if sha_marker.exists() else ""
    if db_path.exists() and target_sha and cur_sha == target_sha:
        return
    KC_DIR.mkdir(parents=True, exist_ok=True)
    if mf.get("mode") == "s3" and mf.get("s3_url"):
        try:
            urllib.request.urlretrieve(mf["s3_url"], str(CLOUD_GZ))
        except Exception:
            if not CLOUD_GZ.exists():
                return
    if not CLOUD_GZ.exists():
        return
    tmp_out = KC_DIR / "_tmp_restore.sqlite"
    with gzip.open(CLOUD_GZ, "rb") as f_in, open(tmp_out, "wb") as f_out:
        shutil.copyfileobj(f_in, f_out)
    shutil.move(str(tmp_out), str(db_path))
    cx = sqlite3.connect(str(db_path))
    _rebuild_search_indexes(cx)
    cx.close()
    if target_sha:
        sha_marker.write_text(target_sha, encoding="utf-8")
    ensure_runtime_tables(db_path)


if __name__ == "__main__":
    build_cloud_snapshot()
