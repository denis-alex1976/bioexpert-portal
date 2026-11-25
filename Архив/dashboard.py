import math
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from load_pbpk_db import FoodAnimalPBPKDatabase

st.set_page_config(page_title="Дигитальные животные — PBPK", page_icon="🐄", layout="wide")

REGULATORS = {
    "ЕАЭС (Беларусь, РФ, Казахстан — ТР ТС 021/2011)": {
        "code": "EAEU",
        "url": "https://eaeunion.org",
        "note": "ТР ТС 021/2011 и Решение Коллегии ЕЭК № 28.",
    },
    "Евросоюз (EU — Regulation (EU) No 37/2010)": {
        "code": "EU",
        "url": "https://europa.eu",
        "note": "Commission Regulation (EU) No 37/2010.",
    },
    "Кодекс Алиментариус (Codex Alimentarius)": {
        "code": "CODEX",
        "url": "https://fao.org",
        "note": "Codex Veterinary Drug Residue Database (CX/MRL 2).",
    },
    "США (FDA — 21 CFR Part 556)": {
        "code": "USA",
        "url": "https://ecfr.gov",
        "note": "FDA Tolerances for Residues in Food (21 CFR Part 556).",
    },
    "Не знаю ПДК (консервативный порог 0.01 мг/кг)": {
        "code": "DEFAULT",
        "url": "https://fao.org",
        "note": "Применён строгий аналитический предел 0.01 мг/кг (ppm) по умолчанию.",
    },
}

