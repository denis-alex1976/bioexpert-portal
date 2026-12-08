import difflib
import io
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple
from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

COMPANY_DOCS_DIR = Path("company_docs")
CLIENT_ARCHIVES_DIR = Path("client_archives")
EXECUTOR_CFG_PATH = Path("executor_company_cfg.json")

DEFAULT_EXECUTOR_CFG: Dict[str, Any] = {
    "org_name": "ООО «Биоэксперт Аналитика»",
    "unp": "193000000",
    "okpo": "",
    "legal_address": "220013, г. Минск, ул. Сурганова, д. 1, офис 101",
    "phone_fax": "",
    "iban": "BY00ALFA30120000000000270000",
    "bic": "ALFABY2X",
    "bank_name": "ЗАО «Альфа-Банк»",
    "bank_address": "г. Минск, ул. Сурганова, 43-47",
    "signer_role": "Директор",
    "director_name": "",
    "director_basis": "Устава",
    "poa_num": "",
    "poa_date": "",
    "approver_login": "superadmin",
    "pricelist_num": "1",
    "pricelist_approved_date": "",
    "tax_mode": "USN_NO_VAT",
    "usn_rate_pct": 6.0,
    "vat_rate_pct": 20.0,
    "profit_tax_pct": 20.0,
    "fszn_rate_pct": 35.2,
    "div_tax_pct": 13.0,
    "director_salary_byn": 800.0,
    "rent_byn": 350.0,
    "utilities_byn": 90.0,
    "hosting_byn": 65.0,
    "accounting_byn": 200.0,
    "bank_rko_byn": 55.0,
    "other_exp_byn": 50.0,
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


def format_signer_clause(role_title: str, full_name: str, basis_type: str, poa_num: str = "", poa_date: str = "") -> str:
    r_str = (role_title or "директора").strip()
    n_str = full_name.strip() if full_name.strip() else "________________________"
    if "доверенност" in str(basis_type).lower():
        b_str = f"Доверенности {poa_num.strip() or '№ ___'} от {poa_date.strip() or '__.__.2026'}"
    else:
        b_str = "Устава"
    return f"в лице {r_str} {n_str}, действующего на основании {b_str}"


def build_pdf_bytes(title: str, body_text: str) -> bytes:
    """Формирует многостраничный PDF-документ А4 с поддержкой кириллицы."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _, h = A4
    font_name = "Helvetica"
    for cand in [Path("C:/Windows/Fonts/arial.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]:
        if cand.exists():
            try:
                pdfmetrics.registerFont(TTFont("BioCyr", str(cand)))
                font_name = "BioCyr"
                break
            except Exception:
                pass
    y = h - 42
    c.setFont(font_name, 11)
    c.drawString(40, y, title[:95])
    y -= 20
    c.setFont(font_name, 9)
    for raw_line in body_text.split("\n"):
        line = raw_line.rstrip()
        chunks = [line[i:i + 96] for i in range(0, len(line), 96)] or [""]
        for ch in chunks:
            if y < 42:
                c.showPage()
                c.setFont(font_name, 9)
                y = h - 42
            c.drawString(40, y, ch)
            y -= 13
    c.save()
    return buf.getvalue()


def get_effective_price_list(db_prices: Dict[str, Dict[str, Any]], feature_catalog: Dict[str, Dict[str, str]] = None) -> Dict[str, Dict[str, Any]]:
    res: Dict[str, Dict[str, Any]] = {}
    for k, (itype, title, def_p) in DEFAULT_PRICES_BYN.items():
        res[k] = {"item_type": itype, "title": db_prices[k]["title"] if k in db_prices else title, "base_price_byn": float(db_prices[k]["base_price_byn"]) if k in db_prices else float(def_p)}
    if feature_catalog:
        for fk, fmeta in feature_catalog.items():
            if fk not in res and (fk.startswith("mod_") or fk.endswith("_bridge")):
                itype = "module" if fk.startswith("mod_") else "bridge"
                clean_t = fmeta["label"].replace("Модуль ", "").replace("Функция: ", "")
                res[fk] = {"item_type": itype, "title": db_prices[fk]["title"] if fk in db_prices else clean_t, "base_price_byn": float(db_prices[fk]["base_price_byn"]) if fk in db_prices else 100.0}
    return res


def amount_to_words_byn(amount: float) -> str:
    rub = int(round(amount * 100)) // 100
    kop = int(round(amount * 100)) % 100
    if rub == 0:
        rub_words = "Ноль"
    else:
        ones_m = ["", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
        ones_f = ["", "одна", "две", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
        teens = ["десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать", "семнадцать", "восемьнадцать", "девятнадцать"]
        tens = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто"]
        hunds = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот"]
        def _t(n: int, fem: bool = False) -> str:
            w = []
            if n >= 100: w.append(hunds[n // 100]); n %= 100
            if 10 <= n <= 19: w.append(teens[n - 10])
            else:
                if n >= 20: w.append(tens[n // 10]); n %= 10
                if n > 0: w.append((ones_f if fem else ones_m)[n])
            return " ".join(w)
        parts, th, rem = [], (rub // 1000) % 1000, rub % 1000
        if th > 0:
            t_suf = "тысяч" if 11 <= (th % 100) <= 19 else ("тысяча" if th % 10 == 1 else ("тысячи" if 2 <= th % 10 <= 4 else "тысяч"))
            parts.append(f"{_t(th, True)} {t_suf}")
        if rem > 0 or not parts: parts.append(_t(rem, False))
        rub_words = " ".join(parts).strip().capitalize()
    r_suf = "белорусских рублей" if 11 <= (rub % 100) <= 19 else ("белорусский рубль" if rub % 10 == 1 else ("белорусских рубля" if 2 <= rub % 10 <= 4 else "белорусских рублей"))
    k_suf = "копеек" if 11 <= kop <= 19 else ("копейка" if kop % 10 == 1 else ("копейки" if 2 <= kop % 10 <= 4 else "копеек"))
    return f"{rub_words} {r_suf} {kop:02d} {k_suf}"
def calculate_client_tariff_breakdown(
    user_features: List[str], feature_catalog: Dict[str, Dict[str, str]],
    price_list: Dict[str, Dict[str, Any]], discounts: List[Dict[str, Any]],
    tax_mode: str = "USN_NO_VAT", on_date: str = "",
) -> Dict[str, Any]:
    check_d = on_date or datetime.now().strftime("%Y-%m-%d")
    u_set = set(user_features)
    lines: List[Dict[str, Any]] = []
    _vat_mult = float(load_executor_cfg().get("vat_rate_pct", 20.0)) / 100.0

    for mod_key, pref in MODULE_PREFIX_MAP.items():
        if mod_key not in u_set or mod_key not in price_list: continue
        all_sub = [fk for fk in feature_catalog if fk.startswith(pref)]
        on_sub = [fk for fk in all_sub if fk in u_set]
        ratio = (len(on_sub) / len(all_sub)) if all_sub else 1.0
        adj_base = round(float(price_list[mod_key]["base_price_byn"]) * max(0.25, ratio), 2)
        sub_labels = [feature_catalog[fk]["label"].split(": ", 1)[-1] for fk in on_sub]
        lines.append({"item_key": mod_key, "title": price_list[mod_key]["title"], "coverage_pct": round(ratio * 100.0, 0), "included_options": ", ".join(sub_labels) if sub_labels else "Базовый контур", "base_price_no_vat": adj_base})

    for ik, imeta in price_list.items():
        if imeta["item_type"] == "bridge" and ik in u_set:
            lines.append({"item_key": ik, "title": imeta["title"], "coverage_pct": 100.0, "included_options": "Межмодульная интеграция", "base_price_no_vat": round(float(imeta["base_price_byn"]), 2)})

    tot_no_vat = tot_vat = tot_with_vat = 0.0
    for ln in lines:
        act_d = [d for d in discounts if d["item_key"] in (ln["item_key"], "__ALL_ITEMS__") and d["valid_from"] <= check_d <= d["valid_to"]]
        best_d = max(act_d, key=lambda x: float(x["discount_pct"])) if act_d else None
        disc_pct = float(best_d["discount_pct"]) if best_d else 0.0
        p_disc = round(ln["base_price_no_vat"] * (1.0 - disc_pct / 100.0), 2)
        vat_a = round(p_disc * _vat_mult, 2) if tax_mode == "OSN_VAT_20" else 0.0
        fin_a = round(p_disc + vat_a, 2)
        ln.update({"discount_pct": disc_pct, "discount_info": f"−{disc_pct:.0f}% ({best_d['doc_mode']} №{best_d['agreement_num']} до {best_d['valid_to']})" if best_d else "Без скидки", "price_after_disc_no_vat": p_disc, "vat_byn": vat_a, "final_byn": fin_a})
        tot_no_vat += p_disc; tot_vat += vat_a; tot_with_vat += fin_a
    return {"lines": lines, "total_no_vat": round(tot_no_vat, 2), "total_vat": round(tot_vat, 2), "total_payable": round(tot_with_vat, 2), "tax_mode": tax_mode}


def render_contract_template_text(
    contract_num: str, contract_date: str, contract_kind: str, valid_until: str,
    exec_cfg: Dict[str, Any], client_prof: Dict[str, Any],
) -> str:
    """Эталонный рамочный Договор оказания услуг (РБ) по образцу № 504/2026 и Пост. Совмина РБ № 168."""
    vat_clause = f"с НДС по ставке {exec_cfg.get('vat_rate_pct', 20):.0f}% (ОСН)" if exec_cfg.get("tax_mode") == "OSN_VAT_20" else f"Без НДС согласно гл. 32 НК РБ (УСН {exec_cfg.get('usn_rate_pct', 6):.1f}%)"
    exec_signer = format_signer_clause(exec_cfg.get("signer_role", "директора"), exec_cfg.get("director_name", ""), exec_cfg.get("director_basis", "Устава"), exec_cfg.get("poa_num", ""), exec_cfg.get("poa_date", ""))
    cli_signer = format_signer_clause(client_prof.get("signer_role", "руководителя"), client_prof.get("director_name", ""), client_prof.get("director_basis", "Устава"), client_prof.get("poa_num", ""), client_prof.get("poa_date", ""))
    pl_num = exec_cfg.get("pricelist_num", "1")
    pl_dt = exec_cfg.get("pricelist_approved_date") or contract_date
    period_clause = (
        f"8.1. Настоящий Договор является годовым, вступает в силу с {contract_date} и действует по {valid_until}. Если ни одна из Сторон не позднее чем за 15 (пятнадцать) календарных дней до окончания срока действия Договора письменно не заявит о его расторжении, Договор автоматически пролонгируется на каждый последующий календарный год на тех же условиях."
        if contract_kind == "Годовой" else
        f"8.1. Настоящий Договор является разовым, вступает в силу с {contract_date} и действует по {valid_until}, а в части расчётов — до полного исполнения Сторонами своих обязательств."
    )
    c_emails, e_email = client_prof.get("emails") or "[e-mail Заказчика]", exec_cfg.get("admin_email") or "info@bioexpert.by"
    exec_dir, cli_dir = exec_cfg.get("director_name") or "____________________", client_prof.get("director_name") or "____________________"
    cli_iban2 = f"\nдоп. р/с {client_prof['iban_2']}" if client_prof.get("iban_2") else ""
    cli_okpo = f", ОКПО {client_prof['okpo']}" if client_prof.get("okpo") else ""

    return f"""ДОГОВОР ОКАЗАНИЯ УСЛУГ № {contract_num}
г. Минск                                                                 «{contract_date}»

{exec_cfg.get('org_name')}, именуемое в дальнейшем «Исполнитель», {exec_signer}, с одной стороны, и {client_prof.get('org_name') or '[Наименование Заказчика]'}, именуемое в дальнейшем «Заказчик», {cli_signer}, с другой стороны, а вместе именуемые «Стороны», заключили настоящий договор о нижеследующем:

1. ПРЕДМЕТ ДОГОВОРА
1.1. По настоящему договору Исполнитель обязуется оказать комплекс информационно-аналитических услуг с предоставлением удалённого доступа к цифровой платформе «Биоэксперт» в соответствии с заявками Заказчика (далее — услуги), согласно перечню и ценам, указанным в действующем Прейскуранте отпускных цен Исполнителя № {pl_num} от {pl_dt} (Приложение № 1 к договору, являющееся его неотъемлемой частью), а Заказчик обязуется принять оказанные услуги и оплатить их в порядке и на условиях настоящего Договора.
1.2. Конкретный перечень и объём оказываемых услуг определяются Заказчиком в Личном кабинете на основании действующего Прейскуранта и фиксируются в ежемесячных Счетах на оплату и Актах сдачи-приёмки без необходимости переподписания настоящего Договора.
1.3. По результатам оказанных услуг за расчётный период Исполнитель предоставляет Заказчику Акт сдачи-приёмки оказанных услуг и Сводный отчёт активности и расчётной экономической эффективности.
1.4. Исполнитель вправе привлекать третьих лиц и использовать внешнюю вычислительную инфраструктуру, обеспечивающие возможность предоставления услуг по настоящему Договору.
1.5. Источник финансирования — собственные средства Заказчика.

2. ПРАВА И ОБЯЗАННОСТИ СТОРОН
2.1. Заказчик обязан:
2.1.1. Оплачивать оказанные Исполнителем услуги в соответствии с разделом 4 настоящего Договора. До поступления предоплаты доступ к рабочим модулям платформы находится в режиме ожидания.
2.1.2. Предоставлять достоверные исходные данные и не передавать учётные данные (логины/пароли) третьим лицам за пределами штатных аккаунтов Заказчика.
2.2. Заказчик имеет право:
2.2.1. Контролировать оказание Исполнителем услуг, не вмешиваясь в его работу и внутренние процессы.
2.2.2. Отказаться от Договора при условии оплаты Исполнителю фактически понесённых им расходов и оказанных услуг.
2.3. Исполнитель обязан и имеет право:
2.3.1. Предоставить Заказчику удалённый доступ к выбранному функционалу платформы «Биоэксперт» (за исключением периодов плановых технических работ и сбоев на стороне внешних операторов связи/хостинга) и обеспечивать конфиденциальность данных Заказчика, за исключением случаев, предусмотренных законодательством РБ.
2.3.2. Выдать Заказчику результат оказанной услуги в виде электронных протоколов и сводных отчётов в Личном кабинете и по электронной почте (по запросу Заказчика — направить бумажные оригиналы почтой в течение 10 рабочих дней после полной оплаты).
2.3.3. Исполнитель вправе приостановить оказание услуг или информировать Заказчика о невозможности достижения ожидаемого результата при недостоверности исходных данных Заказчика; при этом оплате подлежат фактически оказанные услуги.

3. ПОРЯДОК СДАЧИ И ПРИЁМКИ УСЛУГ
3.1. По факту оказанных услуг за расчётный период Исполнитель направляет Заказчику Акт сдачи-приёмки оказанных услуг в двух экземплярах (в электронном виде через Личный кабинет/e-mail и при необходимости на бумажном носителе).
3.2. В течение 3 (трёх) рабочих дней после получения Акта Заказчик обязан подписать его и направить подписанный экземпляр Исполнителю, либо представить мотивированный письменный отказ. При отсутствии мотивированного отказа в указанный срок услуги считаются принятыми в полном объёме (односторонний Акт согласно Постановлению Минфина РБ № 13).
3.3. Обоснованные недостатки устраняются Исполнителем в течение 5 (пяти) рабочих дней.

4. ЦЕНА И ПОРЯДОК РАСЧЁТОВ
4.1. Заказчик оплачивает счета Исполнителя в порядке 100% предоплаты не позднее чем через 3 (три) банковских дня после выставления счёта. Днём оплаты считается день поступления денежных средств на расчётный счёт Исполнителя.
4.2. Стоимость услуг определяется согласно Прейскуранту отпускных цен Исполнителя ({vat_clause}), действующему на момент формирования расчётного документа, с учётом скидок по Положению о скидках, Дополнительному соглашению или Счёту-протоколу. Исполнитель вправе в одностороннем порядке изменять Прейскурант при изменении законодательства и затрат. Стоимость оплаченных Заказчиком услуг изменению не подлежит.
4.3. Сумма предварительной оплаты не является коммерческим займом и проценты не начисляются.

5. ОТВЕТСТВЕННОСТЬ СТОРОН И ЗАВЕРЕНИЯ ПО ЗАКУПКАМ (ПОСТ. СОВМИНА РБ № 168 ОТ 07.04.2026)
5.1. За необоснованное уклонение от подписания Акта либо нарушение сроков оплаты Заказчик уплачивает пеню в размере однодневной ставки рефинансирования НБ РБ от суммы неисполненного обязательства за каждый день просрочки.
5.2. За нарушение сроков оказания услуг Исполнитель уплачивает пеню в размере однодневной ставки рефинансирования НБ РБ от стоимости невыполненных услуг за каждый день просрочки.
5.3. Исполнитель освобождается от ответственности за последствия, вызванные несоблюдением Заказчиком законодательства РБ о закупках, в том числе Постановления Совета Министров РБ № 168 от 07.04.2026 (проведение конкурентных процедур, пороговые значения, запрет дробления закупок). Заказчик заверяет о соблюдении всех процедур закупки и возмещает Исполнителю документально подтверждённые убытки (реальный ущерб и упущенную выгоду) в течение 10 банковских дней при признании сделки недействительной по вине Заказчика.
5.4. Возмещение убытков по Договору ограничивается суммой не более стоимости оплаченных услуг по Договору.

6. АНТИКОРРУПЦИОННАЯ ОГОВОРКА
6.1. Стороны подтверждают знание требований законодательства Республики Беларусь о противодействии коррупции и обязуются не совершать коррупционных действий при исполнении настоящего Договора.

7. ФОРС-МАЖОР
7.1. Стороны освобождаются от ответственности при наступлении обстоятельств непреодолимой силы (военные действия, стихийные бедствия, решения госорганов, глобальные сбои связи), о чём извещают друг друга не позднее 2 дней со справкой компетентного органа.

8. СРОК ДЕЙСТВИЯ, ЭЛЕКТРОННЫЙ ДОКУМЕНТООБОРОТ И РАСТОРЖЕНИЕ
{period_clause}
8.2. Стороны признают юридическую силу документов, переданных через Личный кабинет «Биоэксперт» и по электронной почте (ст. 161, 404 ГК РБ, Закон РБ «Об электронном документе и ЭЦП»), с последующим обменом оригиналами по запросу.
8.3. Исполнитель вправе в одностороннем внесудебном порядке расторгнуть Договор по письменному/электронному уведомлению при неоплате или непредоставлении Заказчиком исходных данных.
8.4. Условия Договора и расчётные данные конфиденциальны, за исключением случаев предоставления информации по законному запросу государственных органов РБ.

9. РАЗРЕШЕНИЕ СПОРОВ И УВЕДОМЛЕНИЯ
9.1. Претензионный порядок обязателен. Срок рассмотрения претензии — 10 (десять) календарных дней с даты получения. Неурегулированные споры передаются в экономический суд по месту нахождения Истца.
9.2. Результаты услуг переходят в пользование Заказчика после полной оплаты. Заказчик самостоятельно несёт ответственность за представление отчётности контролирующим органам.
9.3. При смене банковских реквизитов Сторона уведомляет другую Сторону в течение 3 календарных дней.
9.4. Уведомления, направленные по электронной почте на адреса {c_emails} (Заказчик) и {e_email} (Исполнитель), считаются полученными на следующий день от даты отправления, и Стороны лишаются права ссылаться на их неполучение.

10. ЗАКЛЮЧИТЕЛЬНЫЕ ПОЛОЖЕНИЯ И РЕКВИЗИТЫ СТОРОН
10.1. Договор составлен в двух экземплярах. Приложение № 1 (Прейскурант отпускных цен) является неотъемлемой частью Договора; Приложения № 2–4 (Заявка, Регламент работы, Форма Акта) являются рабочими формами и отдельного подписания не требуют.

ЗАКАЗЧИК:                                              ИСПОЛНИТЕЛЬ:
{client_prof.get('org_name') or '____________________'}    {exec_cfg.get('org_name')}
{client_prof.get('legal_address') or '____________________'}    {exec_cfg.get('legal_address')}
тел./факс: {client_prof.get('phone_fax') or '____________'}    тел./факс: {exec_cfg.get('phone_fax') or '____________'}
р/с {client_prof.get('iban') or '____________________'}{cli_iban2}    р/с {exec_cfg.get('iban')}
в {client_prof.get('bank_name') or '________________'}, адрес банка: {client_prof.get('bank_address') or '________________'}    в {exec_cfg.get('bank_name')}, адрес банка: {exec_cfg.get('bank_address')}
БИК {client_prof.get('bic') or '________'} | УНП {client_prof.get('unp') or '_________'}{cli_okpo}    БИК {exec_cfg.get('bic')} | УНП {exec_cfg.get('unp')}
Эл. адрес: {c_emails}                                   Эл. адрес: {e_email}

{client_prof.get('signer_role', 'Руководитель')} _____________ / {cli_dir} /    {exec_cfg.get('signer_role', 'Директор')} _____________ / {exec_dir} /
М.П.                                                    М.П.
"""

def extract_text_from_uploaded_doc(file_bytes: bytes, filename: str) -> str:
    if filename.lower().endswith(".docx"):
        doc = Document(io.BytesIO(file_bytes))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    return file_bytes.decode("utf-8", errors="ignore")


def analyze_contract_redline(base_text: str, edited_text: str) -> Tuple[str, str]:
    base_lines = [x.strip() for x in base_text.splitlines() if x.strip()]
    edit_lines = [x.strip() for x in edited_text.splitlines() if x.strip()]
    diff = list(difflib.ndiff(base_lines, edit_lines))
    html_parts = ["<div style='font-family:Arial,sans-serif;font-size:13px;line-height:1.5;background:#fff;padding:10px;border:1px solid #cbd5e1;border-radius:6px;'>"]
    risks: List[str] = []
    changes_cnt = 0
    for line in diff:
        if line.startswith("- "):
            changes_cnt += 1
            txt = line[2:]
            html_parts.append(f"<div style='background:#fee2e2;color:#991b1b;text-decoration:line-through;padding:2px 6px;'>− {txt}</div>")
            low = txt.lower()
            if "предоплат" in low or "оплат" in low: risks.append("💰 [Финансовый риск]: Изменено условие 100% предоплаты или срок оплаты.")
            if "односторонний акт" in low or "минфина" in low: risks.append("📒 [Бухгалтерский риск (Минфин РБ № 13)]: Изменён порядок закрытия Акта.")
            if "168" in low or "закуп" in low: risks.append("⚖️ [Риск закупок (Пост. Совмина № 168)]: Ослаблены гарантии Заказчика по процедурам закупки.")
        elif line.startswith("+ "):
            changes_cnt += 1
            txt = line[2:]
            html_parts.append(f"<div style='background:#dcfce7;color:#166534;font-weight:700;padding:2px 6px;'>+ {txt}</div>")
            if "отсрочк" in txt.lower() or "по факту" in txt.lower(): risks.append("💰 [Финансовый риск]: Предложена постоплата вместо аванса.")
        elif line.startswith("  "):
            html_parts.append(f"<div style='color:#374151;padding:1px 6px;'>{line[2:]}</div>")
    html_parts.append("</div>")
    if changes_cnt == 0:
        return "<div style='color:#166534;font-weight:700;'>✅ Текст полностью совпадает с эталонным шаблоном.</div>", "Отклонений не выявлено."
    return "".join(html_parts), "\n".join(list(dict.fromkeys(risks)) or ["ℹ️ Внесены редакционные уточнения."])


def build_docx_bytes(title: str, body_text: str) -> bytes:
    doc = Document()
    doc.add_heading(title, level=1)
    for para in body_text.split("\n"):
        doc.add_paragraph(para)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def detect_scanned_doc_category(filename: str, text_hint: str = "") -> Tuple[str, str]:
    src = f"{filename} {text_hint}".lower()
    if "прейскурант" in src or "прайс" in src: return "02_Прейскуранты_и_Приказы", "Прейскурант отпускных цен"
    if "устав" in src or "свидетельств" in src or "егр" in src or "усн" in src: return "01_Учредительные_и_Устав", "Учредительный документ / Устав / УСН"
    if "квитанц" in src or "белпочт" in src or "реестр" in src: return "Почта", "Почтовая квитанция / Реестр отправки"
    if "акт" in src: return "Акт", "Подписанный Акт сдачи-приёмки"
    if "соглашен" in src or "скидк" in src: return "ДопСоглашение", "Дополнительное соглашение"
    if "договор" in src: return "Договор", "Подписанный Договор оказания услуг"
    if "платеж" in src or "выписк" in src or "счет" in src or "счёт" in src: return "Оплата", "Счёт / Платёжное поручение"
    return "03_Банк_и_Печать", "Прочий документ"


def render_pricelist_doc_text(exec_cfg: Dict[str, Any], plist: Dict[str, Dict[str, Any]]) -> str:
    pl_num = exec_cfg.get("pricelist_num", "1")
    pl_dt = exec_cfg.get("pricelist_approved_date") or datetime.now().strftime("%d.%m.%Y")
    is_vat = exec_cfg.get("tax_mode") == "OSN_VAT_20"
    vat_r = float(exec_cfg.get("vat_rate_pct", 20.0))
    exec_dir = exec_cfg.get("director_name") or "____________________"
    lines = [
        f"УТВЕРЖДАЮ: {exec_cfg.get('signer_role', 'Директор')} {exec_cfg.get('org_name')} _____________ / {exec_dir} /",
        f"Дата утверждения: «{pl_dt}»\n",
        f"ПРИЛОЖЕНИЕ № 1 к Договору оказания услуг",
        f"ПРЕЙСКУРАНТ ОТПУСКНЫХ ЦЕН № {pl_num} (действует с {pl_dt})\n",
    ]
    for idx, (ik, im) in enumerate(plist.items(), 1):
        p_no = float(im["base_price_byn"])
        p_with = round(p_no * (1.0 + vat_r / 100.0), 2) if is_vat else p_no
        vat_lbl = f"с НДС ({vat_r:.0f}%): {p_with:.2f} BYN" if is_vat else "Без НДС (УСН гл. 32 НК РБ)"
        lines.append(f"{idx}. [{ik}] {im['title']} — База без НДС: {p_no:.2f} BYN/мес | Итого: {vat_lbl}")
    lines.append("\nПримечание: Итоговая стоимость для Заказчика рассчитывается пропорционально составу подключённых опций и действующих скидок.")
    return "\n".join(lines)


def render_add_agreement_text(agr_num: str, agr_date: str, contract_num: str, contract_date: str, exec_cfg: Dict[str, Any], client_prof: Dict[str, Any], disc_desc: str) -> str:
    exec_signer = format_signer_clause(exec_cfg.get("signer_role", "директора"), exec_cfg.get("director_name", ""), exec_cfg.get("director_basis", "Устава"), exec_cfg.get("poa_num", ""), exec_cfg.get("poa_date", ""))
    cli_signer = format_signer_clause(client_prof.get("signer_role", "руководителя"), client_prof.get("director_name", ""), client_prof.get("director_basis", "Устава"), client_prof.get("poa_num", ""), client_prof.get("poa_date", ""))
    return (
        f"ДОПОЛНИТЕЛЬНОЕ СОГЛАШЕНИЕ № {agr_num} от «{agr_date}»\n"
        f"к Договору оказания услуг № {contract_num} от «{contract_date}»\n\n"
        f"{exec_cfg.get('org_name')} («Исполнитель»), {exec_signer}, и {client_prof.get('org_name')} («Заказчик»), {cli_signer}, заключили настоящее Дополнительное соглашение о нижеследующем:\n"
        f"1. Стороны согласовали предоставление Заказчику скидки от действующего Прейскуранта отпускных цен Исполнителя на следующих условиях:\n   {disc_desc}\n"
        f"2. Скидка не предоставляется при наличии просроченной дебиторской задолженности Заказчика и не суммируется с иными скидками (применяется наибольшая).\n"
        f"3. Настоящее Дополнительное соглашение составлено в двух экземплярах и является неотъемлемой частью Договора № {contract_num}.\n\n"
        f"Заказчик: ________________ / {client_prof.get('director_name') or '____________'} / (М.П.)    "
        f"Исполнитель: ________________ / {exec_cfg.get('director_name') or '____________'} / (М.П.)"
    )


def build_invoice_and_act_html(
    doc_kind: str, doc_num: str, doc_date: str, period_ym: str, contract_num: str,
    exec_cfg: Dict[str, Any], client_prof: Dict[str, Any], tariff_calc: Dict[str, Any],
) -> Tuple[str, str]:
    """Возвращает пару (HTML для печати, чистый текст для .docx и .pdf) Счёта или Акта с суммой прописью."""
    is_vat = exec_cfg.get("tax_mode") == "OSN_VAT_20"
    vat_rate_str = f"{exec_cfg.get('vat_rate_pct', 20):.0f}%" if is_vat else "Без НДС"
    rows_html, txt_lines = "", []
    for idx, ln in enumerate(tariff_calc.get("lines", []), 1):
        rows_html += (
            f"<tr><td align='center'>{idx}</td><td><b>{ln['title']}</b><br/><small>{ln['included_options']} ({ln['discount_info']})</small></td>"
            f"<td align='center'>мес.</td><td align='center'>1</td><td align='right'>{ln['price_after_disc_no_vat']:.2f}</td>"
            f"<td align='center'>{vat_rate_str}</td><td align='right'>{ln['vat_byn']:.2f}</td><td align='right'><b>{ln['final_byn']:.2f}</b></td></tr>"
        )
        txt_lines.append(f"{idx}. {ln['title']} ({ln['discount_info']}) — {ln['final_byn']:.2f} BYN")
    tot_words = amount_to_words_byn(tariff_calc["total_payable"])
    vat_words = amount_to_words_byn(tariff_calc["total_vat"]) if is_vat else "Без НДС (глава 32 НК РБ)"
    exec_dir = exec_cfg.get("director_name") or "____________________"
    head_t = f"СЧЁТ НА ОПЛАТУ № {doc_num} от {doc_date}" if doc_kind == "INVOICE" else f"АКТ № {doc_num} сдачи-приёмки оказанных услуг от {doc_date} (период {period_ym})"
    plain_txt = (
        f"{head_t}\nОснование: Договор № {contract_num}\n"
        f"Исполнитель: {exec_cfg.get('org_name')}, УНП {exec_cfg.get('unp')}, {exec_cfg.get('legal_address')}, р/с {exec_cfg.get('iban')} в {exec_cfg.get('bank_name')} ({exec_cfg.get('bank_address')}), БИК {exec_cfg.get('bic')}\n"
        f"Заказчик: {client_prof.get('org_name')}, УНП {client_prof.get('unp')}, {client_prof.get('legal_address')}, р/с {client_prof.get('iban')} в {client_prof.get('bank_name')} ({client_prof.get('bank_address')}), БИК {client_prof.get('bic')}\n\n"
        + "\n".join(txt_lines)
        + f"\n\nСумма НДС: {vat_words}\nВсего: {tariff_calc['total_payable']:.2f} ({tot_words})\n"
        + f"Заказчик: _____________ / {client_prof.get('director_name') or '____________'} / (М.П.)    Исполнитель: _____________ / {exec_dir} / (М.П.)"
    )
    stamp = f"<div style='border:2px solid #1e3a8a;color:#1e3a8a;padding:5px 8px;width:270px;font-size:11px;margin-bottom:8px;'><b>ЭКЗЕМПЛЯР {exec_cfg.get('org_name')}</b><br/>ВЕРНУТЬ ПО АДРЕСУ: {exec_cfg.get('legal_address')}</div>" if doc_kind == "ACT" else ""
    html_out = (
        "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'><style>body{font-family:'Times New Roman',serif;margin:22px;font-size:12.5px;}table{width:100%;border-collapse:collapse;margin:10px 0;}th,td{border:1px solid #000;padding:5px;}th{background:#f3f4f6;}@media print{.no-print{display:none;}}</style></head><body>"
        "<div class='no-print'><button onclick='window.print()' style='padding:6px 14px;background:#8b0000;color:#fff;border:none;border-radius:4px;font-family:Arial;font-weight:bold;cursor:pointer;'>🖨️ Печать / PDF</button></div>"
        f"{stamp}<h2 style='text-align:center;'>{head_t}</h2><p><b>Основание:</b> Договор № {contract_num}<br/><b>Исполнитель:</b> {exec_cfg.get('org_name')}, УНП {exec_cfg.get('unp')}, р/с {exec_cfg.get('iban')}, {exec_cfg.get('bank_name')} ({exec_cfg.get('bank_address')}), БИК {exec_cfg.get('bic')}<br/><b>Заказчик:</b> {client_prof.get('org_name')}, УНП {client_prof.get('unp')}, р/с {client_prof.get('iban')}, {client_prof.get('bank_name')} ({client_prof.get('bank_address')}), БИК {client_prof.get('bic')}</p>"
        f"<table><tr><th>№</th><th>Наименование услуги</th><th>Ед.</th><th>Кол-во</th><th>Цена без НДС</th><th>НДС %</th><th>Сумма НДС</th><th>Итого BYN</th></tr>{rows_html}</table>"
        f"<p><b>Сумма НДС:</b> {vat_words}<br/><b>Всего: {tariff_calc['total_payable']:.2f} ({tot_words})</b></p>"
        f"<p>Заказчик: _____________ / {client_prof.get('director_name') or '____________'} / (М.П.) &nbsp;&nbsp;&nbsp; Исполнитель: _____________ / {exec_dir} / (М.П.)</p></body></html>"
    )
    return html_out, plain_txt
