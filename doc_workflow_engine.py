import difflib
import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple
from docx import Document

COMPANY_DOCS_DIR = Path("company_docs")
CLIENT_ARCHIVES_DIR = Path("client_archives")
EXECUTOR_CFG_PATH = Path("executor_company_cfg.json")

DEFAULT_EXECUTOR_CFG: Dict[str, Any] = {
    "org_name": "ООО «Биоэксперт Аналитика»",
    "unp": "193000000",
    "legal_address": "220013, г. Минск, ул. Сурганова, д. 1, офис 101",
    "iban": "BY00ALFA30120000000000270000",
    "bic": "ALFABY2X",
    "bank_name": "ЗАО «Альфа-Банк», г. Минск",
    "director_name": "",
    "director_basis": "Устава",
    "tax_mode": "USN_NO_VAT",  # USN_NO_VAT | OSN_VAT_20
    "usn_rate_pct": 6.0,
    "vat_rate_pct": 20.0,
    "profit_tax_pct": 20.0,
    "fszn_rate_pct": 35.2,
    "div_tax_pct": 13.0,
    "director_salary_byn": 800.0,
    "smtp_host": "smtp.yandex.ru",
    "smtp_port": 465,
    "smtp_user": "",
    "smtp_pass": "",
    "admin_email": "",
}

DEFAULT_PRICES_BYN: Dict[str, Tuple[str, str, float]] = {
    "mod_zcm": ("module", "Модуль «ЗЦМ и кормление телят»", 180.0),
    "mod_biochem": ("module", "Модуль «Биохимия крови КРС»", 150.0),
    "mod_feed_budget": ("module", "Модуль «Кормовой бюджет стада»", 140.0),
    "mod_ration_builder": ("module", "Модуль «Рационы и аудит КРС»", 190.0),
    "mod_amr": ("module", "Модуль «Антибиотики (EUCAST)»", 120.0),
    "mod_pbpk": ("module", "Модуль «PBPK и сроки ожидания»", 160.0),
    "zcm_func_biochem_bridge": ("bridge", "Мост «ЗЦМ → Биохимия крови»", 35.0),
    "zcm_func_fb_bridge": ("bridge", "Мост «ЗЦМ → Кормовой бюджет»", 35.0),
    "bio_func_ration_bridge": ("bridge", "Мост «Биохимия крови → Рационы КРС»", 40.0),
}


def load_executor_cfg() -> Dict[str, Any]:
    if not EXECUTOR_CFG_PATH.exists():
        EXECUTOR_CFG_PATH.write_text(json.dumps(DEFAULT_EXECUTOR_CFG, ensure_ascii=False, indent=2), encoding="utf-8")
        return dict(DEFAULT_EXECUTOR_CFG)
    cfg = dict(DEFAULT_EXECUTOR_CFG)
    cfg.update(json.loads(EXECUTOR_CFG_PATH.read_text(encoding="utf-8")))
    return cfg


def save_executor_cfg(cfg: Dict[str, Any]) -> None:
    EXECUTOR_CFG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

MODULE_PREFIX_MAP: Dict[str, str] = {
    "mod_zcm": "zcm_",
    "mod_pbpk": "pbpk_",
    "mod_feed_budget": "fb_",
    "mod_amr": "amr_",
    "mod_biochem": "bio_",
    "mod_ration_builder": "rb_",
}