DRUG_DATABASE = {
    "Амоксициллин (антибиотик, 15 мг/кг)": {
        "group": "Антибиотик", "dose": 15.0, "cl_hep": 10.0, "cl_ren": 18.0, "ka": 0.45, "f": 0.85, "mp_ratio": 0.35,
        "kp": {"Liver": 1.6, "Kidneys": 2.9, "Muscle": 0.65, "Skin": 0.8, "Mammary_Gland": 0.7, "Rest_of_Body": 0.8},
        "mrl": {
            "EAEU": {"Muscle": 0.05, "Liver": 0.05, "Kidneys": 0.05, "Skin": 0.05, "Milk": 0.004},
            "EU": {"Muscle": 0.05, "Liver": 0.05, "Kidneys": 0.05, "Skin": 0.05, "Milk": 0.004},
            "CODEX": {"Muscle": 0.05, "Liver": 0.05, "Kidneys": 0.05, "Skin": 0.05, "Milk": 0.004},
            "USA": {"Muscle": 0.01, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.01, "Milk": 0.01},
        },
    },
    "Клавулановая кислота (ингибитор, 3.75 мг/кг)": {
        "group": "Ингибитор β-лактамаз", "dose": 3.75, "cl_hep": 12.0, "cl_ren": 16.0, "ka": 0.50, "f": 0.82, "mp_ratio": 0.30,
        "kp": {"Liver": 1.4, "Kidneys": 2.5, "Muscle": 0.6, "Skin": 0.7, "Mammary_Gland": 0.65, "Rest_of_Body": 0.75},
        "mrl": {
            "EAEU": {"Muscle": 0.10, "Liver": 0.20, "Kidneys": 0.40, "Skin": 0.10, "Milk": 0.20},
            "EU": {"Muscle": 0.10, "Liver": 0.20, "Kidneys": 0.40, "Skin": 0.10, "Milk": 0.20},
            "CODEX": {"Muscle": 0.10, "Liver": 0.20, "Kidneys": 0.40, "Skin": 0.10, "Milk": 0.20},
            "USA": {"Muscle": 0.05, "Liver": 0.05, "Kidneys": 0.05, "Skin": 0.05, "Milk": 0.02},
        },
    },
    "Преднизолон (глюкокортикоид, 0.5 мг/кг)": {
        "group": "Гормон (глюкокортикоид)", "dose": 0.5, "cl_hep": 16.0, "cl_ren": 4.0, "ka": 0.55, "f": 0.90, "mp_ratio": 0.40,
        "kp": {"Liver": 2.8, "Kidneys": 2.1, "Muscle": 0.9, "Skin": 1.1, "Mammary_Gland": 0.85, "Rest_of_Body": 1.0},
        "mrl": {
            "EAEU": {"Muscle": 0.004, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.004, "Milk": 0.006},
            "EU": {"Muscle": 0.004, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.004, "Milk": 0.006},
            "CODEX": {"Muscle": 0.004, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.004, "Milk": 0.006},
            "USA": {"Muscle": 0.01, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.01, "Milk": 0.01},
        },
    },
    "Флуниксин меглумин (НПВС, 2.2 мг/кг)": {
        "group": "НПВС", "dose": 2.2, "cl_hep": 9.5, "cl_ren": 3.0, "ka": 0.40, "f": 0.88, "mp_ratio": 0.20,
        "kp": {"Liver": 3.1, "Kidneys": 3.6, "Muscle": 0.55, "Skin": 0.7, "Mammary_Gland": 0.5, "Rest_of_Body": 0.8},
        "mrl": {
            "EAEU": {"Muscle": 0.02, "Liver": 0.30, "Kidneys": 0.10, "Skin": 0.02, "Milk": 0.04},
            "EU": {"Muscle": 0.02, "Liver": 0.30, "Kidneys": 0.10, "Skin": 0.02, "Milk": 0.04},
            "CODEX": {"Muscle": 0.02, "Liver": 0.30, "Kidneys": 0.10, "Skin": 0.02, "Milk": 0.04},
            "USA": {"Muscle": 0.025, "Liver": 0.125, "Kidneys": 0.05, "Skin": 0.025, "Milk": 0.002},
        },
    },
    "Мелоксикам (НПВС, 0.5 мг/кг)": {
        "group": "НПВС", "dose": 0.5, "cl_hep": 5.5, "cl_ren": 1.8, "ka": 0.30, "f": 0.92, "mp_ratio": 0.25,
        "kp": {"Liver": 2.5, "Kidneys": 2.9, "Muscle": 0.5, "Skin": 0.65, "Mammary_Gland": 0.45, "Rest_of_Body": 0.75},
        "mrl": {
            "EAEU": {"Muscle": 0.02, "Liver": 0.065, "Kidneys": 0.065, "Skin": 0.02, "Milk": 0.015},
            "EU": {"Muscle": 0.02, "Liver": 0.065, "Kidneys": 0.065, "Skin": 0.02, "Milk": 0.015},
            "CODEX": {"Muscle": 0.02, "Liver": 0.065, "Kidneys": 0.065, "Skin": 0.02, "Milk": 0.015},
            "USA": {"Muscle": 0.02, "Liver": 0.065, "Kidneys": 0.065, "Skin": 0.02, "Milk": 0.015},
        },
    },
    "Флорфеникол (антибиотик, 20 мг/кг)": {
        "group": "Антибиотик", "dose": 20.0, "cl_hep": 14.0, "cl_ren": 3.5, "ka": 0.25, "f": 0.88, "mp_ratio": 0.80,
        "kp": {"Liver": 1.8, "Kidneys": 2.2, "Muscle": 1.1, "Skin": 0.9, "Mammary_Gland": 0.95, "Rest_of_Body": 1.0},
        "mrl": {
            "EAEU": {"Muscle": 0.20, "Liver": 3.00, "Kidneys": 0.30, "Skin": 0.50, "Milk": 0.01},
            "EU": {"Muscle": 0.20, "Liver": 3.00, "Kidneys": 0.30, "Skin": 0.50, "Milk": 0.01},
            "CODEX": {"Muscle": 0.20, "Liver": 3.00, "Kidneys": 0.30, "Skin": 0.50, "Milk": 0.01},
            "USA": {"Muscle": 0.30, "Liver": 3.70, "Kidneys": 0.30, "Skin": 0.30, "Milk": 0.01},
        },
    },
    "Энрофлоксацин (антибиотик, 5 мг/кг)": {
        "group": "Антибиотик", "dose": 5.0, "cl_hep": 18.0, "cl_ren": 9.0, "ka": 0.65, "f": 0.92, "mp_ratio": 1.20,
        "kp": {"Liver": 3.2, "Kidneys": 4.1, "Muscle": 1.4, "Skin": 1.2, "Mammary_Gland": 1.5, "Rest_of_Body": 1.1},
        "mrl": {
            "EAEU": {"Muscle": 0.10, "Liver": 0.30, "Kidneys": 0.20, "Skin": 0.10, "Milk": 0.10},
            "EU": {"Muscle": 0.10, "Liver": 0.30, "Kidneys": 0.20, "Skin": 0.10, "Milk": 0.10},
            "CODEX": {"Muscle": 0.10, "Liver": 0.30, "Kidneys": 0.20, "Skin": 0.10, "Milk": 0.10},
            "USA": {"Muscle": 0.10, "Liver": 0.10, "Kidneys": 0.10, "Skin": 0.10, "Milk": 0.01},
        },
    },
    "Не знаю ФК-параметры (оценочный профиль)": {
        "group": "Универсальный профиль по умолчанию", "dose": 10.0, "cl_hep": 8.0, "cl_ren": 3.0, "ka": 0.30, "f": 0.85, "mp_ratio": 0.70,
        "kp": {"Liver": 2.5, "Kidneys": 3.0, "Muscle": 1.0, "Skin": 1.0, "Mammary_Gland": 1.0, "Rest_of_Body": 1.0},
        "mrl": {
            "EAEU": {"Muscle": 0.01, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.01, "Milk": 0.01},
            "EU": {"Muscle": 0.01, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.01, "Milk": 0.01},
            "CODEX": {"Muscle": 0.01, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.01, "Milk": 0.01},
            "USA": {"Muscle": 0.01, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.01, "Milk": 0.01},
        },
    },
}

