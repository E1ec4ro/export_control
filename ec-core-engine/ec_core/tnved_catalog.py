from __future__ import annotations

import os
import re
import sqlite3
from typing import Any

from .policy_store import resolve_data_dir

_DEFAULT_DB_PATH = str(resolve_data_dir() / "tnved_eaeu.db")

_STOP_QUERY_WORDS = frozenset({
    "для", "при", "под", "над", "без", "или", "как", "что", "это", "его", "их",
    "прочий", "прочие", "прочая", "прочее", "оборудование", "оборудования", "оборудованию",
    "система", "системы", "устройство", "устройства", "материал", "материалы",
    "изделие", "изделия", "работа", "работы", "метод", "способ", "процесс",
    "анализ", "моделирование", "оптимизация", "регулирование", "управление",
    "исследование", "использование", "применение", "разработка", "часть",
    "элемент", "узел", "агрегат", "комплекс", "условия", "режим", "режимы",
    "уровень", "давление", "расход", "поток", "воды", "вода", "переменный",
    "the", "and", "for", "with", "from", "system", "device", "method", "study",
})

_QUERY_EXPANSIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bDX5\dD\b|\bSGCC\b|\bDC0[1-6]\b|\bS\d{3}GD\b", re.I),
     "прокат плоский оцинкованный нелегированная сталь"),
    (re.compile(r"\b08(?:Ю|ПС|КП)\b|\b(?:ВОСВ|ОСВ)\b|\bIF[- ]?стал|\bСт3\w*\b|\b20к\b", re.I),
     "прокат плоский нелегированная сталь холоднокатаный горячекатаный"),
    (re.compile(r"\b(?:09Г2С|17Г1С(?:-У)?|10ХСНД|65Г|40Х\w*|30ХГСА|12Х18Н\d+Т|Ст\s*80|СТ80|Fe-Si-B|5БДСР|Finemet|ГНКТ)\b", re.I),
     "прокат легированная сталь плоский трубы бесшовные"),
    (re.compile(r"\b\d{2}[ГХНМСТЮРБФДЦ]{1,4}\d{0,2}\b"),
     "прокат легированная сталь"),
    (re.compile(r"\b(?:ЧРП|ПЧ|АИН)\b|частотн\w*\s+(?:преобразоват|привод|регулирован)", re.I),
     "преобразователи статические частотные выпрямители инверторы"),
    (re.compile(r"\b(?:А4-\d+|АИР\d*|4А\d*|СДН|электродвигател\w*|асинхрон\w+\s+двигател\w*)\b", re.I),
     "двигатели электрические переменного тока многофазные 8501"),
    (re.compile(r"\bпервичн\w*\s+двигател\w*", re.I),
     "турбины паровые газовые двигатели электрические силовые установки 8406 8411 8501"),
    (re.compile(r"\b(?:(?:статор|ротор|обмотк\w*)\s+генератор\w*|турбогенератор\w*|синхронн\w+\s+генератор\w*)\b", re.I),
     "генераторы электрические переменного тока части двигателей 8501 8503"),
    (re.compile(r"\bнасос\w*(?!\w)|(?<!\w)\bНА\b(?=.{0,40}(?:насос|резервуар|водоснаб|подач))", re.I),
     "насосы жидкостные центробежные 8413"),
    (re.compile(r"\bзумпф\w*", re.I),
     "резервуары цистерны баки емкости черных металлов 7309 7310 3925"),
    (re.compile(r"\b(?:светодиод\w*|LED)\b", re.I),
     "светодиоды полупроводниковые LED"),
    (re.compile(r"\b(?:фотодиод\w*|фотоэлемент\w*)\b", re.I),
     "фоточувствительные полупроводниковые приборы фотодиоды"),
    (re.compile(r"\b(?:диод\w*|Шоттки|варикап\w*|стабилитрон\w*|тиристор\w*|IGBT|MOSFET)\b", re.I),
     "диоды полупроводниковые транзисторы тиристоры"),
    (re.compile(r"\bSiC\b|карбид\w*\s+кремни", re.I),
     "кремний карбид кремния полупроводниковая пластина подложка порошок"),
    (re.compile(r"\b(?:трубопровод\w*|коллектор\w*|труб[аеыу]?|ГНКТ)\b", re.I),
     "трубы бесшовные стальные металлические арматура трубопроводная 7304 7306"),
    (re.compile(
        r"(?:\bшин[аеуы]?\b(?=.{0,60}(?:сг|электростанц|генератор|кру|ру\b|подстанц|трансформатор|напряжен|ток|электроснаб))|"
        r"(?:сг|электростанц|подстанц|генератор|кру|ру\b|напряжен|электрическ\w*|сборн\w*|распределительн\w*).{0,40}\bшин[аеуы]?\b)",
        re.I,
    ),
     "аппаратура электрическая распределительные щиты проводники 8535 8537 7407 7604"),
    (re.compile(r"\bСРК\b|сталеразливочн\w*\s+ковш", re.I),
     "ковш литейный разливочный сталеразливочный металлургический 8454 845420"),
    (re.compile(r"\bПК\b|промежуточн\w*\s+ковш", re.I),
     "ковш литейный промежуточный разливочный металлургический части конвертеров 8454 845490"),
    (re.compile(r"разливочн\w*\s+стакан|стакан-дозатор|погружн\w*\s+стакан|защитн\w*\s+труб", re.I),
     "огнеупорные керамические изделия стакан труба защитная металлургия"),
    (re.compile(r"\bМНЛЗ\b|непрерывн\w*\s+разливк\w*\s+стал", re.I),
     "машина литейная непрерывного литья заготовок металлургия"),
    (re.compile(r"\bшибер\w*|шиберн\w*\s+затвор", re.I),
     "арматура запорная клапан затвор шиберный"),
    (re.compile(r"\b(?:резервуар|бак)[\w\-]*накопител\w*|\bрезервуар\w*\s+(?:вод|оборотн)", re.I),
     "резервуары цистерны баки емкости черных металлов пластмасс 7309 7310 3925"),
    (re.compile(r"\bаргон\w*", re.I),
     "газы инертные аргон 280421"),
    (re.compile(r"\bазот\w*", re.I),
     "азот неметаллы газы 280430"),
    (re.compile(r"жидк\w*\s+стал\w*", re.I),
     "сталь нелегированная полуфабрикаты слитки 7206 7207"),
    (re.compile(r"\b(?:феррозонд\w*|магнетометр\w*|магнитометр\w*|fluxgate)\b", re.I),
     "приборы геофизические магнитометры измерения 9015 9030"),
    (re.compile(r"\b(?:дроссел\w*|катушк\w*\s+индуктив\w*|choke)\b", re.I),
     "катушки индуктивности дроссели трансформаторы 8504"),
]


