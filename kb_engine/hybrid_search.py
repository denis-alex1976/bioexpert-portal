_MAT_CACHE = {}
import re, json, time, hashlib, sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import numpy as np
from kb_engine.kb_storage import get_kb_conn

def _get_text_vec(text: str, dim: int = 384) -> np.ndarray:
    v = np.zeros(dim, dtype=np.float32)
    t = re.sub(r'[^а-яa-z0-9\s]', ' ', (text or '').lower())
    for tok in t.split():
        for n in (3, 4):
            for i in range(max(1, len(tok) - n + 1)):
                g = tok[i:i+n]
                h = int(hashlib.md5(g.encode('utf-8')).hexdigest()[:8], 16) % dim
                v[h] += 1.0
    norm = float(np.linalg.norm(v))
    return v / norm if norm > 0 else v

def _map_species_to_shard(species: str) -> str:
    s = (species or '').lower().strip()
    if not s: return ''
    if any(k in s for k in ('крс', 'крупный рогатый', 'коров', 'тел', 'бык')): return 'cattle'
    if any(k in s for k in ('свин', 'порос')): return 'swine'
    if any(k in s for k in ('птиц', 'кур', 'цыпл', 'бройл')): return 'poultry'
    if any(k in s for k in ('мрс', 'овц', 'овец', 'ягн', 'коз')): return 'small_ruminants'
    if any(k in s for k in ('лошад', 'жереб', 'кобыл')): return 'equine'
    if any(k in s for k in ('собак', 'щен', 'кошк', 'кот', 'мелк')): return 'pets'
    return 'general'

def hybrid_search_kb(query: str, species: str = '', limit: int = 10, cx: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    if cx is None: cx = get_kb_conn()
    shard = _map_species_to_shard(species)
    q_clean = ' '.join(re.findall(r'[А-Яа-яЁёA-Za-z0-9]{3,}', query or ''))
    fts_ids = []
    if q_clean:
        fts_q = ' OR '.join(q_clean.split()[:8])
        sql = 'SELECT c.mf_id FROM cards c JOIN cards_fts f ON c.mf_id=f.mf_id WHERE cards_fts MATCH ? AND c.status != ?'
        params: List[Any] = [fts_q, 'deprecated']
        if shard:
            sql += ' AND c.species_shard IN (?, ?)'
            params.extend([shard, 'general'])
        sql += ' LIMIT 40'
        try: fts_ids = [r[0] for r in cx.execute(sql, params).fetchall()]
        except Exception: fts_ids = []
    if shard:
        rows = cx.execute('SELECT c.mf_id, c.species_shard, c.status, e.vec FROM cards c JOIN card_embeddings e ON c.mf_id=e.mf_id WHERE c.status != ? AND c.species_shard IN (?, ?)', ('deprecated', shard, 'general')).fetchall()
    else:
        rows = cx.execute('SELECT c.mf_id, c.species_shard, c.status, e.vec FROM cards c JOIN card_embeddings e ON c.mf_id=e.mf_id WHERE c.status != ?', ('deprecated',)).fetchall()
    vec_ranks = {}; meta = {}
    if rows:
        qv = _get_text_vec(query, dim=384)
        ck_m = (shard, len(rows))
        if ck_m not in _MAT_CACHE: _MAT_CACHE[ck_m] = np.vstack([np.frombuffer(r['vec'], dtype=np.float32) for r in rows])
        mat = _MAT_CACHE[ck_m]
        sims = mat @ qv
        top_idx = np.argsort(sims)[::-1][:40]
        for rank_i, idx in enumerate(top_idx, 1):
            mid = rows[int(idx)]['mf_id']
            vec_ranks[mid] = rank_i
            meta[mid] = (rows[int(idx)]['species_shard'], rows[int(idx)]['status'])
    fts_ranks = {mid: idx + 1 for idx, mid in enumerate(fts_ids)}
    rrf = []
    for mid in set(vec_ranks) | set(fts_ranks):
        sc = (1.0 / (60 + fts_ranks[mid]) if mid in fts_ranks else 0.0) + (1.0 / (60 + vec_ranks[mid]) if mid in vec_ranks else 0.0)
        sh_v, st_v = meta.get(mid, ('general', 'partially_confirmed'))
        if shard and sh_v == shard: sc *= 1.15
        if st_v == 'confirmed': sc *= 1.15
        rrf.append((sc, mid))
    rrf.sort(key=lambda x: x[0], reverse=True)
    top_ids = [mid for _, mid in rrf[:limit]]
    if not top_ids: return []
    ph = ','.join('?' * len(top_ids))
    fetched = {r['mf_id']: dict(r) for r in cx.execute(f'SELECT * FROM cards WHERE mf_id IN ({ph})', top_ids).fetchall()}
    return [fetched[mid] for mid in top_ids if mid in fetched]

def search_macroscopic_signs(signs_text: str, species: str = '', limit: int = 8) -> List[Dict[str, Any]]:
    return hybrid_search_kb('патологоанатомические изменения вскрытие орган ' + (signs_text or ''), species=species, limit=limit)
