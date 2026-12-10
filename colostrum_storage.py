import math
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
            require_photo_all_steps INTEGER DEFAULT 1,
            freezer_vol_l REAL DEFAULT 400.0,
            fridge_vol_l REAL DEFAULT 300.0,
            cost_per_l_byn REAL DEFAULT 1.85,
            sale_price_l_byn REAL DEFAULT 6.50
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS colostrum_sales (
            sale_id TEXT PRIMARY KEY,
            farm_name TEXT NOT NULL,
            sale_date TEXT NOT NULL,
            buyer_name TEXT NOT NULL,
            batch_code TEXT NOT NULL,
            sold_l REAL NOT NULL,
            price_byn_l REAL NOT NULL,
            total_byn REAL NOT NULL,
            responsible_person TEXT DEFAULT ''
        )
        """
    )
    for _alt_sql in [
        "ALTER TABLE newborn_calves ADD COLUMN end_weight_kg REAL DEFAULT 0.0",
        "ALTER TABLE newborn_calves ADD COLUMN end_weight_dt TEXT DEFAULT ''",
        "ALTER TABLE bank_plan_settings ADD COLUMN freezer_vol_l REAL DEFAULT 400.0",
        "ALTER TABLE bank_plan_settings ADD COLUMN fridge_vol_l REAL DEFAULT 300.0",
        "ALTER TABLE bank_plan_settings ADD COLUMN cost_per_l_byn REAL DEFAULT 1.85",
        "ALTER TABLE bank_plan_settings ADD COLUMN sale_price_l_byn REAL DEFAULT 6.50",
    ]:
        try:
            conn.execute(_alt_sql)
        except Exception:
            pass
    conn.commit()
    return conn


def fmt_sp(val: float | int, dec: int = 1) -> str:
    """Форматирует число с пробелами между разрядами (например: 1 134.4)."""
    if dec == 0:
        return f"{int(round(val)):,}".replace(",", " ")
    return f"{float(val):,.{dec}f}".replace(",", " ")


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
    period_days: int, resp_person: str, feedings_per_day: int = 3, barn_temp_c: float = 16.0,
) -> List[Dict[str, Any]]:
    """Генерирует пошаговую инструкцию выпойки на весь молозивный период (кратность 2/3/4 раза в сут., поправка на t° воздуха)."""
    b_dt = datetime.fromisoformat(birth_dt_str)
    cold_mult = 1.12 if float(barn_temp_c) < 15.0 else 1.0
    v1 = round(min(4.2, max(3.0, float(weight_kg) * 0.10)), 1)
    need_drench = ("Тяжёл" in calving_ease) or ("Слаб" in suckle_reflex) or ("Отсут" in suckle_reflex)
    m1 = "Дренчер (пищеводный зонд)" if need_drench else "Сосковая поилка"
    f_cnt = max(2, min(4, int(feedings_per_day)))
    v_next_d1 = round(2.0 * cold_mult, 1) if f_cnt >= 3 else round(2.5 * cold_mult, 1)
    steps: List[Dict[str, Any]] = [
        {"day": 1, "num": 1, "title": "День 1 — Выпойка 1 («Золотой час» 0–2 ч, Золотой запас ≥25% Brix, 39,0 °C)", "plan": b_dt + timedelta(hours=1), "dead": b_dt + timedelta(hours=2), "vol": v1, "method": m1},
    ]
    d1_hours = [8, 16] if f_cnt == 3 else ([10] if f_cnt == 2 else list(range(6, 24, 6)))
    for idx_h, hr in enumerate(d1_hours, 2):
        steps.append({"day": 1, "num": idx_h, "title": f"День 1 — Выпойка {idx_h} (через {hr} ч, Стандарт ≥22% Brix, 38,5 °C)", "plan": b_dt + timedelta(hours=hr), "dead": b_dt + timedelta(hours=hr + 2), "vol": v_next_d1, "method": "Сосковая поилка"})

    step_counter = len(steps) + 1
    shifts_map = {
        2: [(8, "Утро"), (20, "Вечер")],
        3: [(7, "Утро"), (14, "День"), (20, "Вечер")],
        4: [(6, "Утро 1"), (11, "День 1"), (16, "День 2"), (21, "Вечер")],
    }[f_cnt]
    v_trans = round((6.0 / f_cnt) * cold_mult, 1)
    for d in range(2, max(1, int(period_days)) + 1):
        for shift_idx, (hr_off, lbl_shift) in enumerate(shifts_map, 1):
            p_t = b_dt + timedelta(days=d - 1, hours=hr_off)
            steps.append({"day": d, "num": step_counter, "title": f"День {d} — Выпойка {shift_idx} ({lbl_shift}, 2–5 удой свежий, 38,5 °C)", "plan": p_t, "dead": p_t + timedelta(hours=2), "vol": v_trans, "method": "Сосковая поилка"})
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
                INSERT INTO bank_plan_settings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(farm_name) DO UPDATE SET
                    herd_cows=excluded.herd_cows, monthly_calvings=excluded.monthly_calvings,
                    colostrum_days=excluded.colostrum_days, first_day_l=excluded.first_day_l,
                    next_days_l_per_day=excluded.next_days_l_per_day, reserve_pct=excluded.reserve_pct,
                    require_photo_all_steps=excluded.require_photo_all_steps,
                    freezer_vol_l=excluded.freezer_vol_l, fridge_vol_l=excluded.fridge_vol_l,
                    cost_per_l_byn=excluded.cost_per_l_byn, sale_price_l_byn=excluded.sale_price_l_byn
                """,
                (
                    farm_name, int(upd["herd_cows"]), int(upd["monthly_calvings"]), int(upd["colostrum_days"]),
                    float(upd["first_day_l"]), float(upd["next_days_l_per_day"]), float(upd["reserve_pct"]),
                    int(upd.get("require_photo_all_steps", 1)),
                    float(upd.get("freezer_vol_l", 400.0)), float(upd.get("fridge_vol_l", 300.0)),
                    float(upd.get("cost_per_l_byn", 1.85)), float(upd.get("sale_price_l_byn", 6.50)),
                ),
            )
            conn.commit()
        cur = conn.execute("SELECT * FROM bank_plan_settings WHERE farm_name = ?", (farm_name,))
        r = cur.fetchone()
        if not r:
            return {"farm_name": farm_name, "herd_cows": 600, "monthly_calvings": 55, "colostrum_days": 3, "first_day_l": 6.5, "next_days_l_per_day": 5.0, "reserve_pct": 25.0, "require_photo_all_steps": 1, "freezer_vol_l": 400.0, "fridge_vol_l": 300.0, "cost_per_l_byn": 1.85, "sale_price_l_byn": 6.50}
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