def _get_db_path(db_path: str | None = None) -> str:
    if db_path:
        return db_path
    env_db = os.getenv("TNVED_DB_PATH", "").strip()
    if env_db:
        return env_db
    env_dir = os.getenv("EC_POLICY_DATA_DIR", "").strip()
    if env_dir:
        return str(resolve_data_dir() / "tnved_eaeu.db")
    if os.path.exists(_DEFAULT_DB_PATH):
        return _DEFAULT_DB_PATH
    return str(resolve_data_dir() / "tnved_eaeu.db")


def _fts_token(stem: str) -> str:
    if len(stem) >= 4:
        return f'"{stem}"*'
    return f'"{stem}"'


def _word_matches_hay(stem: str, hay: str) -> bool:
    if len(stem) >= 4:
        return bool(re.search(r'(?<!\w)' + re.escape(stem), hay))
    return bool(re.search(r'(?<!\w)' + re.escape(stem) + r'[а-яёa-z]{0,2}(?!\w)', hay))


_SPECIALIZED_CHAPTER_RULES: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    (tuple(f"{i:02d}" for i in range(1, 25)), (
        "пищев", "сельскохоз", "растен", "зерн", "рыбн", "мясн", "молочн", "напитк",
        "животн", "птицевод", "урожа", "посевн", "кормов", "сахарн", "табак", "винодел",
    )),
    (("25",), ("солян", "цемент", "извест", "гипс", "щебен", "кварц", "песок", "глин", "минерал", "мрамор", "гранит", "карьер")),
    (("26",), ("рудн", "концентрат", "шлак", "зольн", "окатыш", "агломерат", "обогащ")),
    (("27",), ("нефт", "угол", "кокс", "бензин", "керосин", "дизел", "мазут", "битум", "топлив", "энергет", "электростанц", "метан", "электроэнерг", "газообраз")),
    (("28",), ("химич", "газов", "инертн", "аргон", "азотн", "кислород", "водород", "хлор", "фтор", "аммиак", "кислот", "щелоч", "оксид", "гидроксид", "карбид", "нитрид", "силицид", "борид", "сульфат", "фосфат", "нитрат", "кремн", "уран", "тори", "редкоземел", "олеум", "sic")),
    (("29",), ("органическ", "углеводород", "алкан", "алкен", "спирт", "бензол", "толуол", "ацетон", "фенол", "формальдегид", "эфирн", "мономер", "амин", "амид", "кетон", "гидразин", "метан", "этилен", "силан", "хладон", "фреон")),
    (("30",), ("фармац", "лекарств", "препарат", "контрацеп", "гормон", "медицинск", "антибиотик", "вакцин", "клиническ", "терапевт")),
    (("31",), ("удобрен", "карбамид", "мочевин", "селитр", "суперфосфат", "агрохим")),
    (("32",), ("краск", "красит", "пигмент", "лакокрасоч", "эмал", "грунтовк", "чернил", "тониров", "покрыт")),
    (("33",), ("парфюм", "космет", "эфирн", "шампун", "дезодорант")),
    (("34",), ("моюще", "смазк", "смазочн", "поверхностно-актив", "восков", "стеарин")),
    (("35",), ("клеящ", "адгезив", "желатин", "фермент", "энзим", "казеин")),
    (("36",), ("взрыв", "пиротехн", "порох", "детонатор", "октоген", "гексоген", "тротил", "petn", "rdx", "hmx")),
    (("37",), ("фотопленк", "фотопластин", "фоторезист", "фотохим", "кинопленк")),
    (("39",), ("пластмасс", "полимер", "полиэтилен", "полипропилен", "пвх", "полистирол", "полиамид", "поликарбонат", "эпоксид", "фторопласт", "тефлон", "композит")),
    (("40",), ("резин", "каучук", "эластомер", "вулканиз", "автошин", "покрышк", "протектор", "эбонит", "пневматическ")),
    (("41", "42", "43"), ("кожев", "мехов", "пушн", "дублен", "контейнер", "галантере", "чемодан")),
    (("44", "45", "46"), ("древесин", "лесоматериал", "пиломатериал", "деревян", "фанер", "брус", "доск", "шпон", "опилк", "стружк", "пробков", "плетен", "шоре", "березов", "соснов", "дубов")),
    (("47", "48", "49"), ("целлюлоз", "макулатур", "бумаг", "бумажн", "картон", "полиграф", "типограф", "книг", "печат")),
    (tuple(f"{i:02d}" for i in range(50, 68)), (
        "шерст", "пряж", "ткан", "волокн", "текстил", "одежд", "обув", "мешк", "мешок",
        "хлопок", "трикотаж", "неткан", "войлок", "канат", "веревк", "корд", "арамид", "кевлар", "углеволокн",
    )),
    (("68",), ("камен", "бетон", "цемент", "асбест", "слюд", "абразив", "шлифовал", "графит", "углерод")),
    (("70",), ("стекл", "стекловолокн", "стеклопласт", "оптич", "кварцев", "зеркал")),
    (("71",), ("золот", "серебр", "платин", "паллади", "родий", "ириди", "рутени", "драгоцен", "ювелир", "алмаз")),
    (("86",), ("железнодорож", "вагон", "локомотив", "рельс", "трамва", "тепловоз", "электровоз", "подвижн")),
    (("87",), ("автомобил", "трактор", "грузовик", "мотоцикл", "шасси", "подвеск", "прицеп", "кузов", "колесн", "транспортн", "стартер")),
    (("88",), ("самолет", "вертолет", "авиац", "авиадвигател", "бпла", "беспилот", "космич", "спутник", "ракет", "летательн")),
    (("89",), ("судн", "корабл", "катер", "лодк", "танкер", "ледокол", "судостро", "плавуч", "морск", "речн")),
    (("91",), ("хронометр", "будильник", "часовой", "наручн")),
    (("92",), ("музыкальн", "пиано", "роял", "скрипк", "гитар", "оркестр")),
    (("93",), ("оружи", "боеприпас", "патрон", "снаряд", "винтовк", "артиллер")),
    (("94",), ("мебел", "кресл", "шкаф", "диван", "кроват", "матрац", "светильник", "люстр", "прожектор", "осветительн")),
    (("95",), ("игруш", "спортивн", "инвентар", "тренажер", "велосипед")),
    (("96",), ("щетк", "карандаш", "авторучк", "зажигалк", "пуговиц", "застежк", "термос")),
    (("74",), ("медь", "меди", "медн", "латун", "бронз")),
    (("75",), ("никел", "хромоникел", "инконел")),
    (("76",), ("алюмин", "alumin", "силумин", "дюрал", "амг6", "амг5", "амг3", "амг2", "д16")),
    (("78",), ("свинц", "свинец")),
    (("79",), ("цинка", "цинком", "цинку", "цинке", "цинков")),
    (("80",), ("олов",)),
    (("81",), ("титан", "titanium", "вольфрам", "tungsten", "молибден", "магний", "магния", "магниев", "берилл", "beryllium", "циркон", "гафн", "ниоби", "тантал", "кобальт", "редкоземел")),
    (("97",), ("живопис", "скульптур", "антиквар", "пастел", "холст", "музе", "худож")),
]

