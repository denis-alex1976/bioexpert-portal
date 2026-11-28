import json
from pathlib import Path
import streamlit as st
from typing import Any, Dict, List, Optional

INGREDIENTS_DB_PATH = Path("zcm_ingredients_db.json")
RECIPES_DB_PATH = Path("zcm_recipes_db.json")


def _cur_auth() -> tuple[str, str]:
    u = st.session_state.get("auth_user") or {}
    return str(u.get("username") or "superadmin"), str(u.get("role") or "user")


def _stamp_owner(rec: Dict[str, Any]) -> Dict[str, Any]:
    uname, role = _cur_auth()
    out = dict(rec)
    out["created_by"] = uname
    out["is_global"] = role in ("superadmin", "admin")
    return out


def _filter_visible(raw_dict: Dict[str, Dict[str, Any]], builtin_keys: set[str] | None = None) -> Dict[str, Dict[str, Any]]:
    uname, role = _cur_auth()
    b_keys = builtin_keys or set()
    out: Dict[str, Dict[str, Any]] = {}
    for k, v in raw_dict.items():
        if not isinstance(v, dict):
            continue
        owner = v.get("created_by") or "superadmin"
        is_glob = bool(v.get("is_global", True)) if (k in b_keys or "created_by" not in v) else bool(v.get("is_global", False))
        item = {**v, "created_by": owner, "is_global": is_glob}
        if role == "superadmin" or is_glob or owner == uname:
            out[k] = item
    return out


def can_delete_record(rec: Dict[str, Any], is_builtin: bool = False) -> bool:
    if is_builtin:
        return False
    uname, role = _cur_auth()
    if role == "superadmin":
        return True
    owner = rec.get("created_by") or "superadmin"
    return owner == uname

