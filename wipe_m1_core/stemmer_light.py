# stemmer_light.py (v1.2_FINAL)
"""
Лёгкий детерминированный стеммер для русского и английского языков.
Без внешних NLP-библиотек. Только регулярные выражения.
Работает за O(1) на слово.

Используется: filter_manager.py, M0, M2, M3
"""

import re


# ========== РУССКИЙ СТЕММЕР ==========

RU_ENDINGS = [
    "иями", "ями", "ами", "ией", "иям", "иям", "иях", "ях",
    "ами", "ями", "ого", "ему", "ыми", "ими", "его", "ому",
    "ах", "ях", "ов", "ев", "ам", "ям", "ой", "ей", "ый", "ий",
    "ая", "яя", "ое", "ее", "ые", "ие", "ую", "юю", "ым", "им",
    "ом", "ем", "ом", "ем", "а", "я", "о", "е", "ы", "и", "у", "ю",
    "ь", "й"
]

RU_SUFFIXES = [
    "ирова", "ова", "ева", "ыва", "ива", "ну", "ств", "ость",
    "тель", "ение", "ание", "ирова", "изова"
]

RU_STOP_WORDS = {
    "и", "в", "во", "не", "что", "он", "на", "я", "с", "со",
    "как", "а", "то", "все", "она", "так", "его", "но", "да",
    "ты", "к", "у", "же", "вы", "за", "бы", "по", "только",
    "ее", "мне", "было", "вот", "от", "меня", "еще", "нет",
    "о", "из", "ему", "теперь", "когда", "даже", "ну", "вдруг",
    "ли", "если", "уже", "или", "ни", "быть", "был", "него",
    "до", "вас", "нибудь", "опять", "уж", "вам", "ведь", "там",
    "потом", "себя", "ничего", "ей", "может", "они", "тут",
    "где", "есть", "надо", "ней", "для", "мы", "тебя", "их",
    "чем", "была", "сам", "чтоб", "без", "будто", "чего", "раз",
    "тоже", "себе", "под", "будет", "ж", "тогда", "кто", "этот",
    "того", "потому", "этого", "какой", "совсем", "ним", "здесь",
    "этом", "один", "почти", "мой", "тем", "чтобы", "нее", "сейчас",
    "были", "куда", "зачем", "всех", "никогда", "можно", "при",
    "наконец", "два", "об", "другой", "хоть", "после", "над", "больше",
    "тот", "через", "эти", "нас", "про", "всего", "них", "какая",
    "много", "разве", "три", "эту", "моя", "впрочем", "хорошо",
    "свою", "этой", "перед", "иногда", "лучше", "чуть", "том",
    "нельзя", "такой", "им", "более", "всегда", "конечно", "всю",
    "между"
}


def stem_ru(word: str) -> str:
    """Лёгкий стеммер для русского слова."""
    word = word.lower().strip()
    if not word or word in RU_STOP_WORDS:
        return word
    
    original = word
    
    for ending in RU_ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[:-len(ending)]
            break
    
    for suffix in RU_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[:-len(suffix)]
            break
    
    return word if len(word) >= 3 else original


# ========== АНГЛИЙСКИЙ СТЕММЕР ==========

EN_ENDINGS = [
    # Сложные суффиксы
    "ization", "ational", "fulness", "ousness", "iveness", "tional",
    "ingly", "edly",
    # Биохимические суффиксы (порядок критичен!)
    "izes",     # synthesizes → synthes
    "ition",    # inhibition → inhib
    "ases",     # kinases → kin, transferases → transfer
    "ates",     # activates → activ
    "ose",      # glucose → gluc
    # Общие суффиксы
    "ing", "ed", "es", "s", "tion", "ment", "ness",
    "ity", "ous", "ive", "ful", "less", "able", "ible", "al", "er",
    "or", "ic", "ly",
    "a"         # aorta → aort
]