_CHAPTER_TRIGGER_MAP: dict[str, tuple[str, ...]] = {
    ch: trigs for chs, trigs in _SPECIALIZED_CHAPTER_RULES for ch in chs
}
CORE_INDUSTRIAL_CHAPTERS: frozenset[str] = frozenset(
    {"72", "73", "82", "83", "84", "85", "90"}
)

_OFFDOMAIN_PHRASES = (
    ("спальными местами", "спальн"),
    ("железнодорожн", "железнодорож"),
    ("почтовые или багажные", "багаж"),
    ("водотрубн", "водотруб"),
    ("радиоактивн", "радиоактив"),
    ("консервн", "консерв"),
    ("защиты растений", "растен"),
    ("кондиционирован", "кондицион"),
    ("картины", "живопис"),
    ("шерсть", "шерст"),
    ("контрацептив", "контрацеп"),
    ("гормонов или спермицидов", "гормон"),
    ("материалы кордные", "корд"),
    ("гражданских воздушных судов", "воздушн"),
    ("печатных плат", "печатн"),
    ("цифровые камеры", "камер"),
    ("передающими трубками", "передающ"),
    ("телевизионн", "телевиз"),
    ("грузоподъемностью", "грузоподъемн"),
    ("пакетировочные для лома", "пакетир"),
    ("горюче-смазочных материалов", "горюче-смазоч"),
    ("на заправочных станциях или в гаражах", "заправочн"),
    ("барабаны для канатов", "барабан"),
)


def _has_word_trigger(triggers: tuple[str, ...], text_cf: str) -> bool:
    if not text_cf:
        return False
    for trig in triggers:
        if re.search(r"(?<!\w)" + re.escape(trig), text_cf):
            return True
    return False


