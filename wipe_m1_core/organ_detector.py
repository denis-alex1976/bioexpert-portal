#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
ORGAN_DETECTOR.PY
Определяет, для какого органа релевантен JSON.
Версия 2.0 — добавлены английские ключевые слова.
"""

import json
import re
from pathlib import Path

# Ключевые слова по органам (русские + английские)
ORGANS = {
    'печень': {
        'keywords': [
            # Русские
            'печень', 'гепатоцит', 'билирубин', 'мочевина', 'глюконеогенез',
            'гликоген', 'цитохром', 'p450', 'желчн', 'альбумин', 'амиак',
            'кетон', 'холестерин', 'липопротеин', 'детоксикация',
            # Английские
            'liver', 'hepatocyte', 'bilirubin', 'urea', 'gluconeogenesis',
            'glycogen', 'cytochrome', 'bile', 'albumin', 'ammonia',
            'ketone', 'cholesterol', 'lipoprotein', 'detoxification',
        ],
        'score': 0
    },
    'рубец': {
        'keywords': [
            # Русские
            'рубец', 'жвачк', 'летучие жирные кислоты', 'лжк', 'микробиота',
            'целлюлоз', 'ферментация', 'ацетат', 'пропионат', 'бутират',
            'метан', 'жвачные', 'преджелудк',
            # Английские
            'rumen', 'ruminal', 'fermentation', 'vfa', 'volatile fatty',
            'acetate', 'propionate', 'butyrate', 'microbiome', 'cellulose',
            'ruminant', 'methane', 'digestibility',
        ],
        'score': 0
    },
    'почки': {
        'keywords': [
            # Русские
            'почк', 'креатинин', 'клубочк', 'нефрон', 'диурез',
            'реабсорбция', 'фильтрация', 'электролит', 'мочеточник',
            # Английские
            'kidney', 'renal', 'creatinine', 'glomerul', 'nephron',
            'diuresis', 'reabsorption', 'filtration', 'electrolyte', 'ureter',
        ],
        'score': 0
    },
    'молочная_железа': {
        'keywords': [
            # Русские
            'молочн', 'лактац', 'молоко', 'вымя', 'сосок',
            'казеин', 'лактоза', 'молозиво', 'доение',
            # Английские
            'mammary', 'lactation', 'milk', 'udder', 'teat',
            'casein', 'lactose', 'colostrum', 'milking',
        ],
        'score': 0
    },
    'кишечник': {
        'keywords': [
            # Русские
            'кишечник', 'тонк', 'толст', 'всасывание', 'микробиом',
            'энтероцит', 'перистальтика', 'химус',
            # Английские
            'intestine', 'intestinal', 'absorption', 'microbiome',
            'enterocyte', 'peristalsis', 'chyme',
        ],
        'score': 0
    },
    'поджелудочная_железа': {
        'keywords': [
            # Русские
            'поджелудочн', 'инсулин', 'глюкагон', 'панкреатит',
            'островки', 'амилаза', 'липаза', 'трипсин',
            # Английские
            'pancrea', 'insulin', 'glucagon', 'amylase', 'lipase', 'trypsin',
        ],
        'score': 0
    },
    'кровь': {
        'keywords': [
            # Русские
            'кров', 'плазм', 'эритроцит', 'лейкоцит', 'тромбоцит',
            'гемоглобин', 'гематокрит', 'сыворотк',
            # Английские
            'blood', 'plasma', 'erythrocyte', 'leukocyte', 'platelet',
            'hemoglobin', 'haemoglobin', 'hematocrit', 'serum',
        ],
        'score': 0
    },
}

RESULTS_DIRS = [
    Path(r'D:\АЛЬГИМЕД\RAG\PARSER\ФАЙЛЫ\РЕЗУЛЬТАТЫ'),
    Path(r'C:\Users\d.plomodjalov\Desktop\ЗАГРУЖЕНО\ФАЙЛЫ\РЕЗУЛЬТАТЫ'),
]


def analyze_text(text: str) -> dict:
    """Анализирует текст — считает релевантность по органам."""
    results = {}
    
    for organ, config in ORGANS.items():
        score = 0
        found_keywords = []
        
        for kw in config['keywords']:
            count = len(re.findall(kw, text, re.IGNORECASE))
            if count > 0:
                score += count
                found_keywords.append(f'{kw}:{count}')
        
        results[organ] = {
            'score': score,
            'keywords': found_keywords,
        }
    
    return results


def main():
    print("=" * 60)
    print("  ОПРЕДЕЛЕНИЕ ОРГАНА ПО JSON")
    print("=" * 60)
    
    json_files = []
    for d in RESULTS_DIRS:
        if d.exists():
            json_files.extend(d.glob('*.json'))
    
    if not json_files:
        print("[ERROR] Нет JSON")
        return
    
    for json_path in json_files:
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            text = data.get('full_text', '')
            if not text:
                continue
            
            results = analyze_text(text)
            
            sorted_organs = sorted(results.items(), key=lambda x: x[1]['score'], reverse=True)
            
            print(f"\n  {json_path.name[:60]}")
            print(f"  {'─'*60}")
            
            for organ, info in sorted_organs[:3]:
                if info['score'] > 0:
                    print(f"    {organ}: score={info['score']}")
                    if info['keywords']:
                        print(f"      Ключевые: {', '.join(info['keywords'][:5])}")
            
            top_organ = sorted_organs[0]
            if top_organ[1]['score'] > 0:
                print(f"    → Рекомендация: оркестратор {top_organ[0]}")
            else:
                print(f"    → Рекомендация: нет релевантных органов")
        
        except Exception as e:
            print(f"  [ERROR] {json_path.name}: {e}")


if __name__ == '__main__':
    main()