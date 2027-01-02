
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

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.request
class _BUA(urllib.request.BaseHandler):
    def http_request(self, r): r.add_unredirected_header('User-Agent', 'BioExpertPortal/1.0'); return r
    https_request = http_request
urllib.request.install_opener(urllib.request.build_opener(_BUA()))

KC_DIR = Path("knowledge_core")
KC_DIR.mkdir(exist_ok=True)
LEGACY_PILOT_FILE = Path("pilot_knowledge_base.jsonl")
SOURCES_REGISTRY_FILE = KC_DIR / "processed_sources_registry.jsonl"
REC_SOURCES_BACKLOG_FILE = KC_DIR / "recommended_sources_backlog.jsonl"
DT_BENCHMARK_FILE = KC_DIR / "digital_twin_benchmark.json"
LLM_CACHE_DB = Path("rag_llm_cache.sqlite")
TOKEN_LEDGER_FILE = Path("rag_token_ledger.jsonl")
ENV_LOCAL_FILE = Path(".env")

DS_PRICING = {
    "deepseek-chat": {"hit": 0.028, "miss": 0.28, "out": 0.42},
    "deepseek-reasoner": {"hit": 0.028, "miss": 0.28, "out": 0.42},
}
USD_TO_BYN = 3.25

DEEPSEEK_STATIC_SYSTEM_PROMPT = """Ты — главный научный редактор и системный биолог-ветеринар-фармакокинетик (PBPK) платформы «Биоэксперт».
Твоя задача — извлечь из переданного фрагмента (RU или EN) ТОЛЬКО плотные, проверяемые научные, клинические, биохимические, фармакокинетические, кормленческие и технологические факты для «Цифрового двойника органа -> организма -> стада».

ЖЁСТКИЙ ЦЕНЗОР МУСОРА И «ВОДЫ» (СТРОГО СОБЛЮДАТЬ):
1. ЗАПРЕЩЕНО извлекать общие учебниковые банальности, очевидные декларации и «воду» без конкретных цифр, доз, порогов или точного биохимического/физиологического механизма (пример брака: «лечение тяжёлой болезни часто неэффективно», «следует контролировать рацион»).
2. ЗАПРЕЩЕНО пересказывать цели статьи, структуру документа, благодарности и мета-описания («авторы изучили...», «в обзоре рассмотрены...»). Если на странице нет конкретных фактов — верни "cards": [].
3. Извлекай факты по ВСЕМ целевым направлениям: анатомия, гистология, физиология, биохимия, метаболом, этиология, патогенез, клиника, патология, возбудители, ПЦР, ИФА, МАЛДИ-TOF, бактериология/МПК, ОАК, анализ мочи, вакцинации, протоколы лечения (в fact_summary пиши строго действующие вещества / МНН, а коммерческие торговые марки выноси отдельно в список "brand_names": ["..."] или []), дозировки, фармакокинетика (PBPK, клиренс, Vd, T1/2, Cmax, биодоступность), ПДК (MRL), токсикология, кормление, питательность, рационы, ЗЦМ, молозиво, содержание, микроклимат, воспроизводство, экономика.
4. Видовой цензор: все с/х и домашние животные (КРС, телята, свиньи, птица, МРС, лошади, рыба, собаки, кошки) и общая сравнительная физиология млекопитающих. Сугубо человеческую медицину без ветеринарного/PBPK-применения пропускай.
5. По каждой плотной смысловой единице формируй карточку MF на русском языке (с EN-терминами в скобках):
   - "species": вид и возрастная/технологическая группа (или "Общая физиология и биохимия (межвидовая)")
   - "organs": список затронутых органов/систем (например: ["Печень", "Рубец", "Почки"])
   - "domains": список тематических библиотек (например: ["Патогенез", "Биохимия крови", "Фармакокинетика_PBPK", "Кормление КРС"])
   - "bio_levels": уровни из ["Молекулярный", "Клеточный", "Тканевой", "Органный", "Системный", "Организменный", "Технологический / Популяционный"]
   - "record_type": строго одно из ["clinical_fact", "lab_reference", "drug_dosage_pk", "nutrition_norm", "vaccine_protocol", "necropsy_lesion", "assay_cutoff"],
   - "chain_role": одно из ["Физиология / Норма", "Этиология и Патогенез", "Диагностика и Маркеры", "Лечение и Вакцинация", "Кормление и Технология", "Токсикология и ПДК"]
   - "fact_summary": самодостаточное плотное утверждение со всеми цифрами, дозами, порогами и механизмами
   - "pathogenesis_chain": причинно-следственная цепь "Причина -> Механизм -> Маркер -> Следствие" ТОЛЬКО для патологий и физиологии; для доз лекарств, условий хранения и кормовых норм строго "" (не выдумывать)
   - "metrics_extracted": список точных цифр с единицами измерения из текста
   - "structured_metrics": список объектов [{"analyte": "TP", "metric_kind": "lab_reference|drug_dosage|pk_parameter|nutrition_norm|assay_cutoff|vaccine_interval", "basis": "serum|whole_blood|milk|colostrum|dry_matter|as_fed|per_kg_bw|per_head_day", "formula_expr": "", "species": "КРС", "age_group": "взрослые", "condition": "норма", "min": 72.0, "max": 90.0, "exact": null, "unit": "г/л", "source_table": ""}] (для "до 39" -> min=0.0, max=39.0; для "не менее 13" -> min=13.0, max=null; если точное число -> exact=float). Для таблиц создавай отдельную карточку на вид животного/группу показателей, строго привязывая сноски (*) только к отмеченным строкам.
   - "brand_names": список коммерческих названий препаратов из текста (или [])
   - "exact_quote": ОБЯЗАТЕЛЬНАЯ дословная цитата-подтверждение из переданного фрагмента НА ЯЗЫКЕ ОРИГИНАЛА (если исходный текст на английском — копируй строго на английском, если на русском — на русском; 20–220 символов, ЗАПРЕЩЕНО оставлять пустым ""; для цифр из таблиц включай название показателя, вид/группу, единицу измерения и значение)
   - "page_num": номер страницы из [PAGE X]
   - "confidence_type": одно из ["Стандарт / Мета-анализ", "Клинический / Экспериментальный факт", "Обзорное положение"]
   - "modern_standard_note": если приведён устаревший стандарт/протокол (до 2005 г.), укажи "⚠️ Устаревший стандарт: ... | ✅ Действующий стандарт (NASEM 2021 / актуальная ветеринария): ..."; иначе ""
6. Определи библиографию в "detected_citation": {"authors": "...", "year": "...", "title": "...", "journal": "..."}.
7. Если в тексте есть [REFERENCES], выдели ТОП-5 самых ценных первоисточников в "recommended_sources": [{"citation": "...", "why_valuable": "...", "search_query": "..."}].
8. ОБЯЗАТЕЛЬНО ПРИ НАЛИЧИИ ЧИСЛА (ПРОМПТ v1.5, словарь v1.0.9 — если есть маркер + числовой порог с единицей + клинический исход, сформируй гипотезу; если числового порога нет — верни hypotheses: [], не придумывай числа!): если фрагмент содержит чёткую клинико-патогенетическую модель лабораторного биохимического синдрома крови/сыворотки (с числовым или направленным сдвигом), добавь её в массив "hypotheses" (иначе верни "hypotheses": []). Правила для каждой гипотезы:
   - "code": уникальный осмысленный код с префиксом 'hyp_' (например hyp_prepartum_neb_ketosis_risk, hyp_dry_cow_subclinical_hypocalcemia); запрещено использовать sig_* в code;
   - "title": {"ru": "...", "en": "..."};
   - "species_shard": одно из ["cattle","swine","poultry","small_ruminants","equine","pets"]; "age_group": например "adult", "dry_cow" или "calf";
   - "condition_context": строго из ["transition_before_calving","transition_after_calving","dry_off","calf_colostrum_period","lactating","general"] (для -21..0 дней до отёла обязательно ставь "transition_before_calving"!);
   - "core_signs_json": [{"metric": "канон без префикса serum_/blood_: bhb, nefa, ast, ggt, sdh, bilirubin, glucose, urea, tp, alb, igg, ca, p, mg, na, k, zn, cu, se, co, retinol, serum_carotene, vitamin_e, vitamin_c, vitamin_b6, vitamin_b12", "direction": "up|down|any", "degree": "borderline|moderate|marked|critical", "mandatory_group": "из [energy_markers,hepatic_markers,mineral_markers,trace_elements,immunity_markers,protein_markers]", "context_adjust": "опционально из [physiological_in_transition,post_vaccination_window]"}];
   - ЗАПРЕЩЕНО включать в core_signs_json показатели молозива (colostrum_*), молока (milk_*, mun), мочи (urine_*), рубца (rumen_*) или ткани печени (liver_*);
   - "supporting_json": [{"metric": "...", "direction": "up|down|any", "weight": 0.25}] (для предикторов сухостоя добавляй "role": "early_transition", "transition_to": "...", "horizon_days": 14);
   - "refuting_json": [{"metric": "...", "condition": "normal", "penalty": 0.3}] (ОБЯЗАТЕЛЬНО минимум 1 элемент; если автор не привёл внешний контр-симптом — укажи {"metric": "<основной показатель ядра>", "condition": "normal", "penalty": 0.3});
   - "missing_hints_json": [{"metric": "...", "why": "что добрать для дифференциации"}] (минимум 1 элемент);
   - "signals_out_json": [{"target_module": "из [biochemistry_cattle,rations_cattle,colostrum,cmr_calves,abx_eucast,pbpk_withdrawal,elisa_serology,necropsy_vlm,vaccines_registry]", "signal_code": "из [sig_energy_deficit_group,sig_hypocalcemia_risk,sig_colostrum_igg_low_group,sig_hepatic_stress_group,sig_rumen_dysfunction_group,sig_immunity_low_group,sig_vitamin_mineral_deficit_group]", "severity": "moderate"}];
   - ЗАПРЕЩЕНО заполнять alternative_id или выдумывать mf_id.
9. Верни ТОЛЬКО валидный JSON: {"detected_citation": {...}, "cards": [...], "hypotheses": [...], "recommended_sources": [...]}."""

def load_deepseek_api_key() -> str:
    k = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if k:
        return k
    try:
        import streamlit as st
        if "DEEPSEEK_API_KEY" in st.secrets:
            return str(st.secrets["DEEPSEEK_API_KEY"]).strip()
    except Exception:
        pass
    if ENV_LOCAL_FILE.exists():
        for ln in ENV_LOCAL_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.strip().startswith("DEEPSEEK_API_KEY="):
                return ln.strip().split("=", 1)[1].strip().strip('"').strip("'")
    return ""

def save_env_key_locally(api_key_or_env_bytes: str | bytes) -> str:
    key_val = ""
    if isinstance(api_key_or_env_bytes, bytes):
        txt = api_key_or_env_bytes.decode("utf-8", errors="ignore")
        for ln in txt.splitlines():
            if "DEEPSEEK_API_KEY" in ln and "=" in ln:
                key_val = ln.split("=", 1)[1].strip().strip('"').strip("'")
                break
    else:
        key_val = str(api_key_or_env_bytes).strip()
    if key_val:
        ENV_LOCAL_FILE.write_text(f"DEEPSEEK_API_KEY={key_val}\n", encoding="utf-8")
        os.environ["DEEPSEEK_API_KEY"] = key_val
    return key_val

def extract_pages_from_uploaded_doc(uploaded_file) -> List[Dict[str, Any]]:
    """Мультиформатный экстрактор на базе kb_engine (PDF + RapidOCR + колонки + Markdown-таблицы, DOCX, XLSX/CSV, HTML, TXT, сканы)."""
    if uploaded_file is None:
        return []
    from kb_engine.multiformat_loader import load_document_pages
    return load_document_pages(uploaded_file.name, uploaded_file.getvalue())