def is_offdomain_tnved_node(node: dict[str, Any], entity_text: str, full_text: str) -> bool:
    code = str(node.get("code") or "")
    ch2 = code[:2]
    desc_cf = str(node.get("short_name") or node.get("description") or "").casefold().replace("ё", "е")
    ctx_cf = f"{entity_text} {full_text}".casefold().replace("ё", "е")

    if ch2 in _CHAPTER_TRIGGER_MAP:
        if not _has_word_trigger(_CHAPTER_TRIGGER_MAP[ch2], ctx_cf):
            return True

    for phrase_sub, query_stem in _OFFDOMAIN_PHRASES:
        if phrase_sub in desc_cf and not _has_word_trigger((query_stem,), ctx_cf):
            return True

    if (
        re.search(r"(?<!\w)(?:порошк\w*|хлопь\w*|опилк\w*)", desc_cf)
        and not re.search(r"(?<!\w)(?:необработан\w*|слитк\w*|катод\w*|чушк\w*|проволок\w*|лист\w*|плит\w*|лент\w*)", desc_cf)
    ):
        if not re.search(r"(?<!\w)(?:порош\w*|пудр\w*|гранул\w*|дисперс\w*|хлопь\w*)", ctx_cf):
            return True

    if ch2 == "69" or re.search(r"(?<!\w)керамическ\w*", desc_cf):
        is_refract_steel = ch2 == "69" and code.startswith("6903") and re.search(
            r"(?<!\w)(?:ковш\w*|мнлз|разливк\w*|сталеразлив\w*|жидк\w+\s+стал\w*|металлург\w*|огнеупор\w*|футеров\w*|шамот\w*)",
            ctx_cf,
        )
        if not is_refract_steel and not re.search(
            r"(?<!\w)(?:керамик\w*|керамич\w*|фарфор\w*|фаянс\w*|глин\w*|шамот\w*|огнеупор\w*)", ctx_cf
        ):
            return True

    if re.search(r"(?<!\w)(?:кордн\w*|полиэфирн\w*\s+нит\w*|текстильн\w*)", desc_cf):
        if not re.search(r"(?<!\w)(?:корд\w*|покрышк\w*|автошин\w*|полиэфир\w*|текстил\w*|нит[ией]\w*)", ctx_cf):
            return True

    if ch2 == "87" or code.startswith("8511"):
        if not re.search(
            r"(?<!\w)(?:автомобил\w*|трактор\w*|шасси|подвеск\w*|мотоцикл\w*|прицеп\w*|двс|"
            r"двигател\w*\s+внутреннего\s+сгорания|автотранспорт\w*|кузов\w*|колесн\w*|стартер\w*)",
            ctx_cf,
        ):
            return True

    if code.startswith("7324"):
        if not re.search(r"(?<!\w)(?:сантех\w*|умывальн\w*|раковин\w*|ванн\w*|унитаз\w*|душев\w*)", ctx_cf):
            return True
    if code.startswith("4017"):
        if not re.search(r"(?<!\w)(?:эбонит\w*|резин\w*|каучук\w*|эластомер\w*)", ctx_cf):
            return True

    if code.startswith("8481"):
        valves_target = (entity_text or full_text or "").casefold().replace("ё", "е")
        if not re.search(
            r"(?<!\w)(?:арматур\w*|клапан\w*|вентил\w*|задвиж\w*|кран\w*|затвор\w*|шибер\w*|редуктор\w*\s+давлен\w*)",
            valves_target,
        ):
            return True

    if code.startswith("8479") and (
        "для обработки металлов" in desc_cf or "намотки электропровода" in desc_cf or "машин" in desc_cf
    ):
        ent_cf = str(entity_text or "").casefold().replace("ё", "е")
        is_electronic_passive = bool(re.search(
            r"(?<!\w)(?:choke|дроссел\w*|катушк\w*|феррозонд\w*|fluxgate|конденсатор\w*|driver|драйвер\w*)",
            ent_cf,
        ))
        has_machinery = bool(re.search(
            r"(?<!\w)(?:станок|станк\w+|намоточн\w+\s+машин\w*|машин\w+\s+для\s+обработк\w+\s+металл\w*|производственн\w+\s+лини\w*)",
            ctx_cf,
        ))
        if is_electronic_passive and not has_machinery:
            return True

    if code.startswith("8486"):
        if not re.search(
            r"(?<!\w)(?:эпитакс\w*|литограф\w*|фотолитограф\w*|травлен\w+|ионн\w+\s+имплант\w*|"
            r"выращиван\w+\s+(?:монокристалл\w*|слитк\w*)|установк\w+\s+для\s+производств\w+\s+полупроводник\w*|"
            r"wafer\s+fab|semiconductor\s+manufacturing)",
            ctx_cf,
        ):
            return True

    if code[:4] in {f"84{n}" for n in range(56, 67)}:
        if not re.search(
            r"(?<!\w)(?:станок|станк\w+|чпу|cnc|токарн\w+|фрезерн\w+|сверлильн\w+\s+стан\w*|"
            r"шлифовал\w+\s+стан\w*|обрабатывающ\w+\s+центр\w*|металлорежущ\w*|станкостроен\w*|"
            r"machine\s+tool[s]?)",
            ctx_cf,
        ):
            return True

    if code.startswith("8455"):
        if not re.search(
            r"(?<!\w)(?:прокатн\w+\s+(?:стан\w*|вал\w*|клет\w*)|металлопрокатн\w*|листопрокатн\w*|"
            r"сортопрокатн\w*|вальцов\w*|стан\w*\s+прокат\w*|rolling\s+mill\w*)",
            ctx_cf,
        ):
            return True

    if code.startswith("8404") or re.search(r"(?<!\w)(?:пароводян\w*|паровых\s+силовых\s+установок)", desc_cf):
        if not re.search(
            r"(?<!\w)(?:пароводян\w*|паросилов\w*|парогенератор\w*|парово\w+\s+(?:турбин\w*|котел|котл\w+)|"
            r"котлоагрегат\w*|котельн\w*|steam\s+condenser\w*)",
            ctx_cf,
        ):
            return True

    if code.startswith("8405"):
        if not re.search(
            r"(?<!\w)(?:газогенератор\w*|водян\w+\s+газ\w*|генераторн\w+\s+газ\w*|ацетилен\w*|"
            r"газификатор\w*|gas\s+generator\w*)",
            ctx_cf,
        ):
            return True

    if code.startswith("9405"):
        ent_cf = str(entity_text or "").casefold().replace("ё", "е")
        if re.search(
            r"(?<!\w)(?:led[- ]?(?:драйвер\w*|driver\w*)|драйвер\w*|светодиод\w*)",
            ent_cf,
        ) and not re.search(
            r"(?<!\w)(?:светильник\w*|люстр\w*|прожектор\w*|лампоч\w*|осветительн\w*|luminaire\w*)",
            ent_cf,
        ):
            return True

    if code.startswith("392340") or (
        code.startswith("3923") and re.search(r"(?<!\w)(?:катушк\w*|шпул\w*|бобин\w*)", desc_cf)
    ):
        if not re.search(
            r"(?<!\w)(?:упаковк\w*|тар[аыу]\w*|текстил\w*|прядил\w*|ткацк\w*|пленк\w+\s+на\s+бобин\w*|"
            r"пластмассов\w+\s+(?:катуш\w*|шпул\w*|бобин\w*))",
            ctx_cf,
        ):
            return True

    if code.startswith("8413"):
        pump_target = (entity_text or full_text or "").casefold().replace("ё", "е")
        if not re.search(
            r"(?<!\w)(?:насос\w*|помп\w*|pump\w*|подъемник\w*|гидронасос\w*|электронасос\w*)",
            pump_target,
        ):
            return True

    full_cf = str(node.get("full_name") or "").casefold().replace("ё", "е")

    if (
        code.startswith(("841210", "84111", "84112"))
        or re.search(r"(?<!\w)(?:двигател\w*\s+реактивн|турбореактив\w*|турбовинтов\w*)", desc_cf)
    ):
        if not re.search(
            r"(?<!\w)(?:реактивн\w+\s+двигател\w*|турбореактив\w*|турбовинтов\w*|прямоточн\w*|ракетн\w*|авиадвигател\w*|жрд)",
            ctx_cf,
        ):
            return True
    if code.startswith("8412") and re.search(r"(?<!\w)(?:электродвигател\w*|асинхрон\w*|синхрон\w*)", str(entity_text or "").casefold()):
        return True

    if code.startswith("8515") or re.search(r"(?<!\w)(?:для\s+ручной\s+сварки|дуговой\s+сварки|пайки\s+или\s+сварки)", full_cf):
        if not re.search(r"(?<!\w)(?:сварк\w*|сварочн\w*|пайк\w*|паяльн\w*|напылен\w*|покрытыми\s+электродами)", ctx_cf):
            return True

    if code.startswith("8477"):
        if not re.search(
            r"(?<!\w)(?:резин\w*|пластмасс\w*|эластомер\w*|вулканизац\w*|экструдер\w*|экструз\w*|автошин\w*|покрышк\w*|пневматическ\w*\s+шин\w*)",
            ctx_cf,
        ):
            return True
    if (
        re.search(r"(?<!\w)(?:пневматическ\w*\s+шин\w*|восстановления\s+шин)", desc_cf)
        or code.startswith(("4006", "4011", "4012", "4013"))
    ):
        is_busbar = bool(re.search(
            r"(?<!\w)(?:электрическ\w*\s+шин\w*|сборн\w*\s+шин\w*|шин\w+\s+(?:сг|ру|кру|тэц|грэс|подстанц|генератор|напряжен))",
            ctx_cf,
        ))
        has_tire = bool(re.search(
            r"(?<!\w)(?:автошин\w*|покрышк\w*|протектор\w*|пневматическ\w*\s+шин\w*|вулканизац\w*|резин\w*|каучук\w*)",
            ctx_cf,
        ))
        if is_busbar or not has_tire:
            return True

    if "авиационных двигателей" in desc_cf:
        if not re.search(r"(?<!\w)(?:авиационн\w*\s+двигател\w*|авиадвигател\w*|самолет\w*|авиац\w*)", ctx_cf):
            return True
    _nonferrous_metal_re = {
        "74": r"(?<!\w)(?:медь|меди|медью|медн\w*|латун\w*|бронз\w*)",
        "75": r"(?<!\w)(?:никел\w*|хромоникел\w*|инконел\w*)",
        "76": r"(?<!\w)(?:алюмин\w*|alumin(?:i)?um|силумин\w*|дюрал\w*|амг\d*|д16\w*)",
        "78": r"(?<!\w)(?:свинц\w*|свинец)",
        "79": r"(?<!\w)цинк\w*",
        "80": r"(?<!\w)олов\w*",
        "81": r"(?<!\w)(?:титан\w*|titanium|вольфрам\w*|tungsten|молибден\w*|магни[йяюе]\w*|берилл\w*|beryllium|циркон\w*|гафн\w*|ниоби\w*|тантал\w*|кобальт\w*|редкоземел\w*)",
    }
    if ch2 in _nonferrous_metal_re and not re.search(_nonferrous_metal_re[ch2], ctx_cf):
        return True
    if code.startswith("7218") and not re.search(r"(?<!\w)(?:стал[ьиею]\w*|слитк\w*|нержав\w*|коррозионностойк\w*)", ctx_cf):
        return True
    if "быстрорежущ" in desc_cf:
        if not re.search(r"(?<!\w)(?:быстрореж\w*|р6м5\w*|р18\b|р9\b|high[-\s]?speed\s+steel|hss|фрез\w*|сверл\w*|резец|резц\w*)", ctx_cf):
            return True
    if re.search(r"(?<!\w)прокат\s+плоск", desc_cf):
        ent_cf = str(entity_text or "").casefold().replace("ё", "е")
        if re.search(r"(?<!\w)(?:жидк\w+\s+стал\w*|поток\w*\s+(?:жидк\w+\s+)?стал\w*|расплав\w*|стру[яиюей])", ent_cf):
            return True
        if not re.search(
            r"(?<!\w)(?:прокат\w*|лист\w*|рулон\w*|полос[аыу]\w*|лент[аыу]\w*|штрипс\w*|"
            r"металлопрокат\w*|холоднокатан\w*|горячекатан\w*|оцинкован\w*|"
            r"dx5\d|dc0\d|08ю|08пс|09г2с|17г1с|65г|10хснд|ст\s*3)",
            ctx_cf,
        ):
            return True
    if code.startswith("8506") and not re.search(r"(?<!\w)(?:батаре\w*|гальваническ\w*|элемент\w*\s+питани\w*|литиевы\w*\s+элемент\w*)", ctx_cf):
        return True

    if code.startswith("3808"):
        if not re.search(r"(?<!\w)(?:пестицид\w*|инсектицид\w*|гербицид\w*|фунгицид\w*|дезинфицирующ\w*|растен\w*)", ctx_cf):
            return True
    if re.search(r"(?<!\w)(?:антибиотик\w*|монензин\w*|streptomyces)", desc_cf):
        if not re.search(r"(?<!\w)(?:антибиотик\w*|монензин\w*|streptomyces|ферментац\w*)", ctx_cf):
            return True
    if code.startswith("3824"):
        ent_cf = str(entity_text or "").casefold().replace("ё", "е")
        is_mech_entity = bool(re.search(
            r"(?<!\w)(?:ковш\w*|труб\w*|стакан\w*|клапан\w*|насос\w*|двигател\w*|генератор\w*|манипулятор\w*|турбин\w*|электропривод\w*|мнлз)",
            ent_cf,
        ))
        has_chem_binder = bool(re.search(
            r"(?<!\w)(?:связующ\w*|стержнев\w*\s+смес\w*|литейных\s+форм\w*|флюс\w*|шлакообраз\w*|реагент\w*|препарат\w*|смол[аыу]\w*|раствор\w*|резист\w*|фторуглерод\w*|антифриз\w*|электролит\w*)",
            ctx_cf,
        ))
        if is_mech_entity or not has_chem_binder:
            return True

    if re.search(r"(?<!\w)(?:бурильн\w*|обсадн\w*|насосно-компрессорн\w*|нефтяных\s+или\s+газовых\s+скважин)", desc_cf):
        ent_cf = str(entity_text or "").casefold().replace("ё", "е")
        if re.search(r"(?<!\w)насос\w*(?:\s+агрегат|\s+станц|\s+оборудован)", ent_cf):
            return True
        if not re.search(r"(?<!\w)(?:бурен\w*|бурильн\w*|обсадн\w*|скважин\w*|нефтедобы\w*|газодобы\w*)", ctx_cf):
            return True

    if ch2 == "26" and len(code) >= 6:
        _ore_metal_map = (
            ("2601", r"железн\w*|магнетит\w*|гематит\w*"),
            ("2602", r"марганц\w*"),
            ("2603", r"медн\w*|медь\w*"),
            ("2604", r"никел\w*"),
            ("2605", r"кобальт\w*"),
            ("2606", r"алюмин\w*|боксит\w*"),
            ("2607", r"свинц\w*|свинцов\w*"),
            ("2608", r"цинк\w*"),
            ("2609", r"оловян\w*|олово"),
            ("2610", r"хром\w*"),
            ("2611", r"вольфрам\w*"),
            ("2612", r"уран\w*|тори\w*"),
            ("2613", r"молибден\w*"),
            ("2614", r"титан\w*|ильменит\w*|рутил\w*"),
            ("2615", r"ниоби\w*|тантал\w*|ванади\w*|циркон\w*"),
            ("2616", r"золот\w*|серебр\w*|платин\w*"),
            ("261710", r"сурьм\w*"),
        )
        for prefix, metal_pat in _ore_metal_map:
            if code.startswith(prefix) and not re.search(rf"(?<!\w)(?:{metal_pat})", ctx_cf):
                return True

    ent_only_cf = str(entity_text or "").casefold().replace("ё", "е")

    if code.startswith("8519") and not re.search(
        r"(?<!\w)(?:аудио|звукозапис\w*|звуковоспроизв\w*|проигрывател\w*|видеозапис\w*|плейер\w*|компакт-?диск\w*|cd-?плеер\w*|dvd)",
        ctx_cf,
    ):
        return True

    if code.startswith("8534") and not re.search(
        r"(?<!\w)(?:печатн\w+\s+плат\w*|печатн\w+\s+схем\w*|многослойн\w+\s+плат\w*|pcb|printed\s+circuit)",
        ctx_cf,
    ):
        return True

    if code.startswith(("854142", "854143")) and not re.search(
        r"(?<!\w)(?:солнечн\w+\s+(?:батаре\w*|элемент\w*|модул\w*)|фотоэлектрическ\w*|фотовольтаич\w*|photovoltaic|solar\s+cell\w*)",
        ctx_cf,
    ):
        return True

    if code.startswith("8428") and not re.search(
        r"(?<!\w)(?:лифт\w*|подъемник\w*|эскалатор\w*|конвейер\w*|тельфер\w*|лебедк\w*|elevator\w*|conveyor\w*|hoist\w*)",
        ctx_cf,
    ):
        return True

    if code.startswith("848350") and not re.search(
        r"(?<!\w)(?:маховик\w*|шкив\w*|ременн\w+\s+передач\w*|поликлинов\w*|flywheel\w*|pulley\w*)",
        ctx_cf,
    ):
        return True

    if code.startswith("841430") and not re.search(
        r"(?<!\w)(?:холодильн\w*|кондиционер\w*|рефрижератор\w*|фрион\w*|хладагент\w*|refrigerat\w*)",
        ctx_cf,
    ):
        return True

    if code.startswith("8406") and not re.search(
        r"(?<!\w)(?:паров\w+\s+турбин\w*|паросилов\w*|водян\w+\s+пар\w*|steam\s+turbine\w*)",
        ctx_cf,
    ):
        return True

    if ch2 == "74" and re.search(
        r"(?<!\w)(?:титан\w*|алюминид\w*|интерметаллид\w*|жаропрочн\w+\s+сплав\w*|алюмин\w*|никел\w*|стал[ьиею]\w*)",
        ent_only_cf,
    ) and not re.search(r"(?<!\w)(?:медь|меди|медью|медн\w*|латун\w*|бронз\w*)", ent_only_cf):
        return True

    if code.startswith("7607") and not re.search(r"(?<!\w)(?:фольг\w*|foil\w*)", ctx_cf):
        return True

    if code.startswith("8523") and not re.search(
        r"(?<!\w)(?:компакт-?диск\w*|оптическ\w+\s+носител\w*|носител\w*\s+информац\w*|флеш-?памят\w*|cd-?rom|dvd|blu-?ray)",
        ctx_cf,
    ):
        return True

    if code.startswith("8482") and not re.search(r"(?<!\w)(?:подшипник\w*|bearing\w*)", ctx_cf):
        return True

    if code.startswith("848340") and (
        re.search(r"(?<!\w)(?:датчик\w*\s+угловой\s+скорости|гироскоп\w*|акселерометр\w*|инс|бинс|бпла)\b", ent_only_cf)
        or not re.search(r"(?<!\w)(?:зубчат\w*|редуктор\w*|шестерн\w*|передач\w*|червячн\w*|gear\w*)", ctx_cf)
    ):
        return True

    if code.startswith("8501") and re.search(r"(?<!\w)генератор\w*", ent_only_cf) and not re.search(
        r"(?<!\w)(?:электродвигател\w*|синхронн\w*|асинхронн\w*|электрогенератор\w*|турбогенератор\w*|дизель-?генератор\w*)",
        ent_only_cf,
    ):
        if re.search(
            r"(?<!\w)(?:генератор\w*\s+(?:траектори\w*|сигнал\w*|импульс\w*|случайн\w*|частот\w*|текст\w*|код[ао]\w*|сетк\w*)|"
            r"алгоритм\w*\s+[^.\n]{0,80}генератор\w*|навигац\w*\s+[^.\n]{0,80}бпла|разработанн\w+\s+генератор\w*)",
            ctx_cf,
        ):
            return True

    if code.startswith("7313") and not re.search(
        r"(?<!\w)(?:колюч\w*|егоз[аыу]\w*|огражден\w*|забор\w*|barbed\s+wire|fencing)",
        ctx_cf,
    ):
        return True

    if code.startswith("8527") and not re.search(
        r"(?<!\w)(?:радиоприемн\w*|радиовещан\w*|магнитол\w*|автомагнитол\w*|radio\s+broadcast\w*|tuner\w*)",
        ctx_cf,
    ):
        return True

    if code.startswith("8452") and not re.search(
        r"(?<!\w)(?:швейн\w*|оверлок\w*|вышивальн\w*|стегальн\w*|sewing\s+machine\w*)",
        ctx_cf,
    ):
        return True

    if code.startswith("842482") and not re.search(
        r"(?<!\w)(?:сельск\w*\s+хозяйств\w*|трактор\w*|полив\w*|орошен\w*|опрыскивател\w*|садовод\w*|удобрен\w*|tractor\w*|irrigation|agricultur\w*)",
        ctx_cf,
    ):
        return True

    return False


