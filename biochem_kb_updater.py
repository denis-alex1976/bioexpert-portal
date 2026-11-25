import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
import streamlit as st

_LOCAL_CORE = Path("bio-expert_core")
_DESKTOP_CORE = Path(r"C:\Users\d.plomodjalov\Desktop\БИОХИМИЯ, Логойка\ШАБЛОНЫ\bio-expert_core")
BIO_CORE_DIR = _LOCAL_CORE if _LOCAL_CORE.exists() else _DESKTOP_CORE
EXCEL_INBOX = BIO_CORE_DIR / "data" / "protocols_raw" / "excel"
EXPERT_INBOX = BIO_CORE_DIR / "data" / "protocols_raw" / "expert"
PARSED_PROTOCOLS = BIO_CORE_DIR / "data" / "parsed_protocols.jsonl"
EXPERT_RAW = BIO_CORE_DIR / "data" / "expert_conclusions_raw.jsonl"

LIT_DIR = BIO_CORE_DIR / "data" / "literature"
LIT_INBOX = LIT_DIR / "inbox_sources"
LIT_FACTS_FILE = LIT_DIR / "literature_facts.jsonl"
LIT_SOURCES_FILE = LIT_DIR / "literature_sources.jsonl"
LIT_REGISTRY_FILE = LIT_DIR / "inbox_processed_registry.json"

ANALYTE_KEYWORDS = {
    "GLU": ["глюкоз", "glucose", "гипогликем"],
    "BHB": ["бгмк", "bhb", "бета-гидроксимасл", "кетон", "кетоз"],
    "NEFA": ["нэжк", "nefa", "неэстерифицирован"],
    "TP": ["общий белок", "белок общий", "гипопротеинем", "гиперпротеинем"],
    "ALB": ["альбумин", "гипоальбуминем"],
    "UREA": ["мочевин", "urea", "гиперурем"],
    "CREA": ["креатинин", "crea", "гипокреатининем", "гиперкреатининем"],
    "AST": ["аст", "ast", "асат", "аспартатаминотрансфераз"],
    "ALT": ["алт", "alt", "алат", "аланинаминотрансфераз"],
    "GGT": ["ггт", "ggt", "гамма-глутамилтрансфераз"],
    "BIL_T": ["билирубин", "bilirubin", "гипербилирубинем"],
    "CA": ["кальций", "calcium", "гипокальцием"],
    "P": ["фосфор", "phosphorus", "гипофосфатем", "гиперфосфатем"],
    "MG": ["магний", "magnesium", "гипомагнием"],
    "ALK_RES": ["щелочн", "резерв", "ацидоз", "алкалоз"],
    "SE": ["селен", "selenium"],
    "ZN": ["цинк", "zinc"],
    "CU": ["медь", "copper"],
    "FE": ["железо", "iron", "анеми"],
    "CAROTENE": ["каротин", "витамин а", "ретинол"],
    "VIT_E": ["витамин е", "токоферол"],
    "VIT_D": ["витамин d", "витамин д", "кальциферол"],
}


def _count_jsonl_lines(p: Path) -> int:
    if not p.exists():
        return 0
    return sum(1 for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip())


def _backup_file(p: Path) -> Optional[Path]:
    if not p.exists():
        return None
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak = p.with_name(f"{p.stem}.bak_{ts}{p.suffix}")
    shutil.copy2(p, bak)
    return bak


