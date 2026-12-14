# update_markers.py
import json
from pathlib import Path

BASE_DIR = Path(__file__).parent
config_path = BASE_DIR / "gaps_config.json"

config = json.load(open(config_path, encoding='utf-8'))

for gap in config['gaps']:
    if gap['gap_id'] == 'GAP-16':
        gap['markers']['ru'].extend(['щелочная фосфатаза', 'холестаз', 'ферментативный маркер'])
    if gap['gap_id'] == 'GAP-20':
        gap['markers']['ru'].extend(['руминококки', 'целлюлозолитические', 'микробиом рубца', 'расщепление клетчатки'])

json.dump(config, open(config_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('Маркеры GAP-16 и GAP-20 обновлены')