EN_STOP_WORDS = {
    "the", "a", "an", "and", "or", "but", "if", "because", "as",
    "until", "while", "of", "at", "by", "for", "with", "about",
    "against", "between", "into", "through", "during", "before",
    "after", "above", "below", "to", "from", "up", "down", "in",
    "out", "on", "off", "over", "under", "again", "further",
    "then", "once", "here", "there", "when", "where", "why",
    "how", "all", "any", "both", "each", "few", "more", "most",
    "other", "some", "such", "no", "nor", "not", "only", "own",
    "same", "so", "than", "too", "very", "can", "will", "just",
    "should", "now", "is", "are", "was", "were", "be", "been",
    "being", "have", "has", "had", "having", "do", "does", "did",
    "doing", "would", "could", "should", "may", "might", "must",
    "shall", "this", "that", "these", "those", "i", "you", "he",
    "she", "it", "we", "they", "me", "him", "her", "us", "them",
    "my", "your", "his", "its", "our", "their", "mine", "yours",
    "hers", "ours", "theirs"
}


def stem_en(word: str) -> str:
    """Лёгкий стеммер для английского слова."""
    word = word.lower().strip()
    if not word or word in EN_STOP_WORDS:
        return word
    
    original = word
    
    for ending in EN_ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[:-len(ending)]
            break
    
    return word if len(word) >= 3 else original


# ========== УНИВЕРСАЛЬНЫЙ СТЕММЕР ==========

def is_russian(text: str) -> bool:
    """Определяет, является ли текст русским."""
    cyrillic = len(re.findall(r'[а-яё]', text.lower()))
    latin = len(re.findall(r'[a-z]', text.lower()))
    return cyrillic > latin


def stem(text: str) -> str:
    """Универсальный стеммер."""
    if not text or not text.strip():
        return ""
    
    text = text.strip()
    
    if is_russian(text):
        return stem_ru(text)
    else:
        return stem_en(text)


def stem_phrase(phrase: str) -> str:
    """Стеммит фразу."""
    words = phrase.split()
    stemmed = [stem(w) for w in words if stem(w)]
    return " ".join(stemmed)


def stem_phrase_set(phrase: str) -> set:
    """Стеммит фразу и возвращает множество стемов."""
    words = phrase.split()
    return {stem(w) for w in words if stem(w)}


# ========== ТЕСТЫ ==========

if __name__ == "__main__":
    test_ru = [
        ("мочевина", "мочевин"),
        ("карбамид", "карбамид"),
        ("аминотрансфераза", "аминотрансфераз"),
        ("глюкоза", "глюкоз"),
        ("печеночная", "печеночн"),
        ("билирубин", "билирубин"),
        ("ферментами", "фермент"),
        ("окислительное", "окислительн"),
    ]
    
    print("=== РУССКИЙ СТЕММЕР ===")
    ru_ok = 0
    for word, expected in test_ru:
        result = stem_ru(word)
        status = "✅" if result == expected else "❌"
        if result == expected:
            ru_ok += 1
        print(f"  {status} {word} → {result} (ожидалось: {expected})")
    print(f"  ИТОГО: {ru_ok}/{len(test_ru)}")
    
    test_en = [
        ("glucose", "gluc"),
        ("synthesizes", "synthes"),
        ("hepatic", "hepat"),
        ("bilirubin", "bilirubin"),
        ("producing", "produc"),
        ("inhibition", "inhib"),
        ("transferases", "transfer"),
        ("activates", "activ"),
    ]
    
    print("\n=== АНГЛИЙСКИЙ СТЕММЕР ===")
    en_ok = 0
    for word, expected in test_en:
        result = stem_en(word)
        status = "✅" if result == expected else "❌"
        if result == expected:
            en_ok += 1
        print(f"  {status} {word} → {result} (ожидалось: {expected})")
    print(f"  ИТОГО: {en_ok}/{len(test_en)}")
    
    print("\n=== УНИВЕРСАЛЬНЫЙ ===")
    print(f"  stem('мочевина') = {stem('мочевина')}")
    print(f"  stem('glucose') = {stem('glucose')}")
    print(f"  stem_phrase('печеночная недостаточность') = {stem_phrase('печеночная недостаточность')}")
    print(f"  stem_phrase_set('hepatic glucose synthesis') = {stem_phrase_set('hepatic glucose synthesis')}")