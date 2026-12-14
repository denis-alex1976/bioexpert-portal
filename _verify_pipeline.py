import py_compile

for f in [
    "kb_engine/table_parser.py",
    "kb_engine/text_sanitizer.py",
    "kb_engine/multiformat_loader.py",
    "kb_engine/nlp_normalizer.py",
    "kb_engine/quality_gate.py",
    "pilot_kb_lab.py",
    "auth_rbac.py",
    "biochem_module.py",
    "ration_builder_module.py",
]:
    py_compile.compile(f, doraise=True)
print("1. SYNTAX_ALL_9_MODULES: OK")

from kb_engine.text_sanitizer import classify_page_garbage, sanitize_extracted_text
from kb_engine.nlp_normalizer import route_card_filename
from kb_engine.quality_gate import evaluate_card_quality

assert sanitize_extracted_text("Пeчeнь кoрoвы\nperipartu-\nrient") == "Печень коровы\nperiparturient"
assert classify_page_garbage("ISBN 978-5-0000-0000-0 УДК 619 ББК 48.7 Все права защищены издательством")[0] is True
assert route_card_filename({"species": "Телята (0-60 дней)", "domains": ["Биохимия крови"]}) == "kb_physiology_biochem.jsonl"
assert evaluate_card_quality({"fact_summary": "Лечение тяжёлой болезни у коров обычно неэффективно."})[0] is False
ok_good, _, sc = evaluate_card_quality(
    {"fact_summary": "У новотельных коров концентрация BHB в крови выше 1.2 ммоль/л указывает на субклинический кетоз.",
     "metrics_extracted": ["1.2 ммоль/л"],
     "exact_quote": "концентрация BHB в крови выше 1.2 ммоль/л"},
    "В исследовании показано, что концентрация BHB в крови выше 1.2 ммоль/л служит порогом."
)
assert ok_good is True and sc >= 80
print(f"2. LOGIC_SANITY_TESTS: OK (quality_score={sc})")
