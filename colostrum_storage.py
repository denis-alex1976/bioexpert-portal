import json
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

COLOSTRUM_DB_PATH = Path("colostrum_bank.db")
COLOSTRUM_PHOTOS_DIR = Path("colostrum_photos")


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(COLOSTRUM_DB_PATH), check_same_thread=False)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS colostrum_containers (
            cont_id TEXT PRIMARY KEY,
            farm_name TEXT DEFAULT 'Основная МТФ',
            container_name TEXT NOT NULL,
            volume_l REAL NOT NULL,
            stock_qty INTEGER DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS colostrum_batches (
            batch_id TEXT PRIMARY KEY,
            batch_code TEXT NOT NULL,
            farm_name TEXT DEFAULT 'Основная МТФ',
            collected_at TEXT NOT NULL,
            cow_id TEXT NOT NULL,
            lactation_num INTEGER DEFAULT 2,
            vaccinated INTEGER DEFAULT 1,
            antibiotic_clean INTEGER DEFAULT 1,
            brix_pct REAL NOT NULL,
            igg_gl REAL NOT NULL,
            quality_grade TEXT NOT NULL,
            volume_total_l REAL NOT NULL,
            volume_left_l REAL NOT NULL,
            container_type TEXT DEFAULT 'Пакет 4,0 л',
            container_count INTEGER DEFAULT 1,
            pasteurized INTEGER DEFAULT 0,
            storage_place TEXT DEFAULT 'Морозильник (-18..-20°C)',
            shelf_cell TEXT DEFAULT 'Ячейка А1',
            expires_at TEXT NOT NULL,
            status TEXT DEFAULT 'В заморозке',
            thaw_started_at TEXT DEFAULT '',
            thaw_temp_c REAL DEFAULT 0.0,
            responsible_person TEXT DEFAULT '',
            notes TEXT DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS newborn_calves (
            calf_id TEXT PRIMARY KEY,
            calf_tag TEXT NOT NULL,
            farm_name TEXT DEFAULT 'Основная МТФ',
            dam_id TEXT DEFAULT '',
            birth_dt TEXT NOT NULL,
            sex TEXT DEFAULT 'Тёлочка',
            birth_weight_kg REAL DEFAULT 38.0,
            calving_ease TEXT DEFAULT 'Лёгкий',
            suckle_reflex TEXT DEFAULT 'Активный',
            period_days INTEGER DEFAULT 3,
            serum_tp_gdl REAL DEFAULT 0.0,
            serum_brix_pct REAL DEFAULT 0.0,
            fpt_status TEXT DEFAULT 'Ожидает контроля (24-48 ч)',
            responsible_person TEXT DEFAULT '',
            status TEXT DEFAULT 'На молозивной выпойке',
            notes TEXT DEFAULT ''
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS feeding_steps (
            step_id TEXT PRIMARY KEY,
            calf_id TEXT NOT NULL,
            calf_tag TEXT NOT NULL,
            farm_name TEXT DEFAULT 'Основная МТФ',
            day_num INTEGER NOT NULL,
            step_num INTEGER NOT NULL,
            step_title TEXT NOT NULL,
            planned_dt TEXT NOT NULL,
            deadline_dt TEXT NOT NULL,
            target_vol_l REAL NOT NULL,
            feed_method TEXT DEFAULT 'Сосковая поилка',
            batch_code TEXT DEFAULT '',
            actual_vol_l REAL DEFAULT 0.0,
            actual_dt TEXT DEFAULT '',
            milk_temp_c REAL DEFAULT 38.5,
            igg_delivered_g REAL DEFAULT 0.0,
            responsible_person TEXT DEFAULT '',
            photo_path TEXT DEFAULT '',
            status TEXT DEFAULT 'Ожидает выпойки',
            on_time INTEGER DEFAULT 1
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS bank_plan_settings (
            farm_name TEXT PRIMARY KEY,
            herd_cows INTEGER DEFAULT 600,
            monthly_calvings INTEGER DEFAULT 55,
            colostrum_days INTEGER DEFAULT 3,
            first_day_l REAL DEFAULT 6.5,
            next_days_l_per_day REAL DEFAULT 5.0,
            reserve_pct REAL DEFAULT 25.0,
            require_photo_all_steps INTEGER DEFAULT 1
        )
        """
    )
    conn.commit()
    return conn


def evaluate_colostrum_brix(brix_pct: float, antibiotic_clean: bool = True) -> Tuple[float, str]:
    """Переводит % Brix в концентрацию IgG (г/л) по регрессии Quigley / Bartier и присваивает категорию качества."""
    igg_gl = round(max(0.0, 5.1 * float(brix_pct) - 61.5), 1)
    if not antibiotic_clean:
        return igg_gl, "🔴 Брак (антибиотики / мастит)"
    if brix_pct >= 25.0:
        return igg_gl, "🟢 Золотой запас (≥25% Brix)"
    if brix_pct >= 22.0:
        return igg_gl, "🟡 Стандарт (22–24,9% Brix)"
    return igg_gl, "🟠 Низкое качество (<22% Brix)"


def evaluate_serum_tp(tp_gdl: float) -> str:
    if tp_gdl <= 0:
        return "Ожидает контроля (24-48 ч)"
    if tp_gdl >= 6.2:
        return "🟢 Отлично (≥6,2 г/дл — высокая защита)"
    if tp_gdl >= 5.8:
        return "🟢 Хорошо (5,8–6,1 г/дл)"
    if tp_gdl >= 5.1:
        return "🟡 Удовлетворительно (5,1–5,7 г/дл)"
    return "🔴 Провал пассивного иммунитета (FPT <5,1 г/дл)"


def build_calf_protocol_steps(
    calf_id: str, calf_tag: str, farm_name: str, birth_dt_str: str,
    weight_kg: float, calving_ease: str, suckle_reflex: str,
    period_days: int, resp_person: str,
) -> List[Dict[str, Any]]:
    """Генерирует пошаговую инструкцию выпойки на весь молозивный период (1..N суток)."""
    b_dt = datetime.fromisoformat(birth_dt_str)
    v1 = round(min(4.2, max(3.0, float(weight_kg) * 0.10)), 1)
    need_drench = ("Тяжёл" in calving_ease) or ("Слаб" in suckle_reflex) or ("Отсут" in suckle_reflex)
    m1 = "Дренчер (пищеводный зонд)" if need_drench else "Сосковая поилка"
    steps: List[Dict[str, Any]] = [
        {"day": 1, "num": 1, "title": "Шаг 1: 1-я выпойка («Золотой час» до 2 ч жизни)", "plan": b_dt + timedelta(hours=1), "dead": b_dt + timedelta(hours=2), "vol": v1, "method": m1},
        {"day": 1, "num": 2, "title": "Шаг 2: 2-я выпойка (через 6–8 ч от рождения)", "plan": b_dt + timedelta(hours=7), "dead": b_dt + timedelta(hours=9), "vol": round(min(3.0, max(2.0, weight_kg * 0.065)), 1), "method": "Сосковая поилка"},
        {"day": 1, "num": 3, "title": "Шаг 3: 3-я выпойка (через 14–16 ч от рождения)", "plan": b_dt + timedelta(hours=15), "dead": b_dt + timedelta(hours=17), "vol": 2.0, "method": "Сосковая поилка"},
        {"day": 1, "num": 4, "title": "Шаг 4: 4-я выпойка (через 21–23 ч от рождения)", "plan": b_dt + timedelta(hours=22), "dead": b_dt + timedelta(hours=24), "vol": 2.0, "method": "Сосковая поилка"},
    ]
    step_counter = 5
    for d in range(2, max(1, int(period_days)) + 1):
        for shift_idx, (hr_off, lbl_shift) in enumerate([(8, "Утро"), (14, "День"), (20, "Вечер")], 1):
            p_t = b_dt + timedelta(days=d - 1, hours=hr_off)
            steps.append({"day": d, "num": step_counter, "title": f"День {d} — Выпойка {shift_idx} ({lbl_shift}, переходное молозиво)", "plan": p_t, "dead": p_t + timedelta(hours=2), "vol": 2.0, "method": "Сосковая поилка"})
            step_counter += 1
    out = []
    for s in steps:
        out.append({
            "step_id": uuid.uuid4().hex[:12], "calf_id": calf_id, "calf_tag": calf_tag,
            "farm_name": farm_name, "day_num": s["day"], "step_num": s["num"],
            "step_title": s["title"], "planned_dt": s["plan"].isoformat(timespec="minutes"),
            "deadline_dt": s["dead"].isoformat(timespec="minutes"), "target_vol_l": s["vol"],
            "feed_method": s["method"], "responsible_person": resp_person,
        })
    return out

def add_colostrum_batch(rec: Dict[str, Any]) -> str:
    bid = rec.get("batch_id") or uuid.uuid4().hex[:12]
    igg_gl, grade = evaluate_colostrum_brix(rec["brix_pct"], bool(rec.get("antibiotic_clean", 1)))
    c_dt = datetime.fromisoformat(rec["collected_at"])
    is_frozen = "Морозил" in rec.get("storage_place", "Морозильник")
    exp_dt = c_dt + (timedelta(days=365) if is_frozen else timedelta(hours=48))
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO colostrum_batches VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                bid, rec["batch_code"], rec.get("farm_name", "Основная МТФ"), rec["collected_at"],
                rec["cow_id"], int(rec.get("lactation_num", 2)), int(rec.get("vaccinated", 1)),
                int(rec.get("antibiotic_clean", 1)), float(rec["brix_pct"]), igg_gl, grade,
                float(rec["volume_total_l"]), float(rec["volume_total_l"]),
                rec.get("container_type", "Пакет 4,0 л"), int(rec.get("container_count", 1)),
                int(rec.get("pasteurized", 0)), rec.get("storage_place", "Морозильник (-18..-20°C)"),
                rec.get("shelf_cell", "Ячейка А1"), exp_dt.isoformat(timespec="minutes"),
                "В заморозке" if is_frozen else "В холодильнике", "", 0.0,
                rec.get("responsible_person", ""), rec.get("notes", ""),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return bid


def fetch_colostrum_batches(farm_name: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        sql = "SELECT * FROM colostrum_batches " + ("WHERE farm_name = ? " if farm_name else "") + "ORDER BY collected_at DESC"
        cur = conn.execute(sql, (farm_name,) if farm_name else ())
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()


def update_batch_thaw_or_consume(batch_code: str, consume_l: float = 0.0, new_status: str = "", thaw_temp: float = 0.0) -> None:
    conn = _get_conn()
    try:
        cur = conn.execute("SELECT batch_id, volume_left_l, status FROM colostrum_batches WHERE batch_code = ?", (batch_code,))
        row = cur.fetchone()
        if not row:
            return
        bid, v_left, st_cur = row
        new_left = max(0.0, round(float(v_left) - float(consume_l), 2))
        fin_st = "Выпоено полностью" if new_left <= 0.05 else (new_status or st_cur)
        if thaw_temp > 0:
            conn.execute(
                "UPDATE colostrum_batches SET volume_left_l = ?, status = ?, thaw_started_at = ?, thaw_temp_c = ? WHERE batch_id = ?",
                (new_left, fin_st, datetime.now().isoformat(timespec="minutes"), float(thaw_temp), bid),
            )
        else:
            conn.execute("UPDATE colostrum_batches SET volume_left_l = ?, status = ? WHERE batch_id = ?", (new_left, fin_st, bid))
        conn.commit()
    finally:
        conn.close()


def upsert_container_stock(farm_name: str, container_name: str, volume_l: float, stock_qty: int) -> None:
    cid = f"{farm_name}_{container_name}".replace(" ", "_")
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO colostrum_containers VALUES (?, ?, ?, ?, ?) ON CONFLICT(cont_id) DO UPDATE SET volume_l=excluded.volume_l, stock_qty=excluded.stock_qty",
            (cid, farm_name, container_name, float(volume_l), int(stock_qty)),
        )
        conn.commit()
    finally:
        conn.close()


def fetch_containers(farm_name: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        sql = "SELECT cont_id, farm_name, container_name, volume_l, stock_qty FROM colostrum_containers " + ("WHERE farm_name = ? " if farm_name else "") + "ORDER BY volume_l ASC"
        cur = conn.execute(sql, (farm_name,) if farm_name else ())
        return [{"cont_id": r[0], "farm_name": r[1], "container_name": r[2], "volume_l": r[3], "stock_qty": r[4]} for r in cur.fetchall()]
    finally:
        conn.close()


def get_or_save_bank_plan(farm_name: str, upd: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        if upd:
            conn.execute(
                """
                INSERT INTO bank_plan_settings VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(farm_name) DO UPDATE SET
                    herd_cows=excluded.herd_cows, monthly_calvings=excluded.monthly_calvings,
                    colostrum_days=excluded.colostrum_days, first_day_l=excluded.first_day_l,
                    next_days_l_per_day=excluded.next_days_l_per_day, reserve_pct=excluded.reserve_pct,
                    require_photo_all_steps=excluded.require_photo_all_steps
                """,
                (
                    farm_name, int(upd["herd_cows"]), int(upd["monthly_calvings"]), int(upd["colostrum_days"]),
                    float(upd["first_day_l"]), float(upd["next_days_l_per_day"]), float(upd["reserve_pct"]),
                    int(upd.get("require_photo_all_steps", 1)),
                ),
            )
            conn.commit()
        cur = conn.execute("SELECT * FROM bank_plan_settings WHERE farm_name = ?", (farm_name,))
        r = cur.fetchone()
        if not r:
            return {"farm_name": farm_name, "herd_cows": 600, "monthly_calvings": 55, "colostrum_days": 3, "first_day_l": 6.5, "next_days_l_per_day": 5.0, "reserve_pct": 25.0, "require_photo_all_steps": 1}
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, r))
    finally:
        conn.close()


def register_newborn_calf(rec: Dict[str, Any]) -> str:
    cid = uuid.uuid4().hex[:12]
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO newborn_calves VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, 0.0, 'Ожидает контроля (24-48 ч)', ?, 'На молозивной выпойке', ?)",
            (
                cid, rec["calf_tag"], rec.get("farm_name", "Основная МТФ"), rec.get("dam_id", ""),
                rec["birth_dt"], rec.get("sex", "Тёлочка"), float(rec.get("birth_weight_kg", 38.0)),
                rec.get("calving_ease", "Лёгкий"), rec.get("suckle_reflex", "Активный"),
                int(rec.get("period_days", 3)), rec.get("responsible_person", ""), rec.get("notes", ""),
            ),
        )
        steps = build_calf_protocol_steps(
            cid, rec["calf_tag"], rec.get("farm_name", "Основная МТФ"), rec["birth_dt"],
            float(rec.get("birth_weight_kg", 38.0)), rec.get("calving_ease", "Лёгкий"),
            rec.get("suckle_reflex", "Активный"), int(rec.get("period_days", 3)), rec.get("responsible_person", ""),
        )
        for s in steps:
            conn.execute(
                "INSERT INTO feeding_steps VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 0.0, '', 38.5, 0.0, ?, '', 'Ожидает выпойки', 1)",
                (s["step_id"], s["calf_id"], s["calf_tag"], s["farm_name"], s["day_num"], s["step_num"], s["step_title"], s["planned_dt"], s["deadline_dt"], s["target_vol_l"], s["feed_method"], s["responsible_person"]),
            )
        conn.commit()
    finally:
        conn.close()
    return cid


def fetch_calves_and_steps(farm_name: Optional[str] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    conn = _get_conn()
    try:
        sql_c = "SELECT * FROM newborn_calves " + ("WHERE farm_name = ? " if farm_name else "") + "ORDER BY birth_dt DESC"
        cur_c = conn.execute(sql_c, (farm_name,) if farm_name else ())
        calves = [dict(zip([d[0] for d in cur_c.description], r)) for r in cur_c.fetchall()]
        sql_s = "SELECT * FROM feeding_steps " + ("WHERE farm_name = ? " if farm_name else "") + "ORDER BY calf_tag, step_num ASC"
        cur_s = conn.execute(sql_s, (farm_name,) if farm_name else ())
        steps = [dict(zip([d[0] for d in cur_s.description], r)) for r in cur_s.fetchall()]
        return calves, steps
    finally:
        conn.close()


def complete_feeding_step(step_id: str, batch_code: str, actual_vol_l: float, milk_temp_c: float, resp_person: str, photo_path: str) -> None:
    now_dt = datetime.now()
    conn = _get_conn()
    try:
        cur = conn.execute("SELECT deadline_dt FROM feeding_steps WHERE step_id = ?", (step_id,))
        r = cur.fetchone()
        on_t = 1
        if r and r[0]:
            try:
                on_t = 1 if now_dt <= datetime.fromisoformat(r[0]) else 0
            except Exception:
                pass
        igg_gl = 60.0
        if batch_code:
            b_cur = conn.execute("SELECT igg_gl FROM colostrum_batches WHERE batch_code = ?", (batch_code,))
            br = b_cur.fetchone()
            if br:
                igg_gl = float(br[0])
        igg_g = round(float(actual_vol_l) * igg_gl, 1)
        conn.execute(
            """
            UPDATE feeding_steps SET batch_code=?, actual_vol_l=?, actual_dt=?, milk_temp_c=?,
            igg_delivered_g=?, responsible_person=?, photo_path=?, status='Выполнено (подтверждено)', on_time=?
            WHERE step_id=?
            """,
            (batch_code, float(actual_vol_l), now_dt.isoformat(timespec="minutes"), float(milk_temp_c), igg_g, resp_person, photo_path, on_t, step_id),
        )
        conn.commit()
    finally:
        conn.close()
    if batch_code and actual_vol_l > 0:
        update_batch_thaw_or_consume(batch_code, consume_l=actual_vol_l)


def update_calf_serum_tp(calf_id: str, tp_gdl: float, brix_s: float = 0.0) -> None:
    st_lbl = evaluate_serum_tp(tp_gdl)
    conn = _get_conn()
    try:
        conn.execute("UPDATE newborn_calves SET serum_tp_gdl=?, serum_brix_pct=?, fpt_status=? WHERE calf_id=?", (float(tp_gdl), float(brix_s), st_lbl, calf_id))
        conn.commit()
    finally:
        conn.close()