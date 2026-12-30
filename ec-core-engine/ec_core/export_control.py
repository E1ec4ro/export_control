from __future__ import annotations
import functools
import json, os, re
from ec_core.policy_store import default_policy_store, resolve_data_dir

_policy_store = default_policy_store()
_FLAT_JSON = str(resolve_data_dir() / 'export_control_1299_flat.json')

_DECREE_FILES: dict[str, str] = {
    '1299': '1299.txt',
    '1003': '1003.txt',
    '1030': '1030.txt',
    '1284': '1284.txt',
    '1285': '1285.txt',
    '1286': '1286.txt',
    '1287': '1287.txt',
    '1288': '1288.txt',
}

_flat_items:    list            = []
_decree_texts:  dict[str, str]  = {}
_loaded:        bool            = False

_raw_text: str = ''


def _load():
    global _flat_items, _decree_texts, _raw_text, _loaded
    if _loaded:
        return
    try:
        _flat_items = _policy_store.read_json('export_control_1299_flat.json')
    except Exception:
        _flat_items = []
    for decree_num, fname in _DECREE_FILES.items():
        try:
            _decree_texts[decree_num] = _policy_store.read_text(fname)
        except FileNotFoundError:
            _decree_texts[decree_num] = ''
    _raw_text = _decree_texts.get('1299', '')
    _loaded = True


_ABBREVS: dict[str, str] = {
    'WC':      'монокарбид вольфрама',
    'SiC':     'карбид кремния',
    'Si3N4':   'нитрид кремния',
    'AlN':     'нитрид алюминия',
    'GaN':     'нитрид галлия',
    'GaAs':    'арсенид галлия',
    'InP':     'фосфид индия',
    'InGaN':   'нитрид индия-галлия',
    'AlGaN':   'нитрид алюминия-галлия',
    'Ga2O3':   'оксид галлия',
    'HgCdTe':  'теллурид ртути-кадмия',
    'InSb':    'антимонид индия',
    'PbSe':    'селенид свинца',
    'InAs':    'арсенид индия',
    'ZnSe':    'селенид цинка',
    'ZnS':     'сульфид цинка',
    'СВМПЭ':   'сверхвысокомолекулярный полиэтилен',
    'UHMWPE':  'сверхвысокомолекулярный полиэтилен',
    'ПЛИС':    'программируемые логические интегральные схемы',
    'FPGA':    'программируемые логические интегральные схемы',
    'FADEC':   'полностью цифровая система управления двигателем',
    'CVD':     'химическое осаждение из газовой фазы',
    'PVD':     'физическое осаждение из газовой фазы',
    'PVDF':    'поливинилиденфторид',
    'PMN-PT':  'магниобниобат-титанат свинца',
    'MCrAlY':  'покрытие металл-хром-алюминий-иттрий',
    'SFDR':    'динамический диапазон без паразитных составляющих',
    'RSA':     'алгоритм асимметричного шифрования RSA',
    'ИНС':     'инерциальная навигационная система',
    'ВОГ':     'волоконно-оптический гироскоп',
    'MEMS':    'микроэлектромеханические системы',
    'МЭМС':   'микроэлектромеханические системы',
    'ЖРД':    'жидкостный ракетный двигатель',
    'НДМГ':   'несимметричный диметилгидразин',
    'TFLOPS': 'терафлопс',
    'PFLOPS': 'петафлопс',
    'ЧПУ':    'числовое программное управление',
    'Be':     'бериллий',
    'Ti':     'титан',
    'ПТРТ':   'твёрдое ракетное топливо',
    'СТРТ':   'смесевое твёрдое ракетное топливо',
    'УИ':     'удельный импульс',
    'CIP':    'изостатическое прессование',
}


_EN_TERMS: dict[str, str] = {
    'unmanned aerial vehicle': 'беспилотный летательный аппарат',
    'uav': 'беспилотный летательный аппарат',
    'drone': 'беспилотный летательный аппарат',
    'laser rangefinder': 'лазерный дальномер',
    'gps receiver': 'приемник спутниковой навигации',
    'beryllium':                    'бериллий',
    'beryllium alloy':              'бериллиевый сплав',
    'tungsten':                     'вольфрам',
    'tungsten carbide':             'монокарбид вольфрама',
    'titanium':                     'титан',
    'titanium alloy':               'титановый сплав',
    'magnesium':                    'магний',
    'boron':                        'бор',
    'boron carbide':                'карбид бора',
    'zirconium':                    'цирконий',
    'hafnium':                      'гафний',
    'aluminum alloy':               'алюминиевый сплав',
    'aluminium alloy':              'алюминиевый сплав',
    'nickel superalloy':            'никелевый суперсплав',
    'superalloy':                   'суперсплав',
    'maraging steel':               'мартенситностареющая сталь',
    'carbon fiber':                 'углеродное волокно',
    'carbon fibre':                 'углеродное волокно',
    'carbon-carbon composite':      'углерод-углеродный композит',
    'aramid fiber':                 'арамидное волокно',
    'aramid fibre':                 'арамидное волокно',
    'aramid':                       'арамид',
    'ultra-high molecular weight polyethylene': 'сверхвысокомолекулярный полиэтилен',
    'polymer matrix':               'полимерная матрица',
    'uranium':                      'уран',
    'enriched uranium':             'обогащённый уран',
    'highly enriched uranium':      'высокообогащённый уран',
    'uranium dioxide':              'диоксид урана',
    'uranium hexafluoride':         'гексафторид урана',
    'plutonium':                    'плутоний',
    'thorium':                      'торий',
    'heavy water':                  'тяжёлая вода',
    'deuterium':                    'дейтерий',
    'tritium':                      'тритий',
    'nuclear fuel':                 'ядерное топливо',
    'fuel rod':                     'тепловыделяющий элемент',
    'fuel assembly':                'тепловыделяющая сборка',
    'nuclear reactor':              'ядерный реактор',
    'centrifuge cascade':           'каскад центрифуг',
    'isotope separation':           'разделение изотопов',
    'gallium nitride':              'нитрид галлия',
    'silicon carbide':              'карбид кремния',
    'aluminum nitride':             'нитрид алюминия',
    'aluminium nitride':            'нитрид алюминия',
    'indium phosphide':             'фосфид индия',
    'gallium arsenide':             'арсенид галлия',
    'mercury cadmium telluride':    'теллурид ртути-кадмия',
    'field programmable gate array':'программируемые логические интегральные схемы',
    'fpga':                         'программируемые логические интегральные схемы',
    'analog-to-digital converter':  'аналого-цифровой преобразователь',
    'adc':                          'аналого-цифровой преобразователь',
    'digital-to-analog converter':  'цифро-аналоговый преобразователь',
    'dac':                          'цифро-аналоговый преобразователь',
    'microelectromechanical':       'микроэлектромеханические системы',
    'mems':                         'микроэлектромеханические системы',
    'encryption':                   'шифрование',
    'cryptographic':                'криптографический',
    'numerical control':            'числовое программное управление',
    'computer numerical control':   'числовое программное управление',
    'cnc':                          'числовое программное управление',
    'laser amplifier':              'лазерный усилитель',
    'pulsed laser':                 'импульсный лазер',
    'hydrazine':                    'гидразин',
    'unsymmetrical dimethylhydrazine': 'несимметричный диметилгидразин',
    'udmh':                         'несимметричный диметилгидразин',
    'solid rocket propellant':      'ракетное топливо',
    'solid propellant':             'ракетное топливо',
    'rocket fuel':                  'ракетное топливо',
    'aluminum powder':              'алюминиевая пудра',
    'aluminium powder':             'алюминиевая пудра',
    'ammonium perchlorate':         'перхлорат аммония',
    'specific impulse':             'удельный импульс',
    'turbine blade':                'турбинная лопатка',
    'single crystal blade':         'монокристаллическая лопатка',
    'liquid propellant rocket':     'жидкостный ракетный двигатель',
    'chemical vapor deposition':    'химическое осаждение из газовой фазы',
    'physical vapor deposition':    'физическое осаждение из газовой фазы',
    'electron beam physical vapor deposition': 'физическое осаждение из газовой фазы',
    'isostatic pressing':           'изостатическое прессование',
    'hot isostatic pressing':       'изостатическое прессование',
    'graphitization':               'графитизация',
    'pitch coke':                   'пековый кокс',
    'graphite':                     'графит',
    'gyroscope':                    'гироскоп',
    'fiber optic gyroscope':        'волоконно-оптический гироскоп',
    'accelerometer':                'акселерометр',
    'inertial navigation':          'инерциальная навигация',
    'inertial navigation system':   'инерциальная навигационная система',
    'thiodiglycol':                 'тиодигликоль',
    'phosphorus trichloride':       'трихлорид фосфора',
    'phosgene':                     'фосген',
    'mustard gas':                  'иприт',
    'sulfur mustard':               'иприт',
    'sarin':                        'зарин',
    'soman':                        'зоман',
    'methylphosphonic acid':        'метилфосфоновая кислота',
    'fermenter':                    'ферментер',
    'fermentor':                    'ферментер',
    'bioreactor':                   'ферментер',
    'pathogenic microorganism':     'патогенный микроорганизм',
    'pathogen':                     'патогенный микроорганизм',
    'toxin':                        'токсин',
    'ricin':                        'рицин',
    'botulinum toxin':              'ботулотоксин',
    'botulinum':                    'ботулотоксин',
}

_EN_TERMS_RE: list[tuple[re.Pattern, str]] = []

def _build_en_terms_re() -> None:
    global _EN_TERMS_RE
    sorted_terms = sorted(_EN_TERMS.keys(), key=len, reverse=True)
    _EN_TERMS_RE = [
        (re.compile(r'(?<![a-zA-Z])' + re.escape(term) + r'(?![a-zA-Z])',
                    re.IGNORECASE),
         _EN_TERMS[term])
        for term in sorted_terms
    ]

_build_en_terms_re()


def expand_en_terms(text: str) -> tuple[str, list[str]]:
    found: list[str] = []
    for pattern, ru_term in _EN_TERMS_RE:
        if pattern.search(text):
            found.append(ru_term)
            text = pattern.sub(lambda m, r=ru_term: f'{m.group(0)} [{r}]', text)
    return text, found


def expand_abbreviations(text: str) -> tuple[str, list[str]]:
    found = []
    for abbr, exp in _ABBREVS.items():
        patt = r'\b' + re.escape(abbr) + r'\b'
        if re.search(patt, text):
            found.append(f'{abbr} ({exp})')
            text = re.sub(patt, f'{abbr} [{exp}]', text)
    return text, found


_UNIT_FIXUP: list[tuple] = [
    (re.compile(r'([\d\s])[гГ][гГ][цЦ](?!\w)'), 'ГГц'),
    (re.compile(r'([\d\s])[мМ][гГ][цЦ](?!\w)'),  'МГц'),
    (re.compile(r'([\d\s])[кК][гГ][цЦ](?!\w)'),  'КГц'),
    (re.compile(r'([\d\s])[мМ][кК][мМ](?!\w)'),  'мкм'),
    (re.compile(r'([\d\s])[нН][мМ](?!\w)'),       'нм'),
    (re.compile(r'([\d\s])[мМ][мМ](?!\w)'),       'мм'),
    (re.compile(r'([\d\s])[мМ][пП][аА](?!\w)'),  'МПа'),
    (re.compile(r'([\d\s])[гГ][пП][аА](?!\w)'),  'ГПа'),
]


def _parse_float(s: str) -> float:
    clean = s.replace(' ', '').replace(',', '.')
    return float(clean)


def normalise_units(text: str) -> str:
    text = re.sub(r'\+\s*/\s*-', '±', text)
    text = re.sub(r'\+-', '±', text)

    def _collapse_thousands(m: re.Match) -> str:
        return m.group(0).replace(' ', '')
    text = re.sub(r'\b\d{1,3}(?:\s\d{3}){1,3}\b', _collapse_thousands, text)

    text = text.replace('\u2103', '°C')
    text = text.replace('\u2109', '°F')
    text = re.sub(r'°\s+([CcС])\b', r'°\1', text)

    text = re.sub(r'\bgiga(?:hertz|hz)\b',  'ГГц',  text, flags=re.IGNORECASE)
    text = re.sub(r'\bmega(?:hertz|hz)\b',  'МГц',  text, flags=re.IGNORECASE)
    text = re.sub(r'\bkilo(?:hertz|hz)\b',  'кГц',  text, flags=re.IGNORECASE)
    text = re.sub(r'\b(?:hertz|hz)\b',      'Гц',   text, flags=re.IGNORECASE)
    text = re.sub(r'\bgpa\b',               'ГПа',  text, flags=re.IGNORECASE)
    text = re.sub(r'\bmpa\b',               'МПа',  text, flags=re.IGNORECASE)
    text = re.sub(r'\bkpa\b',               'кПа',  text, flags=re.IGNORECASE)
    text = re.sub(r'\bgigapascal[s]?\b',    'ГПа',  text, flags=re.IGNORECASE)
    text = re.sub(r'\bmegapascal[s]?\b',    'МПа',  text, flags=re.IGNORECASE)
    text = re.sub(r'\bmicrometer[s]?\b',    'мкм',  text, flags=re.IGNORECASE)
    text = re.sub(r'\bnanometer[s]?\b',     'нм',   text, flags=re.IGNORECASE)
    text = re.sub(r'\bmicrometre[s]?\b',    'мкм',  text, flags=re.IGNORECASE)
    text = re.sub(r'\bnanometre[s]?\b',     'нм',   text, flags=re.IGNORECASE)
    text = re.sub(r'\b(?:deg/h|°/h)\b',     '°/ч',  text, flags=re.IGNORECASE)
    text = re.sub(r'\b(?:deg/s|°/s)\b',     '°/с',  text, flags=re.IGNORECASE)
    text = re.sub(r'(?<=\d)\s*-?\s*bits?\b', ' бит', text, flags=re.IGNORECASE)
    text = re.sub(r'\bbits?\b',              'бит',  text, flags=re.IGNORECASE)
    text = re.sub(r'(?<=\d)\s*mg\b',         ' мг',  text, flags=re.IGNORECASE)
    text = re.sub(r'\bwt\.?\s*%',            '%',    text, flags=re.IGNORECASE)
    text = re.sub(r'\bat\.?\s*%',            '%',    text, flags=re.IGNORECASE)
    text = re.sub(r'\bmol\.?\s*%',           '%',    text, flags=re.IGNORECASE)
    text = re.sub(r'\bg/cc\b',               'г/см³', text, flags=re.IGNORECASE)
    text = re.sub(r'\bg/cm3\b',              'г/см³', text, flags=re.IGNORECASE)
    text = re.sub(r'\bg/cm\^?3\b',           'г/см³', text, flags=re.IGNORECASE)

    text = re.sub(r'\bмас\.?\s*%', '%', text, flags=re.IGNORECASE | re.UNICODE)
    text = re.sub(r'\bмасс\.?\s*%', '%', text, flags=re.IGNORECASE | re.UNICODE)
    text = re.sub(r'\bмол\.?\s*%', '%', text, flags=re.IGNORECASE | re.UNICODE)
    text = re.sub(r'\bвес\.?\s*%', '%', text, flags=re.IGNORECASE | re.UNICODE)
    text = re.sub(r'\bат\.?\s*%', '%', text, flags=re.IGNORECASE | re.UNICODE)

    text = re.sub(r'(\d),(\d)', r'\1.\2', text)

    for patt, canon in _UNIT_FIXUP:
        text = patt.sub(lambda m, c=canon: m.group(1) + c, text)

    def _millions(m: re.Match) -> str:
        try:
            val = _parse_float(m.group(1))
            return str(int(val * 1_000_000))
        except Exception:
            return m.group(0)

    text = re.sub(r'(?<!\w)(\.?\d[\d\s,\.]*)\s*[мМ][лЛ][нН]\.?', _millions, text)
    text = re.sub(
        r'(?<!\w)(\.?\d[\d\s,\.]*)\s*[мМ]илли(?:он(?:а|ов)?)\.?',
        _millions, text, flags=re.IGNORECASE,
    )

    def _mm_to_um(m: re.Match) -> str:
        try:
            val = _parse_float(m.group(1))
            um  = val * 1000
            s   = str(int(um)) if um == int(um) else f'{um:.3g}'
            return f'{s} мкм'
        except Exception:
            return m.group(0)

    text = re.sub(r'(?<!\w)(\.?\d[\d,\.]*)\s*мм(?![/·²³])\b', _mm_to_um, text)

    def _mhz_to_ghz(m: re.Match) -> str:
        try:
            val = _parse_float(m.group(1))
            if val >= 1000:
                ghz = val / 1000
                s   = str(int(ghz)) if ghz == int(ghz) else f'{ghz:.4g}'
                return f'{s} ГГц'
        except Exception:
            pass
        return m.group(0)

    text = re.sub(r'(?<!\w)(\.?\d[\d,\.]*)\s*МГц\b', _mhz_to_ghz, text)

    def _ghz_to_mhz(m: re.Match) -> str:
        try:
            val = _parse_float(m.group(1))
            if val < 0.01:
                mhz = val * 1000
                s   = str(int(mhz)) if mhz == int(mhz) else f'{mhz:.4g}'
                return f'{s} МГц'
        except Exception:
            pass
        return m.group(0)

    text = re.sub(r'(?<!\w)(\.?\d[\d,\.]*)\s*ГГц\b', _ghz_to_mhz, text)

    def _mpa_to_gpa(m: re.Match) -> str:
        try:
            val = _parse_float(m.group(1))
            if val >= 1000:
                gpa = val / 1000
                s   = str(int(gpa)) if gpa == int(gpa) else f'{gpa:.4g}'
                return f'{s} ГПа'
        except Exception:
            pass
        return m.group(0)

    text = re.sub(r'(?<!\w)(\.?\d[\d,\.]*)\s*МПа\b', _mpa_to_gpa, text)

    _WORD_NUM_MAP = [
        (r'однo?й?\b', '1'), (r'двум[яи]?\b|двух\b', '2'), (r'трём[яи]?\b|трёх\b|тремя\b', '3'),
        (r'четырьм[яи]?\b|четырёх\b', '4'), (r'пят(?:ью|и|ью)?\b', '5'),
        (r'шест(?:ью|и|ью)?\b', '6'), (r'семью?\b|семи\b', '7'),
        (r'восьмью?\b|восьми\b', '8'), (r'девят(?:ью|и)?\b', '9'),
        (r'десят(?:ью|и)?\b', '10'),
    ]
    _AXES_CTX_RE = re.compile(
        r'(?:одновременно\s+)?(?:управляем\w+\s+)?'
        r'(?:ос(?:ях?|ей|ям?и?)|координат\w*|координ(?:ат)?\w*)',
        re.IGNORECASE | re.UNICODE,
    )
    def _replace_word_num(m: re.Match) -> str:
        after = text[m.end():m.end() + 60]
        if _AXES_CTX_RE.search(after):
            return m.group(0)
        return m.group(0)
    def _replace_near_axes(source: str) -> str:
        result = list(source)
        for m in _AXES_CTX_RE.finditer(source):
            win_start = max(0, m.start() - 120)
            win_end   = m.start()
            win = source[win_start:win_end]
            for pattern, digit in _WORD_NUM_MAP:
                win = re.sub(pattern, digit, win, flags=re.IGNORECASE | re.UNICODE)
            result[win_start:win_end] = list(win)
        return ''.join(result)
    text = _replace_near_axes(text)

    return text


