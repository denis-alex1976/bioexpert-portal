import json
from pathlib import Path

liver_dir = Path('D:/АЛЬГИМЕД/RAG/DIGITAL COW/LIVER')
output = liver_dir / 'одиночные_факты_м1.jsonl'

files = [
    liver_dir / 'calibration_etalon.jsonl',
    liver_dir / 'calibration_etalon_2.jsonl'
]

count = 0
with open(output, 'w', encoding='utf-8') as out_f:
    for f_path in files:
        if not f_path.exists():
            print(f'Пропущен: {f_path.name}')
            continue
        with open(f_path, 'r', encoding='utf-8') as in_f:
            for line in in_f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    out_f.write(json.dumps(obj, ensure_ascii=False) + '\n')
                    count += 1
                except json.JSONDecodeError as e:
                    print(f'Ошибка в {f_path.name}: {e}')
                    print(f'  Строка: {line[:100]}')

print(f'Записано: {count} строк')