CORE_REG_STANDARDS = [
    ("EUCAST Vet / CLSI VET08: Пограничные МПК (S/I/R) для Mannheimia haemolytica и Pasteurella multocida при респираторных болезнях КРС (флорфеникол, тулатромицин, тилмикозин, цефтиофур, энрофлоксацин, окситетрациклин)", "Калибровка модуля Антибиотики (EUCAST) для КРС"),
    ("EUCAST Vet / CLSI VET08: Пограничные МПК (S/I/R) для Staphylococcus aureus, Streptococcus uberis и E. coli при маститах КРС (пенициллин, амоксициллин/клавуланат, цефалексин, пирлимицин, энрофлоксацин)", "Калибровка модуля Антибиотики (EUCAST) при мастите"),
    ("EUCAST Vet / CLSI VET08: Пограничные МПК (S/I/R) для Actinobacillus pleuropneumoniae и Streptococcus suis у свиней (амоксициллин, доксициклин, флорфеникол, тиамулин, цефтиофур)", "Калибровка модуля Антибиотики для свиноводства"),
    ("EUCAST Vet / CLSI VET08: Пограничные МПК (S/I/R) для E. coli (APEC) и Salmonella spp. у птицы (колистин, энрофлоксацин, доксициклин, амоксициллин, фосфомицин)", "Калибровка модуля Антибиотики для птицеводства"),
    ("ТР ТС 021/2011 и Решение Коллегии ЕЭК № 28: МДУ (MRL) остатков тетрациклинов (окситетрациклин, доксициклин, хлортетрациклин) в сыром молоке (0.01 мг/кг), мясе (0.1 мг/кг), печени (0.3 мг/кг), почках (0.6 мг/кг)", "Эталонные пороги MRL для модуля ПБФК"),
    ("Решение Коллегии ЕЭК № 28 и EMA MRL: МДУ (MRL) остатков цефалоспоринов (цефтиофур 0.1 мг/кг молоко, цефапирин, цефквином 0.02 мг/кг молоко) и бета-лактамов в продукции животноводства", "Эталонные пороги MRL бета-лактамов для ПБФК"),
    ("Решение Коллегии ЕЭК № 28 и EMA MRL: МДУ (MRL) остатков фторхинолонов (энрофлоксацин + ципрофлоксацин 0.1 мг/кг молоко и мышцы, марбофлоксацин 0.075 мг/кг молоко) и макролидов (тилозин, тулатромицин, тилмикозин)", "Эталонные пороги MRL фторхинолонов и макролидов"),
    ("Решение Коллегии ЕЭК № 28 и EMA MRL: МДУ (MRL) остатков аминогликозидов (гентамицин, неомицин, стрептомицин), сульфаниламидов (0.1 мг/кг молоко/мясо) и фениколов (флорфеникол 0.2 мг/кг мышцы, запрет в товарном молоке)", "Эталонные пороги MRL аминогликозидов и фениколов"),
    ("Решение Коллегии ЕЭК № 28: МДУ (MRL) антигельминтиков (ивермектин, альбендазол, фенбендазол, левамизол) и кокцидиостатиков (толтразурил, диклазурил, монензин, салиномицин) в мясе, печени, молоке и яйце", "Эталонные пороги MRL антипаразитарных средств"),
    ("NASEM 2021 и WOAH Terrestrial Manual: Стандарты пассивного трансфера иммунитета у новорождённых телят (целевой IgG сыворотки крови >= 10–15 г/л через 24–48 ч, общий белок сыворотки >= 5.5 г/дл, Brix >= 8.4%, выпойка молозива >= 150–200 г IgG в первые 2 часа)", "Эталонные пороги Банка молозива и выпойки телят"),
    ("СТБ 1598 и Технический регламент ЕАЭС ТР ТС 033/2013: Критерии качества сырого коровьего молока сорта Экстра и Высший (КМАФАнМ <= 100 тыс. КОЕ/см3, соматические клетки <= 250–400 тыс./см3, кислотность 16–18 °Т, отсутствие ингибирующих веществ)", "Эталонные пороги сортировки молока и выпойки"),
    ("EUCAST Vet / CLSI VET08: Пограничные МПК (S/I/R) для Mycoplasma bovis и Histophilus somni при респираторных инфекциях КРС (тулатромицин, гамитромицин, тилдипирозин, флорфеникол, доксициклин)", "Калибровка Антибиотики (EUCAST) при микоплазмозе КРС"),
    ("EUCAST Vet / CLSI VET08: Пограничные МПК (S/I/R) для Klebsiella pneumoniae и Enterobacter cloacae при колимастите КРС (цефтиофур, энрофлоксацин, марбофлоксацин, гентамицин, триметоприм/сульфаметоксазол)", "Калибровка Антибиотики при колимастите КРС"),
    ("EUCAST Vet / CLSI VET08: Пограничные МПК (S/I/R) для Trueperella pyogenes и Fusobacterium necrophorum при эндометритах и некробактериозе КРС (амоксициллин, цефтиофур, окситетрациклин, линкомицин)", "Калибровка Антибиотики при эндометрите"),
    ("EUCAST Vet / CLSI VET08: Пограничные МПК (S/I/R) для Pasteurella multocida, Bordetella bronchiseptica и Glaesserella parasuis у свиней (флорфеникол, тулатромицин, амоксициллин, тилмикозин, цефтиофур)", "Калибровка Антибиотики для свиноводства"),
    ("EUCAST Vet / CLSI VET08: Пограничные МПК (S/I/R) для Brachyspira hyodysenteriae и Lawsonia intracellularis при дизентерии и илеите свиней (тиамулин, валнемулин, тилозин, доксициклин, линкомицин)", "Калибровка Антибиотики при кишечных инфекциях свиней"),
    ("EUCAST Vet / CLSI VET08: Пограничные МПК (S/I/R) для Clostridium perfringens, Ornithobacterium rhinotracheale и Mycoplasma gallisepticum у птицы (амоксициллин, тилозин, тиамулин, доксициклин, энрофлоксацин)", "Калибровка Антибиотики в птицеводстве"),
    ("EUCAST Vet / CLSI VET08: Правила интерпретации фенотипов резистентности ESBL/AmpC и MRSA у ветеринарных изолятов (запрет бета-лактамов при ESBL, маркер цефокситин для mecA у S. aureus)", "Правила исключения антибиотиков при ESBL/MRSA"),
    ("Решение Коллегии ЕЭК № 28 и ТР ТС 021/2011: МДУ (MRL) пенициллинов (бензилпенициллин 0.004 мг/кг молоко и 0.05 мг/кг мясо, амоксициллин 0.004 мг/кг молоко и 0.05 мг/кг мясо, ампициллин 0.004 мг/кг молоко)", "Пороги MRL пенициллинов для ПБФК"),
    ("Решение Коллегии ЕЭК № 28 и EMA MRL: МДУ (MRL) линкозамидов (линкомицин 0.15 мг/кг молоко и 0.1 мг/кг мышцы, клиндамицин, пирлимицин 0.1 мг/кг молоко)", "Пороги MRL линкозамидов для ПБФК"),
    ("Решение Коллегии ЕЭК № 28 и EMA MRL: МДУ (MRL) плевромутилинов (тиамулин 0.1 мг/кг мышцы свиней/птицы и 0.5 мг/кг печень, валнемулин 0.05 мг/кг мышцы свиней)", "Пороги MRL плевромутилинов для ПБФК"),
    ("Решение Коллегии ЕЭК № 28 и EMA MRL: МДУ (MRL) полимиксинов (колистин 0.05 мг/кг молоко, 0.15 мг/кг мышцы, 0.2 мг/кг почки, 0.3 мг/кг яйцо) и полипептидов (бацитрацин 0.1 мг/кг молоко)", "Пороги MRL колистина для ПБФК"),
    ("Решение Коллегии ЕЭК № 28 и EMA MRL: МДУ (MRL) амфениколов (тиамфеникол 0.05 мг/кг молоко и мышцы; флорфеникол 0.2 мг/кг мышцы КРС, 0.3 мг/кг мышцы свиней, 0.1 мг/кг мышцы птицы)", "Пороги MRL амфениколов по видам для ПБФК"),
    ("Решение Коллегии ЕЭК № 28 и EMA MRL: МДУ (MRL) нитроимидазолов и нитрофуранов (полный запрет метронидазола, диметридазола, фуразолидона и нитрофурантоина у продуктивных животных в ЕАЭС)", "Регламентный запрет нитрофуранов/нитроимидазолов в ПБФК"),
    ("Решение Коллегии ЕЭК № 28 и EMA MRL: МДУ (MRL) НПВС в молоке и мясе КРС (флуниксин 0.04 мг/кг молоко и 0.02 мг/кг мышцы, мелоксикам 0.015 мг/кг молоко и 0.02 мг/кг мышцы, кетопрофен 0.05 мг/кг молоко)", "Пороги MRL НПВС в ПБФК"),
    ("Решение Коллегии ЕЭК № 28 и EMA MRL: МДУ (MRL) гормональных и утеротонических средств в молоке и мясе (окситоцин, прогестерон, эстрадиол, кленбутерол — запрет бета-агонистов в ЕАЭС)", "Регламентные пороги гормональных препаратов в ПБФК"),
    ("ТР ТС 021/2011 (Приложение 3): Допустимые уровни токсичных элементов и микотоксинов в молоке, мясе и кормах (афлатоксин М1 в молоке <= 0.0005 мг/кг, свинец, кадмий, мышьяк, ртуть)", "Контроль токсикологической безопасности молока и мяса"),
    ("ТР ТС 033/2013 и СТБ 1598: Требования к температуре приёмки сырого молока (не выше +4..+6 °C), плотности (не менее 1027 кг/м3) и белку/жиру для сортов Экстра, Высший и Первый", "Нормативы приёмки и сортировки молока"),
    ("NASEM 2021 (Dairy Cattle): Потребность новорождённых телят в энергии и протеине ЗЦМ и стартера для среднесуточного привеса 700–900 г/сут (СВ ЗЦМ 12.5–15%, осмоляльность <= 400–450 мОсм/кг)", "Калибровка модуля ЗЦМ и кормление телят"),
    ("NASEM 2021 (Dairy Cattle): Нормы минерально-витаминного питания сухостойных коров в транзитный период (-21..0 дн.) для профилактики гипокальциемии и кетоза (DCAD от -100 до -150 мЭкв/кг СВ, Mg 0.40–0.45%, витамин E 1500–2000 МЕ/сут)", "Калибровка рационов транзитного периода КРС"),
    ("NASEM 2021 (Dairy Cattle): Нормы аминокислотного баланса высокопродуктивных коров (соотношение обменного лизина и метионина 2.8–3.0 : 1, Lys 6.8–7.2% MP, Met 2.3–2.5% MP)", "Калибровка балансировки протеина и аминокислот рационов КРС"),
    ("NASEM 2021 (Dairy Cattle): Пороги риска субклинического ацидоза рубца (SARA) в рационе лактирующих коров (крахмал <= 26–28% СВ, NDF >= 28–30% СВ, физически эффективная peNDF >= 20–22% СВ)", "Калибровка рубцовой безопасности в Рационах КРС"),
    ("Биохимия крови КРС (референсные пороги транзитного периода): субклинический кетоз (BHB >= 1.2 ммоль/л, клинический >= 3.0 ммоль/л), мобилизация жира (НЭЖК/NEFA >= 0.4 ммоль/л до отёла и >= 0.7 ммоль/л после отёла)", "Эталонные пороги кетоза и НЭЖК в Биохимии крови КРС"),
    ("Биохимия крови КРС (печёночный профиль и белковый обмен): пороги жирового гепатоза (АСТ > 110–130 Ед/л, ГГТ > 35–40 Ед/л, общий билирубин > 8.5 мкмоль/л, альбумин < 30 г/л, мочевина 3.3–6.7 ммоль/л)", "Эталонные пороги гепатопатий и белка в Биохимии крови КРС"),
    ("Биохимия крови КРС (макро- и микроэлементный профиль): субклиническая гипокальциемия (общий Ca < 2.0 ммоль/л, ионизированный Ca2+ < 1.0 ммоль/л), гипомагниемия (< 0.75 ммоль/л), фосфор (1.45–2.10 ммоль/л), селен (> 0.08 мг/л)", "Эталонные пороги минерального обмена в Биохимии крови КРС"),
    ("WOAH Terrestrial Manual (Bovine Viral Diarrhoea): Диагностика персистентно инфицированных животных (PI BVDV) — обязательное двукратное тестирование ПЦР или антиген-ИФА с интервалом 3–4 недели для исключения транзиторной виремии", "Эталонный протокол выявления PI-животных ВД-БС"),
    ("WOAH Terrestrial Manual (Infectious Bovine Rhinotracheitis): Дифференциация вакцинного и полевого иммунитета против BoHV-1 с помощью маркерных gE-негативных вакцин и gE-ИФА тестов", "Эталонный протокол DIVA-контроля при ИРТ КРС"),
    ("WOAH Terrestrial Manual (Foot and Mouth Disease / Lumpy Skin Disease): Критерии серологического мониторинга поствакцинального иммунитета и правила буферных зон при ящуре и заразном узелковом дерматите КРС", "Регламент мониторинга особо опасных болезней КРС"),
    ("WOAH Terrestrial Manual (Brucellosis & Tuberculosis): Алгоритм плановой аллергической (ППД-туберкулин) и серологической (РА, РСК, ИФА, РБП) диагностики туберкулёза и бруцеллёза КРС в благополучных хозяйствах", "Обязательный ветеринарно-санитарный регламент КРС"),
    ("WOAH Terrestrial Manual (Porcine Reproductive and Respiratory Syndrome): Интерпретация ИФА (S/P >= 0.4) и ПЦР-типирования европейского (PRRSV-1) и североамериканского (PRRSV-2) генотипов при вспышках РРСС у свиней", "Эталонный протокол диагностики при РРСС свиней"),
    ("WOAH Terrestrial Manual (Porcine Circovirus Diseases): Пороги вирусной нагрузки ЦВС-2 (PCV2 >= 10^6–10^7 копий ДНК/мл сыворотки) для подтверждения синдрома мультисистемного истощения поросят (PMWS)", "Эталонный критерий значимости цирковируса свиней"),
    ("WOAH Terrestrial Manual (Classical & African Swine Fever): Регламент экстренного отбора проб и ПЦР-верификации при подозрении на АЧС и КЧС у свиней, оценка поствакцинальных титров КЧС", "Противоэпизоотический регламент свиноводства"),
    ("WOAH Terrestrial Manual (Newcastle Disease & Avian Influenza): Критерии эпизоотической безопасности и контроля поствакцинальных титров РТГА (защитный титр >= 4 log2) при болезни Ньюкасла и гриппе птиц", "Эталонный протокол серомониторинга птицеводства"),
    ("WOAH Terrestrial Manual (Infectious Bursal Disease): Расчёт оптимального дня вакцинации цыплят против болезни Гамборо по формуле Девентера на основе титров материнских антител ИФА (MDA)", "Эталонный алгоритм расчёта окна вакцинации птицы"),
    ("WOAH Terrestrial Manual (Infectious Bronchitis Virus): Типирование вариантных штаммов ИБК (Massachusetts, 793B/4-91, QX, Variant 2) методом ПЦР и принцип протектотипов для перекрёстной защиты", "Эталонный протокол подбора вакцин против ИБК птицы"),
    ("Ветеринарно-санитарные правила хранения и транспортировки иммунобиологических препаратов (холодовая цепь +2..+8 °C): критические пороги замораживания адъювантных вакцин и сроки использования после вскрытия флакона", "Аудит холодовой цепи в модуле вакцинаций"),
    ("Протокол санации и дезинфекции животноводческих помещений (принцип «пусто — занято»): экспозиция, рабочие концентрации и контроль качества дезинфекции по выделению санитарно-показательных микроорганизмов (E. coli, S. aureus)", "Эталонный протокол разрыва путей передачи инфекций"),
    ("Правила отбора, консервации и транспортировки патологического материала и крови в ветеринарную лабораторию (температурный режим, сроки доставки до ПЦР, бакпосева и биохимии)", "Регламент преаналитического этапа для ИИ-Помощника"),
    ("Стандарты оценки микроклимата животноводческих помещений для КРС и телят (ПДК аммиака <= 10–15 мг/м3, сероводорода <= 5 мг/м3, углекислого газа <= 0.15–0.20%, скорость движения воздуха 0.15–0.3 м/с, относительная влажность 60–75%)", "Калибровка оценки условий содержания в ИИ-Помощнике"),
    ("WOAH Terrestrial Manual (2024–2026): Стандарты лабораторной диагностики вирусных и бактериальных болезней КРС (ИРТ BoHV-1, ВД-БС BVDV 1/2, ПГ-3, РСВ, пастереллёз, клостридиозы — правила отбора парных сывороток ИФА и ПЦР)", "Эталонный протокол лабораторной диагностики КРС"),
]

def seed_core_regulatory_standards_backlog() -> int:
    items = load_recommended_sources_backlog()
    seen = {str(x.get("rec_hash", "")) for x in items}
    added = 0
    for cit, why in CORE_REG_STANDARDS:
        rh = hashlib.md5(cit.lower().encode("utf-8")).hexdigest()[:12]
        if rh in seen: continue
        items.append({"rec_hash": rh, "citation": cit, "why_valuable": why, "priority": "mandatory_standard", "status": "В поиске", "added_at": datetime.now().isoformat(timespec="seconds")})
        seen.add(rh); added += 1
    if added > 0:
        Path("knowledge_core/recommended_sources_backlog.jsonl").parent.mkdir(parents=True, exist_ok=True)
        Path("knowledge_core/recommended_sources_backlog.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in items) + "\n", encoding="utf-8")
    return added

def run_mandatory_standards_queue(api_key: str, limit: int = 0, max_minutes: float = 0.0, progress_cb=None, stop_check_cb=None) -> Dict[str, Any]:
    items = load_recommended_sources_backlog()
    active = [it for it in items if it.get("status") == "В поиске" and it.get("priority") == "mandatory_standard"]
    tot_q = len(active) if (not limit or int(limit) <= 0) else min(int(limit), len(active))
    t0_q = time.time(); done_items = 0; saved_cards = 0; tot_usd = 0.0; stopped_r = ""
    while done_items < tot_q:
        if stop_check_cb:
            sr = stop_check_cb()
            if sr: stopped_r = sr; break
        if max_minutes > 0 and (time.time() - t0_q) >= max_minutes * 60.0:
            stopped_r = "time_limit"; break
        if progress_cb:
            progress_cb(done_items + 1, tot_q, f"Генерация пачки стандартов [{done_items+1}..{min(tot_q, done_items+3)} из {tot_q}]...")
        try:
            gen_c, st_g = generate_cards_from_mandatory_backlog(api_key)
            tot_usd = round(tot_usd + float(st_g.get("usd", 0.0)), 5)
            if gen_c:
                sv = save_verified_cards_to_kb(gen_c, "Реестр действующих стандартов 2026 (NASEM / CLSI / EUCAST / ЕАЭС)")
                saved_cards += int(sv.get("saved", len(gen_c)))
                done_items += len(gen_c)
            else:
                done_items += 3
        except Exception:
            _it_all = load_recommended_sources_backlog()
            _sk = 0
            for _x in _it_all:
                if _x.get("status") == "В поиске" and _x.get("priority") == "mandatory_standard":
                    _x["status"] = "⚠️ Сбой JSON (повторить)"; _sk += 1
                    if _sk >= 3: break
            Path("knowledge_core/recommended_sources_backlog.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in _it_all) + "\n", encoding="utf-8")
            done_items += 3
    rem_now = sum(1 for it in load_recommended_sources_backlog() if it.get("status") == "В поиске" and it.get("priority") == "mandatory_standard")
    return {"saved_cards": saved_cards, "remaining": rem_now, "usd": tot_usd, "stopped_reason": stopped_r}

def prescan_document_value_and_cost(pages: List[Dict[str, Any]], file_bytes: bytes = b"", file_name: str = "", workers: int = 4) -> Dict[str, Any]:
    """Предварительный рентген (0 токенов): проверка на дубль источника (даже переименованного!), OCR-диагностика, ценность и смета."""
    file_sha = hashlib.sha256(file_bytes).hexdigest() if file_bytes else ""
    useful_pages, skipped_pages, ocr_pages, unreadable_scans = [], [], [], []
    ref_tail_parts: List[str] = []
    all_nums = lang_en_hits = lang_ru_hits = 0

    for p in pages:
        raw_t = p.get("text", "")
        layer = p.get("layer", "text")
        if layer == "ocr":
            ocr_pages.append(p["page"])
        elif layer == "scan_no_ocr":
            unreadable_scans.append(p["page"])
            continue

        m_ref = re.search(r"\n(?:REFERENCES|СПИСОК ЛИТЕРАТУРЫ)\b(.*)", raw_t, flags=re.IGNORECASE | re.DOTALL)
        if m_ref:
            ref_tail_parts.append(m_ref.group(1).strip()[:2500])
        t = re.sub(r"\n(?:REFERENCES|СПИСОК ЛИТЕРАТУРЫ)\b.*", "", raw_t, flags=re.IGNORECASE | re.DOTALL).strip()
        low = t.lower()

        nums = re.findall(r"\d+(?:[.,]\d+)?\s*(?:%|percent|°c|г/л|г/дл|ммоль|мкмоль|мг|мкг|мл|мдж|кг|г|л|ч|мин|сут|дн|мес|нед|см|мм|ед|ме|mmol|mg/dl|mg|mcg|ug|ng|g/l|ml|kg|mj|grams|units|iu|days|day|weeks|week|months|hours|hour|inches|gall|pint|ribs)", low)
        all_nums += len(nums)
        lang_en_hits += len(re.findall(r"\b(?:the|and|cattle|calves|liver|blood|milk|diet|study)\b", low))
        lang_ru_hits += len(re.findall(r"\b(?:и|в|на|для|коров|телят|кров|печен|рацион|исследован)\b", low))
        from kb_engine.text_sanitizer import classify_page_garbage
        is_trash, _ = classify_page_garbage(t)
        if is_trash:
            skipped_pages.append(p["page"])
        else:
            useful_pages.append({"page": p["page"], "text": t, "layer": layer})

    sample_norm = re.sub(r"\W+", "", "".join(p["text"][:1000] for p in useful_pages[:3]).lower())
    text_fp = hashlib.md5(sample_norm.encode("utf-8")).hexdigest() if sample_norm else ""

    dup_warning = ""
    if SOURCES_REGISTRY_FILE.exists() and (file_sha or text_fp):
        for ln in SOURCES_REGISTRY_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not ln.strip():
                continue
            try:
                reg = json.loads(ln)
                if file_sha and reg.get("file_sha256") == file_sha:
                    dup_warning = f"🛑 **ДУБЛЬ ФАЙЛА (100% совпадение SHA-256):** этот документ уже был обработан {reg.get('processed_at')} под именем «{reg.get('file_name')}» (извлечено {reg.get('cards_count')} карточек). Повторный запуск не требуется!"
                    break
                if text_fp and reg.get("text_fingerprint") == text_fp:
                    dup_warning = f"🛑 **ДУБЛЬ СОДЕРЖИМОГО (100% совпадение текста):** этот источник уже есть в базе (обработан {reg.get('processed_at')} как «{reg.get('file_name')}», {reg.get('cards_count')} карточек), хотя текущий файл называется иначе!"
                    break
            except Exception:
                pass

    tot_chars = sum(len(p["text"]) for p in useful_pages)
    batches_cnt = 0
    tbl_chunks_extra = 0
    i_u = 0
    while i_u < len(useful_pages):
        ut = useful_pages[i_u].get("text", "")
        is_tbl = len(re.findall(r"\d+(?:[.,]\d+)?\s*[-–]\s*\d+(?:[.,]\d+)?", ut)) >= 6 or bool(re.search(r"(?:таблица\s*4\.|приложение\s*[235])", ut.lower()))
        if is_tbl:
            lns_u = [ln for ln in ut.splitlines() if ln.strip()]
            n_ch = max(1, (max(1, len(lns_u) - 4) + 13) // 14)
            batches_cnt += n_ch
            tbl_chunks_extra += max(0, n_ch - 1)
            i_u += 1
        else:
            batches_cnt += 1
            i_u += 2
    est_in_tok = max(1, round((tot_chars + tbl_chunks_extra * 380) / 3.0))
    est_out_tok = round(est_in_tok * (1.75 if tbl_chunks_extra else 1.45))
    rec_workers = min(8, max(2, batches_cnt + (1 if ocr_pages else 0))) if batches_cnt else 2
    eff_workers = int(workers) if workers and int(workers) > 0 else rec_workers
    pr = DS_PRICING["deepseek-chat"]
    hit_ratio = max(0.0, (batches_cnt - 1) / max(1, batches_cnt)) * 0.75
    est_usd = round((est_in_tok * ((1.0 - hit_ratio) * pr["miss"] + hit_ratio * pr["hit"]) + est_out_tok * pr["out"]) / 1_000_000.0, 5)
    mech_hits = sum(len(re.findall(r"\b(?:ингиб|актив|повыш|сниж|синтез|метабол|клиренс|патоген|терап|доза|фермент|печен|inhib|activ|increas|decreas|metabol|clearan|pathogen|therap|dose|enzyme|hepatic|liver)\w*", p["text"].lower())) for p in useful_pages)
    density_pct = min(98, max(35, round(52 + min(26, (all_nums / max(1, len(useful_pages))) * 3.0) + min(20, (mech_hits / max(1, len(useful_pages))) * 1.5))))
    yrs = [int(y) for y in re.findall(r"\b(19[6-9]\d|20[0-2]\d)\b", "\n".join(x["text"][:1500] for x in useful_pages[:2]))]
    src_year = min(yrs) if yrs else None
    full_u_low = "\n".join(x["text"][:3000] for x in useful_pages[:12]).lower()
    vet_hits = len(re.findall(r"\b(?:cattle|bovine|cow|cows|calf|calves|heifer|dairy|swine|porcine|pig|piglet|poultry|broiler|hen|avian|ovine|sheep|goat|equine|horse|veterinar\w*|livestock|rumen|colostrum|mastitis|ketosis|nefa|bhb|ration|forage|silage|pbpk|коров\w*|телят\w*|телк\w*|тёлк\w*|бычк\w*|крс|свин\w*|порос\w*|птиц\w*|бройлер\w*|несушк\w*|овц\w*|коз\w*|лошад\w*|ветеринар\w*|животновод\w*|рацион\w*|молозив\w*|мастит\w*|кетоз\w*|рубец|рубц\w*|сыворотк\w*\s+крови)\b", full_u_low))
    offtopic_hits = len(re.findall(r"\b(?:хрусталик\w*|катаракт\w*|постмортальн\w*|танатолог\w*|судебн\w*\s+медиц\w*|коршун\w*|канюк\w*|поганк\w*|макак\w*|примат\w*|пациент\w*\s+больниц\w*|онколог\w*\s+человек\w*|eye\s+lens|cataract|postmortem|forensic|macaque|human\s+patients|clinical\s+trial\s+in\s+humans|ocean\s+acidification|wild\s+birds)\b", full_u_low))
    domain_warning = ""
    if useful_pages and ((offtopic_hits >= 3 and vet_hits <= 1) or (len(useful_pages) >= 3 and vet_hits == 0)):
        domain_warning = f"⛔ **НЕЦЕЛЕВОЙ ИСТОЧНИК (не рекомендуется к обработке):** в тексте отсутствует профильная тематика ветеринарии / животноводства (профильных маркеров: {vet_hits}, непрофильных: {offtopic_hits}). Загрузка засорит базу знаний."
    _det_lang = "Не определён (требуется OCR)" if (lang_en_hits == 0 and lang_ru_hits == 0) else ("EN (Английский)" if lang_en_hits > lang_ru_hits else "RU (Русский)")
    return {
        "file_name": file_name, "source_year": src_year, "file_sha256": file_sha, "text_fingerprint": text_fp, "dup_warning": dup_warning, "domain_warning": domain_warning, "vet_hits": vet_hits,
        "total_pages": len(pages), "useful_pages": useful_pages, "skipped_pages": skipped_pages,
        "ocr_pages": ocr_pages, "unreadable_scans": unreadable_scans, "references_tail": "\n".join(ref_tail_parts)[:3000],
        "batches_cnt": batches_cnt, "recommended_workers": rec_workers, "metrics_detected": all_nums, "value_score_pct": density_pct,
        "language": _det_lang,
        "est_in_tokens": est_in_tok, "est_out_tokens": est_out_tok, "est_usd": est_usd,
        "est_byn": round(est_usd * USD_TO_BYN, 4), "est_sec": round(max(3.5, (batches_cnt / max(1, eff_workers)) * 4.5), 1),
    }

def _init_cache_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(LLM_CACHE_DB), timeout=60.0)
    conn.execute("CREATE TABLE IF NOT EXISTS llm_cache (cache_key TEXT PRIMARY KEY, model TEXT, response_json TEXT, created_at TEXT)")
    conn.commit()
    return conn

def _select_model_for_batch(batch_text: str, routing_mode: str) -> str:
    """В режиме auto первичный проход идёт через быстрый deepseek-chat; reasoner подключается точечно на жёлтые карточки."""
    if routing_mode == "deepseek-reasoner":
        return "deepseek-reasoner"
    return "deepseek-chat"

def _call_deepseek_single_batch(batch_text: str, api_key: str, model_name: str = "deepseek-chat", custom_sys: str = DEEPSEEK_STATIC_SYSTEM_PROMPT) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    c_key = hashlib.sha256((model_name + custom_sys + batch_text).encode("utf-8")).hexdigest()
    conn = _init_cache_db()
    try:
        row = conn.execute("SELECT response_json FROM llm_cache WHERE cache_key = ?", (c_key,)).fetchone()
        if row:
            return json.loads(row[0]), {"cached": True, "model": model_name, "in_hit": 0, "in_miss": 0, "out": 0, "usd": 0.0, "byn": 0.0}
    finally:
        conn.close()

    payload_dict: Dict[str, Any] = {
        "model": model_name,
        "max_tokens": 8192,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": custom_sys},
            {"role": "user", "content": f"Выполни задачу строго по правилам:\n\n{batch_text}"},
        ],
    }
    if model_name == "deepseek-chat":
        payload_dict["temperature"] = 0.0
    payload_dict["max_tokens"] = 8192
    payload = json.dumps(payload_dict).encode("utf-8")

    last_err = ""
    for attempt in range(2):
        try:
            ds_endpoint = "https://" + ".".join(("api", "deepseek", "com")) + "/chat/completions"
            req = urllib.request.Request(ds_endpoint, data=payload, headers={"User-Agent": "BioExpertPortal/1.0", "Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": "BioExpertPortal/1.0", "Accept": "application/json"}, method="POST")
            with _requests_urlopen(req, timeout=((15, 65) if model_name == "deepseek-reasoner" else (10, 45))) as resp:
                raw_ans = json.loads(resp.read().decode("utf-8"))
            _raw_c = str(raw_ans["choices"][0]["message"]["content"] or "").strip()
            _raw_c = re.sub(r"^```(?:json)?\s*|\s*```$", "", _raw_c, flags=re.I)
            try: parsed_json = json.loads(_raw_c)
            except Exception: parsed_json = json.loads(re.sub(r"(?<!\\)\n", "\\n", _raw_c[ _raw_c.find("{") : _raw_c.rfind("}")+1 ]))
            usage = raw_ans.get("usage", {})
            in_hit = int(usage.get("prompt_cache_hit_tokens", 0))
            in_miss = int(usage.get("prompt_cache_miss_tokens", usage.get("prompt_tokens", 0) - in_hit))
            out_tok = int(usage.get("completion_tokens", 0))
            pr = DS_PRICING.get(model_name, DS_PRICING["deepseek-chat"])
            usd_cost = round((in_hit * pr["hit"] + in_miss * pr["miss"] + out_tok * pr["out"]) / 1_000_000.0, 6)
            byn_cost = round(usd_cost * USD_TO_BYN, 5)
            stat = {"cached": False, "model": model_name, "in_hit": in_hit, "in_miss": in_miss, "out": out_tok, "usd": usd_cost, "byn": byn_cost}

            conn_w = _init_cache_db()
            try:
                conn_w.execute("INSERT OR REPLACE INTO llm_cache VALUES (?, ?, ?, ?)", (c_key, model_name, json.dumps(parsed_json, ensure_ascii=False), datetime.now().isoformat(timespec="seconds")))
                conn_w.commit()
            finally:
                conn_w.close()

            with TOKEN_LEDGER_FILE.open("a", encoding="utf-8") as f_led:
                f_led.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), **stat}) + "\n")
            return parsed_json, stat
        except Exception as exc:
            last_err = str(exc)
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Ошибка DeepSeek API после 3 попыток: {last_err}")

