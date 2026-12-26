from datetime import datetime
import re
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
import pandas as pd
import streamlit as st
from audit_logger import log_activity, save_client_report
from auth_rbac import has_access
from biochem_kb_updater import find_similar_kb_cases, render_kb_lb_updater_ui
from doc_workflow_engine import build_docx_bytes, build_pdf_bytes, render_printable_html

_LOCAL_CORE = Path("bio-expert_core")
_DESKTOP_CORE = Path(__file__).resolve().parent / "bio-expert_core"
BIO_CORE_DIR = _LOCAL_CORE if _LOCAL_CORE.exists() else _DESKTOP_CORE

# Полные названия всех биохимических показателей (код ядра -> полное наименование с единицами)
ANALYTE_FULL_NAMES: Dict[str, str] = {
    "GLU": "Глюкоза в сыворотке крови (ммоль/л)",
    "BHB": "Бета-гидроксимасляная кислота — БГМК / кетоновые тела (ммоль/л)",
    "NEFA": "Неэстерифицированные жирные кислоты — НЭЖК (ммоль/л)",
    "TP": "Общий белок сыворотки крови (г/л)",
    "ALB": "Альбумины сыворотки крови (г/л)",
    "GLOB": "Глобулины сыворотки крови (г/л)",
    "UREA": "Мочевина крови (ммоль/л)",
    "CREA": "Креатинин крови (мкмоль/л)",
    "AST": "Аспартатаминотрансфераза — АСТ (Ед/л)",
    "ALT": "Аланинаминотрансфераза — АЛТ (Ед/л)",
    "GGT": "Гамма-глутамилтрансфераза — ГГТ (Ед/л)",
    "ALP": "Щелочная фосфатаза — ЩФ (Ед/л)",
    "BIL_T": "Билирубин общий (мкмоль/л)",
    "CHOL": "Холестерин общий (ммоль/л)",
    "TRIG": "Триглицериды (ммоль/л)",
    "CA": "Кальций общий (ммоль/л)",
    "P": "Фосфор неорганический (ммоль/л)",
    "MG": "Магний сывороточный (ммоль/л)",
    "ALK_RES": "Резервная щёлочность / щелочной резерв (об.% CO₂ или ммоль/л)",
    "NA": "Натрий сывороточный (ммоль/л)",
    "K": "Калий сывороточный (ммоль/л)",
    "CL": "Хлориды сывороточные (ммоль/л)",
    "FE": "Железо сывороточное (мкмоль/л)",
    "ZN": "Цинк в сыворотке крови (мкмоль/л)",
    "CU": "Медь в сыворотке крови (мкмоль/л)",
    "SE": "Селен в сыворотке крови (мкг/л)",
    "MN": "Марганец в сыворотке крови (мкмоль/л)",
    "CAROTENE": "Каротин / провитамин A (мг% или мкмоль/л)",
    "VIT_E": "Витамин E / альфа-токоферол (мкг/мл)",
    "VIT_D": "Витамин D₃ / 25-OH-D (нг/мл)",
}

# Полный каталог проблем по 7 технологическим группам цикла КРС
TECH_GROUP_SCENARIOS: Dict[str, Dict[str, Any]] = {
    "1. Телята молочного периода (0–3 мес.)": {
        "core_group": "Телята",
        "problems": {
            "Массовая диарея, обезвоживание и токсикоз в первые 3 недели жизни": {
                "analytes": ["TP", "ALB", "UREA", "CREA", "GLU", "NA", "K", "CL", "ALK_RES"],
                "why": "Оценка гнилостного распада непереваренного белка ЗЦМ (мочевина), сгущения крови (креатинин, Na/Cl) и метаболического (D-лактатного) ацидоза.",
                "non_feed": "При нормальном общем белке, мочевине и электролитах кормовой фактор исключается — требуется ПЦР/ИФА кала на рота-, коронавирус, криптоспоридии и E. coli K99.",
            },
            "Вспышки респираторных инфекций (БРК) и слабый иммунитет («иммунная яма» 14–35 дн.)": {
                "analytes": ["TP", "ALB", "GLOB", "GLU", "SE", "ZN", "VIT_E"],
                "why": "Проверка уровня пассивного колострального иммунитета (глобулины, общий белок > 58 г/л) и дефицита аминокислот / антиоксидантов.",
                "non_feed": "При нормальном белковом и микроэлементном статусе причина БРК связана с микроклиматом (аммиак, сквозняки) и циркуляцией Mannheimia, Pasteurella, Mycoplasma, BRSV.",
            },
            "Низкие среднесуточные привесы и задержка роста при нормальном аппетите": {
                "analytes": ["GLU", "TP", "ALB", "UREA", "FE", "CU", "ZN"],
                "why": "Выявление скрытого дефицита обменной энергии, низкого усвоения протеина ЗЦМ и алиментарной железодефицитной анемии.",
                "non_feed": "При норме аналитов проверьте хронические субклинические пневмонии (УЗИ лёгких) и кокцидиоз (эймериоз).",
            },
            "Внезапная гибель, судороги или мышечная слабость (беломышечная болезнь)": {
                "analytes": ["SE", "VIT_E", "AST", "MG", "CA", "GLU"],
                "why": "Диагностика алиментарной мышечной дистрофии (резкий рост АСТ при дефиците Se и витамина E) и гипомагниемической тетании.",
                "non_feed": "При нормальном уровне Se, витамина E и АСТ исключите клостридиозную энтеротоксемию (Clostridium perfringens) и менингоэнцефалит.",
            },
            "Тимпания сычуга / рубца и «послеотъёмная яма» (резкий спад после снятия с молока)": {
                "analytes": ["GLU", "BHB", "TP", "UREA", "ALK_RES"],
                "why": "Оценка зрелости кетогенеза стенки рубца (уровень BHB после отъёма) и энергетического провала при переходе на твёрдые корма.",
                "non_feed": "Если биохимия в норме, причина связана с нарушением режима выпойки (холодная смесь, перекорм за 1 дачу) или отсутствием воды к стартеру.",
            },
        },
    },
    "2. Ремонтные тёлки (3–12 мес.) и тёлки случного возраста (12–16 мес.)": {
        "core_group": "Нетели",
        "problems": {
            "Задержка полового созревания, отсутствие охоты (анэструс) и низкая оплодотворяемость": {
                "analytes": ["GLU", "CHOL", "TP", "UREA", "CA", "P", "CAROTENE", "ZN", "CU", "SE"],
                "why": "Оценка энергообеспеченности фолликулогенеза (глюкоза, холестерин как предшественник прогестерона), баланса Ca:P и дефицита каротина/цинка/селена.",
                "non_feed": "При нормальном метаболическом профиле проведите УЗИ яичников (гипоплазия, персистентное жёлтое тело) и скрининг на вирусную диарею (BVDV).",
            },
            "Искривление конечностей, утолщение суставов и хромота (рахит / остеодистрофия)": {
                "analytes": ["CA", "P", "MG", "ALP", "VIT_D", "CU", "ZN"],
                "why": "Прямая оценка фосфорно-кальциевого дисбаланса, активности щелочной фосфатазы и обеспеченности витамином D₃.",
                "non_feed": "При норме Ca, P и ЩФ исключите инфекционный полиартрит (Mycoplasma bovis) и травматизм полов.",
            },
            "Низкие привесы на объёмистых кормах (недобор случной массы к 14–15 мес.)": {
                "analytes": ["UREA", "TP", "ALB", "GLU", "FE", "CU"],
                "why": "Контроль синтеза микробного белка в рубце (мочевина и альбумины) при скармливании сенажа/силоса низкого качества.",
                "non_feed": "При нормальных показателях белкового обмена проверьте гельминтозы (диктиокаулёз, стронгилятозы ЖКТ) и фасциолёз.",
            },
        },
    },
    "3. Нетели (стельные тёлки на всех сроках стельности)": {
        "core_group": "Нетели",
        "problems": {
            "Волна абортов, мертворождения или рождение слабых нежизнеспособных телят": {
                "analytes": ["GLU", "BHB", "UREA", "AST", "GGT", "BIL_T", "CA", "P", "SE", "CAROTENE", "VIT_E"],
                "why": "Исключение глубокой гипогликемии плода, аммиачного/нитратного токсикоза (мочевина), микотоксикоза печени (АСТ, ГГТ, билирубин) и дефицита Se/каротина.",
                "non_feed": "При норме всех биохимических и микроэлементных показателей алиментарная причина абортов исключена — в приоритетном порядке проведите ПЦР/ИФА на ИРТ (BHV-1), ВД-БС (BVDV), лептоспироз, хламидиоз, неоспороз и бруцеллёз.",
            },
            "Выраженный предродовой отёк вымени и брюшной стенки": {
                "analytes": ["TP", "ALB", "NA", "K", "CA", "MG", "VIT_E", "SE"],
                "why": "Проверка гипоальбуминемии (снижение онкотического давления плазмы) и избытка солей Na⁺ и K⁺ в рационе нетелей.",
                "non_feed": "При норме альбуминов и электролитов отёк связан с избытком концентратов в последние 3 недели до отёла и отсутствием моциона.",
            },
            "Тяжёлые отёлы и слабая родовая деятельность у первотёлок": {
                "analytes": ["CA", "MG", "P", "GLU", "SE", "VIT_E"],
                "why": "Выявление субклинической гипокальциемии, гипомагниемии и дефицита энергии на пике роста плода.",
                "non_feed": "При нормальном минерально-энергетическом профиле причина связана с выбором быка-производителя (крупноплодность) или осеменением недоразвитых тёлок.",
            },
        },
    },
}
TECH_GROUP_SCENARIOS.update({
    "4. Сухостой 1 — ранний сухостой (60–22 дня до отёла)": {
        "core_group": "Сухостой 1",
        "problems": {
            "Волна абортов в середине/конце сухостоя и рождение мёртвых плодов": {
                "analytes": ["GLU", "BHB", "UREA", "AST", "GGT", "BIL_T", "CA", "P", "SE", "CAROTENE", "VIT_E"],
                "why": "Оценка энергообеспечения плода (глюкоза), аммиачной нагрузки (мочевина), поражения печени микотоксинами (АСТ, ГГТ, билирубин) и дефицита селена/каротина.",
                "non_feed": "Если биохимический и печёночный профиль в норме — кормовая причина абортов исключена; необходим скрининг ПЦР/ИФА на ИРТ, ВД-БС, лептоспироз, хламидиоз и неоспороз.",
            },
            "Ожирение сухостойных коров (упитанность BCS > 3.75) и риск жирной печени": {
                "analytes": ["NEFA", "BHB", "AST", "GGT", "CHOL", "TRIG", "GLU"],
                "why": "Выявление ранней мобилизации жира из депо и жировой инфильтрации гепатоцитов ещё до перевода в транзитную группу.",
                "non_feed": "При норме печёночных ферментов и НЭЖК скорректируйте структуру рациона (замена кукурузного силоса на сено/солому) для снижения ОЭ.",
            },
            "Хроническая деминерализация костяка и плохое восстановление после прошлой лактации": {
                "analytes": ["CA", "P", "MG", "ALP", "VIT_D"],
                "why": "Оценка восполнения костных депо кальция и фосфора в фазу покоя молочной железы.",
                "non_feed": "При нормальном балансе Ca:P и активности ЩФ проверьте хромоту и состояние копытного рога.",
            },
        },
    },
    "5. Сухостой 2 — транзитный период (21–0 дней до отёла)": {
        "core_group": "Сухостой 2",
        "problems": {
            "Дородовое залеживание, родильный парез и субклиническая гипокальциемия": {
                "analytes": ["CA", "MG", "P", "ALK_RES", "K", "NA", "CL"],
                "why": "Контроль уровня кальция и магния в крови и эффективности закисления рациона анионными солями (DCAD).",
                "non_feed": "При норме Ca и Mg исключите травмы таза/конечностей, миокардиодистрофию и сепсис.",
            },
            "Массовое задержание последа (> 8–10% отёлов) и послеродовой метрит": {
                "analytes": ["CA", "MG", "SE", "VIT_E", "CAROTENE", "ZN", "NEFA", "BHB"],
                "why": "Дефицит Ca/Mg парализует сокращения матки, а нехватка Se, витамина E и энергии блокирует отторжение котиледонов.",
                "non_feed": "При нормальном минерально-антиоксидантном профиле причина кроется в антисанитарии родильных боксов и грубом родовспоможении.",
            },
            "Поздние аборты (8–9 мес. стельности) и рождение слабых телят": {
                "analytes": ["GLU", "BHB", "NEFA", "UREA", "AST", "GGT", "SE", "CAROTENE"],
                "why": "Проверка глубокого энергетического дефицита, токсикоза печени и селеновой недостаточности в фазу максимального роста плода.",
                "non_feed": "При норме биохимии крови исключите инфекционные аборты (ИРТ, ВД-БС, лептоспироз, листериоз, микотические аборты).",
            },
        },
    },
    "6. Новотельные коровы / раздой (0–60 дней после отёла)": {
        "core_group": "Новотельные (раздой)",
        "problems": {
            "Клинический и субклинический кетоз, резкое падение аппетита и удоя": {
                "analytes": ["BHB", "NEFA", "GLU", "AST", "GGT", "BIL_T", "CHOL"],
                "why": "Прямая количественная оценка глубины отрицательного энергетического баланса и жировой дистрофии печени.",
                "non_feed": "При нормальных значениях BHB (< 1.0 ммоль/л) и НЭЖК исключите смещение сычуга, травматический ретикулоперитонит и острый эндометрит.",
            },
            "Смещение сычуга, атония преджелудков и зловонный разжиженный кал": {
                "analytes": ["CA", "K", "CL", "ALK_RES", "BHB", "GLU", "TP"],
                "why": "Выявление гипокальциемии и гипокалиемии (снижают моторику сычуга) и метаболического алкалоза/ацидоза.",
                "non_feed": "При нормальном электролитном профиле проверьте измельчение кормосмеси (сортировку концентратов на кормовом столе).",
            },
            "Острый послеродовой эндометрит, субинволюция матки и длительный сервис-период": {
                "analytes": ["CA", "NEFA", "BHB", "ALB", "UREA", "SE", "ZN", "CAROTENE"],
                "why": "Оценка метаболической иммуносупрессии, белкового истощения и дефицита микроэлементов репродукции.",
                "non_feed": "При норме биохимии требуется бактериологический посев из матки с подтитровкой к антибиотикам (модуль EUCAST 2026).",
            },
        },
    },
    "7. Дойное стадо — пик и спад лактации (61–305 дней)": {
        "core_group": "Дойные (лактация)",
        "problems": {
            "Падение массовой доли жира молока (< 3.4%) и подострый ацидоз рубца (SARA)": {
                "analytes": ["ALK_RES", "GLU", "BHB", "CA", "P", "AST", "GGT"],
                "why": "Выявление снижения щелочного резерва крови, ламинита и токсического поражения печени эндотоксинами рубца.",
                "non_feed": "При нормальной резервной щёлочности проверьте соотношение концентратов и структурной клетчатки в миксере.",
            },
            "Снижение белка молока (< 3.05%) и высокая мочевина молока (> 30 мг%)": {
                "analytes": ["UREA", "TP", "ALB", "GLU", "AST"],
                "why": "Дисбаланс между расщепляемым в рубце протеином (избыток аммиака) и доступной энергией для микробного синтеза.",
                "non_feed": "При норме мочевины и альбуминов проверьте генотип стада и сезонную жару (тепловой стресс).",
            },
            "Массовая яловость, тихая охота и многократные безрезультатные осеменения": {
                "analytes": ["UREA", "GLU", "CHOL", "CA", "P", "CAROTENE", "SE", "ZN", "CU"],
                "why": "Токсическое действие высокой мочевины на эмбрион (> 6.5 ммоль/л), дефицит энергии/холестерина и микроэлементов (Se, Zn, Cu, каротин).",
                "non_feed": "При нормальном биохимическом статусе проверьте качество спермы, технику ИО, хронические эндометриты и вирусные инфекции (BVDV, IBR).",
            },
            "Хромота, ламиниты и хрупкость копытного рога": {
                "analytes": ["ALK_RES", "CA", "P", "ZN", "CU", "MN", "CAROTENE"],
                "why": "Связь хронического ацидоза (низкий щелочной резерв) и дефицита Zn/Cu с нарушением кератинизации копытного рога.",
                "non_feed": "При норме аналитов причина носит инфекционный характер (пальцевый дерматит Мортелларо — требуются копытные ванны).",
            },
        },
    },
})