_METRIC_RE = re.compile(
    r'(\.?\d[\d,\.]*)\s*'
    r'(?:[±~]\s*\.?\d[\d,\.]*\s*)?'
    r'(ГГц|МГц|КГц|кГц|Гц|ГПа|МПа|кПа|мкм|нм|мм(?![/·²³])|'
    r'°[CcС]|К\b|кВт|МВт|Вт|А\b|кА|В\b|кВ|'
    r'г/моль|кг|г\b|бит|байт|кН·м/кг|Дж/г|кН|%|'
    r'нТл/м|нТл|мкТл|мТл|Тл\b|'
    r'LE\b|ТФЛОПС\b|TFLOPS\b|GFLOPS\b|PFLOPS\b)',
    re.UNICODE,
)

_THRESHOLD_PARSE_RE = re.compile(
    r'([≥≤><]=?)\s*([\d.,]+)\s*(МПа|ГПа|мкм|нм|мм|ГГц|МГц|кГц|Гц|%|г/моль|'
    r'нТл/м|нТл|мкТл|мТл|Тл|МВт|кВт|Вт|'
    r'LE\b|ТФЛОПС\b|TFLOPS\b|бит\b)',
    re.UNICODE,
)


def _parse_threshold(threshold_str: str):
    m = _THRESHOLD_PARSE_RE.search(threshold_str)
    if not m:
        return None, None, None
    sym = m.group(1)
    try:
        val = float(m.group(2).replace(',', '.'))
    except ValueError:
        return None, None, None
    unit = m.group(3)
    direction = '>=' if sym in ('≥', '>', '>=') else '<='
    return direction, val, unit


_UNIT_SCALE_MAP: dict[str, tuple] = {
    'мм': ('мкм', 1000.0),
}


def _filter_metrics_for_threshold(metrics: list, threshold_str: str) -> list:
    _, _, th_unit = _parse_threshold(threshold_str or '')
    if not th_unit:
        return list(metrics or [])
    alt_unit = _UNIT_SCALE_MAP[th_unit][0] if th_unit in _UNIT_SCALE_MAP else None
    return [
        m for m in (metrics or [])
        if m.get('unit') == th_unit or (alt_unit and m.get('unit') == alt_unit)
    ]


def _compare_metrics_to_threshold(metrics: list, threshold_str: str):
    direction, th_val, th_unit = _parse_threshold(threshold_str)
    if th_val is None:
        return None
    relevant = [m for m in metrics if m.get('unit') == th_unit]
    if not relevant and th_unit in _UNIT_SCALE_MAP:
        alt_unit, factor = _UNIT_SCALE_MAP[th_unit]
        relevant = [m for m in metrics if m.get('unit') == alt_unit]
        if relevant:
            th_val = th_val * factor
    if not relevant:
        return None

    if direction == '>=':
        above_strict = [m for m in relevant if m['value'] > th_val]
        above_equal  = [m for m in relevant if m['value'] == th_val]
        below_vals   = [m for m in relevant if m['value'] < th_val]

        if above_strict:
            if below_vals:
                min_below = min(m['value'] for m in below_vals)
                min_above = min(m['value'] for m in above_strict)
                if min_above > 0 and (min_below / min_above) < 0.001:
                    return None
            return 'above'
        if above_equal and not below_vals:
            return 'above'
        if above_equal and below_vals:
            min_below = min(m['value'] for m in below_vals)
            if th_val > 0 and min_below < th_val / 100:
                return 'below'
            return None
        if below_vals and not above_strict and not above_equal:
            return 'below'
    else:
        if any(m['value'] <= th_val for m in relevant):
            return 'above'
        if all(m['value'] > th_val for m in relevant):
            return 'below'
    return None


_UNAMBIG_UNIT_RE = re.compile(
    r'(ГГц|МГц|КГц|кГц|Гц|ГПа|МПа|кПа|мкм|нм|°[CcС]|кВт|МВт|кА|кВ|'
    r'г/моль|бит|байт|кН·м/кг|Дж/г|кН|%)',
    re.UNICODE,
)

_BARE_PM_RE = re.compile(
    r'(?<![а-яёА-ЯЁa-zA-Z°%\d])'
    r'(\.?\d[\d,\.]*)'
    r'\s*[±~]\s*'
    r'\.?\d[\d,\.]*'
    r'(?!\s*(?:ГГц|МГц|КГц|кГц|Гц|ГПа|МПа|кПа|мкм|нм|мм|°[CcС]|кВт|МВт|Вт|кА|кВ|г/моль|кг|г\b|бит|байт|кН|%))',
    re.UNICODE,
)


def _inject_table_units(window: str) -> str:
    if window is None:
        return ''
    first_bare = _BARE_PM_RE.search(window)
    if first_bare is None:
        return window

    header = window[:first_bare.start()]
    header_units = [m.group(0) for m in _UNAMBIG_UNIT_RE.finditer(header)]
    if not header_units:
        header_units = [m.group(0) for m in _UNAMBIG_UNIT_RE.finditer(window)]
    if not header_units:
        return window

    from collections import Counter
    dominant_unit = Counter(header_units).most_common(1)[0][0]

    parts = []
    last = 0
    for m in _BARE_PM_RE.finditer(window):
        parts.append(window[last:m.end()])
        parts.append(f' {dominant_unit}')
        last = m.end()
    parts.append(window[last:])
    return ''.join(parts)


def extract_metrics(context: str) -> list[dict]:
    result = []
    for m in _METRIC_RE.finditer(context):
        raw_num = m.group(1)
        unit = m.group(2)
        val_str = raw_num.replace(' ', '').replace(',', '.')
        if val_str.endswith('.'):
            continue
        after_rate = context[m.end():m.end() + 14]
        if re.match(r'^\s*/\s*(?:м[³32]?|см[³32]?|мм[³32]?|дм[³32]?|л|ч|с|мин|сут|кг)(?![а-яёa-z])', after_rate, re.IGNORECASE):
            continue
        if unit in ('В', 'А', 'К', 'г'):
            after = context[m.end():m.end() + 24]
            if re.match(r'^\s+[а-яё]{2,}', after):
                continue
        try:
            result.append({'value': float(val_str), 'unit': unit, 'raw': m.group(0).strip()})
        except ValueError:
            pass
    return result


