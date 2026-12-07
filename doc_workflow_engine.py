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
    """Генерирует готовый для печати/PDF HTML-бланк Счёта-протокола или Акта оказанных услуг (РБ)."""
    rows_html = ""
    for idx, ln in enumerate(tariff_calc.get("lines", []), 1):
        rows_html += (
            f"<tr><td>{idx}</td><td><b>{ln['title']}</b><br/><small>Состав: {ln['included_options']}</small></td>"
            f"<td>1 мес.</td><td>{ln['base_price_no_vat']:.2f}</td><td>{ln['discount_info']}</td>"
            f"<td>{ln['vat_byn']:.2f}</td><td><b>{ln['final_byn']:.2f}</b></td></tr>"
        )
    vat_note = f"В том числе НДС (20%): <b>{tariff_calc['total_vat']:.2f} BYN</b>" if exec_cfg.get("tax_mode") == "OSN_VAT_20" else "Без НДС согласно гл. 32 НК РБ (УСН)"
    head_title = f"СЧЁТ-ПРОТОКОЛ СОГЛАСОВАНИЯ ДОГОВОРНОЙ ЦЕНЫ № {doc_num} от {doc_date}" if doc_kind == "INVOICE" else f"АКТ ОКАЗАННЫХ УСЛУГ № {doc_num} от {doc_date} (за период {period_ym})"
    footer_note = (
        "Оплата настоящего Счёта-протокола является акцептом договорной цены и скидок за расчётный период. Счёт действителен 5 банковских дней."
        if doc_kind == "INVOICE"
        else "Услуги оказаны в полном объёме, в установленный срок и с надлежащим качеством (подтверждается Отчётом активности Личного кабинета). Стороны претензий друг к другу не имеют."
    )
    return (
        "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'><title>" + head_title + "</title>"
        "<style>body{font-family:Arial,sans-serif;margin:28px;color:#111827;font-size:13px;line-height:1.4;}"
        "h1{color:#8b0000;font-size:17px;border-bottom:2px solid #8b0000;padding-bottom:6px;}"
        "table{width:100%;border-collapse:collapse;margin:12px 0;} th,td{border:1px solid #9ca3af;padding:6px 8px;}"
        "th{background:#f3f4f6;} .sig{display:flex;justify-content:space-between;margin-top:28px;} @media print{.no-print{display:none;}}</style></head><body>"
        "<div class='no-print' style='margin-bottom:12px;'><button onclick='window.print()' style='padding:8px 16px;background:#8b0000;color:#fff;border:none;border-radius:5px;font-weight:bold;cursor:pointer;'>🖨️ Печать / Сохранить в PDF</button></div>"
        f"<h1>{head_title}</h1><div>Основание: <b>Договор № {contract_num}</b> | Период: <b>{period_ym}</b></div>"
        f"<p><b>Исполнитель:</b> {exec_cfg.get('org_name')}, УНП {exec_cfg.get('unp')}, {exec_cfg.get('legal_address')}, р/с {exec_cfg.get('iban')}, {exec_cfg.get('bank_name')}, БИК {exec_cfg.get('bic')}<br/>"
        f"<b>Заказчик:</b> {client_prof.get('org_name')}, УНП {client_prof.get('unp')}, {client_prof.get('legal_address')}, р/с {client_prof.get('iban')}, {client_prof.get('bank_name')}, БИК {client_prof.get('bic')}</p>"
        "<table><tr><th>№</th><th>Наименование услуги (модуля / моста)</th><th>Кол-во</th><th>Тариф (BYN)</th><th>Скидка</th><th>НДС (BYN)</th><th>Итого (BYN)</th></tr>"
        f"{rows_html}</table>"
        f"<p style='text-align:right; font-size:14px;'>{vat_note} &nbsp;|&nbsp; <b>ИТОГО К ОПЛАТЕ: {tariff_calc['total_payable']:.2f} BYN</b></p>"
        f"<p><i>{footer_note}</i></p>"
        f"<div class='sig'><div><b>ИСПОЛНИТЕЛЬ:</b><br/>Директор {exec_cfg.get('org_name')}<br/><br/>_________________ / {exec_cfg.get('director_name')} /</div>"
        f"<div><b>ЗАКАЗЧИК:</b><br/>{client_prof.get('org_name')}<br/><br/>_________________ / {client_prof.get('director_name')} /</div></div></body></html>"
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