DEFAULT_INGREDIENTS: Dict[str, Dict[str, Any]] = {
    "Молоко сухое обезжиренное (СОМ)": {
        "cp": 34.0, "fat": 1.0, "lactose": 52.0, "ash": 8.0, "dm": 96.0,
        "dig_1_14": 0.96, "dig_15_30": 0.98, "dig_31_plus": 0.98, "osm_f": 1.00,
        "note": "Эталонный казеиновый белок, отлично створаживается в сычуге с 1-го дня.",
    },
    "Молочная сыворотка подсырная сухая": {
        "cp": 12.0, "fat": 1.2, "lactose": 73.0, "ash": 8.5, "dm": 96.0,
        "dig_1_14": 0.94, "dig_15_30": 0.96, "dig_31_plus": 0.97, "osm_f": 1.12,
        "note": "Высокоусвояемые сывороточные белки и лактоза, повышенная зольность слегка поднимает осмоляльность.",
    },
    "Сыворотка деминерализованная (D70/D90)": {
        "cp": 13.0, "fat": 1.0, "lactose": 80.0, "ash": 2.0, "dm": 96.5,
        "dig_1_14": 0.95, "dig_15_30": 0.97, "dig_31_plus": 0.98, "osm_f": 0.90,
        "note": "Минимум солей — снижает осмотическую нагрузку, оптимально до 14 дней и при диарее.",
    },
    "Концентрат сывороточного белка (WPC-80)": {
        "cp": 80.0, "fat": 5.0, "lactose": 6.0, "ash": 4.0, "dm": 96.0,
        "dig_1_14": 0.96, "dig_15_30": 0.98, "dig_31_plus": 0.98, "osm_f": 0.95,
        "note": "Концентрированный молочный белок с иммуноглобулинами и высокой биодоступностью.",
    },
    "Молочно-жировой концентрат (пальмовое и кокосовое масло)": {
        "cp": 7.0, "fat": 50.0, "lactose": 34.0, "ash": 5.0, "dm": 96.5,
        "dig_1_14": 0.92, "dig_15_30": 0.95, "dig_31_plus": 0.96, "osm_f": 1.02,
        "note": "Гомогенизированная жировая основа с лецитином, высокая переваримость липазами телёнка.",
    },
    "Соевая мука полножирная термообработанная": {
        "cp": 38.0, "fat": 19.0, "lactose": 12.0, "ash": 5.5, "dm": 93.0,
        "dig_1_14": 0.65, "dig_15_30": 0.78, "dig_31_plus": 0.87, "osm_f": 1.14,
        "note": "Содержит олигосахариды и остаточные антипитательные факторы — рекомендуется старше 21 дня (до 15–20%).",
    },
    "Концентрат соевого белка (SPC, ферментированный)": {
        "cp": 65.0, "fat": 1.5, "lactose": 14.0, "ash": 6.0, "dm": 94.0,
        "dig_1_14": 0.78, "dig_15_30": 0.87, "dig_31_plus": 0.93, "osm_f": 1.06,
        "note": "Очищен от олигосахаридов, допустим в умеренной доле с 14–15 дня жизни.",
    },
    "Гидролизат пшеничного белка": {
        "cp": 80.0, "fat": 2.0, "lactose": 8.0, "ash": 4.0, "dm": 95.0,
        "dig_1_14": 0.83, "dig_15_30": 0.90, "dig_31_plus": 0.94, "osm_f": 1.15,
        "note": "Растворимые пептиды пшеницы; не створаживаются, слегка повышают осмоляльность.",
    },
    "Льняной жмых (микронизированный)": {
        "cp": 33.0, "fat": 10.0, "lactose": 15.0, "ash": 6.0, "dm": 92.0,
        "dig_1_14": 0.62, "dig_15_30": 0.76, "dig_31_plus": 0.86, "osm_f": 1.10,
        "note": "Источник омега-3 и слизей (защита слизистой ЖКТ), но низкая переваримость белка до 3 недель.",
    },
    "Премикс витаминно-минеральный + пробиотик": {
        "cp": 5.0, "fat": 1.0, "lactose": 40.0, "ash": 45.0, "dm": 96.0,
        "dig_1_14": 0.90, "dig_15_30": 0.90, "dig_31_plus": 0.90, "osm_f": 1.25,
        "note": "Обеспечивает витамины A, D3, E, микроэлементы и стабилизирует микрофлору кишечника.",
    },
}
RAW_MATERIAL_CLASSES: Dict[str, Dict[str, Any]] = {
    "Молочные продукты (СОМ, сыворотка, WPC)": {
        "cp": 24.0, "fat": 1.5, "lactose": 58.0, "ash": 7.5, "dm": 96.0,
        "dig_1_14": 0.95, "dig_15_30": 0.97, "dig_31_plus": 0.98, "osm_f": 1.04,
        "note": "Высокоусвояемое молочное сырьё; коэффициенты рассчитаны по классу молочных белков.",
    },
    "Деминерализованные молочные продукты (D70/D90)": {
        "cp": 13.0, "fat": 1.0, "lactose": 80.0, "ash": 2.0, "dm": 96.5,
        "dig_1_14": 0.95, "dig_15_30": 0.97, "dig_31_plus": 0.98, "osm_f": 0.90,
        "note": "Низкая зольность и минимальная осмотическая нагрузка; коэффициенты назначены автоматически.",
    },
    "Молочно-жировые концентраты и эмульгированные масла": {
        "cp": 7.0, "fat": 50.0, "lactose": 34.0, "ash": 5.0, "dm": 96.5,
        "dig_1_14": 0.92, "dig_15_30": 0.95, "dig_31_plus": 0.96, "osm_f": 1.02,
        "note": "Гомогенизированный жировой концентрат; высокая переваримость липазами с 1-го дня.",
    },
    "Соевые белки (мука, концентрат SPC, изолят SPI)": {
        "cp": 48.0, "fat": 8.0, "lactose": 13.0, "ash": 6.0, "dm": 93.5,
        "dig_1_14": 0.72, "dig_15_30": 0.84, "dig_31_plus": 0.91, "osm_f": 1.10,
        "note": "Растительный соевый белок: пониженная активность протеаз у телят до 14–21 дня.",
    },
    "Зерновые гидролизаты и глютен (пшеница, кукуруза)": {
        "cp": 75.0, "fat": 2.0, "lactose": 8.0, "ash": 4.0, "dm": 95.0,
        "dig_1_14": 0.82, "dig_15_30": 0.89, "dig_31_plus": 0.94, "osm_f": 1.15,
        "note": "Растворимые пептиды злаков; не створаживаются в сычуге и слегка повышают осмоляльность.",
    },
    "Масличные жмыхи и шроты (льняной, рапсовый, подсолнечный)": {
        "cp": 34.0, "fat": 9.0, "lactose": 14.0, "ash": 6.5, "dm": 92.0,
        "dig_1_14": 0.62, "dig_15_30": 0.76, "dig_31_plus": 0.86, "osm_f": 1.12,
        "note": "Клетчатка и растительный белок: рекомендуется вводить в ЗЦМ для телят старше 21 дня.",
    },
    "Минерально-витаминные добавки, соли и премиксы": {
        "cp": 5.0, "fat": 1.0, "lactose": 35.0, "ash": 50.0, "dm": 96.0,
        "dig_1_14": 0.90, "dig_15_30": 0.90, "dig_31_plus": 0.90, "osm_f": 1.28,
        "note": "Высокая ионная активность минеральной фракции учтена в осмотическом коэффициенте.",
    },
}