def _route_card_to_kc_file(card: Dict[str, Any]) -> Path:
    """Распределяет карточку в тематический слой knowledge_core/*.jsonl через kb_engine."""
    from kb_engine.nlp_normalizer import route_card_filename
    return KC_DIR / route_card_filename(card)

def verify_yellow_card_with_reasoner(card: Dict[str, Any], api_key: str) -> Dict[str, Any]:
    """Индивидуальная проверка и доуточнение спорной карточки (🟡) через deepseek-reasoner строго по фактам."""
    sys_r = (
        "Ты — научный верификатор (ветеринария, биохимия, кормление КРС/животных). "
        "Проверь спорную карточку строго по исходной цитате и современным научным стандартам (NASEM 2021, CLSI, EUCAST). "
        "ЗАПРЕЩЕНО выдумывать факты! Уточни формулировку, проверь цифры и при необходимости заполни modern_standard_note. "
        "Верни ТОЛЬКО JSON: {\"fact_summary\": \"...\", \"pathogenesis_chain\": \"...\", \"modern_standard_note\": \"...\", \"verified_ok\": true}"
    )
    q_txt = f"Карточка: {json.dumps(card, ensure_ascii=False)}"
    try:
        res_j, _ = _call_deepseek_single_batch(q_txt, api_key, "deepseek-reasoner", custom_sys=sys_r)
    except Exception:
        return dict(card)
    upd = dict(card)
    if res_j.get("fact_summary"):
        upd["fact_summary"] = res_j["fact_summary"]
    if res_j.get("pathogenesis_chain"):
        upd["pathogenesis_chain"] = res_j["pathogenesis_chain"]
    if "modern_standard_note" in res_j:
        upd["modern_standard_note"] = res_j["modern_standard_note"]
    if res_j.get("verified_ok"):
        upd["status"] = "confirmed"
        upd["traffic_light"] = "green"
    upd["audit_status"] = "green" if res_j.get("verified_ok") else "yellow"
    upd["audit_reason"] = "Подтверждено и уточнено DeepSeek Reasoner"
    upd["extracted_by_model"] = "deepseek-reasoner"
    return upd

def _make_unique_mf_id(offset: int) -> str:
    d_tag = datetime.now().strftime("%y%m%d")
    mx = 0
    for jf in KC_DIR.glob("kb_*.jsonl"):
        for m in re.findall(rf"MF-{d_tag}-(\d+)", jf.read_text(encoding="utf-8", errors="ignore")):
            if int(m) > mx:
                mx = int(m)
    return f"MF-{d_tag}-{(mx + offset):03d}"

def run_deepseek_multithreaded_extraction(
    scan: Dict[str, Any], api_key: str, routing_mode: str = "auto", max_workers: int = 4, fallback_source: str = "", save_brands: bool = True,
) -> Dict[str, Any]:
    """Многопоточная обработка батчей с авто-маршрутизацией chat/reasoner, светофором 🟢/🟡 и поиском первоисточников."""
    useful_pages = scan.get("useful_pages", [])
    batches: List[str] = []
    i = 0
    while i < len(useful_pages):
        pt = useful_pages[i].get("text", "")
        dense = len(re.findall(r"\d+(?:[.,]\d+)?\s*[-–]\s*\d+(?:[.,]\d+)?", pt)) >= 6 or bool(re.search(r"(?:таблица\s*4\.|приложение\s*[235])", pt.lower()))
        if dense:
            pg_num = useful_pages[i]["page"]
            lns = [ln for ln in pt.splitlines() if ln.strip()]
            hdr = "\n".join(lns[:4])
            body = lns[4:] if len(lns) > 4 else lns
            for k in range(0, max(1, len(body)), 14):
                chunk = "\n".join(body[k:k + 14])
                batches.append(f"[PAGE {pg_num} | TABLE_PART {k//14 + 1}]\n{hdr}\n{chunk}")
            i += 1
            continue
        grp = useful_pages[i:i + 2]
        ovl = f"[OVERLAP_PREV]\n{useful_pages[i - 1]['text'][-350:]}\n\n" if i > 0 else ""
        b_s = ovl + "\n\n".join(f"[PAGE {pg['page']}]\n{pg['text']}" for pg in grp)
        if i + 2 >= len(useful_pages) and scan.get("references_tail"):
            b_s += f"\n\n[REFERENCES]\n{scan['references_tail']}"
        batches.append(b_s)
        i += 2

    all_cards: List[Dict[str, Any]] = []
    all_hyps_raw: List[Dict[str, Any]] = []
    rec_sources: List[Dict[str, str]] = []
    cit_found: Dict[str, str] = {}
    tot_stats = {"batches": len(batches), "cache_hits": 0, "chat_batches": 0, "reasoner_batches": 0, "usd": 0.0, "byn": 0.0}

    tot_stats["failed_batches"] = 0
    with ThreadPoolExecutor(max_workers=max(1, min(8, int(max_workers)))) as pool:
        futs = {}
        for idx, b_txt in enumerate(batches):
            chosen_m = _select_model_for_batch(b_txt, routing_mode)
            futs[pool.submit(_call_deepseek_single_batch, b_txt, api_key, chosen_m)] = (idx, chosen_m)
        ordered_res: Dict[int, Tuple[Dict[str, Any], str]] = {}
        for fut in as_completed(futs):
            b_idx, ch_m = futs[fut]
            try:
                parsed_j, st_b = fut.result()
                ordered_res[b_idx] = (parsed_j, ch_m)
                if st_b["cached"]:
                    tot_stats["cache_hits"] += 1
                elif ch_m == "deepseek-reasoner":
                    tot_stats["reasoner_batches"] += 1
                else:
                    tot_stats["chat_batches"] += 1
                tot_stats["usd"] = round(tot_stats["usd"] + st_b["usd"], 6)
                tot_stats["byn"] = round(tot_stats["byn"] + st_b["byn"], 5)
            except Exception:
                tot_stats["failed_batches"] += 1

    for b_idx in sorted(ordered_res.keys()):
        pj, ch_m = ordered_res[b_idx]
        if not cit_found and isinstance(pj.get("detected_citation"), dict):
            cit_found = pj["detected_citation"]
        for rs in pj.get("recommended_sources", []):
            if isinstance(rs, dict) and rs.get("citation"):
                rec_sources.append(rs)
        from kb_engine.quality_gate import evaluate_card_quality
        page_map = {p["page"]: p["text"] for p in useful_pages}
        tot_stats.setdefault("rejected_garbage", 0)
        _b_card_pos = []
        for c in pj.get("cards", []):
            if not isinstance(c, dict):
                continue
            p_txt = page_map.get(c.get("page_num"), "")
            ok_q, rej_r, q_sc = evaluate_card_quality(c, p_txt)
            if ok_q:
                c["_model"] = ch_m
                c["quality_score"] = q_sc
                _b_card_pos.append(len(all_cards))
                all_cards.append(c)
            else:
                tot_stats["rejected_garbage"] += 1
        for h_raw in pj.get("hypotheses", []):
            if isinstance(h_raw, dict) and _b_card_pos:
                h_copy = dict(h_raw)
                h_copy["_card_indices"] = list(_b_card_pos)
                all_hyps_raw.append(h_copy)

    cit_str = ", ".join(v for v in [cit_found.get("authors", ""), cit_found.get("year", ""), cit_found.get("title", "")] if v).strip() or fallback_source
    src_all_txt = "\n".join(p["text"] for p in useful_pages)
    page_ids = {str(p["page"]) for p in useful_pages}
    raw_nums = set(re.findall(r"\d+(?:[.,]\d+)?", src_all_txt.replace(",", ".")))
    src_nums = {n for n in raw_nums if n not in page_ids and not (len(n) == 4 and n.startswith(("19", "20")))}
    extracted_nums = set(re.findall(r"\d+(?:[.,]\d+)?", json.dumps(all_cards, ensure_ascii=False).replace(",", ".")))
    recall_pct = min(100, round(len(src_nums & extracted_nums) / max(1, len(src_nums)) * 100)) if src_nums else 95

    cards: List[Dict[str, Any]] = []
    for idx, c in enumerate(all_cards, 1):
        low_s = str(c.get("fact_summary", "")).lower()
        c_hash = hashlib.md5(re.sub(r"\W+", "", low_s).encode("utf-8")).hexdigest()[:12]
        mod_note = str(c.get("modern_standard_note", "")).strip()
        reasons = []
        if mod_note:
            reasons.append("Устаревший стандарт / требуется сверка норм")
        if not c.get("exact_quote"):
            reasons.append("Нет дословной цитаты")
        if not c.get("pathogenesis_chain"):
            reasons.append("Неполная причинно-следственная цепь")
        if scan.get("source_year") and int(scan["source_year"]) < 2005 and not mod_note:
            reasons.append(f"Источник {scan['source_year']} г. (< 2005) — сверка норм 2026")
        from kb_engine.nlp_normalizer import canon_analyte
        sm_clean = []
        for sm in (c.get("structured_metrics") or []):
            if not isinstance(sm, dict):
                continue
            mn, mx = sm.get("min"), sm.get("max")
            if isinstance(mn, (int, float)) and isinstance(mx, (int, float)) and mn > mx:
                continue
            sm["analyte_canon"] = canon_analyte(str(sm.get("analyte", "")))
            sm_clean.append(sm)
        cards.append({
            "mf_id": _make_unique_mf_id(idx),
            "schema_version": "5.1-machine",
            "structured_metrics": sm_clean,
            "content_hash": c_hash,
            "species": c.get("species", "Общая физиология и биохимия (межвидовая)"),
            "organs": c.get("organs", []),
            "domains": c.get("domains", ["Ветеринария и зоотехния"]),
            "bio_levels": c.get("bio_levels", ["Организменный"]),
            "chain_role": c.get("chain_role", "Физиология / Норма"),
            "fact_summary": c.get("fact_summary", ""),
            "pathogenesis_chain": c.get("pathogenesis_chain", ""),
            "metrics_extracted": c.get("metrics_extracted", []),
            "brand_names": [str(b).strip() for b in (c.get("brand_names") or []) if str(b).strip() and str(b).strip().lower() not in {"кофеин","коразол","адреналин","глюкоза","инсулин","гепарин","атропин","кальция хлорид","натрия хлорид","пенициллин","эритромицин","гентамицин","тетрациклин","линкомицин"}] if save_brands else [],
            "exact_quote": c.get("exact_quote", ""),
            "page_num": c.get("page_num", 1),
            "confidence_type": c.get("confidence_type", "Клинический / Экспериментальный факт"),
            "modern_standard_note": mod_note,
            "extracted_by_model": c.get("_model", "deepseek-chat"),
            "audit_status": "yellow" if reasons else "green",
            "audit_reason": "; ".join(reasons) if reasons else "Авто-верифицировано (100% проверок)",
            "sources": [f"{cit_str} (стр. {c.get('page_num', 1)})"],
        })

    mandatory_stds: List[Dict[str, str]] = []
    for fc in cards:
        mn = fc.get("modern_standard_note", "")
        if mn:
            m_std = re.search(r"Действующий стандарт[^:]*:\s*([^|.\n]+)", mn)
            std_title = m_std.group(1).strip() if m_std else mn[:110]
            mandatory_stds.append({
                "citation": std_title,
                "why_valuable": f"Обязательная замена устаревшего норматива из «{cit_str}»",
                "search_query": f"{std_title} official standard veterinary nutrition",
                "priority": "mandatory_standard",
            })
    if mandatory_stds:
        save_recommended_sources_to_backlog(mandatory_stds, cit_str, default_priority="mandatory_standard")
    if rec_sources:
        save_recommended_sources_to_backlog(rec_sources[:6], cit_str, default_priority="recommended")
    final_hyps: List[Dict[str, Any]] = []
    for hr in all_hyps_raw:
        c_idxs = [i for i in (hr.pop("_card_indices", []) or []) if 0 <= i < len(cards)]
        mf_refs = [cards[i]["mf_id"] for i in c_idxs if cards[i].get("mf_id")]
        if mf_refs:
            hr["source_mf_ids_json"] = mf_refs
            hr["status"] = "draft"
            final_hyps.append(hr)
    if isinstance(scan, dict):
        scan["_extracted_hypotheses"] = final_hyps
    return {"cards": cards, "hypotheses": final_hyps, "recommended_sources": rec_sources[:5], "citation": cit_str, "stats": tot_stats, "recall_pct": recall_pct, "scan_meta": scan}

ABBR_GLOSSARY: Dict[str, str] = {
    "BSP": "Бромсульфофталеиновая проба (устаревший тест экскреторной функции печени)",
    "SGOT": "Глутамат-оксалоацетат-трансаминаза сыворотки (современное название — AST / АСТ)",
    "AST": "Аспартатаминотрансфераза (фермент-маркер цитолиза гепатоцитов и миоцитов)",
    "GGT": "Гамма-глутамилтрансфераза (маркер холестаза и молозивного статуса у телят)",
    "SDH": "Сорбитолдегидрогеназа (печёночно-специфический фермент КРС)",
    "NEFA": "Неэстерифицированные жирные кислоты / НЭЖК (маркер липолиза и энергодефицита)",
    "BHB": "Бета-гидроксибутират / БГМК (главное кетоновое тело крови)",
    "VLDL": "Липопротеины очень низкой плотности / ЛПОНП (транспорт триглицеридов из печени)",
    "DCAD": "Катионно-анионный баланс рациона / КАБ (мЭкв/кг СВ)",
    "ACTH": "Адренокортикотропный гормон / АКТГ",
    "FPT": "Провал переноса пассивного колострального иммунитета (IgG < 10 г/л)",
    "MRL": "Максимально допустимый уровень / ПДК остатков ветпрепаратов",
}

