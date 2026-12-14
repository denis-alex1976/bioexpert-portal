"""
M3 EDGE PURIFIER v1.0_EMERGENCY
Уничтожает биологически абсурдные рёбра после М3
"""
import json
from pathlib import Path

# Стоп-лист непечёночных сущностей
NON_HEPATIC = {
    'трипсин', 'пепсин', 'липаза', 'нуклеазы', 'дипептидазы',
    'ячмень', 'хром', 'этанол', 'рост', 'лактация', 'гр',
    'сухой остаток', 'идеальный белок', 'хлорид', 'азот'
}

# Запрещённые пары source-target
FORBIDDEN_PAIRS = {
    ('лизин', 'лейцин'), ('лизин', 'аланин'), ('аланин', 'тирозин'),
    ('глицин', 'серин'), ('жиры', 'азот'), ('мочевина', 'глюкоза'),
    ('витамин е', 'железо'), ('витамин е', 'цинк'), ('витамин е', 'витамин с'),
    ('метионин', 'хлорид'), ('глюкоза', 'этанол'), ('глюкоза', 'хром'),
    ('глюкоза', 'сухой остаток'), ('аминокислоты', 'идеальный белок'),
    ('аминокислоты', 'ячмень'), ('аминокислоты', 'лактация'),
    ('липиды', 'рост'), ('липиды', 'эйкозаноиды')
}

def purify_edges(input_file, output_file):
    purified = []
    rejected = []
    
    with open(input_file, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            edge = json.loads(line)
            src = edge.get('source', '').lower().strip()
            tgt = edge.get('target', '').lower().strip()
            
            # Проверка на непечёночные сущности
            if src in NON_HEPATIC or tgt in NON_HEPATIC:
                rejected.append({'source': src, 'target': tgt, 'reason': 'NON_HEPATIC'})
                continue
            
            # Проверка на запрещённые пары
            if (src, tgt) in FORBIDDEN_PAIRS:
                rejected.append({'source': src, 'target': tgt, 'reason': 'FORBIDDEN_PAIR'})
                continue
            
            purified.append(edge)
    
    with open(output_file, 'w', encoding='utf-8') as f:
        for edge in purified:
            f.write(json.dumps(edge, ensure_ascii=False) + '\n')
    
    print(f'[PURIFIER] Принято: {len(purified)} рёбер')
    print(f'[PURIFIER] Отклонено: {len(rejected)} рёбер')
    return purified

if __name__ == '__main__':
    input_file = 'D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/рёбра_графа_печени_sterile.jsonl'
    output_file = 'D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/рёбра_графа_печени_purified.jsonl'
    purify_edges(input_file, output_file)