def _load_all_ing_raw() -> Dict[str, Dict[str, Any]]:
    if not INGREDIENTS_DB_PATH.exists():
        INGREDIENTS_DB_PATH.write_text(json.dumps(DEFAULT_INGREDIENTS, ensure_ascii=False, indent=2), encoding="utf-8")
        return dict(DEFAULT_INGREDIENTS)
    return json.loads(INGREDIENTS_DB_PATH.read_text(encoding="utf-8"))

def load_ingredients_db() -> Dict[str, Dict[str, Any]]:
    return _filter_visible(_load_all_ing_raw(), set(DEFAULT_INGREDIENTS.keys()))

def save_ingredient_item(name: str, item: Dict[str, Any]) -> None:
    db = _load_all_ing_raw()
    db[name] = _stamp_owner(item)
    INGREDIENTS_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")

def _load_all_rec_raw() -> Dict[str, Dict[str, Any]]:
    if not RECIPES_DB_PATH.exists():
        return {}
    return json.loads(RECIPES_DB_PATH.read_text(encoding="utf-8"))

def load_saved_recipes() -> Dict[str, Dict[str, Any]]:
    return _filter_visible(_load_all_rec_raw())

def save_zcm_recipe(recipe_name: str, recipe_data: Dict[str, Any]) -> None:
    db = _load_all_rec_raw()
    db[recipe_name] = _stamp_owner(recipe_data)
    RECIPES_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")

def publish_zcm_recipe(recipe_name: str) -> bool:
    db = _load_all_rec_raw()
    if recipe_name in db:
        db[recipe_name]["is_global"] = True
        RECIPES_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    return False

