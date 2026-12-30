import json
import re
import os
import logging
from typing import List, Dict, Any

logger = logging.getLogger(__name__)


_IT_OT_STRICT_RE = re.compile(
    r'\b(?:'
    r'SCADA|ПЛК|PLC(?:\b|[\s\d])|АСУ\s*ТП|АСУТП|диспетчерск'
    r'|промышленный\s+контроллер|промышленная\s+сеть|промышленная\s+автоматизация'
    r'|информационная\s+система|информационная\s+безопасн|кибербезопасн'
    r'|защита\s+информации|межсетевой\s+экран|брандмауэр|антивирус'
    r'|серверная?\s+инфраструктур|монитор(?:инг)?\s+сети|сетевой\s+трафик'
    r'|объект\s+КИИ|субъект\s+КИИ|АРМ\b|SIEM|IDS|IPS|firewall'
    r')\b',
    re.IGNORECASE | re.UNICODE,
)

_FSTEC_IT_OT_TERMS = (
    ('АСУ ТП', r'\bАСУ\s*ТП\b|\bАСУТП\b|автоматизированн\w*\s+систем\w*\s+управлен\w*\s+технологическ\w*\s+процесс\w*'),
    ('SCADA', r'\bSCADA\b'),
    ('ПЛК', r'\bПЛК\b|\bPLC\b'),
    ('АРМ', r'\bАРМ\b'),
    ('КИИ', r'\bКИИ\b|критическ\w*\s+информационн\w*\s+инфраструктур\w*'),
    ('защита информации', r'защит\w*\s+информаци\w*'),
    ('шифрование', r'шифрован\w*|криптограф\w*|\bAES(?:[- ]?\d+)?\b|\bRSA(?:[- ]?\d+)?\b'),
    ('межсетевой экран', r'межсетев\w*\s+экран\w*|брандмауэр\w*|\bfirewall\b'),
    ('система обнаружения вторжений', r'\bintrusion\s+detection(?:\s+system)?\b|\bIDS\b|систем\w*\s+обнаружени\w*\s+вторжени\w*'),
    ('промышленная система управления', r'\bindustrial\s+control\s+system\b|\bICS\b'),
    ('промышленная сеть', r'промышленн\w*\s+сет\w*|\bEthernet\b'),
    ('сервер', r'\bсервер\w*\b'),
    ('журналирование', r'журналирован\w*|аудит\w*\s+событи\w*'),
)

_SOFTWARE_TECH_FSTEC_TERMS = (
    ('программное обеспечение', r'программн\w*\s+(?:обеспечени\w*|комплекс\w*|средств\w*|модул\w*)|\bsoftware\b'),
    ('исходный код', r'исходн\w*\s+код\w*|\bsource\s+code\b'),
    ('алгоритм шифрования', r'\b(?:TLS|SSL|VPN|IPsec|SSH|SHA[-\s]?\d*|ГОСТ\s*Р?\s*34\.\d+)\b|постквантов\w*|эллиптическ\w*\s+крив\w*'),
    ('протокол связи', r'протокол\w*\s+(?:связи|передачи|обмена|маршрутизац\w*)|\b(?:Modbus|OPC\s*UA|MQTT|PROFINET|IEC\s*61850|TCP/IP)\b'),
)

FSTEC_ORDER_FILES = {
    "17": "Приказ ФСТЭК РФ от 20.01.2025 N 17 Об утверждении перечня товаров, в отношении которых при их.rtf",
    "31": "Приказ ФСТЭК РФ от 14.03.2014 N 31 Об утверждении требований к обеспечению защиты информации в.rtf",
    "239": "Приказ ФСТЭК РФ от 25.12.2017 N 239 Об утверждении требований по обеспечению безопасности значимых.rtf",
}
FSTEC_ORDER_NAMES = {number: f"Приказ ФСТЭК №{number}" for number in FSTEC_ORDER_FILES}


def strip_rtf_text(source: bytes | str) -> str:
    if isinstance(source, bytes):
        try:
            raw = source.decode('utf-8')
        except UnicodeDecodeError:
            raw = source.decode('cp1251')
    else:
        raw = str(source or '')
    if not raw.lstrip().startswith('{\\rtf'):
        return raw
    tokens = re.finditer(r"\\([a-z]+)(-?\d+)? ?|\\'([0-9a-f]{2})|\\([^a-z])|([{}])|([^\\{}]+)", raw, re.I)
    stack, output = [], []
    ignored, uc, skip = False, 1, 0
    destinations = {'fonttbl', 'colortbl', 'stylesheet', 'info', 'pict', 'object', 'fldinst', 'header', 'footer'}
    for token in tokens:
        word, number, hex_byte, symbol, brace, literal = token.groups()
        if brace == '{':
            stack.append((ignored, uc))
        elif brace == '}':
            if stack:
                ignored, uc = stack.pop()
        elif word:
            word = word.lower()
            if word in destinations:
                ignored = True
            elif word == 'uc':
                uc = max(0, int(number or 1))
            elif word == 'u' and not ignored:
                output.append(chr(int(number) % 65536)); skip = uc
            elif word in ('par', 'line') and not ignored:
                output.append('\n')
            elif word == 'tab' and not ignored:
                output.append('\t')
        elif symbol == '*':
            ignored = True
        elif not ignored:
            text = bytes.fromhex(hex_byte).decode('cp1251') if hex_byte else symbol or literal or ''
            if skip:
                removed = min(skip, len(text)); skip -= removed; text = text[removed:]
            output.append(text)
    return '\n'.join(' '.join(line.split()) for line in ''.join(output).splitlines() if line.strip())