_CRITICAL_TRIGGERS: dict[str, dict] = {
    'углеродное волокно':   {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.10.3'},
    'арамид':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.10'},
    'кевлар':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.10'},
    'сверхвысокомолекулярный полиэтилен': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.10'},
    'СВМПЭ':                {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.10'},
    'карбид кремния':       {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.7'},
    'SiC':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.7'},
    'нитрид кремния':       {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.7'},
    'нитрид алюминия':      {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.7'},
    'нитрид галлия':        {'decree': '1299', 'section': 'Раздел 3', 'cat': 'Кат.3 Электроника', 'id': '3.1'},
    'GaN':                  {'decree': '1299', 'section': 'Раздел 3', 'cat': 'Кат.3 Электроника', 'id': '3.1'},
    'арсенид галлия':       {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника', 'id': '3.1'},
    'GaAs':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника', 'id': '3.1'},
    'фосфид индия':         {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника', 'id': '3.1'},
    'InP':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника', 'id': '3.1'},
    'монокарбид вольфрама': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.2'},
    'титановый сплав':      {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.2'},
    'никелевый суперсплав':  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.2'},
    'суперсплав':           {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.3.2'},
    'MCrAlY':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.2 Обработка материалов', 'id': '2.5'},
    'CoCrAlY':              {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.2 Обработка материалов', 'id': '2.5'},
    'NiCrAlY':              {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.2 Обработка материалов', 'id': '2.5'},
    'термобарьерное покрытие': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.2 Обработка материалов', 'id': '2.5'},
    'CVD':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.2 Обработка материалов', 'id': '2.3.CVD'},
    'PVD':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.2 Обработка материалов', 'id': '2.3.PVD'},
    'EB PVD':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.2 Обработка материалов', 'id': '2.3.EBPVD'},
    'EB-PVD':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.2 Обработка материалов', 'id': '2.3.EBPVD'},
    'PETN':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 ВВ', 'id': '1.1.8'},
    'пентаэритриттетранитрат': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 ВВ', 'id': '1.1.8'},
    'RDX':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 ВВ', 'id': '1.1.8'},
    'HMX':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 ВВ', 'id': '1.1.8'},
    'октоген':              {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 ВВ', 'id': '1.1.8'},
    'гидразин':             {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Химия', 'id': '1.3.8'},
    'несимметричный диметилгидразин': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Химия', 'id': '1.3.8'},
    'НДМГ':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Химия', 'id': '1.3.8'},
    'ПЛИС':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника/ПЛИС', 'id': '3.A.FPGA'},
    'FPGA':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника/ПЛИС', 'id': '3.A.FPGA'},
    'АЦП':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника/АЦП', 'id': '3.A.ADC'},
    'ЦАП':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника/ЦАП', 'id': '3.A.DAC'},
    'IGBT':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника/IGBT', 'id': '3.A.IGBT'},
    'МЭМС':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника/МЭМС', 'id': '3.A.MEMS'},
    'MEMS':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.3 Электроника/МЭМС', 'id': '3.A.MEMS'},
    'аргон':                {'decree': '1288', 'section': 'Постановление №1288', 'cat': 'Кат.5 Оборудование и процессы в среде аргона / ТН ВЭД 2804 21 000 0', 'id': '5.2.3.4.1'},
    'лазерный усилитель':   {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.A'},
    'волоконный лазер':     {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.1.5.1'},
    'непрерывный лазер':    {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.1.5.1'},
    'иттербиевый лазер':    {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.1.5.1'},
    'селективное лазерное плавление': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.1.5'},
    'ИК матрица':           {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.A'},
    'тепловизор':           {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.A'},
    'HgCdTe':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.A'},
    'теллурид ртути':       {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.A'},
    'пьезоэлектрик':        {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.A'},
    'PMN-PT':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.A'},
    'феррозонд':           {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры/Магнетометры', 'id': '6.1.6.1.3'},
    'феррозондовый магнетометр': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры/Магнетометры', 'id': '6.1.6.1.3'},
    'магнетометр':         {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры/Магнетометры', 'id': '6.1.6'},
    'магнитометр':         {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры/Магнетометры', 'id': '6.1.6'},
    'магнитный градиентометр': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры/Магнетометры', 'id': '6.1.6.3'},
    'fluxgate':            {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры/Магнетометры', 'id': '6.1.6.1.3'},
    'fluxgate magnetometer': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры/Магнетометры', 'id': '6.1.6.1.3'},
    'PVDF':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.6 Датчики и лазеры', 'id': '6.A'},
    'гироскоп':             {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.7 Навигация', 'id': '7.1.GYR'},
    'акселерометр':         {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.7 Навигация', 'id': '7.1.ACC'},
    'инерциальная навигация': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.7 Навигация', 'id': '7.1.INS'},
    'ИНС':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.7 Навигация', 'id': '7.1.INS'},
    'ВОГ':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.7 Навигация', 'id': '7.1.GYR'},
    'волоконно-оптический гироскоп': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.7 Навигация', 'id': '7.1.GYR'},
    'FADEC':                {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.7 Навигация/Аэрокосмос', 'id': '7.A/9.A'},
    'турбинная лопатка':    {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.9 Аэрокосмос', 'id': '9.A'},
    'монокристаллическая лопатка': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.9 Аэрокосмос', 'id': '9.A'},
    'шифрование':           {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.5 ИТ/Крипто', 'id': '5.2'},
    'криптографический':    {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.5 ИТ/Крипто', 'id': '5.2'},
    'постквантовая криптография': {'decree': '1299', 'section': 'Раздел 2', 'cat': 'Кат.5 ИТ/Крипто', 'id': '5.2'},
    'терафлопс':            {'decree': '1299', 'section': 'Раздел 3', 'cat': 'Кат.3 Электроника/ЭВМ', 'id': '3.A.1'},
    'TFLOPS':               {'decree': '1299', 'section': 'Раздел 3', 'cat': 'Кат.3 Электроника/ЭВМ', 'id': '3.A.1'},
    'PFLOPS':               {'decree': '1299', 'section': 'Раздел 3', 'cat': 'Кат.3 Электроника/ЭВМ', 'id': '3.A.1'},
    'теrafлоп':             {'decree': '1299', 'section': 'Раздел 3', 'cat': 'Кат.3 Электроника/ЭВМ', 'id': '3.A.1'},
    'вычислительная мощность': {'decree': '1299', 'section': 'Раздел 3', 'cat': 'Кат.3 Электроника/ЭВМ', 'id': '3.A.1'},
    'радиационно стойкий':  {'decree': '1299', 'section': 'Раздел 3', 'cat': 'Кат.3 Электроника/ЭВМ', 'id': '3.A.1'},
    'радиационная стойкость': {'decree': '1299', 'section': 'Раздел 3', 'cat': 'Кат.3 Электроника/ЭВМ', 'id': '3.A.1'},
    'суммарная пиковая производительность': {'decree': '1299', 'section': 'Раздел 3', 'cat': 'Кат.3 Электроника/ЭВМ', 'id': '3.A.1'},
    'ротационное выдавливание': {'decree': '1299', 'section': 'Раздел 2', 'cat': 'Кат.2 Станки', 'id': '2.B.2'},
    'ротационная вытяжка':  {'decree': '1299', 'section': 'Раздел 2', 'cat': 'Кат.2 Станки', 'id': '2.B.2'},
    'раскатка давлением':   {'decree': '1299', 'section': 'Раздел 2', 'cat': 'Кат.2 Станки', 'id': '2.B.2'},
    'токарно-давильный':    {'decree': '1299', 'section': 'Раздел 2', 'cat': 'Кат.2 Станки', 'id': '2.B.2'},
    'изостатическое прессование': {'decree': '1299', 'section': 'Раздел 2', 'cat': 'Кат.2 Станки', 'id': '2.B.2'},
    'шпиндель станка':      {'decree': '1299', 'section': 'Раздел 2', 'cat': 'Кат.2 Станки', 'id': '2.B.3'},
    'числовое программное управление': {'decree': '1299', 'section': 'Раздел 2', 'cat': 'Кат.2 Станки/ЧПУ', 'id': '2.B.1'},
    'ЧПУ':                  {'decree': '1299', 'section': 'Раздел 2', 'cat': 'Кат.2 Станки/ЧПУ', 'id': '2.B.1'},
    'В95':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1'},
    'В93':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1'},
    'алюминиевый сплав':    {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1'},
    'сплав 7075':           {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1'},
    'сплав 7068':           {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1'},
    'высокопрочный алюминий': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1'},
    'деформируемый алюминиевый': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1'},
    'AA7075':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1'},
    'AA7068':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1'},
    'Д16':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al2xxx'},
    'Д1':                   {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al2xxx'},
    'дуралюмин':            {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al2xxx'},
    'AA2024':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al2xxx'},
    'AA2219':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al2xxx'},
    'АМг6':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al5xxx'},
    'АМг5':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al5xxx'},
    'АМг2':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al5xxx'},
    'AA5052':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al5xxx'},
    'AA5056':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al5xxx'},
    'АД33':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al6xxx'},
    'АД31':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al6xxx'},
    'АМц':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al6xxx'},
    'AA6061':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al6xxx'},
    'AA6082':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Al6xxx'},
    'бериллий':             {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Бериллий', 'id': '1.C.1.Be'},
    'бериллиевый':          {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Бериллий', 'id': '1.C.1.Be'},
    'бериллий-медный':      {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Бериллий', 'id': '1.C.1.Be'},
    'Be':                   {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Бериллий', 'id': '1.C.1.Be'},
    'Bе':                   {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Бериллий', 'id': '1.C.1.Be'},
    'титановый сплав':      {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Ti'},
    'сплав титана':         {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Ti'},
    'ВТ6':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Ti'},
    'ВТ20':                 {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Ti'},
    'Ti-6Al-4V':            {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы/Сплавы', 'id': '1.C.1.Ti'},
    'титан':                {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.C.1.Ti.elem'},
    'Ti':                   {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.C.1.Ti.elem'},
    'бор':                  {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.C.11'},
    'B':                    {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.C.11'},
    'вольфрам':             {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.C.W'},
    'W':                    {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.C.W'},
    'магний':               {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.C.Mg'},
    'Mg':                   {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Специальные материалы', 'id': '1.C.Mg'},
    'цирконий':             {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы', 'id': '1.1.1'},
    'Zr':                   {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы', 'id': '1.1.1'},
    'гафний':               {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы', 'id': '1.1.2'},
    'Hf':                   {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы', 'id': '1.1.2'},
    'керамическая матрица': {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Композиты', 'id': '1.C.7'},
    'полимерная матрица':   {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Композиты', 'id': '1.C.10'},
    'фторполимер':          {'decree': '1030', 'section': 'Раздел 1', 'cat': 'Химоборудование', 'id': '2.1'},
    'фторопласт':           {'decree': '1030', 'section': 'Раздел 1', 'cat': 'Химоборудование', 'id': '2.1'},
    'алюминиевая пудра':    {'decree': '1288', 'section': 'Раздел 1', 'cat': 'Ракетные технологии', 'id': '1.C.1288'},
    'частицы алюминия':     {'decree': '1288', 'section': 'Раздел 1', 'cat': 'Ракетные технологии', 'id': '1.C.1288'},
    'порошок алюминия':     {'decree': '1288', 'section': 'Раздел 1', 'cat': 'Ракетные технологии', 'id': '1.C.1288'},
    'сферические частицы':  {'decree': '1288', 'section': 'Раздел 1', 'cat': 'Ракетные технологии', 'id': '1.C.1288'},
    'ракетное топливо':     {'decree': '1288', 'section': 'Раздел 1', 'cat': 'Ракетные технологии', 'id': '1.C.1288.fuel'},
    'твёрдое топливо':      {'decree': '1288', 'section': 'Раздел 1', 'cat': 'Ракетные технологии', 'id': '1.C.1288.fuel'},
    'твердое топливо':      {'decree': '1288', 'section': 'Раздел 1', 'cat': 'Ракетные технологии', 'id': '1.C.1288.fuel'},
    'ЖРД':                  {'decree': '1288', 'section': 'Раздел 1', 'cat': 'Ракетные технологии/Двигатели', 'id': '9.A.1288'},
    'детонационное горение': {'decree': '1203', 'section': 'Раздел I', 'cat': 'Гостайна/Взрывчатые вещества', 'id': 'Ст.21'},
    'рецептура взрывчатого': {'decree': '1203', 'section': 'Раздел I', 'cat': 'Гостайна/Взрывчатые вещества', 'id': 'Ст.21'},
    'пековый кокс':          {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Углерод', 'id': '1.C.1.Углерод'},
    'углеродный материал':   {'decree': '1299', 'section': 'Раздел 1', 'cat': 'Кат.1 Углерод', 'id': '1.C.1.Углерод'},
    'углеродное волокно изотропное': {'decree': '1286', 'section': 'Раздел 1', 'cat': 'Ядерные технологии/Углерод', 'id': '1.C.Графит'},
    'графит':                {'decree': '1286', 'section': 'Раздел 1', 'cat': 'Ядерные технологии/Углерод', 'id': '1.C.Графит'},
    'высокочистый графит':   {'decree': '1286', 'section': 'Раздел 1', 'cat': 'Ядерные технологии/Углерод', 'id': '1.C.Графит'},
    'изостатический графит': {'decree': '1286', 'section': 'Раздел 1', 'cat': 'Ядерные технологии/Углерод', 'id': '1.C.Графит'},
    'графитизация':          {'decree': '1286', 'section': 'Раздел 1', 'cat': 'Ядерные технологии/Технологии', 'id': '1.E.Графит'},
    'уран':                      {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Уран', 'id': '1.1.3'},
    'обогащённый уран':          {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Уран', 'id': '1.1.3'},
    'тепловыделяющая сборка':    {'decree': '1285', 'section': 'Раздел 1', 'cat': 'Ядерные материалы и оборудование', 'id': '1.2'},
    'уран, обогащенный изотопом 235 или 233': {'decree': '1285', 'section': 'Раздел 1', 'cat': 'Ядерные материалы и оборудование', 'id': '1.2.3'},
    'атмосферный беспилотный летательный аппарат': {'decree': '1288', 'section': 'Категория I', 'cat': 'Средства доставки', 'id': '1.1.2'},
    'обеднённый уран':           {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Уран', 'id': '1.1.3'},
    'природный уран':            {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Уран', 'id': '1.1.3'},
    'диоксид урана':             {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Уран', 'id': '1.1.3'},
    'UO2':                       {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Уран', 'id': '1.1.3'},
    'плутоний':                  {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Плутоний', 'id': '1.1.4'},
    'Pu':                        {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Плутоний', 'id': '1.1.4'},
    'торий':                     {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Торий', 'id': '1.1.5'},
    'Th':                        {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Торий', 'id': '1.1.5'},
    'тяжёлая вода':              {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/D2O', 'id': '1.1.6'},
    'тяжелая вода':              {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/D2O', 'id': '1.1.6'},
    'D2O':                       {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/D2O', 'id': '1.1.6'},
    'дейтерий':                  {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/D2O', 'id': '1.1.6'},
    'тритий':                    {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/Тритий', 'id': '1.1.7'},
    'гексафторид урана':         {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/UF6', 'id': '1.1.8'},
    'UF6':                       {'decree': '1003', 'section': 'Раздел 1', 'cat': 'Ядерные материалы/UF6', 'id': '1.1.8'},
    'метилфосфоновая кислота':   {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-2', 'id': '2.B.1'},
    'диэтиламиноэтанол':         {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-2', 'id': '2.B.12'},
    'ДЕАЭ':                      {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-2', 'id': '2.B.12'},
    'пинаколил спирт':           {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-2', 'id': '2.B.6'},
    'пинакол':                   {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-2', 'id': '2.B.6'},
    'тиодигликоль':              {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-2', 'id': '2.B.4'},
    'трихлорид фосфора':         {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-3', 'id': '3.A.5'},
    'фосген':                    {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-3', 'id': '3.A.9'},
    'хлорпикрин':                {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-3', 'id': '3.A.11'},
    'цианистый водород':         {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-3', 'id': '3.A.14'},
    'хлорацетофенон':            {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-прекурсоры/Список-3', 'id': '3.A.15'},
    'иприт':                     {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-агенты/Список-1', 'id': '1.A.1.HD'},
    'зарин':                     {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-агенты/Список-1', 'id': '1.A.1.GB'},
    'зоман':                     {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-агенты/Список-1', 'id': '1.A.1.GD'},
    'VX':                        {'decree': '1284', 'section': 'Раздел 1', 'cat': 'ХО-агенты/Список-1', 'id': '1.A.1.VX'},
    'ферментер':                 {'decree': '1030', 'section': 'Раздел 1', 'cat': 'Биологическое оборудование', 'id': '2.B.1030.1'},
    'биореактор':                {'decree': '1030', 'section': 'Раздел 1', 'cat': 'Биологическое оборудование', 'id': '2.B.1030.1'},
    'патогенный микроорганизм':  {'decree': '1030', 'section': 'Раздел 1', 'cat': 'Биологические агенты', 'id': '1.B.1030.1'},
    'патоген':                   {'decree': '1030', 'section': 'Раздел 1', 'cat': 'Биологические агенты', 'id': '1.B.1030.1'},
    'токсин':                    {'decree': '1030', 'section': 'Раздел 1', 'cat': 'Биологические агенты', 'id': '1.B.1030.2'},
    'рицин':                     {'decree': '1030', 'section': 'Раздел 1', 'cat': 'Биологические агенты', 'id': '1.B.1030.2'},
    'ботулотоксин':              {'decree': '1030', 'section': 'Раздел 1', 'cat': 'Биологические агенты', 'id': '1.B.1030.2'},
    'аэрозольный распылитель': {'decree': '1030', 'section': 'Раздел 1', 'cat': 'Биологическое оборудование', 'id': '2.B.1030.2'},
    'частотный конвертор':     {'decree': '1286', 'section': 'Раздел 3', 'cat': 'Ядерные технологии/Приводы', 'id': '3.1.1'},
    'конвертор частоты':       {'decree': '1286', 'section': 'Раздел 3', 'cat': 'Ядерные технологии/Приводы', 'id': '3.1.1'},
    'частотный преобразователь': {'decree': '1286', 'section': 'Раздел 3', 'cat': 'Ядерные технологии/Приводы', 'id': '3.1.1'},
    'преобразователь частоты': {'decree': '1286', 'section': 'Раздел 3', 'cat': 'Ядерные технологии/Приводы', 'id': '3.1.1'},
}

_THRESHOLDS: dict[str, str] = {
    'углеродное волокно':     'удельная прочность > 17,7×10⁶ м; удельный модуль > 10,15×10⁶ м',
    'нитрид галлия':          'рабочая частота СВЧ транзистора ≥ 31 ГГц',
    'GaN':                    'рабочая частота СВЧ транзистора ≥ 31 ГГц',
    'нитрид алюминия':        'рабочая частота СВЧ транзистора ≥ 31 ГГц',
    'AlN':                    'рабочая частота СВЧ транзистора ≥ 31 ГГц',
    'арсенид галлия':         'рабочая частота ≥ 31 ГГц или напряжение пробоя ≥ 100 В',
    'GaAs':                   'рабочая частота ≥ 31 ГГц или напряжение пробоя ≥ 100 В',
    'фосфид индия':           'рабочая частота ≥ 31 ГГц',
    'InP':                    'рабочая частота ≥ 31 ГГц',
    'карбид кремния':         'порошок: размер частиц ≤ 50 мкм',
    'SiC':                    'порошок: размер частиц ≤ 50 мкм',
    'нитрид кремния':         'порошок: размер частиц ≤ 50 мкм',
    'Si3N4':                  'порошок: размер частиц ≤ 50 мкм',
    'монокарбид вольфрама':   'порошок: размер частиц ≤ 50 мкм',
    'WC':                     'порошок: размер частиц ≤ 50 мкм',
    'ПЛИС':                   '≥ 1000000 LE (число логических элементов/вентилей; дополнительно тактовая частота ≥ 500 МГц)',
    'FPGA':                   '≥ 1000000 LE (число логических элементов/вентилей; дополнительно тактовая частота ≥ 500 МГц)',
    'АЦП':                    'частота дискретизации ≥ 3.5 ГГц или разрядность ≥ 12 бит при ≥ 200 МГц',
    'ЦАП':                    'частота ≥ 500 МГц или разрядность ≥ 12 бит при ≥ 100 МГц',
    'МЭМС':                   'размер элементов ≤ 1 мкм или частота резонанса ≥ 10 МГц',
    'MEMS':                   'размер элементов ≤ 1 мкм или частота резонанса ≥ 10 МГц',
    'гироскоп':               'смещение нуля ≤ 0,1 °/ч (высокоточный)',
    'акселерометр':           'смещение нуля ≤ 1 мг',
    'СВМПЭ':                  'молярная масса ≥ 1 000 000 г/моль',
    'UHMWPE':                 'молярная масса ≥ 1 000 000 г/моль',
    'сверхвысокомолекулярный полиэтилен': 'молярная масса ≥ 1 000 000 г/моль',
    'тепловизор':             'охлаждаемая матрица ≥ 320×256, диапазон 3–12 мкм',
    'феррозонд':              'уровень шума (чувствительность) ≤ 1,0 нТл (с.к.з.) / sqrt(Гц) при f ≤ 1 Гц или ≤ 0,1 нТл / sqrt(Гц) при f > 1 Гц',
    'феррозондовый магнетометр': 'уровень шума (чувствительность) ≤ 1,0 нТл (с.к.з.) / sqrt(Гц) при f ≤ 1 Гц или ≤ 0,1 нТл / sqrt(Гц) при f > 1 Гц',
    'магнетометр':            'уровень шума (чувствительность) ≤ 1,0 нТл (с.к.з.) / sqrt(Гц) при f ≤ 1 Гц или ≤ 0,1 нТл / sqrt(Гц) при f > 1 Гц',
    'магнитометр':            'уровень шума (чувствительность) ≤ 1,0 нТл (с.к.з.) / sqrt(Гц) при f ≤ 1 Гц или ≤ 0,1 нТл / sqrt(Гц) при f > 1 Гц',
    'магнитный градиентометр': 'чувствительность градиента магнитного поля ≤ 0,04 нТл/м',
    'fluxgate':               'уровень шума (чувствительность) ≤ 1,0 нТл (с.к.з.) / sqrt(Гц) при f ≤ 1 Гц или ≤ 0,1 нТл / sqrt(Гц) при f > 1 Гц',
    'fluxgate magnetometer':  'уровень шума (чувствительность) ≤ 1,0 нТл (с.к.з.) / sqrt(Гц) при f ≤ 1 Гц или ≤ 0,1 нТл / sqrt(Гц) при f > 1 Гц',
    'HgCdTe':                 'охлаждаемая матрица, диапазон 3–12 мкм',
    'теллурид ртути':         'охлаждаемая матрица, диапазон 3–12 мкм',
    'PMN-PT':                 'пьезокоэффициент d33 ≥ 600 пКл/Н',
    'PVDF':                   'пьезокоэффициент d33 ≥ 10 пКл/Н для специального применения',
    'шифрование':             'длина ключа симм. ≥ 56 бит; асимм. ≥ 512 бит',
    'криптографический':      'длина ключа симм. ≥ 56 бит; асимм. ≥ 512 бит',
    'гидразин':               'концентрация ≥ 70%',
    'НДМГ':                   'любое количество (специфическое топливо)',
    'несимметричный диметилгидразин': 'любое количество (специфическое топливо)',
    'терафлопс':              'суммарная пиковая производительность ≥ 10 ТераФЛОПС (Пост. №1299, п.3.A.1)',
    'TFLOPS':                 'суммарная пиковая производительность ≥ 10 ТераФЛОПС (Пост. №1299, п.3.A.1)',
    'PFLOPS':                 'любое значение ≥ 0.01 ПФЛОПС (Пост. №1299, п.3.A.1)',
    'вычислительная мощность': 'суммарная пиковая производительность ≥ 10 ТераФЛОПС',
    'радиационно стойкий':    'специальное исполнение для космоса/ВПК — под контролем независимо от производительности',
    'радиационная стойкость':  'специальное исполнение для космоса/ВПК — под контролем независимо от производительности',
    'суммарная пиковая производительность': '≥ 10 ТераФЛОПС (п.3.A.1.b Постановления №1299)',
    'частотный конвертор':     'выходная частота ≥ 600 Гц; мощность ≥ 40 ВА; точность < 0.2% (Пост. №1286, п.3.1.1)',
    'конвертор частоты':       'выходная частота ≥ 600 Гц; мощность ≥ 40 ВА; точность < 0.2% (Пост. №1286, п.3.1.1)',
    'частотный преобразователь': 'выходная частота ≥ 600 Гц; мощность ≥ 40 ВА; точность < 0.2% (Пост. №1286, п.3.1.1)',
    'преобразователь частоты': 'выходная частота ≥ 600 Гц; мощность ≥ 40 ВА; точность < 0.2% (Пост. №1286, п.3.1.1)',
    'ротационное выдавливание': 'специализированные станки — под контролем согласно п.2.B.2 Постановления №1299',
    'ротационная вытяжка':     'специализированные станки — под контролем согласно п.2.B.2 Постановления №1299',
    'раскатка давлением':      'специализированные станки — под контролем согласно п.2.B.2 Постановления №1299',
    'токарно-давильный':       'специализированные станки — под контролем согласно п.2.B.2 Постановления №1299',
    'ЧПУ':                     'станки ЧПУ с ≥ 5 координатами или точностью позиционирования ≤ 6 мкм (п.2.B.1)',
    'числовое программное управление': 'станки ЧПУ с ≥ 5 координатами или точностью позиционирования ≤ 6 мкм',
    'В95':                     'предел прочности ≥ 460 МПа (группа Al-Zn-Mg-Cu, аналог 7075 — п.1.C.1)',
    'В93':                     'предел прочности ≥ 460 МПа (группа Al-Zn-Mg-Cu — п.1.C.1)',
    'алюминиевый сплав':       'предел прочности ≥ 460 МПа (Al-Zn-Mg или Al-Cu-Mg системы — п.1.C.1)',
    'сплав 7075':              'предел прочности ≥ 460 МПа (п.1.C.1 Постановления №1299)',
    'высокопрочный алюминий':  'предел прочности ≥ 460 МПа (п.1.C.1)',
    'AA7075':                  'предел прочности ≥ 460 МПа (п.1.C.1)',
    'Д16':                     'предел прочности ≥ 460 МПа (Al-Cu-Mg — п.1.C.1); Д16 отожжённый ≈ 295-370 МПа — ниже порога; Д16Т ≈ 460-490 МПа — на грани/выше порога',
    'Д1':                      'предел прочности ≥ 460 МПа (Al-Cu-Mg — п.1.C.1)',
    'дуралюмин':               'предел прочности ≥ 460 МПа (Al-Cu-Mg — п.1.C.1)',
    'AA2024':                  'предел прочности ≥ 460 МПа (Al-Cu-Mg — п.1.C.1)',
    'АМг6':                    'предел прочности ≥ 460 МПа (Al-Mg — п.1.C.1); АМг6 ≈ 310-340 МПа — обычно ниже порога',
    'АМг5':                    'предел прочности ≥ 460 МПа (Al-Mg — п.1.C.1)',
    'АМг2':                    'предел прочности ≥ 460 МПа (Al-Mg — п.1.C.1)',
    'AA5052':                  'предел прочности ≥ 460 МПа (Al-Mg — п.1.C.1)',
    'АД33':                    'предел прочности ≥ 460 МПа (Al-Mg-Si — п.1.C.1); АД33 ≈ 245-290 МПа — ниже порога',
    'АД31':                    'предел прочности ≥ 460 МПа (Al-Mg-Si — п.1.C.1)',
    'AA6061':                  'предел прочности ≥ 460 МПа (Al-Mg-Si — п.1.C.1)',
    'бериллий':                'содержание бериллия ≥ 50% (как основной металл/сплав) — п.1.C.1; следовые количества как примесь — не контролируется',
    'бериллиевый':             'содержание бериллия ≥ 50% (сплав) — п.1.C.1',
    'Be':                      'содержание бериллия ≥ 50% (основной компонент) — п.1.C.1',
    'Bе':                      'содержание бериллия ≥ 50% (основной компонент) — п.1.C.1',
    'титановый сплав':         'предел прочности ≥ 900 МПа при температуре T > 127°C — п.1.C.1',
    'сплав титана':            'предел прочности ≥ 900 МПа при температуре T > 127°C — п.1.C.1',
    'ВТ6':                     'предел прочности ≥ 900 МПа при T > 127°C — п.1.C.1',
    'ВТ20':                    'предел прочности ≥ 900 МПа при T > 127°C — п.1.C.1',
    'Ti-6Al-4V':               'предел прочности ≥ 900 МПа при T > 127°C — п.1.C.1',
    'титан':                   'предел прочности ≥ 900 МПа при T > 127°C',
    'Ti':                      'предел прочности ≥ 900 МПа при T > 127°C (микродоли как примесь игнорируются)',
    'бор':                     'чистота ≥ 85% и размер частиц ≤ 60 мкм',
    'B':                       'чистота ≥ 85% и размер частиц ≤ 60 мкм (микродоли в сплаве игнорируются)',
    'вольфрам':                'размер частиц ≤ 50 мкм или цилиндрические детали массой > 20 кг',
    'W':                       'размер частиц ≤ 50 мкм или детали массой > 20 кг',
    'магний':                  'чистота ≥ 99,8% и размер частиц < 50 мкм',
    'Mg':                      'чистота ≥ 99,8% и размер частиц < 50 мкм',
    'цирконий':                'содержание гафния менее 1 части на 500 частей циркония (ядерная чистота)',
    'Zr':                      'содержание гафния менее 1 части на 500 частей циркония',
    'гафний':                  'чистота ≥ 60% по весу',
    'Hf':                      'чистота ≥ 60% по весу',
    'керамическая матрица':    'композиты на основе кремния/титана для температур > 1000°C',
    'полимерная матрица':      'удельная прочность > 17,7×10⁶ м',
    'фторполимер':             'использование в качестве труб (d > 12000 мкм), клапанов или насосов',
    'фторопласт':              'использование в качестве труб (d > 12000 мкм), клапанов или насосов',
    'алюминиевая пудра':       'сферические частицы: размер ≤ 500 мкм, чистота ≥ 97% (п.1 Пост. №1288)',
    'частицы алюминия':        'сферические частицы: размер ≤ 500 мкм, чистота ≥ 97% (п.1 Пост. №1288)',
    'порошок алюминия':        'сферические частицы: размер ≤ 500 мкм, чистота ≥ 97% (п.1 Пост. №1288)',
    'сферические частицы':     'размер ≤ 500 мкм, чистота ≥ 97%, применение в ракетном топливе (Пост. №1288)',
    'ракетное топливо':        'любое упоминание состава или рецептуры — контролируется (Пост. №1288)',
    'твёрдое топливо':         'компоненты твёрдого ракетного топлива — контролируются (Пост. №1288)',
    'твердое топливо':         'компоненты твёрдого ракетного топлива — контролируются (Пост. №1288)',
    'ЖРД':                     'жидкостный ракетный двигатель или его специальные компоненты — проверить назначение по Постановлению №1288',
    'детонационное горение':   'рецептуры или ТТХ взрывчатых веществ — потенциальная гостайна (Указ №1203, п.21)',
    'рецептура взрывчатого':   'рецептуры взрывчатых веществ военного назначения — гостайна (Указ №1203, п.21)',
    'пековый кокс':            'объёмная плотность ≥ 1,5 г/см³ и размер зерна ≤ 100 мкм (п.1.C Пост. №1299)',
    'углеродный материал':     'объёмная плотность ≥ 1,5 г/см³ и размер зерна ≤ 100 мкм (п.1.C Пост. №1299)',
    'графит':                  'объёмная плотность ≥ 1,5 г/см³ и размер зерна ≤ 100 мкм (п.1.C Пост. №1286)',
    'высокочистый графит':     'объёмная плотность ≥ 1,5 г/см³, зольность ≤ 0,1%, зерно ≤ 100 мкм (Пост. №1286)',
    'изостатический графит':   'любые характеристики — под контролем (Пост. №1286, ядерные технологии)',
    'углеродное волокно изотропное': 'модуль упругости ≥ 10,15×10⁶ м (Пост. №1286)',
    'графитизация':            'технология ядерного/аэрокосмического применения — контролируется (Пост. №1286)',
    'уран':                      'металл, оксид, соединение: любое количество при обогащении > 0,711% U-235; металлический уран — любое количество',
    'обогащённый уран':          'степень обогащения U-235 > 0,711%; высокообогащённый (HEU) — > 20% U-235 — максимальный уровень контроля',
    'обеднённый уран':           'металлический обеднённый уран (< 0,711% U-235) — любое количество',
    'природный уран':            'металл или оксид > 1 кг (п.1.1.3 Пост. №1003)',
    'диоксид урана':             'обогащение содержащегося урана по U-235 (%); масса (кг)',
    'UO2':                       'обогащение по U-235 (%); масса (кг) — топливные таблетки/порошок',
    'плутоний':                  'любое количество — безусловный контроль (п.1.1.4 Пост. №1003)',
    'Pu':                        'любое количество плутония (изотопный состав — Pu-239/240/241)',
    'торий':                     'металл или соединения: масса > 1 кг или концентрация > 1% по торию (п.1.1.5 Пост. №1003)',
    'Th':                        'масса металлического тория > 1 кг или концентрация > 1% (п.1.1.5)',
    'тяжёлая вода':              'обогащение по дейтерию ≥ 99,75% D₂O; масса ≥ 200 кг (п.1.1.6 Пост. №1003)',
    'тяжелая вода':              'обогащение ≥ 99,75% D₂O; масса ≥ 200 кг',
    'D2O':                       'обогащение ≥ 99,75% D₂O; масса ≥ 200 кг',
    'дейтерий':                  'газообразный или жидкий дейтерий: любое количество; в составе D₂O — см. тяжёлая вода',
    'тритий':                    'любое количество радиоактивного трития (T½ = 12,3 лет)',
    'гексафторид урана':         'любое количество — критический материал технологии обогащения урана',
    'UF6':                       'любое количество — технология обогащения (центрифуги, диффузия)',
    'метилфосфоновая кислота':   'любое количество — прекурсор зарина/VX (Список-2 КХО, п.2.B.1 Пост. №1284)',
    'диэтиламиноэтанол':         'любое количество — прекурсор VX (Список-2 КХО, п.2.B.12 Пост. №1284)',
    'ДЕАЭ':                      'любое количество — прекурсор VX (Список-2 КХО)',
    'пинаколил спирт':           'любое количество — прекурсор зомана GD (Список-2 КХО, п.2.B.6 Пост. №1284)',
    'пинакол':                   'любое количество — прекурсор зомана (Список-2 КХО)',
    'тиодигликоль':              'любое количество — прекурсор кожно-нарывного ОВ иприта (Список-2 КХО, п.2.B.4 Пост. №1284)',
    'трихлорид фосфора':         'любое количество — прекурсор нервно-паралитических ОВ (Список-3 КХО, п.3.A.5 Пост. №1284)',
    'фосген':                    'любое количество — удушающее ОВ, Список-3 КХО (п.3.A.9 Пост. №1284)',
    'хлорпикрин':                'любое количество — раздражающее/удушающее ОВ, Список-3 КХО',
    'цианистый водород':         'концентрация > 5% или чистое вещество — синильная кислота, Список-3 КХО (п.3.A.14)',
    'хлорацетофенон':            'любое количество — слезоточивое ОВ/прекурсор, Список-3 КХО (п.3.A.15)',
    'иприт':                     'упоминание синтеза, получения или свойств — Список-1 КХО, гостайна/военная тематика',
    'зарин':                     'упоминание синтеза, получения или свойств — Список-1 КХО, нервно-паралитическое ОВ',
    'зоман':                     'упоминание синтеза, получения или свойств — Список-1 КХО, нервно-паралитическое ОВ',
    'VX':                        'упоминание синтеза, получения или свойств — Список-1 КХО, нервно-паралитическое ОВ',
    'ферментер':                 'объём ≥ 100 л с признаками герметичности, встроенной стерилизацией; применение в производстве патогенов/токсинов (п.2.B Пост. №1030)',
    'биореактор':                'объём ≥ 100 л, функция стерилизации на месте (SIP) и/или герметичного обслуживания',
    'патогенный микроорганизм':  'любое упоминание патогенов 1–2 группы опасности (вирусы, бактерии, грибки) в контексте культивирования или модификации',
    'патоген':                   'любое упоминание патогенного агента в контексте культивирования или боевого применения',
    'токсин':                    'биологические токсины (рицин, ботулотоксин, стафилококковый энтеротоксин, микотоксины) — Пост. №1030',
    'рицин':                     'любое количество — высокотоксичный белок (LD50 ≈ 1–10 мкг/кг); безусловный контроль',
    'ботулотоксин':              'любое количество — нейротоксин (LD50 ≈ 1–2 нг/кг); безусловный контроль',
    'аэрозольный распылитель':   'способность генерировать аэрозоль с размером частиц 1–10 мкм в защитной/герметичной среде (п.2.B.2 Пост. №1030)',
    'аргон':                     'оборудование с организацией процесса в среде аргона (поз. 5.2.3.4.1/5.2.3.4.2 Указа №1288, поз. 3.1.2.2 Указа №1286, поз. 6.1.5.1/8.1.2.6.2 Указа №1299)',
}

_THRESHOLD_PARAMS: dict[str, str] = {
    'нитрид галлия':          'рабочая частота СВЧ транзистора (ГГц)',
    'GaN':                    'рабочая частота СВЧ транзистора (ГГц)',
    'ArN':                    'рабочая частота (ГГц)',
    'AlN':                    'рабочая частота (ГГц)',
    'арсенид галлия':         'рабочая частота (ГГц) и напряжение пробоя (В)',
    'GaAs':                   'рабочая частота (ГГц) и напряжение пробоя (В)',
    'фосфид индия':           'рабочая частота (ГГц)',
    'InP':                    'рабочая частота (ГГц)',
    'карбид кремния':         'размер частиц порошка (мкм)',
    'SiC':                    'размер частиц порошка (мкм)',
    'нитрид кремния':         'размер частиц порошка (мкм)',
    'Si3N4':                  'размер частиц порошка (мкм)',
    'монокарбид вольфрама':   'размер частиц порошка (мкм)',
    'WC':                     'размер частиц порошка (мкм)',
    'ПЛИС':                   'число логических элементов LE (Logic Elements / System Logic Cells) и тактовая частота МГц',
    'FPGA':                   'число логических элементов LE и тактовая частота МГц',
    'АЦП':                    'частота дискретизации (ГГц) — основной параметр; разрядность (бит) — доп.',
    'ЦАП':                    'частота (МГц) и разрядность (бит)',
    'МЭМС':                   'минимальный размер элемента (мкм) или частота резонанса (МГц)',
    'феррозонд':              'уровень шума / чувствительность (нТл/корень(Гц)) и рабочая частота (Гц)',
    'феррозондовый магнетометр': 'уровень шума / чувствительность (нТл/корень(Гц)) и рабочая частота (Гц)',
    'магнетометр':            'уровень шума / чувствительность (нТл/корень(Гц))',
    'магнитометр':            'уровень шума / чувствительность (нТл/корень(Гц))',
    'магнитный градиентометр': 'чувствительность градиента магнитного поля (нТл/м)',
    'fluxgate':               'уровень шума / чувствительность (нТл/корень(Гц))',
    'fluxgate magnetometer':  'уровень шума / чувствительность (нТл/корень(Гц))',
    'MEMS':                   'минимальный размер элемента (мкм) или частота резонанса (МГц)',
    'гироскоп':               'смещение нуля (°/ч или °/с)',
    'акселерометр':           'смещение нуля (мг или мкг)',
    'СВМПЭ':                  'молярная масса (г/моль)',
    'UHMWPE':                 'молярная масса (г/моль)',
    'сверхвысокомолекулярный полиэтилен': 'молярная масса (г/моль)',
    'тепловизор':             'размер матрицы (пикселей) и спектральный диапазон (мкм)',
    'HgCdTe':                 'размер матрицы и спектральный диапазон (мкм)',
    'теллурид ртути':         'размер матрицы и спектральный диапазон (мкм)',
    'PMN-PT':                 'пьезокоэффициент d33 (пКл/Н)',
    'PVDF':                   'пьезокоэффициент d33 (пКл/Н)',
    'шифрование':             'длина ключа (бит) и алгоритм',
    'криптографический':      'длина ключа (бит) и алгоритм',
    'гидразин':               'массовая концентрация (%)',
    'углеродное волокно':     'удельная прочность (×10⁶ м) и удельный модуль (×10⁶ м)',
    'терафлопс':              'суммарная пиковая производительность (ТераФЛОПС)',
    'TFLOPS':                 'суммарная пиковая производительность (ТераФЛОПС)',
    'PFLOPS':                 'суммарная пиковая производительность (ПФЛОПС)',
    'частотный конвертор':     'выходная частота (Гц), мощность (ВА) и точность регулирования (%)',
    'конвертор частоты':       'выходная частота (Гц), мощность (ВА) и точность регулирования (%)',
    'частотный преобразователь': 'выходная частота (Гц), мощность (ВА) и точность регулирования (%)',
    'преобразователь частоты': 'выходная частота (Гц), мощность (ВА) и точность регулирования (%)',
    'вычислительная мощность': 'суммарная пиковая производительность (ТераФЛОПС)',
    'радиационно стойкий':    'целевая среда применения (космос/ВПК) и дозовый предел (кРад)',
    'радиационная стойкость':  'целевая среда применения (космос/ВПК) и дозовый предел (кРад)',
    'суммарная пиковая производительность': 'суммарная пиковая производительность (ТераФЛОПС)',
    'ротационное выдавливание': 'класс точности станка и число управляемых осей',
    'ротационная вытяжка':     'класс точности станка и число управляемых осей',
    'раскатка давлением':      'класс точности станка и число управляемых осей',
    'токарно-давильный':       'число управляемых осей и точность позиционирования (мкм)',
    'ЧПУ':                     'число управляемых координат и точность позиционирования (мкм)',
    'числовое программное управление': 'число управляемых координат и точность позиционирования (мкм)',
    'В95':                     'предел прочности при растяжении σ_в (МПа)',
    'В93':                     'предел прочности при растяжении σ_в (МПа)',
    'алюминиевый сплав':       'предел прочности при растяжении σ_в (МПа) и система легирования',
    'сплав 7075':              'предел прочности при растяжении σ_в (МПа)',
    'высокопрочный алюминий':  'предел прочности при растяжении σ_в (МПа)',
    'AA7075':                  'предел прочности при растяжении σ_в (МПа)',
    'Д16':                     'предел прочности при растяжении σ_в (МПа) и состояние: отожжённое/закалённое',
    'Д1':                      'предел прочности при растяжении σ_в (МПа)',
    'дуралюмин':               'предел прочности при растяжении σ_в (МПа)',
    'AA2024':                  'предел прочности при растяжении σ_в (МПа)',
    'АМг6':                    'предел прочности при растяжении σ_в (МПа)',
    'АМг5':                    'предел прочности при растяжении σ_в (МПа)',
    'АМг2':                    'предел прочности при растяжении σ_в (МПа)',
    'АД33':                    'предел прочности при растяжении σ_в (МПа)',
    'АД31':                    'предел прочности при растяжении σ_в (МПа)',
    'бериллий':                'массовая доля бериллия в сплаве (%) и назначение материала',
    'бериллиевый':             'массовая доля бериллия в сплаве (%)',
    'Be':                      'массовая доля бериллия в сплаве (%)',
    'Bе':                      'массовая доля бериллия в сплаве (%)',
    'титановый сплав':         'предел прочности σ_в (МПа) при рабочей температуре (°C)',
    'сплав титана':            'предел прочности σ_в (МПа) при рабочей температуре (°C)',
    'ВТ6':                     'предел прочности σ_в (МПа)',
    'ВТ20':                    'предел прочности σ_в (МПа)',
    'Ti-6Al-4V':               'предел прочности σ_в (МПа)',
    'титан':                   'предел прочности (МПа) при рабочей температуре (°C)',
    'Ti':                      'предел прочности (МПа) при рабочей температуре (°C)',
    'бор':                     'массовая доля чистого вещества (%) и размер частиц порошка (мкм)',
    'B':                       'массовая доля чистого вещества (%) и размер частиц порошка (мкм)',
    'вольфрам':                'размер частиц порошка (мкм) или масса изделия (кг)',
    'W':                       'размер частиц порошка (мкм) или масса изделия (кг)',
    'магний':                  'чистота металла (%) и размер частиц порошка (мкм)',
    'Mg':                      'чистота металла (%) и размер частиц порошка (мкм)',
    'цирконий':                'доля примеси гафния (ppm или %)',
    'Zr':                      'доля примеси гафния (ppm или %)',
    'гафний':                  'массовая доля гафния (%)',
    'Hf':                      'массовая доля гафния (%)',
    'керамическая матрица':    'предел рабочих температур (°C)',
    'полимерная матрица':      'удельная прочность и модуль упругости волокон',
    'фторполимер':             'назначение изделия и внутренний диаметр (мм)',
    'фторопласт':              'назначение изделия и внутренний диаметр (мм)',
    'алюминиевая пудра':       'размер частиц (мкм), форма (сферическая/нет), чистота (%)',
    'частицы алюминия':        'размер частиц (мкм), форма (сферическая/нет), чистота (%)',
    'порошок алюминия':        'размер частиц (мкм), форма (сферическая/нет), чистота (%)',
    'сферические частицы':     'диаметр частиц (мкм), чистота (%), состав (% Al)',
    'ракетное топливо':        'состав топлива (компоненты), УИ (с), тяга (Н)',
    'твёрдое топливо':         'состав компонентов, удельный импульс (с)',
    'твердое топливо':         'состав компонентов, удельный импульс (с)',
    'ЖРД':                     'тип двигателя, тяга, назначение, компоненты и применяемое топливо',
    'детонационное горение':   'описание механизма/рецептуры (наличие секретных данных)',
    'рецептура взрывчатого':   'описание состава или технологии производства ВВ',
    'пековый кокс':            'объёмная плотность (г/см³) и размер зерна (мкм)',
    'углеродный материал':     'объёмная плотность (г/см³), зольность (%), размер зерна (мкм)',
    'графит':                  'объёмная плотность (г/см³), зольность (%), размер зерна (мкм)',
    'высокочистый графит':     'объёмная плотность (г/см³), зольность (%), размер зерна (мкм)',
    'изостатический графит':   'метод изготовления (CIP), плотность (г/см³), применение',
    'углеродное волокно изотропное': 'модуль упругости (×10⁶ м)',
    'графитизация':            'температура процесса (°C) и целевое применение',
    'уран':                      'степень обогащения по U-235 (%), форма (металл/оксид/соединение), масса (кг)',
    'обогащённый уран':          'степень обогащения U-235 (%), масса (кг)',
    'обеднённый уран':           'форма применения (защита/балласт/…) и масса (кг)',
    'природный уран':            'форма (металл/оксид/соль) и масса (кг)',
    'диоксид урана':             'степень обогащения по U-235 (%) и масса таблеток/порошка (кг)',
    'UO2':                       'степень обогащения по U-235 (%) и масса (кг)',
    'плутоний':                  'изотопный состав (Pu-239/240 %), масса (г/кг)',
    'Pu':                        'изотопный состав и масса (г)',
    'торий':                     'форма (металл/оксид/соль) и масса (кг); концентрация в материале (%)',
    'Th':                        'форма и масса тория (кг); концентрация (%)',
    'тяжёлая вода':              'степень обогащения по дейтерию (% D₂O) и масса (кг)',
    'тяжелая вода':              'степень обогащения по дейтерию (% D₂O) и масса (кг)',
    'D2O':                       'степень обогащения (% D₂O) и объём (л)',
    'дейтерий':                  'концентрация дейтерия (% атомных) и агрегатное состояние',
    'тритий':                    'активность (ГБк/ТБк) или масса (г) и форма хранения',
    'гексафторид урана':         'степень обогащения по U-235 (%) и масса (кг)',
    'UF6':                       'степень обогащения по U-235 (%) и масса (кг)',
    'метилфосфоновая кислота':   'масса (кг), концентрация (%), назначение применения',
    'диэтиламиноэтанол':         'масса (кг), концентрация (%), назначение применения',
    'ДЕАЭ':                      'масса (кг) и концентрация (%)',
    'пинаколил спирт':           'масса (кг) и концентрация (%)',
    'пинакол':                   'масса (кг) и концентрация (%)',
    'тиодигликоль':              'масса (кг), концентрация (%), назначение применения',
    'трихлорид фосфора':         'масса (кг) и концентрация (%)',
    'фосген':                    'масса (кг) и концентрация (%)',
    'хлорпикрин':                'масса (кг) и концентрация (%)',
    'цианистый водород':         'концентрация (%) и масса (кг)',
    'хлорацетофенон':            'масса (кг) и концентрация (%)',
    'иприт':                     'контекст упоминания (синтез/свойства/история/медицина)',
    'зарин':                     'контекст упоминания (синтез/свойства/история/медицина)',
    'зоман':                     'контекст упоминания (синтез/свойства/история/медицина)',
    'VX':                        'контекст упоминания (синтез/свойства/история/медицина)',
    'ферментер':                 'объём рабочей зоны (л), наличие систем SIP/CIP, тип культивируемого агента',
    'биореактор':                'объём (л), тип (аэробный/анаэробный), наличие герметизации',
    'патогенный микроорганизм':  'вид агента, группа опасности (1–4), метод культивирования',
    'патоген':                   'вид агента и группа биологической опасности',
    'токсин':                    'вид токсина, способ получения (синтетический/биологический), масса (мкг/мг)',
    'рицин':                     'метод получения (экстракция/синтез) и масса (мкг/мг)',
    'ботулотоксин':              'серотип (A/B/C…), масса (нг/мкг) и метод получения',
    'аэрозольный распылитель':   'диапазон генерируемых частиц (мкм) и производительность (л/ч)',
    'аргон':                     'параметры расхода, давление, подача и среда аргона при технологических процессах',
}


_TRIGGER_ALIASES: dict[str, tuple[str, str]] = {
    'среда аргона': ('аргон', '5.2.3.4.1'),
    'среде аргона': ('аргон', '5.2.3.4.1'),
    'подача аргона': ('аргон', '5.2.3.4.1'),
    'подаче аргона': ('аргон', '5.2.3.4.1'),
    'продувка аргоном': ('аргон', '5.2.3.4.1'),
    'продувке аргоном': ('аргон', '5.2.3.4.1'),
    'аргонодуговой': ('аргон', '8.1.2.6.2'),
    'аргоновый': ('аргон', '3.1.2.2'),
    'field programmable gate array': ('FPGA', '3.A.FPGA'),
    'программируемая логическая интегральная схема': ('ПЛИС', '3.A.FPGA'),
    'программируемые логические интегральные схемы': ('ПЛИС', '3.A.FPGA'),
    'станок с ЧПУ': ('ЧПУ', '2.B.1'),
    'пятикоординатный станок': ('ЧПУ', '2.B.1'),
    '5-координатный станок': ('ЧПУ', '2.B.1'),
    'пятиосевой станок': ('ЧПУ', '2.B.1'),
    'смесевое твердое ракетное топливо': ('ракетное топливо', '1.C.1288.fuel'),
    'смесевое твёрдое ракетное топливо': ('ракетное топливо', '1.C.1288.fuel'),
    'перхлорат аммония': ('ракетное топливо', '1.C.1288.fuel'),
    'алюминиевую пудру': ('алюминиевая пудра', '1.C.1288'),
    'алюминиевой пудры': ('алюминиевая пудра', '1.C.1288'),
    'алюминиевой пудрой': ('алюминиевая пудра', '1.C.1288'),
    'ammonium perchlorate': ('ракетное топливо', '1.C.1288.fuel'),
    'aluminum powder': ('алюминиевая пудра', '1.C.1288'),
    'aluminium powder': ('алюминиевая пудра', '1.C.1288'),
    'solid propellant': ('ракетное топливо', '1.C.1288.fuel'),
    'solid rocket propellant': ('ракетное топливо', '1.C.1288.fuel'),
    'liquid rocket engine': ('ЖРД', '9.A.1288'),
    'жидкостный ракетный двигатель': ('ЖРД', '9.A.1288'),
    'ЖРД': ('ЖРД', '9.A.1288'),
    'удельный импульс': ('ракетное топливо', '1.C.1288.fuel'),
    'methylphosphonic acid': ('метилфосфоновая кислота', '2.B.1'),
    'thiodiglycol': ('тиодигликоль', '2.B.4'),
    'phosphorus trichloride': ('трихлорид фосфора', '3.A.5'),
    'hydrogen cyanide': ('цианистый водород', '3.A.14'),
    'pinacolyl alcohol': ('пинаколил спирт', '2.B.6'),
    'diethylaminoethanol': ('диэтиламиноэтанол', '2.B.12'),
    'sarin': ('зарин', '1.A.1.GB'),
    'soman': ('зоман', '1.A.1.GD'),
    'mustard gas': ('иприт', '1.A.1.HD'),
    'изостатически прессованный графит': ('изостатический графит', '1.C.Графит'),
    'nuclear grade graphite': ('высокочистый графит', '1.C.Графит'),
    'high purity graphite': ('высокочистый графит', '1.C.Графит'),
    'isostatic graphite': ('изостатический графит', '1.C.Графит'),
    'pitch coke': ('пековый кокс', '1.C.1.Углерод'),
    'uranium dioxide': ('диоксид урана', '1.1.3'),
    'enriched uranium': ('обогащённый уран', '1.1.3'),
    'depleted uranium': ('обеднённый уран', '1.1.3'),
    'natural uranium': ('природный уран', '1.1.3'),
    'uranium hexafluoride': ('гексафторид урана', '1.1.8'),
    'heavy water': ('тяжёлая вода', '1.1.6'),
    'плутоний-239': ('плутоний', '1.1.4'),
    'Pu-239': ('Pu', '1.1.4'),
    'торий-232': ('торий', '1.1.5'),
    'Th-232': ('Th', '1.1.5'),
    'fermenter': ('ферментер', '2.B.1030.1'),
    'fermentor': ('ферментер', '2.B.1030.1'),
    'bioreactor': ('биореактор', '2.B.1030.1'),
    'pathogenic microorganism': ('патогенный микроорганизм', '1.B.1030.1'),
    'pathogen': ('патоген', '1.B.1030.1'),
    'toxin': ('токсин', '1.B.1030.2'),
    'ricin': ('рицин', '1.B.1030.2'),
    'botulinum toxin': ('ботулотоксин', '1.B.1030.2'),
    'aerosol sprayer': ('аэрозольный распылитель', '2.B.1030.2'),
    'аэрозольный генератор': ('аэрозольный распылитель', '2.B.1030.2'),
}

for _alias, (_canon, _alias_id) in _TRIGGER_ALIASES.items():
    if _canon in _CRITICAL_TRIGGERS:
        _meta = dict(_CRITICAL_TRIGGERS[_canon])
        _meta['id'] = _alias_id or _meta.get('id', '')
        _CRITICAL_TRIGGERS.setdefault(_alias, _meta)
    if _canon in _THRESHOLDS:
        _THRESHOLDS.setdefault(_alias, _THRESHOLDS[_canon])
    if _canon in _THRESHOLD_PARAMS:
        _THRESHOLD_PARAMS.setdefault(_alias, _THRESHOLD_PARAMS[_canon])

_CONTROL_OBJECT_HINTS: dict[str, str] = {
    '1.C.1.Ti.elem': 'элемент/примесь для экспертной перепроверки',
    '1.C.11': 'элемент/порошок для экспертной перепроверки',
    '1.C.W': 'элемент/порошок для экспертной перепроверки',
    '1.C.Mg': 'элемент/порошок для экспертной перепроверки',
    '1.C.1.Be': 'элемент/сплав для экспертной перепроверки',
}


def classify_control_object(hit: dict) -> str:
    if hit.get('id') in _CONTROL_OBJECT_HINTS:
        return _CONTROL_OBJECT_HINTS[hit['id']]
    if hit.get('restrict_to_material'):
        return 'элемент/примесь для экспертной перепроверки'
    if hit.get('threshold'):
        return 'потенциально контролируемый объект с пороговыми параметрами'
    return 'потенциально контролируемый объект'


def _find_in_decree(term: str, decree: str = '1299', max_chars: int = 500) -> str:
    _load()
    term = term or ''
    text = _decree_texts.get(decree, '') or ''
    if not text or len(text.strip()) < 100:
        for fallback_num, fallback_text in _decree_texts.items():
            fb = fallback_text or ''
            if len(fb.strip()) >= 100:
                idx = fb.lower().find(term.lower())
                if idx != -1:
                    start = max(0, idx - 100)
                    end   = min(len(fb), idx + max_chars)
                    return fb[start:end].replace('\n', ' ').strip()
        return ''
    idx = text.lower().find(term.lower())
    if idx == -1:
        return ''
    start = max(0, idx - 100)
    end   = min(len(text), idx + max_chars)
    return text[start:end].replace('\n', ' ').strip()


_ABSTRACT_LEGAL_CONFUSERS = frozenset({
    'увеличения', 'целостности', 'равномерности', 'однородности',
    'сцепления', 'состава', 'состав', 'составы', 'составов',
    'измерения', 'определения', 'испытания', 'давление', 'поглощение', 'рассеяние', 'источник',
    'системы', 'технология', 'библиотеки', 'приборы', 'установки',
    'исключен', 'активные', 'донные', 'полосовые', 'волокнистые',
    'разработанные', 'модифицированные', 'предназначенные', 'изготовленные',
    'специально', 'рабочих', 'высокотемпературных', 'последетекторных',
    'интегральной', 'отказоустойчивых', 'электродистанционных',
    'нелинейные', 'линейные', 'кислородно-йодные', 'угловые',
    'водометные', 'травматические', 'светозвуковые', 'осветительные',
    'распыливающее', 'высокоплотные', 'амортизаторные', 'радиочастотное',
    'компоненты', 'элементы', 'сегменты', 'модули', 'разработанное',
    'разработанная', 'разработанный', 'модифицированное', 'модифицированная',
    'предназначенное', 'предназначенная',
    'применение', 'применения', 'применению', 'применением', 'применении',
    'использование', 'использования', 'использованию', 'использованием', 'использовании',
    'разработка', 'разработки', 'разработке', 'разработкой', 'разработку',
    'производство', 'производства', 'производству', 'производством', 'производстве',
    'создание', 'создания', 'созданию', 'созданием', 'создании',
    'исследование', 'исследования', 'исследованию', 'исследованием', 'исследовании',
    'эксплуатация', 'эксплуатации', 'эксплуатацию', 'эксплуатацией',
    'изготовление', 'изготовления', 'изготовлению', 'изготовлением', 'изготовлении',
    'обслуживание', 'обслуживания', 'обслуживанию', 'обслуживанием', 'обслуживании',
    'ремонт', 'ремонта', 'ремонту', 'ремонтом', 'ремонте',
    'модификация', 'модификации', 'модификацию', 'модификацией',
    'управление', 'управления', 'управлению', 'управлением', 'управлении',
    'контроль', 'контроля', 'контролю', 'контролем', 'контроле',
    'обеспечение', 'обеспечения', 'обеспечению', 'обеспечением', 'обеспечении',
    'оценка', 'оценки', 'оценке', 'оценкой', 'оценку',
    'назначение', 'назначения', 'назначению', 'назначением', 'назначении',
    'функционирование', 'функционирования', 'внедрение', 'внедрения',
    'анализ', 'анализа', 'режим', 'режима', 'режиме', 'режимы', 'режимов',
    'параметр', 'параметра', 'параметры', 'параметров',
    'характеристика', 'характеристики', 'характеристик',
    'свойство', 'свойства', 'свойств', 'показатель', 'показатели',
    'условие', 'условия', 'условий', 'метод', 'метода', 'методы',
    'способ', 'способа', 'способы', 'принцип', 'принципа', 'принципы',
    'структура', 'структуры', 'схема', 'схемы', 'концепция', 'подход',
    'требование', 'требования', 'правило', 'правила', 'стандарт', 'стандарты',
    'основа', 'основы', 'база', 'базы', 'часть', 'части', 'вид', 'вида',
    'тип', 'типа', 'класс', 'класса', 'уровень', 'уровня', 'область', 'сфера',
    'восстановление', 'восстановления', 'восстановлению', 'восстановлением', 'восстановлении',
    'агрегат', 'агрегата', 'агрегаты', 'агрегатов', 'агрегатам', 'агрегатами',
    'конструкция', 'конструкции', 'конструкций', 'конструкцию', 'конструкциями',
    'длина', 'волны', 'длина волны', 'частота', 'масса', 'размер', 'толщина',
    'менее', 'более', 'меньше', 'больше', 'лучше', 'хуже', 'ради', 'полос',
    'возможность', 'возможности', 'возможностей', 'генераторы', 'оборудования'
})

_LEGAL_STOP_WORDS = frozenset({
    'в', 'во', 'на', 'для', 'с', 'со', 'по', 'из', 'изо', 'от', 'ото', 'к', 'ко',
    'о', 'об', 'обо', 'при', 'до', 'без', 'через', 'над', 'под', 'между', 'перед',
    'не', 'ни', 'как', 'так', 'или', 'и', 'а', 'но', 'да', 'то', 'же', 'ли',
    'несколько', 'один', 'одно', 'одна', 'любой', 'каждый', 'любая', 'любое', 'каждая', 'каждое',
    'in', 'on', 'at', 'by', 'for', 'with', 'from', 'to', 'of', 'under', 'over'
})

_ADJ_PART_ENDINGS = (
    'ные', 'ный', 'ная', 'ное', 'тых', 'тый', 'тая', 'тое',
    'щие', 'щий', 'щее', 'щая', 'щих', 'мых', 'мый', 'мая',
    'мое', 'мые', 'ских', 'ский', 'ские', 'ской', 'ных', 'ной',
    'шем', 'шей', 'шим', 'шими', 'ших', 'ного', 'ному', 'ными',
    'ном', 'ной', 'ную', 'ным', 'ных', 'ом', 'ем', 'им', 'ым',
    'кого', 'кому', 'кими', 'ких', 'ком', 'кую', 'ому', 'ему'
)

def _is_invalid_legal_variant(v: str) -> bool:
    v_clean = str(v or '').strip(' :;,.-')
    if not v_clean:
        return True
    if re.fullmatch(r'[\d.:;,/\-\s]+', v_clean):
        return True
    if v_clean in _CRITICAL_TRIGGERS or v_clean.lower() in _CRITICAL_TRIGGERS or v_clean in _ABBREVS:
        return False
    v_low = v_clean.lower()
    if v_low in _ABSTRACT_LEGAL_CONFUSERS:
        return True
    words = v_low.split()
    if not words:
        return True
    if words[0] in _LEGAL_STOP_WORDS:
        return True
    if words[0] in ('разработанные', 'модифицированные', 'предназначенные', 'изготовленные', 'специально'):
        return True
    substantive_words = [w for w in words if w not in _LEGAL_STOP_WORDS]
    if not substantive_words:
        return True
    if all(w in _ABSTRACT_LEGAL_CONFUSERS or w.endswith(_ADJ_PART_ENDINGS) for w in substantive_words):
        return True
    if len(v_clean) < 4:
        if re.match(r'^[A-Za-zА-Яа-яЁё0-9]{2,3}$', v_clean) and any(c.isupper() for c in v_clean):
            return False
        return True
    return False


@functools.lru_cache(maxsize=1)
def _full_text_positions() -> tuple[tuple[str, str, str], ...]:
    _load()
    rows: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for decree, text in _decree_texts.items():
        if len(text or '') < 1000:
            continue
        for match in re.finditer(r'(?m)^(\d+(?:\.\d+){2,}\.)\s+([^\n]{6,220})', text):
            position = match.group(1)
            name = re.sub(r'\s+', ' ', match.group(2)).strip(' ;,.')
            name = re.split(r'\s{2,}|\s+(?=\d{4}(?:\s|$))', name, maxsplit=1)[0].strip(' ;,.')
            if len(name) < 6 or name.lower().startswith(('примечани', 'техническ', 'раздел ', 'менее', 'более')):
                continue
            variants: list[str] = []
            if not _is_invalid_legal_variant(name) and len(name.split()) >= 2:
                variants.append(name)
            before_parenthesis = name.split('(', 1)[0].strip(' ,;')
            if not _is_invalid_legal_variant(before_parenthesis) and len(before_parenthesis.split()) >= 2:
                variants.append(before_parenthesis)
            if ' или ' in before_parenthesis.lower():
                parts_or = re.split(r'\s+или\s+', before_parenthesis, flags=re.IGNORECASE)
                for part in parts_or:
                    p_strip = part.strip(' ,;')
                    if not _is_invalid_legal_variant(p_strip) and len(p_strip.split()) >= 2:
                        variants.append(p_strip)
            for variant in variants:
                if _is_invalid_legal_variant(variant):
                    continue
                key = (decree, variant.lower())
                if key not in seen:
                    seen.add(key)
                    rows.append((decree, position, variant))
    return tuple(rows)


_CONSULTANT_NOISE_RE = re.compile(
    r'(?im)^\s*(?:КонсультантПлюс|www\.consultant\.ru.*|надежная правовая поддержка|'
    r'Постановление Правительства РФ от [^\n]+|"Об утверждении списка[^\n]*)\s*$'
)


def _legal_position_excerpt(decree: str, position: str) -> str:
    text = _decree_texts.get(decree, '')
    position = position.rstrip('.')
    match = re.search(r'(?m)^' + re.escape(position) + r'\.\s+([^\n]+)', text)
    if not match:
        return ''
    next_position = re.search(r'(?m)^\d+(?:\.\d+)+\.\s+', text[match.end():])
    end = match.end() + next_position.start() if next_position else len(text)
    raw_excerpt = text[match.start():end]
    cleaned = _CONSULTANT_NOISE_RE.sub('', raw_excerpt)
    cleaned = re.sub(r'\n{2,}', '\n', cleaned).strip()
    return cleaned[:1600]


def _ground_legal_positions(hits: list[dict]) -> list[dict]:
    grounded = []
    for hit in hits:
        original_position = str(hit.get('id', '')).split('::', 1)[0].rstrip('.')
        excerpt = _legal_position_excerpt(str(hit.get('decree', '')), original_position)
        pos_is_numeric = bool(re.match(r'^\d+(?:\.\d+)+$', original_position))
        first_line = excerpt.split('\n', 1)[0].casefold() if excerpt else ""
        term_cf = str(hit.get('term', '')).casefold()
        term_in_first_line = (
            _compile_primary_trigger_re(term_cf).search(first_line)
            or _make_trigger_root_re(term_cf).search(first_line)
            or any(part[:6] in first_line for part in term_cf.split() if len(part) >= 6)
        )
        if excerpt and (pos_is_numeric or term_in_first_line):
            item = dict(hit)
            item['decree_excerpt'] = excerpt
            item['legal_position_verified'] = True
            grounded.append(item)
            continue
        pattern = _compile_primary_trigger_re(str(hit.get('term', '')))
        matches = {}
        for decree, position, title in _full_text_positions():
            if pattern.match(title.casefold()):
                matches[(decree, position.rstrip('.'))] = title
        if not matches:
            item = dict(hit)
            item['legal_position_verified'] = False
            item['id'] = 'unresolved::' + str(hit.get('term', ''))
            item['decree_excerpt'] = ''
            item['threshold'] = ''
            item['param_status'] = 'unknown'
            grounded.append(item)
            continue
        for (decree, position), title in matches.items():
            item = dict(hit)
            item.update(id=position + '::' + str(hit.get('term', '')), decree=decree,
                        section=f'Постановление №{decree}',
                        decree_excerpt=_legal_position_excerpt(decree, position),
                        legal_position_verified=True,
                        threshold='', required_param='Сопоставить назначение и характеристики с полным текстом приведённой позиции',
                        param_status='present' if hit.get('metrics') else 'missing')
            grounded.append(item)
    unique = {}
    for hit in grounded:
        unique[(hit.get('decree'), hit.get('id'), hit.get('term'))] = hit
    return list(unique.values())


_LB = r'(?<![а-яёА-ЯЁa-zA-Z0-9])'
_LA = r'(?![а-яёА-ЯЁa-zA-Z0-9])'

_RU_NOUN_FLEX = r'(?:ями|ами|иях|ах|ями|ями|ем|ом|ов|ев|ам|ям|ой|ей|ую|юю|ая|яя|ое|ее|ые|ие|ого|его|ому|ему|ых|их|ым|им|а|я|у|ю|е|и|ы)?'


@functools.lru_cache(maxsize=8192)
def _compile_trigger_re(trigger: str) -> re.Pattern:
    return re.compile(_LB + re.escape(trigger.lower()) + _LA, re.UNICODE)


@functools.lru_cache(maxsize=8192)
def _compile_primary_trigger_re(trigger: str) -> re.Pattern:
    if re.search(r'[а-яё]', trigger.lower()):
        return _make_trigger_root_re(trigger.lower())
    return _compile_trigger_re(trigger.lower())


@functools.lru_cache(maxsize=4096)
def _make_trigger_root_re(trigger: str) -> re.Pattern:
    parts = []
    precise_material_forms = {
        'магний': r'магни(?:й|я|ю|ем|и|ев(?:ый|ая|ое|ые|ого|ому|ым|ом|ых|ыми)?)',
        'графит': r'графит(?:а|у|ом|е|ы|ов|ами|ах|ов(?:ый|ая|ое|ые|ого|ому|ым|ом|ых|ыми)?)?',
        'бериллий': r'берилл(?:ий|ия|ию|ием|ии|иев(?:ый|ая|ое|ые|ого|ому|ым|ом|ых|ыми)?)',
        'токсин': r'токсин(?:а|у|ом|е|ы|ов|ам|ами|ах)?',
    }
    for word in trigger.lower().split():
        escaped = re.escape(word)
        has_cyrillic = bool(re.search(r'[а-яё]', word))
        if word in precise_material_forms:
            parts.append(precise_material_forms[word])
        elif not has_cyrillic or len(word) < 4:
            parts.append(escaped)
        elif len(word) < 6:
            parts.append(escaped + _RU_NOUN_FLEX)
        else:
            root_len = max(5, len(word) - 3)
            root = re.escape(word[:root_len])
            parts.append(root + r'[а-яёА-ЯЁa-zA-Z]{0,6}')
    inner = r'\s+'.join(parts)
    return re.compile(_LB + inner + _LA, re.UNICODE)


def _collect_metrics_all_occurrences(
    text_norm: str,
    text_low: str,
    trigger_lower: str,
    trigger_len: int,
    *,
    local_before: int = 800,
    local_after: int  = 2500,
) -> list[dict]:
    all_metrics: list[dict] = []
    seen_raw: set[str] = set()
    seen_windows: set[int] = set()

    def _absorb_window(anchor: int) -> None:
        bucket = anchor // 100
        if bucket in seen_windows:
            return
        seen_windows.add(bucket)
        start  = max(0, anchor - local_before)
        end    = min(len(text_norm), anchor + trigger_len + local_after)
        window = text_norm[start:end].replace('\n', ' ')
        window = _inject_table_units(window)
        for m in extract_metrics(window):
            if m['raw'] not in seen_raw:
                seen_raw.add(m['raw'])
                all_metrics.append(m)

    exact_re = _compile_trigger_re(trigger_lower)
    line_matches = list(exact_re.finditer(text_low))
    if not line_matches:
        line_matches = list(_make_trigger_root_re(trigger_lower).finditer(text_low))
    for m in line_matches:
        _absorb_window(m.start())

    root_re = _make_trigger_root_re(trigger_lower)
    for m in root_re.finditer(text_low):
        _absorb_window(m.start())

    return all_metrics


def _collect_metrics_same_line(
    text_norm: str,
    text_low: str,
    trigger_lower: str,
    trigger_len: int,
    *,
    header_lookback: int = 600,
) -> list[dict]:
    all_metrics: list[dict] = []
    seen_raw: set[str] = set()

    exact_re = _compile_trigger_re(trigger_lower)
    line_matches = list(exact_re.finditer(text_low))
    if not line_matches:
        line_matches = list(_make_trigger_root_re(trigger_lower).finditer(text_low))
    for m in line_matches:
        line_start = text_norm.rfind('\n', 0, m.start())
        line_start = line_start + 1 if line_start >= 0 else 0
        line_end = text_norm.find('\n', m.end())
        line_end = line_end if line_end >= 0 else len(text_norm)

        trigger_line = text_norm[line_start:line_end]

        header_start = max(0, line_start - header_lookback)
        header_section = text_norm[header_start:line_start]

        _MARKER = '\x00__TL__\x00'
        combined = header_section + _MARKER + trigger_line
        combined_injected = _inject_table_units(combined)

        marker_pos = combined_injected.find(_MARKER)
        if marker_pos >= 0:
            line_injected = combined_injected[marker_pos + len(_MARKER):]
        else:
            line_injected = trigger_line

        for metric in extract_metrics(line_injected):
            if metric['raw'] not in seen_raw:
                seen_raw.add(metric['raw'])
                all_metrics.append(metric)

        for metric in extract_metrics(trigger_line):
            if metric['raw'] not in seen_raw:
                seen_raw.add(metric['raw'])
                all_metrics.append(metric)

    return all_metrics


_CHEM_SYMBOL_TRIGGERS: frozenset = frozenset({
    'B', 'W', 'Ti', 'Mg', 'Zr', 'Hf', 'Be', 'Bе', 'Th', 'Pu', 'U',
})

_CHEM_CONTEXT_RE = re.compile(
    r'\bсплав[аеиуомв]?\b|'
    r'\bпорошо?к[аеуиов]?\b|'
    r'(?:массов|весов|объемн)\w+\s+дол\w*|'
    r'\bчистот[аеуы]\b|'
    r'\bпримес[ьиью]?\b|'
    r'\bлегирован\w*|'
    r'\bшихт[аеуиов]?\b|'
    r'\bлигатур[аеуиов]?\b|'
    r'\bметаллург\w*|'
    r'\bплавк[аеуи]?\b|\bотжиг\b|\bзакалк[аеуи]?\b|'
    r'\bдобавк[аеуи]?\b|'
    r'\bнанопорошо?к\w*|'
    r'\bпаяни[еяю]\b|\bпайк[аеуи]?\b',
    re.IGNORECASE | re.UNICODE,
)
_CHEM_WINDOW = 300

_MATERIAL_ONLY_TRIGGERS: frozenset = frozenset({'Ti', 'титан'})

_PROC_TECH_RE = re.compile(
    r'диффузионн|сверхпластичн|изотермическ|горяч\w+\s+штамп|'
    r'SPF\b|диффузионное\s+соединен|формообразован|высокотемпературн\w+\s+деформ',
    re.IGNORECASE | re.UNICODE,
)
_PROC_TECH_WINDOW = 800


_FRONT_MATTER_LINE_RE = re.compile(
    r"(?:\bУДК\s*[\d.:/-]+|\bDOI\s*:|\bORCID\b|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|"
    r"\be-?mail\b|ФГБОУ\s+ВО|г\.\s*[А-ЯЁ][а-яё-]+,\s*Россия)",
    re.IGNORECASE | re.UNICODE,
)


def strip_trailing_allcaps_banner(text: str) -> str:
    src = str(text or '').strip()
    banner_re = re.compile(
        r'(?<=[а-яёa-z0-9.)»])\s+(?:[А-ЯЁA-Z0-9«"\-]{1,24}\s+){2,}[А-ЯЁA-Z]{4,}(?:[\s,:\-–—()\"«»]+[А-ЯЁA-Z0-9«"\-]{1,24})*(?=[\r\n]|$|\s+(?=[А-ЯЁA-Z][а-яёa-z]))'
    )
    for m in banner_re.finditer(src):
        seg = m.group(0).strip()
        words = re.findall(r'[А-ЯЁA-Z]{4,}', seg)
        if len(seg) >= 22 and len(words) >= 2:
            after = src[m.end():].strip()
            if not after or m.start() >= 45:
                return src[:m.start()].rstrip(' ,;:-')
            src = (src[:m.start()].rstrip() + ' ' + after).strip()
            break
    return src


def _strip_front_matter_ctx(ctx: str) -> str:
    from ec_core.article_metadata import strip_front_matter_and_bibliography

    cleaned = strip_front_matter_and_bibliography(str(ctx or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(
        r"^(?:УДК\s*[\d.:/-]+\s*)?(?:.{0,120}?[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}.{0,220}?(?:\b(?:Россия|РФ|Russia)\b[,.\s]*))",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()
    cleaned = re.sub(
        r"^(?:.*?\b(?:вычислительные\s+технологии|специальный\s+выпуск|том\s+\d+)\b.{0,220}?)?(?:.{0,180}?\be-?mail\s*:\s*[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}[,.\s]*)",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()
    cleaned = re.sub(r"^УДК\s*[\d.:/-]+\s*", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"^(?:[.,:;—–\-]+\s*\d{1,3}\.?\s*|рис\.?\s*\d+\.?\s*|таблица\s*\d+\.?\s*)+", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = strip_trailing_allcaps_banner(cleaned)
    return cleaned or re.sub(r"\s+", " ", str(ctx or "")).strip()


def _clean_ctx_window(text: str, start: int, end: int, anchor: int) -> str:
    if start > 0 and anchor > start:
        prefix = text[start:anchor]
        m_nl = prefix.rfind('\n')
        m_sent = None
        for m in re.finditer(r'(?<=[.!?])\s+(?=[А-ЯЁA-Z«"\d])', prefix):
            m_sent = m
        snap = max(
            (m_nl + 1) if m_nl != -1 and (anchor - (start + m_nl + 1)) <= 220 else -1,
            m_sent.end() if m_sent and (anchor - (start + m_sent.end())) <= 240 else -1,
        )
        if snap == -1:
            m_first_nl = prefix.find('\n')
            if 0 <= m_first_nl < len(prefix) - 10:
                snap = m_first_nl + 1
            else:
                m_first_sp = prefix.find(' ')
                if 0 < m_first_sp < min(30, len(prefix) - 10):
                    snap = m_first_sp + 1
        if snap > 0:
            start += snap
    return _strip_front_matter_ctx(text[start:end])


def _pick_clean_context_match(matches: list[re.Match], text_norm: str) -> re.Match | None:
    if not matches:
        return None
    for m in matches:
        ls = text_norm.rfind('\n', 0, m.start()) + 1
        le = text_norm.find('\n', m.start())
        if le == -1:
            le = len(text_norm)
        line = text_norm[ls:le]
        if not _FRONT_MATTER_LINE_RE.search(line) and m.start() >= 250:
            return m
    for m in matches:
        ls = text_norm.rfind('\n', 0, m.start()) + 1
        le = text_norm.find('\n', m.start())
        if le == -1:
            le = len(text_norm)
        if not _FRONT_MATTER_LINE_RE.search(text_norm[ls:le]):
            return m
    return matches[0]


def scan_for_candidates(text: str) -> list[dict]:
    _load()
    if text is None:
        return []
    text = str(text)
    _refs_cut = re.compile(
        r'(?:^|\n)\s*'
        r'(?:список\s+литературы|список\s+использованных?\s+(?:источников|литературы)|'
        r'библиографический\s+список|библиография|использованная\s+литература|'
        r'references?|bibliography|works?\s+cited|литература)\s*:?\s*(?=\n|$)',
        re.IGNORECASE,
    )
    _m = _refs_cut.search(text)
    if _m:
        text = text[:_m.start()]

    text_en, _  = expand_en_terms(text)
    text_exp, _ = expand_abbreviations(text_en)
    text_norm   = normalise_units(text_exp)
    text_low    = text_norm.lower()

    hits = []
    seen = set()
    for trigger, meta in _CRITICAL_TRIGGERS.items():
        tl       = trigger.lower()
        exact_re = _compile_trigger_re(tl)

        first_match = _pick_clean_context_match(list(_compile_primary_trigger_re(tl).finditer(text_low)), text_norm)
        if first_match is None:
            _words = tl.split()
            _needs_root = (
                len(_words) > 1
                or (len(_words) == 1
                    and bool(re.search(r'[а-яё]', tl))
                    and len(tl) >= 4)
            )
            if _needs_root:
                first_match = _pick_clean_context_match(list(_make_trigger_root_re(tl).finditer(text_low)), text_norm)
        if first_match is None:
            continue

        if trigger in _CHEM_SYMBOL_TRIGGERS:
            sym_re = re.compile(
                r'(?<![а-яёА-ЯЁa-zA-Z0-9_@./])' + re.escape(trigger) + r'(?![а-яёА-ЯЁa-zA-Z0-9_@./])',
                re.UNICODE,
            )
            valid_chem_match = None
            for cm in sym_re.finditer(text_norm):
                c_idx = cm.start()
                line_start = text_norm.rfind('\n', 0, c_idx) + 1
                line_end = text_norm.find('\n', c_idx)
                if line_end == -1:
                    line_end = len(text_norm)
                line_txt = text_norm[line_start:line_end]
                if '@' in line_txt or 'e-mail' in line_txt.lower() or 'http' in line_txt.lower():
                    continue
                win_start = max(0, c_idx - _CHEM_WINDOW)
                win_end = min(len(text_norm), c_idx + len(trigger) + _CHEM_WINDOW)
                if _CHEM_CONTEXT_RE.search(text_norm[win_start:win_end]):
                    valid_chem_match = cm
                    break
            if valid_chem_match is None:
                continue
            first_match = valid_chem_match

        key = f"{meta['id']}::{trigger.lower()}"
        if key in seen:
            continue
        seen.add(key)

        first_idx = first_match.start()
        ctx_start = max(0, first_idx - 300)
        ctx_end   = min(len(text_norm), first_idx + len(trigger) + 400)
        ctx       = _clean_ctx_window(text_norm, ctx_start, ctx_end, first_idx)

        metrics   = _collect_metrics_all_occurrences(
            text_norm, text_low, tl, len(trigger))

        line_metrics = _collect_metrics_same_line(
            text_norm, text_low, tl, len(trigger))

        threshold = _THRESHOLDS.get(trigger, _THRESHOLDS.get(trigger.lower(), ''))
        req_param = _THRESHOLD_PARAMS.get(trigger, _THRESHOLD_PARAMS.get(trigger.lower(), ''))

        metrics = _filter_metrics_for_threshold(metrics, threshold)
        line_metrics = _filter_metrics_for_threshold(line_metrics, threshold)
        compare_metrics = line_metrics if line_metrics else metrics

        if threshold and not compare_metrics:
            param_status = 'missing'
        elif compare_metrics:
            cmp = _compare_metrics_to_threshold(compare_metrics, threshold)
            if cmp == 'below':
                param_status = 'below_threshold'
            elif cmp == 'above':
                param_status = 'above_threshold'
            else:
                if metrics and metrics is not compare_metrics:
                    cmp2 = _compare_metrics_to_threshold(metrics, threshold)
                    param_status = (
                        'above_threshold' if cmp2 == 'above' else
                        'below_threshold' if cmp2 == 'below' else
                        'present'
                    )
                else:
                    param_status = 'present'
        else:
            param_status = 'unknown'

        decree_excerpt = _find_in_decree(trigger, decree=meta.get('decree', '1299'), max_chars=300)

        restrict_to_material = False
        if trigger in _MATERIAL_ONLY_TRIGGERS:
            idx = first_idx
            proc_start = max(0, idx - _PROC_TECH_WINDOW)
            proc_end   = min(len(text_norm), idx + _PROC_TECH_WINDOW)
            if not _PROC_TECH_RE.search(text_norm[proc_start:proc_end]):
                restrict_to_material = True

        _hit = {
            'id':                  key,
            'section':             meta['section'],
            'category':            meta['cat'],
            'term':                trigger,
            'article_context':     ctx,
            'metrics':             metrics,
            'line_metrics':        line_metrics,
            'threshold':           threshold,
            'required_param':      req_param,
            'param_status':        param_status,
            'decree_excerpt':      decree_excerpt,
            'decree':              meta['decree'],
            'restrict_to_material': restrict_to_material,
        }
        _hit['object_class'] = classify_control_object(_hit)
        hits.append(_hit)

    static_terms = {str(item.get('term', '')).lower() for item in hits}
    for decree, position, term in _full_text_positions():
        term_low = term.lower()
        if term_low not in text_low or term_low in static_terms or len(term_low) < 8 or _is_invalid_legal_variant(term):
            continue
        found = _pick_clean_context_match(list(_compile_trigger_re(term_low).finditer(text_low)), text_norm)
        if found is None:
            continue
        hit_key = f'{position}::{term_low}'
        if hit_key in seen:
            continue
        seen.add(hit_key)
        start = max(0, found.start() - 300)
        end = min(len(text_norm), found.end() + 400)
        hit = {
            'id': hit_key,
            'section': f'Постановление №{decree}',
            'category': 'Полнотекстовое совпадение с нормативной позицией',
            'term': term,
            'article_context': _clean_ctx_window(text_norm, start, end, found.start()),
            'metrics': [],
            'line_metrics': [],
            'threshold': '',
            'required_param': 'Сверить технические характеристики с полной позицией',
            'param_status': 'unknown',
            'decree_excerpt': _find_in_decree(term, decree=decree, max_chars=350),
            'decree': decree,
            'restrict_to_material': True,
            'object_class': 'текстовое совпадение; требуется экспертная перепроверка',
        }
        hits.append(hit)

    for term in ('беспилотный летательный аппарат', 'лазерный дальномер', 'приемник спутниковой навигации'):
        occurrences = list(_compile_primary_trigger_re(term).finditer(text_low))
        found = max(occurrences, key=lambda m: len(re.findall(r'\d', text_norm[m.start():m.end()+500])), default=None)
        if found and not any(h.get('term') == term for h in hits):
            context = text_norm[max(0,found.start()-100):found.end()+600]
            hits.append({'id':'unresolved::'+term,'term':term,'decree':'1299',
                         'section':'Постановление №1299','category':'Объект для экспертного сопоставления',
                         'article_context':context,'metrics':[], 'line_metrics':[],
                         'threshold':'','required_param':'Назначение и паспортные характеристики объекта',
                         'param_status':'unknown','decree_excerpt':'','legal_position_verified':False})
    return _ground_legal_positions(hits)


_STATE_SECRET_TRIGGERS: dict[str, dict] = {
    'тактико-технические характеристики': {'article': 'п.17', 'risk': 'КРИТИЧЕСКИЙ'},
    'тактические характеристики':         {'article': 'п.17', 'risk': 'КРИТИЧЕСКИЙ'},
    'ТТХ':                                {'article': 'п.17', 'risk': 'КРИТИЧЕСКИЙ'},
    'боевое применение вооружения':       {'article': 'п.17', 'risk': 'КРИТИЧЕСКИЙ'},
    'технология изготовления вооружения': {'article': 'п.18', 'risk': 'КРИТИЧЕСКИЙ'},
    'ядерные свойства вооружения':        {'article': 'п.18', 'risk': 'КРИТИЧЕСКИЙ'},
    'физические свойства боеприпаса':     {'article': 'п.18', 'risk': 'ВЫСОКИЙ'},
    'рецептура взрывчатого вещества':     {'article': 'п.21', 'risk': 'КРИТИЧЕСКИЙ'},
    'состав взрывчатого вещества':        {'article': 'п.21', 'risk': 'КРИТИЧЕСКИЙ'},
    'рецептура ракетного топлива':        {'article': 'п.21', 'risk': 'КРИТИЧЕСКИЙ'},
    'состав ракетного топлива':           {'article': 'п.21', 'risk': 'КРИТИЧЕСКИЙ'},
    'баллиститный порох':                 {'article': 'п.21', 'risk': 'КРИТИЧЕСКИЙ'},
    'ядерный боеприпас':                  {'article': 'п.14', 'risk': 'КРИТИЧЕСКИЙ'},
    'ядерный заряд':                      {'article': 'п.14', 'risk': 'КРИТИЧЕСКИЙ'},
    'термоядерный заряд':                 {'article': 'п.14', 'risk': 'КРИТИЧЕСКИЙ'},
    'ядерный взрыв':                      {'article': 'п.14', 'risk': 'КРИТИЧЕСКИЙ'},
    'обогащение урана':                   {'article': 'п.25', 'risk': 'КРИТИЧЕСКИЙ'},
    'разделение изотопов урана':          {'article': 'п.25', 'risk': 'КРИТИЧЕСКИЙ'},
    'физическая защита ядерных':          {'article': 'п.25', 'risk': 'ВЫСОКИЙ'},
    'научно-исследовательские работы по созданию вооружения': {'article': 'п.11', 'risk': 'ВЫСОКИЙ'},
    'несанкционированное применение ядерного': {'article': 'п.7', 'risk': 'ВЫСОКИЙ'},
}


def scan_for_state_secrets(text: str) -> list[dict]:
    text_lower = text.lower()
    hits: list[dict] = []
    seen_ids: set[str] = set()

    for trigger, meta in _STATE_SECRET_TRIGGERS.items():
        patt = _compile_trigger_re(trigger)
        match = patt.search(text_lower)
        if not match:
            continue
        hit_key = meta['article']
        if hit_key in seen_ids:
            for h in hits:
                if h['article'] == meta['article']:
                    if trigger not in h['triggers']:
                        h['triggers'].append(trigger)
                    break
            continue
        seen_ids.add(hit_key)
        idx = match.start()
        ctx_start = max(0, idx - 150)
        ctx_end   = min(len(text), idx + 300)
        hits.append({
            'article': meta['article'],
            'risk':    meta['risk'],
            'triggers': [trigger],
            'context': text[ctx_start:ctx_end].replace('\n', ' ').strip(),
        })

    return hits


def check_fundamental_science(text: str, client, model: str = 'gemini-3-flash-preview') -> dict:
    try:
        from .fundamental import assess_fundamental_science
        from .providers import OpenAICompatibleProvider
        result = assess_fundamental_science(text, OpenAICompatibleProvider(client), model)
        return {
            'is_fundamental': result['is_fundamental'],
            'reason': result['reason'],
            'evidence_excerpt': result['evidence_excerpt'],
            'status': result['status'],
        }
    except Exception:
        return {'is_fundamental': None, 'reason': '', 'evidence_excerpt': '', 'status': 'failed'}


def build_analysis_payload(text: str) -> dict:
    candidates = scan_for_candidates(text or '')
    return {'candidates': candidates, 'total_hits': len(candidates)}


def build_export_control_prompt(payload: dict, _article_snippet: str = '',
                                is_english: bool = False) -> str:
    candidates = payload.get('candidates', [])
    if not candidates:
        return ''

    items_text = ''
    for c in candidates[:15]:
        _cat_label = c.get('category') or c.get('cat') or ''
        items_text += f"\n[{c.get('id', '')}] «{c.get('term', '')}» ({c.get('section', '')}, {_cat_label})\n"
        if c.get('object_class'):
            items_text += f"  Тип находки: {c['object_class']}\n"
        ctx = (c.get('article_context') or '')[:280]
        items_text += f"  Контекст в статье: «{ctx}»\n"
        _th_unit = None
        _th_parse = _THRESHOLD_PARSE_RE.search(c.get('threshold', ''))
        if _th_parse:
            _th_unit = _th_parse.group(3)

        def _best_metrics(pool: list) -> list:
            return _filter_metrics_for_threshold(pool, c.get('threshold', ''))

        display_metrics = _best_metrics(c.get('line_metrics') or c.get('metrics') or [])
        if not display_metrics and c.get('metrics'):
            display_metrics = _best_metrics(c['metrics'])

        if display_metrics:
            m_str_display = ', '.join(m['raw'] for m in display_metrics[:4])
            src_label = 'в строке с термином' if c.get('line_metrics') else 'широкий контекст'
            items_text += f"  Найденные параметры ({src_label}): {m_str_display}\n"
        if c.get('threshold'):
            items_text += f"  Контрольный порог (Пост. №1299): {c['threshold']}\n"
        ps = c.get('param_status', '')
        if c.get('restrict_to_material'):
            items_text += (
                "  🚫 СТОП-ПРАВИЛО (материал найден только как хим.элемент/примесь):\n"
                "  КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО упоминать или рекомендовать проверку:\n"
                "  диффузионную сварку, сверхпластичность, изотермическую штамповку,\n"
                "  высокотемпературную деформацию или любые технологии формообразования —\n"
                "  этих слов в тексте статьи НЕТ. Оценивай ТОЛЬКО по параметру\n"
                f"  «предел прочности ≥ 900 МПа при T > 127°C» ({c.get('threshold','')}).\n"
                "  Если числа прочности в тексте не найдены — статус «Требует уточнения»,\n"
                "  recommendation: только запрос предела прочности сплава, БЕЗ упоминания сварки.\n"
            )
        if ps == 'missing':
            req = c.get('required_param', '')
            items_text += (
                f"  ⚠️ ПАРАМЕТРЫ В СТАТЬЕ ОТСУТСТВУЮТ. "
                f"Необходимый параметр для идентификации: {req if req else 'см. порог выше'}.\n"
                f"  Используй статус «Требует уточнения» и потребуй технический паспорт.\n"
            )
        elif ps == 'below_threshold':
            _pool = _best_metrics(c.get('line_metrics') or c.get('metrics') or [])
            best_m = ', '.join(m['raw'] for m in _pool[:5])
            items_text += (
                f"  ✅ ЧИСЛОВОЕ СРАВНЕНИЕ: значение В СТАТЬЕ НИЖЕ ПОРОГА КОНТРОЛЯ.\n"
                f"  Найдено (единица совпадает с порогом): {best_m}  |  Порог: {c.get('threshold','?')}\n"
                f"  → ОБЯЗАТЕЛЬНО присвой статус «Не контролируется».\n"
                f"  В поле parameter_match ОБЯЗАТЕЛЬНО укажи конкретную цифру из статьи "
                f"и сравни с порогом (например: «{best_m} < порог → не контролируется»). "
                f"НЕ используй общие знания — цитируй только найденные в тексте числа.\n"
            )
        elif ps == 'above_threshold':
            _pool = _best_metrics(c.get('line_metrics') or c.get('metrics') or [])
            best_m = ', '.join(m['raw'] for m in _pool[:5])
            items_text += (
                f"  ⛔ ЧИСЛОВОЕ СРАВНЕНИЕ: значение В СТАТЬЕ ДОСТИГАЕТ/ПРЕВЫШАЕТ ПОРОГ.\n"
                f"  Найдено (единица совпадает с порогом): {best_m}  |  Порог: {c.get('threshold','?')}\n"
                f"  → ОБЯЗАТЕЛЬНО присвой статус «Контролируется».\n"
                f"  В поле parameter_match укажи конкретную цифру из статьи и сравни с порогом.\n"
            )
        elif ps == 'present':
            _pool = _best_metrics(c.get('line_metrics') or c.get('metrics') or [])
            ambig_m = ', '.join(m['raw'] for m in _pool[:5]) if _pool else '—'
            items_text += (
                f"  ⚠️ НЕОДНОЗНАЧНОСТЬ: автоматическое сравнение не дало однозначного результата.\n"
                f"  Найдено в тексте (возможно, не все значения являются измеренными): {ambig_m}\n"
                f"  Порог: {c.get('threshold','?')}\n"
                f"  ИНСТРУКЦИЯ: определи, является ли найденное значение РЕАЛЬНЫМ содержанием/параметром\n"
                f"  материала или это ЦИТИРОВАНИЕ ПОРОГОВОГО значения (напр., «менее 50%», «ниже 0,1%»,\n"
                f"  «<< 50%»). Слова «микродобавка», «примесь», «не является основным», «не превышает»\n"
                f"  указывают, что реальное содержание НИЖЕ порога → статус «Не контролируется».\n"
                f"  Если данных недостаточно — статус «Требует уточнения».\n"
            )
        if c.get('decree_excerpt'):
            items_text += f"  Из Постановления: «{c['decree_excerpt'][:250]}»\n"

    is_fundamental     = payload.get('is_fundamental', False)
    fundamental_reason = payload.get('fundamental_reason', '')
    fundamental_block  = ''
    if is_fundamental:
        fundamental_block = (
            "\n⚠️ ПРЕДВАРИТЕЛЬНЫЙ ИНДИКАТОР ФУНДАМЕНТАЛЬНОГО ХАРАКТЕРА:\n"
            f"Локальная оценка нашла признаки теоретической работы. Основание: {fundamental_reason}\n"
            f"Дословный фрагмент: {payload.get('fundamental_evidence_excerpt', '')}\n"
            "Не трактуй этот индикатор как автоматическое освобождение от экспортного контроля "
            "и не снижай статус объекта только по нему. Проверь конкретный объект, применимый "
            "контрольный список и действующие исключения отдельно; при нехватке данных укажи "
            "«Требует уточнения».\n\n"
        )

    state_secret_hits = payload.get('state_secret_hits', [])
    secrets_block     = ''
    if state_secret_hits:
        secrets_lines = []
        for hit in state_secret_hits:
            triggers_str = ', '.join(f'«{t}»' for t in hit.get('triggers', []))
            ctx_snippet  = hit.get('context', '')[:200]
            secrets_lines.append(
                f"  • {hit['article']} [РИСК: {hit['risk']}] — триггеры: {triggers_str}\n"
                f"    Контекст: «{ctx_snippet}»"
            )
        secrets_block = (
            "\n🔴 АГЕНТ-ЦЕНЗОР (Указ Президента РФ №1203 — Перечень гостайны):\n"
            "Обнаружены потенциальные признаки раскрытия государственной тайны:\n"
            + '\n'.join(secrets_lines) + '\n'
            "ИНСТРУКЦИЯ: для каждого такого объекта добавь в JSON поле "
            "\"state_secret_risk\" с одним из значений: "
            "«Раскрытие гостайны» / «Упоминание без раскрытия» / «Требует экспертизы».\n\n"
        )

    decree_map_note = (
        "СПРАВОЧНИК ПОСТАНОВЛЕНИЙ (используй точные ссылки):\n"
        "  №1299 — товары и технологии двойного назначения (станки ЧПУ, алюминий, электроника, навигация)\n"
        "  №1003 — ядерные материалы (цирконий, гафний)\n"
        "  №1030 — химическое и биологическое оборудование (фторопласты, трубы, реакторы)\n"
        "  №1284 — химикаты и оборудование для химического оружия\n"
        "  №1286 — ядерные технологии (высокочистый графит, центрифуги, обогащение)\n"
        "  №1288 — ракетные технологии (алюминиевая пудра, компоненты ТТРТ)\n"
        "  Указ №1203 — перечень государственной тайны (не Постановление!)\n\n"
    )

    _en_lang_block = (
        "🌐 СТАТЬЯ НА АНГЛИЙСКОМ ЯЗЫКЕ:\n"
        "Весь ответ пиши ТОЛЬКО на русском языке.\n"
        "В поле «term» указывай РУССКИЙ перевод рядом с оригиналом: например «beryllium (бериллий)».\n"
        "В полях «recommendation», «parameter_match», «clause» — ТОЛЬКО русский текст.\n\n"
    ) if is_english else ""

    return (
        "Ты — автоматизированный аудитор экспортного контроля РФ (Агент-Судья).\n"
        "Работаешь с Постановлениями Правительства РФ: №1299, №1003, №1030, №1284, №1286, №1288.\n"
        "ЗАПРЕЩЕНО ссылаться на ФСТЭК-приказы по кибербезопасности (№17, №31, №239) — другая область!\n"
        "ФСТЭК в данном контексте — только ЛИЦЕНЗИРУЮЩИЙ орган для экспорта.\n\n"
        + _en_lang_block
        + decree_map_note
        + fundamental_block
        + secrets_block
        + "ВАЖНО: единицы измерения уже нормализованы:\n"
        "  0.03 мм → 30 мкм, 35000 МГц → 35 ГГц, 2000 МПа → 2 ГПа и т.д.\n\n"
        "В статье найдены следующие потенциально контролируемые объекты:\n"
        f"{items_text}\n"
        "Для КАЖДОГО объекта выполни:\n"
        "1) status — РОВНО одно из четырёх значений:\n"
        "   «Контролируется»         — параметры ≥ порога (числа из статьи подтверждают)\n"
        "   «Вероятно контролируется» — параметры присутствуют, но точное сравнение невозможно\n"
        "   «Требует уточнения»       — объект в списке, но числа в тексте ОТСУТСТВУЮТ\n"
        "   «Не контролируется»       — параметры явно ниже всех порогов\n"
        "2) clause: точный пункт Постановления и его НОМЕР (например «Постановление №1288, Раздел 1, п.1.C»)\n"
        "3) parameter_match: сопоставление числа из статьи с порогом; если чисел нет — укажи, каких именно\n"
        "4) recommendation:\n"
        "   «Контролируется»:          «Для вывоза [X] необходима лицензия ФСТЭК России "
        "(Постановление №[N], п.[Y])»\n"
        "   «Требует уточнения»:       «Обнаружен потенциально контролируемый материал ([X]). "
        "Запросите у авторов технический паспорт с указанием [PARAM] "
        "(порог контроля по Постановлению №[N] — [THRESHOLD])»\n"
        "   «Вероятно контролируется»: «Направить запрос в ФСТЭК для идентификационной экспертизы»\n"
        "5) tnved_hint: наиболее точный доступный код ТН ВЭД: предпочти 10 знаков; "
        "если характеристик недостаточно для 10 знаков, укажи обоснованный 4-, 6- или 8-значный код, "
        "не выдумывая цифры\n"
        "6) state_secret_risk (только если объект из блока АГЕНТ-ЦЕНЗОР): "
        "«Раскрытие гостайны» / «Упоминание без раскрытия» / «Требует экспертизы»\n\n"
        "ОГРАНИЧЕНИЕ ОБЪЁМА: анализируется один объект. Не цитируй длинные фрагменты "
        "нормативного акта и не повторяй вводные. clause — до 180 символов; parameter_match "
        "и recommendation — до 300 символов каждое. Верни ровно один JSON-объект в массиве.\n\n"
        "Верни СТРОГО JSON (без markdown):\n"
        '{"export_control": [{'
        '"item_id": "3.1", "term": "GaN", '
        '"clause": "Постановление №1299, Раздел 3, п.3.1", '
        '"status": "Требует уточнения", '
        '"parameter_match": "рабочая частота в статье не указана; порог: ≥ 31 ГГц", '
        '"recommendation": "Обнаружен потенциально контролируемый материал (нитрид галлия GaN). '
        'Запросите у авторов технический паспорт с указанием рабочей частоты СВЧ транзистора '
        '(порог контроля по Постановлению №1299 — от 31 ГГц).", '
        '"tnved_hint": "8541"'
        '}]}'
    )


def build_isolated_export_control_prompt(candidate: dict) -> str:
    term = str(candidate.get('term') or '')
    decree = str(candidate.get('decree') or '')
    position = str(candidate.get('id') or '').split('::', 1)[0].rstrip('.')
    if candidate.get('legal_position_verified') is False:
        position = 'не подтверждена локальным текстом; допустим только статус «Требует уточнения»'
    context = str(candidate.get('article_context') or candidate.get('context') or '')[:420]
    threshold = str(candidate.get('threshold') or '')[:420]
    excerpt = str(candidate.get('decree_excerpt') or '')[:500]
    required = str(candidate.get('required_param') or '')[:240]
    metrics = candidate.get('line_metrics') or candidate.get('metrics') or []
    metric_text = ', '.join(str(m.get('raw') or '') for m in metrics[:4])
    return (
        "Верни ТОЛЬКО JSON без markdown. Это высокоуровневая проверка экспортного "
        "контроля, не инструкция по изготовлению или применению вещества. "
        "Оцени только один указанный объект по его локальному контексту. "
        "Не рассуждай, не повторяй задание и не выдумывай характеристики.\n\n"
        f"ОБЪЕКТ: {term}\n"
        f"ИСТОЧНИК: Постановление №{decree}, позиция {position}\n"
        f"КОНТЕКСТ СТАТЬИ: {context}\n"
        f"ПОРОГ/УСЛОВИЕ ПЕРЕЧНЯ: {threshold or 'не указан'}\n"
        f"НАЙДЕННЫЕ ПАРАМЕТРЫ: {metric_text or 'нет'}\n"
        f"ТРЕБУЕТСЯ УТОЧНИТЬ: {required or '—'}\n"
        f"ФРАГМЕНТ ПЕРЕЧНЯ: {excerpt or 'нет'}\n\n"
        "Верни ровно один объект: "
        '{"export_control":[{"item_id":"' + position + '","term":"' + term + '",'
        '"clause":"Постановление №' + decree + ', позиция ' + position + '",'
        '"status":"Контролируется|Вероятно контролируется|Требует уточнения|Не контролируется",'
        '"parameter_match":"<краткое сопоставление числа из статьи с порогом или указание недостающих данных>",'
        '"recommendation":"<краткая рекомендация по идентификационной экспертизе или лицензии ФСТЭК>",'
        '"tnved_hint":"<код ТН ВЭД 4, 6, 8 или 10 цифр либо пустая строка>"}]}'
    )


def deduplicate_export_control_candidates(candidates: list[dict]) -> list[dict]:
    if not candidates:
        return []
    grouped: dict[str, dict] = {}
    aliases: dict[str, list[str]] = {}
    for c in candidates:
        raw_id = str(c.get('id', '')).split('::')[0].rstrip('.')
        decree = str(c.get('decree', '1299'))
        term = str(c.get('term', '')).strip()
        found_key = None
        for key in list(grouped.keys()):
            k_dec, k_pos = key.split(':', 1)
            if k_dec == decree:
                if k_pos == raw_id:
                    found_key = key
                    break
                elif raw_id.startswith(k_pos + '.') or k_pos.startswith(raw_id + '.'):
                    deeper_pos = raw_id if len(raw_id.split('.')) >= len(k_pos.split('.')) else k_pos
                    if deeper_pos != k_pos:
                        old_val = grouped.pop(key)
                        old_aliases = aliases.pop(key, [])
                        new_key = f'{decree}:{deeper_pos}'
                        grouped[new_key] = old_val
                        aliases[new_key] = old_aliases
                        found_key = new_key
                    else:
                        found_key = key
                    break
        if found_key:
            if term.lower() not in [t.lower() for t in aliases[found_key]]:
                aliases[found_key].append(term)
        else:
            new_key = f'{decree}:{raw_id}'
            grouped[new_key] = dict(c)
            aliases[new_key] = [term]
    result = []
    for key, c in grouped.items():
        all_terms = aliases.get(key, [])
        ru_terms = [t for t in all_terms if re.search(r'[а-яёА-ЯЁ]', t)]
        primary = ru_terms[0] if ru_terms else all_terms[0]
        other_terms = [t for t in all_terms if t.lower() != primary.lower()]
        if other_terms:
            c['term'] = f'{primary} ({other_terms[0]} / {other_terms[-1]})' if len(other_terms) > 1 else f'{primary} ({other_terms[0]})'
        else:
            c['term'] = primary
        result.append(c)
    return result


_PURPOSE_DOMAIN_GATES: tuple[tuple[str, str], ...] = (
    (
        r'ядерн\w+\s+реактор|тепловыделяющ|первого\s+контура|разделен\w+\s+изотоп|'
        r'обогащен\w+\s+уран|плутони\w*|облученн\w+\s+топлив|диссольвер|десублиматор|'
        r'холодн\w+\s+ловушк|внутренние\s+части\s+колонны|ступенчат\w+\s+насос|'
        r'амид\w*\s+калия|в\s+жидком\s+аммиаке|раствор\w+\s+катализатор|тяжел\w+\s+вод',
        r'(?<!\w)(?:ядерн\w*|реактор\w*|изотоп\w*|уран\w*|плутони\w*|твэл\w*|аэс|дейтери\w*|тяжел\w+\s+вод|амид\w*\s+калия|обогащен\w+\s+уран)',
    ),
    (
        r'гребн\w+\s+электродвиг|поворотн\w+\s+электродвиг|под\s+водой|подводн\w*|'
        r'водометн\w*|гидрореактивн\w*|жидкостн\w+\s+внутренн\w+\s+охлажден',
        r'(?<!\w)(?:судн\w*|судов\w*|корабл\w*|морск\w*|подводн\w*|гребн\w*|флот\w*)',
    ),
    (
        r'ракетн\w*|космическ\w*|шугообразн\w+\s+водород|жидкостн\w*\s+двигател|'
        r'турбонасос\w*\s+высокого\s+давления',
        r'(?<!\w)(?:ракет\w*|космич\w*|орбит\w*|криоген\w*|водород\w*|турбонасос\w*)',
    ),
    (
        r'газотурбинн\w+\s+двигател|летательн\w+\s+аппарат|авиационн\w+|бпла',
        r'(?<!\w)(?:самолет\w*|вертолет\w*|авиац\w*|летательн\w*|бпла|газотурбин\w*)',
    ),
    (
        r'сверхпровод\w*|джозефсон\w*|сквид',
        r'(?<!\w)(?:сверхпровод\w*|криоген\w*|гели\w*|жидк\w+\s+азот|джозефсон\w*|сквид|superconduct\w*|cryogen\w*)',
    ),
    (
        r'гидролока\w*|гидроакуст\w*|гидрофон\w*|эхолот\w*|доплеровск\w+\s+лаг|корреляционн\w+\s+лаг|акустическ\w+\s+решетк',
        r'(?<!\w)(?:гидролока\w*|гидроакуст\w*|гидрофон\w*|сонар\w*|подводн\w*|морск\w*|судн\w*|корабл\w*|sonar|hydroacoustic|underwater)',
    ),
    (
        r'возбуждени\w+\s+ионов|ионн\w+\s+источник',
        r'(?<!\w)(?:ионн\w*|ускорител\w*|вакуумн\w*|масс-спектрометр\w*|ion)',
    ),
    (
        r'твердотельн\w+\s+силов\w+\s+полупроводников\w+\s+переключател',
        r'(?<!\w)(?:тиристор\w*|симистор\w*|igbt|mosfet|силов\w+\s+переключател\w*|полупроводников\w+\s+переключател\w*|solid[- ]state\s+switch)',
    ),
)

_EXCERPT_THRESHOLD_RE = re.compile(
    r'(\d+(?:[.,]\d+)?)\s*(ГГц|МГц|кГц|Гц|МПа|ГПа|мкм|мм|ВА|кВт|МВт)\s+(?:или\s+более|и\s+более|или\s+выше)',
    re.IGNORECASE,
)


def _passes_reverse_lookup_domain_gate(
    decree: str,
    position: str,
    clause_text: str,
    obj_label: str,
    body_text: str,
    tnved_code: str,
    decree_tnved_code: str,
) -> bool:
    body_cf = (body_text or '').casefold().replace('ё', 'е')
    clause_cf = (clause_text or '').casefold().replace('ё', 'е')
    obj_cf = (obj_label or '').casefold().replace('ё', 'е')

    if decree == '1285' and not re.search(
        r'(?<!\w)(?:ядерн\w*|реактор\w*|изотоп\w*|уран\w*|плутони\w*|твэл\w*|аэс)', body_cf
    ):
        return False
    if decree == '1284' and not re.search(
        r'(?<!\w)(?:отравляющ\w*|хим(?:ическ\w*\s+оружи)|фосген|иприт|зарин|зоман|прекурсор)', body_cf
    ):
        return False
    if decree == '1287' and not re.search(
        r'(?<!\w)(?:патоген\w*|токсин\w*|вирус\w*|бактери\w*|микроорганизм\w*|биологическ\w*\s+оружи)', body_cf
    ):
        return False
    if decree == '1299' and position.startswith('7.') and not re.search(
        r'(?<!\w)(?:гироскоп\w*|акселерометр\w*|инерциальн\w*|навигацион\w*|авионик\w*|авиац\w*|бпла|ракет\w*)', body_cf
    ):
        return False
    if decree == '1299' and (position.startswith('6.1.1.') or position.startswith('8.')) and not re.search(
        r'(?<!\w)(?:судн[аоуеы]?\b|судов[аыо]?\b|судострои\w*|корабл\w*|морск\w*|подводн\w*|гребн\w*|флот(?:а|у|ом|е)?\b|катер\w*|водомет\w*|гидролока\w*|гидроакуст\w*|гидрофон\w*|сонар\w*|sonar|hydroacoustic|underwater)', body_cf
    ):
        return False

    if decree == '1299' and position.startswith('6.1.2.1'):
        if re.search(
            r'(?<!\w)(?:диодн\w+\s+(?:модул\w+|накачк\w+|лазер\w+)|лазерн\w+\s+диод\w*|накачк\w+\s+лазер\w*)',
            f'{obj_cf} {body_cf}',
        ) and not re.search(
            r'(?<!\w)(?:фотодиод\w*|фотоприем\w*|светочувствительн\w*\s+диод\w*)',
            f'{obj_cf} {body_cf}',
        ):
            return False

    for clause_pat, req_body_pat in _PURPOSE_DOMAIN_GATES:
        if re.search(clause_pat, clause_cf) and not re.search(req_body_pat, body_cf):
            return False

    if 'постоянного тока' in clause_cf and re.search(r'(?<!\w)(?:асинхронн\w*|переменн\w+\s+тока)', f'{obj_cf} {body_cf}'):
        if not re.search(r'(?<!\w)постоянного\s+тока', obj_cf):
            return False

    d4 = re.sub(r'\D', '', str(decree_tnved_code or ''))[:4]
    c4 = re.sub(r'\D', '', str(tnved_code or ''))[:4]
    if len(d4) == 4 and len(c4) == 4 and d4 != c4:
        obj_stems = [w[:5] for w in re.findall(r'[а-яё]{5,}', obj_cf)]
        if not any(st in clause_cf for st in obj_stems):
            return False

    return True


def enrich_candidates_from_tnved(
    text: str,
    tnved_items: list[dict],
    existing_candidates: list[dict],
    *,
    max_extra: int = 3,
    title: str = '',
) -> list[dict]:
    if not tnved_items or not text:
        return []
    try:
        from ec_core.tnved_catalog import reverse_lookup_decrees
        from ec_core.article_metadata import (
            find_clean_occurrence_context,
            strip_front_matter_and_bibliography,
        )
    except Exception:
        return []

    _load()
    body_text = strip_front_matter_and_bibliography(text, title=title)
    existing_ids = {
        (str(c.get('decree', '1299')), str(c.get('id', '')).split('::', 1)[0].rstrip('.'))
        for c in (existing_candidates or [])
    }
    added: list[dict] = []
    body_cf = (body_text or '').casefold()

    for tn in tnved_items:
        if len(added) >= max_extra:
            break
        code = re.sub(r'\D', '', str(tn.get('code') or ''))
        if len(code) < 4:
            continue
        obj_label = str(tn.get('evidence_term') or tn.get('object_name') or tn.get('description') or '').strip()
        if not obj_label:
            continue
        matches = reverse_lookup_decrees(code, limit=10)
        if not matches:
            continue

        obj_stems = [
            w[:5] for w in re.findall(r'[а-яёa-z0-9]{4,}', obj_label.casefold())
        ]
        best_match = None
        best_score = -1
        best_excerpt = ''
        for m in matches:
            pos = m['position'].rstrip('.')
            dec = m['decree']
            if (dec, pos) in existing_ids:
                continue
            excerpt = _legal_position_excerpt(dec, pos) or m.get('title', '')
            clause_combined = f"{m.get('title', '')} {excerpt}"
            if not _passes_reverse_lookup_domain_gate(
                dec, pos, clause_combined, obj_label, body_text, code, m.get('tnved_code', '')
            ):
                continue

            clause_combined_cf = clause_combined.casefold().replace('ё', 'е')
            obj_stems_ru = [st for st in obj_stems if re.search(r'[а-яё]', st)]
            obj_overlap = sum(1 for st in obj_stems_ru if st in clause_combined_cf)
            if obj_stems_ru and obj_overlap == 0 and not (m.get('tnved_code') == code and len(code) >= 8):
                continue

            title_cf = (m.get('title') or '').casefold()
            score = sum(3 for st in obj_stems if st in title_cf) + obj_overlap
            if m.get('tnved_code') == code:
                score += 4
            elif code.startswith(m.get('tnved_code', '----')):
                score += 2
            title_words = [w[:5] for w in re.findall(r'[а-яё]{5,}', title_cf)]
            score += min(3, sum(1 for tw in title_words[:6] if tw in body_cf))
            if score > best_score:
                best_score = score
                best_match = m
                best_excerpt = excerpt

        if not best_match or best_score < 2:
            continue

        dec = best_match['decree']
        pos = best_match['position'].rstrip('.')
        excerpt = best_excerpt or best_match.get('title', '')
        art_ctx = find_clean_occurrence_context(text, obj_label, title=title)
        if not art_ctx:
            art_ctx = _strip_front_matter_ctx(body_text[:400])

        m_th = _EXCERPT_THRESHOLD_RE.search(excerpt)
        threshold_str = best_match.get('title', '')[:260]
        if m_th:
            threshold_str = f"≥ {m_th.group(1)} {m_th.group(2)}; {threshold_str}"[:280]
        raw_ctx_metrics = extract_metrics(normalise_units(art_ctx))
        if m_th:
            _, _, th_unit = _parse_threshold(threshold_str)
            scaled_unit = _UNIT_SCALE_MAP.get(th_unit, (th_unit, 1.0))[0] if th_unit else None
            ctx_metrics = [
                m_i for m_i in raw_ctx_metrics
                if m_i.get('unit') in {th_unit, scaled_unit}
            ]
        else:
            ctx_metrics = raw_ctx_metrics
        param_status = 'present' if ctx_metrics else 'missing'
        if m_th and ctx_metrics:
            cmp_res = _compare_metrics_to_threshold(ctx_metrics, threshold_str)
            if cmp_res == 'below':
                param_status = 'below_threshold'
            elif cmp_res == 'above':
                param_status = 'above_threshold'

        existing_ids.add((dec, pos))
        added.append({
            'id': f'{pos}::{obj_label.lower()}',
            'decree': dec,
            'section': f'Постановление №{dec}',
            'cat': best_match.get('category') or f'Сверка по ТН ВЭД {code}',
            'category': best_match.get('category') or f'Сверка по ТН ВЭД {code}',
            'term': obj_label,
            'article_context': art_ctx,
            'metrics': ctx_metrics,
            'line_metrics': ctx_metrics,
            'threshold': threshold_str,
            'required_param': 'Сопоставить характеристики объекта в статье с пороговыми критериями указанного пункта перечня',
            'param_status': param_status,
            'decree_excerpt': excerpt[:500],
            'restrict_to_material': False,
            'tnved_hint': code,
            'legal_position_verified': True,
            'object_class': f'проверка по коду ТН ВЭД {code}',
        })

    return added