def calc_pbpk_colostrum_physiology(bw_kg: float, igg_1st_g: float = 0.0, hours_after_birth: float = 1.5) -> Dict[str, Any]:
    """Расчёт анатомо-физиологических параметров новорождённого телёнка по РВРК (Lin et al., 2020) и трансфера IgG (Godden et al., 2019)."""
    bw = max(20.0, float(bw_kg))
    abomasum_g = round(3.8 * bw, 0)
    safe_meal_l = round(bw * 0.085, 2)
    blood_vol_l = round(bw * 0.078, 2)
    plasma_vol_l = round(blood_vol_l * 0.67, 2)
    # Эффективность всасывания IgG в кишечнике (AEA): 35% в 1-й час, падает до 5% к 24 ч
    aea_pct = max(5.0, round(36.0 * (0.91 ** max(0.0, float(hours_after_birth))), 1))
    est_serum_igg_gl = round((float(igg_1st_g) * (aea_pct / 100.0)) / max(0.5, plasma_vol_l), 1)
    est_serum_tp_gdl = round(4.2 + est_serum_igg_gl * 0.095, 2)
    return {
        "abomasum_g": abomasum_g, "safe_meal_l": safe_meal_l,
        "blood_vol_l": blood_vol_l, "plasma_vol_l": plasma_vol_l,
        "aea_pct": aea_pct, "est_serum_igg_gl": est_serum_igg_gl,
        "est_serum_tp_gdl": est_serum_tp_gdl,
    }

