import json
import re
from pathlib import Path


def repair_all_jsonl(folder: str = ".") -> None:
    decoder = json.JSONDecoder()
    folder_path = Path(folder)
    files = sorted(folder_path.glob("*.jsonl"))

    for filepath in files:
        raw_text = filepath.read_text(encoding="utf-8")
        # 1. Убираем случайный текст интерфейса при копировании
        raw_text = raw_text.replace("Используйте код с осторожностью.", " ")
        # 2. Склеиваем случайные переносы строк
        cleaned_stream = " ".join(line.strip() for line in raw_text.splitlines() if line.strip())
        # 3. Склеиваем разорванные переносом строки числа
        cleaned_stream = re.sub(r"(?<=\d)\s+(?=\d)", "", cleaned_stream)
        # 4. Исправляем 3 закрывающие скобки перед pooled_n24 в s001 на 2 скобки
        cleaned_stream = cleaned_stream.replace('}}},"pooled_n24"', '}},"pooled_n24"')
        # 5. Заменяем пустые значения после двоеточия на null
        cleaned_stream = re.sub(r":\s*(?=[,\}])", ":null", cleaned_stream)
        # 6. Восстанавливаем запятые между значениями, если при переносе строки запятая пропала
        cleaned_stream = re.sub(r'(\d|"|true|false|null|\]|\})\s+(?="|-?\d|\[|\{)', r"\1,", cleaned_stream)
        cleaned_stream = re.sub(r'\},\s*\{"type"\s*:', r'} {"type":', cleaned_stream)

        records = []
        idx = 0
        length = len(cleaned_stream)
        error_happened = False

        while idx < length:
            while idx < length and cleaned_stream[idx].isspace():
                idx += 1
            if idx >= length:
                break
            try:
                obj, next_idx = decoder.raw_decode(cleaned_stream, idx)
                records.append(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
                idx = next_idx
            except json.JSONDecodeError as e:
                print(f"[ОШИБКА] {filepath.name} в позиции {e.pos}: {e.msg}")
                print(f"  Точное место сбоя: >>> {cleaned_stream[max(0, e.pos - 50): e.pos + 50]} <<<")
                error_happened = True
                break

        if not error_happened:
            filepath.write_text("\n".join(records) + "\n", encoding="utf-8")
            print(f"[OK] {filepath.name}: успешно восстановлено {len(records)} записей.")


if __name__ == "__main__":
    repair_all_jsonl(".")