SPECIES_PROFILES = {
    "КРС — Дойная корова (лактация + молоко)": "pbpk_cattle_dairy_lactating",
    "КРС — Взрослый (мясной / сухостойный)": "pbpk_cattle_adult_all",
    "КРС — Телята (молочный и переходный период)": "pbpk_cattle_calves",
    "Свиньи (все категории и откорм)": "pbpk_swine_all_and_market",
}

ROUTES_RU = {
    "в/м (внутримышечно)": "IM",
    "п/к (подкожно)": "SC",
    "внутрь (п/о — перорально)": "PO",
    "в/в (внутривенно)": "IV",
}

ORGAN_NAMES_RU = {
    "Blood": "Кровь",
    "Liver": "Печень",
    "Kidneys": "Почки",
    "Muscle": "Мышцы",
    "Skin": "Кожа",
    "Mammary_Gland": "Вымя (молочная железа)",
    "Milk": "Молоко",
    "Rest_of_Body": "Остальные ткани",
}

def ru_organ(code: str) -> str:
    return ORGAN_NAMES_RU.get(code, code)

@st.cache_resource
def init_database() -> FoodAnimalPBPKDatabase:
    db = FoodAnimalPBPKDatabase(data_dir=".")
    db.load_master()
    db.load_all_files(strict=False)
    return db

db = init_database()

