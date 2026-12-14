import json 
 
hubs = [] 
with open('D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/пакеты_сущностей_печень.jsonl', 'r', encoding='utf-8') as f: 
    for line in f: 
        line = line.strip() 
        if line: 
            hubs.append(json.loads(line)) 
 
print(f'ВСЕГО ХАБОВ: {len(hubs)}') 
print() 
print('ПЕРВЫЕ 30 ХАБОВ:') 
for i, h in enumerate(hubs[:30], 1): 
    name = h.get('name', '?') 
    level = h.get('level', '?') 
    organ = h.get('organ', h.get('target_organ', '?')) 
    citations = len(h.get('quotes', h.get('evidence', []))) 
