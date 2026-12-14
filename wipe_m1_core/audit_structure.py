import json
from collections import Counter

def audit_structure():
    print("=" * 60)
    print("СТРУКТУРНЫЙ АУДИТ МИКРОФАЙЛОВ")
    print("=" * 60)
    
    # Открываем файл с микрофайлами
    with open('D:/АЛЬГИМЕД/RAG/DIGITAL COW/ПЕЧЕНЬ/микрофайлы.jsonl', 'r', encoding='utf-8') as f:
        mfs = [json.loads(line) for line in f]
    
    required_fields = ['id', 'name', 'level', 'structure', 'function', 
                       'regulation', 'development', 'connections', 'tags', 
                       'source', 'gap_reference']
    
    issues = []
    for mf in mfs:
        missing = [f for f in required_fields if f not in mf]
        if missing:
            issues.append({"id": mf.get('id'), "missing": missing})
    
    print(f"[OK] Всего MF: {len(mfs)}")
    print(f"[ERR] С проблемами: {len(issues)}")
    
    # Проверка заполненности ключевых полей
    empty_structure = [mf['id'] for mf in mfs if not mf.get('structure')]
    empty_function = [mf['id'] for mf in mfs if not mf.get('function')]
    empty_regulation = [mf['id'] for mf in mfs if not mf.get('regulation')]
    
    print(f"\n structure пусто: {len(empty_structure)}")
    print(f" function пусто: {len(empty_function)}")
    print(f" regulation пусто: {len(empty_regulation)}")
    
    # Проверка уровней
    levels = Counter(mf.get('level') for mf in mfs)
    print("\n[STATS] Распределение по уровням:")
    for level, count in sorted(levels.items()):
        print(f"   {level}: {count}")
    
    # Проверка GAP
    gaps = Counter(mf.get('gap_reference') for mf in mfs)
    print("\n[STATS] Привязка к GAP:")
    for gap, count in sorted(gaps.items()):
        print(f"   {gap}: {count}")
    
    if issues:
        print("\n[WARN] Проблемные MF (первые 10):")
        for issue in issues[:10]:
            print(f"   {issue}")
    
    return issues, mfs

if __name__ == "__main__":
    audit_structure()