def get_effective_price_list(db_prices: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    res: Dict[str, Dict[str, Any]] = {}
    for k, (itype, title, def_p) in DEFAULT_PRICES_BYN.items():
        if k in db_prices:
            res[k] = {"item_type": itype, "title": db_prices[k]["title"], "base_price_byn": float(db_prices[k]["base_price_byn"])}
        else:
            res[k] = {"item_type": itype, "title": title, "base_price_byn": float(def_p)}
    return res


def calculate_client_tariff_breakdown(
    user_features: List[str],
    feature_catalog: Dict[str, Dict[str, str]],
    price_list: Dict[str, Dict[str, Any]],
    discounts: List[Dict[str, Any]],
    tax_mode: str = "USN_NO_VAT",
    on_date: str = "",
) -> Dict[str, Any]:
    """Считает стоимость каждого модуля (пропорционально включённым опциям/блокам), мостов, скидок и НДС."""
    check_d = on_date or datetime.now().strftime("%Y-%m-%d")
    u_set = set(user_features)
    lines: List[Dict[str, Any]] = []

    for mod_key, pref in MODULE_PREFIX_MAP.items():
        if mod_key not in u_set or mod_key not in price_list:
            continue
        all_sub = [fk for fk in feature_catalog if fk.startswith(pref)]
        on_sub = [fk for fk in all_sub if fk in u_set]
        ratio = (len(on_sub) / len(all_sub)) if all_sub else 1.0
        full_p = float(price_list[mod_key]["base_price_byn"])
        adj_base = round(full_p * max(0.25, ratio), 2)
        sub_labels = [feature_catalog[fk]["label"].split(": ", 1)[-1] for fk in on_sub]
        lines.append({
            "item_key": mod_key,
            "title": price_list[mod_key]["title"],
            "coverage_pct": round(ratio * 100.0, 0),
            "included_options": ", ".join(sub_labels) if sub_labels else "Базовый контур",
            "base_price_no_vat": adj_base,
        })

    for br_key in ("zcm_func_biochem_bridge", "zcm_func_fb_bridge", "bio_func_ration_bridge"):
        if br_key in u_set and br_key in price_list:
            lines.append({
                "item_key": br_key,
                "title": price_list[br_key]["title"],
                "coverage_pct": 100.0,
                "included_options": "Межмодульный обмен данными",
                "base_price_no_vat": round(float(price_list[br_key]["base_price_byn"]), 2),
            })

    tot_no_vat = 0.0
    tot_vat = 0.0
    tot_with_vat = 0.0

    for ln in lines:
        ik = ln["item_key"]
        active_discs = [
            d for d in discounts
            if d["item_key"] in (ik, "__ALL_ITEMS__") and d["valid_from"] <= check_d <= d["valid_to"]
        ]
        best_d = max(active_discs, key=lambda x: float(x["discount_pct"])) if active_discs else None
        _vat_mult = float(load_executor_cfg().get("vat_rate_pct", 20.0)) / 100.0
        disc_pct = float(best_d["discount_pct"]) if best_d else 0.0
        price_after_disc = round(ln["base_price_no_vat"] * (1.0 - disc_pct / 100.0), 2)
        vat_amt = round(price_after_disc * _vat_mult, 2) if tax_mode == "OSN_VAT_20" else 0.0
        final_amt = round(price_after_disc + vat_amt, 2)

        ln["discount_pct"] = disc_pct
        ln["discount_info"] = f"−{disc_pct:.0f}% ({best_d['doc_mode']} №{best_d['agreement_num']} до {best_d['valid_to']})" if best_d else "Без скидки"
        ln["price_after_disc_no_vat"] = price_after_disc
        ln["vat_byn"] = vat_amt
        ln["final_byn"] = final_amt

        tot_no_vat += price_after_disc
        tot_vat += vat_amt
        tot_with_vat += final_amt

    return {
        "lines": lines,
        "total_no_vat": round(tot_no_vat, 2),
        "total_vat": round(tot_vat, 2),
        "total_payable": round(tot_with_vat, 2),
        "tax_mode": tax_mode,
    }

def amount_to_words_byn(amount: float) -> str:
    """Переводит сумму в белорусских рублях в строку прописью (напр.: 1 562.00 -> Одна тысяча пятьсот шестьдесят два белорусских рубля 00 копеек)."""
    rub = int(round(amount * 100)) // 100
    kop = int(round(amount * 100)) % 100
    if rub == 0:
        rub_words = "Ноль"
    else:
        ones_m = ["", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
        ones_f = ["", "одна", "две", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
        teens = ["десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать"]
        tens = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто"]
        hunds = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот"]

        def _triplet(n: int, fem: bool = False) -> str:
            w = []
            if n >= 100:
                w.append(hunds[n // 100])
                n %= 100
            if 10 <= n <= 19:
                w.append(teens[n - 10])
            else:
                if n >= 20:
                    w.append(tens[n // 10])
                    n %= 10
                if n > 0:
                    w.append((ones_f if fem else ones_m)[n])
            return " ".join(w)

        parts = []
        th = (rub // 1000) % 1000
        rem = rub % 1000
        if th > 0:
            th_w = _triplet(th, fem=True)
            t_suf = "тысяч" if 11 <= (th % 100) <= 19 else ("тысяча" if th % 10 == 1 else ("тысячи" if 2 <= th % 10 <= 4 else "тысяч"))
            parts.append(f"{th_w} {t_suf}")
        if rem > 0 or not parts:
            parts.append(_triplet(rem, fem=False))
        rub_words = " ".join(parts).strip().capitalize()

    r_suf = "белорусских рублей" if 11 <= (rub % 100) <= 19 else ("белорусский рубль" if rub % 10 == 1 else ("белорусских рубля" if 2 <= rub % 10 <= 4 else "белорусских рублей"))
    k_suf = "копеек" if 11 <= kop <= 19 else ("копейка" if kop % 10 == 1 else ("копейки" if 2 <= kop % 10 <= 4 else "копеек"))
    return f"{rub_words} {r_suf} {kop:02d} {k_suf}"


def render_contract_template_text(
    contract_num: str,
    contract_date: str,
    contract_kind: str,
    valid_until: str,
    exec_cfg: Dict[str, Any],
    client_prof: Dict[str, Any],
    tariff_calc: Dict[str, Any],
) -> str:
    """Эталонный Договор оказания информационно-аналитических услуг (РБ) по образцам Заказчика."""
    vat_clause = (
        f"с НДС по ставке {exec_cfg.get('vat_rate_pct', 20)}% (ОСН)"
        if exec_cfg.get("tax_mode") == "OSN_VAT_20"
        else f"Без НДС согласно главе 32 НК РБ (УСН {exec_cfg.get('usn_rate_pct', 6)}%)"
    )
    spec_lines = "\n".join(
        f"  - {ln['title']} (охват опций: {ln['coverage_pct']:.0f}%; состав: {ln['included_options']});"
        for ln in tariff_calc.get("lines", [])
    ) or "  - Базовый доступ к информационно-аналитической платформе «Биоэксперт»."

    period_clause = (
        f"8.1. Настоящий Договор вступает в силу с {contract_date} и действует по {valid_until} с ежемесячным закрытием расчётных периодов. Если ни одна из Сторон не позднее чем за 15 (пятнадцать) календарных дней до окончания срока действия Договора письменно не заявит о его расторжении, Договор автоматически пролонгируется на каждый последующий календарный год на тех же условиях."
        if contract_kind == "Годовой"
        else f"8.1. Настоящий Договор является разовым, вступает в силу с {contract_date} и действует по {valid_until}, а в части расчётов — до полного исполнения Сторонами своих обязательств."
    )
    exec_dir = exec_cfg.get("director_name") or "________________________"
    c_emails = client_prof.get("emails") or "[e-mail Заказчика]"
    e_email = exec_cfg.get("admin_email") or "info@bioexpert.by"

    return f"""ДОГОВОР ОКАЗАНИЯ УСЛУГ № {contract_num}
(информационно-аналитическое сопровождение на платформе «Биоэксперт»)

г. Минск                                                                 «{contract_date}»

{exec_cfg.get('org_name')}, именуемое в дальнейшем «Исполнитель», в лице директора {exec_dir}, действующего на основании {exec_cfg.get('director_basis', 'Устава')}, с одной стороны, и {client_prof.get('org_name') or '[Наименование Заказчика]'}, именуемое в дальнейшем «Заказчик», в лице {client_prof.get('director_name') or '[ФИО руководителя]'}, действующего на основании {client_prof.get('director_basis') or 'Устава'}, с другой стороны, а вместе именуемые «Стороны», заключили настоящий Договор о нижеследующем:

1. ПРЕДМЕТ ДОГОВОРА
1.1. По настоящему Договору Исполнитель обязуется оказать Заказчику комплекс информационно-аналитических услуг с предоставлением удалённого доступа к цифровой платформе «Биоэксперт» (аудит кормления, биохимии, здоровья КРС и формирование аналитических отчётов) согласно перечню и ценам, указанным в действующем Прейскуранте отпускных цен Исполнителя (Приложение № 1), а Заказчик обязуется принять оказанные услуги и оплатить их в порядке и на условиях настоящего Договора.
1.2. Конкретный перечень подключаемых модулей, мостов и опций Заказчика согласовывается в Личном кабинете и отражается в ежемесячных Счетах на оплату и Актах сдачи-приёмки без необходимости переподписания настоящего Договора.
1.3. По результатам оказанных услуг за расчётный период Исполнитель предоставляет Заказчику Акт сдачи-приёмки оказанных услуг и Автоматический отчёт активности и расчётной экономической эффективности.
1.4. Источник финансирования — собственные средства Заказчика.

2. ПРАВА И ОБЯЗАННОСТИ СТОРОН
2.1. Заказчик обязан:
2.1.1. Оплачивать оказанные Исполнителем услуги в соответствии с разделом 4 настоящего Договора. До поступления оплаты доступ к рабочим модулям платформы находится в режиме ожидания.
2.1.2. Предоставлять достоверные исходные зоотехнические, кормовые и лабораторные данные и не передавать логины и пароли третьим лицам (кроме штатных специалистов Заказчика в пределах лимита аккаунтов).
2.2. Исполнитель обязан:
2.2.1. Предоставить Заказчику удалённый доступ к выбранным модулям платформы «Биоэксперт» в соответствии с действующим тарифом (за исключением времени проведения плановых технических работ и сбоев на стороне внешних провайдеров связи/хостинга) и обеспечивать конфиденциальность данных Заказчика.
2.2.2. Выдать Заказчику результат оказанных услуг в виде электронных протоколов и сводных отчётов в Личном кабинете и по электронной почте (по письменному или электронному запросу Заказчика — направить бумажные оригиналы почтой в течение 10 рабочих дней).
2.3. Заверения и гарантии в сфере закупок (Постановление Совмина РБ № 168 от 07.04.2026):
2.3.1. Заказчик заверяет Исполнителя, что на момент подписания настоящего Договора им соблюдены все корпоративные и законодательные процедуры, требуемые законодательством Республики Беларусь о закупках (включая Постановление Совета Министров РБ № 168 от 07.04.2026), соблюдены пороговые значения и запрет на искусственное дробление потребности.
2.3.2. В случае предъявления к Исполнителю претензий, исков или предписаний госорганов в связи с признанием сделки недействительной по вине Заказчика, Заказчик возмещает Исполнителю документально подтверждённые убытки в течение 10 банковских дней.

3. ПОРЯДОК СДАЧИ И ПРИЁМКИ УСЛУГ
3.1. По факту оказанных услуг за отчётный месяц Исполнитель формирует в Личном кабинете и направляет Заказчику Акт сдачи-приёмки оказанных услуг и Сводный отчёт активности.
3.2. В течение 3 (трёх) рабочих дней после получения Акта Заказчик обязан подписать его и загрузить скан-копию в Личный кабинет (либо направить по e-mail), либо представить мотивированный письменный отказ. При отсутствии мотивированного отказа в указанный срок услуги считаются принятыми в полном объёме (односторонний Акт согласно Постановлению Минфина РБ № 13).
3.3. Обоснованные недостатки устраняются Исполнителем в течение 5 (пяти) рабочих дней.

4. ЦЕНА И ПОРЯДОК РАСЧЁТОВ
4.1. Настоящий Договор является общим (рамочным). Стоимость услуг определяется согласно действующему Прейскуранту отпускных цен Исполнителя ({vat_clause}) на дату формирования расчётного документа, с учётом скидок, установленных Положением о порядке предоставления скидок Исполнителя, Дополнительным соглашением либо Счётом-протоколом.
4.2. Исполнитель вправе в одностороннем порядке изменять Прейскурант при изменении законодательства и затрат с уведомлением Заказчика в Личном кабинете и по e-mail за 10 календарных дней без необходимости переподписания настоящего Договора. Стоимость уже оплаченных услуг изменению не подлежит.
4.3. Заказчик оплачивает счета Исполнителя в порядке 100% предоплаты не позднее 3 (трёх) банковских дней с даты выставления Счёта. Предварительная оплата не является коммерческим займом и проценты не начисляются.

5. ОТВЕТСТВЕННОСТЬ СТОРОН
5.1. За нарушение сроков оплаты услуг либо необоснованное уклонение от подписания Акта сдачи-приёмки Заказчик уплачивает пеню в размере однодневной ставки рефинансирования НБ РБ от суммы неисполненного обязательства за каждый день просрочки.
5.2. За нарушение сроков оказания услуг Исполнитель уплачивает пеню в размере однодневной ставки рефинансирования НБ РБ от стоимости невыполненных услуг за каждый день просрочки.
5.3. Возмещение убытков по настоящему Договору ограничивается суммой не более стоимости оплаченных услуг за отчётный период.

6. АНТИКОРРУПЦИОННАЯ ОГОВОРКА
6.1. Стороны подтверждают знание требований законодательства Республики Беларусь о противодействии коррупции и обязуются не совершать коррупционных действий при исполнении настоящего Договора своими работниками и представителями.

7. ФОРС-МАЖОР
7.1. Стороны освобождаются от ответственности при наступлении обстоятельств непреодолимой силы (стихийные бедствия, военные действия, решения госорганов, глобальные сбои связи), о чём уведомляют друг друга в течение 2 (двух) дней с приложением справки компетентного органа.

8. СРОК ДЕЙСТВИЯ, ЭЛЕКТРОННЫЙ ДОКУМЕНТООБОРОТ И ПРОЛОНГАЦИЯ
{period_clause}
8.2. В соответствии со ст. 161, 404 ГК РБ и Законом РБ «Об электронном документе и ЭЦП» Стороны признают юридическую силу документов (Счетов, Актов, Доп. соглашений, Отчётов), сформированных в Личном кабинете «Биоэксперт» и переданных по электронной почте, с последующим предоставлением оригиналов по запросу.
8.3. Условия Договора и расчётные данные конфиденциальны и не подлежат разглашению третьим лицам, кроме случаев, предусмотренных законодательством РБ.

9. РАЗРЕШЕНИЕ СПОРОВ И УВЕДОМЛЕНИЯ
9.1. Претензионный порядок разрешения споров обязателен. Срок рассмотрения претензии — 10 (десять) календарных дней с даты получения.
9.2. Неурегулированные споры передаются на рассмотрение в экономический суд по месту нахождения Истца.
9.3. При смене банковских реквизитов или e-mail Сторона обязана уведомить другую Сторону в течение 3 (трёх) календарных дней.
9.4. Уведомления, направленные по электронной почте на адреса {c_emails} (Заказчик) и {e_email} (Исполнитель), считаются полученными на следующий день от даты отправления.

10. ЗАКЛЮЧИТЕЛЬНЫЕ ПОЛОЖЕНИЯ И РЕКВИЗИТЫ СТОРОН
10.1. Договор составлен в двух экземплярах, по одному для каждой из Сторон. Приложение № 1 (Прейскурант отпускных цен) является неотъемлемой частью Договора.

ЗАКАЗЧИК:                                              ИСПОЛНИТЕЛЬ:
{client_prof.get('org_name') or '____________________'}    {exec_cfg.get('org_name')}
Юр. адрес: {client_prof.get('legal_address') or '________'}    Юр. адрес: {exec_cfg.get('legal_address')}
р/с {client_prof.get('iban') or '____________________'}    р/с {exec_cfg.get('iban')}
в {client_prof.get('bank_name') or '________________'}, адрес банка: {client_prof.get('bank_address') or '________________'}    в {exec_cfg.get('bank_name')}, адрес банка: {exec_cfg.get('bank_address', '')}
БИК {client_prof.get('bic') or '________'} | УНП {client_prof.get('unp') or '_________'}    БИК {exec_cfg.get('bic')} | УНП {exec_cfg.get('unp')}
e-mail: {c_emails}                                      e-mail: {e_email}

____________________ / {client_prof.get('director_name') or '________________'} /    Директор ________________ / {exec_dir} /
М.П.                                                    М.П.
"""


def extract_text_from_uploaded_doc(file_bytes: bytes, filename: str) -> str:
    fn = filename.lower()
    if fn.endswith(".docx"):
        doc = Document(io.BytesIO(file_bytes))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    return file_bytes.decode("utf-8", errors="ignore")


def analyze_contract_redline(base_text: str, edited_text: str) -> Tuple[str, str]:
    """Сравнивает договор клиента с эталоном, подсвечивает правки и формирует комментарии юриста и бухгалтера."""
    base_lines = [x.strip() for x in base_text.splitlines() if x.strip()]
    edit_lines = [x.strip() for x in edited_text.splitlines() if x.strip()]
    diff = list(difflib.ndiff(base_lines, edit_lines))

    html_parts = ["<div style='font-family:Arial,sans-serif; font-size:13px; line-height:1.5; background:#fff; padding:12px; border:1px solid #cbd5e1; border-radius:6px;'>"]
    risks: List[str] = []
    changes_cnt = 0

    for line in diff:
        if line.startswith("- "):
            changes_cnt += 1
            txt = line[2:]
            html_parts.append(f"<div style='background:#fee2e2; color:#991b1b; text-decoration:line-through; padding:2px 6px; margin:2px 0;'>− {txt}</div>")
            low = txt.lower()
            if "предоплат" in low or "оплат" in low or "банковских дней" in low:
                risks.append("💰 [Финансовый и бухгалтерский риск]: Клиент удалил/изменил условие 100% предоплаты или срок оплаты — риск кассового разрыва и дебиторской задолженности.")
            if "односторонний акт" in low or "постановлению минфина" in low or "5 (пяти) рабочих дней" in low:
                risks.append("📒 [Бухгалтерский риск (Минфин РБ № 13)]: Изменён порядок закрытия Акта — без права одностороннего акта бухгалтерия не сможет закрыть выручку в отчётном месяце при молчании клиента.")
            if "электронн" in low or "e-mail" in low:
                risks.append("⚖️ [Юридический риск ЭДО]: Ослаблен электронный документооборот — придётся ежемесячно тратить время и деньги на бумажную почту.")
            if "исключительн" in low or "третьим лицам" in low:
                risks.append("⚖️ [Риск ИС]: Затронута защита авторских прав на платформу или запрет передачи логина третьим лицам.")
        elif line.startswith("+ "):
            changes_cnt += 1
            txt = line[2:]
            html_parts.append(f"<div style='background:#dcfce7; color:#166534; font-weight:700; padding:2px 6px; margin:2px 0;'>+ {txt}</div>")
            low = txt.lower()
            if "отсрочк" in low or "по факту" in low or "после подписания" in low:
                risks.append("💰 [Финансовый риск]: Клиент предлагает постоплату вместо аванса — при неоплате услуга уже будет потреблена.")
            if "штраф" in low or "пен" in low or "убытк" in low:
                risks.append("⚖️ [Юридический риск]: Клиент добавил штрафные санкции или возмещение убытков для Исполнителя — проверьте соразмерность ответственности.")
        elif line.startswith("  "):
            html_parts.append(f"<div style='color:#374151; padding:1px 6px;'>{line[2:]}</div>")

    html_parts.append("</div>")
    if changes_cnt == 0:
        return "<div style='color:#166534; font-weight:700;'>✅ Текст полностью совпадает с эталонным шаблоном (правок не выявлено).</div>", "Отклонений от эталонного договора не обнаружено."

    uniq_risks = list(dict.fromkeys(risks))
    if not uniq_risks:
        uniq_risks.append("ℹ️ [Юридико-бухгалтерский комментарий]: Внесены редакционные/реквизитные уточнения, не затрагивающие предоплату, порядок закрытия Актов (Пост. Минфина № 13) и права на ПО.")
    return "".join(html_parts), "\n".join(uniq_risks)


def build_docx_bytes(title: str, body_text: str) -> bytes:
    doc = Document()
    doc.add_heading(title, level=1)
    for para in body_text.split("\n"):
        doc.add_paragraph(para)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_invoice_and_act_html(
    doc_kind: str,
    doc_num: str,
    doc_date: str,
    period_ym: str,
    contract_num: str,
    exec_cfg: Dict[str, Any],
    client_prof: Dict[str, Any],
    tariff_calc: Dict[str, Any],
) -> str:
    """Эталонные бланки Счёта на оплату и Акта сдачи-приёмки оказанных услуг (РБ) с суммой прописью и штампом возврата."""
    is_vat = exec_cfg.get("tax_mode") == "OSN_VAT_20"
    vat_rate_str = f"{exec_cfg.get('vat_rate_pct', 20):.0f}%" if is_vat else "Без НДС"
    rows_html = ""
    for idx, ln in enumerate(tariff_calc.get("lines", []), 1):
        rows_html += (
            f"<tr><td align='center'>{idx}</td><td><b>{ln['title']}</b><br/><small>Состав: {ln['included_options']} ({ln['discount_info']})</small></td>"
            f"<td align='center'>мес.</td><td align='center'>1</td>"
            f"<td align='right'>{ln['price_after_disc_no_vat']:.2f}</td><td align='right'>{ln['price_after_disc_no_vat']:.2f}</td>"
            f"<td align='center'>{vat_rate_str}</td><td align='right'>{ln['vat_byn']:.2f}</td><td align='right'><b>{ln['final_byn']:.2f}</b></td></tr>"
        )

    tot_words = amount_to_words_byn(tariff_calc["total_payable"])
    vat_words = amount_to_words_byn(tariff_calc["total_vat"]) if is_vat else "Без НДС (глава 32 НК РБ)"
    exec_dir = exec_cfg.get("director_name") or "____________________"

    stamp_box = (
        f"<div style='border:2px solid #1e3a8a; color:#1e3a8a; padding:6px 10px; width:270px; font-size:11px; margin-bottom:10px;'>"
        f"<b>ЭКЗЕМПЛЯР {exec_cfg.get('org_name')}</b><br/>ВЕРНУТЬ ПО АДРЕСУ:<br/>{exec_cfg.get('legal_address')}</div>"
        if doc_kind == "ACT" else ""
    )
    head_block = (
        f"<h2 style='text-align:center; margin:6px 0;'>СЧЁТ НА ОПЛАТУ № {doc_num} от {doc_date}</h2>"
        if doc_kind == "INVOICE"
        else f"<h2 style='text-align:center; margin:6px 0;'>АКТ № {doc_num}<br/><small>сдачи-приёмки оказанных услуг от {doc_date} (период: {period_ym})</small></h2>"
    )
    bottom_clauses = (
        f"<p><b>Сумма НДС:</b> {vat_words}<br/><b>Всего к оплате: {tariff_calc['total_payable']:.2f} ({tot_words})</b></p>"
        "<p><b>ВНИМАНИЕ!</b> Оплата настоящего Счёта-протокола в течение 3 (трёх) банковских дней является акцептом договорной цены и скидок. При оплате указывать № Договора и УНП.</p>"
        if doc_kind == "INVOICE"
        else f"<p>1. Итого стоимость услуг составляет: <b>{tariff_calc['total_payable']:.2f} ({tot_words})</b> ({vat_words}).<br/>"
        "2. Заказчик на момент приёмки результатов оказанных услуг претензий и замечаний к их качеству не имеет.<br/>"
        "3. При приёмке результата работ установлено, что комплекс информационно-аналитических услуг выполнен в полном объёме, в срок (подтверждается Отчётом активности Личного кабинета).<br/>"
        "4. Настоящий акт составлен в двух экземплярах (1 экземпляр Заказчику и 1 экземпляр Исполнителю).</p>"
    )

    return (
        "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'><title>Документ РБ</title>"
        "<style>body{font-family:'Times New Roman',serif;margin:24px;color:#000;font-size:12.5px;line-height:1.35;}"
        "table{width:100%;border-collapse:collapse;margin:10px 0;} th,td{border:1px solid #000;padding:5px 6px;}"
        "th{background:#f3f4f6;font-size:11.5px;} .cols{display:flex;justify-content:space-between;margin-top:18px;gap:20px;} .col{width:48%;}"
        "@media print{.no-print{display:none;}}</style></head><body>"
        "<div class='no-print' style='margin-bottom:10px;'><button onclick='window.print()' style='padding:7px 14px;background:#8b0000;color:#fff;border:none;border-radius:4px;font-family:Arial;font-weight:bold;cursor:pointer;'>🖨️ Печать / Сохранить в PDF</button></div>"
        f"{stamp_box}{head_block}"
        f"<p><b>Исполнитель:</b> {exec_cfg.get('org_name')}, {exec_cfg.get('legal_address')}, р/с {exec_cfg.get('iban')}, {exec_cfg.get('bank_name')}, БИК {exec_cfg.get('bic')}, УНП {exec_cfg.get('unp')}<br/>"
        f"<b>Заказчик:</b> {client_prof.get('org_name')}, {client_prof.get('legal_address')}, р/с {client_prof.get('iban')}, {client_prof.get('bank_name')}, БИК {client_prof.get('bic')}, УНП {client_prof.get('unp')}<br/>"
        f"<b>Основание:</b> Договор оказания услуг № {contract_num}</p>"
        "<table><tr><th>№</th><th>Наименование услуги</th><th>Ед. изм.</th><th>Кол-во</th><th>Цена без НДС, BYN</th><th>Стоимость без НДС, BYN</th><th>Ставка НДС</th><th>Сумма НДС, BYN</th><th>Стоимость с НДС, BYN</th></tr>"
        f"{rows_html}"
        f"<tr><td colspan='5' align='right'><b>Итого:</b></td><td align='right'><b>{tariff_calc['total_no_vat']:.2f}</b></td><td></td><td align='right'><b>{tariff_calc['total_vat']:.2f}</b></td><td align='right'><b>{tariff_calc['total_payable']:.2f}</b></td></tr></table>"
        f"{bottom_clauses}"
        f"<div class='cols'><div class='col'><b>Заказчик:</b><br/>{client_prof.get('org_name')}<br/>УНП {client_prof.get('unp')}<br/><br/>___________________ / {client_prof.get('director_name') or '____________'} /<br/>М.П.</div>"
        f"<div class='col'><b>Исполнитель:</b><br/>{exec_cfg.get('org_name')}<br/>УНП {exec_cfg.get('unp')}<br/><br/>Директор _____________ / {exec_dir} /<br/>М.П.</div></div></body></html>"
    )


def detect_scanned_doc_category(filename: str, text_hint: str = "") -> Tuple[str, str]:
    """Автоматически распознаёт тип загруженного скана и целевую папку хранения."""
    src = f"{filename} {text_hint}".lower()
    if "прейскурант" in src or "прайс" in src:
        return "02_Прейскуранты_и_Приказы", "Прейскурант цен"
    if "устав" in src or "свидетельств" in src or "егр" in src or "усн" in src:
        return "01_Учредительные_и_Устав", "Учредительный документ / Устав / УСН"
    if "акт" in src:
        return "Акт", "Подписанный Акт оказанных услуг"
    if "договор" in src or "соглашен" in src:
        return "Договор", "Договор / Доп. соглашение"
    if "платеж" in src or "выписк" in src or "счет" in src or "счёт" in src:
        return "Оплата", "Счёт / Платёжный документ"
    return "03_Банк_и_Печать", "Прочий документ"