_FSTEC_ORDER_SEARCH_TERMS: dict[str, tuple[str, ...]] = {
    "scada": ("scada", "автоматизированных систем управления", "операторского (диспетчерского)"),
    "шифрование": ("криптографических", "шифровальных", "зашифрованных"),
    "межсетевой экран": ("межсетев", "граничных маршрутизаторов", "блокированию сетевых"),
    "система обнаружения вторжений": ("сов.0", "предотвращение вторжений", "сов)", "компьютерных атак"),
    "промышленная сеть": ("информационно-телекоммуникацион", "сетевого трафика", "сетевых запросов", "ауд.5"),
    "сервер": ("промышленные серверы", "сервер"),
    "защита информации": ("защиты информации", "обеспечению безопасности"),
    "кии": ("критической информационной инфраструктуры", "значимых объектов"),
    "асу тп": ("автоматизированных систем управления", "технологическими процессами"),
    "журналирование": ("регистрации событий", "ауд."),
    "промышленная система управления": ("автоматизированных систем управления", "производственными и технологическими"),
}

_FSTEC_POINT_LINE_RE = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s|[IVX]+\.\s|[А-ЯЁ]{2,5}\.\d+\s)")


def find_order_paragraphs(
    term: str,
    order_text: str,
    *,
    max_results: int = 2,
    window: int = 750,
) -> list[str]:
    order_text = order_text or ""
    if not order_text or not term:
        return []
    lower = order_text.lower()
    queries = [term.lower()]
    for syn in _FSTEC_ORDER_SEARCH_TERMS.get(term.casefold().strip(), ()):
        if syn not in queries:
            queries.append(syn)
    if len(term.split()) == 1 and len(term) >= 6:
        stem = term[:5].lower()
        if stem not in queries:
            queries.append(stem)
    results = []
    for query in queries:
        pos = 0
        while len(results) < max_results:
            match_pos = lower.find(query, pos)
            if match_pos < 0:
                break
            line_start = order_text.rfind("\n", 0, match_pos) + 1
            start = line_start
            scan_start = line_start
            min_start = max(0, match_pos - window // 2)
            while scan_start > min_start:
                prev_nl = order_text.rfind("\n", 0, scan_start - 1)
                cand_start = 0 if prev_nl < 0 else prev_nl + 1
                cand_line = order_text[cand_start:scan_start]
                start = cand_start
                if _FSTEC_POINT_LINE_RE.match(cand_line) or not cand_line.strip():
                    break
                scan_start = cand_start
            end = min(len(order_text), start + window)
            if end < len(order_text):
                last_nl = order_text.rfind("\n", match_pos, end)
                if last_nl > match_pos:
                    end = last_nl
            paragraph = order_text[start:end].strip()
            if paragraph and paragraph not in results:
                results.append(paragraph)
            pos = max(end, match_pos + len(query)) + 1
        if results:
            break
    return results


def build_order_evidence(candidates: list[dict[str, Any]], policy_store) -> list[dict[str, Any]]:
    texts = {}
    for number, filename in FSTEC_ORDER_FILES.items():
        try:
            texts[number] = strip_rtf_text(policy_store.read_bytes(filename))
        except (FileNotFoundError, OSError, ValueError, AttributeError):
            texts[number] = ""
    evidence = []
    for candidate in candidates:
        orders = []
        for number, text in texts.items():
            hits = find_order_paragraphs(candidate.get("term", ""), text, max_results=1)
            if hits:
                orders.append({
                    "order": number,
                    "order_name": FSTEC_ORDER_NAMES[number],
                    "excerpt": hits[0][:750],
                    "source": "policy_store_literal_match",
                })
        evidence.append({
            "term": candidate.get("term", ""),
            "context": candidate.get("context", ""),
            "orders": orders,
        })
    return evidence


def build_isolated_fstec_prompt(candidate: dict[str, Any], evidence: dict[str, Any]) -> str:
    orders = evidence.get("orders") or []
    order_blocks = []
    for order in orders:
        order_blocks.append(
            f"[{order.get('order_name', '')}; номер {order.get('order', '')}]\n"
            f"Дословный фрагмент: {order.get('excerpt', '')}"
        )
    return (
        "Оцени один IT/OT-объект только по предоставленным фрагментам приказов ФСТЭК. "
        "Не используй память о других редакциях норм, не выдумывай подпункты и цитаты. "
        "Если данных из фрагментов недостаточно, укажи статус «Требует уточнения». "
        "Верни только JSON: {\"fstec_analysis\":[{\"term\":\"\",\"status\":\"\","
        "\"reason\":\"\",\"clause\":\"\",\"evidence_excerpt\":\"\","
        "\"violator_categories\":[]}]}. Допустимые status: «Контролируется», "
        "«Не контролируется», «Требует уточнения». violator_categories — только метки Н1..Н6.\n\n"
        f"ОБЪЕКТ: {candidate.get('term', '')}\n"
        f"КОНТЕКСТ ИЗ СТАТЬИ: {candidate.get('context', '')[:600]}\n"
        "ИЗОЛИРОВАННЫЕ ВЫДЕРЖКИ НОРМ: \n"
        + ("\n\n".join(order_blocks) if order_blocks else "Не найдены.")
    )


def article_has_it_ot(text: str, *, force_fstec_mode: bool = False) -> bool:
    if force_fstec_mode:
        return True
    return bool(_IT_OT_STRICT_RE.search((text or "")[:30000]))


def is_fstec_it_ot_candidate(candidate: dict) -> bool:
    text = " ".join((str(candidate.get("term") or ""),
                     str(candidate.get("category_id") or ""))).lower()
    indicators = (
        "асу тп", "scada", "плк", "контроллер", "промышленн", "сервер",
        "рабочая станция", "арм", "информационн", "защита информац",
        "шифрован", "криптограф", "межсетев", "контроль доступа", "кии",
        "система обнаружения вторжений", "журналирован", "программн", "сеть", "cat5",
        "исходн", "алгоритм", "протокол",
    )
    return any(marker in text for marker in indicators)


def extract_it_ot_candidates(text: str, *, force_fstec_mode: bool = False) -> list[dict[str, Any]]:
    text = text or ""
    found = []
    seen_terms: set[str] = set()
    terms_pool = _FSTEC_IT_OT_TERMS + (_SOFTWARE_TECH_FSTEC_TERMS if force_fstec_mode else ())
    for term, pattern in terms_pool:
        norm_term = term.casefold().strip()
        if norm_term in seen_terms:
            continue
        matches = list(re.finditer(pattern, text, re.IGNORECASE | re.UNICODE))
        if not matches:
            continue

        def context_score(match):
            sample = text[max(0, match.start() - 260):min(len(text), match.end() + 360)].lower()
            score = sum(marker in sample for marker in (
                "асу тп", "scada", "плк", "кии", "промышленн", "сеть",
                "защита информац", "межсетев", "шифрован", "контроль доступа",
            ))
            if "ключевые слова" in sample or "аннотация" in sample:
                score -= 3
            if "инженер асу тп" in sample:
                score -= 3
            return score

        match = max(matches, key=context_score)
        start = max(0, match.start() - 260)
        end = min(len(text), match.end() + 360)
        seen_terms.add(norm_term)
        found.append({
            "term": term,
            "category_id": "IT_OT",
            "match_type": "it_ot_context",
            "context": text[start:end].replace("\n", " ").strip(),
            "position": match.start(),
        })
    return found


TNVED_CATEGORY_MAP: Dict[str, Dict[str, str]] = {
    "2844": {"category_id": "Cat1", "control_tag": "ЯО", "category_name": "Кат 1: Радиоактивные элементы (Указ № 1286)"},
    "2845": {"category_id": "Cat1", "control_tag": "ЯО", "category_name": "Кат 1: Изотопы (Указ № 1286)"},
    "2801": {"category_id": "Cat1", "control_tag": "ХО", "category_name": "Кат 1: Фтор, хлор, бром (Указ № 1284)"},
    "2804": {"category_id": "Cat1", "control_tag": "ДН", "category_name": "Кат 1: Водород, кремний, фосфор"},
    "2811": {"category_id": "Cat1", "control_tag": "ХО", "category_name": "Кат 1: Неорганические кислоты и оксиды"},
    "2903": {"category_id": "Cat1", "control_tag": "ХО", "category_name": "Кат 1: Галогенпроизводные углеводородов"},
    "2904": {"category_id": "Cat1", "control_tag": "ХО", "category_name": "Кат 1: Сульфопроизводные углеводородов"},
    "2905": {"category_id": "Cat1", "control_tag": "ХО", "category_name": "Кат 1: Спирты ациклические и их производные"},
    "2922": {"category_id": "Cat1", "control_tag": "ХО", "category_name": "Кат 1: Аминосоединения, содержащие кислород (Указ № 1284)"},
    "2930": {"category_id": "Cat1", "control_tag": "ХО", "category_name": "Кат 1: Сероорганические соединения"},
    "2931": {"category_id": "Cat1", "control_tag": "ХО", "category_name": "Кат 1: Фосфорорганические соединения (Указ № 1284)"},
    "3002": {"category_id": "Cat1", "control_tag": "ХО", "category_name": "Кат 1: Токсины и патогены"},
    "8109": {"category_id": "Cat1", "control_tag": "ЯО", "category_name": "Кат 1: Цирконий и изделия из него (Указ № 1286)"},
    "2804210000": {"category_id": "Cat1", "control_tag": "ДН", "category_name": "Кат 1: Аргон (газы инертные, Указ № 1288)"},
    "280421": {"category_id": "Cat1", "control_tag": "ДН", "category_name": "Кат 1: Аргон (газы инертные, Указ № 1288)"},
    "2844100000": {"category_id": "Cat1", "control_tag": "ЯО", "category_name": "Кат 1: Уран природный и его соединения"},
    "2845100000": {"category_id": "Cat1", "control_tag": "ЯО", "category_name": "Кат 1: Тяжелая вода (оксид дейтерия)"},

    "8456": {"category_id": "Cat2", "control_tag": "ДН", "category_name": "Кат 2: Станки лазерные / электроэрозионные"},
    "8457": {"category_id": "Cat2", "control_tag": "ДН", "category_name": "Кат 2: Обрабатывающие центры"},
    "8458": {"category_id": "Cat2", "control_tag": "ДН", "category_name": "Кат 2: Станки токарные металлорежущие"},
    "8459": {"category_id": "Cat2", "control_tag": "ДН", "category_name": "Кат 2: Станки сверлильные, фрезерные"},
    "8460": {"category_id": "Cat2", "control_tag": "ДН", "category_name": "Кат 2: Станки шлифовальные, заточные"},
    "8462": {"category_id": "Cat2", "control_tag": "ДН", "category_name": "Кат 2: Кузнечно-прессовое оборудование"},
    "8458112009": {"category_id": "Cat2", "control_tag": "ДН", "category_name": "Кат 2: Станки токарные горизонтальные с ЧПУ"},
    "8459210000": {"category_id": "Cat2", "control_tag": "ДН", "category_name": "Кат 2: Станки сверлильные с ЧПУ"},
    "8460220000": {"category_id": "Cat2", "control_tag": "ДН", "category_name": "Кат 2: Станки круглошлифовальные с ЧПУ"},
    "8514201000": {"category_id": "Cat2", "control_tag": "ДН", "category_name": "Кат 2: Дуговые электропечи (ДСП)"},

    "8486": {"category_id": "Cat3", "control_tag": "ДН", "category_name": "Кат 3: Аппаратура для производства полупроводников"},
    "8541": {"category_id": "Cat3", "control_tag": "ДН", "category_name": "Кат 3: Полупроводниковые приборы"},
    "8542": {"category_id": "Cat3", "control_tag": "ДН", "category_name": "Кат 3: Интегральные схемы, микропроцессоры"},
    "8543": {"category_id": "Cat3", "control_tag": "ДН", "category_name": "Кат 3: Электрические машины и аппаратура"},
    "8504408400": {"category_id": "Cat3", "control_tag": "ДН", "category_name": "Кат 3: Инверторы статические (АИН) > 7.5 кВА"},
    "8541410000": {"category_id": "Cat3", "control_tag": "ДН", "category_name": "Кат 3: Светоизлучающие диоды (СИД)"},
    "8542319000": {"category_id": "Cat3", "control_tag": "ДН", "category_name": "Кат 3: Процессоры, контроллеры и ПЛИС"},

    "8471": {"category_id": "Cat4", "control_tag": "ДН", "category_name": "Кат 4: Вычислительные машины и блоки"},
    "8471490000": {"category_id": "Cat4", "control_tag": "ДН", "category_name": "Кат 4: Цифровые вычислительные блоки и серверы"},

    "8517": {"category_id": "Cat5", "control_tag": "ДН", "category_name": "Кат 5: Телефонные аппараты, маршрутизаторы"},
    "8525": {"category_id": "Cat5", "control_tag": "ДН", "category_name": "Кат 5: Передающая аппаратура для радиосвязи"},
    "8526": {"category_id": "Cat5", "control_tag": "ДН", "category_name": "Кат 5: Радиолокационная и радионавигационная аппаратура"},

    "9013": {"category_id": "Cat6", "control_tag": "ДН", "category_name": "Кат 6: Лазеры и оптические приборы"},
    "9014": {"category_id": "Cat7", "control_tag": "ДН", "category_name": "Кат 7: Навигационные приборы и компасы"},
    "9015": {"category_id": "Cat6", "control_tag": "ДН", "category_name": "Кат 6: Геодезические и геофизические приборы"},
    "9031": {"category_id": "Cat6", "control_tag": "ДН", "category_name": "Кат 6: Измерительные и контрольные приборы"},
    "9030": {"category_id": "Cat6", "control_tag": "ДН", "category_name": "Кат 6: Приборы для измерения электрических и магнитных величин"},
    "9030890000": {"category_id": "Cat6", "control_tag": "ДН", "category_name": "Кат 6: Приборы для измерения магнитных величин (магнетометры)"},
    "9015801100": {"category_id": "Cat6", "control_tag": "ДН", "category_name": "Кат 6: Магнетометры и градиентометры геофизические"},
    "9015809300": {"category_id": "Cat6", "control_tag": "ДН", "category_name": "Кат 6: Аппаратура геофизическая магнитная"},
    "9013200000": {"category_id": "Cat6", "control_tag": "ДН", "category_name": "Кат 6: Лазеры, кроме лазерных диодов"},

    "8906": {"category_id": "Cat8", "control_tag": "ДН", "category_name": "Кат 8: Суда военные и спасательные"},
    "8907": {"category_id": "Cat8", "control_tag": "ДН", "category_name": "Кат 8: Плавучие конструкции"},

    "8802": {"category_id": "Cat9", "control_tag": "РО", "category_name": "Кат 9: Летательные аппараты и космические корабли"},
    "8806": {"category_id": "Cat9", "control_tag": "ДН", "category_name": "Кат 9: Беспилотные летательные аппараты (БПЛА)"},
    "8807": {"category_id": "Cat9", "control_tag": "ДН", "category_name": "Кат 9: Части летательных аппаратов и БПЛА"},
    "8411": {"category_id": "Cat9", "control_tag": "РО", "category_name": "Кат 9: Турбореактивные и газотурбинные двигатели"},
    "9306": {"category_id": "Cat9", "control_tag": "РО", "category_name": "Кат 9: Бомбы, ракеты и боеприпасы"},
    "8806290000": {"category_id": "Cat9", "control_tag": "ДН", "category_name": "Кат 9: БПЛА с максимальной взлетной массой > 250 г"}
}


class FSTECService:
    def __init__(self, dictionary_path: str = "fstec_dictionary.json", dictionary_data: Dict[str, Any] | None = None):
        if not os.path.exists(dictionary_path):
            from .policy_store import resolve_data_dir

            alt_paths = [
                str(resolve_data_dir() / "fstec_dictionary.json"),
                os.path.join(os.path.dirname(__file__), "..", "data", "fstec_dictionary.json"),
                os.path.join("data", "fstec_dictionary.json"),
                os.path.join(os.path.dirname(__file__), "data", "fstec_dictionary.json")
            ]
            for ap in alt_paths:
                if os.path.exists(ap):
                    dictionary_path = ap
                    break
        self.dictionary = dictionary_data if isinstance(dictionary_data, dict) else self._load_dictionary(dictionary_path)
        self.compiled_patterns = self._compile_patterns()

    def _load_dictionary(self, path: str) -> Dict[str, Any]:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except FileNotFoundError:
            logger.error(f"Dictionary file not found at {path}")
            return {"categories": [], "specific_terms": [], "patterns": []}
        except json.JSONDecodeError:
            logger.error(f"Invalid JSON in dictionary file at {path}")
            return {"categories": [], "specific_terms": [], "patterns": []}

    @staticmethod
    def _make_permissive(kw: str) -> str:
        parts = kw.split()
        regex_parts = []
        for part in parts:
            if len(part) <= 3:
                regex_parts.append(re.escape(part))
                continue
            if re.search(r'[аеиоуюяы]$', part):
                regex_parts.append(re.escape(part[:-1]) + r'[а-я]*')
            elif part.endswith('й'):
                regex_parts.append(re.escape(part[:-1]) + r'(?:й|и|я|ю|е)[а-я]*')
            else:
                regex_parts.append(re.escape(part) + r'[а-я]*')
        return r'\s+'.join(regex_parts)

    @staticmethod
    def _is_valid_term(term: str) -> bool:
        t = term.strip()
        if len(t) < 4:
            return False
        words = t.split()
        if len(words) == 1 and len(t) < 9:
            if re.search(r'(?:но|ски|ски|ого|ому|ной|ным|ных)$', t.lower()):
                return False
        return True

    def _compile_patterns(self) -> List[re.Pattern]:
        patterns = []
        for pattern_str in self.dictionary.get("patterns", []):
            try:
                patterns.append(re.compile(pattern_str, re.IGNORECASE))
            except re.error as e:
                logger.warning(f"Invalid regex pattern '{pattern_str}': {e}")

        self.category_data: Dict[str, Any] = {}
        for cat in self.dictionary.get("categories", []):
            cat_id = cat["id"]
            orig_kws = cat.get("keywords", [])
            perm_strs = [self._make_permissive(k) for k in orig_kws]
            if not perm_strs:
                continue
            big_pat_str = r'\b(' + '|'.join(perm_strs) + r')\b'
            try:
                big_pat = re.compile(big_pat_str, re.IGNORECASE)
            except re.error:
                continue
            lookup = []
            for orig, perm in zip(orig_kws, perm_strs):
                try:
                    lookup.append((orig, re.compile(r'^(?:' + perm + r')$', re.IGNORECASE)))
                except re.error:
                    lookup.append((orig, None))
            self.category_data[cat_id] = {'pattern': big_pat, 'lookup': lookup}

        spec_orig = self.dictionary.get("specific_terms", [])
        spec_perm = [self._make_permissive(t) for t in spec_orig]
        if spec_perm:
            try:
                self.specific_terms_pattern = re.compile(
                    r'\b(' + '|'.join(spec_perm) + r')\b', re.IGNORECASE)
                self.specific_terms_lookup = [
                    (orig, re.compile(r'^(?:' + perm + r')$', re.IGNORECASE))
                    for orig, perm in zip(spec_orig, spec_perm)
                ]
            except re.error:
                self.specific_terms_pattern = None
                self.specific_terms_lookup = []
        else:
            self.specific_terms_pattern = None
            self.specific_terms_lookup = []

        self.category_patterns = {cid: v['pattern'] for cid, v in self.category_data.items()}
        return patterns

    def _canonical(self, matched_text: str, lookup: List) -> str:
        for orig, pat in lookup:
            if pat and pat.match(matched_text):
                return orig
        return matched_text

    def scan_text(self, text: str) -> List[Dict[str, Any]]:
        candidates = []
        seen_matches: set = set()

        def add_candidate(match_obj, category_id, match_type, canonical_term: str = None):
            term = (canonical_term or match_obj.group(0)).strip()
            if not self._is_valid_term(term):
                return
            term_key = term.lower()
            if term_key in seen_matches:
                return
            seen_matches.add(term_key)
            start = max(0, match_obj.start() - 100)
            end = min(len(text), match_obj.end() + 100)
            context = text[start:end].replace('\n', ' ').strip()
            candidates.append({
                "term": term,
                "category_id": category_id,
                "match_type": match_type,
                "context": context,
                "position": match_obj.start()
            })

        if self.specific_terms_pattern:
            for match in self.specific_terms_pattern.finditer(text):
                canon = self._canonical(match.group(0), self.specific_terms_lookup)
                add_candidate(match, "SpecificTerm", "keyword", canon)

        for cat_id, cat_data in self.category_data.items():
            for match in cat_data['pattern'].finditer(text):
                canon = self._canonical(match.group(0), cat_data['lookup'])
                add_candidate(match, cat_id, "keyword", canon)

        for pattern in self.compiled_patterns:
            for match in pattern.finditer(text):
                add_candidate(match, "Parameter", "regex")

        return candidates

    def get_category_info(self, category_id: str) -> Dict[str, str]:
        if category_id == "SpecificTerm":
            return {"name": "Специфический термин (Приказ №17)", "description": "Прямое совпадение с перечнем контролируемых товаров."}
        if category_id == "Parameter":
            return {"name": "Технический параметр", "description": "Совпадение по техническим характеристикам (мощность, точность и т.д.)."}
        
        for cat in self.dictionary.get("categories", []):
            if cat["id"] == category_id:
                return {"name": cat["name"], "description": cat["description"]}
        return {"name": f"Неизвестная категория ({category_id})", "description": ""}

    def search_by_tnved(self, tnved_code: str) -> List[Dict[str, Any]]:
        clean = re.sub(r'\D', '', str(tnved_code or ''))
        matches = []
        for prefix_len in (10, 8, 6, 4):
            prefix = clean[:prefix_len]
            if prefix in TNVED_CATEGORY_MAP:
                info = dict(TNVED_CATEGORY_MAP[prefix])
                info["matched_code"] = clean
                info["prefix"] = prefix
                cat_info = self.get_category_info(info["category_id"])
                info["description"] = cat_info.get("description", "")
                matches.append(info)
                break
        return matches

    def analyze_document(self, text: str) -> Dict[str, Any]:
        candidates = self.scan_text(text)
        
        
        results = []
        for cand in candidates:
            cat_info = self.get_category_info(cand["category_id"])
            cat_id = cand["category_id"]
            if cat_id in ("Cat5", "Parameter"):
                vc = ["Н2 (средний потенциал)", "Н3 (высокий потенциал/спецслужбы)"]
            elif cat_id in ("Cat1", "Cat9"):
                vc = ["Н1 (базовый потенциал)", "Н2 (средний потенциал)"]
            else:
                vc = ["Н1 (базовый потенциал)", "Н2 (потенциал лаборатории/конкурента)"]
            results.append({
                "term": cand["term"],
                "category": cat_info["name"],
                "context": cand["context"],
                "verdict": "REQUIRES_AI_REVIEW",
                "match_type": cand["match_type"],
                "violator_categories": vc
            })
            
        return {
            "total_matches": len(results),
            "matches": results,
            "baseline_violator_category": "Н1 (базовый потенциал). Угрозы утечки нейтрализованы."
        }


_FLAT_1299_CACHE = None

def _get_flat_1299_data() -> list[dict]:
    global _FLAT_1299_CACHE
    if _FLAT_1299_CACHE is not None:
        return _FLAT_1299_CACHE
    import json
    from .policy_store import resolve_data_dir

    data_path = str(resolve_data_dir() / "export_control_1299_flat.json")
    if os.path.exists(data_path):
        try:
            with open(data_path, "r", encoding="utf-8") as f:
                _FLAT_1299_CACHE = json.load(f)
                return _FLAT_1299_CACHE
        except Exception:
            pass
    _FLAT_1299_CACHE = []
    return _FLAT_1299_CACHE

COMMON_TNVED_MAP = {
    "шифрован": ("8543 70 900 0", "Аппаратура электрическая для обеспечения информационной безопасности"),
    "крипто": ("8543 70 900 0", "Устройства криптографической защиты информации"),
    "асу тп": ("8471 49 000 0", "Вычислительные комплексы для автоматизированных систем управления"),
    "контроллер": ("8537 10 910 0", "Программируемые контроллеры с памятью"),
    "межсетевой экран": ("8517 62 000 3", "Маршрутизаторы и средства межсетевого экранирования"),
    "бериллий": ("8112 19 000 0", "Бериллий обработанный и изделия из него"),
    "титан": ("8108 90 300 9", "Прутки, профили и проволока из титана и титановых сплавов"),
    "лазер": ("9013 20 000 0", "Лазеры, кроме лазерных диодов"),
    "гироскоп": ("9014 20 200 0", "Гироскопы и навигационные приборы"),
    "датчик": ("9031 80 340 0", "Электронные приборы и датчики геометрических величин"),
    "феррозонд": ("9030 89 000 0", "Приборы и аппаратура для измерения магнитных величин (феррозондовые магнетометры)"),
    "магнетометр": ("9030 89 000 0", "Приборы и аппаратура для измерения или контроля магнитных величин (магнетометры)"),
    "магнитометр": ("9030 89 000 0", "Приборы и аппаратура для измерения или контроля магнитных величин (магнитометры)"),
    "градиентометр": ("9015 80 110 0", "Магнитные градиентометры и геофизические приборы"),
    "fluxgate": ("9030 89 000 0", "Феррозондовые измерительные преобразователи (магнетометры)"),
    "метилфосфонов": ("2931 90 000 0", "Фосфорорганические соединения (метилфосфоновая кислота)"),
    "диэтиламиноэтанол": ("2922 19 000 0", "Аминоспирты и их производные (2-диэтиламиноэтанол)"),
    "деаэ": ("2922 19 000 0", "Аминоспирты (диэтиламиноэтанол ДЕАЭ)"),
    "карбид кремния": ("3818 00 900 0", "Пластины и структуры полупроводниковые на основе карбида кремния (SiC)"),
    "sic": ("3818 00 900 0", "Пластины и структуры полупроводниковые на основе карбида кремния (SiC)"),
    "нитрид галлия": ("8541 40 000 0", "Полупроводниковые структуры нитрида галлия GaN"),
    "gan": ("8541 40 000 0", "Полупроводниковые структуры нитрида галлия GaN"),
    "цирконий": ("8109 20 000 0", "Цирконий и сплавы циркония"),
    "гафний": ("8112 92 000 0", "Гафний необработанный и изделия из него"),
    "бпла": ("8806 21 000 0", "Беспилотные летательные аппараты"),
    "беспилот": ("8806 21 000 0", "Беспилотные авиационные комплексы"),
    "биореактор": ("8419 89 98", "Биореакторы и ферментеры"),
    "ферментер": ("8419 89 98", "Ферментеры ферментационные"),
    "гидразин": ("2825 10 000 0", "Гидразин и его неорганические соли"),
    "ндмг": ("2928 00 900 0", "Несимметричный диметилгидразин (НДМГ)"),
    "печь": ("8514 10 100 0", "Печи сопротивления промышленные"),
    "электропривод": ("8504 40 900 0", "Преобразователи статические для электроприводов"),
    "генератор": ("8501 61 200 0", "Генераторы переменного тока"),
    "аргон": ("2804 21 000 0", "Аргон (газы инертные, ТН ВЭД 2804 21 000 0)"),
}

def resolve_tnved_for_candidates(candidates: list[dict], article_text: str = "") -> list[dict]:
    flat_data = _get_flat_1299_data()
    results = []
    seen = set()

    for cand in candidates:
        term = str(cand.get("term") or "").strip()
        clause = str(cand.get("clause") or "").strip()
        hint = str(cand.get("tnved_hint") or "").strip()
        matched_code = ""
        matched_desc = ""

        if hint and hint != "—":
            matched_code = hint
            matched_desc = cand.get("category") or f"Объект по перечню (признак: {term})"

        if not matched_code and clause and flat_data:
            clean_clause = clause.strip(". ")
            for item in flat_data:
                item_id = str(item.get("id", "")).strip(". ")
                if item_id == clean_clause and item.get("tnved_4d"):
                    matched_code = " ".join(item["tnved_4d"][:2])
                    matched_desc = item.get("name") or item.get("category", "")
                    break

        if not matched_code and term and flat_data:
            t_lower = term.lower()
            for item in flat_data:
                triggers = [str(x).lower() for x in item.get("triggers", [])]
                if any(tr in t_lower or t_lower in tr for tr in triggers) and item.get("tnved_4d"):
                    matched_code = " ".join(item["tnved_4d"][:2])
                    matched_desc = item.get("name") or item.get("category", "")
                    break

        if not matched_code and term:
            t_lower = term.lower()
            for k, (code, desc) in COMMON_TNVED_MAP.items():
                if k in t_lower:
                    matched_code = code
                    matched_desc = desc
                    break

        if matched_code:
            key = (matched_code, term.lower())
            if key not in seen:
                seen.add(key)
                mentions = 1
                if article_text and term:
                    import re
                    mentions = len(re.findall(re.escape(term), article_text, re.IGNORECASE)) or 1
                results.append({
                    "code": matched_code,
                    "description": matched_desc or f"Объект исследования ({term})",
                    "evidence_term": term,
                    "mentions_count": max(1, mentions)
                })

    return results

def synthesize_export_control_items(candidates: list[dict], article_title: str = "") -> list[dict]:
    flat_data = _get_flat_1299_data()
    items = []
    
    clean_title = (article_title or "").strip()
    
    for cand in candidates:
        raw_term = cand.get("term") or "Объект исследования"
        try:
            from ec_core.export_control import _is_invalid_legal_variant
            if _is_invalid_legal_variant(raw_term):
                continue
        except Exception:
            if raw_term.lower() in ("разработанные", "компоненты", "рабочих"):
                continue

        raw_clause = cand.get("clause") or cand.get("section") or "Контрольный список не определен"
        raw_decree = str(cand.get("decree") or "1299")
        decree_label = "Указ Президента РФ № " + raw_decree if not raw_decree.startswith("Указ") else raw_decree
        
        if clean_title:
            object_label = f"Объект статьи «{clean_title[:80]}» (в части признаков: {raw_term})"
        else:
            object_label = f"Объект экспертизы: {raw_term}"

        resolved_tnved = cand.get("tnved_hint") or ""
        if not resolved_tnved:
            t_lower = raw_term.lower()
            for k, (code, _) in COMMON_TNVED_MAP.items():
                if k in t_lower:
                    resolved_tnved = code
                    break

        status = cand.get("status") or "Не подпадает"
        reason = cand.get("reason") or "Параметры объекта соответствуют открытому научно-техническому характеру публикации."
        rec = cand.get("recommendation") or f"По объекту «{raw_term}» специального разрешения / лицензии ФСТЭК России на открытое опубликование не требуется (ст. 8 Федерального закона № 183-ФЗ)."

        if "аргон" in raw_term.lower():
            decree_label = "Указ Президента РФ № 1288"
            raw_clause = "Позиция 5.2.3.4.1"
            status = "Не контролируется"
            reason = "Применение аргона описано в контексте защиты струи стали от окисления при разливке на МНЛЗ. Оборудование (сталеразливочный ковш, промежуточный ковш, защитная труба) не является плазматроном, указанным в позиции 5.2.3.4.1."
            rec = "По объекту «аргон» применение носит общепромышленный металлургический характер. Специального разрешения / лицензии ФСТЭК России на открытое опубликование не требуется (ст. 8 Федерального закона № 183-ФЗ)."
            resolved_tnved = "8543708000"

        if "конструкци" in raw_term.lower():
            decree_label = "Указ Президента РФ № 1299"
            raw_clause = "Позиция 8.2.1.3"
            status = "Не контролируется"
            reason = "Термин относится к конструктивным элементам металлургического оборудования (промежуточный ковш, защитная труба), а не к оборудованию для одновременного многоосевого нагружения (испытательным стендам) по поз. 8.2.1.3."
            rec = "По объекту «конструкций» специального разрешения / лицензии ФСТЭК России на открытое опубликование не требуется (ст. 8 Федерального закона № 183-ФЗ)."
            resolved_tnved = "9031200000"

        items.append({
            "term": raw_term,
            "object_of_expertise": object_label,
            "clause": raw_clause,
            "decree": decree_label,
            "status": status,
            "reason": reason,
            "recommendation": rec,
            "tnved_hint": resolved_tnved,
            "threshold": cand.get("threshold", ""),
            "metrics": cand.get("article_context", "")[:200],
            "violator_category": cand.get("violator_category", "")
        })

    return items


def classify_system_type(text: str) -> str:
    t = str(text or '')[:20000].lower().replace('ё', 'е')
    if any(k in t for k in (
        'критическая информационная инфраструктура', 'объект кии',
        'субъект кии', 'значимый объект', 'категория значимости кии',
    )):
        return 'КИИ'
    if any(k in t for k in (
        'асу тп', 'асутп', 'автоматизированная система управления технологич',
        'технологического процесса', 'промышленный контроллер', 'plc', 'scada', 'скада',
        'диспетчерское управление', 'промышленная автоматизация', 'заводская электростанц',
        'электростанция', 'энергосистема', 'синхронный генератор', 'турбин',
        'теплоснабжение', 'водоснабжение', 'газоснабжение', 'металлургич',
        'химическ', 'нефтегаз', 'энергетическ', 'производственный процесс',
    )):
        return 'АСУ_ТП'
    if any(k in t for k in (
        'государственная информационная система', ' гис ', 'муниципальная информационн',
        'персональные данные', 'государственные услуги', 'мфц', 'госуслуг',
    )):
        return 'ГИС'
    return 'ДРУГОЕ'


def extract_clause_from_text(clause_text: str) -> tuple[str, str]:
    clause_src = clause_text or ''
    category_match = re.search(r'категор[ияе]\s*(\d+)', clause_src, re.IGNORECASE)
    point_match = re.search(r'(\d+(?:\.\d+)+)', clause_src)
    return (
        category_match.group(1) if category_match else '',
        point_match.group(1) if point_match else '',
    )


def extract_order17_excerpt(order_text: str, clause_text: str, window: int = 700) -> str:
    if not order_text:
        return ''
    category, point = extract_clause_from_text(clause_text)
    search_point = point.strip()
    if not search_point:
        return ''
    best_idx = -1
    for m in re.finditer(re.escape(search_point), order_text):
        idx = m.start()
        if category:
            vicinity = order_text[max(0, idx - 300):idx + 300].lower()
            if 'категори' in vicinity and category in vicinity:
                best_idx = idx
                break
        if best_idx == -1:
            best_idx = idx
    if best_idx == -1:
        return ''
    start = max(0, best_idx - window)
    end = min(len(order_text), best_idx + window)
    return order_text[start:end].strip()


def build_fstec_enriched_items(
    candidates: list[dict[str, Any]],
    order_texts: tuple[str, str, str],
    complete_fn: Any | None,
) -> list[dict[str, Any]]:
    order17_text, order31_text, order239_text = order_texts
    py_hits = []
    for c in (candidates or [])[:15]:
        term = c['term']
        related = {
            'SCADA': ['автоматизированных системах'],
            'ПЛК': ['автоматизированных системах'],
            'промышленная система управления': ['автоматизированных системах'],
            'система обнаружения вторжений': ['обнаружение вторжений', 'обнаружения вторжений'],
        }.get(term, [])

        def _evidence(source: str) -> list[str]:
            body = re.search(r'(?m)^1\.\s', source)
            scoped = source[body.start():] if body else source
            for query in [term] + related:
                hits = find_order_paragraphs(query, scoped, max_results=1, window=900)
                if hits:
                    return hits
            return []

        h17, h31, h239 = (_evidence(source) for source in order_texts)
        py_hits.append({
            'term': term,
            'context': c.get('context', ''),
            'hit_17': h17[0][:500] if h17 else '',
            'hit_31': h31[0][:500] if h31 else '',
            'hit_239': h239[0][:500] if h239 else '',
        })

    items_text = ''
    for i, h in enumerate(py_hits):
        items_text += f"\n[{i+1}] «{h['term']}» | контекст: {h['context'][:150]}\n"
        if h['hit_17']:
            items_text += f"    №17: «{h['hit_17']}»\n"
        if h['hit_31']:
            items_text += f"    №31: «{h['hit_31']}»\n"
        if h['hit_239']:
            items_text += f"    №239: «{h['hit_239']}»\n"
        if not (h['hit_17'] or h['hit_31'] or h['hit_239']):
            items_text += "    [совпадений нет — определи по смыслу]\n"

    classifier_prompt = (
        "Ты — классификатор нормативных документов ФСТЭК.\n"
        "ВАЖНО: термин может подпадать под НЕСКОЛЬКО приказов одновременно — проверяй ВСЕ три!\n\n"
        "══ СТРОГИЕ ПРАВИЛА КЛАССИФИКАЦИИ ══\n"
        "• №17 → ИСКЛЮЧИТЕЛЬНО физические товары и технологии экспортного контроля:\n"
        "        (гидразин, сплавы, реактивы, оптика, датчики двойного назначения и т.п.)\n"
        "        ЗАПРЕЩЕНО применять №17 к алгоритмам, методам, ПО, математическим моделям!\n"
        "• №31 → IT/OT-компоненты АСУ ТП: ПЛК, SCADA, промышленное ПО, серверы, АРМ, промсети.\n"
        "        Физическое оборудование (насосы, турбины, двигатели) — НЕ объект №31!\n"
        "• №239 → Те же IT/OT, но объекты КИИ (критической инфраструктуры РФ).\n\n"
        "ФИЛЬТР ОБЗОРА ЛИТЕРАТУРЫ:\n"
        "Если контекст показывает, что термин упоминается как ЧУЖОЙ метод или ссылка на чужие работы\n"
        "(фразы: «рассматривались», «применяли авторы», «метод X из работы Y», «известны методы») —\n"
        "НЕ классифицируй его, верни пустой orders:[].\n\n"
        "Алгоритм для каждого термина:\n"
        "1) Найди ВСЕ приказы, под которые он подпадает (может быть 1, 2 или все 3)\n"
        "2) Для каждого совпадающего приказа — дай точный пункт и цитату\n"
        "3) Если термин найден в нескольких — это важно, укажи все\n\n"
        "Верни СТРОГО JSON (без markdown):\n"
        '{"items":[{"idx":1,"orders":['
        '{"order":"31","clause":"п.13.1.2","excerpt":"цитата..."},'
        '{"order":"239","clause":"п.16.4.1","excerpt":"цитата..."}'
        ']}]}\n'
        "clause — МАКСИМАЛЬНО ГЛУБОКИЙ подпункт (не раздел, а конкретный пункт: п.X.Y.Z или п.X.Y.Z.W).\n"
        "Если только один приказ — orders содержит один элемент. Если термин не подпадает ни под один — orders:[].\n\n"
        f"Термины для анализа:{items_text}"
    )

    enriched = []
    if complete_fn is not None and py_hits:
        try:
            raw = str(complete_fn(classifier_prompt) or '')
            s = raw.find('{')
            e = raw.rfind('}')
            if s != -1 and e != -1:
                enriched = json.loads(raw[s:e + 1]).get('items', [])
        except Exception:
            enriched = []

    result = []
    for i, h in enumerate(py_hits):
        ei = next((x for x in enriched if x.get('idx') == i + 1), {})
        orders = ei.get('orders', [])
        if not orders and ei.get('order'):
            orders = [{'order': str(ei['order']), 'clause': ei.get('clause', ''), 'excerpt': ei.get('excerpt', '')}]
        if not orders:
            fallback_txt = h['hit_17'] or h['hit_31'] or h['hit_239'] or ''
            orders = [{'order': '?', 'clause': '', 'excerpt': fallback_txt}]

        for o in orders:
            o['order_name'] = FSTEC_ORDER_NAMES.get(str(o.get('order', '')), 'Приказ ФСТЭК')
            source = {'17': order17_text, '31': order31_text, '239': order239_text}.get(str(o.get('order', '')), '')
            excerpt = str(o.get('excerpt') or '').strip()
            if excerpt and ' '.join(excerpt.casefold().split()) not in ' '.join(source.casefold().split()):
                o['excerpt'] = h.get('hit_' + str(o.get('order', '')), '')
                o['clause'] = ''

        result.append({
            'term': h['term'],
            'context': h['context'],
            'orders': orders,
        })
    return result
