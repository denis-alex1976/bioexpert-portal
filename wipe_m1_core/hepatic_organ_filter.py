"""
ОРГАННЫЙ ФИЛЬТР М2 v1.4_BILINGUAL
Жёсткая привязка хабов к печёночному контексту (RU + EN)
Запускать после m2_creator.py, до m2_factory_sterilizer.py
"""

import json
import re
from pathlib import Path

# Списки печёночных сущностей (RU + EN)
HEPATIC_ENTITIES = {
    # Орган и структуры
    'печень', 'гепатоцит', 'гепатоциты', 'паренхима',
    'желчь', 'желчный пузырь', 'желчные протоки',
    'liver', 'hepatocyte', 'hepatocytes', 'parenchyma',
    'bile', 'gallbladder', 'bile ducts',
    
    # Ключевые метаболиты жвачных
    'пропионат', 'ацетат', 'бутират',
    'propionate', 'acetate', 'butyrate',
    
    # Углеводный обмен
    'глюкоза', 'гликоген', 'пируват', 'лактат', 'глюконеогенез',
    'гликолиз', 'фруктоза', 'галактоза', 'пентозный цикл',
    'glucose', 'glycogen', 'pyruvate', 'lactate', 'gluconeogenesis',
    'glycolysis', 'fructose', 'galactose', 'pentose phosphate pathway',
    
    # Энергетический обмен
    'ацетил-коа', 'ацетил-sкоа', 'атф', 'аденозинтрифосфат',
    'коэнзим а', 'над', 'надф', 'фад', 'фмн',
    'креатинфосфат', 'гтф', 'цтф', 'утф',
    'acetyl-coa', 'acetyl-coenzyme a', 'atp', 'adenosine triphosphate',
    'coenzyme a', 'nad', 'nadp', 'fad', 'fmn',
    'creatine phosphate', 'gtp', 'ctp', 'utp',
    
    # Липидный обмен
    'жиры', 'липиды', 'холестерин', 'триглицериды', 'липопротеины',
    'хиломикроны', 'желчные кислоты', 'фосфолипиды', 'кетоновые тела',
    'жирные кислоты', 'пальмитиновая кислота', 'линолевая кислота',
    'арахидоновая кислота', 'эйкозаноиды',
    'fats', 'lipids', 'cholesterol', 'triglycerides', 'lipoproteins',
    'chylomicrons', 'bile acids', 'phospholipids', 'ketone bodies',
    'fatty acids', 'palmitic acid', 'linoleic acid',
    'arachidonic acid', 'eicosanoids',
    
    # Белковый обмен
    'альбумины', 'глобулины', 'фибриноген', 'протромбин',
    'трансферрин', 'мочевина', 'аммиак', 'аминокислоты',
    'глутамин', 'глутамат', 'аспартат', 'аланин', 'цистеин',
    'метионин', 'аргинин', 'орнитин', 'цитруллин',
    'белок', 'белки', 'протеин',
    'albumins', 'globulins', 'fibrinogen', 'prothrombin',
    'transferrin', 'urea', 'ammonia', 'amino acids',
    'glutamine', 'glutamate', 'aspartate', 'alanine', 'cysteine',
    'methionine', 'arginine', 'ornithine', 'citrulline',
    'protein', 'proteins',
    
    # Аминокислоты (с печёночным контекстом)
    'триптофан', 'валин', 'лизин', 'лейцин', 'изолейцин',
    'треонин', 'фенилаланин', 'тирозин', 'гистидин',
    'серин', 'глицин', 'пролин', 'аспарагин', 'глутамин',
    'tryptophan', 'valine', 'lysine', 'leucine', 'isoleucine',
    'threonine', 'phenylalanine', 'tyrosine', 'histidine',
    'serine', 'glycine', 'proline', 'asparagine',
    
    # Пигментный обмен
    'билирубин', 'гем', 'гемоглобин', 'стеркобилин', 'уробилиноген',
    'bilirubin', 'heme', 'hemoglobin', 'stercobilin', 'urobilinogen',
    
    # Витамины и коферменты
    'витамин а', 'витамин d', 'витамин е', 'витамин к',
    'каротин', 'холин', 'фолиевая кислота',
    'vitamin a', 'vitamin d', 'vitamin e', 'vitamin k',
    'carotene', 'choline', 'folic acid',
    
    # Минералы (только печёночные)
    'железо', 'медь', 'цинк', 'селен', 'марганец',
    'iron', 'copper', 'zinc', 'selenium', 'manganese',
    
    # Ферменты печени
    'аланинаминотрансфераза', 'аспартатаминотрансфераза',
    'гамма-глутамилтранспептидаза', 'лактатдегидрогеназа',
    'щелочная фосфатаза', 'креатинкиназа',
    'alanine aminotransferase', 'aspartate aminotransferase',
    'gamma-glutamyltransferase', 'lactate dehydrogenase',
    'alkaline phosphatase', 'creatine kinase',
    
    # Гормоны и регуляторы
    'инсулин', 'глюкагон', 'кортизол', 'соматотропин',
    'тироксин', 'трийодтиронин',
    'insulin', 'glucagon', 'cortisol', 'somatotropin',
    'thyroxine', 'triiodothyronine',
    
    # Детоксикация
    'глутатион', 'цитохром p450', 'ксенобиотики',
    'glutathione', 'cytochrome p450', 'xenobiotics',
}

