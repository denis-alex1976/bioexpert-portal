import json, sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional
from kb_engine.kb_storage import get_kb_conn
from kb_engine.hybrid_search import hybrid_search_kb, search_macroscopic_signs

def ask_bioexpert_mvp(query: str, species: str = '', mode: str = 'clinic', use_llm: bool = False, api_key: str = '') -> Dict[str, Any]:
    cx = get_kb_conn()
    hits = search_macroscopic_signs(query, species=species, limit=6) if mode == 'necropsy' else hybrid_search_kb(query, species=species, limit=6, cx=cx)
    mf_ids = [h['mf_id'] for h in hits if h.get('mf_id')]
    lines = []
    for h in hits[:4]:
        lines.append('- **[' + str(h['mf_id']) + ']** (' + str(h.get('species','Все виды')) + ' | ' + str(h.get('status','')) + '): ' + str(h.get('fact_summary','')))
    if use_llm and api_key and hits:
        from pilot_kb_lab import _call_deepseek_json_or_text
        ctx = '\n'.join(lines)
        prompt = f'Ты ветеринарный клинический ИИ-ассистент Биоэксперт. Отвечай строго по МНН/АДВ без торговых марок, опираясь на карточки базы и обязательно указывая их идентификаторы [MF-...].\nВопрос: {query}\nКарточки базы:\n{ctx}'
        try:
            ans = _call_deepseek_json_or_text(api_key, 'deepseek-chat', prompt, max_tokens=900)
        except Exception:
            ans = '### Доказательная сводка по базе Биоэксперт\n\n' + '\n'.join(lines)
    else:
        ans = '### Доказательная сводка по базе Биоэксперт (строго по МНН/АДВ)\n\n' + ('\n'.join(lines) if lines else 'По запросу прямых совпадений не найдено; уточните вид животного или симптомы.')
    cx.execute('INSERT INTO audit_log (ts, operation, ruleset_version, details_json) VALUES (?,?,?,?)', (datetime.now().isoformat(), 'b2c_mvp_query', '1.0.0', json.dumps({'mode': mode, 'species': species, 'query': query[:120], 'mf_ids': mf_ids}, ensure_ascii=False)))
    cx.commit()
    return {'answer': ans, 'mf_ids': mf_ids, 'hits': hits}