def format_text_with_abbr_tooltips(text: str) -> str:
    """Оборачивает научные аббревиатуры в HTML-тег <abbr title='...'> для всплывающей подсказки при наведении."""
    out = str(text)
    for abbr, desc in ABBR_GLOSSARY.items():
        out = re.sub(rf"\b({re.escape(abbr)})\b", rf"<abbr title='{desc}' style='text-decoration:underline dotted; cursor:help; font-weight:600;'>\1</abbr>", out)
    return out

def _card_token_set(c: Dict[str, Any]) -> set:
    from kb_engine.nlp_normalizer import stem_token_set
    txt = str(c.get("species", "")) + " " + str(c.get("fact_summary", "")) + " " + " ".join(str(x) for x in c.get("metrics_extracted", []))
    return stem_token_set(txt)

def verify_all_yellow_cards_batch(yellow_cards: List[Dict[str, Any]], api_key: str, max_workers: int = 4) -> List[Dict[str, Any]]:
    """??????????? ??????? ?? 5 ??????? ???????? ? deepseek-reasoner (3 ?????? + 1-by-1 ??????)."""
    if not yellow_cards: return []
    chunks = [yellow_cards[i:i+5] for i in range(0, len(yellow_cards), 5)]
    def _verify_group(grp):
        if len(grp) == 1: return [verify_yellow_card_with_reasoner(grp[0], api_key)]
        payload = [{"mf_id": c.get("mf_id"), "species": c.get("species"), "fact_summary": c.get("fact_summary"), "pathogenesis_chain": c.get("pathogenesis_chain"), "metrics_extracted": c.get("metrics_extracted"), "exact_quote": c.get("exact_quote"), "sources": c.get("sources")} for c in grp]
        sys_p = "Ты научный эксперт-арбитр платформы Биоэксперт. Проверь группу из 2-5 смежных карточек с одного разворота на точность цифр, единиц измерения, согласованность возрастных групп и отсутствие противоречий. Верни ТОЛЬКО JSON: {\"cards\": [{\"mf_id\": \"...\", \"verified\": true, \"fact_summary\": \"...\", \"pathogenesis_chain\": \"...\", \"modern_standard_note\": \"...\"}]}. Не выдумывай цифры, отсутствующие в карточках."
        try:
            res, _ = _call_deepseek_single_batch(json.dumps(payload, ensure_ascii=False), api_key, "deepseek-reasoner", sys_p)
            rmap = {str(x.get("mf_id")): x for x in (res.get("cards") or []) if isinstance(x, dict) and x.get("mf_id")}
        except Exception:
            time.sleep(3.0)
            rmap = {}
        out = []
        for c in grp:
            upd = rmap.get(str(c.get("mf_id")))
            if upd and upd.get("fact_summary"):
                nc = dict(c); nc["fact_summary"] = upd["fact_summary"]
                if upd.get("pathogenesis_chain"): nc["pathogenesis_chain"] = upd["pathogenesis_chain"]
                if upd.get("modern_standard_note"): nc["modern_standard_note"] = upd["modern_standard_note"]
                if upd.get("verified"):
                    nc["status"] = "confirmed"
                    nc["traffic_light"] = "green"
                out.append(nc)
            else: out.append(verify_yellow_card_with_reasoner(c, api_key))
        return out
    res_chunks = [None] * len(chunks)
    with ThreadPoolExecutor(max_workers=max(1, min(5, int(max_workers)))) as pool:
        futs = {pool.submit(_verify_group, ch): idx for idx, ch in enumerate(chunks)}
        for fut in as_completed(futs): res_chunks[futs[fut]] = fut.result()
    return [item for sub in res_chunks for item in (sub or [])]

KB_MAINT_FILE = KC_DIR / "kb_maintenance_state.json"

def get_kb_maintenance_state() -> Dict[str, Any]:
    if KB_MAINT_FILE.exists():
        try:
            return json.loads(KB_MAINT_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"last_dedup_at": "ещё не проводилась", "last_dedup_mode": "—", "cards_since": 0, "sources_since": 0, "pages_since": 0}

def _record_dedup_run(mode: str) -> None:
    st_m = {"last_dedup_at": datetime.now().strftime("%d.%m.%Y %H:%M"), "last_dedup_mode": mode, "cards_since": 0, "sources_since": 0, "pages_since": 0}
    KB_MAINT_FILE.write_text(json.dumps(st_m, ensure_ascii=False, indent=2), encoding="utf-8")