PATTERN_TITLES_RU: Dict[str, Dict[str, str]] = {
    "HEPATODYSTROPHY_INITIAL": {
        "title": "Гепатодистрофия / жировой гепатоз (снижение белково-синтетической функции печени)",
        "feed_fix": "Повысить ОЭ рациона до 11.5–12.0 МДж/кг СВ, ввести защищённый холин (60 г/сут) и метионин (15–20 г/сут), исключить заплесневелые корма (микотоксины). При снижении общего Ca на фоне нормального Ca²⁺ корректировать синтез альбумина в печени.",
    },
    "CHOLESTASIS_BILIARY": {
        "title": "Патология желчевыводящих путей (холангит, холецистит, застой желчи)",
        "feed_fix": "Применить гепатопротекторы с желчегонным действием (сорбитол, бетаин, экстракт расторопши), снизить энергетический перекорм и проверить корма на микотоксины.",
    },
    "PANCREOPATHY_PROBABLE": {
        "title": "Панкреопатия (панкреатит / панкреатоз, нарушение экзокринной и эндокринной функции)",
        "feed_fix": "Снизить избыток транзитного крахмала и защищённых жиров, купировать общий ацидоз; учесть снижение усвоения жирорастворимых витаминов A, D, E, K в тонком кишечнике.",
    },
    "OSTEODYSTROPHY_ACIDOSIS_SUBCLINICAL": {
        "title": "Ацидозная форма остеодистрофии (кальциево-фосфорный дисбаланс на фоне ацидоза)",
        "feed_fix": "Ввести буферную смесь (сода 150–200 г + оксид магния 40–50 г/гол/сут), увеличить структурную клетчатку (НДК ≥ 30–32%), выровнять Ca:P (1.6–1.8 : 1). Учесть: при поражении печени/почек инъекции витамина D малоэффективны без лечения печени.",
    },
    "OSTEODYSTROPHY_ALKALOTIC": {
        "title": "Алкалозная форма остеодистрофии",
        "feed_fix": "Устранить избыток расщепляемого протеина и аммиака в рубце, сбалансировать легкоферментируемые углеводы и фосфор.",
    },
    "KETOSIS_RISK": {
        "title": "Энергодефицитное состояние / риск кетоза и катаболизма мышечного белка («высыхание»)",
        "feed_fix": "Увеличить плотность ОЭ рациона, проверить фронт кормления, поедаемость СВ и упитанность; при снижении креатинина — проверить обеспеченность кобальтом (B₁₂) и протеином.",
    },
    "HYPOCALCEMIA_PARESIS_RISK": {
        "title": "Субклиническая гипокальциемия / риск послеродового пареза",
        "feed_fix": "В Сухостое 2 (за 21 день до отёла) применять анионные соли (DCAD −100…−150 мЭкв/кг СВ) под контролем pH мочи (не ниже 6.0!) и сразу прекращать их дачу после отёла.",
    },
    "ANEMIA_IRON_DEFICIENCY": {
        "title": "Алиментарная железодефицитная анемия",
        "feed_fix": "Ввести хелатные формы Fe, Cu, Co и витамин B₁₂; для телят — раннее приучение к престартеру.",
    },
    "RENAL_FAILURE": {
        "title": "Нефропатия (нефроз / хронический нефрит, снижение активации витамина D в почках)",
        "feed_fix": "Снизить белково-солевую нагрузку и избыток хлоридов, обеспечить свободный доступ к чистой воде; учесть риск врождённого рахита у телят в системе «корова — плод — телёнок».",
    },
}