def build_milk_transition_schedule(bw_kg: float, end_colostrum_day: int, target_milk_l_day: float = 6.5) -> List[Dict[str, Any]]:
    """Формирует 3-дневную пошаговую схему плавного перехода с переходного молозива на цельное молоко / ЗЦМ."""
    feedings = 3
    vol_per_feed = round(min(bw_kg * 0.085, target_milk_l_day / feedings), 2)
    daily_l = round(vol_per_feed * feedings, 2)
    return [
        {"День перехода": f"День {end_colostrum_day + 1} (Переход 1)", "Кратность × Объём": f"{feedings} × {vol_per_feed:.2f} л ({daily_l:.2f} л/сут)", "Переходное молозиво": f"50% ({round(vol_per_feed * 0.5, 2):.2f} л/дачу)", "Цельное молоко / ЗЦМ": f"50% ({round(vol_per_feed * 0.5, 2):.2f} л/дачу)", "Стартер и вода": "Свободная вода + горсть престартера (30–50 г)"},
        {"День перехода": f"День {end_colostrum_day + 2} (Переход 2)", "Кратность × Объём": f"{feedings} × {vol_per_feed:.2f} л ({daily_l:.2f} л/сут)", "Переходное молозиво": f"25% ({round(vol_per_feed * 0.25, 2):.2f} л/дачу)", "Цельное молоко / ЗЦМ": f"75% ({round(vol_per_feed * 0.75, 2):.2f} л/дачу)", "Стартер и вода": "Свободная вода + престартер 50–80 г/сут"},
        {"День перехода": f"День {end_colostrum_day + 3} (Полный перевод)", "Кратность × Объём": f"{feedings} × {vol_per_feed:.2f} л ({daily_l:.2f} л/сут)", "Переходное молозиво": "0% (завершено)", "Цельное молоко / ЗЦМ": f"100% ({vol_per_feed:.2f} л/дачу по схеме ЗЦМ)", "Стартер и вода": "Перевод телёнка в расчёт модуля «🥛 ЗЦМ и кормление телят»"},
    ]

def update_calf_end_weight(calf_id: str, end_wt_kg: float) -> None:
    conn = _get_conn()
    try:
        conn.execute("UPDATE newborn_calves SET end_weight_kg=?, end_weight_dt=? WHERE calf_id=?", (float(end_wt_kg), datetime.now().strftime("%Y-%m-%d"), calf_id))
        conn.commit()
    finally:
        conn.close()