st.title("🐄🐖 Дигитальные животные: PBPK-симулятор и расчёт ПДК (MRL)")
st.markdown("Цифровой двойник органов, молока и выведения комплексных ветеринарных препаратов (**Lin et al., 2020, JVP**).")
with st.sidebar:
    st.header("1. Параметры животного")
    species_label = st.selectbox("Вид и категория", list(SPECIES_PROFILES.keys()))
    profile_id = SPECIES_PROFILES[species_label]

    default_bw = 85.0 if "calves" in profile_id else (580.0 if "dairy" in profile_id else (480.0 if "cattle" in profile_id else 100.0))
    bw_kg = st.number_input("Масса тела (кг)", min_value=15.0, max_value=1200.0, value=default_bw, step=5.0)

    milk_yield = 0.0
    if profile_id == "pbpk_cattle_dairy_lactating":
        milk_yield = st.slider("Суточный удой молока (л/сут)", min_value=5.0, max_value=60.0, value=25.0, step=1.0)

    use_market = st.checkbox("Профиль откормочных свиней (Market Age)", value=True) if "swine" in profile_id else False

    st.header("2. Состав препарата (1–4 АДВ) и схема")
    selected_drugs = st.multiselect(
        "Выберите действующие вещества (до 4 АДВ)",
        list(DRUG_DATABASE.keys()),
        default=["Амоксициллин (антибиотик, 15 мг/кг)", "Клавулановая кислота (ингибитор, 3.75 мг/кг)", "Преднизолон (глюкокортикоид, 0.5 мг/кг)"],
        max_selections=4,
    )
    if not selected_drugs:
        st.warning("Выберите хотя бы одно действующее вещество.")
        st.stop()

    route_label = st.selectbox("Путь введения", list(ROUTES_RU.keys()), index=0)
    route_code = ROUTES_RU[route_label]
    n_doses = st.slider("Количество введений (курс)", min_value=1, max_value=14, value=5)
    interval_h = st.selectbox("Интервал между введениями (ч)", [12.0, 24.0, 48.0], index=1)
    tail_days = st.slider("Наблюдение после последней дозы (сут.)", min_value=2, max_value=30, value=10)

    st.header("3. Нормативы ПДК (MRL) по странам")
    reg_label = st.selectbox("Регуляторная юрисдикция", list(REGULATORS.keys()), index=0)
    reg_info = REGULATORS[reg_label]
    st.caption(f"{reg_info['note']} [Открыть официальный реестр]({reg_info['url']})")

    with st.expander("Ручная коррекция доз и ФК по каждому АДВ"):
        custom_configs = {}
        for d_name in selected_drugs:
            d_base = DRUG_DATABASE[d_name]
            st.markdown(f"**{d_name}** ({d_base['group']})")
            custom_configs[d_name] = {
                "dose": st.number_input(f"Доза {d_name[:16]} (мг/кг)", 0.05, 200.0, float(d_base["dose"]), key=f"d_{d_name}"),
                "cl_hep": st.number_input(f"CL_hep {d_name[:16]} (л/ч)", 0.0, 500.0, float(d_base["cl_hep"]), key=f"h_{d_name}"),
                "cl_ren": st.number_input(f"CL_ren {d_name[:16]} (л/ч)", 0.0, 500.0, float(d_base["cl_ren"]), key=f"r_{d_name}"),
                "ka": st.number_input(f"ka {d_name[:16]} (1/ч)", 0.01, 10.0, float(d_base["ka"]), key=f"k_{d_name}"),
                "f": st.slider(f"Биодоступность F ({d_name[:12]})", 0.1, 1.0, float(d_base["f"]), key=f"f_{d_name}"),
            }

    st.header("4. Популяция (Монте-Карло)")
    run_mc = st.checkbox("Запустить расчёт стада (Монте-Карло)", value=False)
    n_subjects = st.slider("Размер стада (голов)", 20, 300, 80, step=20, disabled=not run_mc)

base_compartments = ["Liver", "Kidneys", "Muscle", "Skin"]
all_drug_results = {}
last_dose_time = (n_doses - 1) * interval_h
reg_code = reg_info["code"]

for d_name in selected_drugs:
    d_base = DRUG_DATABASE[d_name]
    cfg = custom_configs[d_name]
    model_d = db.build_pbpk_model(
        profile_id=profile_id,
        body_weight_kg=bw_kg,
        compartments=base_compartments,
        kp_dict=d_base["kp"],
        cl_hepatic_L_h=cfg["cl_hep"],
        cl_renal_L_h=cfg["cl_ren"],
        ka_hr=cfg["ka"],
        bioavailability=cfg["f"],
        use_market_swine=use_market,
        milk_yield_L_day=milk_yield,
        milk_to_plasma_ratio=d_base["mp_ratio"],
    )
    sim_d = db.simulate_multiple_dosing(
        model_d, dose_mg_kg=cfg["dose"], dosing_interval_h=interval_h, n_doses=n_doses, tail_hours=tail_days * 24.0, route=route_code
    )
    if profile_id == "pbpk_cattle_dairy_lactating" and milk_yield > 0.0:
        sim_d["concentrations_mg_L"]["Milk"] = sim_d["concentrations_mg_L"]["Blood"] * d_base["mp_ratio"]

    raw_mrl = {"Muscle": 0.01, "Liver": 0.01, "Kidneys": 0.01, "Skin": 0.01, "Milk": 0.01} if reg_code == "DEFAULT" else d_base["mrl"][reg_code]
    active_mrl = {k: v for k, v in raw_mrl.items() if k in sim_d["concentrations_mg_L"]}
    wdt_d = db.calculate_withdrawal_time(sim_d, active_mrl)
    all_drug_results[d_name] = {"model": model_d, "sim": sim_d, "wdt": wdt_d, "mrl": active_mrl}
