#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SEMANTIC_AUDIT.PY
Семантический аудит микрофайлов (v4.3)
Проверка: структура, функция, регуляция, уровень, GAP, связи

УЛУЧШЕНИЯ v4.3:
- Экспорт в HTML (интерактивный дашборд)
- Цветной вывод (✅/❌/⚠️)
- Прогресс-бар (tqdm)
"""

import json
import sys
import re
import time
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

# ============================================================
# ПРОГРЕСС-БАР
# ============================================================

try:
    from tqdm import tqdm
    TQDM_AVAILABLE = True
except ImportError:
    TQDM_AVAILABLE = False

def get_progress_bar(iterable, desc: str = "", total: int = None):
    if TQDM_AVAILABLE:
        return tqdm(iterable, desc=desc, total=total, unit="шт", ncols=80)
    return iterable

# ============================================================
# КОНСТАНТЫ
# ============================================================

SCRIPT_DIR = Path(__file__).parent
LIVER_DIR = Path("D:/АЛЬГИМЕД/RAG/DIGITAL COW/ПЕЧЕНЬ")
REPORTS_DIR = LIVER_DIR / "reports"
AUDIT_DIR = REPORTS_DIR / "semantic_audit"

LEVELS = ["органный", "тканевой", "клеточный", "субклеточный", "молекулярный"]

ALL_GAPS = [
    "GAP-02", "GAP-03", "GAP-01", "GAP-04", "GAP-12", "GAP-13", "GAP-26", "GAP-31",
    "GAP-05", "GAP-09", "GAP-10", "GAP-11", "GAP-25", "GAP-06", "GAP-07", "GAP-08"
]

# ============================================================
# ЦВЕТА
# ============================================================

class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    RESET = '\033[0m'
    BOLD = '\033[1m'

def color_ok(text: str) -> str:
    return f"{Colors.GREEN}✅ {text}{Colors.RESET}"

def color_fail(text: str) -> str:
    return f"{Colors.RED}❌ {text}{Colors.RESET}"

def color_warn(text: str) -> str:
    return f"{Colors.YELLOW}⚠️ {text}{Colors.RESET}"

def color_info(text: str) -> str:
    return f"{Colors.BLUE}ℹ️ {text}{Colors.RESET}"

# ============================================================
# ЗАГРУЗКА ДАННЫХ
# ============================================================

def load_microfiles(file_path: Path) -> List[Dict]:
    if not file_path.exists():
        return []
    result = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            try:
                data = json.loads(line.strip())
                if isinstance(data, dict) and 'id' in data:
                    result.append(data)
            except:
                continue
    return result

def load_links(file_path: Path) -> List[Dict]:
    if not file_path.exists():
        return []
    result = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            try:
                data = json.loads(line.strip())
                if isinstance(data, dict):
                    result.append(data)
            except:
                continue
    return result

def load_snapshot_base() -> Dict:
    snapshot_file = LIVER_DIR / "слепок_базы.json"
    if not snapshot_file.exists():
        return {}
    with open(snapshot_file, 'r', encoding='utf-8') as f:
        return json.load(f)

# ============================================================
# СЕМАНТИЧЕСКИЙ АУДИТ
# ============================================================

def audit_structure(mf: Dict) -> List[str]:
    """Проверяет поле structure"""
    issues = []
    structure = mf.get('structure', '')
    if not structure or len(structure.strip()) < 5:
        issues.append("structure отсутствует или слишком короткое")
    return issues

def audit_function(mf: Dict) -> List[str]:
    """Проверяет поле function"""
    issues = []
    function = mf.get('function', '')
    if not function or len(function.strip()) < 5:
        issues.append("function отсутствует или слишком короткое")
    return issues

def audit_regulation(mf: Dict) -> List[str]:
    """Проверяет поле regulation"""
    issues = []
    regulation = mf.get('regulation', '')
    if not regulation or len(regulation.strip()) < 3:
        issues.append("regulation отсутствует или слишком короткое")
    return issues

def audit_level(mf: Dict) -> List[str]:
    """Проверяет поле level"""
    issues = []
    level = mf.get('level', '')
    if level not in LEVELS:
        issues.append(f"невалидный уровень: '{level}' (должен быть: {', '.join(LEVELS)})")
    return issues

def audit_gap(mf: Dict) -> List[str]:
    """Проверяет поле gap_reference"""
    issues = []
    gap = mf.get('gap_reference', '')
    if gap and gap not in ALL_GAPS:
        issues.append(f"невалидный GAP: '{gap}'")
    if not gap:
        issues.append("gap_reference отсутствует")
    return issues

def audit_connections(mf: Dict, all_links: List[Dict]) -> List[str]:
    """Проверяет связи"""
    issues = []
    mf_id = mf.get('id', '')
    if not mf_id:
        issues.append("ID отсутствует")
        return issues
    
    # Считаем связи
    connected_to = []
    for link in all_links:
        if link.get('from') == mf_id:
            to_id = link.get('to')
            if to_id:
                connected_to.append(to_id)
        elif link.get('to') == mf_id:
            from_id = link.get('from')
            if from_id:
                connected_to.append(from_id)
    
    # Проверяем уникальность связей
    unique_connections = list(set(connected_to))
    
    if len(unique_connections) < 1:
        issues.append("нет связей (изолированный MF)")
    elif len(unique_connections) < 3:
        issues.append(f"мало связей: {len(unique_connections)} (минимум 3)")
    
    # Проверяем, что связи записаны в поле connections
    mf_connections = mf.get('connections', [])
    if not mf_connections and unique_connections:
        issues.append("поле connections пусто, но связи существуют")
    elif mf_connections and not unique_connections:
        issues.append("поле connections заполнено, но связи не найдены")
    
    return issues

def audit_atomicity(mf: Dict) -> List[str]:
    """Проверяет, что MF описывает одну сущность (атомарность)"""
    issues = []
    name = mf.get('name', '')
    # Проверяем наличие разделителей, указывающих на несколько сущностей
    separators = [' и ', ' или ', ',', ';', ' / ']
    if any(sep in name for sep in separators):
        issues.append(f"MF описывает несколько сущностей: '{name}'")
    
    # Проверяем длину function — если слишком длинная, возможно, смешано несколько фактов
    function = mf.get('function', '')
    if len(function) > 200:
        issues.append(f"function слишком длинная ({len(function)} символов), вероятно, смешано несколько фактов")
    
    return issues

def audit_source_quote(mf: Dict) -> List[str]:
    """Проверяет наличие и качество source_quote"""
    issues = []
    source_quote = mf.get('source_quote', '')
    
    if not source_quote:
        issues.append("Нет source_quote (галлюцинация?)")
    elif len(source_quote) < 10:
        issues.append(f"source_quote слишком короткая: '{source_quote}'")
    
    # Проверяем, есть ли поле source (должен быть 'pdf' или 'logical_inference')
    source = mf.get('source', '')
    if source not in ['pdf', 'logical_inference', 'user']:
        issues.append(f"Неизвестный источник: '{source}'")
    
    return issues

def audit_connections_quality(mf: Dict, all_links: List[Dict]) -> List[str]:
    """Проверяет качество связей: типы, разнообразие, звездообразный граф"""
    issues = []
    mf_id = mf.get('id', '')
    if not mf_id:
        return issues
    
    # Находим все связи, где участвует этот MF
    connections = []
    for link in all_links:
        if link.get('from') == mf_id or link.get('to') == mf_id:
            connections.append(link)
    
    if len(connections) < 3:
        issues.append(f"Мало связей: {len(connections)} (минимум 3)")
    
    # Проверяем разнообразие типов связей
    types = [l.get('type') for l in connections if l.get('type')]
    unique_types = set(types)
    
    # Ожидаемые типы
    expected_types = ['regulatory', 'substrate', 'functional']
    missing_types = [t for t in expected_types if t not in unique_types]
    if missing_types:
        issues.append(f"Нет типов связей: {', '.join(missing_types)}")
    
    # Проверяем, нет ли доминирования одного типа
    if types:
        from collections import Counter
        type_counts = Counter(types)
        most_common_type, most_common_count = type_counts.most_common(1)[0]
        if most_common_count > len(types) * 0.6:
            issues.append(f"Доминирует тип '{most_common_type}' ({most_common_count}/{len(types)})")
    
    # Проверяем звездообразный граф (слишком много связей с MF-START-001)
    start_links = [l for l in connections if 'MF-START-001' in (l.get('from'), l.get('to'))]
    if connections and len(start_links) > len(connections) * 0.5:
        issues.append(f"Слишком много связей с MF-START-001: {len(start_links)} из {len(connections)}")
    
    # Проверяем силу связей
    weak_links = [l for l in connections if l.get('strength', 0) < 0.5]
    if weak_links:
        issues.append(f"{len(weak_links)} связей с низкой силой (< 0.5)")
    
    return issues

def audit_mf(mf: Dict, all_links: List[Dict]) -> Dict:
    """Проводит полный семантический аудит одного MF"""
    issues = []
    
    # Структура
    issues.extend(audit_structure(mf))
    # Функция
    issues.extend(audit_function(mf))
    # Регуляция
    issues.extend(audit_regulation(mf))
    # Уровень
    issues.extend(audit_level(mf))
    # GAP
    issues.extend(audit_gap(mf))
    # Связи (базовые)
    issues.extend(audit_connections(mf, all_links))
    # Атомарность (НОВОЕ)
    issues.extend(audit_atomicity(mf))
    # Source_quote (НОВОЕ)
    issues.extend(audit_source_quote(mf))
    # Качество связей (НОВОЕ)
    issues.extend(audit_connections_quality(mf, all_links))
    
    # Вычисляем score (теперь 9 проверок вместо 6)
    total_checks = 9
    passed = total_checks - len(issues)
    score = round((passed / total_checks) * 100, 1) if total_checks > 0 else 0
    
    return {
        "id": mf.get('id', 'unknown'),
        "name": mf.get('name', 'unknown'),
        "level": mf.get('level', 'unknown'),
        "gap": mf.get('gap_reference', 'unknown'),
        "issues": issues,
        "score": score,
        "status": "PASSED" if score >= 80 else "FAILED"
    }

# ============================================================
# ПАРАЛЛЕЛЬНЫЙ АУДИТ
# ============================================================

def run_parallel_audit(microfiles: List[Dict], all_links: List[Dict], workers: int = 8) -> List[Dict]:
    """Запускает аудит параллельно с прогресс-баром"""
    results = []
    
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(audit_mf, mf, all_links): mf for mf in microfiles}
        
        iterator = get_progress_bar(futures, desc="Аудит MF", total=len(futures))
        
        for future in iterator:
            try:
                result = future.result(timeout=30)
                results.append(result)
            except Exception as e:
                print(f"❌ Ошибка аудита: {e}")
    
    return results

# ============================================================
# ГЕНЕРАЦИЯ HTML-ОТЧЁТА
# ============================================================

def generate_html_report(results: List[Dict], output_file: Path) -> str:
    """Генерирует интерактивный HTML-отчёт"""
    
    # Статистика
    total = len(results)
    passed = sum(1 for r in results if r['status'] == 'PASSED')
    failed = total - passed
    avg_score = sum(r['score'] for r in results) / total if total > 0 else 0
    
    # Группировка по уровню
    level_stats = {}
    for r in results:
        level = r.get('level', 'unknown')
        if level not in level_stats:
            level_stats[level] = {'total': 0, 'passed': 0, 'failed': 0}
        level_stats[level]['total'] += 1
        if r['status'] == 'PASSED':
            level_stats[level]['passed'] += 1
        else:
            level_stats[level]['failed'] += 1
    
    # Группировка по GAP
    gap_stats = {}
    for r in results:
        gap = r.get('gap', 'unknown')
        if gap not in gap_stats:
            gap_stats[gap] = {'total': 0, 'passed': 0, 'failed': 0}
        gap_stats[gap]['total'] += 1
        if r['status'] == 'PASSED':
            gap_stats[gap]['passed'] += 1
        else:
            gap_stats[gap]['failed'] += 1
    
    # Топ проблем
    issue_counts = {}
    for r in results:
        for issue in r['issues']:
            issue_counts[issue] = issue_counts.get(issue, 0) + 1
    top_issues = sorted(issue_counts.items(), key=lambda x: x[1], reverse=True)[:10]
    
    # Генерация HTML
    html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Семантический аудит — Цифровая печень</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; 
               background: #f5f7fa; padding: 20px; }}
        .container {{ max-width: 1400px; margin: 0 auto; }}
        h1 {{ color: #2c3e50; margin-bottom: 20px; }}
        .summary {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); 
                    gap: 15px; margin-bottom: 30px; }}
        .card {{ background: white; padding: 20px; border-radius: 10px; 
                box-shadow: 0 2px 10px rgba(0,0,0,0.1); text-align: center; }}
        .card .number {{ font-size: 32px; font-weight: bold; }}
        .card .label {{ color: #7f8c8d; font-size: 14px; }}
        .card.passed .number {{ color: #27ae60; }}
        .card.failed .number {{ color: #e74c3c; }}
        .card.score .number {{ color: #2980b9; }}
        
        .filters {{ background: white; padding: 15px; border-radius: 10px; 
                   margin-bottom: 20px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
        .filters select, .filters input {{ padding: 8px 12px; margin-right: 10px; 
                                           border: 1px solid #ddd; border-radius: 5px; }}
        
        table {{ width: 100%; background: white; border-radius: 10px; 
                overflow: hidden; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
        th {{ background: #2c3e50; color: white; padding: 12px; text-align: left; }}
        td {{ padding: 10px 12px; border-bottom: 1px solid #ecf0f1; }}
        tr:hover {{ background: #f8f9fa; }}
        .status-passed {{ color: #27ae60; font-weight: bold; }}
        .status-failed {{ color: #e74c3c; font-weight: bold; }}
        .score-high {{ color: #27ae60; }}
        .score-mid {{ color: #f39c12; }}
        .score-low {{ color: #e74c3c; }}
        .issues {{ color: #e74c3c; font-size: 13px; }}
        
        .charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin: 20px 0; }}
        .chart {{ background: white; padding: 20px; border-radius: 10px; 
                 box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
        .chart h3 {{ margin-bottom: 10px; color: #2c3e50; }}
        .bar {{ height: 20px; background: #ecf0f1; border-radius: 10px; overflow: hidden; margin: 5px 0; }}
        .bar-fill {{ height: 100%; border-radius: 10px; transition: width 0.3s; }}
        .bar-fill.good {{ background: #27ae60; }}
        .bar-fill.warn {{ background: #f39c12; }}
        .bar-fill.bad {{ background: #e74c3c; }}
        
        @media (max-width: 768px) {{
            .charts {{ grid-template-columns: 1fr; }}
            .summary {{ grid-template-columns: 1fr 1fr; }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>🔬 Семантический аудит микрофайлов</h1>
        <p style="color: #7f8c8d; margin-bottom: 20px;">Дата: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
        
        <div class="summary">
            <div class="card score">
                <div class="number">{avg_score:.1f}%</div>
                <div class="label">Средний балл</div>
            </div>
            <div class="card passed">
                <div class="number">{passed}</div>
                <div class="label">✅ Пройдено</div>
            </div>
            <div class="card failed">
                <div class="number">{failed}</div>
                <div class="label">❌ Не пройдено</div>
            </div>
            <div class="card">
                <div class="number">{total}</div>
                <div class="label">Всего MF</div>
            </div>
        </div>
        
        <div class="charts">
            <div class="chart">
                <h3>Распределение по уровням</h3>
"""
    
    for level, stats in level_stats.items():
        pct = (stats['passed'] / stats['total'] * 100) if stats['total'] > 0 else 0
        color = 'good' if pct >= 80 else 'warn' if pct >= 50 else 'bad'
        html += f"""
                <div>{level} <span style="float:right;">{stats['passed']}/{stats['total']} ({pct:.0f}%)</span></div>
                <div class="bar"><div class="bar-fill {color}" style="width:{pct}%;"></div></div>
"""
    
    html += """
            </div>
            <div class="chart">
                <h3>Топ проблем</h3>
"""
    
    for issue, count in top_issues:
        pct = (count / total * 100) if total > 0 else 0
        html += f"""
                <div>{issue} <span style="float:right;">{count} ({pct:.0f}%)</span></div>
                <div class="bar"><div class="bar-fill bad" style="width:{pct*2}%;"></div></div>
"""
    
    html += """
            </div>
        </div>
        
        <div class="filters">
            <input type="text" id="search" placeholder="Поиск по имени..." onkeyup="filterTable()">
            <select id="levelFilter" onchange="filterTable()">
                <option value="">Все уровни</option>
"""
    
    for level in LEVELS:
        html += f'<option value="{level}">{level}</option>\n'
    
    html += """
            </select>
            <select id="statusFilter" onchange="filterTable()">
                <option value="">Все статусы</option>
                <option value="PASSED">✅ Пройдено</option>
                <option value="FAILED">❌ Не пройдено</option>
            </select>
        </div>
        
        <table>
            <thead>
                <tr>
                    <th>ID</th>
                    <th>Название</th>
                    <th>Уровень</th>
                    <th>GAP</th>
                    <th>Оценка</th>
                    <th>Статус</th>
                    <th>Проблемы</th>
                </tr>
            </thead>
            <tbody id="tableBody">
"""
    
    for r in sorted(results, key=lambda x: x['score']):
        score_class = 'score-high' if r['score'] >= 80 else 'score-mid' if r['score'] >= 50 else 'score-low'
        status_class = 'status-passed' if r['status'] == 'PASSED' else 'status-failed'
        issues_html = '; '.join(r['issues']) if r['issues'] else '—'
        
        html += f"""
                <tr data-name="{r['name'].lower()}" data-level="{r['level']}" data-status="{r['status']}">
                    <td><code>{r['id']}</code></td>
                    <td>{r['name']}</td>
                    <td>{r['level']}</td>
                    <td>{r['gap']}</td>
                    <td class="{score_class}">{r['score']:.1f}%</td>
                    <td class="{status_class}">{r['status']}</td>
                    <td class="issues">{issues_html}</td>
                </tr>
"""
    
    html += """
            </tbody>
        </table>
    </div>
    
    <script>
        function filterTable() {
            const search = document.getElementById('search').value.toLowerCase();
            const level = document.getElementById('levelFilter').value;
            const status = document.getElementById('statusFilter').value;
            const rows = document.querySelectorAll('#tableBody tr');
            
            rows.forEach(row => {
                const name = row.dataset.name || '';
                const rowLevel = row.dataset.level || '';
                const rowStatus = row.dataset.status || '';
                let show = true;
                
                if (search && !name.includes(search)) show = false;
                if (level && rowLevel !== level) show = false;
                if (status && rowStatus !== status) show = false;
                
                row.style.display = show ? '' : 'none';
            });
        }
    </script>
</body>
</html>
"""
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(html)
    
    return str(output_file)