def auto_build_ingredient_profile(
    name: str,
    material_class: str,
    cp: Optional[float] = None,
    fat: Optional[float] = None,
    lactose: Optional[float] = None,
    ash: Optional[float] = None,
    dm: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Автоматически рассчитывает переваримость по возрасту и осмотический коэффициент по классу сырья.
    Если какие-либо показатели состава не указаны (None), подставляет значения класса и формирует примечание.
    """
    cls_ref = RAW_MATERIAL_CLASSES[material_class]
    auto_fields: List[str] = []

    def resolve_val(val: Optional[float], key: str, label: str) -> float:
        if val is None or val < 0:
            auto_fields.append(f"{label}={cls_ref[key]}%")
            return float(cls_ref[key])
        return float(val)

    cp_v = resolve_val(cp, "cp", "Белок")
    fat_v = resolve_val(fat, "fat", "Жир")
    lact_v = resolve_val(lactose, "lactose", "Лактоза")
    ash_v = resolve_val(ash, "ash", "Зола")
    dm_v = resolve_val(dm, "dm", "СВ")

    osm_f = round(cls_ref["osm_f"] + (ash_v - cls_ref["ash"]) * 0.008 + (lact_v - cls_ref["lactose"]) * 0.002, 3)
    osm_f = max(0.85, min(1.45, osm_f))

    auto_note = (
        f" [Авто-подстановка по классу «{material_class}»: {', '.join(auto_fields)}; "
        f"переваримость по возрасту и осмо-коэф. {osm_f} рассчитаны автоматически]"
        if auto_fields
        else f" [Переваримость по возрасту и осмо-коэф. {osm_f} рассчитаны автоматически по классу «{material_class}»]"
    )

    return {
        "material_class": material_class,
        "cp": cp_v, "fat": fat_v, "lactose": lact_v, "ash": ash_v, "dm": dm_v,
        "dig_1_14": cls_ref["dig_1_14"],
        "dig_15_30": cls_ref["dig_15_30"],
        "dig_31_plus": cls_ref["dig_31_plus"],
        "osm_f": osm_f,
        "auto_filled_fields": auto_fields,
        "note": cls_ref["note"] + auto_note,
    }


def compute_recipe_composition(components: List[Dict[str, Any]], ing_db: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Разносит белок, жир, лактозу, золу, переваримость по возрасту и осмотический коэффициент по компонентам ЗЦМ."""
    total_share = sum(c["share_pct"] for c in components)
    if total_share <= 0:
        return {}

    cp_sum = fat_sum = lact_sum = ash_sum = dm_sum = 0.0
    d1_sum = d15_sum = d31_sum = osm_sum = 0.0
    notes, prot_bd, fat_bd = [], [], []

    for c in components:
        w = c["share_pct"] / total_share
        meta = ing_db[c["name"]]
        cp_part, fat_part = meta["cp"] * w, meta["fat"] * w
        cp_sum += cp_part
        fat_sum += fat_part
        lact_sum += meta["lactose"] * w
        ash_sum += meta["ash"] * w
        dm_sum += meta["dm"] * w

        d1_sum += meta["dig_1_14"] * cp_part
        d15_sum += meta["dig_15_30"] * cp_part
        d31_sum += meta["dig_31_plus"] * cp_part
        osm_sum += meta["osm_f"] * w

        if cp_part > 0.1:
            prot_bd.append((c["name"], cp_part))
        if fat_part > 0.1:
            fat_bd.append((c["name"], fat_part))
        if c["share_pct"] >= 5.0:
            notes.append(f"• <b>{c['name']} ({c['share_pct']:.0f}%)</b>: {meta['note']}")

    return {
        "cp_pct": round(cp_sum, 2),
        "fat_pct": round(fat_sum, 2),
        "lactose_pct": round(lact_sum, 2),
        "ash_pct": round(ash_sum, 2),
        "dm_pct": round(dm_sum, 2),
        "dig_1_14": round(d1_sum / cp_sum, 3) if cp_sum > 0 else 0.90,
        "dig_15_30": round(d15_sum / cp_sum, 3) if cp_sum > 0 else 0.92,
        "dig_31_plus": round(d31_sum / cp_sum, 3) if cp_sum > 0 else 0.94,
        "osm_factor": round(osm_sum, 3),
        "protein_breakdown_str": ", ".join(f"{n} ({v / cp_sum * 100:.1f}% от всего белка)" for n, v in prot_bd) if cp_sum > 0 else "—",
        "fat_breakdown_str": ", ".join(f"{n} ({v / fat_sum * 100:.1f}% от всего жира)" for n, v in fat_bd) if fat_sum > 0 else "—",
        "summary_notes": "<br>".join(notes),
    }

def delete_zcm_recipe(recipe_name: str) -> bool:
    db = _load_all_rec_raw()
    if recipe_name in db and can_delete_record(db[recipe_name], is_builtin=False):
        del db[recipe_name]
        RECIPES_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    return False


def delete_ingredient_item(ing_name: str) -> bool:
    if ing_name in DEFAULT_INGREDIENTS:
        return False
    db = _load_all_ing_raw()
    if ing_name in db and can_delete_record(db[ing_name], is_builtin=False):
        del db[ing_name]
        INGREDIENTS_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    return False


STARTER_ING_DB_PATH = Path("starter_ingredients_db.json")
STARTER_REC_DB_PATH = Path("starter_recipes_db.json")
ELEC_REC_DB_PATH = Path("electrolytes_db.json")

DEFAULT_STARTER_INGREDIENTS: Dict[str, Dict[str, Any]] = {
    "Кукуруза экструдированная (хлопья)": {"cp": 9.0, "fat": 4.0, "fiber": 2.2, "starch": 68.0, "me": 13.6, "dig_1_14": 0.72, "dig_15_30": 0.88, "dig_31_plus": 0.95, "note": "Быстродоступный желатинизированный крахмал — стимулирует рост сосочков рубца."},
    "Ячмень дробленый / плющеный": {"cp": 11.5, "fat": 2.2, "fiber": 5.0, "starch": 56.0, "me": 12.4, "dig_1_14": 0.65, "dig_15_30": 0.82, "dig_31_plus": 0.91, "note": "Умеренная скорость ферментации крахмала, снижает риск ацидоза рубца."},
    "Шрот соевый тостированный (46% СП)": {"cp": 46.0, "fat": 1.8, "fiber": 6.0, "starch": 6.0, "me": 12.8, "dig_1_14": 0.74, "dig_15_30": 0.86, "dig_31_plus": 0.93, "note": "Основной источник протеина престартера, хорошо усваивается с 14–18 дня."},
    "Жмых рапсовый / подсолнечный": {"cp": 34.0, "fat": 8.5, "fiber": 14.5, "starch": 5.0, "me": 11.2, "dig_1_14": 0.58, "dig_15_30": 0.74, "dig_31_plus": 0.84, "note": "Повышенная доля сырой клетчатки — оптимально вводить старше 25–30 дней."},
    "Отруби пшеничные / свекловичный жом": {"cp": 14.0, "fat": 3.5, "fiber": 13.0, "starch": 18.0, "me": 10.2, "dig_1_14": 0.52, "dig_15_30": 0.68, "dig_31_plus": 0.80, "note": "Структурная клетчатка для моторики рубца, но в избытке снижает энергетическую плотность."},
    "Премикс + буфер (бикарбонат) + пробиотик": {"cp": 4.0, "fat": 1.0, "fiber": 2.0, "starch": 10.0, "me": 6.0, "dig_1_14": 0.90, "dig_15_30": 0.90, "dig_31_plus": 0.90, "note": "Стабилизирует pH рубца и предотвращает субклинический ацидоз."},
}


def _load_all_st_ing_raw() -> Dict[str, Dict[str, Any]]:
    if not STARTER_ING_DB_PATH.exists():
        STARTER_ING_DB_PATH.write_text(json.dumps(DEFAULT_STARTER_INGREDIENTS, ensure_ascii=False, indent=2), encoding="utf-8")
        return dict(DEFAULT_STARTER_INGREDIENTS)
    return json.loads(STARTER_ING_DB_PATH.read_text(encoding="utf-8"))


def load_starter_ingredients() -> Dict[str, Dict[str, Any]]:
    return _filter_visible(_load_all_st_ing_raw(), set(DEFAULT_STARTER_INGREDIENTS.keys()))


def save_starter_ingredient(name: str, item: Dict[str, Any]) -> None:
    db = _load_all_st_ing_raw()
    db[name] = _stamp_owner(item)
    STARTER_ING_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")


def delete_starter_ingredient(name: str) -> bool:
    if name in DEFAULT_STARTER_INGREDIENTS:
        return False
    db = _load_all_st_ing_raw()
    if name in db and can_delete_record(db[name], is_builtin=False):
        del db[name]
        STARTER_ING_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    return False


def _load_all_st_rec_raw() -> Dict[str, Dict[str, Any]]:
    return json.loads(STARTER_REC_DB_PATH.read_text(encoding="utf-8")) if STARTER_REC_DB_PATH.exists() else {}


def load_saved_starters() -> Dict[str, Dict[str, Any]]:
    return _filter_visible(_load_all_st_rec_raw())


def save_starter_recipe(name: str, data: Dict[str, Any]) -> None:
    db = _load_all_st_rec_raw()
    db[name] = _stamp_owner(data)
    STARTER_REC_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")


def delete_starter_recipe(name: str) -> bool:
    db = _load_all_st_rec_raw()
    if name in db and can_delete_record(db[name], is_builtin=False):
        del db[name]
        STARTER_REC_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    return False


def compute_starter_composition(components: List[Dict[str, Any]], st_db: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    tot = sum(c["share_pct"] for c in components)
    if tot <= 0:
        return {}
    cp = fat = fib = me = d1 = d15 = d31 = 0.0
    notes = []
    for c in components:
        w = c["share_pct"] / tot
        m = st_db[c["name"]]
        cp += m["cp"] * w
        fat += m["fat"] * w
        fib += m["fiber"] * w
        me += m["me"] * w
        d1 += m["dig_1_14"] * w
        d15 += m["dig_15_30"] * w
        d31 += m["dig_31_plus"] * w
        if c["share_pct"] >= 5.0:
            notes.append(f"• <b>{c['name']} ({c['share_pct']:.0f}%)</b>: {m['note']}")
    return {
        "cp_pct": round(cp, 2), "fat_pct": round(fat, 2), "fiber_pct": round(fib, 2),
        "me_mj_kg": round(me, 2), "dig_1_14": round(d1, 3), "dig_15_30": round(d15, 3), "dig_31_plus": round(d31, 3),
        "summary_notes": "<br>".join(notes), "components": components,
    }


def _load_all_el_raw() -> Dict[str, Dict[str, Any]]:
    return json.loads(ELEC_REC_DB_PATH.read_text(encoding="utf-8")) if ELEC_REC_DB_PATH.exists() else {}


def load_saved_electrolytes() -> Dict[str, Dict[str, Any]]:
    return _filter_visible(_load_all_el_raw())


def save_electrolyte_recipe(name: str, data: Dict[str, Any]) -> None:
    db = _load_all_el_raw()
    db[name] = _stamp_owner(data)
    ELEC_REC_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")


def delete_electrolyte_recipe(name: str) -> bool:
    db = _load_all_el_raw()
    if name in db and can_delete_record(db[name], is_builtin=False):
        del db[name]
        ELEC_REC_DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    return False