summary_rows = []
limiting_drug = None
max_meat_days = 0
max_milk_hours = 0.0

for d_name, res in all_drug_results.items():
    for org, info in res["wdt"].items():
        wdt_h = round(max(0.0, info["WDT_hours"] - last_dose_time), 2) if info["WDT_hours"] is not None else None
        wdt_d = math.ceil(wdt_h / 24.0) if wdt_h is not None else f"> {tail_days}"
        summary_rows.append({
            "Действующее вещество (АДВ)": d_name,
            "Ткань / Продукт": ru_organ(org),
            "ПДК / MRL (мг/кг)": info["MRL_mg_kg"],
            "Пик Cmax (мг/кг)": info["Cmax_mg_kg"],
            "Выведение после посл. дозы (ч)": wdt_h,
            "Срок ожидания (сут.)": wdt_d,
        })
        if org == "Milk" and wdt_h is not None and wdt_h > max_milk_hours:
            max_milk_hours = wdt_h
        if org != "Milk" and isinstance(wdt_d, int) and wdt_d >= max_meat_days:
            max_meat_days = wdt_d
            limiting_drug = d_name

first_model = next(iter(all_drug_results.values()))["model"]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Масса животного", f"{bw_kg:.0f} кг")
c2.metric("Сердечный выброс (СВ)", f"{first_model['cardiac_output_L_h']:.1f} л/ч")
c3.metric("Срок ожидания на мясо", f"{max_meat_days} сут.")
c4.metric("Браковка молока", f"{math.ceil(max_milk_hours / 12.0)} доек ({max_milk_hours:.1f} ч)" if milk_yield > 0 else "Не лактирует")

st.info(
    f"**Заключение по комплексному препарату ({len(selected_drugs)} АДВ, {route_label}):** "
    f"Общий срок ожидания на мясо определяется самым медленно выводимым компонентом — **{limiting_drug}** — "
    f"и составляет **{max_meat_days} сут.** после последней дозы (регулятор: *{reg_label}*)."
)

tab1, tab2, tab3 = st.tabs(["📈 Кривые концентраций и ПДК", "🫀 Физиология органов и кровоток", "🎲 Популяция (Монте-Карло)"])

with tab1:
    inspect_drug = st.selectbox("Выберите АДВ для просмотра детального графика", selected_drugs)
    res_sel = all_drug_results[inspect_drug]
    log_y = st.checkbox("Логарифмическая шкала (ось Y)", value=True)

    avail_plot = list(res_sel["sim"]["concentrations_mg_L"].keys())
    default_plot = [x for x in ["Blood", "Liver", "Kidneys", "Muscle", "Milk"] if x in avail_plot]
    chosen_plot = st.multiselect("Отображаемые ткани и молоко", avail_plot, default=default_plot, format_func=ru_organ)

    fig = go.Figure()
    t_days = res_sel["sim"]["time_h"] / 24.0
    for org in chosen_plot:
        fig.add_trace(go.Scatter(x=t_days, y=res_sel["sim"]["concentrations_mg_L"][org], mode="lines", name=ru_organ(org), line=dict(width=2.5)))
        if org in res_sel["mrl"]:
            fig.add_hline(y=res_sel["mrl"][org], line_dash="dash", annotation_text=f"ПДК {ru_organ(org)}: {res_sel['mrl'][org]}")

    fig.update_layout(xaxis_title="Время от начала курса, сутки", yaxis_title="Концентрация, мг/кг (ppm)", yaxis_type="log" if log_y else "linear", height=480, hovermode="x unified")
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Сводная таблица выведения всех компонентов препарата")
    df_all = pd.DataFrame(summary_rows)
    st.dataframe(df_all, use_container_width=True, hide_index=True)
    st.download_button("📥 Скачать сводный отчёт (CSV)", df_all.to_csv(index=False).encode("utf-8-sig"), "complex_pbpk_report.csv", "text/csv")