# ============================================================
# ОСНОВНАЯ ФУНКЦИЯ
# ============================================================

def run_semantic_audit(workers: int = 8) -> Dict:
    print("\n" + "=" * 60)
    print("🔬 ЗАПУСК СЕМАНТИЧЕСКОГО АУДИТА (v4.3)")
    print("=" * 60)
    
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    
    # Загрузка данных
    print("\n📂 Загрузка данных...")
    mf_file = LIVER_DIR / "микрофайлы.jsonl"
    links_file = LIVER_DIR / "связи.jsonl"
    
    microfiles = load_microfiles(mf_file)
    links = load_links(links_file)
    
    print(f"   Загружено: {len(microfiles)} MF, {len(links)} связей")
    
    if not microfiles:
        print("❌ Нет MF для аудита")
        return {"error": "No microfiles found"}
    
    # Запуск аудита
    print(f"\n🔍 Семантический аудит ({workers} потоков)...")
    start_time = time.time()
    
    results = run_parallel_audit(microfiles, links, workers)
    
    elapsed = time.time() - start_time
    print(f"   Аудит завершён за {elapsed:.1f} сек")
    
    # Статистика
    total = len(results)
    passed = sum(1 for r in results if r['status'] == 'PASSED')
    failed = total - passed
    avg_score = sum(r['score'] for r in results) / total if total > 0 else 0
    
    print("\n📊 РЕЗУЛЬТАТЫ АУДИТА:")
    print(f"   {color_ok('Пройдено:')} {passed} ({passed/total*100:.1f}%)")
    print(f"   {color_fail('Не пройдено:')} {failed} ({failed/total*100:.1f}%)")
    print(f"   {color_info('Средний балл:')} {avg_score:.1f}%")
    print(f"   {color_warn('Проблемных MF:')} {failed}")
    
    # Сохранение JSON-отчёта
    report_file = AUDIT_DIR / f"semantic_audit_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(report_file, 'w', encoding='utf-8') as f:
        json.dump({
            "timestamp": datetime.now().isoformat(),
            "total": total,
            "passed": passed,
            "failed": failed,
            "avg_score": avg_score,
            "results": results
        }, f, ensure_ascii=False, indent=2)
    print(f"\n📄 JSON-отчёт: {report_file}")
    
    # Генерация HTML-отчёта
    html_file = AUDIT_DIR / f"semantic_audit_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
    html_path = generate_html_report(results, html_file)
    print(f"🌐 HTML-отчёт: {html_path}")
    
    # Статус
    overall_status = "PASSED" if failed == 0 else "FAILED"
    if overall_status == "PASSED":
        print(f"\n{color_ok('ВСЕ MF ПРОШЛИ АУДИТ')}")
    else:
        print(f"\n{color_fail(f'ОСТАЛОСЬ {failed} ПРОБЛЕМНЫХ MF')}")
    
    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "avg_score": avg_score,
        "status": overall_status,
        "report_file": str(report_file),
        "html_file": str(html_path),
        "elapsed": round(elapsed, 1)
    }

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Семантический аудит MF")
    parser.add_argument("--workers", type=int, default=8, help="Количество потоков")
    parser.add_argument("--html-only", action="store_true", help="Только HTML-отчёт из существующего JSON")
    args = parser.parse_args()
    
    if args.html_only:
        # Найти последний JSON-отчёт
        json_files = sorted(AUDIT_DIR.glob("semantic_audit_*.json"), reverse=True)
        if not json_files:
            print("❌ Нет JSON-отчётов")
            return
        with open(json_files[0], 'r', encoding='utf-8') as f:
            data = json.load(f)
        html_file = AUDIT_DIR / f"semantic_audit_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        generate_html_report(data['results'], html_file)
        print(f"🌐 HTML-отчёт: {html_file}")
        return
    
    run_semantic_audit(workers=args.workers)

if __name__ == "__main__":
    main()
