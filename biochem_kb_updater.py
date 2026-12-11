import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import pandas as pd
import streamlit as st

KB_CASES_FILE = Path("biochem_cases_kb.jsonl")
_LOCAL_CORE = Path("bio-expert_core")
_DESKTOP_CORE = Path(__file__).resolve().parent / "bio-expert_core"
BIO_CORE_DIR = _LOCAL_CORE if _LOCAL_CORE.exists() else _DESKTOP_CORE

def load_biochem_cases_kb() -> List[Dict[str, Any]]:
    """Загружает накопленные прецеденты (Протокол Excel + Заключение эксперта Word) из JSONL."""
    cases: List[Dict[str, Any]] = []
    for p_cand in (KB_CASES_FILE, BIO_CORE_DIR / "data" / "cattle_biochemistry_1_395_group_refs_v4.4.jsonl"):
        if p_cand.exists():
            for ln in p_cand.read_text(encoding="utf-8", errors="ignore").splitlines():
                if ln.strip():
                    try:
                        cases.append(json.loads(ln))
                    except Exception:
                        pass
    return cases

def parse_expert_word_conclusion(docx_file) -> Dict[str, Any]:
    """Извлекает структуру экспертного заключения из Word (.docx): хозяйство, группу, паттерны и рекомендации."""
    import docx
    doc = docx.Document(docx_file)
    paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    full_txt = "\n".join(paras)
    low = full_txt.lower()

    farm_m = re.search(r"(?:принадлежащих|хозяйств[оау]|оао|спк|кфх|суп|зао)\s+[«\"]?([А-Яа-яA-Za-z0-9\s\-№\.]{3,45})[»\"]?", full_txt, re.IGNORECASE)
    farm_name = farm_m.group(1).strip() if farm_m else docx_file.name.rsplit(".", 1)[0]

    detected_patterns: List[str] = []
    kw_map = {
        "Гепатодистрофия / гепатоз": ["гепатодистроф", "гепатоз", "белково-синтетическ", "печен"],
        "Холестаз / патология желчевыводящих путей": ["холестаз", "желчевывод", "холангит", "билирубин"],
        "Панкреопатия": ["панкреопат", "панкреатит", "поджелудочн", "липаз", "амилаз"],
        "Остеодистрофия (ацидозная / алкалозная)": ["остеодистроф", "рахит", "кальциево-фосфорн"],
        "Кетоз / энергодефицит": ["кетоз", "энергодефицит", "гипогликем", "бгмк"],
        "Нефропатия (нефроз / нефрит)": ["нефроз", "нефрит", "нефропат", "почечн"],
        "Алиментарная анемия": ["анеми", "железодефицит"],
    }
    for pat_lbl, kws in kw_map.items():
        if any(k in low for k in kws):
            detected_patterns.append(pat_lbl)

    recs = [p for p in paras if any(w in p.lower() for w in ["рекоменд", "ввести", "примен", "скоррект", "исключ", "контрол"])][:6]
    return {
        "farm": farm_name,
        "raw_text": full_txt,
        "patterns": detected_patterns or ["Индивидуальный метаболический профиль"],
        "recommendations": recs,
    }

def find_similar_kb_cases(detected_titles: List[str], top_k: int = 3) -> List[Dict[str, Any]]:
    """Подбирает похожие разобранные случаи из базы прецедентов РБ по совпадению паттернов."""
    cases = load_biochem_cases_kb()
    if not cases or not detected_titles:
        return []
    q_words = set(" ".join(detected_titles).lower().split())
    scored = []
    for c in cases:
        c_txt = json.dumps(c, ensure_ascii=False).lower()
        hits = sum(1 for w in q_words if len(w) > 4 and w in c_txt)
        if hits > 0:
            scored.append((hits, c))
    scored.sort(key=lambda x: -x[0])
    return [x[1] for x in scored[:top_k]]

def render_kb_lb_updater_ui(parse_excel_fn=None) -> None:
    """Панель загрузки пар «Протокол Excel (.xlsx) + Интерпретация Word (.docx)» в базу прецедентов."""
    cases = load_biochem_cases_kb()
    with st.expander(f"🗄️ Пополнение Экспертной базы прецедентов (Пара: Протокол Excel + Заключение Word) | В базе: {len(cases)} кейсов", expanded=False):
        st.caption("Загрузите пару файлов по одному исследованию: лабораторный протокол (.xlsx) и интерпретацию эксперта (.docx). Система свяжет показатели крови с выводами и сохранит прецедент в базу знаний.")
        u1, u2 = st.columns(2)
        up_xl = u1.file_uploader("1. Протокол испытаний лаборатории (.xlsx / .csv) *:", type=["xlsx", "xls", "csv"], key="kb_pair_xl")
        up_wd = u2.file_uploader("2. Интерпретация эксперта (.docx) *:", type=["docx"], key="kb_pair_wd")

        if up_xl is not None and up_wd is not None:
            wd_parsed = parse_expert_word_conclusion(up_wd)
            xl_parsed = parse_excel_fn(up_xl, "Дойные (лактация)") if callable(parse_excel_fn) else {"animals": []}
            n_an = len(xl_parsed.get("animals", []))
            st.info(
                f"**Предпросмотр пары:** Хозяйство: **{wd_parsed['farm']}** | Животных в протоколе: **{n_an} гол.**  \n"
                f"**Распознанные синдромы эксперта:** {', '.join(wd_parsed['patterns'])}"
            )
            if st.button("✅ Верифицировать и встроить пару в базу знаний (JSONL)", type="primary", key="btn_save_kb_pair"):
                rec = {
                    "case_id": f"KB-{datetime.now().strftime('%Y%m%d-%H%M%S')}",
                    "date": datetime.now().strftime("%Y-%m-%d"),
                    "farm": wd_parsed["farm"],
                    "source_excel": up_xl.name,
                    "source_word": up_wd.name,
                    "animals_count": n_an,
                    "animals": xl_parsed.get("animals", []),
                    "expert_patterns": wd_parsed["patterns"],
                    "expert_recommendations": wd_parsed["recommendations"],
                    "expert_summary": wd_parsed["raw_text"][:2500],
                    "verification_status": "confirmed_expert",
                }
                with KB_CASES_FILE.open("a", encoding="utf-8") as f_out:
                    f_out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                st.success(f"✅ Прецедент `{rec['case_id']}` ({wd_parsed['farm']}, {n_an} гол.) успешно встроен в базу прецедентов!")
                st.rerun()