EXCEL_COL_TO_ANALYTE: Dict[str, str] = {
    "глюкоза": "GLU", "glu": "GLU",
    "белок общий": "TP", "общий белок": "TP", "белок": "TP",
    "билирубин прямой": "BIL_D", "прямой билирубин": "BIL_D", "билирубин пр": "BIL_D",
    "билирубин общий": "BIL_T", "общий билирубин": "BIL_T", "билирубин": "BIL_T",
    "кальций ионизированный": "CA_ION", "ионизированный кальций": "CA_ION", "иониз. кальций": "CA_ION",
    "кальций общий": "CA", "общий кальций": "CA", "кальций": "CA",
    "фосфор неорганический": "P", "неорганический фосфор": "P", "фосфор": "P",
    "общий белок": "TP", "белок общий": "TP", "белок": "TP", "tp": "TP",
    "альбумин": "ALB", "альбумины": "ALB", "alb": "ALB",
    "глобулин": "GLOB", "глобулины": "GLOB", "glob": "GLOB",
    "а/г": "AG_RATIO", "альбумин-глобулин": "AG_RATIO", "альбумин/глобулин": "AG_RATIO",
    "мочевина": "UREA", "urea": "UREA",
    "креатинин": "CREA", "crea": "CREA",
    "аст": "AST", "ast": "AST", "асат": "AST",
    "алт": "ALT", "alt": "ALT", "алат": "ALT",
    "де ритиса": "DE_RITIS", "коэффициент де ритиса": "DE_RITIS", "аст/алт": "DE_RITIS",
    "ггт": "GGT", "ggt": "GGT",
    "билирубин общий": "BIL_T", "билирубин общ": "BIL_T", "билирубин": "BIL_T", "bil_t": "BIL_T",
    "билирубин прямой": "BIL_D", "прямой билирубин": "BIL_D", "билирубин пр": "BIL_D", "bil_d": "BIL_D",
    "холестерин": "CHOL", "chol": "CHOL",
    "триглицериды": "TRIG", "trig": "TRIG",
    "кальций общий": "CA", "кальций общ": "CA", "кальций": "CA", "ca": "CA",
    "кальций ионизированный": "CA_ION", "ионизированный кальций": "CA_ION", "ca++": "CA_ION", "ca2+": "CA_ION",
    "фосфор неорганический": "P", "фосфор": "P", "p": "P",
    "кальций/фосфор": "CA_P_RATIO", "ca/p": "CA_P_RATIO", "ca:p": "CA_P_RATIO", "соотношение ca": "CA_P_RATIO",
    "магний": "MG", "mg": "MG",
    "резервная щелочность": "ALK_RES", "щелочной резерв": "ALK_RES", "alk_res": "ALK_RES",
    "натрий": "NA", "na": "NA",
    "калий": "K", "k": "K",
    "хлор": "CL", "хлориды": "CL", "cl": "CL",
    "каротин": "CAROTENE", "carotene": "CAROTENE",
    "селен": "SE", "se": "SE",
    "цинк": "ZN", "zn": "ZN",
    "медь": "CU", "cu": "CU",
    "железо": "FE", "fe": "FE",
    "марганец": "MN", "mn": "MN",
    "бгмк": "BHB", "bhb": "BHB",
    "нэжк": "NEFA", "nefa": "NEFA",
    "щф": "ALP", "щелочная фосфатаза": "ALP", "alp": "ALP",
    "липаза": "LIPASE", "lipase": "LIPASE",
    "амилаза": "AMYLASE", "альфа-амилаза": "AMYLASE", "amylase": "AMYLASE",
}


def get_verified_kb_reference(analyte: str, species: str = "КРС"):
    try:
        from kb_engine.kb_storage import resolve_clinical_metric
        res = resolve_clinical_metric(analyte, species, allow_partial=False)
        return res.get("best") if res.get("ok") else None
    except Exception: return None

def _resolve_core_group_key(raw_grp: str, fallback_grp: str) -> str:
    """Подбирает точный ключ группы из data/references/mapping_groups.json ядра bio-expert_core."""
    mg_path = BIO_CORE_DIR / "data" / "references" / "mapping_groups.json"
    mg_map: Dict[str, str] = {}
    if mg_path.exists():
        try:
            mg_map = json.loads(mg_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    g = str(raw_grp).strip().lower().replace("\\", "/")
    if not g or g in ("nan", "none", "—", "-"):
        g = fallback_grp.lower()

    # Прямое совпадение с ключами mapping_groups.json
    for k_orig in mg_map:
        if k_orig.strip().lower() == g:
            return k_orig

    # Определяем целевой код группы (DRY_1, DRY_2, FRESH, LACT, HEIFERS, CALVES)
    target_code = "LACT"
    if ("сухостой" in g or "с/с" in g or "сс" in g or "dry" in g) and ("2" in g or "позд" in g or "транз" in g or "пред" in g or "ii" in g):
        target_code = "DRY_2"
    elif "сухостой" in g or "с/с" in g or "сс" in g or "dry" in g:
        target_code = "DRY_1"
    elif "новотел" in g or "раздой" in g or "fresh" in g:
        target_code = "FRESH"
    elif "нетел" in g or "тёлк" in g or "телк" in g or "heifer" in g:
        target_code = "HEIFERS"
    elif "телят" in g or "calf" in g or "молоч" in g:
        target_code = "CALVES"

    for k_orig, v_code in mg_map.items():
        if str(v_code).upper() == target_code:
            return k_orig

    return fallback_grp


def parse_uploaded_biochem_excel(uploaded_file, default_group: str) -> Dict[str, Any]:
    """Использует штатный excel_parser ядра bio-expert_core + многолистовой поиск заголовков для реальных протоколов."""
    import tempfile
    suffix = Path(uploaded_file.name).suffix or ".xlsx"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded_file.getvalue())
        tmp_path = Path(tmp.name)

    try:
        # 1. Пробуем штатный боевой парсер из bio-expert_core/tools/parsers/excel_parser.py
        parsers_dir = BIO_CORE_DIR / "tools" / "parsers"
        if parsers_dir.exists() and str(parsers_dir) not in sys.path:
            sys.path.insert(0, str(parsers_dir))
        try:
            import excel_parser
            for fn_name in ("parse_excel_file", "parse_protocol", "parse_excel"):
                fn = getattr(excel_parser, fn_name, None)
                if callable(fn):
                    parsed = fn(str(tmp_path))
                    if isinstance(parsed, dict) and parsed.get("animals"):
                        for an in parsed["animals"]:
                            an["group"] = _resolve_core_group_key(an.get("group", ""), default_group)
                        return parsed
        except Exception:
            pass

        # 2. Резервный многолистовой парсер со сканированием шапки документа (первые 35 строк каждого листа)
        animals_list: List[Dict[str, Any]] = []
        sheets = {"Sheet1": pd.read_csv(tmp_path, header=None)} if suffix.lower() == ".csv" else pd.read_excel(tmp_path, sheet_name=None, header=None)

        for sh_name, raw_df in sheets.items():
            hdr_row_idx = None
            mapped_cols: Dict[int, str] = {}
            id_col_idx = 0
            grp_col_idx = None

            for r_i in range(min(45, len(raw_df))):
                cur_r = [" ".join(str(x).lower().split()) if pd.notna(x) else "" for x in raw_df.iloc[r_i].tolist()]
                nxt_r = [" ".join(str(x).lower().split()) if pd.notna(x) else "" for x in raw_df.iloc[r_i + 1].tolist()] if (r_i + 1 < len(raw_df)) else []
                max_c = max(len(cur_r), len(nxt_r))
                row_vals = [f"{cur_r[c] if c < len(cur_r) else ''} {nxt_r[c] if c < len(nxt_r) else ''}".strip() for c in range(max_c)]

                tmp_map: Dict[int, str] = {}
                tmp_id = None
                tmp_grp = None
                for c_i, cell_txt in enumerate(row_vals):
                    if not cell_txt:
                        continue
                    if any(k in cell_txt for k in ["инв", "номер", "животн", "id", "кличка", "бирка", "№"]):
                        tmp_id = c_i
                    if any(k in cell_txt for k in ["групп", "group", "статус", "физиол", "категор", "период"]):
                        tmp_grp = c_i
                    for key_ru, code_en in sorted(EXCEL_COL_TO_ANALYTE.items(), key=lambda x: -len(x[0])):
                        if key_ru in cell_txt:
                            tmp_map[c_i] = code_en
                            break
                if len(tmp_map) >= 2:
                    hdr_row_idx = r_i
                    mapped_cols = tmp_map
                    if tmp_id is not None:
                        id_col_idx = tmp_id
                    grp_col_idx = tmp_grp
                    break

            if hdr_row_idx is None:
                continue

            sheet_grp = _resolve_core_group_key(sh_name, default_group)
            for r_i in range(hdr_row_idx + 1, len(raw_df)):
                row_list = raw_df.iloc[r_i].tolist()
                vals: Dict[str, float] = {}
                for c_i, an_code in mapped_cols.items():
                    raw_v = row_list[c_i] if c_i < len(row_list) else None
                    if pd.notna(raw_v):
                        try:
                            num_v = float(str(raw_v).replace(",", ".").strip())
                            vals[an_code] = num_v
                        except ValueError:
                            pass
                if len(vals) >= 2:
                    an_id = str(row_list[id_col_idx]).strip() if (id_col_idx < len(row_list) and pd.notna(row_list[id_col_idx])) else f"Животное_{len(animals_list) + 1}"
                    raw_g = str(row_list[grp_col_idx]) if (grp_col_idx is not None and grp_col_idx < len(row_list) and pd.notna(row_list[grp_col_idx])) else ""
                    norm_g = _resolve_core_group_key(raw_g, sheet_grp)
                    animals_list.append({"animal_id": an_id, "group": norm_g, "values": vals})

        return {
            "metadata": {"protocol_id": uploaded_file.name, "group": default_group},
            "animals": animals_list,
        }
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass


@st.cache_resource(show_spinner=False)
def init_biochem_core():
    """Подключает внешнее ядро bio-expert_core при наличии, иначе использует встроенный движок v6.4."""
    src_dir = BIO_CORE_DIR / "src"
    if BIO_CORE_DIR.exists() and src_dir.exists():
        for p_add in (str(BIO_CORE_DIR.resolve()), str(src_dir.resolve())):
            if p_add not in sys.path:
                sys.path.insert(0, p_add)
        prev_cwd = os.getcwd()
        try:
            os.chdir(str(BIO_CORE_DIR))
            from utils import load_config
            from engine import run_engine
            cfg_path = BIO_CORE_DIR / "config" / "system_config.json"
            cfg = load_config(str(cfg_path)) if cfg_path.exists() else load_config()
            return cfg, run_engine
        except Exception:
            pass
        finally:
            os.chdir(prev_cwd)
    return {"mode": "builtin_v6.4"}, None


