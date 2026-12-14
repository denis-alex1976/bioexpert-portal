# find_marker_chunks.py
import sys, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from run_json_through_modules import extract_chunks
from input_validator import InputJsonValidator

validator = InputJsonValidator(str(Path(__file__).parent / 'gaps_config.json'))
data = json.load(open(r'D:\АЛЬГИМЕД\RAG\PARSER.WIPE\output\!-Биохимия, Дмитриев А.Д., Амбросьева Е.Д._output.json', encoding='utf-8'))
chunks = extract_chunks(data)
markers = validator.all_markers

count = 0
for i, chunk in enumerate(chunks):
    text = chunk['text'].lower()
    hits = [m for m in markers if m in text]
    if hits and count < 10:
        print(f'chunk_{i}: {list(hits)[:5]}')
        print(f'  text: {chunk["text"][:120]}')
        print()
        count += 1