def _connect(db_path: str | None = None) -> sqlite3.Connection | None:
    path = _get_db_path(db_path)
    if not os.path.exists(path):
        return None
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


_RU_INFLECTIONS = (
    "иями", "ями", "ами", "остью", "его", "ого", "ому", "ему", "ими", "ыми",
    "иях", "иям", "ах", "ях", "ам", "ям", "ов", "ев", "ей", "ой", "ий", "ый",
    "ая", "яя", "ое", "ее", "ую", "юю", "ых", "их", "ом", "ем", "ии", "ия",
    "ие", "ию", "ью", "ь", "а", "я", "о", "е", "и", "ы", "у", "ю", "й",
)

_RU_ADJ_ENDINGS_RE = re.compile(
    r"(?:ого|его|ому|ему|ими|ыми|ых|их|ый|ий|ой|ая|яя|ое|ее|ые|ие|ую|юю|ом|ем)$",
    re.I,
)


def _ru_stem(word: str) -> str:
    w = word.casefold().replace("ё", "е")
    if len(w) <= 3:
        return w
    if re.search(r"[а-я]", w):
        for suf in _RU_INFLECTIONS:
            if w.endswith(suf) and len(w) - len(suf) >= 4:
                return w[:-len(suf)]
        return w
    return w


def list_tnved_chapters(db_path: str | None = None) -> list[dict[str, str]]:
    con = _connect(db_path)
    if con is None:
        return []
    try:
        rows = con.execute(
            "SELECT code, short_name FROM tnved_nodes WHERE level = 2 ORDER BY code"
        ).fetchall()
        return [{"code": r["code"], "short_name": r["short_name"]} for r in rows]
    finally:
        con.close()