def run_builtin_biochem_engine(protocol_obj: Dict[str, Any]) -> Dict[str, Any]:
    """Автономный интерпретатор биохимии крови v6.4 (референсы по группам, возрастные правила GGT, паттерны и каскады)."""
    out_animals: List[Dict[str, Any]] = []
    for an in protocol_obj.get("animals", []):
        vals = dict(an.get("values", {}))
        grp = str(an.get("group", "Дойные (лактация)"))
        is_calf = "телят" in grp.lower() or "calf" in grp.lower()
        conf, susp, hr = [], [], []

        if (vals.get("BHB", 0) > 1.2) or (vals.get("GLU", 4.0) < 2.5 and vals.get("NEFA", 0) > 0.6):
            conf.append("KETOSIS_RISK")
        elif vals.get("GLU", 4.0) < 3.0 or vals.get("CREA", 100) < 80:
            susp.append("KETOSIS_RISK")

        if (vals.get("AST", 60) > 115 and vals.get("ALB", 35) < 29) or (vals.get("TP", 75) < 68 and vals.get("CHOL", 2.5) < 1.3):
            conf.append("HEPATODYSTROPHY_INITIAL")
        elif vals.get("AST", 60) > 110 or vals.get("ALB", 35) < 30:
            susp.append("HEPATODYSTROPHY_INITIAL")

        ggt_lim = 250.0 if is_calf else 29.0
        if vals.get("GGT", 15) > ggt_lim or vals.get("BIL_T", 4.0) > 9.0:
            conf.append("CHOLESTASIS_BILIARY")

        if vals.get("LIPASE", 15) > 38 or (0 < vals.get("AMYLASE", 60) < 28):
            conf.append("PANCREOPATHY_PROBABLE")

        ca_p = vals.get("CA_P_RATIO") or (round(vals["CA"] / vals["P"], 2) if vals.get("CA") and vals.get("P") else 1.7)
        if ca_p < 1.45 and (vals.get("ALK_RES", 52) < 46 or vals.get("P", 1.6) > 2.2):
            conf.append("OSTEODYSTROPHY_ACIDOSIS_SUBCLINICAL")
        elif ca_p > 2.25 or (0 < vals.get("P", 1.6) < 1.15):
            susp.append("OSTEODYSTROPHY_ALKALOTIC")

        if 0 < vals.get("CA", 2.6) < 2.15 or 0 < vals.get("CA_ION", 1.2) < 1.05:
            conf.append("HYPOCALCEMIA_PARESIS_RISK")

        if 0 < vals.get("FE", 22) < 14.5:
            conf.append("ANEMIA_IRON_DEFICIENCY")

        if vals.get("CREA", 110) > 185 and vals.get("UREA", 4.5) > 7.2:
            conf.append("RENAL_FAILURE")

        if "HEPATODYSTROPHY_INITIAL" in conf and "OSTEODYSTROPHY_ACIDOSIS_SUBCLINICAL" not in conf:
            hr.append("OSTEODYSTROPHY_ACIDOSIS_SUBCLINICAL")

        out_animals.append({
            "animal_id": an.get("animal_id", "—"),
            "group_code": grp,
            "confirmed": conf,
            "suspected": susp,
            "high_risk": hr,
            "animal_data_confidence": "VALID",
        })
    return {"animals": out_animals}


def execute_core_engine_safe(cfg: Any, run_engine_fn: Any, protocol_obj: Dict[str, Any]) -> Dict[str, Any]:
    """Запускает внешнее ядро или встроенный движок v6.4 без сбоев пути."""
    if callable(run_engine_fn) and BIO_CORE_DIR.exists():
        prev_cwd = os.getcwd()
        try:
            os.chdir(str(BIO_CORE_DIR))
            return run_engine_fn(cfg, protocol_obj, allow_null_groups=True)
        except Exception:
            pass
        finally:
            os.chdir(prev_cwd)
    return run_builtin_biochem_engine(protocol_obj)


def _render_bio_table(df: pd.DataFrame) -> None:
    st.markdown(df.to_html(index=False, classes="bio-table", escape=False), unsafe_allow_html=True)


def _badge_bio(text: str, status: str) -> str:
    st_map = {
        "ok": "background-color:#dcfce7; color:#166534; font-weight:700; padding:3px 8px; border-radius:5px;",
        "warn": "background-color:#fef9c3; color:#854d0e; font-weight:700; padding:3px 8px; border-radius:5px;",
        "bad": "background-color:#fee2e2; color:#991b1b; font-weight:700; padding:3px 8px; border-radius:5px;",
    }
    return f"<span style='{st_map.get(status, '')}'>{text}</span>"


# Нормативные интервалы КРС (справочник РБ / Петровский С.В., Кондрахин И.П.)
BOVINE_REF_RANGES: Dict[str, tuple] = {
    "TP": (71.0, 84.0, "Гипопротеинемия", "Гиперпротеинемия"),
    "ALB": (30.0, 42.0, "Гипоальбуминемия", "Гиперальбуминемия"),
    "AG_RATIO": (0.80, 1.30, "Снижение альбумин-глобулинового соотношения", "Повышение альбумин-глобулинового соотношения"),
    "GLU": (3.30, 4.00, "Гипогликемия", "Гипергликемия"),
    "UREA": (3.30, 6.70, "Гипоуремия (дефицит РП)", "Гиперуремия (избыток РП / аммиачный токсикоз)"),
    "CREA": (85.0, 180.0, "Гипокреатининемия («высыхание» / катаболизм мышц)", "Гиперкреатининемия (почечная недостаточность)"),
    "CA": (2.40, 3.10, "Гипокальциемия (общий кальций)", "Гиперкальциемия"),
    "CA_ION": (1.10, 1.40, "Снижение ионизированного кальция", "Повышение ионизированного кальция"),
    "P": (1.20, 2.20, "Гипофосфатемия", "Гиперфосфатемия"),
    "CA_P_RATIO": (1.50, 2.10, "Снижение кальциево-фосфорного соотношения", "Увеличение кальциево-фосфорного соотношения"),
    "MG": (0.70, 1.20, "Гипомагниемия", "Гипермагниемия"),
    "CHOL": (1.30, 4.40, "Гипохолестеролемия", "Гиперхолестеролемия"),
    "GGT": (6.70, 29.0, "Снижение активности ГГТ", "Гиперферментемия (ГГТ)"),
    "AST": (45.0, 110.0, "Снижение активности АСТ", "Гиперферментемия (АСТ)"),
    "ALT": (14.0, 38.0, "Снижение активности АЛТ", "Гиперферментемия (АЛТ)"),
    "DE_RITIS": (1.50, 3.20, "Снижение коэффициента де Ритиса", "Повышение коэффициента де Ритиса"),
    "BIL_T": (1.50, 8.50, "Гипобилирубинемия (общий билирубин)", "Гипербилирубинемия (общий билирубин)"),
    "BIL_D": (0.50, 3.50, "Гипобилирубинемия (прямой билирубин)", "Гипербилирубинемия (прямой билирубин)"),
    "LIPASE": (5.00, 35.0, "Гипоферментемия (липаза)", "Гиперферментемия (липаза)"),
    "AMYLASE": (30.0, 110.0, "Гипоферментемия (амилаза)", "Гиперферментемия (амилаза)"),
    "FE": (15.0, 32.0, "Гипоферроемия", "Гиперферроемия"),
    "CL": (95.0, 110.0, "Гипохлоремия", "Гиперхлоремия"),
    "BHB": (0.00, 1.00, "Норма БГМК", "Гиперкетонемия (субклинический/клинический кетоз)"),
    "NEFA": (0.00, 0.40, "Норма НЭЖК", "Повышение НЭЖК (интенсивная мобилизация жира)"),
    "ALK_RES": (46.0, 62.0, "Снижение резервной щёлочности (ацидоз)", "Повышение резервной щёлочности (алкалоз)"),
}