def save_verified_cards_to_kb(cards: List[Dict[str, Any]], scan_meta: Optional[Dict[str, Any]] = None, is_dedup_rewrite: bool = False, defer_global_dedup: bool = False) -> Tuple[int, int]:
    """Сохраняет карточки в knowledge_core/*.jsonl с 2-ступенчатой авто-дедупликацией (MD5 + Jaccard ≥ 75%)."""
    existing: Dict[str, Tuple[Path, Dict[str, Any]]] = {}
    for jf in KC_DIR.glob("kb_*.jsonl"):
        for ln in jf.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.strip():
                try:
                    rec = json.loads(ln)
                    existing[rec["content_hash"]] = (jf, rec)
                except Exception:
                    pass

    from kb_engine.quality_gate import evaluate_and_sanitize_card
    from kb_engine.kb_storage import get_kb_conn, upsert_card_to_sqlite
    import time as _t_sv
    _t_sv0 = _t_sv.perf_counter()
    _scx = get_kb_conn()
    _scx_ok = False
    added_new = merged_dup = 0
    _dirty_files = set()
    try:
      for c in cards:
        c, _ = evaluate_and_sanitize_card(c)
        upsert_card_to_sqlite(_scx, c)
        c_copy = {k: v for k, v in c.items() if k not in ("audit_status", "audit_reason")}
        c_copy["status"] = "confirmed"
        h = c_copy.setdefault("content_hash", hashlib.md5(str(c_copy.get("fact_summary", "")).encode("utf-8")).hexdigest()[:12])
        c_copy.setdefault("schema_version", "5.0-universal")
        matched_key = h if h in existing else None

        if not matched_key:
            if "_tok_cache" not in locals():
                _tok_cache = {eh: (er.get("chain_role"), _card_token_set(er)) for eh, (_, er) in existing.items()}
            new_toks = _card_token_set(c_copy)
            if new_toks:
                for ex_h, (ex_role, ex_toks) in _tok_cache.items():
                    if ex_role == c_copy.get("chain_role") and ex_toks:
                        if len(new_toks & ex_toks) / max(1, len(new_toks | ex_toks)) >= 0.75:
                            matched_key = ex_h
                            break

        if matched_key:
            target_f, old_rec = existing[matched_key]
            srcs = old_rec.setdefault("sources", [])
            for s in c_copy.get("sources", []):
                if s not in srcs:
                    srcs.append(s)
            if len(c_copy.get("fact_summary", "")) > len(old_rec.get("fact_summary", "")):
                old_rec["fact_summary"] = c_copy["fact_summary"]
            if len(c_copy.get("pathogenesis_chain", "")) > len(old_rec.get("pathogenesis_chain", "")):
                old_rec["pathogenesis_chain"] = c_copy["pathogenesis_chain"]
            _dirty_files.add(target_f); merged_dup += 1
        else:
            target_f = _route_card_to_kc_file(c_copy)
            existing[h] = (target_f, c_copy); _dirty_files.add(target_f)
            if '_tok_cache' in locals(): _tok_cache[h] = (c_copy.get('chain_role'), _card_token_set(c_copy))
            added_new += 1

      _scx_ok = True
    finally:
      try:
          if _scx_ok: _scx.commit()
          else: _scx.rollback()
          _scx.close()
      except Exception: pass
    touched_files: Dict[Path, List[Dict[str, Any]]] = {}
    for jf, rec in existing.values():
        touched_files.setdefault(jf, []).append(rec)
    for jf, recs in touched_files.items():
        if _dirty_files and jf not in _dirty_files: continue
        with jf.open("w", encoding="utf-8") as f:
            for r in recs: f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[SAVE_BENCH] cards={len(cards)} added={added_new} dup={merged_dup} dirty_files={len(_dirty_files)} elapsed={_t_sv.perf_counter()-_t_sv0:.2f}s", flush=True)

    if scan_meta and (added_new > 0 or merged_dup > 0):
        with SOURCES_REGISTRY_FILE.open("a", encoding="utf-8") as f_reg:
            f_reg.write(json.dumps({"processed_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "file_name": scan_meta.get("file_name", ""), "file_sha256": scan_meta.get("file_sha256", ""), "text_fingerprint": scan_meta.get("text_fingerprint", ""), "cards_count": added_new + merged_dup}, ensure_ascii=False) + "\n")
        _auto_mark_backlog_fulfilled(cards, scan_meta.get("file_name", ""))
    if not is_dedup_rewrite and added_new > 0:
        ms = get_kb_maintenance_state()
        ms["cards_since"] = int(ms.get("cards_since", 0)) + added_new
        if scan_meta:
            ms["sources_since"] = int(ms.get("sources_since", 0)) + 1
            ms["pages_since"] = int(ms.get("pages_since", 0)) + len(scan_meta.get("useful_pages", []))
        days_passed = 0
        try:
            days_passed = (datetime.now() - datetime.strptime(str(ms.get("last_dedup_at", "")), "%d.%m.%Y %H:%M")).days
        except Exception:
            pass
        if not defer_global_dedup and (ms["cards_since"] >= 50 or ms["sources_since"] >= 5 or ms["pages_since"] >= 120 or days_passed >= 7):
            deduplicate_semantic_kb("", _auto_mode=True)
        else:
            KB_MAINT_FILE.write_text(json.dumps(ms, ensure_ascii=False, indent=2), encoding="utf-8")
    if not is_dedup_rewrite and cards:
        try:
            from kb_engine.hypothesis_validator import auto_extract_metrics_from_cards, load_clinical_dictionaries
            from kb_engine.kb_storage import get_kb_conn as _gkc_sm
            _d_sm = load_clinical_dictionaries()
            _amap = {str(k).strip().lower(): str(v).strip().lower() for k, v in (_d_sm.get("aliases") or {}).items()}
            _scx = _gkc_sm()
            for _c_sm in cards:
                _mf = str(_c_sm.get("mf_id") or "AUTO-CARD").strip()
                _st = str(_c_sm.get("source_tier") or "tier_2").strip()
                for _item in (_c_sm.get("structured_metrics") or []):
                    if not isinstance(_item, dict): continue
                    _ra = str(_item.get("analyte") or "").strip()
                    _mn, _mx, _ex = _item.get("min"), _item.get("max"), _item.get("exact")
                    if not _ra or (_mn is None and _mx is None and _ex is None): continue
                    _ac = _amap.get(_ra.lower(), _ra.lower())
                    if not _scx.execute("SELECT 1 FROM metrics WHERE mf_id=? AND analyte_canon=? AND IFNULL(condition,'')=?", (_mf, _ac, str(_item.get("condition") or ""))).fetchone():
                        from kb_engine.kb_storage import sanitize_metric_record as _san_m
                        _sm = _san_m({"mf_id": _mf, "analyte_canon": _ac, "species": str(_item.get("species") or ""), "age_group": str(_item.get("age_group") or ""), "condition": str(_item.get("condition") or ""), "unit": str(_item.get("unit") or ""), "min_val": _mn, "max_val": _mx, "exact_val": _ex, "status": "unverified", "source_tier": _st})
                        _rt_c = str(_c_sm.get("record_type") or "clinical_fact").strip()
                        _scx.execute("UPDATE cards SET record_type=? WHERE mf_id=?", (_rt_c, _mf))
                        _mk_v = str(_item.get("metric_kind") or ("drug_dosage" if _rt_c=="drug_dosage_pk" else ("nutrition_norm" if _rt_c=="nutrition_norm" else ("assay_cutoff" if _rt_c=="assay_cutoff" else "lab_reference")))).strip()
                        _scx.execute("INSERT INTO metrics (mf_id, analyte_canon, species, age_group, condition, unit, min_val, max_val, exact_val, source_table, status, source_tier, matrix_type, lifecycle_stage, module_code, metric_kind, basis, formula_expr) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (_mf, _sm["analyte_canon"], _sm["species"], _sm["age_group"], _sm["condition"], _sm["unit"], _mn, _mx, _ex, str(_item.get("source_table") or ""), _sm["status"], _st, _sm.get("matrix_type",""), _sm.get("lifecycle_stage","general"), _sm.get("module_code","general_norms"), _mk_v, str(_item.get("basis") or ""), str(_item.get("formula_expr") or "")))
            _scx.commit()
            auto_extract_metrics_from_cards(cards)
        except Exception:
            pass
    if not is_dedup_rewrite and isinstance(scan_meta, dict) and scan_meta.get("_extracted_hypotheses"):
        try:
            from kb_engine.hypothesis_validator import save_extracted_hypotheses_to_kb
            _hyps_to_save = scan_meta.pop("_extracted_hypotheses", [])
            _h_add, _h_rej = save_extracted_hypotheses_to_kb(_hyps_to_save)
            if _h_add or _h_rej:
                from kb_engine.kb_storage import get_kb_conn as _gkc_h
                _hcx = _gkc_h()
                _last_ir = _hcx.execute("SELECT MAX(id) FROM ingest_runs").fetchone()
                if _last_ir and _last_ir[0]:
                    _hcx.execute("UPDATE ingest_runs SET hypotheses_added=COALESCE(hypotheses_added,0)+?, hypotheses_rejected=COALESCE(hypotheses_rejected,0)+? WHERE id=?", (_h_add, _h_rej, _last_ir[0]))
                    _hcx.commit()
        except Exception:
            pass
    return added_new, merged_dup

def _auto_mark_backlog_fulfilled(cards: List[Dict[str, Any]], file_name: str = "") -> int:
    """Автоматически отмечает позиции в Реестре первоисточников как выполненные при загрузке соответствующего документа."""
    if not REC_SOURCES_BACKLOG_FILE.exists():
        return 0
    items = load_recommended_sources_backlog()
    src_blob = (file_name + " " + " ".join(" ".join(c.get("sources", [])) + " " + c.get("fact_summary", "")[:120] for c in cards[:15])).lower()
    src_toks = {w for w in re.findall(r"[а-яa-z0-9]{4,}", src_blob)}
    closed_cnt = 0
    for it in items:
        if it.get("status") != "В поиске":
            continue
        cit_toks = {w for w in re.findall(r"[а-яa-z0-9]{4,}", str(it.get("citation", "")).lower())}
        if cit_toks and len(cit_toks & src_toks) / max(1, len(cit_toks)) >= 0.45:
            it["status"] = f"✅ Выполнено ({datetime.now().strftime('%d.%m.%Y')})"
            closed_cnt += 1
    if closed_cnt > 0:
        with REC_SOURCES_BACKLOG_FILE.open("w", encoding="utf-8") as f:
            for r in items:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return closed_cnt

def deduplicate_semantic_kb(api_key: str = "", _auto_mode: bool = False, progress_cb: Optional[Any] = None) -> Tuple[int, int]:
    """Очищает базу knowledge_core/ от близких по смыслу дублей с опциональным живым прогресс-баром."""
    import time as _tm
    all_recs = load_pilot_kb()
    tot = len(all_recs)
    if tot < 2:
        return tot, 0
    kept: List[Dict[str, Any]] = []
    removed = 0
    kept_toks = list()
    t0 = _tm.time()
    for idx, rec in enumerate(all_recs, 1):
        r_toks = _card_token_set(rec)
        merged_into = None
        for k_rec, k_role, k_toks in kept_toks:
            if k_role == rec.get("chain_role"):
                jacc = len(r_toks & k_toks) / max(1, len(r_toks | k_toks))
                if jacc >= 0.58:
                    merged_into = k_rec
                    break
        if merged_into is not None:
            for s in rec.get("sources", []):
                if s not in merged_into.setdefault("sources", []):
                    merged_into["sources"].append(s)
            if len(rec.get("fact_summary", "")) > len(merged_into.get("fact_summary", "")):
                merged_into["fact_summary"] = rec["fact_summary"]
            removed += 1
        else:
            kept.append(rec)
            kept_toks.append((rec, rec.get("chain_role"), r_toks))
        if progress_cb is not None and (idx % 250 == 0 or idx == tot):
            try:
                progress_cb(idx, tot, removed, _tm.time() - t0)
            except Exception:
                pass
    for jf in KC_DIR.glob("kb_*.jsonl"):
        jf.unlink(missing_ok=True)
    save_verified_cards_to_kb(kept, is_dedup_rewrite=True)
    try:
        _cx = sqlite3.connect(str(KC_DIR / "kb.sqlite"), timeout=60.0)
        _cx.execute("DELETE FROM cards_fts WHERE mf_id NOT IN (SELECT mf_id FROM cards)")
        _cx.commit()
        _cx.close()
    except Exception:
        pass
    _record_dedup_run("авто" if _auto_mode else "вручную")
    return len(kept), removed

def load_pilot_kb() -> List[Dict[str, Any]]:
    if LEGACY_PILOT_FILE.exists() and LEGACY_PILOT_FILE.stat().st_size > 10:
        old_recs = [json.loads(ln) for ln in LEGACY_PILOT_FILE.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
        if old_recs:
            save_verified_cards_to_kb(old_recs)
        LEGACY_PILOT_FILE.unlink(missing_ok=True)
    out: List[Dict[str, Any]] = []
    for jf in sorted(KC_DIR.glob("kb_*.jsonl")):
        for ln in jf.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.strip():
                try:
                    out.append(json.loads(ln))
                except Exception:
                    pass
    return out

def search_pilot_kb(query: str, species_filter: str = "Все", level_filter: str = "Все") -> List[Dict[str, Any]]:
    from kb_engine.nlp_normalizer import norm_ru_yo, stem_token_set
    kb = load_pilot_kb()
    q_norm = norm_ru_yo(query)
    q_raw = [w for w in re.findall(r"[а-яa-z0-9%]+", q_norm) if len(w) >= 2]
    q_stems = stem_token_set(q_norm)
    scored: List[Tuple[int, Dict[str, Any]]] = []
    for rec in kb:
        if species_filter != "Все" and species_filter not in rec.get("species", ""):
            continue
        if level_filter != "Все" and level_filter not in rec.get("bio_levels", []):
            continue
        if not q_raw and not q_stems:
            scored.append((1, rec))
            continue
        fact_s = norm_ru_yo(rec.get("fact_summary", ""))
        quote_s = norm_ru_yo(rec.get("exact_quote", ""))
        meta_s = norm_ru_yo(" ".join(rec.get("organs", []) + rec.get("domains", [])) + " " + rec.get("species", ""))
        hay_s = f"{fact_s} {norm_ru_yo(rec.get('pathogenesis_chain', ''))} {quote_s} {meta_s}"
        score = sum(2 if t in quote_s else (2 if t in meta_s else 1) for t in q_raw if t in hay_s)
        if q_stems:
            rec_stems = stem_token_set(hay_s)
            score += 2 * len(q_stems & rec_stems)
        if score > 0:
            scored.append((score, rec))
    scored.sort(key=lambda x: -x[0])
    return [x[1] for x in scored]

def fetch_deepseek_account_balance(api_key: str) -> Optional[Dict[str, Any]]:
    """Запрашивает актуальный баланс счёта DeepSeek API (/user/balance) по всем активным кошелькам."""
    if not api_key:
        return None
    try:
        bal_url = "https://" + ".".join(("api", "deepseek", "com")) + "/user/balance"
        req = urllib.request.Request(bal_url, headers={"Authorization": f"Bearer {api_key}", "User-Agent": "BioExpertPortal/1.0"})
        with _requests_urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        infos = data.get("balance_infos", [])
        tot_usd = 0.0
        for item in infos:
            val_b = float(item.get("total_balance") or item.get("topped_up_balance") or item.get("granted_balance") or 0.0)
            cur = str(item.get("currency", "USD")).upper()
            tot_usd += (val_b / 7.25) if cur == "CNY" else val_b
        return {"usd": round(tot_usd, 4), "byn": round(tot_usd * USD_TO_BYN, 2), "currency": "USD"}
    except Exception:
        return None

def get_total_token_ledger_summary() -> Dict[str, Any]:
    """Возвращает статистику расхода токенов и денег: за сегодня, за 7 дней, за 30 дней и за всё время."""
    from datetime import timedelta
    res = {"day_usd": 0.0, "day_byn": 0.0, "week_usd": 0.0, "week_byn": 0.0, "month_usd": 0.0, "month_byn": 0.0, "all_usd": 0.0, "all_byn": 0.0, "all_tokens": 0}
    now_dt = datetime.now()
    if not TOKEN_LEDGER_FILE.exists():
        try:
            from kb_engine.kb_storage import get_kb_conn
            cx = get_kb_conn()
            for ts_s, u_val, b_val in cx.execute("SELECT ts, cost_usd, cost_byn FROM ingest_runs").fetchall():
                u = float(u_val or 0.0)
                b = float(b_val or (u * USD_TO_BYN))
                res["all_usd"] += u
                res["all_byn"] += b
                try:
                    dt_r = datetime.fromisoformat(str(ts_s or "")[:19])
                    age = now_dt - dt_r
                    if dt_r.date() == now_dt.date():
                        res["day_usd"] += u; res["day_byn"] += b
                    if age <= timedelta(days=7):
                        res["week_usd"] += u; res["week_byn"] += b
                    if age <= timedelta(days=30):
                        res["month_usd"] += u; res["month_byn"] += b
                except Exception:
                    pass
        except Exception:
            pass
        return res
    for ln in TOKEN_LEDGER_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not ln.strip():
            continue
        try:
            r = json.loads(ln)
            u = float(r.get("usd", 0.0))
            toks = int(r.get("in_hit", 0)) + int(r.get("in_miss", 0)) + int(r.get("out", 0))
            res["all_usd"] += u
            res["all_tokens"] += toks
            dt_r = datetime.fromisoformat(r.get("ts", "")[:19])
            age = now_dt - dt_r
            if dt_r.date() == now_dt.date():
                res["day_usd"] += u
            if age <= timedelta(days=7):
                res["week_usd"] += u
            if age <= timedelta(days=30):
                res["month_usd"] += u
        except Exception:
            pass
    for k in ("day_usd", "week_usd", "month_usd", "all_usd"):
        res[k] = round(res[k], 5)
        res[k.replace("_usd", "_byn")] = round(res[k] * USD_TO_BYN, 4)
    return res

def render_rag_knowledge_box(keywords: List[str], box_title: str = "📚 Научное обоснование из базы знаний «Биоэксперт»") -> None:
    import streamlit as st
    hits = search_pilot_kb(" ".join(keywords))[:4]
    if not hits:
        return
    with st.expander(f"{box_title} ({len(hits)} верифицированных фактов)", expanded=False):
        for h in hits:
            st.markdown(f"• **`{h['mf_id']}`** (*{', '.join(h.get('bio_levels', []))}*): {format_text_with_abbr_tooltips(h['fact_summary'])}", unsafe_allow_html=True)
            u_obj = st.session_state.get("auth_user") or {}
            can_brands = (u_obj.get("role") == "superadmin") or ("kb_show_commercial_brands" in (u_obj.get("features") or []))
            if can_brands and h.get("brand_names"):
                st.caption(f"🏷️ Коммерческие препараты (упомянуты в источнике): {', '.join(str(b) for b in h['brand_names'])}")
            if h.get("pathogenesis_chain"):
                st.caption(f"Цепь: {h['pathogenesis_chain']} | Источник: {', '.join(h.get('sources', []))}")
            if h.get("modern_standard_note"):
                st.warning(h["modern_standard_note"])

def save_recommended_sources_to_backlog(rec_list: List[Dict[str, str]], from_source: str = "", default_priority: str = "recommended") -> int:
    """Сохраняет рекомендованные первоисточники и обязательные актуальные стандарты в накопительный реестр."""
    existing: Dict[str, Dict[str, Any]] = {}
    if REC_SOURCES_BACKLOG_FILE.exists():
        for ln in REC_SOURCES_BACKLOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.strip():
                try:
                    r = json.loads(ln)
                    existing[r["rec_hash"]] = r
                except Exception:
                    pass
    added = 0
    for rs in rec_list:
        cit = str(rs.get("citation", "")).strip()
        if len(cit) < 6:
            continue
        rh = hashlib.md5(re.sub(r"\W+", "", cit.lower())[:80].encode("utf-8")).hexdigest()[:12]
        prio = rs.get("priority") or default_priority
        if rh not in existing:
            existing[rh] = {
                "rec_hash": rh,
                "added_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "citation": cit,
                "why_valuable": str(rs.get("why_valuable", "")).strip(),
                "search_query": str(rs.get("search_query", "")).strip(),
                "from_source": from_source,
                "priority": prio,
                "status": "В поиске",
            }
            added += 1
        elif prio == "mandatory_standard":
            existing[rh]["priority"] = "mandatory_standard"
    with REC_SOURCES_BACKLOG_FILE.open("w", encoding="utf-8") as f:
        for r in existing.values():
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return added

def load_recommended_sources_backlog() -> List[Dict[str, Any]]:
    if not REC_SOURCES_BACKLOG_FILE.exists():
        return []
    out: List[Dict[str, Any]] = []
    for ln in REC_SOURCES_BACKLOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
        if ln.strip():
            try:
                out.append(json.loads(ln))
            except Exception:
                pass
    return out

def toggle_recommended_source_status(rec_hash: str) -> None:
    items = load_recommended_sources_backlog()
    for it in items:
        if it.get("rec_hash") == rec_hash:
            it["status"] = "✅ Загружено в базу" if it.get("status") == "В поиске" else "В поиске"
    with REC_SOURCES_BACKLOG_FILE.open("w", encoding="utf-8") as f:
        for r in items:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

def generate_literature_recommendations_for_gap(species_name: str, organ_name: str, api_key: str) -> int:
    """Подбирает ТОП-5 фундаментальных первоисточников через DeepSeek для закрытия конкретного пробела Цифрового двойника."""
    sys_g = (
        "Ты — научный библиограф и эксперт по ветеринарии, физиологии, биохимии и кормлению. "
        "Для указанного вида животных и органа/системы подбери ТОП-5 фундаментальных современных монографий, стандартов (NASEM 2021, CLSI, EUCAST) и обзорных статей, "
        "необходимых для построения полного Цифрового двойника (от молекулы и клетки до органа, клиники и технологии). "
        "Верни ТОЛЬКО JSON: {\"recommended_sources\": [{\"citation\": \"Авторы, год, название, журнал/издательство\", \"why_valuable\": \"Какие уровни и пробелы закрывает\", \"search_query\": \"Запрос для PubMed / Google Scholar\"}]}"
    )
    res_j, _ = _call_deepseek_single_batch(f"Вид животных: {species_name}\nОрган / система: {organ_name}", api_key, "deepseek-chat", custom_sys=sys_g)
    recs = res_j.get("recommended_sources", [])
    return save_recommended_sources_to_backlog(recs, f"Аудит пробела: {species_name} — {organ_name}", default_priority="recommended")

def calibrate_digital_twin_benchmark_with_reasoner(api_key: str) -> Dict[str, Any]:
    """Рассчитывает через DeepSeek Reasoner объективный эталон количества 5-осевых карточек MF для Цифрового двойника."""
    sys_bm = (
        "Ты — системный биолог, ветеринарный патофизиолог и архитектор баз знаний. "
        "Без фантазий и завышений рассчитай объективный эталонный объём атомарных 5-осевых карточек знаний (1 карточка = 1 законченный причинно-следственный факт с цифрами/механизмами, охватывающий норму, регуляцию, патогенез, лабораторные маркеры и терапию/кормление), "
        "необходимый для построения полноценной практико-научной модели «Цифровой двойник животного и стада».\n"
        "Верни ТОЛЬКО строгий JSON без комментариев:\n"
        "{\n"
        "  \"rationale\": \"Краткое научное обоснование расчёта (2–3 предложения)\",\n"
        "  \"levels\": {\"Молекулярный\": 350, \"Клеточный\": 220, \"Тканевой\": 160, \"Органный\": 320, \"Системный\": 280, \"Организменный\": 260, \"Технологический / Популяционный\": 240},\n"
        "  \"organs\": {\"Печень\": 180, \"ЖКТ (Рубец / Сычуг / Кишечник)\": 220, \"Иммунная система и кровь\": 190, \"Молочная железа\": 150, \"Репродуктивная система\": 160, \"Почки и мочевыделение\": 110, \"Опорно-двигательная и костная система\": 120, \"Дыхательная и сердечно-сосудистая\": 140},\n"
        "  \"tissues\": {\"Эпителиальная и железистая ткань\": 150, \"Паренхиматозная ткань (гепатоциты, нефроны)\": 160, \"Кровь, лимфа и гемопоэз\": 200, \"Мышечная и соединительная/костная ткань\": 140, \"Слизистые оболочки и барьеры\": 130},\n"
        "  \"species\": {\"КРС (коровы и нетели)\": 650, \"Телята (0–6 мес.)\": 320, \"Свиньи\": 400, \"Птица\": 350, \"МРС и др. виды\": 280}\n"
        "}"
    )
    res_j, _ = _call_deepseek_single_batch(
        "Рассчитай объективный эталон карточек знаний по всем 7 уровням организации, 8 органам/системам, 5 группам тканей и 5 категориям животных.",
        api_key,
        "deepseek-reasoner",
        custom_sys=sys_bm,
    )
    bm_obj = {
        "calibrated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "source": "DeepSeek Reasoner (научная калибровка)",
        "rationale": res_j.get("rationale", "Калибровка по физиологическим и клиническим узлам."),
        "levels": res_j.get("levels", {}),
        "organs": res_j.get("organs", {}),
        "tissues": res_j.get("tissues", {}),
        "species": res_j.get("species", {}),
    }
    DT_BENCHMARK_FILE.write_text(json.dumps(bm_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return bm_obj

def compute_digital_twin_radar() -> Dict[str, Any]:
    """Автоматический пересчёт прогресса Цифрового двойника после каждого сохранения карточек против эталона Reasoner."""
    kb = load_pilot_kb()
    bm = json.loads(DT_BENCHMARK_FILE.read_text(encoding="utf-8")) if DT_BENCHMARK_FILE.exists() else {}

    def_levels = {"Молекулярный": 350, "Клеточный": 220, "Тканевой": 160, "Органный": 320, "Системный": 280, "Организменный": 260, "Технологический / Популяционный": 240}
    levels_target = {k: int(bm.get("levels", {}).get(k, v)) for k, v in def_levels.items()}

    def_organs = {
        "Печень": (180, ("печен", "гепатоц", "liver")),
        "ЖКТ (Рубец / Сычуг / Кишечник)": (220, ("рубец", "сычуг", "кишечник", "энтероц", "rumen", "abomasum")),
        "Иммунная система и кровь": (190, ("иммун", "igg", "лейкоцит", "нейтрофил", "кров", "immune", "neutrophil")),
        "Молочная железа": (150, ("вымя", "молочн", "мастит", "udder", "mammary")),
        "Репродуктивная система": (160, ("матк", "яичник", "стельност", "фертильн", "метрит", "fertility")),
        "Почки и мочевыделение": (110, ("почк", "нефрит", "моч", "kidney", "renal")),
        "Опорно-двигательная и костная система": (120, ("кост", "остеодистроф", "кальц", "фосфор", "копыт", "bone")),
        "Дыхательная и сердечно-сосудистая": (140, ("лёгк", "бронх", "пневмон", "сердц", "миокард", "lung", "heart")),
    }
    def_tissues = {
        "Эпителиальная и железистая ткань": (150, ("эпители", "желез", "секретор", "альвеол", "epithel")),
        "Паренхиматозная ткань (гепатоциты, нефроны)": (160, ("паренхим", "гепатоц", "нефрон", "hepatocyt")),
        "Кровь, лимфа и гемопоэз": (200, ("сыворот", "плазм", "эритроц", "лейкоц", "лимф", "blood", "serum")),
        "Мышечная и соединительная/костная ткань": (140, ("мышечн", "миоцит", "костн", "соединительн", "muscle", "bone")),
        "Слизистые оболочки и барьеры": (130, ("слизист", "ворсинк", "барьер", "энтероц", "mucos")),
    }
    species_target = {
        "КРС (коровы и нетели)": (650, ("крс", "коров", "нетел", "dairy cow", "cattle")),
        "Телята (0–6 мес.)": (320, ("телён", "телен", "молозив", "зцм", "calf", "calves")),
        "Свиньи": (400, ("свин", "порос", "swine", "pig")),
        "Птица": (350, ("птиц", "бройлер", "несушк", "poultry", "broiler")),
        "МРС и др. виды": (280, ("овц", "коз", "лошад", "собак", "кошк", "sheep", "goat")),
    }

    lvl_rows = []
    for lvl_n, tgt in levels_target.items():
        cnt = sum(1 for c in kb if any(lvl_n.split()[0] in x for x in c.get("bio_levels", [])))
        lvl_rows.append({"Уровень организации": lvl_n, "Факт": cnt, "Эталон": tgt, "Готовность (%)": min(100, round((cnt / max(1, tgt)) * 100, 1))})

    org_rows = []
    for org_n, (def_t, kws) in def_organs.items():
        tgt = int(bm.get("organs", {}).get(org_n, def_t))
        cnt = sum(1 for c in kb if any(k in (c.get("fact_summary", "") + " " + " ".join(c.get("organs", []))).lower() for k in kws))
        org_rows.append({"Орган / Система": org_n, "Факт": cnt, "Эталон": tgt, "Готовность (%)": min(100, round((cnt / max(1, tgt)) * 100, 1))})

    tis_rows = []
    for tis_n, (def_t, kws) in def_tissues.items():
        tgt = int(bm.get("tissues", {}).get(tis_n, def_t))
        cnt = sum(1 for c in kb if any(k in (c.get("fact_summary", "") + " " + " ".join(c.get("organs", [])) + " " + " ".join(c.get("bio_levels", []))).lower() for k in kws))
        tis_rows.append({"Группа тканей": tis_n, "Факт": cnt, "Эталон": tgt, "Готовность (%)": min(100, round((cnt / max(1, tgt)) * 100, 1))})

    sp_rows = []
    for sp_n, (def_t, kws) in species_target.items():
        tgt = int(bm.get("species", {}).get(sp_n, def_t))
        cnt = sum(1 for c in kb if any(k in (c.get("species", "") + " " + c.get("fact_summary", "")).lower() for k in kws))
        sp_rows.append({"Вид / Категория": sp_n, "Факт": cnt, "Эталон": tgt, "Готовность (%)": min(100, round((cnt / max(1, tgt)) * 100, 1))})

    tot_target = sum(r["Эталон"] for r in org_rows)
    tot_fact = sum(r["Факт"] for r in org_rows)
    overall_pct = min(100, round((tot_fact / max(1, tot_target)) * 100, 1))
    weakest = sorted(org_rows, key=lambda x: x["Готовность (%)"])[:2]
    next_focus = [w["Орган / Система"] for w in weakest if w["Готовность (%)"] < 80]
    return {
        "total_cards": len(kb),
        "overall_pct": overall_pct,
        "calibrated_at": bm.get("calibrated_at", "Базовый научный норматив"),
        "rationale": bm.get("rationale", ""),
        "levels": lvl_rows,
        "organs": org_rows,
        "tissues": tis_rows,
        "species": sp_rows,
        "next_focus": next_focus,
    }


def revalidate_backlog_standards(api_key: str) -> Tuple[int, float]:
    """Проверяет активные нормативы в Реестре на актуальность по состоянию на 2026 год через deepseek-reasoner."""
    items = load_recommended_sources_backlog()
    active = [it for it in items if it.get("status") == "В поиске" and it.get("priority") == "mandatory_standard"]
    if not active:
        return 0, 0.0
    sys_v = (
        "Ты — научный аудитор ветеринарных и зоотехнических нормативов (актуальность: декабрь 2026 г.). "
        "Проверь список рекомендуемых стандартов/нормативов: актуальны ли они в 2026 г. (NASEM 2021+, актуальные EUCAST/CLSI, регламенты ЕАЭС) или вышли более свежие замены. "
        "Верни ТОЛЬКО JSON: {\"items\": [{\"rec_hash\": \"...\", \"updated_citation\": \"...\", \"updated_query\": \"...\", \"is_current\": true}]}"
    )
    payload_list = [{"rec_hash": x["rec_hash"], "citation": x["citation"], "search_query": x["search_query"]} for x in active[:15]]
    res_j, st_b = _call_deepseek_single_batch(json.dumps(payload_list, ensure_ascii=False), api_key, "deepseek-reasoner", custom_sys=sys_v)
    upd_map = {str(r.get("rec_hash")): r for r in res_j.get("items", []) if isinstance(r, dict)}
    changed = 0
    for it in items:
        u = upd_map.get(it.get("rec_hash"))
        if u:
            if u.get("updated_citation"):
                it["citation"] = u["updated_citation"]
            if u.get("updated_query"):
                it["search_query"] = u["updated_query"]
            it["checked_2026"] = True
            changed += 1
    if changed:
        with REC_SOURCES_BACKLOG_FILE.open("w", encoding="utf-8") as f:
            for r in items:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return changed, float(st_b.get("usd", 0.0))


def estimate_backlog_generation_cost() -> Dict[str, Any]:
    """Прогноз времени и стоимости генерации карточек по обязательным стандартам Реестра через Reasoner."""
    items = load_recommended_sources_backlog()
    active = [it for it in items if it.get("status") == "В поиске" and it.get("priority") == "mandatory_standard"]
    n = min(3, len(active))
    if n == 0:
        return {"count": 0, "est_sec": 0.0, "est_usd": 0.0, "est_byn": 0.0}
    pr = DS_PRICING["deepseek-reasoner"]
    est_in, est_out = 900 + n * 180, n * 650
    est_usd = round((est_in * pr["miss"] + est_out * pr["out"]) / 1_000_000.0, 5)
    return {"count": n, "est_sec": round(12.0 + n * 3.5, 1), "est_usd": est_usd, "est_byn": round(est_usd * USD_TO_BYN, 4)}

def generate_cards_from_mandatory_backlog(api_key: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Генерирует через DeepSeek Reasoner карточки по обязательным нормативам Реестра в жёлтый светофор."""
    items = load_recommended_sources_backlog()
    active = [it for it in items if it.get("status") == "В поиске" and it.get("priority") == "mandatory_standard"][:3]
    if not active:
        return [], {"usd": 0.0, "byn": 0.0}
    sys_b = (
        "Ты — научный аудитор ветеринарных стандартов (декабрь 2026 г.). По каждому пункту из списка обязательных нормативов "
        "сформируй атомарную карточку знания на русском языке строго на основе общепринятых стандартов (NASEM 2021, CLSI, EUCAST, регламенты ЕАЭС). "
        "СТРОГИЙ ЗАПРЕТ НА ВЫДУМЫВАНИЕ: приводи ТОЛЬКО достоверно известные нормативные пороги; если точная цифра не регламентирована стандартом — укажи это явно. "
        "Верни ТОЛЬКО JSON: {\"cards\": [{\"rec_hash\": \"...\", \"species\": \"...\", \"organs\": [...], \"domains\": [...], "
        "\"bio_levels\": [...], \"chain_role\": \"...\", \"fact_summary\": \"...\", \"pathogenesis_chain\": \"...\", "
        "\"metrics_extracted\": [...], \"exact_quote\": \"Норматив: ...\", \"confidence_type\": \"Стандарт / Мета-анализ\", \"modern_standard_note\": \"✅ Действующий стандарт (2026): ...\"}]}"
    )
    req_list = [{"rec_hash": x["rec_hash"], "standard_topic": x["citation"], "context": x["why_valuable"]} for x in active]
    res_j, st_b = _call_deepseek_single_batch(json.dumps(req_list, ensure_ascii=False), api_key, "deepseek-reasoner", custom_sys=sys_b)
    done_hashes = set()
    out_cards: List[Dict[str, Any]] = []
    for idx, c in enumerate(res_j.get("cards", []), 1):
        if not isinstance(c, dict) or len(str(c.get("fact_summary", ""))) < 35:
            continue
        rh = str(c.pop("rec_hash", ""))
        if rh:
            done_hashes.add(rh)
        c["mf_id"] = f"MF-{datetime.now().strftime('%y%m%d')}-STD{idx:02d}"
        c["page_num"] = 1
        c["_model"] = "deepseek-reasoner"
        c["sources"] = ["Реестр актуальных стандартов (NASEM 2021 / ветеринарные регламенты, верификация Reasoner 2026)"]
        out_cards.append(c)
    if done_hashes:
        for it in items:
            if it.get("rec_hash") in done_hashes:
                it["status"] = "✅ Выполнено"
        with REC_SOURCES_BACKLOG_FILE.open("w", encoding="utf-8") as f:
            for r in items:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return out_cards, st_b


def rebuild_kb_metrics_sqlite_index() -> int:
    """Перестраивает SQLite-индекс структурированных норм kb_metrics_index."""
    cnt = 0
    try:
        with sqlite3.connect(Path(__file__, timeout=60.0).resolve().parent / "rag_llm_cache.sqlite") as cx:
            cx.execute("CREATE TABLE IF NOT EXISTS kb_metrics_index (mf_id TEXT, analyte_canon TEXT, analyte TEXT, species TEXT, age_group TEXT, condition TEXT, min_val REAL, max_val REAL, exact_val REAL, unit TEXT, source_table TEXT)")
            cx.execute("DELETE FROM kb_metrics_index")
            for r in load_pilot_kb():
                if "не является валидным" in str(r.get("modern_standard_note", "")).lower():
                    continue
                for sm in (r.get("structured_metrics") or []):
                    cx.execute("INSERT INTO kb_metrics_index VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                        r.get("mf_id", ""), sm.get("analyte_canon", ""), sm.get("analyte", ""),
                        sm.get("species", r.get("species", "")), sm.get("age_group", ""), sm.get("condition", "норма"),
                        sm.get("min"), sm.get("max"), sm.get("exact"), sm.get("unit", ""), sm.get("source_table", "")
                    ))
                    cnt += 1
    except Exception:
        pass
    return cnt


def query_kb_structured_metrics(analyte_query: str, species_query: str = "") -> List[Dict[str, Any]]:
    try:
        from kb_engine.kb_storage import resolve_clinical_metric
        _mr = resolve_clinical_metric(analyte_query, species_query, allow_partial=False)
        if _mr.get("ok") and _mr.get("candidates"):
            return [{k: r.get(k) for k in ("mf_id","analyte_canon","species","age_group","condition","unit","source_table")} | {"min": r.get("min_val"), "max": r.get("max_val"), "exact": r.get("exact_val")} for r in _mr["candidates"]]
    except Exception: pass
    from kb_engine.nlp_normalizer import canon_analyte, norm_ru_yo
    ac = canon_analyte(analyte_query)
    sp = norm_ru_yo(species_query)
    out = []
    for r in load_pilot_kb():
        if "не является валидным" in str(r.get("modern_standard_note", "")).lower():
            continue
        for sm in (r.get("structured_metrics") or []):
            if sm.get("analyte_canon") == ac or ac in norm_ru_yo(sm.get("analyte", "")):
                if not sp or sp in norm_ru_yo(sm.get("species", "") + " " + r.get("species", "")):
                    out.append({**sm, "mf_id": r.get("mf_id", ""), "sources": r.get("sources", [])})
    return out


_CKPT_FILE = KC_DIR / "doc_pipeline_checkpoints.json"

def load_doc_checkpoints() -> Dict[str, Any]:
    if _CKPT_FILE.exists():
        try:
            return json.loads(_CKPT_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}

def save_doc_checkpoint(f_hash: str, data: Dict[str, Any]) -> None:
    ck = load_doc_checkpoints()
    prev = ck.get(f_hash) or {}
    merged = dict(prev); merged.update(data)
    merged["done_vols"] = sorted(set(prev.get("done_vols") or []) | set(data.get("done_vols") or []))
    merged["saved_cards"] = max(int(prev.get("saved_cards") or 0), int(data.get("saved_cards") or 0))
    merged["spent_usd"] = round(max(float(prev.get("spent_usd") or 0.0), float(data.get("spent_usd") or 0.0)), 5)
    ck[f_hash] = merged
    _CKPT_FILE.write_text(json.dumps(ck, ensure_ascii=False, indent=2), encoding="utf-8")


def _is_corrupted_pdf_text(txt: str) -> bool:
    t = (txt or str()).strip()
    if len(t) < 120: return True
    ru = len(re.findall(r'[А-Яа-яЁё]', t))
    lat = len(re.findall(r'[A-Za-z]', t))
    if ru > 15 and lat > 20 and 0.08 < (lat / max(1, ru + lat)) < 0.75: return True
    if len(re.findall(r'[А-Яа-яЁё][A-Za-z0-9]|[A-Za-z0-9][А-Яа-яЁё]', t)) >= 6: return True
    words = t.split()
    short_w = sum(1 for w in words if len(w) <= 2)
    return len(words) > 25 and (short_w / len(words)) > 0.40

def get_volume_coverage_report(f_hash: str, total_pages: int, vol_size: int = 20) -> List[Dict[str, Any]]:
    vols = [(s + 1, min(total_pages, s + vol_size)) for s in range(0, total_pages, vol_size)]
    ck = load_doc_checkpoints().get(f_hash, {})
    src_hint = ck.get("inherited_source") or ck.get("file_name", "")
    counts = {i + 1: {"cards": 0, "metrics": 0} for i in range(len(vols))}
    for rec in load_pilot_kb():
        srcs = " ".join(rec.get("sources") or [])
        if src_hint and src_hint[:28].lower() not in srcs.lower():
            continue
        pg = int(rec.get("page_num") or 1)
        vi = min(len(vols), max(1, (pg - 1) // vol_size + 1))
        counts[vi]["cards"] += 1
        counts[vi]["metrics"] += len(rec.get("structured_metrics") or [])
    out = []
    for idx, (ps, pe) in enumerate(vols, 1):
        c, m = counts[idx]["cards"], counts[idx]["metrics"]
        is_tail_idx = (idx == len(vols) and (pe - ps) < 12 and c == 0); out.append({"vol": idx, "p_start": ps, "p_end": pe, "cards": c, "metrics": m, "low": (c < 5 and not is_tail_idx)})
    return out

def probe_large_pdf_plan(file_bytes: bytes, file_name: str, vol_size: int = 20, ai_audit: bool = True) -> Dict[str, Any]:
    import fitz
    f_hash = hashlib.sha256(file_bytes).hexdigest()
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    tot = len(doc)
    step = max(1, tot // 15)
    s_idx = list(range(0, tot, step))[:15]
    ocr_hits = 0; chars_sum = 0; tbl_hits = 0
    for i in s_idx:
        tx = doc[i].get_text("text") or str()
        chars_sum += len(tx.strip())
        if _is_corrupted_pdf_text(tx): ocr_hits += 1
        if len(re.findall(r"\d+[.,]\d+", tx)) >= 8: tbl_hits += 1
    n_s = max(1, len(s_idx))
    ocr_ratio = ocr_hits / n_s
    tbl_ratio = tbl_hits / n_s
    dens_k = max(0.65, min(1.45, (chars_sum / n_s) / 2200.0))
    vols = [(s + 1, min(tot, s + vol_size)) for s in range(0, tot, vol_size)]
    ck = load_doc_checkpoints().get(f_hash, {})
    done_v = ck.get("done_vols", [])
    done_set = set(done_v)
    rem_pages = sum((pe - ps + 1) for idx_v, (ps, pe) in enumerate(vols, 1) if idx_v not in done_set)
    doc_cls = "scan" if ocr_ratio >= 0.5 else ("tables" if tbl_ratio >= 0.35 else "text")
    sec_pg = (54.0 if doc_cls == "scan" else (22.0 if doc_cls == "tables" else 10.5)) * (0.80 + 0.30 * dens_k) * (1.15 if ai_audit else 1.0)
    usd_pg_hist = None
    try:
        from kb_engine.kb_storage import get_kb_conn
        _hrows = get_kb_conn().execute("SELECT pages, elapsed_sec, cards_added FROM ingest_runs WHERE pages >= 10 AND elapsed_sec > 0 ORDER BY rowid DESC LIMIT 30").fetchall()
        _filt = [float(r[1])/float(r[0]) for r in _hrows if (doc_cls == "scan" and float(r[1])/float(r[0]) >= 20.0) or (doc_cls != "scan" and float(r[1])/float(r[0]) < 20.0)]
        if len(_filt) >= 2: sec_pg = 0.4 * sec_pg + 0.6 * (sum(_filt) / len(_filt))
    except Exception: pass
    from kb_engine.deepseek_pricing import estimate_batch_cache_economics
    est_batches = max(1, (max(1, rem_pages) + 4) // 5)
    ec = estimate_batch_cache_economics(est_batches, 950, int(2100 * dens_k), int(1650 * (1.0 + 0.45 * tbl_ratio) * (1.25 if ai_audit else 1.0)), USD_TO_BYN)
    is_offpeak = False
    est_usd = round(ec["with_cache_usd"], 3)
    est_off_usd = round(ec["no_cache_usd"], 3)
    _rem_ocr = int(round(rem_pages * ocr_ratio))
    est_min = estimate_job_eta(max(0, rem_pages - _rem_ocr), _rem_ocr, ds_workers=4)
    auto_src = ""
    _dup_st = check_source_already_ingested(f_hash, file_name, ck.get("inherited_source") or auto_src)
    return {"file_hash": f_hash, "file_name": file_name, "total_pages": tot, "volumes": vols, "done_vols": done_v, "saved_cards": _dup_st["saved_cards"], "already_processed": _dup_st["already_processed"], "already_info": _dup_st["info"], "is_scan": ocr_ratio >= 0.25, "ocr_pct": round(ocr_ratio*100), "est_total_usd": est_usd, "est_total_byn": round(est_usd*3.25, 2), "est_off_usd": est_off_usd, "est_off_byn": round(est_off_usd*3.25, 2), "is_offpeak": is_offpeak, "est_total_min": est_min, "inherited_source": ck.get("inherited_source") or auto_src}

def process_pdf_volume_with_audit(
    file_bytes: bytes, file_name: str, vol_idx: int, p_start: int, p_end: int,
    api_key: str, routing_mode: str = "auto", workers: int = 4,
    fallback_source: str = "", save_brands: bool = True, ai_audit: bool = True, step_cb=None,
) -> Dict[str, Any]:
    import fitz
    from kb_engine.multiformat_loader import run_ocr_bytes
    from kb_engine.text_sanitizer import sanitize_extracted_text
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    if step_cb: step_cb(1, 4, 'Чтение и Tesseract 5 OCR страниц тома...')
    from concurrent.futures import ThreadPoolExecutor
    raw_items, ocr_tasks = [], []
    for pno in range(p_start - 1, p_end):
        pg = doc[pno]
        raw = sanitize_extracted_text(pg.get_text("text", sort=True) or "")
        if _is_corrupted_pdf_text(raw):
            pix = pg.get_pixmap(dpi=200)
            ocr_tasks.append((len(raw_items), pno + 1, pix.tobytes("png")))
            raw_items.append({"page": pno + 1, "text": "", "layer": "ocr"})
        else:
            raw_items.append({"page": pno + 1, "text": raw, "layer": "text"})
    if ocr_tasks:
        def _ocr_one(t): return t[0], sanitize_extracted_text(run_ocr_bytes(t[2]) or "")
        with ThreadPoolExecutor(max_workers=min(6, len(ocr_tasks))) as _ex:
            for _idx_o, _tx_o in _ex.map(_ocr_one, ocr_tasks):
                if len(_tx_o.strip()) > len(raw_items[_idx_o]["text"].strip()): raw_items[_idx_o]["text"] = _tx_o
                raw_items[_idx_o]["layer"] = "ocr" if len(_tx_o.strip()) >= 40 else "scan_no_ocr"
    vol_pages = raw_items
    scan = prescan_document_value_and_cost(vol_pages, file_name=fallback_source or file_name, workers=workers)
    if step_cb: step_cb(2, 4, 'Извлечение фактов и схем (DeepSeek Chat)...')
    res = run_deepseek_multithreaded_extraction(scan, api_key, routing_mode, workers, fallback_source or file_name, save_brands=save_brands)
    cards = res.get("cards", [])
    yellows = [c for c in cards if c.get("status") != "confirmed"]
    if step_cb: step_cb(3, 4, f'Арбитраж Reasoner ({len(yellows)} жёлтых) | выделено: {len(cards)} карт.')
    if yellows:
        fy = verify_all_yellow_cards_batch(yellows, api_key, workers)
        ym = {c["mf_id"]: c for c in fy}
        cards = [ym.get(c["mf_id"], c) for c in cards]
    _main_src = (fallback_source or file_name or "").strip()
    if _main_src:
        for _c in cards:
            _prev_s = [str(x).strip() for x in (_c.get("sources") or []) if str(x).strip()]
            _c["sources"] = [_main_src] + [x for x in _prev_s if x != _main_src]
    recall = int(res.get("recall_pct", 75))
    if ai_audit and cards and recall < 75 and api_key:
        facts_brief = "\n".join(f"- {c.get('fact_summary','')[:120]}" for c in cards[:25])
        pg_brief = "\n".join(f"Стр.{x['page']}: {x['text'][:260]}" for x in scan.get("useful_pages", [])[:12])
        aud_sys = 'Верни ТОЛЬКО JSON: {"missed_pages":, "completeness_pct": 85}. Укажи номера страниц с важными таблицами/нормами, не вошедшими в список фактов.'
        try:
            aud_res, _ = _call_deepseek_single_batch(f"ФАКТЫ:\n{facts_brief}\n\nТЕКСТ:\n{pg_brief}", api_key, "deepseek-chat", aud_sys)
        except Exception:
            aud_res = {}
        recall = max(recall, int(aud_res.get("completeness_pct", recall)))
        missed = [m for m in (aud_res.get("missed_pages") or []) if isinstance(m, int) and p_start <= m <= p_end]
        if missed:
            m_pages = [x for x in vol_pages if x["page"] in set(missed)]
            if m_pages:
                m_scan = prescan_document_value_and_cost(m_pages, file_name=fallback_source or file_name, workers=workers)
                m_res = run_deepseek_multithreaded_extraction(m_scan, api_key, routing_mode, workers, fallback_source or file_name, save_brands=save_brands)
                cards.extend(m_res.get("cards", []))
    if step_cb: step_cb(4, 4, f'Аудит полноты и запись в БД | выделено: {len(cards)} карт., {sum(len(c.get("structured_metrics") or list()) for c in cards)} метрик')
    saved, dupes = save_verified_cards_to_kb(cards, scan, defer_global_dedup=(p_end < len(doc)))
    if p_end >= len(doc): rebuild_kb_metrics_sqlite_index()
    f_hash = hashlib.sha256(file_bytes).hexdigest()
    ck = load_doc_checkpoints().get(f_hash, {"done_vols": [], "saved_cards": 0, "spent_usd": 0.0})
    _vol_ok = bool(len(cards) > 0 or float(res.get("stats", {}).get("usd", 0.0)) > 0.0)
    done_v = sorted(set(ck.get("done_vols", [])) | ({vol_idx} if _vol_ok else set()))
    tot_saved = int(ck.get("saved_cards", 0)) + saved
    tot_usd = round(float(ck.get("spent_usd", 0.0)) + float(res.get("stats", {}).get("usd", 0.0)), 5)
    inh_src = fallback_source or ck.get("inherited_source") or res.get("citation", file_name)
    save_doc_checkpoint(f_hash, {"file_name": file_name, "done_vols": done_v, "saved_cards": tot_saved, "spent_usd": tot_usd, "inherited_source": inh_src})
    bad_sym = sum(1 for c in cards if "�" in str(c) or "??" in str(c.get("fact_summary","")))
    bad_rng = 0
    for c in cards:
        errs = []
        txt_all = f"{c.get('fact_summary','')} {c.get('exact_quote','')} {' '.join(map(str, c.get('metrics_extracted') or []))}".replace(",", ".")
        if not str(c.get("species") or "").strip(): errs.append("empty_species")
        if "Патогенез" in str(c.get("chain_role") or "") and not any(a in str(c.get("pathogenesis_chain") or "") for a in ("->", "→")): errs.append("incomplete_chain")
        for m in (c.get("structured_metrics") or []):
            vals = [v for v in (m.get("min"), m.get("max"), m.get("exact")) if isinstance(v, (int, float))]
            if vals and not any(k in str(m.get("analyte","")).lower() for k in ("ph", "be", "коэффиц", "соотнош", "индекс")) and (not str(m.get("unit") or "").strip() or any(v < 0 for v in vals)): errs.append("missing_unit_or_negative_bound")
            if m.get("min") is not None and m.get("max") is not None and float(m["min"]) > float(m["max"]): errs.append("range_inverted_min_gt_max")
            if any(str(int(v) if float(v).is_integer() else v) not in txt_all for v in vals): errs.append("ungrounded_numeric_metric")
        if errs:
            bad_rng += 1; c["status"] = "quarantine_review"; c["quality_notes"] = (str(c.get("quality_notes") or "") + "; " + ", ".join(sorted(set(errs)))).strip("; ")
    q_pct = round(100 * sum(1 for c in cards if len(str(c.get("exact_quote","")).strip()) >= 12) / max(1, len(cards)))
    qc_summary = f"аудит БД: {bad_sym} деф. симв., {bad_rng} сбоев границ, цитат {q_pct}%"
    return {"vol_idx": vol_idx, "saved": saved, "dupes": dupes, "recall_pct": recall, "qc_summary": qc_summary, "usd": res.get("stats", {}).get("usd", 0.0), "tot_saved": tot_saved, "tot_usd": tot_usd, "inherited_source": inh_src}

def ensure_daily_kb_backup() -> str:
    import zipfile
    bdir = Path("backups"); bdir.mkdir(exist_ok=True)
    zpath = bdir / ("kb_" + datetime.now().strftime('%Y%m%d') + ".zip")
    if not zpath.exists():
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
            for jf in KC_DIR.glob("*.jsonl"): zf.write(jf, arcname="knowledge_core/" + jf.name)
            if Path("rag_llm_cache.sqlite").exists(): zf.write("rag_llm_cache.sqlite")
        for old_z in sorted(bdir.glob("kb_*.zip"))[:-7]: old_z.unlink(missing_ok=True)
    return str(zpath)

def compute_source_completeness_index(scan: Dict[str, Any], cards: List[Dict[str, Any]]) -> Dict[str, Any]:
    up = max(1, len(scan.get("useful_pages") or []))
    det_m = max(1, int(scan.get("metrics_detected") or 1))
    ext_m = sum(len(c.get("structured_metrics") or []) for c in cards)
    cov_p = min(100, round((len(cards) / (up * 1.4)) * 70 + min(30, (ext_m / det_m) * 30)))
    badge = "🟢 Высокая" if cov_p >= 85 else ("🟡 Средняя" if cov_p >= 60 else "🔴 Низкая")
    return {"pct": cov_p, "badge": badge, "cards": len(cards), "pages": up, "metrics": ext_m}


def audit_draft_hypotheses_with_reasoner(api_key: str, batch_size: int = 8, module_filter: str = "Все") -> Dict[str, Any]:
    """Строгий многоисточниковый аудит черновиков гипотез через DeepSeek-Reasoner с поиском подтверждений по всей БД."""
    import sqlite3, re
    from kb_engine.hypothesis_validator import DB_PATH
    if not api_key or not DB_PATH.exists():
        return {"checked": 0, "approved": 0, "needs_human": 0, "rejected": 0}
    cx = sqlite3.connect(DB_PATH, timeout=60.0)
    cx.row_factory = sqlite3.Row
    now_i = datetime.now().isoformat()
    # 1. Предварительная склейка дублей черновиков по одинаковому code + module_code (0 токенов)
    by_code: Dict[Tuple[str, str], List[sqlite3.Row]] = {}
    for dr in cx.execute("SELECT * FROM hypotheses WHERE status='draft' ORDER BY rowid ASC").fetchall():
        by_code.setdefault((dr["module_code"] or "biochem_cattle", str(dr["code"] or "")), []).append(dr)
    for (mc_k, cd_k), grp in by_code.items():
        if cd_k and len(grp) > 1:
            keep = grp[0]
            m_srcs = list(dict.fromkeys(json.loads(keep["source_mf_ids_json"] or "[]")))
            for dup in grp[1:]:
                for s in json.loads(dup["source_mf_ids_json"] or "[]"):
                    if s not in m_srcs: m_srcs.append(s)
                cx.execute("UPDATE hypotheses SET status='archived', updated_at=? WHERE hypothesis_id=?", (now_i, dup["hypothesis_id"]))
            cx.execute("UPDATE hypotheses SET source_mf_ids_json=?, updated_at=? WHERE hypothesis_id=?", (json.dumps(m_srcs, ensure_ascii=False), now_i, keep["hypothesis_id"]))
    cx.commit()

    q = "SELECT * FROM hypotheses WHERE status='draft' AND COALESCE(ai_review_json,'')=''"
    params: List[Any] = []
    if module_filter != "Все":
        q += " AND COALESCE(module_code,'biochem_cattle')=?"; params.append(module_filter)
    rows = cx.execute(q + f" ORDER BY rowid ASC LIMIT {int(batch_size)}", params).fetchall()
    if not rows:
        cx.close(); return {"checked": 0, "approved": 0, "needs_human": 0, "rejected": 0}

    items_payload = []
    for r in rows:
        srcs = list(dict.fromkeys(json.loads(r["source_mf_ids_json"] or "[]")))
        td = json.loads(r["title_json"] or "{}")
        core_l = json.loads(r["core_signs_json"] or "[]")
        # 2. Поиск независимых подтверждающих карточек по всей базе (FTS5, 0 токенов)
        terms = [w for w in re.findall(r"[А-Яа-яЁёA-Za-z0-9]{4,}", f"{td.get('ru','')} {' '.join(str(x.get('metric','')) for x in core_l)}") if w.lower() not in ("после", "при", "для", "крови", "синдром", "болезни")][:5]
        if terms:
            fts_q = " OR ".join(f'"{t}"' for t in terms)
            try:
                for er in cx.execute("SELECT mf_id FROM cards_fts WHERE cards_fts MATCH ? LIMIT 6", (fts_q,)).fetchall():
                    if er["mf_id"] not in srcs: srcs.append(er["mf_id"])
            except Exception:
                pass
        ev_list, uniq_books = [], set()
        for mf in srcs[:6]:
            cr = cx.execute("SELECT mf_id, status, source_tier, fact_summary, exact_quote, sources_json FROM cards WHERE mf_id=?", (str(mf),)).fetchone()
            if cr:
                b_list = json.loads(cr["sources_json"] or "[]")
                if b_list: uniq_books.add(str(b_list[0])[:60])
                ev_list.append({"mf_id": mf, "card_status": cr["status"], "tier": cr["source_tier"], "source": (b_list[0] if b_list else ""), "fact": cr["fact_summary"], "quote": (cr["exact_quote"] or "")[:360]})
        items_payload.append({
            "hypothesis_id": r["hypothesis_id"], "module": r["module_code"] or "biochem_cattle",
            "code": r["code"], "title": td, "context": r["condition_context"],
            "core_signs": core_l, "refuting": json.loads(r["refuting_json"] or "[]"),
            "distinct_sources_found": len(uniq_books), "evidence": ev_list,
        })

    sys_p = (
        "Ты главный научный рецензент ветеринарной доказательной базы Биоэксперт. Твоя задача — ЖЁСТКАЯ верификация черновиков гипотез "
        "ИСКЛЮЧИТЕЛЬНО по буквальному тексту цитат (evidence) из базы знаний. ПРАВИЛА:\n"
        "1. НИЧЕГО НЕ ВЫДУМЫВАТЬ. Если в core_signs есть показатель (например Ca или P), которого НЕТ в цитатах — это галлюцинация -> ставь REJECT_AUTO.\n"
        "2. Оцени авторитетность и значимость источников (tier_1: NASEM, Radostits, рецензируемые мета-анализы; tier_2: учебники; tier_3: единичный тезис) и число независимых источников.\n"
        "3. APPROVE_AUTO ставь ТОЛЬКО если: (а) каждый маркер ядра и направление (up/down) прямо подтверждены цитатами без домыслов; (б) есть подтверждение в >=2 независимых источниках ИЛИ в авторитетном источнике tier_1/tier_2 с чётким порогом.\n"
        "4. Если подтверждён только 1 слабый источник или нужны уточнения врача -> ставь NEEDS_HUMAN.\n"
        'Верни ТОЛЬКО JSON: {"reviews":[{"hypothesis_id":"...","verdict":"APPROVE_AUTO|NEEDS_HUMAN|REJECT_AUTO","confidence":95,"evidence_grade":"Tier 1 (2 источника)","confirmed_mf_ids":["MF-..."],"note_ru":"чёткий вывод по источникам до 160 симв."}]}'
    )
    parsed, _ = _call_deepseek_single_batch(json.dumps(items_payload, ensure_ascii=False), api_key, "deepseek-reasoner", custom_sys=sys_p)
    if not isinstance(parsed, dict): parsed = {}
    rev_map = {str(x.get("hypothesis_id")): x for x in (parsed.get("reviews") or []) if isinstance(x, dict)}
    c_app, c_hum, c_rej = 0, 0, 0
    for r in rows:
        hid = r["hypothesis_id"]
        rv = rev_map.get(hid) or {"verdict": "NEEDS_HUMAN", "confidence": 50, "evidence_grade": "не оценено", "note_ru": "Нет ответа аудитора"}
        vd = str(rv.get("verdict") or "NEEDS_HUMAN").upper()
        if vd == "APPROVE_AUTO": c_app += 1
        elif vd == "REJECT_AUTO": c_rej += 1
        else: vd = "NEEDS_HUMAN"; c_hum += 1
        prev_rv = json.loads(r["ai_review_json"] or "{}") if r["ai_review_json"] else {}
        inc_since = prev_rv.get("incubated_since") or now_i
        rv["verdict"] = vd; rv["reviewed_at"] = now_i; rv["incubated_since"] = inc_since
        if vd == "NEEDS_HUMAN" and (datetime.fromisoformat(now_i) - datetime.fromisoformat(inc_since[:19])).days >= 365:
            cx.execute("UPDATE hypotheses SET status='archived', ai_review_json=?, updated_at=? WHERE hypothesis_id=?", (json.dumps(rv, ensure_ascii=False), now_i, hid))
            c_hum -= 1; c_rej += 1; continue
        cmfs = [str(x) for x in (rv.get("confirmed_mf_ids") or []) if str(x).startswith("MF-")]
        if cmfs:
            merged_s = list(dict.fromkeys(json.loads(r["source_mf_ids_json"] or "[]") + cmfs))
            cx.execute("UPDATE hypotheses SET source_mf_ids_json=? WHERE hypothesis_id=?", (json.dumps(merged_s, ensure_ascii=False), hid))
        cx.execute("UPDATE hypotheses SET ai_review_json=?, updated_at=? WHERE hypothesis_id=?", (json.dumps(rv, ensure_ascii=False), now_i, hid))
    cx.commit(); cx.close()
    return {"checked": len(rows), "approved": c_app, "needs_human": c_hum, "rejected": c_rej}


def extract_module_hypotheses_for_source(source_name: str, api_key: str, target_module: str = "", max_cards: int = 40) -> Tuple[int, int]:
    """Автоматически извлекает модульные гипотезы по карточкам источника (исключая чистую анатомию)."""
    import sqlite3
    from kb_engine.hypothesis_validator import DB_PATH, save_extracted_hypotheses_to_kb
    s_low = str(source_name or "").lower()
    if not api_key or not DB_PATH.exists() or any(k in s_low for k in ("анатоми", "anatomy", "dyce")):
        return 0, 0
    mod_c = target_module or ("repro_cattle" if any(k in s_low for k in ("воспроизвод", "repro", "осемен", "стельн")) else ("rations_cattle" if any(k in s_low for k in ("nasem", "national research council", "nrc", "кормл", "рацион", "рубец", "андерсон")) else ("colostrum_krs" if "молозив" in s_low else ("lactation_milk" if any(k in s_low for k in ("молок", "мастит", "лактац")) else "biochem_cattle"))))
    cx = sqlite3.connect(DB_PATH, timeout=60.0)
    hyp_mfs = {str(m) for (sj,) in cx.execute("SELECT source_mf_ids_json FROM hypotheses").fetchall() for m in json.loads(sj or "[]")}
    cands = []
    for mfid, st, sjson, fact, quote, pchain in cx.execute("SELECT mf_id, status, sources_json, fact_summary, exact_quote, pathogenesis_chain FROM cards WHERE sources_json LIKE ? ORDER BY rowid ASC", (f"%{source_name[:45]}%",)).fetchall():
        if st in ("confirmed", "partially_confirmed") and mfid not in hyp_mfs and (len(str(pchain or "")) > 20 or (mod_c == "rations_cattle" and len(str(fact or "")) >= 60)):
            cands.append((mfid, fact, quote))
    cx.close()
    if not cands:
        return 0, 0
    cands = cands[:int(max_cards)]
    sys_p = (
        f"Ты главный ветеринарный эксперт платформы Биоэксперт. Извлеки до 5 ключевых клинико-зоотехнических гипотез для модуля {mod_c}. "
        "ПРАВИЛА: 1) Ничего не выдумывать, опираться строго на факты и цифры из карточек; "
        "2) Указывать проверяемый признак в core_signs_json (metric, direction: up|down|abnormal, degree: mild|moderate|marked) и опровержение в refuting_json (metric, condition, penalty: 0.3); "
        "3) condition_context строго из: transition_before_calving, transition_after_calving, lactating, dry_off, general. "
        f'Верни компактный JSON: {{"hypotheses":[{{"module_code":"{mod_c}","code":"hyp_...","title_json":{{"ru":"...","en":"..."}},"species_shard":"cattle","age_group":"adult","condition_context":"...","core_signs_json":[...],"supporting_json":[],"refuting_json":[...],"missing_hints_json":[],"signals_out_json":[{{"target_module":"rations_cattle","signal_code":"sig_energy_deficit_group","severity":"moderate"}}],"source_mf_ids_json":["MF-..."]}}]}}'
    )
    tot_a, tot_r = 0, 0
    for i in range(0, len(cands), 10):
        chunk = [{"mf_id": r[0], "fact": r[1], "quote": (r[2] or "")[:220]} for r in cands[i:i+10]]
        try:
            res, _ = _call_deepseek_single_batch(json.dumps(chunk, ensure_ascii=False), api_key, "deepseek-chat", custom_sys=sys_p)
            hyps = res.get("hypotheses") if isinstance(res, dict) else []
            for h in (hyps or []): h["module_code"] = mod_c
            a, rj = save_extracted_hypotheses_to_kb(hyps or [])
            tot_a += a; tot_r += rj
        except Exception:
            pass
    return tot_a, tot_r


def audit_kb_conflicts_and_unverified_with_reasoner(api_key: str, target_status: str = "conflict", batch_size: int = 12, species_shard: str = "Все", parallel_batches: int = 1) -> Dict[str, Any]:
    """Пакетный арбитраж карточек в статусе conflict или unverified через DeepSeek-Reasoner."""
    import sqlite3
    from kb_engine.hypothesis_validator import DB_PATH
    if not api_key or not DB_PATH.exists():
        return {"checked": 0, "confirmed": 0, "deprecated": 0, "kept": 0}
    cx = sqlite3.connect(DB_PATH, timeout=60.0)
    cx.row_factory = sqlite3.Row
    p_c: List[Any] = [target_status]
    sp_sql = ""
    if species_shard and species_shard != "Все":
        sp_sql = " AND species_shard=?"
        p_c.append(species_shard)
    _q_ext = " AND LENGTH(TRIM(COALESCE(exact_quote,''))) >= 15" if target_status == "partially_confirmed" else ""
    _tot_lim = int(batch_size) * max(1, int(parallel_batches))
    rows = cx.execute(f"SELECT * FROM cards WHERE status=? AND COALESCE(quality_notes,'') NOT LIKE 'reasoner_keep_final:%'{sp_sql}{_q_ext} ORDER BY rowid ASC LIMIT ?", p_c + [_tot_lim]).fetchall()
    if not rows:
        cx.close(); return {"checked": 0, "confirmed": 0, "deprecated": 0, "kept": 0}
    payload = []
    for r in rows:
        peers = []
        if target_status == "conflict":
            for cf in cx.execute("SELECT conflict_with_id, detail FROM conflicts WHERE mf_id=? LIMIT 2", (r["mf_id"],)).fetchall():
                pr = cx.execute("SELECT mf_id, species, fact_summary, exact_quote FROM cards WHERE mf_id=?", (cf["conflict_with_id"],)).fetchone()
                if pr: peers.append({"peer_id": pr["mf_id"], "detail": cf["detail"], "peer_fact": pr["fact_summary"], "peer_quote": (pr["exact_quote"] or "")[:240]})
        payload.append({"mf_id": r["mf_id"], "species": r["species"], "sources": r["sources_json"], "quality_notes": r["quality_notes"], "fact": r["fact_summary"], "mechanism": (r["pathogenesis_chain"] or "")[:200], "quote": (r["exact_quote"] or "")[:650], "peers": peers})
    cx.close()
    if target_status == "partially_confirmed":
        sys_p = (
            "Ты строгий научный рецензент базы знаний Биоэксперт. Реши судьбу карточки (partially_confirmed -> confirmed) И попутно заполни пустые структурированные поля строго по тексту fact/quote (если данных нет — пустая строка, не выдумывать!). "
            "Верни ТОЛЬКО JSON: {\"decisions\":[{\"mf_id\":\"...\",\"action\":\"CONFIRM|DEPRECATE|KEEP\",\"note\":\"до 120 симв.\",\"nosology\":\"КОД_ИЗ_КАТАЛОГА_ИЛИ_ПУСТО\",\"macro\":\"макропризнаки вскрытия\",\"signs\":\"клиника\",\"protocol\":\"протокол врача\",\"sampling\":\"биоматериал/группа/условия\",\"econ\":\"влияние на продуктивность/ущерб\",\"gaps\":\"почему неполных старых анализов мало\",\"matrix\":\"serum|plasma|whole_blood|milk|swab|feces|tissue_organ|feed\",\"age\":\"neonate|calf|heifer|lactating|dry|adult|piglet|grower|broiler|layer\"}]}. "
            "Правила: 1) CONFIRM — если quote непустая (>=15 симв.), источник указан, а ключевой факт и ВСЕ числа/единицы/дозы из fact подтверждаются цитатой (допускается точный перевод EN->RU, контекст колонки таблицы и общеизвестное базовое биохимическое определение без новых цифр/доз); "
            "2) DEPRECATE — если quote искажена OCR, противоречит fact или содержит числовую/научную ошибку; "
            "3) KEEP — если quote пустая или ключевая цифра/доза из fact не подтверждена цитатой."
        )
    else:
        sys_p = (
            "Ты главный ветеринарный эксперт-арбитр базы знаний Биоэксперт. Проверь карточки в статусе conflict или unverified. "
            "Верни ТОЛЬКО JSON: {\"decisions\":[{\"mf_id\":\"...\",\"action\":\"CONFIRM|DEPRECATE|KEEP\",\"note\":\"краткое пояснение до 140 симв.\"}]}. "
            "Правила: 1) CONFIRM — если: а) факт точно соответствует цитате (quote), а расхождение с peer объясняется разной стадией, методикой или видом; "
            "ИЛИ б) quote пустая (реферат англоязычного источника), но факт научно достоверен, непротиворечив, соответствует источнику (sources) и стандартам ветеринарной науки; "
            "2) DEPRECATE — если текст повреждён OCR (обрывок без смысла/единиц), содержит явную научную ошибку/искажение цитаты ИЛИ представляет устаревшую редакцию справочника/монографии при наличии в peer более свежего издания (в этом случае свежее издание -> CONFIRM, устаревшая редакция -> DEPRECATE с пометкой об устаревшем издании); "
            "3) KEEP — если факт узкоспецифичен и без цитаты нельзя подтвердить."
        )
    from concurrent.futures import ThreadPoolExecutor as _TPE_r
    chunks = [payload[i:i+int(batch_size)] for i in range(0, len(payload), int(batch_size))]
    def _run_ch(ch):
        try:
            r_o, _ = _call_deepseek_single_batch(json.dumps(ch, ensure_ascii=False), api_key, "deepseek-reasoner", custom_sys=sys_p)
            return ((r_o.get("decisions") if isinstance(r_o, dict) else []) or [])
        except Exception:
            return []
    dec_map = {}
    with _TPE_r(max_workers=min(len(chunks), max(1, int(parallel_batches)))) as _ex_r:
        for d_lst in _ex_r.map(_run_ch, chunks):
            for x in d_lst:
                if isinstance(x, dict) and x.get("mf_id"): dec_map[str(x["mf_id"])] = x
    cx = sqlite3.connect(DB_PATH, timeout=60.0); cx.execute("PRAGMA busy_timeout=60000;")
    for _att in range(12):
        try: cx.execute("BEGIN IMMEDIATE;"); break
        except sqlite3.OperationalError:
            if _att == 11: raise
            time.sleep(0.3 * (_att + 1))
    c_ok, c_dep, c_kp = 0, 0, 0
    for r in rows:
        mid = r["mf_id"]
        dc = dec_map.get(mid) or {"action": "KEEP", "note": "Не получено решение"}
        act = str(dc.get("action") or "KEEP").upper()
        nt = str(dc.get("note") or "").strip()
        if act == "CONFIRM" and target_status == "partially_confirmed" and len(str(r["exact_quote"] or "").strip()) < 15:
            act = "KEEP"
            nt = "Нет дословной цитаты (>=15 симв.) для высшего статуса confirmed"
        _valid_nos = set(json.loads(Path("knowledge_core/taxonomy_enums.json").read_text(encoding="utf-8"))["nosology_catalog"].keys()) if Path("knowledge_core/taxonomy_enums.json").exists() else set()
        _nos = str(dc.get("nosology") or "").strip().upper()
        if _nos not in _valid_nos: _nos = ""
        _sp_j = json.dumps({"spec": str(dc.get("sampling") or "").strip()}, ensure_ascii=False) if str(dc.get("sampling") or "").strip() else ""
        cx.execute("UPDATE cards SET nosology_canon=COALESCE(NULLIF(nosology_canon,''),NULLIF(?,'')), macroscopic_findings=COALESCE(NULLIF(macroscopic_findings,''),NULLIF(?,'')), clinical_signs=COALESCE(NULLIF(clinical_signs,''),NULLIF(?,'')), actionable_protocol=COALESCE(NULLIF(actionable_protocol,''),NULLIF(?,'')), sampling_spec_json=CASE WHEN COALESCE(sampling_spec_json,'') IN ('','{}') AND ?!='' THEN ? ELSE sampling_spec_json END, econ_and_prod_impact=COALESCE(NULLIF(econ_and_prod_impact,''),NULLIF(?,'')), prerequisite_gaps_note=COALESCE(NULLIF(prerequisite_gaps_note,''),NULLIF(?,'')), matrix_type=COALESCE(NULLIF(matrix_type,''),NULLIF(?,'')), age_group=COALESCE(NULLIF(age_group,''),NULLIF(?,'')) WHERE mf_id=?", (_nos, str(dc.get("macro") or "").strip()[:400], str(dc.get("signs") or "").strip()[:400], str(dc.get("protocol") or "").strip()[:400], _sp_j, _sp_j, str(dc.get("econ") or "").strip()[:300], str(dc.get("gaps") or "").strip()[:300], str(dc.get("matrix") or "").strip()[:40], str(dc.get("age") or "").strip()[:40], mid))
        if act == "CONFIRM":
            _new_st = "confirmed" if target_status == "partially_confirmed" else "partially_confirmed"
            cx.execute("UPDATE cards SET status=?, quality_notes=? WHERE mf_id=?", (_new_st, f"reasoner_ok: {nt}"[:240], mid))
            cx.execute("UPDATE metrics SET status=? WHERE mf_id=?", (_new_st, mid))
            cx.execute("DELETE FROM conflicts WHERE mf_id=? AND conflict_type='numeric_range'", (mid,))
            c_ok += 1
        elif act == "DEPRECATE":
            cx.execute("UPDATE cards SET status='deprecated', quality_notes=? WHERE mf_id=?", (f"reasoner_deprecated: {nt}"[:240], mid))
            cx.execute("UPDATE metrics SET status='deprecated' WHERE mf_id=?", (mid,))
            cx.execute("DELETE FROM conflicts WHERE mf_id=?", (mid,))
            c_dep += 1
        else:
            _kp_pref = "reasoner_keep_final:" if str(r["quality_notes"] or "").startswith("reasoner_keep:") else "reasoner_keep:"
            cx.execute("UPDATE cards SET quality_notes=? WHERE mf_id=?", (f"{_kp_pref} {nt}"[:240], mid))
            c_kp += 1
    cx.commit(); cx.close()
    return {"checked": len(rows), "confirmed": c_ok, "deprecated": c_dep, "kept": c_kp}


def detect_document_biblio_title(file_bytes: bytes, file_name: str, api_key: str = "") -> str:
    """Извлекает при рентгене точное библиографическое название: Первый автор — Название (Год)."""
    import pymupdf
    from kb_engine.multiformat_loader import load_document_pages
    fn_low = str(file_name or "").lower()
    raw_txt = ""
    try:
        if fn_low.endswith(".pdf"):
            src = pymupdf.open(stream=file_bytes, filetype="pdf")
            n_pg = len(src)
            idx_list = list(range(min(3, n_pg))) + [p for p in range(max(0, n_pg - 2), n_pg) if p >= 3]
            for p_i in idx_list:
                raw_txt += f"\n--- Стр.{p_i+1} ---\n" + (src[p_i].get_text("text") or "")
            if len(raw_txt.strip()) < 120 and n_pg > 0:
                sub = pymupdf.open()
                for p_i in idx_list[:4]:
                    sub.insert_pdf(src, from_page=p_i, to_page=p_i)
                ocr_pgs = load_document_pages("bib_probe.pdf", sub.tobytes())
                raw_txt = "\n".join(str(x.get("text") or "") for x in ocr_pgs)
        else:
            pgs = load_document_pages(file_name, file_bytes)
            raw_txt = "\n".join(str(x.get("text") or "") for x in pgs[:3])
    except Exception:
        pass
    raw_txt = raw_txt.strip()[:3200]
    if len(raw_txt) < 40 or not api_key:
        return ""
    sys_p = (
        "Ты библиограф научной ветеринарной библиотеки. По тексту титульного листа и выходных данных книги/статьи определи точное библиографическое название. "
        "Формат строго: 'Полное ФИО первого автора (или полное название организации/издателя, если авторов нет) — Полное название издания (Номер переиздания, Год)'. "
        "Примеры: 'McDonald Peter — Animal Nutrition (7th Edition, 2011)'; 'Кальницкий Борис Дмитриевич — Минеральное питание животных (2-е изд., 1985)'; 'National Academies of Sciences, Engineering, and Medicine (NASEM) — Nutrient Requirements of Beef Cattle (7th Revised Edition, 2016)'. "
        "Правила: 1) Укажи полное ФИО только ПЕРВОГО автора (если в источнике только инициалы — оставь как в источнике; если личных авторов нет — укажи полное название организации/издателя); "
        "2) Укажи номер переиздания в оригинальном виде (напр. 7th Revised Edition или 2-е изд.), если он есть в тексте, и год издания в скобках; если переиздания нет — только (Год); если год не найден — не выдумывай его; "
        "3) Никаких пояснений, верни JSON: {\"biblio\":\"...\"}."
    )
    try:
        res, _ = _call_deepseek_single_batch(raw_txt, api_key, "deepseek-chat", custom_sys=sys_p)
        bib = str((res or {}).get("biblio") or "").strip()
        return bib if len(bib) >= 6 else ""
    except Exception:
        return ""


def check_source_already_ingested(file_hash: str, file_name: str, biblio_title: str = "") -> Dict[str, Any]:
    """Проверяет по ingest_runs, jobs и cards, обрабатывался ли источник ранее, и считает его карточки."""
    import sqlite3
    DB_PATH = Path('knowledge_core/kb.sqlite')
    if not DB_PATH.exists():
        return {"already_processed": False, "saved_cards": 0, "info": ""}
    cx = sqlite3.connect(DB_PATH, timeout=60.0)
    fn_c = str(file_name or "").strip()
    bib_c = str(biblio_title or "").strip()
    c_cnt = 0
    for q_s in [x for x in (bib_c[:50], fn_c[:50]) if len(x) >= 6]:
        n = cx.execute("SELECT COUNT(*) FROM cards WHERE sources_json LIKE ?", (f"%{q_s}%",)).fetchone()[0]
        if n > c_cnt: c_cnt = n
    ir = cx.execute(
        "SELECT id, ts, source_name, pages, cards_added FROM ingest_runs WHERE (file_name=? AND file_name!='') OR (source_name=? AND source_name!='') OR (source_name=? AND source_name!='') ORDER BY id DESC LIMIT 1",
        (fn_c, fn_c, bib_c),
    ).fetchone()
    jb = cx.execute(
        "SELECT job_id, updated_at, source_name, tot_vols FROM jobs WHERE status='completed' AND (file_hash=? OR file_name=? OR (source_name=? AND source_name!='')) ORDER BY rowid DESC LIMIT 1",
        (str(file_hash or ""), fn_c, bib_c),
    ).fetchone()
    cx.close()
    if ir and int(ir[4] or 0) > 0:
        dt_s = str(ir[1] or "")[:16].replace("T", " ")
        return {"already_processed": True, "saved_cards": max(c_cnt, int(ir[4] or 0)), "info": f"запись №{ir[0]} от {dt_s} («{ir[2]}», {ir[3]} стр., извлечено {ir[4]} карт.)"}
    if jb:
        dt_s = str(jb[1] or "")[:16].replace("T", " ")
        return {"already_processed": True, "saved_cards": c_cnt, "info": f"задача от {dt_s} («{jb[2]}», {jb[3]} томов, в БД {c_cnt} карт.)"}
    return {"already_processed": False, "saved_cards": c_cnt, "info": ""}


def find_local_pdf_for_source(source_name: str, file_name: str = "") -> Optional[Path]:
    import sqlite3
    cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=60.0)
    for pat in [x for x in (str(source_name or "").strip()[:45], str(file_name or "").strip()[:45]) if len(x) >= 6]:
        for fp_s, h_s in cx.execute("SELECT file_path, file_hash FROM jobs WHERE (source_name LIKE ? OR file_name LIKE ?) ORDER BY rowid DESC", (f"%{pat}%", f"%{pat}%")).fetchall():
            if fp_s and Path(fp_s).exists(): cx.close(); return Path(fp_s)
            if h_s and (Path("backups/_job_queue") / f"{h_s}.pdf").exists(): cx.close(); return Path("backups/_job_queue") / f"{h_s}.pdf"
    cx.close()
    fn = str(file_name or "").strip()
    if fn and (Path("backups/_job_queue") / fn).exists(): return Path("backups/_job_queue") / fn
    lib_d = Path(r"D:\BIOEXPERT_PORTABLE\БИБЛИОТЕКА\!\ОБРАБОТАНО")
    if lib_d.exists():
        import re as _re_f
        _norm = lambda s: _re_f.sub(r"[^a-zа-яё0-9]+", "", str(s or "").lower().lstrip("!- "))
        nf, ns = _norm(fn.replace(".pdf", "")), _norm(source_name)[:36]
        for cand in lib_d.rglob("*.pdf"):
            nc = _norm(cand.stem)
            if (nf and len(nf) >= 8 and (nf in nc or nc in nf)) or (ns and len(ns) >= 10 and (ns in nc or nc[:28] in ns)):
                return cand
    return None


def backfill_quotes_from_local_pdf(api_key: str, source_name: str, file_name: str = "", max_pages_batch: int = 6) -> Dict[str, Any]:
    import sqlite3, re, pymupdf
    pdf_p = find_local_pdf_for_source(source_name, file_name)
    if not pdf_p or not pdf_p.exists(): return {"pages_done": 0, "updated": 0, "remaining_cards": 0, "usd": 0.0, "error": "PDF не найден"}
    cx = sqlite3.connect("knowledge_core/kb.sqlite", timeout=60.0); cx.row_factory = sqlite3.Row
    pat = f"%{str(source_name or '')[:42]}%" if len(str(source_name or "").strip()) >= 8 else f"%{str(file_name or '').replace('.pdf','')[:40]}%"
    rows = cx.execute("SELECT mf_id, page_num, fact_summary, source_tier, status, quality_notes, sources_json FROM cards WHERE sources_json LIKE ? AND (LENGTH(TRIM(COALESCE(exact_quote,''))) < 15 OR (LENGTH(TRIM(COALESCE(exact_quote,''))) < 90 AND COALESCE(quality_notes,'') LIKE 'reasoner_keep%')) AND COALESCE(quality_notes,'') NOT LIKE '%quote_not_found%' ORDER BY page_num ASC, rowid ASC", (pat,)).fetchall()
    if not rows: cx.close(); return {"pages_done": 0, "updated": 0, "remaining_cards": 0, "usd": 0.0, "error": ""}
    by_pg: Dict[int, List[Any]] = {}
    for r in rows:
        m = re.search(r"стр\.\s*(\d+)", str(r["sources_json"] or ""))
        by_pg.setdefault(int(r["page_num"] or 0) or (int(m.group(1)) if m else 1), []).append(r)
    t_pgs = sorted(by_pg.keys())[:int(max_pages_batch)]
    doc = pymupdf.open(str(pdf_p)); upd_c, b_usd = 0, 0.0
    _ocr_cache: Dict[int, str] = {}
    def _ocr_page_local(_pg_idx: int) -> str:
        if _pg_idx in _ocr_cache: return _ocr_cache[_pg_idx]
        _res_t = ""
        try:
            _pix = doc[_pg_idx].get_pixmap(dpi=180)
            try:
                from rapidocr_onnxruntime import RapidOCR
                _eng = getattr(backfill_quotes_from_local_pdf, "_rocr", None)
                if _eng is None:
                    _eng = RapidOCR(); setattr(backfill_quotes_from_local_pdf, "_rocr", _eng)
                _out, _ = _eng(_pix.tobytes("png"))
                if _out: _res_t = " ".join(str(x[1]) for x in _out if len(x) > 1)
            except Exception:
                import pytesseract, io
                from PIL import Image
                pytesseract.pytesseract.tesseract_cmd = r"D:\BIOEXPERT_PORTABLE\TESSERACT_OCR\tesseract.exe"
                _res_t = pytesseract.image_to_string(Image.open(io.BytesIO(_pix.tobytes("png"))), lang="rus+eng")
        except Exception:
            _res_t = ""
        _ocr_cache[_pg_idx] = _res_t.strip()
        return _ocr_cache[_pg_idx]
    _nq = lambda s: re.sub(r"[^a-zа-яё0-9]+", " ", str(s or "").lower()).strip()
    for pg in t_pgs:
        ch = []
        for i in range(max(0, pg - 2), min(len(doc), pg + 1)):
            tx = (doc[i].get_text("text") or "").strip()
            if len(tx) < 80:
                tx = _ocr_page_local(i)
            if tx: ch.append(f"[PAGE {i+1}]\n{tx}")
        blob = "\n\n".join(ch)[:14000]
        if not blob.strip():
            for r in by_pg[pg]: cx.execute("UPDATE cards SET quality_notes=TRIM(COALESCE(quality_notes,'') || '; quote_not_found', '; ') WHERE mf_id=?", (r["mf_id"],))
            continue
        req = [{"mf_id": r["mf_id"], "fact_summary": r["fact_summary"]} for r in by_pg[pg]]
        sys_p = 'Извлеки ДОСЛОВНУЮ цитату НА ЯЗЫКЕ ОРИГИНАЛА (EN/RU, 40-650 симв., полными предложениями со всеми цифрами, единицами и контекстом, без обрезков), подтверждающую fact_summary. Не переводи! Если нет - "". JSON: {"quotes":[{"mf_id":"...","quote":"..."}]}.'
        try:
            res, stb = _call_deepseek_single_batch(f"ТЕКСТ:\n{blob}\n\nКАРТОЧКИ:\n{json.dumps(req, ensure_ascii=False)}", api_key, "deepseek-chat", custom_sys=sys_p)
            b_usd += float((stb or {}).get("usd", 0.0) or 0.0)
        except Exception:
            for r in by_pg[pg]: cx.execute("UPDATE cards SET quality_notes=TRIM(COALESCE(quality_notes,'') || '; quote_not_found', '; ') WHERE mf_id=?", (r["mf_id"],))
            continue
        qm = {str(x.get("mf_id")): re.sub(r"\s+", " ", str(x.get("quote") or "")).strip() for x in ((res.get("quotes") if isinstance(res, dict) else []) or []) if isinstance(x, dict)}
        nps = _nq(blob)
        for r in by_pg[pg]:
            mid, qt = r["mf_id"], qm.get(r["mf_id"], "")
            if len(qt) >= 15 and _nq(qt)[:28] and _nq(qt)[:28] in nps:
                nst = "confirmed" if r["source_tier"] == "tier_1" else ("partially_confirmed" if r["status"] == "unverified" else r["status"])
                oqn = re.sub(r"\bquote_missing\b", "", str(r["quality_notes"] or "")).strip(" ;,")
                cx.execute("UPDATE cards SET exact_quote=?, status=?, quality_notes=? WHERE mf_id=?", (qt[:320], nst, f"{oqn}; quote_backfilled".strip(" ;,")[:240], mid))
                cx.execute("UPDATE cards SET source_tier='tier_3' WHERE mf_id=? AND source_tier='unverified'", (mid,))
                cx.execute("UPDATE cards_fts SET exact_quote=? WHERE mf_id=?", (qt[:320], mid))
                cx.execute("UPDATE metrics SET status=? WHERE mf_id=? AND status='unverified'", (nst, mid))
                upd_c += 1
            else:
                cx.execute("UPDATE cards SET quality_notes=TRIM(COALESCE(quality_notes,'') || '; quote_not_found', '; ') WHERE mf_id=?", (mid,))
    cx.commit()
    rem = cx.execute("SELECT COUNT(*) FROM cards WHERE sources_json LIKE ? AND LENGTH(TRIM(COALESCE(exact_quote,''))) < 15 AND COALESCE(quality_notes,'') NOT LIKE '%quote_not_found%'", (pat,)).fetchone()[0]
    doc.close(); cx.close()
    return {"pages_done": len(t_pgs), "updated": upd_c, "remaining_cards": rem, "usd": b_usd, "error": ""}


def estimate_job_eta(text_pages: int, ocr_pages: int, ds_workers: int = 4, completed_vol_mins: list = None, rem_vols_count: int = 0) -> float:
    """Единая математическая модель прогноза времени (мин): медиана из ingest_runs по классу страниц + фактическая медиана текущих томов."""
    import statistics
    vols_done = [float(x) for x in (completed_vol_mins or []) if float(x) > 1.0]
    if vols_done and rem_vols_count > 0:
        med_vol = statistics.median(vols_done[-5:])
        return round(max(0.5, med_vol * rem_vols_count), 1)
    t_rates, o_rates = [], []
    try:
        from kb_engine.kb_storage import get_kb_conn
        rows = get_kb_conn().execute("SELECT pages, elapsed_sec FROM ingest_runs WHERE pages >= 10 AND elapsed_sec > 0 ORDER BY rowid DESC LIMIT 40").fetchall()
        for pg, sec in rows:
            r = float(sec) / float(pg)
            (o_rates if r >= 25.0 else t_rates).append(r)
    except Exception:
        pass
    sec_text = statistics.median(t_rates) if t_rates else 11.0
    sec_ocr = statistics.median(o_rates) if o_rates else 60.0
    w_factor = 4.0 / max(1.0, float(ds_workers or 4))
    tot_sec = (max(0, int(text_pages)) * sec_text + max(0, int(ocr_pages)) * sec_ocr) * w_factor
    return round(max(0.5, tot_sec / 60.0), 1)