def infer_article_chapters_deterministic(
    text: str,
    *,
    title: str = "",
    keywords: list[str] | None = None,
) -> set[str]:
    sample = f"{title}\n{' '.join(keywords or [])}\n{text[:15000]}".casefold().replace("ё", "е")
    allowed: set[str] = set(CORE_INDUSTRIAL_CHAPTERS)
    for ch, trigs in _CHAPTER_TRIGGER_MAP.items():
        if _has_word_trigger(trigs, sample):
            allowed.add(ch)
    if _has_word_trigger((
        "графит", "химич", "флюс", "реагент", "катализ", "каталит", "катализатор", "растворител",
        "присадк", "электролит", "ингибитор", "сорбент", "связующ", "пластин", "sic",
    ), sample):
        allowed.add("38")
    if _has_word_trigger((
        "керам", "фарфор", "огнеупор", "шамот", "футеров", "ковш", "мнлз", "сталеразлив",
    ), sample) or re.search(r"жидк\w+\s+стал", sample):
        allowed.add("69")
    return allowed


def expand_query_text(query: str) -> str:
    q = (query or "").strip()
    extras: list[str] = []
    for pat, expansion in _QUERY_EXPANSIONS:
        if pat.search(q):
            extras.append(expansion)
    return f"{q} {' '.join(extras)}".strip() if extras else q


