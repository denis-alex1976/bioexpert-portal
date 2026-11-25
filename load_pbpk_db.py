import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class FoodAnimalPBPKDatabase:
    """
    Загрузчик, валидатор, экспортёр (DataFrame/CSV) и генератор PBPK-моделей (SciPy)
    с поддержкой IV, IM/SC и PO введения и расчётом периода ожидания (Withdrawal Time, MRL)
    для базы данных Lin et al. (2020) Part I: Cattle & Swine (s001-s018 + MASTER_FILE).
    """

    def __init__(self, data_dir: str = "."):
        self.data_dir = Path(data_dir)
        self.master_path = self.data_dir / "JVP-43-385_MASTER_cattle_swine_pbpk.jsonl"
        self.master_records: List[Dict[str, Any]] = []
        self.registry: Dict[str, Dict[str, Any]] = {}
        self.summary_tables: Dict[str, Dict[str, Any]] = {}
        self.audit_warnings: List[Dict[str, Any]] = []
        self.files_data: Dict[str, List[Dict[str, Any]]] = {}

    def _read_jsonl(self, filepath: Path) -> List[Dict[str, Any]]:
        records = []
        with filepath.open("r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError as e:
                    raise ValueError(f"Ошибка JSON в {filepath.name}, строка {line_num}: {e}")
        return records

    def load_master(self) -> None:
        """Загружает MASTER_FILE и индексирует реестр файлов, сводки и предупреждения."""
        if not self.master_path.exists():
            raise FileNotFoundError(f"Не найден мастер-файл: {self.master_path}")

        self.master_records = self._read_jsonl(self.master_path)
        for rec in self.master_records:
            rtype = rec.get("type")
            if rtype == "file_registry":
                self.registry[rec["file_id"]] = rec
            elif rtype == "pbpk_summary_table":
                self.summary_tables[rec["id"]] = rec
            elif rtype == "master_audit_warnings":
                self.audit_warnings = rec.get("notes", [])

    def load_all_files(self, strict: bool = False) -> Dict[str, int]:
        """Загружает все 18 JSONL-файлов из реестра MASTER_FILE и проверяет их целостность."""
        if not self.registry:
            self.load_master()

        stats = {}
        for file_id, meta in sorted(self.registry.items()):
            jsonl_path = self.data_dir / meta["jsonl_file"]
            if not jsonl_path.exists():
                msg = f"[{file_id}] Файл отсутствует: {jsonl_path.name}"
                if strict:
                    raise FileNotFoundError(msg)
                print(f"ПРЕДУПРЕЖДЕНИЕ: {msg}")
                continue

            records = self._read_jsonl(jsonl_path)
            self.files_data[file_id] = records
            stats[file_id] = len(records)

            last_rec = records[-1] if records else {}
            if last_rec.get("type") != "session_state" or last_rec.get("file_status") != "completed":
                print(f"ВНИМАНИЕ [{file_id}]: последний маркер не является completed session_state!")

        return stats

    def get_pbpk_profile(self, profile_id: str) -> Dict[str, Any]:
        """Возвращает готовый профиль параметров (взрослый КРС, дойная корова, телята, свиньи)."""
        if not self.summary_tables:
            self.load_master()

        # Динамический профиль дойной коровы на базе взрослого КРС + данные лактации из s001/s002
        if profile_id == "pbpk_cattle_dairy_lactating" and "pbpk_cattle_dairy_lactating" not in self.summary_tables:
            base = json.loads(json.dumps(self.summary_tables["pbpk_cattle_adult_all"]))
            base["id"] = "pbpk_cattle_dairy_lactating"
            base["class"] = "dairy_lactating"
            base["systemic"]["BW_kg"] = {"mean": 580.0, "sd": 75.0, "n": 1176}
            base["tissue_volume_pct_BW"]["Mammary_Gland"] = 3.18
            base["tissue_volume_pct_BW"]["Rest_of_Body"] = round(base["tissue_volume_pct_BW"]["Rest_of_Body"] - 3.18, 2)
            self.summary_tables["pbpk_cattle_dairy_lactating"] = base

        # Подключаем региональный кровоток телят (%CO) из s008, если ещё не добавлен
        if profile_id == "pbpk_cattle_calves" and "blood_flow_pct_CO" not in self.summary_tables["pbpk_cattle_calves"]:
            self.summary_tables["pbpk_cattle_calves"]["blood_flow_pct_CO"] = {
                "Brain": 2.15,
                "Heart": 4.20,
                "Kidneys": 11.80,
                "Liver": 34.50,
                "Muscle": 24.00,
                "GI_Tract": 23.80,
                "Spleen": 2.40,
            }

        if profile_id not in self.summary_tables:
            raise KeyError(f"Профиль '{profile_id}' не найден. Доступны: {list(self.summary_tables.keys())}")
        return self.summary_tables[profile_id]

    def calculate_organ_volume_L(
        self,
        profile_id: str,
        organ: str,
        body_weight_kg: float,
        use_market_swine: bool = False,
        tissue_density_kg_L: float = 1.0,
    ) -> float:
        """Рассчитывает абсолютный объём органа (в л) для заданной массы тела (кг)."""
        profile = self.get_pbpk_profile(profile_id)
        if profile_id == "pbpk_swine_all_and_market" and use_market_swine:
            vol_dict = profile.get("tissue_volume_market_pct_BW", {})
        else:
            vol_dict = profile.get("tissue_volume_pct_BW") or profile.get("tissue_volume_all_pct_BW", {})

        if organ not in vol_dict:
            raise KeyError(f"Орган '{organ}' не найден в '{profile_id}'. Доступны: {list(vol_dict.keys())}")

        return (body_weight_kg * (vol_dict[organ] / 100.0)) / tissue_density_kg_L

    def calculate_organ_blood_flow_L_h(
        self,
        profile_id: str,
        organ: str,
        body_weight_kg: float,
        custom_co_L_h_kg: Optional[float] = None,
    ) -> float:
        """Рассчитывает абсолютный кровоток через орган (в л/ч) для заданной массы тела (кг)."""
        profile = self.get_pbpk_profile(profile_id)
        co_lhkg = custom_co_L_h_kg or profile["systemic"]["Cardiac_Output_L_h_kg"]["mean"]
        total_co_lh = co_lhkg * body_weight_kg

        if "blood_flow_L_h_kg_and_pct_CO" in profile:
            bf_map = profile["blood_flow_L_h_kg_and_pct_CO"]
            if organ not in bf_map:
                raise KeyError(f"Орган '{organ}' не найден в '{profile_id}'. Доступны: {list(bf_map.keys())}")
            if bf_map[organ]["pct_CO"] is not None:
                return total_co_lh * (bf_map[organ]["pct_CO"] / 100.0)
            return bf_map[organ]["Lhkg"] * body_weight_kg

        if "blood_flow_pct_CO" in profile:
            bf_map = profile["blood_flow_pct_CO"]
            if organ == "Liver" and "Liver" not in bf_map:
                liver_pct = bf_map.get("Hepatic_Artery", 0.0) + bf_map.get("Portal_Vein", 0.0)
                return total_co_lh * (liver_pct / 100.0)
            if organ not in bf_map:
                raise KeyError(f"Орган '{organ}' не найден в '{profile_id}'. Доступны: {list(bf_map.keys())}")
            return total_co_lh * (bf_map[organ] / 100.0)

        raise ValueError(f"В профиле '{profile_id}' нет сводной таблицы кровотока (см. s008 для телят).")

    # =========================================================================
    # МОДУЛЬ 1: ЭКСПОРТ В ПЛОСКУЮ ТАБЛИЦУ / PANDAS DATAFRAME / CSV
    # =========================================================================

    def to_flat_rows(self) -> List[Dict[str, Any]]:
        """Преобразует сводные PBPK-таблицы из MASTER_FILE в список плоских словарей."""
        if not self.summary_tables:
            self.load_master()

        rows: List[Dict[str, Any]] = []
        for profile_id, prof in self.summary_tables.items():
            species = prof.get("species")
            animal_class = prof.get("class")

            for param, stats in prof.get("systemic", {}).items():
                rows.append({
                    "profile_id": profile_id,
                    "species": species,
                    "class": animal_class,
                    "category": "systemic",
                    "compartment": param,
                    "value": stats.get("mean"),
                    "sd": stats.get("sd"),
                    "n": stats.get("n"),
                    "unit": "kg" if "kg" in param and "L_h" not in param else ("L/h/kg" if "L_h_kg" in param else "%"),
                })

            for key_name, cat_label in [
                ("tissue_volume_pct_BW", "tissue_volume"),
                ("tissue_volume_all_pct_BW", "tissue_volume_all"),
                ("tissue_volume_market_pct_BW", "tissue_volume_market"),
            ]:
                for organ, val in prof.get(key_name, {}).items():
                    rows.append({
                        "profile_id": profile_id,
                        "species": species,
                        "class": animal_class,
                        "category": cat_label,
                        "compartment": organ,
                        "value": val,
                        "sd": None,
                        "n": None,
                        "unit": "%BW",
                    })

            for organ, bf_val in prof.get("blood_flow_L_h_kg_and_pct_CO", {}).items():
                rows.append({
                    "profile_id": profile_id,
                    "species": species,
                    "class": animal_class,
                    "category": "blood_flow_pct_CO",
                    "compartment": organ,
                    "value": bf_val.get("pct_CO") if bf_val.get("pct_CO") is not None else bf_val.get("Lhkg"),
                    "sd": None,
                    "n": None,
                    "unit": "%CO" if bf_val.get("pct_CO") is not None else "L/h/kg",
                })

            for organ, pct_val in prof.get("blood_flow_pct_CO", {}).items():
                rows.append({
                    "profile_id": profile_id,
                    "species": species,
                    "class": animal_class,
                    "category": "blood_flow_pct_CO",
                    "compartment": organ,
                    "value": pct_val,
                    "sd": None,
                    "n": None,
                    "unit": "%CO",
                })

        return rows

    def export_to_csv(self, output_filepath: str) -> Path:
        """Экспортирует плоскую таблицу сводных параметров в CSV-файл."""
        rows = self.to_flat_rows()
        out_path = Path(output_filepath)
        fieldnames = ["profile_id", "species", "class", "category", "compartment", "value", "sd", "n", "unit"]
        with out_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        return out_path

    def to_pandas_dataframe(self):
        """Возвращает pandas.DataFrame со всеми сводными параметрами."""
        try:
            import pandas as pd
        except ImportError as e:
            raise ImportError("Для вызова to_pandas_dataframe() установите pandas: pip install pandas") from e
        return pd.DataFrame(self.to_flat_rows())

    # =========================================================================
    # МОДУЛЬ 2: ГЕНЕРАТОР МНОГОКАМЕРНОЙ PBPK-МОДЕЛИ (IV, IM/SC, PO) И РАСЧЁТ MRL
    # =========================================================================

    def build_pbpk_model(
        self,
        profile_id: str,
        body_weight_kg: float,
        compartments: List[str],
        kp_dict: Dict[str, float],
        cl_hepatic_L_h: float = 0.0,
        cl_renal_L_h: float = 0.0,
        ka_hr: float = 0.0,
        bioavailability: float = 1.0,
        use_market_swine: bool = False,
        milk_yield_L_day: float = 0.0,
        milk_to_plasma_ratio: float = 1.0,
    ) -> Dict[str, Any]:
        """
        Собирает многокамерную PBPK-модель с камерой депо (IV, IM/SC, PO)
        и опциональной экскрецией с молоком (для дойных коров при milk_yield_L_day > 0).
        """
        profile = self.get_pbpk_profile(profile_id)
        co_lhkg = profile["systemic"]["Cardiac_Output_L_h_kg"]["mean"]
        q_cardiac = co_lhkg * body_weight_kg

        vol_avail = profile.get("tissue_volume_market_pct_BW") if (profile_id == "pbpk_swine_all_and_market" and use_market_swine) else (
            profile.get("tissue_volume_pct_BW") or profile.get("tissue_volume_all_pct_BW", {})
        )

        # Оставляем только те органы, которые реально есть в выбранном профиле вида
        comp_list = [c for c in compartments if c in vol_avail]
        if "Liver" not in comp_list:
            comp_list.insert(0, "Liver")

        is_lactating = (profile_id == "pbpk_cattle_dairy_lactating" and milk_yield_L_day > 0.0)
        if is_lactating and "Mammary_Gland" not in comp_list:
            comp_list.append("Mammary_Gland")

        v_blood = self.calculate_organ_volume_L(profile_id, "Blood", body_weight_kg, use_market_swine)
        volumes: Dict[str, float] = {"Blood": v_blood}
        flows: Dict[str, float] = {}

        for comp in comp_list:
            if comp in ("Depot", "Blood", "Rest_of_Body"):
                continue
            volumes[comp] = self.calculate_organ_volume_L(profile_id, comp, body_weight_kg, use_market_swine)
            flow_key = "Liver_total" if (comp == "Liver" and profile_id in ("pbpk_cattle_adult_all", "pbpk_cattle_dairy_lactating")) else comp
            flows[comp] = self.calculate_organ_blood_flow_L_h(profile_id, flow_key, body_weight_kg)

        v_used = sum(volumes.values())
        q_used = sum(flows.values())
        if v_used >= body_weight_kg:
            raise ValueError(f"Сумма объёмов органов ({v_used:.2f} л) >= массы тела ({body_weight_kg} кг).")
        if q_used >= q_cardiac:
            raise ValueError(f"Сумма кровотоков органов ({q_used:.2f} л/ч) >= СВ ({q_cardiac:.2f} л/ч).")

        volumes["Rest_of_Body"] = body_weight_kg - v_used
        flows["Rest_of_Body"] = q_cardiac - q_used

        active_tissues = [c for c in comp_list if c not in ("Depot", "Blood", "Rest_of_Body")] + ["Rest_of_Body"]
        state_names = ["Depot", "Blood"] + active_tissues
        liver_idx = state_names.index("Liver")
        kp_full = {t: kp_dict.get(t, 1.0) for t in active_tissues}

        # Клиренс выведения с молоком (л/ч) = (суточный удой / 24) * отношение молоко/плазма
        cl_milk_L_h = (milk_yield_L_day / 24.0) * milk_to_plasma_ratio if is_lactating else 0.0

        def make_ode_rhs(route: str):
            def ode_rhs(t: float, y: List[float]) -> List[float]:
                a_depot = y[0]
                a_blood = y[1]
                c_blood = a_blood / volumes["Blood"]

                abs_rate = ka_hr * a_depot if (ka_hr > 0.0 and a_depot > 0.0) else 0.0
                da_depot_dt = -abs_rate

                da_blood_dt = -q_cardiac * c_blood
                if route in ("IM", "SC"):
                    da_blood_dt += abs_rate * bioavailability

                d_tissues_dt = []
                for idx, tissue in enumerate(active_tissues, start=2):
                    a_tis = y[idx]
                    c_tis = a_tis / volumes[tissue]
                    c_ven = c_tis / kp_full[tissue]
                    q_tis = flows[tissue]

                    da_tis_dt = q_tis * (c_blood - c_ven)

                    if route == "PO" and idx == liver_idx:
                        da_tis_dt += abs_rate * bioavailability

                    if tissue == "Liver" and cl_hepatic_L_h > 0.0:
                        da_tis_dt -= cl_hepatic_L_h * c_ven
                    if tissue == "Kidneys" and cl_renal_L_h > 0.0:
                        da_tis_dt -= cl_renal_L_h * c_ven
                    if tissue == "Mammary_Gland" and cl_milk_L_h > 0.0:
                        da_tis_dt -= cl_milk_L_h * c_ven

                    d_tissues_dt.append(da_tis_dt)
                    da_blood_dt += q_tis * c_ven

                return [da_depot_dt, da_blood_dt] + d_tissues_dt

            return ode_rhs

        return {
            "profile_id": profile_id,
            "body_weight_kg": body_weight_kg,
            "cardiac_output_L_h": q_cardiac,
            "state_names": state_names,
            "volumes_L": volumes,
            "flows_L_h": flows,
            "kp": kp_full,
            "ka_hr": ka_hr,
            "bioavailability": bioavailability,
            "milk_yield_L_day": milk_yield_L_day,
            "milk_to_plasma_ratio": milk_to_plasma_ratio,
            "make_ode_rhs": make_ode_rhs,
        }

    def simulate_dosing(
        self,
        model: Dict[str, Any],
        dose_mg_kg: float,
        route: str = "IV",
        t_span_hours: Tuple[float, float] = (0.0, 240.0),
        n_points: int = 1000,
    ) -> Dict[str, Any]:
        """Запускает симуляцию однократного введения ('IV', 'IM', 'SC' или 'PO')."""
        try:
            import numpy as np
            from scipy.integrate import solve_ivp
        except ImportError as e:
            raise ImportError("Для симуляции установите numpy и scipy: pip install numpy scipy") from e

        route_upper = route.upper()
        if route_upper not in ("IV", "IM", "SC", "PO"):
            raise ValueError("Неизвестный путь введения. Используйте 'IV', 'IM', 'SC' или 'PO'.")

        if route_upper in ("IM", "SC", "PO") and model["ka_hr"] <= 0.0:
            raise ValueError(f"Для пути введения '{route_upper}' задайте ka_hr > 0 в build_pbpk_model().")

        total_dose_mg = dose_mg_kg * model["body_weight_kg"]
        y0 = [0.0] * len(model["state_names"])
        if route_upper == "IV":
            y0[1] = total_dose_mg  # Blood
        else:
            y0[0] = total_dose_mg  # Depot

        t_eval = np.linspace(t_span_hours[0], t_span_hours[1], n_points)
        rhs_fn = model["make_ode_rhs"](route_upper)
        sol = solve_ivp(rhs_fn, t_span_hours, y0, t_eval=t_eval, method="LSODA")

        concentrations_mg_L = {}
        for idx, name in enumerate(model["state_names"]):
            if name == "Depot":
                continue
            concentrations_mg_L[name] = sol.y[idx] / model["volumes_L"][name]

        return {
            "route": route_upper,
            "dose_mg_kg": dose_mg_kg,
            "time_h": sol.t,
            "amounts_mg": {name: sol.y[i] for i, name in enumerate(model["state_names"])},
            "concentrations_mg_L": concentrations_mg_L,
            "success": sol.success,
        }

    @staticmethod
    def calculate_withdrawal_time(
        sim_result: Dict[str, Any],
        mrl_dict_mg_kg: Dict[str, float],
        tissue_density_kg_L: float = 1.0,
    ) -> Dict[str, Dict[str, Any]]:
        """Рассчитывает период ожидания (Withdrawal Time, WDT) до снижения концентраций ниже MRL."""
        t_h = sim_result["time_h"]
        concs = sim_result["concentrations_mg_L"]
        report: Dict[str, Dict[str, Any]] = {}

        for tissue, mrl in mrl_dict_mg_kg.items():
            if tissue not in concs:
                raise KeyError(f"Ткань '{tissue}' отсутствует в результатах симуляции.")

            c_tissue_mg_kg = concs[tissue] / tissue_density_kg_L
            c_max = float(c_tissue_mg_kg.max())
            t_max = float(t_h[c_tissue_mg_kg.argmax()])

            above_indices = [i for i, val in enumerate(c_tissue_mg_kg) if val > mrl]
            if not above_indices:
                wdt_h = 0.0
                status = "below_MRL_always"
            elif above_indices[-1] >= len(t_h) - 1:
                wdt_h = None
                status = "exceeds_simulation_window"
            else:
                idx = above_indices[-1]
                c1, c2 = float(c_tissue_mg_kg[idx]), float(c_tissue_mg_kg[idx + 1])
                t1, t2 = float(t_h[idx]), float(t_h[idx + 1])
                wdt_h = t1 + (mrl - c1) * (t2 - t1) / (c2 - c1) if c2 != c1 else t2
                status = "reached"

            report[tissue] = {
                "MRL_mg_kg": mrl,
                "Cmax_mg_kg": round(c_max, 4),
                "Tmax_h": round(t_max, 2),
                "WDT_hours": round(wdt_h, 2) if wdt_h is not None else None,
                "WDT_days": math.ceil(wdt_h / 24.0) if wdt_h is not None else None,
                "status": status,
            }

        return report

    # =========================================================================
    # МОДУЛЬ 3: МНОГОКРАТНОЕ ВВЕДЕНИЕ (КУРС ЛЕЧЕНИЯ) И ПОСТРОЕНИЕ ГРАФИКОВ
    # =========================================================================

    def simulate_multiple_dosing(
        self,
        model: Dict[str, Any],
        dose_mg_kg: float,
        dosing_interval_h: float = 24.0,
        n_doses: int = 5,
        tail_hours: float = 168.0,
        route: str = "IM",
        points_per_interval: int = 200,
    ) -> Dict[str, Any]:
        """
        Симулирует курс многократного введения (n_doses доз с интервалом dosing_interval_h часов)
        и фазу выведения (tail_hours часов после последней дозы).
        """
        try:
            import numpy as np
            from scipy.integrate import solve_ivp
        except ImportError as e:
            raise ImportError("Для симуляции установите numpy и scipy: pip install numpy scipy") from e

        route_upper = route.upper()
        if route_upper not in ("IV", "IM", "SC", "PO"):
            raise ValueError("Неизвестный путь введения. Используйте 'IV', 'IM', 'SC' или 'PO'.")
        if route_upper in ("IM", "SC", "PO") and model["ka_hr"] <= 0.0:
            raise ValueError(f"Для пути введения '{route_upper}' задайте ka_hr > 0 в build_pbpk_model().")

        total_dose_mg = dose_mg_kg * model["body_weight_kg"]
        rhs_fn = model["make_ode_rhs"](route_upper)
        y_curr = [0.0] * len(model["state_names"])

        t_segments = []
        y_segments = []

        for dose_idx in range(n_doses):
            t_start = dose_idx * dosing_interval_h
            t_end = (dose_idx + 1) * dosing_interval_h if dose_idx < n_doses - 1 else (t_start + tail_hours)
            n_pts = points_per_interval if dose_idx < n_doses - 1 else int(points_per_interval * (tail_hours / dosing_interval_h))
            n_pts = max(n_pts, 100)

            # Добавляем очередную дозу в Blood (IV) или Depot (IM/SC/PO)
            if route_upper == "IV":
                y_curr[1] += total_dose_mg
            else:
                y_curr[0] += total_dose_mg

            t_eval = np.linspace(t_start, t_end, n_pts)
            sol = solve_ivp(rhs_fn, (t_start, t_end), y_curr, t_eval=t_eval, method="LSODA")

            if dose_idx > 0:
                t_segments.append(sol.t[1:])
                y_segments.append(sol.y[:, 1:])
            else:
                t_segments.append(sol.t)
                y_segments.append(sol.y)

            y_curr = list(sol.y[:, -1])

        t_full = np.concatenate(t_segments)
        y_full = np.concatenate(y_segments, axis=1)

        concentrations_mg_L = {}
        for idx, name in enumerate(model["state_names"]):
            if name == "Depot":
                continue
            concentrations_mg_L[name] = y_full[idx] / model["volumes_L"][name]

        return {
            "route": route_upper,
            "dose_mg_kg": dose_mg_kg,
            "n_doses": n_doses,
            "dosing_interval_h": dosing_interval_h,
            "time_h": t_full,
            "amounts_mg": {name: y_full[i] for i, name in enumerate(model["state_names"])},
            "concentrations_mg_L": concentrations_mg_L,
            "success": True,
        }

    @staticmethod
    def plot_simulation(
        sim_result: Dict[str, Any],
        tissues: Optional[List[str]] = None,
        mrl_dict_mg_kg: Optional[Dict[str, float]] = None,
        log_scale: bool = True,
        output_png: Optional[str] = "pbpk_simulation.png",
    ) -> None:
        """
        Строит график фармакокинетических кривых (концентрация — время) для выбранных тканей
        с горизонтальными линиями ПДК (MRL) и сохраняет в PNG (или выводит на экран).
        """
        try:
            import matplotlib.pyplot as plt
        except ImportError as e:
            raise ImportError("Для построения графиков установите matplotlib: pip install matplotlib") from e

        t_h = sim_result["time_h"]
        concs = sim_result["concentrations_mg_L"]
        target_tissues = tissues or [k for k in concs.keys() if k != "Rest_of_Body"]

        plt.figure(figsize=(10, 6))
        for tissue in target_tissues:
            if tissue not in concs:
                continue
            line, = plt.plot(t_h, concs[tissue], linewidth=2, label=f"{tissue} (мг/л)")
            if mrl_dict_mg_kg and tissue in mrl_dict_mg_kg:
                plt.axhline(
                    y=mrl_dict_mg_kg[tissue],
                    color=line.get_color(),
                    linestyle="--",
                    alpha=0.75,
                    label=f"MRL {tissue} ({mrl_dict_mg_kg[tissue]} ppm)",
                )

        if log_scale:
            plt.yscale("log")
            plt.ylim(bottom=1e-4)

        route = sim_result.get("route", "IV")
        dose = sim_result.get("dose_mg_kg", 0)
        n_doses = sim_result.get("n_doses", 1)
        plt.title(f"PBPK-симуляция ({route}, {dose} мг/кг × {n_doses} введ.)", fontsize=13)
        plt.xlabel("Время, ч", fontsize=11)
        plt.ylabel("Концентрация, мг/л (ppm)", fontsize=11)
        plt.grid(True, which="both", linestyle=":", alpha=0.6)
        plt.legend(loc="best", fontsize=9)
        plt.tight_layout()

        if output_png:
            plt.savefig(output_png, dpi=200)
            print(f"[График] Сохранено в файл: {Path(output_png).resolve()}")
        else:
            plt.show()
        plt.close()

    # =========================================================================
    # МОДУЛЬ 4: ПОПУЛЯЦИОННАЯ СИМУЛЯЦИЯ МЕТОДОМ МОНТЕ-КАРЛО (УЧЁТ SD ИЗ БАЗЫ)
    # =========================================================================

    def _get_organ_sd_from_files(self, profile_id: str, compartments: List[str]) -> Dict[str, Dict[str, float]]:
        """
        Извлекает реальные SD для объёмов тканей (%BW) и кровотоков (%CO) из файлов
        s001/s002 (взрослый КРС), s007/s008 (телята) или s013/s014 (свиньи).
        """
        if not self.files_data:
            self.load_all_files(strict=False)

        sd_map: Dict[str, Dict[str, float]] = {"vol_pct_sd": {}, "flow_pct_sd": {}}

        if profile_id == "pbpk_swine_all_and_market":
            # s013 (T01_All_swine) и s014 (s014_L6_publishable_percent)
            for rec in self.files_data.get("s013", []):
                if rec.get("id") == "s013_L7_T01_All_swine":
                    for org, stats in rec.get("params", {}).items():
                        if stats.get("sd") is not None:
                            sd_map["vol_pct_sd"][org] = float(stats["sd"])
            for rec in self.files_data.get("s014", []):
                if rec.get("id") == "s014_L6_publishable_percent":
                    for org, stats in rec.get("params", {}).items():
                        if stats.get("sd") is not None:
                            sd_map["flow_pct_sd"][org] = float(stats["sd"])

        elif profile_id == "pbpk_cattle_adult_all":
            # s001 (L5_B01_Publishable_All) и s002 (s002_L2_B01_AllCattle_Summary)
            for rec in self.files_data.get("s001", []):
                if rec.get("id") == "s001_L5_B01_Publishable_All":
                    for org, stats in rec.get("params", {}).items():
                        if isinstance(stats, dict) and stats.get("sd") is not None:
                            sd_map["vol_pct_sd"][org] = float(stats["sd"])
            for rec in self.files_data.get("s002", []):
                if rec.get("id") == "s002_L2_B01_AllCattle_Summary":
                    for org, stats in rec.get("params", {}).items():
                        if isinstance(stats, dict) and "co_pct_labeled_fraction" in stats:
                            sd_val = stats["co_pct_labeled_fraction"].get("sd")
                            if sd_val is not None:
                                sd_map["flow_pct_sd"][org] = float(sd_val)

        return sd_map

    def simulate_monte_carlo(
        self,
        profile_id: str,
        compartments: List[str],
        kp_dict: Dict[str, float],
        dose_mg_kg: float,
        route: str = "IM",
        n_subjects: int = 200,
        dosing_interval_h: float = 24.0,
        n_doses: int = 1,
        tail_hours: float = 168.0,
        cl_hepatic_L_h: float = 0.0,
        cl_renal_L_h: float = 0.0,
        cl_cv: float = 0.25,
        ka_hr: float = 0.35,
        ka_cv: float = 0.20,
        bioavailability: float = 0.90,
        use_market_swine: bool = False,
        mrl_dict_mg_kg: Optional[Dict[str, float]] = None,
        seed: int = 42,
    ) -> Dict[str, Any]:
        """
        Запускает популяционную симуляцию методом Монте-Карло (n_subjects виртуальных животных),
        генерируя логнормальные вариации массы тела (BW), сердечного выброса (CO),
        объёмов органов (%BW), кровотоков (%CO), клиренса и скорости всасывания.
        """
        try:
            import numpy as np
        except ImportError as e:
            raise ImportError("Для Монте-Карло установите numpy и scipy: pip install numpy scipy") from e

        rng = np.random.default_rng(seed)
        profile = self.get_pbpk_profile(profile_id)
        sd_lookup = self._get_organ_sd_from_files(profile_id, compartments)

        def sample_lognormal(mean: float, sd: float) -> float:
            if mean <= 0.0 or sd <= 0.0:
                return mean
            cv2 = (sd / mean) ** 2
            sigma = math.sqrt(math.log(1.0 + cv2))
            mu = math.log(mean) - 0.5 * (sigma ** 2)
            return float(rng.lognormal(mu, sigma))

        # Базовые системные средние и SD
        if profile_id == "pbpk_swine_all_and_market":
            bw_key = "BW_market_kg" if use_market_swine else "BW_all_kg"
            bw_mean = profile["systemic"][bw_key]["mean"]
            bw_sd = profile["systemic"][bw_key]["sd"]
            vol_base = profile["tissue_volume_market_pct_BW"] if use_market_swine else profile["tissue_volume_all_pct_BW"]
            flow_base = profile["blood_flow_pct_CO"]
        else:
            bw_mean = profile["systemic"].get("BW_kg", {}).get("mean", 450.0)
            bw_sd = profile["systemic"].get("BW_kg", {}).get("sd", 50.0)
            vol_base = profile["tissue_volume_pct_BW"]
            flow_base = {
                k: v["pct_CO"]
                for k, v in profile.get("blood_flow_L_h_kg_and_pct_CO", {}).items()
                if v.get("pct_CO") is not None
            }

        co_mean = profile["systemic"]["Cardiac_Output_L_h_kg"]["mean"]
        co_sd = profile["systemic"]["Cardiac_Output_L_h_kg"]["sd"]

        comp_list = [c for c in compartments if c in vol_base]
        if "Liver" not in comp_list:
            comp_list.insert(0, "Liver")
        active_tissues = [c for c in comp_list if c not in ("Depot", "Blood", "Rest_of_Body")] + ["Rest_of_Body"]
        state_names = ["Depot", "Blood"] + active_tissues
        liver_idx = state_names.index("Liver")
        kp_full = {t: kp_dict.get(t, 1.0) for t in active_tissues}

        all_concs: Dict[str, List[Any]] = {t: [] for t in ["Blood"] + active_tissues}
        t_grid = None
        valid_runs = 0

        for _ in range(n_subjects * 2):
            if valid_runs >= n_subjects:
                break

            bw_i = sample_lognormal(bw_mean, bw_sd)
            co_i = sample_lognormal(co_mean, co_sd)
            q_cardiac_i = co_i * bw_i

            # Сэмплирование объёмов
            v_blood_i = bw_i * (sample_lognormal(vol_base["Blood"], sd_lookup["vol_pct_sd"].get("Blood", vol_base["Blood"] * 0.12)) / 100.0)
            vols_i = {"Blood": v_blood_i}
            flows_i = {}

            for comp in comp_list:
                if comp in ("Depot", "Blood", "Rest_of_Body"):
                    continue
                v_pct_m = vol_base[comp]
                v_pct_sd = sd_lookup["vol_pct_sd"].get(comp, v_pct_m * 0.15)
                vols_i[comp] = bw_i * (sample_lognormal(v_pct_m, v_pct_sd) / 100.0)

                f_key = "Liver_total" if (comp == "Liver" and profile_id == "pbpk_cattle_adult_all") else comp
                if f_key == "Liver" and "Liver" not in flow_base:
                    f_pct_m = flow_base.get("Hepatic_Artery", 0.0) + flow_base.get("Portal_Vein", 0.0)
                    f_pct_sd = math.sqrt(
                        sd_lookup["flow_pct_sd"].get("Hepatic_Artery", 0.0) ** 2
                        + sd_lookup["flow_pct_sd"].get("Portal_Vein", 0.0) ** 2
                    )
                else:
                    f_pct_m = flow_base[f_key]
                    f_pct_sd = sd_lookup["flow_pct_sd"].get(f_key, f_pct_m * 0.25)
                flows_i[comp] = q_cardiac_i * (sample_lognormal(f_pct_m, f_pct_sd) / 100.0)

            if sum(vols_i.values()) >= 0.95 * bw_i or sum(flows_i.values()) >= 0.95 * q_cardiac_i:
                continue  # Отбрасываем физиологически невозможную комбинацию

            vols_i["Rest_of_Body"] = bw_i - sum(vols_i.values())
            flows_i["Rest_of_Body"] = q_cardiac_i - sum(flows_i.values())

            # Масштабируем клиренс аллометрически (BW^0.75) + межиндивидуальный разброс
            scale_bw = (bw_i / bw_mean) ** 0.75
            cl_hep_i = sample_lognormal(cl_hepatic_L_h * scale_bw, cl_hepatic_L_h * scale_bw * cl_cv)
            cl_ren_i = sample_lognormal(cl_renal_L_h * scale_bw, cl_renal_L_h * scale_bw * cl_cv)
            ka_i = sample_lognormal(ka_hr, ka_hr * ka_cv) if ka_hr > 0 else 0.0

            def make_rhs_i(r_str: str):
                def rhs_i(t: float, y: List[float]) -> List[float]:
                    a_dep, a_bld = y[0], y[1]
                    c_bld = a_bld / vols_i["Blood"]
                    abs_r = ka_i * a_dep if (ka_i > 0.0 and a_dep > 0.0) else 0.0
                    da_dep = -abs_r
                    da_bld = -q_cardiac_i * c_bld + (abs_r * bioavailability if r_str in ("IM", "SC") else 0.0)
                    d_tis = []
                    for idx, tis in enumerate(active_tissues, start=2):
                        c_ven = (y[idx] / vols_i[tis]) / kp_full[tis]
                        dt = flows_i[tis] * (c_bld - c_ven)
                        if r_str == "PO" and idx == liver_idx:
                            dt += abs_r * bioavailability
                        if tis == "Liver" and cl_hep_i > 0.0:
                            dt -= cl_hep_i * c_ven
                        if tis == "Kidneys" and cl_ren_i > 0.0:
                            dt -= cl_ren_i * c_ven
                        d_tis.append(dt)
                        da_bld += flows_i[tis] * c_ven
                    return [da_dep, da_bld] + d_tis
                return rhs_i

            model_i = {
                "body_weight_kg": bw_i,
                "state_names": state_names,
                "volumes_L": vols_i,
                "ka_hr": ka_i,
                "make_ode_rhs": make_rhs_i,
            }

            sim_i = self.simulate_multiple_dosing(
                model_i,
                dose_mg_kg=dose_mg_kg,
                dosing_interval_h=dosing_interval_h,
                n_doses=n_doses,
                tail_hours=tail_hours,
                route=route,
                points_per_interval=150,
            )
            if t_grid is None:
                t_grid = sim_i["time_h"]
            for t_name in all_concs:
                all_concs[t_name].append(sim_i["concentrations_mg_L"][t_name])
            valid_runs += 1

        # Агрегация перцентилей по популяции (5-й, 50-й/медиана, 95-й, 99-й)
        percentiles: Dict[str, Dict[str, Any]] = {}
        for t_name, traj_list in all_concs.items():
            mat = np.vstack(traj_list)
            percentiles[t_name] = {
                "p05": np.percentile(mat, 5, axis=0),
                "p50": np.percentile(mat, 50, axis=0),
                "p95": np.percentile(mat, 95, axis=0),
                "p99": np.percentile(mat, 99, axis=0),
                "mean": np.mean(mat, axis=0),
            }

        # Расчёт регуляторного периода ожидания (WDT) по 95-му и 99-му перцентилям
        wdt_population = {}
        if mrl_dict_mg_kg:
            last_dose_t = (n_doses - 1) * dosing_interval_h
            for p_label in ("p50", "p95", "p99"):
                pseudo_sim = {
                    "time_h": t_grid,
                    "concentrations_mg_L": {k: v[p_label] for k, v in percentiles.items()},
                }
                wdt_raw = self.calculate_withdrawal_time(pseudo_sim, mrl_dict_mg_kg)
                for org, info in wdt_raw.items():
                    wdt_after = round(info["WDT_hours"] - last_dose_t, 2) if info["WDT_hours"] is not None else None
                    wdt_population.setdefault(org, {})[p_label] = {
                        "WDT_after_last_dose_h": wdt_after,
                        "WDT_days": math.ceil(wdt_after / 24.0) if wdt_after is not None else None,
                    }

        return {
            "profile_id": profile_id,
            "n_subjects": valid_runs,
            "route": route.upper(),
            "dose_mg_kg": dose_mg_kg,
            "n_doses": n_doses,
            "dosing_interval_h": dosing_interval_h,
            "time_h": t_grid,
            "percentiles": percentiles,
            "wdt_population": wdt_population,
        }

    @staticmethod
    def plot_monte_carlo(
        mc_result: Dict[str, Any],
        tissue: str = "Muscle",
        mrl_mg_kg: Optional[float] = None,
        log_scale: bool = True,
        output_png: Optional[str] = "pbpk_monte_carlo.png",
    ) -> None:
        """Строит популяционный график Монте-Карло (медиана + коридоры 5-95% и 99%) с линией MRL."""
        try:
            import matplotlib.pyplot as plt
        except ImportError as e:
            raise ImportError("Для построения графиков установите matplotlib: pip install matplotlib") from e

        t_h = mc_result["time_h"]
        p_data = mc_result["percentiles"][tissue]

        plt.figure(figsize=(10, 6))
        plt.fill_between(t_h, p_data["p05"], p_data["p95"], color="steelblue", alpha=0.25, label="5–95% популяции")
        plt.plot(t_h, p_data["p50"], color="navy", linewidth=2.2, label="Медиана (50-й перцентиль)")
        plt.plot(t_h, p_data["p95"], color="darkorange", linestyle="-.", linewidth=1.8, label="95-й перцентиль")
        plt.plot(t_h, p_data["p99"], color="crimson", linestyle=":", linewidth=1.6, label="99-й перцентиль")

        if mrl_mg_kg is not None:
            plt.axhline(y=mrl_mg_kg, color="black", linestyle="--", linewidth=1.5, label=f"ПДК / MRL ({mrl_mg_kg} ppm)")

        if log_scale:
            plt.yscale("log")
            plt.ylim(bottom=1e-4)

        plt.title(
            f"Популяционный PBPK (Монте-Карло, N={mc_result['n_subjects']}): {tissue} "
            f"({mc_result['route']}, {mc_result['dose_mg_kg']} мг/кг × {mc_result['n_doses']})",
            fontsize=12,
        )
        plt.xlabel("Время, ч", fontsize=11)
        plt.ylabel("Концентрация в ткани, мг/кг (ppm)", fontsize=11)
        plt.grid(True, which="both", linestyle=":", alpha=0.6)
        plt.legend(loc="best", fontsize=9)
        plt.tight_layout()

        if output_png:
            plt.savefig(output_png, dpi=200)
            print(f"[Монте-Карло график] Сохранено в файл: {Path(output_png).resolve()}")
        else:
            plt.show()
        plt.close()


if __name__ == "__main__":
    db = FoodAnimalPBPKDatabase(data_dir=".")
    db.load_master()

    # 1. Проверка целостности всех 18 JSONL-файлов
    stats = db.load_all_files(strict=False)
    print(f"[1. Валидация] Загружено и проверено файлов: {len(stats)} / 18")

    # 2. Экспорт сводной таблицы в CSV
    csv_file = db.export_to_csv("pbpk_master_summary.csv")
    print(f"[2. Экспорт] Сводная таблица сохранена в: {csv_file.resolve()}")

    # 3. Сборка PBPK-модели для откормочной свиньи (100 кг)
    pbpk = db.build_pbpk_model(
        profile_id="pbpk_swine_all_and_market",
        body_weight_kg=100.0,
        compartments=["Liver", "Kidneys", "Muscle", "Skin"],
        kp_dict={"Liver": 3.5, "Kidneys": 2.8, "Muscle": 0.8, "Skin": 4.2, "Rest_of_Body": 1.0},
        cl_hepatic_L_h=12.0,
        cl_renal_L_h=4.5,
        ka_hr=0.35,
        bioavailability=0.90,
        use_market_swine=True,
    )

    mrl_limits = {
        "Muscle": 0.10,
        "Liver": 0.30,
        "Kidneys": 0.50,
        "Skin": 0.20,
    }

    # 4. Курс лечения: 5 внутримышечных инъекций по 10 мг/кг каждые 24 часа + 7 суток выведения
    sim_course = db.simulate_multiple_dosing(
        pbpk,
        dose_mg_kg=10.0,
        dosing_interval_h=24.0,
        n_doses=5,
        tail_hours=168.0,
        route="IM",
    )
    wdt_course = db.calculate_withdrawal_time(sim_course, mrl_limits)

    print("\n[3. Период ожидания после курса (5 × 10 мг/кг IM, раз в 24 ч)]:")
    for tissue, info in wdt_course.items():
        wdt_after_last = round(info["WDT_hours"] - 96.0, 2) if info["WDT_hours"] is not None else None
        days_after_last = math.ceil(wdt_after_last / 24.0) if wdt_after_last is not None else None
        print(
            f"  - {tissue:15s} | MRL={info['MRL_mg_kg']:.2f} ppm | "
            f"Cmax={info['Cmax_mg_kg']:.3f} ppm | "
            f"WDT после посл. дозы = {wdt_after_last} ч ({days_after_last} сут.)"
        )

    # 5. Сохранение графика концентраций для курса лечения
    db.plot_simulation(
        sim_course,
        tissues=["Blood", "Liver", "Kidneys", "Muscle"],
        mrl_dict_mg_kg=mrl_limits,
        log_scale=True,
        output_png="swine_pbpk_course.png",
    )

    # 6. Популяционная симуляция методом Монте-Карло (100 виртуальных свиней с учётом SD из базы)
    mc = db.simulate_monte_carlo(
        profile_id="pbpk_swine_all_and_market",
        compartments=["Liver", "Kidneys", "Muscle", "Skin"],
        kp_dict={"Liver": 3.5, "Kidneys": 2.8, "Muscle": 0.8, "Skin": 4.2, "Rest_of_Body": 1.0},
        dose_mg_kg=10.0,
        route="IM",
        n_subjects=100,
        dosing_interval_h=24.0,
        n_doses=5,
        tail_hours=168.0,
        cl_hepatic_L_h=12.0,
        cl_renal_L_h=4.5,
        ka_hr=0.35,
        bioavailability=0.90,
        use_market_swine=True,
        mrl_dict_mg_kg=mrl_limits,
    )

    print(f"\n[4. Монте-Карло (N={mc['n_subjects']} виртуальных животных) — регуляторный WDT после курса]:")
    for tissue, p_stats in mc["wdt_population"].items():
        print(
            f"  - {tissue:15s} | Медиана (50%) = {p_stats['p50']['WDT_days']} сут. | "
            f"95-й перцентиль = {p_stats['p95']['WDT_days']} сут. | "
            f"99-й перцентиль = {p_stats['p99']['WDT_days']} сут."
        )

    db.plot_monte_carlo(
        mc,
        tissue="Muscle",
        mrl_mg_kg=0.10,
        log_scale=True,
        output_png="swine_pbpk_monte_carlo_muscle.png",
    )