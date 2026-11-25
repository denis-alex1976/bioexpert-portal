# Маппинги групп: две роли, два файла

Дата: 2026-11-06 (Спринт 0, шаг 2.5)

## 1. mapping_groups.json (data/references/) — М1

- Точный маппинг "код группы М1 → KB-код".
- 22 пары, exact-match.
- Используется: src/engine.py (map_group).
- Сохраняет детализацию: CALVES_3_6M, FRESH_1_14D, LACT_HIGH_YIELD, LACT_GENERAL, DRY_2 и т.д.

## 2. group_map.py (корень) — М0/KB

- Substring-маппинг "сырое название группы из Excel → KB-код".
- 85 пар, substring-match (порядок важен: "нт" не должно перехватить "нетель").
- Используется: tools/kb/build_deviations.py, tools/kb/build_group.py, tests/test_engine_v3.py.
- Огрубляет до 10 canonical-кодов: FRESH, DRY, LACT, HEIFERS, CALVES, COWS_ALL,
  COWS_ALL_GENERAL, HIGH_YIELD, PREGNANT, SHEEP_ALL.
- Fallback — COWS_ALL_GENERAL (D-010: не угадывать, оставить fallback).

## 3. Пересечений ключей нет

Ключи в mapping_groups.json ("Коровы перед запуском", "коровы_лактирующие", ...)
и ключи в group_map.py ("с/с", "сухостой", "нетель", ...) — РАЗНЫЕ.
Это НЕ дубли, а два слоя: М1 (exact, для engine) и KB (substring, для сборки).

## 4. Правило

- engine.py всегда использует mapping_groups.json (exact).
- build_*.py всегда используют group_map.py (substring).
- НЕ смешивать: если добавить ключ в mapping_groups.json, он НЕ появится в group_map.py автоматически.

## 5. D-017 (не подгонять)

Если в сыром Excel встречается группа, которой нет ни в одном файле — она
попадает в no_ref/COWS_ALL_GENERAL (не угадывать). Это видно в
kb_manifest.anomalies: "COWS_ALL_GENERAL 1857 → 192 fallback (D-010)".