# Явные непечёночные сущности (стоп-лист, RU + EN)
NON_HEPATIC_STOP_LIST = {
    # Кормовые параметры
    'корм', 'корма', 'рацион', 'диета', 'премикс', 'силос',
    'сенаж', 'комбикорм', 'сухое вещество', 'сырая клетчатка',
    'сырой протеин', 'обменная энергия', 'потребность',
    'feed', 'diet', 'ration', 'premix', 'silage',
    'haylage', 'compound feed', 'dry matter', 'crude fiber',
    'crude protein', 'metabolizable energy', 'requirement',
    
    # Пищеварительные ферменты
    'пепсин', 'трипсин', 'химотрипсин', 'эластаза',
    'карбоксипептидаза', 'карбоксипептидаза а', 'карбоксипептидаза в',
    'аминопептидаза', 'дипептидаза',
    'сахараза', 'мальтаза', 'лактаза', 'нуклеаза',
    'липаза', 'лецитиназа',
    'pepsin', 'trypsin', 'chymotrypsin', 'elastase',
    'carboxypeptidase', 'carboxypeptidase a', 'carboxypeptidase b',
    'aminopeptidase', 'dipeptidase',
    'sucrase', 'maltase', 'lactase', 'nuclease',
    'lipase', 'lecithinase',
    
    # Патогены
    'fusarium', 'aspergillus', 'биссохламис', 'пециломицес',
    'клостридии', 'плесень', 'микотоксин',
    'clostridium', 'mold', 'mycotoxin',
    
    # Зоотехнические
    'живая масса', 'прирост', 'удой', 'лактация', 'рост',
    'порода', 'кросс', 'птица', 'свинья', 'поросята',
    'body weight', 'weight gain', 'milk yield', 'lactation', 'growth',
    'breed', 'cross', 'poultry', 'pig', 'piglets',
    
    # Бессмысленные
    'объект исследования', 'показатели', 'общий состав',
    'вещества для других органов',
    'research object', 'indicators', 'general composition',
    'substances for other organs',
    
    # Общие классы ферментов (не печёночные)
    'оксидоредуктазы', 'гидролазы', 'трансферазы', 'лиазы',
    'лигазы', 'изомеразы', 'ферменты',
    'oxidoreductases', 'hydrolases', 'transferases', 'lyases',
    'ligases', 'isomerases', 'enzymes',
    
    # Прочее
    'азот', 'функция щитовидной железы', 'структурные аналоги витаминов',
    'пиримидиновые нуклеозиды', '3-фосфоглицератфосфатаза',
    'nitrogen', 'thyroid function', 'structural vitamin analogs',
    'pyrimidine nucleosides', '3-phosphoglycerate phosphatase',
    
    # Кормовые белки
    'идеальный белок', 'белок гороха', 'd-тирозин',
    'гамма-карбоксиглютамат-белок', 'склеропротеины',
    'ideal protein', 'pea protein', 'd-tyrosine',
    'gamma-carboxyglutamate protein', 'scleroproteins',
}

def is_hepatic_entity(name: str) -> bool:
    """Проверяет, относится ли сущность к печёночному контексту"""
    name_lower = name.lower().strip()
    
    # Явный стоп-лист
    if name_lower in NON_HEPATIC_STOP_LIST:
        return False
    
    # Частичное совпадение со стоп-листом
    for stop_entity in NON_HEPATIC_STOP_LIST:
        if stop_entity in name_lower:
            return False
    
    # Проверка по списку печёночных сущностей
    if name_lower in HEPATIC_ENTITIES:
        return True
    
    # Частичное совпадение для составных названий
    for entity in HEPATIC_ENTITIES:
        if entity in name_lower:
            return True
    
    # Проверка на явные маркеры непечёночного
    non_hepatic_markers = [
        'корм', 'диет', 'рацион', 'силос', 'премикс',
        'птиц', 'свин', 'поросят', 'удой', 'прирост',
        'сухое вещество', 'клетчатка', 'обменная энергия',
        'feed', 'diet', 'ration', 'silage', 'premix',
        'poultry', 'pig', 'piglet', 'milk yield', 'weight gain',
        'dry matter', 'fiber', 'metabolizable energy'
    ]
    if any(marker in name_lower for marker in non_hepatic_markers):
        return False
    
    # По умолчанию - отклоняем (консервативный режим)
    return False

def filter_hepatic_hubs(input_file: str, output_file: str):
    """Фильтрует хабы, оставляя только печёночные"""
    hepatic_hubs = []
    rejected_hubs = []
    
    with open(input_file, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            
            hub = json.loads(line)
            entity_name = hub.get('entity_subject', '')
            
            if is_hepatic_entity(entity_name):
                hub['target_organ'] = 'печень'
                hepatic_hubs.append(hub)
            else:
                rejected_hubs.append({
                    'entity': entity_name,
                    'reason': 'NON_HEPATIC_ENTITY'
                })
    
    with open(output_file, 'w', encoding='utf-8') as f:
        for hub in hepatic_hubs:
            f.write(json.dumps(hub, ensure_ascii=False) + '\n')
    
    report_file = output_file.replace('.jsonl', '_rejected.jsonl')
    with open(report_file, 'w', encoding='utf-8') as f:
        for rej in rejected_hubs:
            f.write(json.dumps(rej, ensure_ascii=False) + '\n')
    
    print(f'[HEPATIC FILTER] Принято: {len(hepatic_hubs)} хабов')
    print(f'[HEPATIC FILTER] Отклонено: {len(rejected_hubs)} хабов')
    print(f'[HEPATIC FILTER] Отчёт: {report_file}')
    
    return hepatic_hubs, rejected_hubs

if __name__ == '__main__':
    input_file = 'D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/пакеты_сущностей_печень.jsonl'
    output_file = 'D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/пакеты_сущностей_печень_hepatic.jsonl'
    
    filter_hepatic_hubs(input_file, output_file)