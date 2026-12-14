import json

path = 'D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER/отчёт_покрытия_gaps.json'

with open(path, 'r', encoding='utf-8') as f:
    data = json.load(f)

print(f'ТИП: {type(data).__name__}')
print()

if isinstance(data, dict):
    print(f'КЛЮЧИ: {list(data.keys())}')
    print()
    # Показываем первые 500 символов
    print(json.dumps(data, ensure_ascii=False, indent=2)[:2000])
elif isinstance(data, list):
    print(f'ЗАПИСЕЙ: {len(data)}')
    print()
    print(json.dumps(data[:3], ensure_ascii=False, indent=2)[:2000])