def record_colostrum_sale(farm_name: str, buyer_name: str, batch_code: str, sold_l: float, price_byn_l: float, resp_person: str) -> str:
    sid = uuid.uuid4().hex[:10]
    tot = round(float(sold_l) * float(price_byn_l), 2)
    conn = _get_conn()
    try:
        conn.execute("INSERT INTO colostrum_sales VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (sid, farm_name, datetime.now().strftime("%Y-%m-%d"), buyer_name, batch_code, float(sold_l), float(price_byn_l), tot, resp_person))
        conn.commit()
    finally:
        conn.close()
    update_batch_thaw_or_consume(batch_code, consume_l=sold_l, new_status="Реализовано (продано)")
    return sid

def fetch_colostrum_sales(farm_name: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        sql = "SELECT * FROM colostrum_sales " + ("WHERE farm_name = ? " if farm_name else "") + "ORDER BY sale_date DESC"
        cur = conn.execute(sql, (farm_name,) if farm_name else ())
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()

def estimate_colostrum_nutrition(brix_pct: float) -> Dict[str, float]:
    """Расчёт питательности молозива по показанию рефрактометра (% Brix): IgG, СВ, белок, жир и ОЭ (Quigley / Morrill / NASEM)."""
    bx = max(10.0, float(brix_pct))
    igg_gl = round(max(0.0, 5.1 * bx - 61.5), 1)
    dm_pct = round(bx + 2.1, 1)
    cp_pct = round(max(3.2, 0.58 * bx - 1.2), 1)
    fat_pct = round(max(3.5, 0.24 * bx + 1.1), 1)
    me_mj_l = round(max(2.8, 0.21 * bx + 0.95), 2)
    return {"igg_gl": igg_gl, "dm_pct": dm_pct, "cp_pct": cp_pct, "fat_pct": fat_pct, "me_mj_l": me_mj_l}

def split_milk_into_standard_containers(total_l: float) -> List[Dict[str, Any]]:
    """Автоматически распределяет удой молозива на стандартные пакеты 4,0 л (1-я выпойка) и 2,0 л (2-я и 3-я выпойки)."""
    rem = round(float(total_l), 2)
    packs: List[Dict[str, Any]] = []
    n_4l = int(rem // 4.0)
    if n_4l > 0:
        packs.append({"suffix": "4L", "container_type": "Пакет 4,0 л (1-я выпойка «Золотой час»)", "vol_each": 4.0, "count": n_4l, "vol_sum": round(n_4l * 4.0, 1)})
        rem = round(rem - n_4l * 4.0, 2)
    if rem >= 0.5:
        n_2l = max(1, math.ceil(rem / 2.0))
        packs.append({"suffix": "2L", "container_type": "Пакет 2,0 л (2-я и 3-я выпойки)", "vol_each": round(rem / n_2l, 2), "count": n_2l, "vol_sum": rem})
    return packs

def get_donor_cows_rating(batches: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Формирует реестр и рейтинг коров-доноров Банка молозива."""
    donors: Dict[str, Dict[str, Any]] = {}
    for b in batches:
        cid = b.get("cow_id", "—")
        donors.setdefault(cid, {"cow_id": cid, "lact": b.get("lactation_num", 2), "samples": 0, "brix_sum": 0.0, "igg_sum": 0.0, "vol_sum": 0.0, "gold_cnt": 0})
        donors[cid]["samples"] += 1
        donors[cid]["brix_sum"] += float(b["brix_pct"])
        donors[cid]["igg_sum"] += float(b["igg_gl"])
        donors[cid]["vol_sum"] += float(b["volume_total_l"])
        if float(b["brix_pct"]) >= 25.0 and int(b.get("antibiotic_clean", 1)) == 1:
            donors[cid]["gold_cnt"] += 1
    out = []
    for d in donors.values():
        avg_bx = round(d["brix_sum"] / d["samples"], 1)
        avg_igg = round(d["igg_sum"] / d["samples"], 1)
        out.append({
            "Инв. № коровы": d["cow_id"], "Лактация": d["lact"], "Проб в Банке": d["samples"],
            "Ср. % Brix": avg_bx, "Ср. IgG (г/л)": avg_igg, "Сдано в Банк (л)": round(d["vol_sum"], 1),
            "Доля «Золота» (≥25%)": f"{round(d['gold_cnt'] / d['samples'] * 100)}%",
            "Статус донора": "🌟 Элитный донор Банка" if avg_bx >= 25.0 else ("✅ Стандартный донор" if avg_bx >= 22.0 else "⚠️ Низкий Brix (проверить сухостой)"),
        })
    return sorted(out, key=lambda x: (-x["Ср. % Brix"], -x["Сдано в Банк (л)"]))

def compute_colostrum_logistics_and_surplus(
    batches: List[Dict[str, Any]], calves: List[Dict[str, Any]], steps: List[Dict[str, Any]], plan_cfg: Dict[str, Any],
) -> Dict[str, Any]:
    """Живой расчёт логистики Холодильник (+2..+4°C) vs Морозильник (-18..-20°C), суточного наряда (новые + старые телята) и пула излишков."""
    now_dt = datetime.now()
    active_b = [b for b in batches if float(b["volume_left_l"]) > 0.05 and "Брак" not in b["quality_grade"]]
    # Контроль срока > 12 мес. (365 дн.) — перевод на 2..5-е сутки вместо утилизации
    fridge_b, freezer_b, over_12m_b = [], [], []
    for b in active_b:
        is_over_12 = b.get("expires_at", "") <= now_dt.isoformat(timespec="minutes") and "Морозил" in b.get("storage_place", "")
        if is_over_12:
            over_12m_b.append(b)
        if "Холодильник" in b.get("storage_place", ""):
            fridge_b.append(b)
        else:
            freezer_b.append(b)

    fridge_l = round(sum(float(b["volume_left_l"]) for b in fridge_b), 1)
    freezer_l = round(sum(float(b["volume_left_l"]) for b in freezer_b), 1)
    gold_l = round(sum(float(b["volume_left_l"]) for b in active_b if "Золотой" in b["quality_grade"]), 1)
    std_l = round(sum(float(b["volume_left_l"]) for b in active_b if "Стандарт" in b["quality_grade"]), 1)
    low_l = round(sum(float(b["volume_left_l"]) for b in active_b if "Низкое" in b["quality_grade"]), 1)

    # Потребность на текущие 24 ч: (1) ожидаемые новые отёлы + (2) невыполненные шаги "старых" телят за ближайшие 24 ч
    daily_calvings_est = round(float(plan_cfg["monthly_calvings"]) / 30.0, 2)
    new_calves_need_1st_l = round(daily_calvings_est * min(4.0, float(plan_cfg["first_day_l"])), 1)
    new_calves_need_rest_l = round(daily_calvings_est * max(0.0, float(plan_cfg["first_day_l"]) - 4.0), 1)
    horizon_24h = (now_dt + timedelta(hours=24)).isoformat(timespec="minutes")
    old_calves_pending_24h_l = round(sum(float(s["target_vol_l"]) for s in steps if s["status"] == "Ожидает выпойки" and s["planned_dt"] <= horizon_24h), 1)

    # Пул излишков к реализации (сверх страхового резерва на 30 дней с остаточным сроком годности > 90 дней)
    res_mult = 1.0 + float(plan_cfg["reserve_pct"]) / 100.0
    plan_gold_need = round(float(plan_cfg["monthly_calvings"]) * min(4.0, float(plan_cfg["first_day_l"])) * res_mult, 1)
    plan_std_need = round(float(plan_cfg["monthly_calvings"]) * max(0.0, float(plan_cfg["first_day_l"]) - 4.0) * res_mult, 1)
    surplus_gold_l = max(0.0, round(gold_l - plan_gold_need, 1))
    surplus_std_l = max(0.0, round(std_l - plan_std_need, 1))

    # Подбор конкретных партий FEFO в пул излишков
    surplus_batches = []
    acc_g = 0.0
    for b in sorted(freezer_b, key=lambda x: x["expires_at"]):
        if "Золотой" in b["quality_grade"] and acc_g < surplus_gold_l:
            take = min(float(b["volume_left_l"]), round(surplus_gold_l - acc_g, 1))
            if take > 0:
                surplus_batches.append({**b, "avail_for_sale_l": take, "rec_price_l": 15.00})
                acc_g = round(acc_g + take, 1)
    acc_s = 0.0
    for b in sorted(freezer_b, key=lambda x: x["expires_at"]):
        if "Стандарт" in b["quality_grade"] and acc_s < surplus_std_l:
            take = min(float(b["volume_left_l"]), round(surplus_std_l - acc_s, 1))
            if take > 0:
                surplus_batches.append({**b, "avail_for_sale_l": take, "rec_price_l": 10.00})
                acc_s = round(acc_s + take, 1)

    return {
        "fridge_l": fridge_l, "freezer_l": freezer_l, "gold_l": gold_l, "std_l": std_l, "low_l": low_l,
        "over_12m_batches": over_12m_b, "daily_calvings_est": daily_calvings_est,
        "new_calves_need_1st_l": new_calves_need_1st_l, "new_calves_need_rest_l": new_calves_need_rest_l,
        "old_calves_pending_24h_l": old_calves_pending_24h_l, "plan_gold_need": plan_gold_need,
        "plan_std_need": plan_std_need, "surplus_gold_l": surplus_gold_l, "surplus_std_l": surplus_std_l,
        "surplus_batches": surplus_batches,
    }

def calc_calf_energy_protein_and_checkpoints(
    bw_kg: float, colostrum_l_day: float, avg_brix: float = 24.0, barn_temp_c: float = 16.0,
) -> Dict[str, Any]:
    """Баланс обменной энергии (ОЭ, МДж/сут), сырого протеина (г/сут) и контрольные точки живой массы (NASEM 2021; РВРК Lin et al. 2020)."""
    bw = max(25.0, float(bw_kg))
    nut = estimate_colostrum_nutrition(avg_brix)
    cold_deg = max(0.0, 15.0 - float(barn_temp_c))
    me_maint_mj = round(0.42 * (bw ** 0.75) + 0.045 * cold_deg * (bw ** 0.75), 2)
    me_intake_mj = round(float(colostrum_l_day) * nut["me_mj_l"], 2)
    cp_intake_g = round(float(colostrum_l_day) * nut["cp_pct"] * 10.0, 0)
    cp_target_g = round(bw * 7.8, 0)
    est_adg_g = max(0, min(850, round((me_intake_mj - me_maint_mj) * 58.0, 0)))
    return {
        "me_maint_mj": me_maint_mj, "me_intake_mj": me_intake_mj,
        "me_cov_pct": round(me_intake_mj / max(0.1, me_maint_mj) * 100.0, 0),
        "cp_intake_g": cp_intake_g, "cp_target_g": cp_target_g,
        "cp_cov_pct": round(cp_intake_g / max(1.0, cp_target_g) * 100.0, 0),
        "est_adg_g": est_adg_g,
        "cp_day3_kg": round(bw + (est_adg_g * 3.0) / 1000.0, 1),
        "cp_day6_kg": round(bw + (est_adg_g * 6.0) / 1000.0, 1),
    }

def predict_transition_diarrhea_risk(transition_days: int, has_fpt: bool = False, feedings_per_day: int = 3) -> Dict[str, Any]:
    """Прогноз типа и вероятности диареи (%) при переходе с переходного молозива на молоко / ЗЦМ (Constable 2017; NASEM 2021)."""
    t_d = int(transition_days)
    base_risk = 42.0 if t_d == 0 else (24.0 if t_d == 1 else (13.0 if t_d == 2 else 7.0))
    if has_fpt:
        base_risk += 24.0
    if int(feedings_per_day) == 2:
        base_risk += 8.0
    prob_pct = min(88.0, round(base_risk, 0))
    if t_d == 0:
        d_type = "Алиментарная осмотическая и ферментативная диарея (высокий риск)"
        reason = "Резкий скачок осмоляльности (420 → 290 мОсм/кг) и смена казеиново-ферментного профиля сычуга вызывают приток воды в просвет тонкого кишечника (Constable et al., 2017; NASEM, 2021)."
    elif t_d < 3:
        d_type = "Умеренный риск осмотической диспепсии (сокращённый переход)"
        reason = "Частичная адаптация лактазы и протеаз сычуга; рекомендуется полный 3-дневный плавный перевод (66% → 33% → 0%)."
    else:
        d_type = "Физиологическая норма (минимальный фоновый риск)"
        reason = "Плавный 3-дневный градиент (66% → 33% → 0%) при 3-кратной сосковой выпойке (38,5 °C) обеспечивает полную ферментативную адаптацию ЖКТ."
    return {"prob_pct": prob_pct, "diarrhea_type": d_type, "reason": reason}

def update_colostrum_batch_fields(batch_id: str, cow_id: str, brix_pct: float, vol_left_l: float, storage_place: str, shelf_cell: str) -> None:
    igg_gl, grade = evaluate_colostrum_brix(brix_pct, True)
    conn = _get_conn()
    try:
        conn.execute(
            "UPDATE colostrum_batches SET cow_id=?, brix_pct=?, igg_gl=?, quality_grade=?, volume_left_l=?, storage_place=?, shelf_cell=? WHERE batch_id=?",
            (cow_id, float(brix_pct), igg_gl, grade, float(vol_left_l), storage_place, shelf_cell, batch_id),
        )
        conn.commit()
    finally:
        conn.close()

def delete_colostrum_batch(batch_id: str) -> None:
    conn = _get_conn()
    try:
        conn.execute("DELETE FROM colostrum_batches WHERE batch_id = ?", (batch_id,))
        conn.commit()
    finally:
        conn.close()

def delete_container_stock(cont_id: str) -> None:
    conn = _get_conn()
    try:
        conn.execute("DELETE FROM colostrum_containers WHERE cont_id = ?", (cont_id,))
        conn.commit()
    finally:
        conn.close()

def delete_newborn_calf(calf_id: str) -> None:
    conn = _get_conn()
    try:
        conn.execute("DELETE FROM feeding_steps WHERE calf_id = ?", (calf_id,))
        conn.execute("DELETE FROM newborn_calves WHERE calf_id = ?", (calf_id,))
        conn.commit()
    finally:
        conn.close()