def build_expert_biochem_report(animals_raw: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Строит сводные таблицы отклонений по группам и индивидуальный клинический разбор по каждой корове."""
    by_group: Dict[str, List[Dict[str, Any]]] = {}
    for an in animals_raw:
        by_group.setdefault(an.get("group", "Группа"), []).append(an)

    group_tables: Dict[str, pd.DataFrame] = {}
    individual_narratives: Dict[str, List[str]] = {}

    for grp_name, grp_animals in by_group.items():
        n_grp = len(grp_animals)
        dev_counts: Dict[str, int] = {}
        narr_list: List[str] = []

        for an in grp_animals:
            vals = an.get("values", {})
            an_id = an.get("animal_id", "—")
            # Авторасчёт производных коэффициентов, если они не были в таблице
            if "CA_P_RATIO" not in vals and vals.get("CA") and vals.get("P"):
                vals["CA_P_RATIO"] = round(vals["CA"] / vals["P"], 2)
            if "DE_RITIS" not in vals and vals.get("AST") and vals.get("ALT"):
                vals["DE_RITIS"] = round(vals["AST"] / vals["ALT"], 2)
            if "AG_RATIO" not in vals and vals.get("ALB") and vals.get("TP") and vals["TP"] > vals["ALB"]:
                vals["AG_RATIO"] = round(vals["ALB"] / (vals["TP"] - vals["ALB"]), 2)

            an_devs: set[str] = set()
            for code, (low_b, high_b, lbl_low, lbl_high) in BOVINE_REF_RANGES.items():
                if code in vals:
                    v = vals[code]
                    if v < low_b:
                        dev_counts[lbl_low] = dev_counts.get(lbl_low, 0) + 1
                        an_devs.add(lbl_low)
                    elif v > high_b:
                        dev_counts[lbl_high] = dev_counts.get(lbl_high, 0) + 1
                        an_devs.add(lbl_high)

            # Синтез индивидуального клинического заключения по синдромам (методология Петровского С.В.)
            syndromes_txt: List[str] = []
            if "Гиперферментемия (липаза)" in an_devs or "Гипоферментемия (амилаза)" in an_devs:
                s_pan = "панкреопатии (патологии поджелудочной железы воспалительного или дистрофического характера)"
                if "Гиперферментемия (ГГТ)" in an_devs or "Гипербилирубинемия (прямой билирубин)" in an_devs:
                    s_pan += " с вовлечением в патологический процесс желчевыводящих путей"
                syndromes_txt.append(s_pan)
            elif "Гиперферментемия (ГГТ)" in an_devs or "Гипербилирубинемия (прямой билирубин)" in an_devs:
                syndromes_txt.append("патологического процесса в желчевыводящих путях / гепатодистрофии")

            if "Снижение кальциево-фосфорного соотношения" in an_devs or "Гиперфосфатемия" in an_devs:
                syndromes_txt.append("кальциево-фосфорного дисбаланса, характеризующего ацидозную форму остеодистрофии")
            elif "Увеличение кальциево-фосфорного соотношения" in an_devs or "Гипофосфатемия" in an_devs:
                syndromes_txt.append("кальциево-фосфорного дисбаланса, характеризующего алкалозную форму остеодистрофии")

            if "Гипогликемия" in an_devs or "Гиперкетонемия (субклинический/клинический кетоз)" in an_devs:
                syndromes_txt.append("предрасположенности к развитию энергодефицитного состояния (кетоза)")

            if "Гипокреатининемия («высыхание» / катаболизм мышц)" in an_devs:
                syndromes_txt.append("снижения упитанности («высыхания» / мобилизации мышечного белка)")

            if "Гипопротеинемия" in an_devs and ("Гиперфосфатемия" in an_devs or "Гиперкреатининемия (почечная недостаточность)" in an_devs):
                syndromes_txt.append("нефроза или хронического нефрита")

            if syndromes_txt:
                line = f"<b>корова № {an_id}</b> — {', '.join(syndromes_txt)}"
                if len(syndromes_txt) == 1:
                    line += ". <i>Рекомендуется повторный отбор крови для оценки динамики!</i>"
                narr_list.append(line)

        t_rows = [
            {
                "Выявленное отклонение показателя": dev_name,
                "Количество животных": cnt,
                "% от группы": f"<b>{round((cnt / max(1, n_grp)) * 100.0, 1)}%</b>",
            }
            for dev_name, cnt in sorted(dev_counts.items(), key=lambda x: -x[1])
        ]
        group_tables[grp_name] = pd.DataFrame(t_rows)
        individual_narratives[grp_name] = narr_list

    return {"group_tables": group_tables, "individual_narratives": individual_narratives}


def render_biochem_module() -> None:
    st.markdown("<div class='top-sticky-module-title'>🩸 Модуль «Биоэксперт: Биохимия крови и диагностика кормления»</div>", unsafe_allow_html=True)
    log_activity(module_name="Биохимия крови")
    st.markdown("<div style='background:#ECFDF5;border:1px solid #A7F3D0;border-left:4px solid #059669;border-radius:8px;padding:12px 16px;color:#064E3B;line-height:1.44;font-size:0.95rem;margin-bottom:10px;'><b>Биохимический профиль крови и метаболический аудит стада:</b><br/>• <b>Оценка метаболического статуса</b> — анализ биохимических показателей крови каждого животного и технологической группы в целом.<br/>• <b>Выявление причин и механизмов сдвигов</b> — определение первичных метаболических, кормовых, органных и системных причин выявленных отклонений.<br/>• <b>Прогноз развития нарушений</b> — оценка рисков для продуктивности, воспроизводства и сохранности поголовья при сохранении текущего состояния.<br/>• <b>Адресные рекомендации</b> — план коррекции рациона, восстановления гомеостаза и дифференциальной диагностики<br/>(например, ПЦР/ИФА при исключении в этиологии выявленного отклонения кормового фактора).</div>", unsafe_allow_html=True)
    st.markdown("<style>div[data-testid='stButton']>button[kind='primary']{background:#8B1E24!important;border-color:#8B1E24!important;color:#fff!important;font-weight:700!important;}div[data-testid='stButton']>button[kind='secondary']{background:#F3F4F6!important;border:1px solid #9CA3AF!important;color:#374151!important;font-weight:500!important;}</style>", unsafe_allow_html=True)
    _tabs = [("doc", "🩺 Кабинет специалиста")]
    if has_access("bio_block_lab_gateway"): _tabs.append(("lab", "🔬 Кабинет лаборатории"))
    if has_access("bio_block_kb_upload"): _tabs.append(("kb", "🧠 Пополнение экспертной базы"))
    _cur_t = st.session_state.get("bio_tab_key", "doc")
    if len(_tabs) > 1:
        _bcols = st.columns(len(_tabs))
        for _idx, (_tk, _tl) in enumerate(_tabs):
            if _bcols[_idx].button(_tl, key=f"bio_nav_{_tk}", type=("primary" if _cur_t == _tk else "secondary"), use_container_width=True):
                st.session_state["bio_tab_key"] = _tk; _cur_t = _tk; st.rerun()
    if _cur_t == "kb" and has_access("bio_block_kb_upload"):
        render_kb_lb_updater_ui(parse_excel_fn=parse_uploaded_biochem_excel); return
    if _cur_t == "lab" and has_access("bio_block_lab_gateway"):
        import importlib, kb_engine.lab_csv_adapter as _lca_m, kb_engine.lab_gateway_ui as _lgu_m
        importlib.reload(_lca_m); importlib.reload(_lgu_m)
        from kb_engine.lifecycle_stages import load_cattle_stages
        from kb_engine.doubt_matrix_engine import load_verified_v64_refs
        _g_refs = {s["title"]: dict(load_verified_v64_refs(s["title"])) for s in load_cattle_stages()}
        _lgu_m.render_lab_gateway_ui(_g_refs, can_gen_tpl=has_access("bio_func_lab_template_gen"), lab_opts={"tpl_select": has_access("bio_func_lab_tpl_select"), "tpl_clone": has_access("bio_func_lab_tpl_clone"), "tpl_upload": has_access("bio_func_lab_tpl_upload"), "header_fields": has_access("bio_func_lab_header_fields"), "input_mode": has_access("bio_func_lab_input_mode"), "profiles": has_access("bio_func_lab_profiles"), "custom_groups": has_access("lab_opt_custom_groups") and has_access("bio_func_lab_custom_groups"), "profiles": has_access("lab_opt_multi_profiles") and has_access("bio_func_lab_profiles"), "ref_choice": has_access("lab_opt_ref_choice"), "auto_summary": has_access("lab_opt_auto_summary"), "full_interp": has_access("lab_opt_full_interp"), "client_db": has_access("lab_opt_client_db")}); return
        _g_refs = {s["title"]: {k: (v[0], v[1]) for k, v in load_verified_v64_refs(s["title"]).items()} for s in load_cattle_stages()}
        _lgu_m.render_lab_gateway_ui(_g_refs, can_gen_tpl=has_access("bio_func_lab_template_gen")); return
        from kb_engine.lifecycle_stages import load_cattle_stages
        from kb_engine.doubt_matrix_engine import load_verified_v64_refs
        _g_refs = {s["title"]: {k: (v[0], v[1]) for k, v in load_verified_v64_refs(s["title"]).items()} for s in load_cattle_stages()}
        from kb_engine.lifecycle_stages import load_cattle_stages
        render_lab_gateway_ui(_g_refs, can_gen_tpl=has_access("bio_func_lab_template_gen"), on_send_to_interp=lambda p_obj: st.session_state.update({"lab_injected_protocol": p_obj, "_switch_to_doctor": True}) or st.rerun())
        return

    if "colostrum_to_zcm_bridge" in st.session_state:
        cb_br = st.session_state["colostrum_to_zcm_bridge"]
        if cb_br.get("fpt_fail_cnt", 0) > 0 or cb_br.get("gold_hour_pct", 100) < 80:
            st.warning(
                f"🔗 **Сигнал из модуля «🍼 Выпойка новорождённых телят» ({cb_br.get('farm_name')}):** "
                f"соблюдение «Золотого часа» = **{cb_br.get('gold_hour_pct', 100):.0f}%**, ср. белок сыворотки = **{cb_br.get('avg_serum_tp', 0):.1f} г/дл**, "
                f"телят с провалом пассивного иммунитета (FPT): **{cb_br.get('fpt_fail_cnt', 0)} гол.** Рекомендуется контроль TP, ALB, GLOB, GGT, SE, ZN и резервной щёлочности."
            )

    # --- ПРИЁМ ПРОГНОЗА ИЗ МОДУЛЯ ЗЦМ (ОТКЛЮЧАЕМАЯ СВЯЗКА ДЛЯ ЛАБОРАТОРНОЙ ВЕРИФИКАЦИИ И ДИНАМИКИ) ---
    if "zcm_biochem_payload" in st.session_state:
        zp = st.session_state["zcm_biochem_payload"]
        syn_map_z = zp.get("syndromes_map", {})
        elev_z = sorted([(k, v) for k, v in syn_map_z.items() if v > 15.0], key=lambda x: -x[1])
        if not elev_z and syn_map_z:
            top_item = max(syn_map_z.items(), key=lambda x: x[1])
            elev_z = [top_item]

        target_codes: List[str] = []
        plan_rows: List[Dict[str, str]] = []
        _SYN_TO_LAB = {
            "4.": (["UREA", "TP", "ALB", "CREA"], "Повышение мочевины (> 5.5 ммоль/л), сдвиг альбуминов и креатинина при аммиачном токсикозе"),
            "5.": (["NA", "K", "CL", "CREA", "TP"], "Гипернатриемия, гиперхлоремия и рост общего белка/креатинина (сгущение крови)"),
            "6.": (["GLU", "ALK_RES", "BHB"], "Колебания глюкозы и снижение резервной щёлочности при бродильной диарее"),
            "7.": (["AST", "GGT", "CHOL", "TRIG", "NEFA", "BIL_T"], "Рост АСТ (> 85 Ед/л), ГГТ и НЭЖК, изменение холестерина/триглицеридов при стеатозе печени"),
            "8.": (["ALK_RES", "NA", "K", "CL", "GLU"], "Падение резервной щёлочности (< 46 об.% CO₂) при D-лактатном ацидозе"),
            "9.": (["GLU", "NEFA", "BHB", "TRIG"], "Гипогликемия (< 3.5 ммоль/л для телят) и рост НЭЖК при холодовом энергодефиците"),
            "10.": (["TP", "ALB", "GLOB", "AG_RATIO", "SE", "ZN"], "Снижение общего белка (< 58 г/л) и глобулинов (< 26 г/л) в фазу «иммунной ямы»"),
            "11.": (["BHB", "GLU", "UREA"], "Низкий уровень БГМК (< 0.25 ммоль/л) — задержка кетогенеза стенки рубца"),
            "12.": (["FE", "CU", "TP"], "Снижение сывороточного железа (< 16 мкмоль/л) и меди при алиментарной анемии"),
        }
        _CALF_REF_STR = {
            "GLU": "3.8–5.5 ммоль/л (телята 0–2 мес.)",
            "BHB": "0.10–0.45 ммоль/л (до отъёма)",
            "NEFA": "0.05–0.35 ммоль/л",
            "TP": "58.0–72.0 г/л",
            "ALB": "28.0–36.0 г/л",
            "GLOB": "26.0–38.0 г/л",
            "AG_RATIO": "0.80–1.25",
            "UREA": "2.5–5.2 ммоль/л",
            "CREA": "70–135 мкмоль/л",
            "AST": "35–85 Ед/л",
            "GGT": "10–35 Ед/л",
            "BIL_T": "1.5–7.5 мкмоль/л",
            "CHOL": "1.5–3.8 ммоль/л",
            "TRIG": "0.15–0.45 ммоль/л",
            "ALK_RES": "48–62 об.% CO₂",
            "NA": "135–146 ммоль/л",
            "K": "4.0–5.5 ммоль/л",
            "CL": "96–108 ммоль/л",
            "FE": "16.0–32.0 мкмоль/л",
            "CU": "11.0–22.0 мкмоль/л",
            "SE": "65–120 мкг/л",
            "ZN": "12.0–22.0 мкмоль/л",
        }

        for s_name, s_pct in elev_z:
            pref = s_name.split(".")[0] + "."
            codes_s, exp_txt = _SYN_TO_LAB.get(pref, (["TP", "ALB", "GLU", "UREA"], "Контроль белково-энергетического обмена"))
            for c_item in codes_s:
                if c_item not in target_codes:
                    target_codes.append(c_item)
                    plan_rows.append({
                        "Показатель крови для исследования": ANALYTE_FULL_NAMES.get(c_item, c_item),
                        "Референс для телят": _CALF_REF_STR.get(c_item, "По норме лаборатории"),
                        "Ожидаемый сдвиг по прогнозу ЗЦМ": f"<b>{s_name.split('. ', 1)[-1]} ({s_pct:.1f}%):</b> {exp_txt}",
                    })

        with st.container(border=True):
            hz1, hz2 = st.columns([3, 1])
            hz1.markdown(
                f"<div class='block-banner-amber'>🔗 План лабораторной верификации прогноза из модуля ЗЦМ "
                f"(возраст {zp['age_days']} дн., {zp['zcm_name']} — {zp['dose_g_L']} г/л, +{zp['temp_c']} °C)</div>",
                unsafe_allow_html=True,
            )
            if hz2.button("🧹 Очистить привязку ЗЦМ", use_container_width=True, key="btn_clr_zcm_bio"):
                st.session_state.pop("zcm_biochem_payload", None)
                st.session_state.pop("biochem_age_points", None)
                st.rerun()

            st.caption(
                f"Параметры рациона ЗЦМ: СВ {zp['mix_dm_pct']}%, осмоляльность {zp['osmolality']} мОсм/кг, "
                f"ОЭ {zp['me_pct']}%, ПП {zp['cp_pct']}%, транзит белка {zp['undig_cp_g_day']} г/сут, прогноз привеса {zp['pred_adg_g']:.0f} г/сут."
            )
            _render_bio_table(pd.DataFrame(plan_rows))

            # Фиксация и сравнение нескольких возрастных точек отбора крови (Точка 1 -> Точка 2 -> Точка 3)
            st.markdown("**📈 Возрастная динамика лабораторных исследований (сравнение точек отбора и корректировка ЗЦМ):**")
            pt_c1, pt_c2, pt_c3 = st.columns([1.4, 1, 1])
            pt_label = pt_c1.text_input("Точка отбора (возраст / этап):", value=f"Точка {len(st.session_state.get('biochem_age_points', [])) + 1} ({zp['age_days']} дн. — {zp['zcm_name']} {zp['dose_g_L']} г/л)", key="bio_pt_lbl")
            if pt_c2.button("💾 Зафиксировать текущий протокол как точку динамики", use_container_width=True, key="btn_save_bio_pt"):
                if "biochem_last_proto" in st.session_state:
                    animals_pt = st.session_state["biochem_last_proto"].get("animals", [])
                    avg_pt: Dict[str, float] = {}
                    for c_code in target_codes:
                        vals_c = [a["values"][c_code] for a in animals_pt if c_code in a.get("values", {})]
                        if vals_c:
                            avg_pt[c_code] = round(sum(vals_c) / len(vals_c), 2)
                    pts_list = st.session_state.setdefault("biochem_age_points", [])
                    pts_list.append({"label": pt_label, "age_days": zp["age_days"], "dose_g_L": zp["dose_g_L"], "zcm_name": zp["zcm_name"], "avg": avg_pt})
                    st.success(f"Точка «{pt_label}» сохранена ({len(pts_list)} шт. в динамике).")
                else:
                    st.warning("Сначала загрузите или введите протокол биохимии крови в Шаге 2 ниже и нажмите расчёт.")

            if len(st.session_state.get("biochem_age_points", [])) >= 2:
                pts_all = st.session_state["biochem_age_points"]
                dyn_rows = []
                for c_code in target_codes:
                    row_d = {"Показатель": ANALYTE_FULL_NAMES.get(c_code, c_code), "Референс": _CALF_REF_STR.get(c_code, "—")}
                    for pt_item in pts_all:
                        row_d[pt_item["label"]] = pt_item["avg"].get(c_code, "—")
                    first_v = pts_all[0]["avg"].get(c_code)
                    last_v = pts_all[-1]["avg"].get(c_code)
                    if isinstance(first_v, (int, float)) and isinstance(last_v, (int, float)):
                        diff_v = round(last_v - first_v, 2)
                        row_d["Динамика (Стало − Было)"] = f"<b>{diff_v:+.2f}</b>"
                    else:
                        row_d["Динамика (Стало − Было)"] = "—"
                    dyn_rows.append(row_d)
                _render_bio_table(pd.DataFrame(dyn_rows))

    cfg, run_engine_fn = init_biochem_core()

    # --- БОКОВАЯ ПАНЕЛЬ (САЙДБАР): ТЕХНОЛОГИЧЕСКАЯ ГРУППА, КЛИНИЧЕСКАЯ ПРОБЛЕМА И ФИЛЬТРЫ ---
    with st.sidebar:
        st.header("1. Технологическая группа и запрос")
        from kb_engine.lifecycle_stages import get_stage_by_title_or_legacy, format_lifecycle_legend_md, resolve_customer_group_label, record_stage_alias_draft
        from kb_engine.biochem_task_builder import build_structured_lab_task, render_sample_size_calculator, render_exclusion_rules_panel
        _EMPTY_GRP = "— Выберите этап технологического цикла КРС —"
        selected_grp_labels = st.multiselect("Этапы технологического цикла КРС (до 5 групп для задания в лабораторию):", list(TECH_GROUP_SCENARIOS.keys()), default=[], max_selections=5)
        tech_grp_label = selected_grp_labels[0] if selected_grp_labels else _EMPTY_GRP
        grp_meta = TECH_GROUP_SCENARIOS.get(tech_grp_label) or {"core_group": "Новотельные (раздой)", "problems": {}}
        core_default_group = grp_meta["core_group"]
        stage_obj = get_stage_by_title_or_legacy(tech_grp_label)
        selected_stage_objs = [(lbl, get_stage_by_title_or_legacy(lbl), (TECH_GROUP_SCENARIOS.get(lbl) or {}).get("problems") or {}) for lbl in selected_grp_labels]
        prob_dict = {}
        for _, _, _pd in selected_stage_objs: prob_dict.update(_pd)
        selected_problems = st.multiselect("Клинические / производственные проблемы (можно выбрать несколько):", list(prob_dict.keys()), default=[])
        st.header("2. Источник протокола крови")
        in_mode = st.radio("Режим ввода данных:", ["Загрузить протокол (Excel / CSV / PDF / фото)", "Обезличенная форма ручного ввода / шаблон API"])
        _last_p = st.session_state.get("biochem_last_proto") or {}
        if len(_last_p.get("animals") or []) > 1:
            st.header("3. Фильтрация результатов (групповой анализ)")
            st.caption("При исследовании группы животных фильтр оставляет только отклонения или критические риски, чтобы не пролистывать десятки показателей в норме.")
            status_filter = st.selectbox("Показать паттерны со статусом:", ["Все выявленные (CONFIRMED + SUSPECTED + HIGH_RISK)", "Только подтверждённые (CONFIRMED)", "Подтверждённые и каскадные (CONFIRMED + HIGH_RISK)"])
        else:
            status_filter = "Все выявленные (CONFIRMED + SUSPECTED + HIGH_RISK)"

    # --- ШАГ 1: ОБОСНОВАННОЕ ЗАДАНИЕ В ЛАБОРАТОРИЮ ПОД ВЫБРАННУЮ ГРУППУ И ПРОБЛЕМЫ ---
    if has_access("bio_block_task_order"):
        with st.container(border=True):
            if selected_stage_objs:
                _g_badges = ", ".join(f"{s['title']} [{s['abbr']}]" for _, s, _ in selected_stage_objs if s)
                st.markdown(f"<div class='block-banner-blue'>Обоснованное задание на биохимию крови ({len(selected_stage_objs)} гр.) — {_g_badges}</div>", unsafe_allow_html=True)
            else:
                st.markdown("<div class='block-banner-blue'>Обоснованное задание на биохимию крови (до 5 технологических групп)</div>", unsafe_allow_html=True)
            if not selected_stage_objs or not selected_problems:
                st.info("Выберите от 1 до 5 **этапов технологического цикла КРС** и одну или несколько **клинических / производственных проблем** в левой панели.")
                render_sample_size_calculator(stage_obj)
            else:
                all_extra_opts = [c for c in ANALYTE_FULL_NAMES.keys()]
                manual_extra = st.multiselect("Дополнить задание показателями вручную (для всех выбранных групп):", all_extra_opts, default=[], format_func=lambda c: f"{ANALYTE_FULL_NAMES.get(c, c)} ({c})")
                for _g_lbl, _g_stg, _g_pdict in selected_stage_objs:
                    if not _g_stg: continue
                    _g_probs = [p for p in selected_problems if p in _g_pdict] or list(_g_pdict.keys())[:1]
                    st.markdown(f"#### Группа: **{_g_stg['title']} `[{_g_stg['abbr']}]`**")
                    task_data = build_structured_lab_task(_g_stg, _g_probs, _g_pdict, manual_extra, ANALYTE_FULL_NAMES)
                    c_t1, c_t2 = st.columns([1.2, 1.0])
                    with c_t1:
                        rows_tbl = [{"Категория": "1. Основной", "Показатель": x["name"], "Код": x["code"], "Назначение": x["why"]} for x in task_data["primary_analytes"]]
                        rows_tbl += [{"Категория": "2. Ранний предиктор", "Показатель": x["name"], "Код": x["code"], "Назначение": x["why"]} for x in task_data["predictor_analytes"]]
                        rows_tbl += [{"Категория": "3. Добавлено вручную", "Показатель": x["name"], "Код": x["code"], "Назначение": x["why"]} for x in task_data["manual_analytes"]]
                        _render_bio_table(pd.DataFrame(rows_tbl))
                    with c_t2:
                        st.markdown("**Обоснование перечня по выбранным проблемам:**")
                        for wb in task_data["why_blocks"]: st.markdown(wb)
                    render_sample_size_calculator(_g_stg)
    # --- ШАГ 2: ЗАГРУЗКА МНОГОГРУППОВОГО ПРОТОКОЛА И ЗАПУСК ЯДРА BIO-EXPERT_CORE ---
    st.markdown("<hr class='block-sep'>", unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown("<div class='block-banner-green'>2️⃣ Загрузка протокола лаборатории и расчёт на ядре bio-expert_core</div>", unsafe_allow_html=True)

        protocol_obj: Optional[Dict[str, Any]] = None
        import importlib, kb_engine.biochem_protocol_loader as _bpl_mod
        importlib.reload(_bpl_mod)
        from kb_engine.lab_csv_adapter import parse_analyzer_csv
        from kb_engine.biochem_protocol_loader import audit_protocol_with_confidence, parse_pdf_or_image_protocol, render_protocol_verification_ui, render_anonymized_manual_or_api_form, _log_c3_audit
        u_login = str((st.session_state.get("current_user") or {}).get("login", "vet_specialist"))
        if in_mode.startswith("Загрузить"):
            _up_types = ["xlsx", "xls", "csv", "pdf", "png", "jpg", "jpeg"] if has_access("bio_func_photo_ocr") else ["xlsx", "xls", "csv"]
            up_bio = st.file_uploader("Загрузите лабораторный протокол", type=_up_types, key="bio_up_proto")
            if up_bio is not None:
                fkey = f"{up_bio.name}_{up_bio.size}"
                if st.session_state.get("bio_parsed_fkey") != fkey:
                    ext = up_bio.name.rsplit(".", 1)[-1].lower()
                    raw_p = parse_analyzer_csv(up_bio.getvalue(), default_group=(core_default_group if stage_obj else "")) if ext == "csv" else (parse_uploaded_biochem_excel(up_bio, core_default_group if stage_obj else "") if ext in ("xlsx", "xls") else parse_pdf_or_image_protocol(up_bio.name, up_bio.getvalue(), stage_obj["title"] if stage_obj else ""))
                    st.session_state["bio_parsed_obj"] = audit_protocol_with_confidence(raw_p, "excel") if ext in ("xlsx", "xls", "csv") else raw_p
                    st.session_state["bio_parsed_fkey"] = fkey
                protocol_obj = st.session_state.get("bio_parsed_obj")
                if protocol_obj and protocol_obj.get("animals"): st.success(f"Распознано проб / животных: **{len(protocol_obj['animals'])}**.")
                elif protocol_obj is not None: st.warning("Не удалось извлечь показатели — проверьте скан или используйте обезличенную форму.")
        else:
            st.caption("ℹ️ *Прежний контрольный протокол с реквизитами хозяйства заменён на обезличенную форму ручного ввода; пример и JSON Schema находятся в блоке API-спецификации.*")
            protocol_obj = render_anonymized_manual_or_api_form(stage_obj, ANALYTE_FULL_NAMES)

        if protocol_obj and protocol_obj.get("animals"):
            grp_ok, unconf_cnt, resolved_stg = render_protocol_verification_ui(protocol_obj, u_login)
            if resolved_stg and not stage_obj: stage_obj, tech_grp_label = resolved_stg, resolved_stg["legacy_biochem_key"]
            if st.button("🔬 ВЫПОЛНИТЬ КОМПЛЕКСНЫЙ БИОХИМИЧЕСКИЙ И КОРМОВОЙ АНАЛИЗ", type="primary", disabled=(not grp_ok), use_container_width=True):
                if unconf_cnt > 0: _log_c3_audit("calc_with_unconfirmed", {"user": u_login, "unconfirmed_count": unconf_cnt, "protocol_id": (protocol_obj.get("metadata") or {}).get("protocol_id")})
                st.session_state["biochem_last_res"] = execute_core_engine_safe(cfg, run_engine_fn, protocol_obj)
                st.session_state["biochem_last_proto"], st.session_state["biochem_last_unconf"] = protocol_obj, unconf_cnt

    # --- ШАГ 3: РЕЗУЛЬТАТЫ, РАЗБИВКА ПО ТЕХНОЛОГИЧЕСКИМ ГРУППАМ И ДИФФЕРЕНЦИАЛЬНЫЙ ВЕРДИКТ ---
    if "biochem_last_res" in st.session_state:
        res = st.session_state["biochem_last_res"]
        animals_res = res.get("animals", [])
        avail_groups = sorted(list({a.get("group_code", "UNKNOWN") for a in animals_res}))

        st.markdown("<hr class='block-sep'>", unsafe_allow_html=True)
        st.subheader("3️⃣ Экспертное заключение, дифференциальный вердикт и коррекция рациона")
        _u_cnt = int(st.session_state.get("biochem_last_unconf") or 0)
        if _u_cnt > 0:
            st.warning(f"⚠️ **Внимание:** расчёт выполнен с **{_u_cnt}** неподтверждёнными ячейками; интерпретация может быть неточной.")
        grp_filter_sel = st.multiselect("Фильтр по распознанным группам животных в протоколе:", avail_groups, default=avail_groups) if len(avail_groups) > 1 else avail_groups
        filt_animals = [a for a in animals_res if a.get("group_code") in grp_filter_sel]
        tot_an = max(1, len(filt_animals))

        # Пересчёт сводки паттернов с учётом выбранного фильтра групп и статуса
        pat_counter: Dict[tuple, int] = {}
        for a_rec in filt_animals:
            for c_code in a_rec.get("confirmed", []):
                pat_counter[(c_code, "CONFIRMED")] = pat_counter.get((c_code, "CONFIRMED"), 0) + 1
            for h_code in a_rec.get("high_risk", []):
                pat_counter[(h_code, "HIGH_RISK")] = pat_counter.get((h_code, "HIGH_RISK"), 0) + 1
            for s_code in a_rec.get("suspected", []):
                pat_counter[(s_code, "SUSPECTED")] = pat_counter.get((s_code, "SUSPECTED"), 0) + 1

        allowed_statuses = {"CONFIRMED", "HIGH_RISK", "SUSPECTED"}
        if status_filter.startswith("Только подтверждённые"):
            allowed_statuses = {"CONFIRMED"}
        elif status_filter.startswith("Подтверждённые и каскадные"):
            allowed_statuses = {"CONFIRMED", "HIGH_RISK"}

        filtered_pats = {k: v for k, v in pat_counter.items() if k[1] in allowed_statuses}

        proto_raw = st.session_state.get("biochem_last_proto", {})
        expert_rep = build_expert_biochem_report(proto_raw.get("animals", []))

        if expert_rep["group_tables"] and has_access("bio_block_syndrome_diag"):
            st.markdown("#### 📊 Сводные таблицы выявленных отклонений по технологическим группам")
            g_cols = st.columns(min(2, len(expert_rep["group_tables"])))
            for idx_g, (g_title, g_df) in enumerate(expert_rep["group_tables"].items()):
                with g_cols[idx_g % len(g_cols)]:
                    st.markdown(f"**Группа: {g_title}**")
                    if not g_df.empty:
                        _render_bio_table(g_df)
                    else:
                        st.info("Отклонений от референсных норм не выявлено.")

        if any(expert_rep["individual_narratives"].values()) and has_access("bio_block_diff_diag"):
            st.markdown("#### 🐄 Индивидуальное клинико-патогенетическое заключение по животным")
            for g_title, lines in expert_rep["individual_narratives"].items():
                if lines:
                    items_html = "".join(f"<li style='margin-bottom:5px;'>{ln};</li>" for ln in lines)
                    st.markdown(
                        f"<div style='background:#ffffff; border:1px solid #cbd5e1; border-left:5px solid #16a34a; border-radius:8px; padding:12px 16px; margin-bottom:10px;'>"
                        f"<b>У группы «{g_title}» выявленные изменения могут характеризовать развитие:</b>"
                        f"<ul style='margin-top:6px; margin-bottom:0;'>{items_html}</ul></div>",
                        unsafe_allow_html=True,
                    )

        if not filtered_pats:
            st.success(
                f"✅ **По выбранным группам ({', '.join(grp_filter_sel) or 'все'}) алиментарные и метаболические синдромы не выявлены.**  \n"
                f"🩺 **Дифференциальный вывод:** кормовая причина исключается — руководствуйтесь рекомендациями по инфекционной/технологической диагностике (ПЦР, ИФА, микроклимат) в блоке 1."
            )
        else:
            pat_rows = []
            feed_fixes: List[str] = []
            for (p_code, st_lbl), cnt in sorted(filtered_pats.items(), key=lambda x: (-x[1], x[0])):
                pct_herd = round((cnt / tot_an) * 100.0, 1)
                p_meta = PATTERN_TITLES_RU.get(p_code, {"title": p_code, "feed_fix": "Скорректировать рацион по выявленному отклонению."})
                badge_cls = "bad" if st_lbl == "CONFIRMED" else ("warn" if st_lbl == "HIGH_RISK" else "ok")
                pat_rows.append({
                    "Выявленный метаболический синдром": f"<b>{p_meta['title']}</b><br><span style='font-size:0.8rem; color:#64748b;'>Код: {p_code}</span>",
                    "Уровень достоверности": _badge_bio(st_lbl, badge_cls),
                    "Охват поголовья": f"<b>{cnt} из {tot_an} ({pct_herd}%)</b>",
                    "Рекомендация по коррекции кормления": p_meta["feed_fix"],
                })
                if st_lbl in ("CONFIRMED", "HIGH_RISK") and p_meta["feed_fix"] not in feed_fixes:
                    feed_fixes.append(f"<b>[{p_meta['title']}]</b> {p_meta['feed_fix']}")

            _render_bio_table(pd.DataFrame(pat_rows))

            if feed_fixes:
                fix_html = "".join(f"<li style='margin-bottom:6px;'>{x}</li>" for x in feed_fixes)
                st.markdown(
                    f"<div class='rec-callout'><b>🎯 План адресной коррекции кормления по результатам биохимии крови:</b>"
                    f"<ul style='margin-top:6px; margin-bottom:0;'>{fix_html}</ul></div>",
                    unsafe_allow_html=True,
                )

            # Клинико-патогенетическое резюме системных связей (по методологии к.в.н., доц. С. В. Петровского)
            st.markdown(
                """
                <div style="background:#ffffff; border:1px solid #cbd5e1; border-left:5px solid #2563eb; border-radius:8px; padding:14px 18px; margin-top:12px; line-height:1.45;">
                    <div style="color:#1e3a8a; font-weight:700; margin-bottom:6px;">🔬 Системные патогенетические связи и план лабораторно-клинического контроля:</div>
                    <ul style="margin-top:0; margin-bottom:0; color:#1f2937; font-size:0.9rem;">
                        <li><b>Система «Корова — Плод — Телёнок»:</b> гепатодистрофия, нефропатия или ацидоз у стельной сухостойной коровы напрямую вызывают врождённый рахит, токсическую гепатодистрофию и дистрофию поджелудочной железы у новорождённого телёнка.</li>
                        <li><b>Вторичный дефицит витамина D:</b> при сочетанном поражении печени, поджелудочной железы и почек нарушается всасывание и гидроксилирование витамина D — традиционные инъекции витаминов и лизунцы не устраняют остеодистрофию без предварительной гепатопротекции и купирования ацидоза.</li>
                        <li><b>План дообследования (для исключения неалиментарных причин):</b> 1) ОАК (лейкоформула, СОЭ) для разграничения воспаления и дистрофии; 2) анализ мочи (билирубин, уробилиноген, белок, амилаза); 3) оценка упитанности, фронта кормления и поедаемости СВ; 4) для стельных сухостойных коров <b>запрещено</b> зондирование рубца (риск стресс-аборта) — контроль pH рубцового содержимого переносится на послеотёльный период.</li>
                    </ul>
                </div>
                """,
                unsafe_allow_html=True,
            )

        if has_access("bio_block_diff_diag"):
            with st.expander("📋 Индивидуальный разбор по каждому животному с номерами (Full Report)", expanded=True):
                an_rows = []
                for a_item in filt_animals:
                    conf_ru = [PATTERN_TITLES_RU.get(c, {}).get("title", c) for c in a_item.get("confirmed", [])]
                    susp_ru = [PATTERN_TITLES_RU.get(c, {}).get("title", c) for c in a_item.get("suspected", [])]
                    hr_ru = [PATTERN_TITLES_RU.get(c, {}).get("title", c) for c in a_item.get("high_risk", [])]
                    an_rows.append({
                        "Животное (№)": a_item.get("animal_id"),
                        "Технологическая группа": a_item.get("group_code"),
                        "Подтверждённые синдромы (CONFIRMED)": "; ".join(conf_ru) or "Норма",
                        "Вероятные синдромы (SUSPECTED)": "; ".join(susp_ru) or "—",
                        "Каскадные риски (HIGH_RISK)": "; ".join(hr_ru) or "—",
                        "Преаналитика": a_item.get("animal_data_confidence", "VALID"),
                    })
                _render_bio_table(pd.DataFrame(an_rows))

        det_titles = [PATTERN_TITLES_RU.get(k[0], {}).get("title", k[0]) for k in filtered_pats]
        if has_access("bio_block_doubt_matrix"):
            from kb_engine.doubt_matrix_engine import render_doubt_matrix_panel
            render_doubt_matrix_panel(protocol_obj, tech_grp_label, det_titles, str((st.session_state.get("current_user") or {}).get("login", "vet_specialist")))
            render_exclusion_rules_panel(protocol_obj, tech_grp_label, stage_obj["abbr"] if stage_obj else "")
        st.caption("🔗 *Связанные модули платформы (по выявленным сигналам): Рационы и аудит КРС / ИФА и ПЦР-диагностика.*")
        if has_access("bio_block_expert_cases"):
            sim_cases = find_similar_kb_cases(det_titles, top_k=3)
            if sim_cases:
                with st.expander(f"📚 Аналогичные клинические случаи из базы прецедентов РБ ({len(sim_cases)} совпадений)", expanded=False):
                    for sc in sim_cases:
                        st.markdown(f"• **Хозяйство:** {sc.get('farm', 'МТФ РБ')} ({sc.get('date', '—')}) — {', '.join(sc.get('expert_patterns', []) or [str(sc.get('expert_conclusion', ''))[:140]])}")

            from pilot_kb_lab import render_rag_knowledge_box
            render_rag_knowledge_box(det_titles or [tech_grp_label], "🔬 Научное обоснование из базы знаний knowledge_core/")

        if has_access("bio_block_bmdb_ref"):
            with st.expander("🧬 Справочник метаболомных эталонов крови КРС (BMDB — Foroutan et al., 2020)", expanded=False):
                _render_bio_table(pd.DataFrame([
                    {"Метаболит BMDB": "Глюкоза (BMDB0000122)", "Референс сыворотки КРС": "3,29–4,07 ммоль/л", "Клинико-метаболическое значение": "Энергетический субстрат ЦНС и лактогенеза; падение < 2,8 мМ — маркер энергодефицита"},
                    {"Метаболит BMDB": "3-Гидроксибутират / BHB (BMDB0000357)", "Референс сыворотки КРС": "0,25–1,20 (до 2,11) ммоль/л", "Клинико-метаболическое значение": "Главный кетон; > 1,2 мМ — субклинический кетоз, > 3,0 мМ — клинический кетоз"},
                    {"Метаболит BMDB": "L-Лизин / L-Метионин (ICP/LC-MS)", "Референс сыворотки КРС": "Lys 58–92 | Met 22–52 мкмоль/л", "Клинико-метаболическое значение": "Лимитирующие аминокислоты синтеза молочного белка и ЛПОНП печени"},
                    {"Метаболит BMDB": "Холин / Бетаин (BMDB0000097 / 0000043)", "Референс сыворотки КРС": "Холин 4–5 | Бетаин 14–26 мкмоль/л", "Клинико-метаболическое значение": "Липотропные факторы экспорта триглицеридов из гепатоцитов (профилактика жирной печени)"},
                ]))

        if has_access("bio_func_ration_bridge") and filtered_pats:
            st.session_state["biochem_to_ration_bridge"] = {
                "group": tech_grp_label,
                "syndromes": [k[0] for k in filtered_pats],
                "fixes": feed_fixes,
            }
            st.info("🔗 Выявленные метаболические синдромы и рекомендации по адресной коррекции кормления автоматически переданы в модуль **«🌾 Рационы КРС»**.")

        if has_access("bio_func_export"):
            rep_txt = (
                f"ПРОТОКОЛ БИОХИМИЧЕСКОГО И КОРМОВОГО АНАЛИЗА КРОВИ КРС\n"
                f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')} | Группа: {tech_grp_label} | Проанализировано голов: {tot_an}\n"
                f"====================================================================\n"
                f"Выявленные синдромы:\n" + ("\n".join(f"- {t}" for t in det_titles) or "- Метаболических нарушений не выявлено") + "\n\n"
                f"План коррекции рациона:\n" + ("\n".join(re.sub(r'<[^>]+>', '', x) for x in feed_fixes) or "- Поддержание текущего рациона")
            )
            ex1, ex2, ex3, ex4 = st.columns(4)
            ex1.download_button("📥 Скачать Word (.docx)", data=build_docx_bytes("Заключение по биохимии крови КРС", rep_txt), file_name="Biochem_Report.docx", use_container_width=True)
            ex2.download_button("📄 Скачать PDF (.pdf)", data=build_pdf_bytes("Заключение по биохимии крови КРС", rep_txt), file_name="Biochem_Report.pdf", mime="application/pdf", use_container_width=True)
            ex3.download_button("🖨️ Печать (HTML)", data=render_printable_html("Заключение по биохимии крови КРС", rep_txt).encode("utf-8"), file_name="Biochem_Report.html", mime="text/html", use_container_width=True)
            uname_b = st.session_state.get("auth_user", {}).get("username", "user")
            if ex4.button("📑 В Личный кабинет", key="bio_save_cab", use_container_width=True):
                save_client_report(uname_b, "Биохимия крови", f"Заключение по биохимии ({tech_grp_label})", html_content=render_printable_html("Заключение по биохимии крови КРС", rep_txt))
                st.success("✅ Отчёт сохранён в Личный кабинет!")
    st.divider()
    st.caption(format_lifecycle_legend_md())
