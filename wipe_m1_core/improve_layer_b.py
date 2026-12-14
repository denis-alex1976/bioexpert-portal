# improve_layer_b.py
import json
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / '.env')

from openai import OpenAI

VALID_PREDICATES = {"causes", "inhibits", "activates", "synthesizes", "part_of", "marker_of", "substrate_for", "produces"}

def main():
    BASE_DIR = Path(__file__).parent
    edges_path = BASE_DIR / "../../LIVER/рёбра_графа_печени.jsonl"
    
    if not edges_path.exists():
        print("Файл рёбер не найден")
        return
    
    client = OpenAI(api_key=os.getenv("DEEPSEEK_API_KEY"), base_url="https://api.deepseek.com")
    
    # Читаем все рёбра Слоя B
    edges = []
    with open(edges_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                edges.append(json.loads(line))
    
    layer_b_edges = [e for e in edges if e["origin"] == "M3_DETERMINISTIC_PART_OF"]
    
    print(f"Слой B: {len(layer_b_edges)} рёбер для улучшения")
    
    improved = []
    for edge in layer_b_edges:
        prompt = f"""
Определи тип связи между:
Source: {edge['source']}
Target: {edge['target']}

Допустимые типы: causes, inhibits, activates, synthesizes, part_of, marker_of, substrate_for, produces

Если это классификация (source является классом для target) → part_of
Если source превращается в target → produces / substrate_for
Если source влияет на target → causes / inhibits / activates

Верни ТОЛЬКО JSON: {{"type": "тип"}}
"""
        try:
            resp = client.chat.completions.create(
                model="deepseek-chat",
                messages=[
                    {"role": "system", "content": "Ты — биохимик. Определяешь тип связи."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.0,
                max_tokens=50,
                response_format={"type": "json_object"}
            )
            result = json.loads(resp.choices[0].message.content)
            new_type = result.get("type", "part_of")
            if new_type not in VALID_PREDICATES:
                new_type = "part_of"
            
            edge["relationship_type"] = new_type
            edge["origin"] = "M3_LAYER_B_IMPROVED"
            improved.append(edge)
        except Exception:
            improved.append(edge)
    
    # Сохраняем
    with open(edges_path, "w", encoding="utf-8") as f:
        for e in edges:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    
    print(f"Улучшено: {len(improved)} рёбер")

if __name__ == "__main__":
    main()