def run_kb_pipeline_from_folders() -> Dict[str, Any]:
    """Запускает штатные run_excel_parser.py, run_expert_extractor.py и пересборку KB с бэкапом."""
    EXCEL_INBOX.mkdir(parents=True, exist_ok=True)
    EXPERT_INBOX.mkdir(parents=True, exist_ok=True)

    _backup_file(PARSED_PROTOCOLS)
    _backup_file(EXPERT_RAW)

    logs: List[str] = []
    scripts_to_run = [
        BIO_CORE_DIR / "tools" / "parsers" / "run_excel_parser.py",
        BIO_CORE_DIR / "tools" / "parsers" / "run_expert_extractor.py",
        BIO_CORE_DIR / "tools" / "kb" / "build_deviations.py",
        BIO_CORE_DIR / "tools" / "kb" / "build_complexes.py",
        BIO_CORE_DIR / "tools" / "kb" / "build_complex_to_pattern.py",
        BIO_CORE_DIR / "tools" / "kb" / "build_analyte_to_pattern.py",
        BIO_CORE_DIR / "tools" / "kb" / "build_causes.py",
        BIO_CORE_DIR / "tools" / "kb" / "build_graph.py",
        BIO_CORE_DIR / "tools" / "kb" / "build_group.py",
    ]

    all_ok = True
    for scr in scripts_to_run:
        if not scr.exists():
            logs.append(f"[SKIP] Не найден скрипт: {scr.name}")
            continue
        proc = subprocess.run(
            [sys.executable, str(scr)],
            cwd=str(BIO_CORE_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        out_txt = (proc.stdout or "").strip()
        err_txt = (proc.stderr or "").strip()
        if proc.returncode == 0:
            logs.append(f"[OK] {scr.name}: {out_txt.splitlines()[-1] if out_txt else 'выполнено'}")
        else:
            all_ok = False
            logs.append(f"[ERR] {scr.name}: {err_txt or out_txt}")

    return {"ok": all_ok, "logs": logs}


def _extract_text_from_doc(fp: Path) -> List[tuple[int, str]]:
    """Извлекает (номер_страницы_или_раздела, текст) из .docx, .pdf или .txt."""
    chunks: List[tuple[int, str]] = []
    suf = fp.suffix.lower()
    if suf == ".docx":
        import docx
        doc = docx.Document(str(fp))
        buf: List[str] = []
        sec_num = 1
        for p in doc.paragraphs:
            t = p.text.strip()
            if not t:
                continue
            buf.append(t)
            if len("\n".join(buf)) >= 900:
                chunks.append((sec_num, "\n".join(buf)))
                buf = []
                sec_num += 1
        if buf:
            chunks.append((sec_num, "\n".join(buf)))
    elif suf == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(fp))
        for idx_p, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            if txt:
                chunks.append((idx_p, txt))
    else:
        raw = fp.read_text(encoding="utf-8", errors="ignore")
        parts = [x.strip() for x in raw.split("\n\n") if x.strip()]
        for idx_s, pt in enumerate(parts, start=1):
            chunks.append((idx_s, pt))
    return chunks


def ingest_new_literature_from_inbox() -> Dict[str, Any]:
    """Безопасно извлекает факты из новых файлов в data/literature/inbox_sources в literature_facts.jsonl."""
    LIT_INBOX.mkdir(parents=True, exist_ok=True)
    processed: Dict[str, str] = {}
    if LIT_REGISTRY_FILE.exists():
        try:
            processed = json.loads(LIT_REGISTRY_FILE.read_text(encoding="utf-8"))
        except Exception:
            processed = {}

    files = sorted([f for f in LIT_INBOX.iterdir() if f.is_file() and f.suffix.lower() in (".docx", ".pdf", ".txt")])
    new_files = [f for f in files if f.name not in processed]
    if not new_files:
        return {"ok": True, "added_facts": 0, "files_processed": 0, "message": "Новых необработанных файлов в папке литературы нет."}

    _backup_file(LIT_FACTS_FILE)
    _backup_file(LIT_SOURCES_FILE)

    added_facts = 0
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")

    with LIT_FACTS_FILE.open("a", encoding="utf-8") as f_facts, LIT_SOURCES_FILE.open("a", encoding="utf-8") as f_src:
        for fp in new_files:
            src_id = re.sub(r"[^A-Za-z0-9А-Яа-я_-]+", "_", fp.stem)[:40]
            pages = _extract_text_from_doc(fp)
            file_facts = 0
            for page_no, txt in pages:
                sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", txt) if len(s.strip()) >= 35]
                for idx_sent, sent in enumerate(sentences):
                    low = sent.lower()
                    matched_analytes = [ac for ac, kws in ANALYTE_KEYWORDS.items() if any(kw in low for kw in kws)]
                    if not matched_analytes:
                        continue
                    fact_rec = {
                        "fact_id": f"{src_id}_p{page_no}_{idx_sent}_{ts_tag}",
                        "source_id": src_id,
                        "source_file": fp.name,
                        "page": page_no,
                        "species": "cattle",
                        "analytes": matched_analytes,
                        "fact_type": "literature_extract",
                        "status": "active",
                        "text": sent,
                        "ingested_at": datetime.now().isoformat(timespec="seconds"),
                    }
                    f_facts.write(json.dumps(fact_rec, ensure_ascii=False) + "\n")
                    added_facts += 1
                    file_facts += 1

            src_rec = {
                "source_id": src_id,
                "title": fp.stem,
                "file_name": fp.name,
                "facts_extracted": file_facts,
                "added_at": datetime.now().isoformat(timespec="seconds"),
            }
            f_src.write(json.dumps(src_rec, ensure_ascii=False) + "\n")
            processed[fp.name] = f"{datetime.now().isoformat(timespec='seconds')} ({file_facts} фактов)"

    LIT_REGISTRY_FILE.write_text(json.dumps(processed, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "added_facts": added_facts,
        "files_processed": len(new_files),
        "message": f"Обработано файлов: {len(new_files)}. Добавлено фактов в LB: {added_facts}. Резервная копия создана.",
    }


def render_kb_lb_updater_ui() -> None:
    """Панель управления пополнением KB и LB из папок в модуле «Биохимия крови»."""
    EXCEL_INBOX.mkdir(parents=True, exist_ok=True)
    EXPERT_INBOX.mkdir(parents=True, exist_ok=True)
    LIT_INBOX.mkdir(parents=True, exist_ok=True)

    with st.expander("🗄️ Пополнение Экспертной (KB) и Литературной (LB) баз данных из папок", expanded=False):
        c_kb, c_lb = st.columns(2)

        with c_kb:
            st.markdown("<div class='block-banner-blue'>📁 1. Экспертная база (KB: Excel + Word)</div>", unsafe_allow_html=True)
            n_xl = len(list(EXCEL_INBOX.glob("*.xlsx")))
            n_wd = len(list(EXPERT_INBOX.glob("*.docx")))
            st.caption(f"Папка Excel: `{EXCEL_INBOX}` (**{n_xl}** файлов)")
            st.caption(f"Папка Word: `{EXPERT_INBOX}` (**{n_wd}** файлов)")
            st.info(f"В базе сейчас: **{_count_jsonl_lines(PARSED_PROTOCOLS)}** протоколов и **{_count_jsonl_lines(EXPERT_RAW)}** заключений эксперта.")

            if st.button("🔄 Обработать новые протоколы и обновить KB", type="primary", use_container_width=True, key="btn_upd_kb"):
                with st.spinner("Запуск штатных парсеров и сборщиков KB (с созданием резервных копий)..."):
                    res_kb = run_kb_pipeline_from_folders()
                if res_kb["ok"]:
                    res_kb = run_kb_pipeline_from_folders()
                if res_kb["ok"]:
                    st.success("✅ Экспертная база (KB) успешно обновлена! Резервные копии сохранены.")
                else:
                    st.warning("⚠️ Обновление завершилось с предупреждениями — проверьте журнал ниже.")
                st.code("\n".join(res_kb["logs"]), language="text")

        with c_lb:
            st.markdown("<div class='block-banner-green'>📚 2. Литературная база (LB: Статьи / Книги)</div>", unsafe_allow_html=True)
            processed_reg = json.loads(LIT_REGISTRY_FILE.read_text(encoding="utf-8")) if LIT_REGISTRY_FILE.exists() else {}
            all_lit_files = [f for f in LIT_INBOX.iterdir() if f.is_file() and f.suffix.lower() in (".docx", ".pdf", ".txt")]
            unproc_lit = [f for f in all_lit_files if f.name not in processed_reg]

            st.caption(f"Папка новой литературы: `{LIT_INBOX}`")
            st.info(f"Всего файлов в папке: **{len(all_lit_files)}** | Новых (необработанных): **{len(unproc_lit)}** | Фактов в LB: **{_count_jsonl_lines(LIT_FACTS_FILE)}**")

            if st.button("📚 Индексировать новую литературу и обновить LB", type="primary", use_container_width=True, key="btn_upd_lb"):
                with st.spinner("Извлечение фактов по биомаркерам и запись в literature_facts.jsonl..."):
                    res_lb = ingest_new_literature_from_inbox()
                st.success(f"✅ {res_lb['message']}")