def _extract_query_stems(query: str) -> list[str]:
    expanded = expand_query_text(query)
    raw_words = re.findall(r"[a-zа-яё0-9-]{2,}", expanded.casefold().replace("ё", "е"))
    stems: list[str] = []
    seen: set[str] = set()
    for w in raw_words:
        if w in _STOP_QUERY_WORDS or w.isdigit() and len(w) < 4:
            continue
        stem = _ru_stem(w)
        if len(stem) >= 2 and stem not in seen:
            seen.add(stem)
            stems.append(stem)
    return stems[:10]


def get_tnved_node(code: str, db_path: str | None = None) -> dict[str, Any] | None:
    clean = re.sub(r"\D", "", str(code or ""))
    if len(clean) < 4:
        return None
    con = _connect(db_path)
    if con is None:
        return None
    try:
        candidates = [clean]
        if len(clean) > 6:
            candidates.append(clean[:6])
        if len(clean) > 4:
            candidates.append(clean[:4])
        for cand in candidates:
            row = con.execute(
                "SELECT code, level, parent_code, chapter, pos4, short_name, full_name, search_text "
                "FROM tnved_nodes WHERE code = ? LIMIT 1",
                (cand,),
            ).fetchone()
            if row:
                return dict(row)
        return None
    finally:
        con.close()