with tab2:
    phys_rows = []
    for comp in first_model["state_names"]:
        if comp == "Depot":
            continue
        vol = first_model["volumes_L"][comp]
        flow = first_model["flows_L_h"].get(comp, first_model["cardiac_output_L_h"])
        phys_rows.append({
            "Компартмент": ru_organ(comp),
            "Объём (л)": round(vol, 3),
            "Доля массы тела (%)": round(vol / bw_kg * 100.0, 2),
            "Кровоток (л/ч)": round(flow, 2),
            "Доля СВ (%)": round(flow / first_model["cardiac_output_L_h"] * 100.0, 2),
        })
    df_phys = pd.DataFrame(phys_rows)
    cl, cr = st.columns(2)
    cl.plotly_chart(px.pie(df_phys, values="Объём (л)", names="Компартмент", title="Распределение массы тела (л)"), use_container_width=True)
    cr.plotly_chart(px.pie(df_phys[df_phys["Компартмент"] != "Кровь"], values="Кровоток (л/ч)", names="Компартмент", title="Распределение кровотока (л/ч)"), use_container_width=True)
    st.dataframe(df_phys, use_container_width=True, hide_index=True)

with tab3:
    if not run_mc:
        st.warning("Включите галочку **«Запустить расчёт стада (Монте-Карло)»** в левой панели.")
    else:
        mc_drug = st.selectbox("Выберите АДВ для расчёта стада", selected_drugs, key="mc_d")
        d_base_mc = DRUG_DATABASE[mc_drug]
        cfg_mc = custom_configs[mc_drug]
        with st.spinner(f"Расчёт {n_subjects} виртуальных животных для {mc_drug}..."):
            mc_res = db.simulate_monte_carlo(
                profile_id=profile_id, compartments=base_compartments, kp_dict=d_base_mc["kp"],
                dose_mg_kg=cfg_mc["dose"], route=route_code, n_subjects=n_subjects,
                dosing_interval_h=interval_h, n_doses=n_doses, tail_hours=tail_days * 24.0,
                cl_hepatic_L_h=cfg_mc["cl_hep"], cl_renal_L_h=cfg_mc["cl_ren"],
                ka_hr=cfg_mc["ka"], bioavailability=cfg_mc["f"], use_market_swine=use_market,
                mrl_dict_mg_kg={k: v for k, v in all_drug_results[mc_drug]["mrl"].items() if k != "Milk"},
            )
        mc_rows = []
        for org, p_stats in mc_res["wdt_population"].items():
            mc_rows.append({
                "Ткань / Продукт": ru_organ(org),
                "ПДК / MRL (ppm)": all_drug_results[mc_drug]["mrl"][org],
                "Медиана стада 50% (сут.)": p_stats["p50"]["WDT_days"],
                "95-й перцентиль (сут.)": p_stats["p95"]["WDT_days"],
                "99-й перцентиль (сут.)": p_stats["p99"]["WDT_days"],
            })

        # Добавляем расчёт молока в Монте-Карло для дойной коровы
        if profile_id == "pbpk_cattle_dairy_lactating" and milk_yield > 0.0 and "Milk" in all_drug_results[mc_drug]["mrl"]:
            last_dose_t = (n_doses - 1) * interval_h
            milk_mrl = all_drug_results[mc_drug]["mrl"]["Milk"]
            milk_p_days = {}
            for p_lbl in ("p50", "p95", "p99"):
                pseudo_milk = {
                    "time_h": mc_res["time_h"],
                    "concentrations_mg_L": {"Milk": mc_res["percentiles"]["Blood"][p_lbl] * d_base_mc["mp_ratio"]},
                }
                w_m = db.calculate_withdrawal_time(pseudo_milk, {"Milk": milk_mrl})["Milk"]["WDT_hours"]
                w_after = max(0.0, w_m - last_dose_t) if w_m is not None else None
                milk_p_days[p_lbl] = f"{math.ceil(w_after / 12.0)} доек ({math.ceil(w_after / 24.0)} сут.)" if w_after is not None else f"> {tail_days} сут."

            mc_rows.append({
                "Ткань / Продукт": "Молоко (Milk)",
                "ПДК / MRL (ppm)": milk_mrl,
                "Медиана стада 50% (сут.)": milk_p_days["p50"],
                "95-й перцентиль (сут.)": milk_p_days["p95"],
                "99-й перцентиль (сут.)": milk_p_days["p99"],
            })

        st.dataframe(pd.DataFrame(mc_rows), use_container_width=True, hide_index=True)