def search_tnved(
    query: str,
    *,
    limit: int = 12,
    levels: tuple[int, ...] = (10, 6, 4),
    allowed_chapters: set[str] | frozenset[str] | None = None,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    con = _connect(db_path)
    if con is None:
        return []
    try:
        q_clean = (query or "").strip()
        if not q_clean:
            return []

        digits = re.sub(r"\D", "", q_clean)
        if digits and len(digits) >= 4 and len(digits) == len(re.sub(r"[\s.\-]", "", q_clean)):
            rows = con.execute(
                "SELECT code, level, parent_code, chapter, pos4, short_name, full_name, 0.0 AS rank "
                "FROM tnved_nodes WHERE code LIKE ? ORDER BY level, code LIMIT ?",
                (digits + "%", limit),
            ).fetchall()
            return [dict(r) for r in rows]

        raw_q_tokens = [
            w for w in re.findall(r"[a-zа-яё0-9]{2,}", q_clean.casefold().replace("ё", "е"))
            if w not in _STOP_QUERY_WORDS and not w.isdigit()
        ]
        orig_words = list(dict.fromkeys(_ru_stem(w) for w in raw_q_tokens))[:5]
        head_stems = list(dict.fromkeys(
            _ru_stem(w) for w in raw_q_tokens
            if len(w) >= 3 and not _RU_ADJ_ENDINGS_RE.search(w)
        ))[:4]
        all_stems = _extract_query_stems(q_clean)
        if not all_stems:
            return []

        level_placeholders = ",".join("?" for _ in levels)
        chapter_filter = sorted({str(c).zfill(2)[:2] for c in (allowed_chapters or ()) if str(c).strip()})
        chap_clause = f" AND n.chapter IN ({','.join('?' for _ in chapter_filter)})" if chapter_filter else ""
        results_by_code: dict[str, dict[str, Any]] = {}

        def _run_fts(expr: str, bonus: float, cap: int = 40) -> None:
            if not expr:
                return
            sql = (
                f"SELECT n.code, n.level, n.parent_code, n.chapter, n.pos4, "
                f"n.short_name, n.full_name, bm25(tnved_fts) AS raw_bm25 "
                f"FROM tnved_fts f JOIN tnved_nodes n ON f.rowid = n.id "
                f"WHERE tnved_fts MATCH ? AND n.level IN ({level_placeholders}){chap_clause} "
                f"ORDER BY raw_bm25 LIMIT ?"
            )
            params: tuple[Any, ...] = (expr, *levels, *chapter_filter, cap)
            try:
                rows = con.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                return
            for r in rows:
                d = dict(r)
                code = d["code"]
                short_cf = d["short_name"].casefold().replace("ё", "е")
                before_except, _, after_except = short_cf.partition("кроме ")
                hay = f"{short_cf} {d['full_name']}".casefold().replace("ё", "е")
                stem_hits = sum(1 for st in all_stems if _word_matches_hay(st, hay))
                orig_hits = sum(1 for st in orig_words if _word_matches_hay(st, hay))
                if orig_words and orig_hits == 0 and stem_hits == 0:
                    continue
                score = bonus + orig_hits * 4.5 + stem_hits * 1.5 - float(d.pop("raw_bm25", 0.0)) * 0.25
                if len(orig_words) >= 2 and head_stems:
                    head_hits = sum(1 for hs in head_stems if _word_matches_hay(hs, hay))
                    if head_hits == 0:
                        score -= 15.0
                    elif any(_word_matches_hay(hs, before_except[:100]) for hs in head_stems):
                        score += 4.0
                if any(_word_matches_hay(st, before_except[:80]) for st in (orig_words or all_stems)):
                    score += 3.5
                if after_except and orig_words:
                    in_before = sum(1 for st in orig_words if _word_matches_hay(st, before_except))
                    in_after = sum(1 for st in orig_words if _word_matches_hay(st, after_except))
                    if in_after > 0 and in_before == 0:
                        score -= 12.0
                if (short_cf.startswith("части ") or "; части " in short_cf) and not any(
                    w in q_clean.casefold() for w in ("част", "детал", "компонент", "ремкомпл")
                ):
                    score -= 4.5
                if short_cf.startswith("арматура ") and not any(
                    w in q_clean.casefold() for w in ("арматур", "клапан", "вентил", "задвиж", "кран", "затвор")
                ):
                    score -= 5.0
                if ("телевизор" in short_cf and "телевизор" not in q_clean.casefold()) or (
                    "промышленной сборки моторных" in short_cf and "сборк" not in q_clean.casefold()
                ):
                    score -= 11.0
                if is_offdomain_tnved_node(d, q_clean, q_clean):
                    score -= 16.0
                if d["level"] == 6:
                    score += 0.6
                elif d["level"] == 4:
                    score += 0.2
                prev = results_by_code.get(code)
                if prev is None or score > prev["score"]:
                    d["score"] = round(score, 3)
                    results_by_code[code] = d

        if len(orig_words) >= 2:
            _run_fts(" AND ".join(_fts_token(s) for s in orig_words), bonus=10.0)
        elif len(orig_words) == 1:
            _run_fts(_fts_token(orig_words[0]), bonus=8.0)

        exp_only = [s for s in all_stems if s not in orig_words]
        if len(results_by_code) < limit and exp_only:
            _run_fts(" OR ".join(_fts_token(s) for s in all_stems[:8]), bonus=3.0, cap=50)
        elif len(results_by_code) < limit and len(orig_words) >= 2:
            _run_fts(" OR ".join(_fts_token(s) for s in orig_words), bonus=2.0, cap=40)

        ranked = sorted(
            results_by_code.values(),
            key=lambda x: (-x["score"], -x["level"], x["code"]),
        )
        return ranked[:limit]
    finally:
        con.close()


def list_children_codes(prefix_code: str, limit: int = 25, db_path: str | None = None) -> list[dict[str, Any]]:
    clean = re.sub(r"\D", "", str(prefix_code or ""))
    if len(clean) < 4:
        return []
    con = _connect(db_path)
    if con is None:
        return []
    try:
        rows = con.execute(
            "SELECT code, level, parent_code, chapter, pos4, short_name, full_name "
            "FROM tnved_nodes WHERE code LIKE ? AND code != ? ORDER BY level, code LIMIT ?",
            (clean + "%", clean, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def reverse_lookup_decrees(code: str, limit: int = 12, db_path: str | None = None) -> list[dict[str, str]]:
    clean = re.sub(r"\D", "", str(code or ""))
    if len(clean) < 4:
        return []
    con = _connect(db_path)
    if con is None:
        return []
    try:
        p4 = clean[:4]
        p6 = clean[:6] if len(clean) >= 6 else p4
        rows = con.execute(
            """
            SELECT decree, position, title, category, tnved_code, tnved_4d,
                   CASE
                     WHEN tnved_code = ? THEN 3
                     WHEN ? LIKE tnved_code || '%' THEN 2
                     WHEN tnved_code LIKE ? || '%' THEN 1
                     ELSE 0
                   END AS specificity
            FROM decree_tnved_index
            WHERE tnved_4d = ?
            ORDER BY specificity DESC, length(tnved_code) DESC, decree DESC, position
            LIMIT ?
            """,
            (clean, clean, p6, p4, limit),
        ).fetchall()
        seen: set[tuple[str, str]] = set()
        out: list[dict[str, str]] = []
        for r in rows:
            key = (r["decree"], r["position"])
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "decree": r["decree"],
                "position": r["position"],
                "title": r["title"],
                "category": r["category"] or "",
                "tnved_code": r["tnved_code"],
            })
        return out
    finally:
        con.close()


def validate_llm_tnved_item(
    item: dict[str, Any],
    full_text: str,
    db_path: str | None = None,
    allowed_chapters: set[str] | frozenset[str] | None = None,
) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    raw_code = re.sub(r"\D", "", str(item.get("code") or ""))
    if len(raw_code) not in (4, 6, 8, 10):
        return None
    ev = str(item.get("evidence_term") or item.get("object_name") or item.get("term") or "").strip()
    obj = str(item.get("object_name") or ev).strip()
    if not ev and not obj:
        return None

    node = get_tnved_node(raw_code, db_path=db_path)
    if node is None or node.get("code") != raw_code:
        return None
    if allowed_chapters and node.get("chapter") not in allowed_chapters:
        return None
    if is_offdomain_tnved_node(node, ev or obj, full_text):
        return None

    hay = f"{node.get('short_name', '')} {node.get('full_name', '')} {node.get('search_text', '')}".casefold().replace("ё", "е")
    ev_stems = _extract_query_stems(ev or obj)
    cyr_ev_stems = [s for s in ev_stems if re.search(r"[а-я]", s) and len(s) >= 3]
    if cyr_ev_stems and not any(_word_matches_hay(st, hay) for st in cyr_ev_stems):
        return None

    from ec_core.tnved_classifier import _is_meaningful_commodity_phrase, finalize_tnved_node
    if not _is_meaningful_commodity_phrase(ev or obj):
        return None
    node = finalize_tnved_node(node, full_text, entity_name=(obj or ev), db_path=db_path)
    if is_offdomain_tnved_node(node, ev or obj, full_text):
        return None

    short_name = str(node.get("short_name") or "").strip()
    label = obj or ev
    desc = f"{short_name} — {label}" if (label and label.casefold() not in short_name.casefold()) else short_name
    out = dict(item)
    out["code"] = node["code"]
    out["description"] = desc
    out["object_name"] = label
    out["evidence_term"] = ev or obj
    return out
