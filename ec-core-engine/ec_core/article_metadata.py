from __future__ import annotations

import json
import math
import re
from typing import Any


_TITLE_SKIP = re.compile(
    r"^(удк|ббк|doi|issn|udc|e-?mail|http|www|©|@|тел\.|fax|evaluation|warning|spire"
    r"|предварительн|preliminary.version|draft.version|for.review|confidential"
    r"|аннотация|abstract|введение|ключевые|keywords|список|references"
    r"|вестник|журнал|journal|proceedings|сборник|том\b|выпуск\b|volume|issue|специальный\s+выпуск|вычислительные\s+технологии"
    r"|наука и образование|научно.технический|известия вузов|труды"
    r"|фгбоу|фгаоу|фгбун|фгбу|фгку|мгту|мгу|спбгу|нию|вуз|университет|институт|академия"
    r"|вкво-\d{4}|поступила\s*:|рецензирование\s*:|принята\s+к\s+печати\s*:|история\s+статьи"
    r"|магнитогорск|москв|санкт.петербург|новосибирск|екатеринбург"
    r"|российская федерация|россия, |russian federation|\d{1,4}фгб|\d{1,4}[А-ЯЁA-Z]"
    r"|\d{1,4}[\.)]\s)", re.IGNORECASE,
)
_EXPANDED_RUBRICS = {
    'электротехника', 'электроэнергетика', 'энергетика', 'металлургия',
    'материаловедение', 'машиностроение', 'автоматизация', 'автоматизация и управление',
    'информатика', 'вычислительная техника', 'горное дело', 'горное дело и геология',
    'строительство', 'строительство и архитектура', 'литейное производство',
    'обработка металлов давлением', 'научная статья', 'оригинальная статья',
    'обзорная статья', 'краткие сообщения', 'письма в редакцию', 'передовая статья',
    'теория и практика', 'экология и безопасность', 'гуманитарные науки',
    'экономика и управление', 'технические науки', 'научные сообщения',
    'electrical engineering', 'power engineering', 'materials science',
    'original paper', 'research paper', 'review article', 'research article'
}

_RUBRIC_PREFIX_RE = re.compile(
    r'^(?:раздел|рубрика|секция|направление|тематический\s+раздел|'
    r'научная\s+статья|обзорная\s+статья|оригинальная\s+статья|'
    r'research\s+article|original\s+paper|review\s+paper)'
    r'[\s:—\-]+', re.IGNORECASE
)

_AUTHOR_KEYWORDS = re.compile(
    r"(?:^|\n)\s*(?:ключевые\s+слова|keywords?)\s*:\s*([^\n]{1,1000})",
    re.IGNORECASE,
)
_NAME = re.compile(
    r"(?<![\wА-ЯЁа-яё])(?:[А-ЯЁ][а-яё]{2,}\s+[А-ЯЁ]\.[А-ЯЁ]\.?"
    r"|[А-ЯЁ]\.[А-ЯЁ]\.\s+[А-ЯЁ][а-яё]{2,}"
    r"|[А-ЯЁ][а-яё]{2,}\s+[А-ЯЁ][а-яё]{2,}\s+[А-ЯЁ][а-яё]{2,})"
)
_AFFILIATION = re.compile(
    r"(?:университет|институт|академия|федеральн|лаборатори|кафедр|university|institute|"
    r"academy|department|laboratory|college)", re.IGNORECASE,
)
_PROCEEDINGS_RE = re.compile(
    r"(?:сборник\s+(?:тезис|трудов|материал|докладов|статей)"
    r"|материалы\s+(?:\w+\s+){0,4}(?:конференции|съезда|симпозиума|форума|семинара)"
    r"|proceedings\s+of|труды\s+(?:\w+\s+){0,3}конференции"
    r"|под\s+редакцией|ответственный\s+редактор|редакционная\s+коллегия|редколлегия"
    r"|rolling\s+practice\s+\d{4})", re.IGNORECASE,
)


def clean_author_name(name: str) -> str:
    if not name:
        return ""
    name = re.sub(r'[*†‡§0-9]+', '', str(name)).strip(' ,;')
    parts = name.split()
    if not parts:
        return ""
    last = parts[-1]
    m_en = re.match(r'^([A-Z][a-z]+?(?:in|ov|ev|iy|yy|oy|ski|sky|ich|yk|uk|ko|er|or|an|en|on))([a-e])$', last)
    if m_en:
        parts[-1] = m_en.group(1)
    elif not last.endswith(('ов', 'ев', 'ёв', 'ин', 'ын', 'ова', 'ева', 'ёва', 'ина', 'ына', 'ская', 'цкая')):
        m_ru = re.match(r'^([А-ЯЁ][а-яё]+?(?:ин|ов|ев|ий|ый|ой|ский|цкий|ич|ук|юк|ко))([а-д])$', last)
        if m_ru:
            parts[-1] = m_ru.group(1)
    return ' '.join(parts)


def extract_title(text: str, fallback: str = "") -> str:
    head = (text or "")[:4000]
    labelled = re.search(r"(?<!\w)(?:тема|на\s+тему)\s*[:\s]+([^\n]{15,300})", head, re.I)
    if labelled and is_plausible_title(labelled.group(1)):
        return re.sub(r"\s+", " ", labelled.group(1)).strip()
    lines = [line.strip() for line in head.splitlines() if line.strip()]

    _author_boundary_re = re.compile(
        r'\b(?:[А-ЯЁA-Z]\.\s*[А-ЯЁA-Z]\.?\s+[А-ЯЁA-Z][a-zа-яё]+|'
        r'[А-ЯЁA-Z][a-zа-яё]+\s+[А-ЯЁA-Z]\.\s*[А-ЯЁA-Z]\.?|'
        r'[A-Z][a-z]{2,}\s+[A-Z]\.\s+[A-Z][a-z]+)\b'
    )

    def _is_author_header_line(val: str) -> bool:
        if not _author_boundary_re.search(val):
            return False
        rem = _author_boundary_re.sub('', val)
        rem = re.sub(r'[\s,.;:*†‡§0-9a-zа-я]{0,3}\b(and|и)\b', '', rem, flags=re.I)
        rem = re.sub(r'[\s,.;:*†‡§\-–—()]+', '', rem)
        return len(rem) < 12

    udk_idx = -1
    for idx, line in enumerate(lines):
        if re.match(r'^удк\b', line, re.IGNORECASE):
            udk_idx = idx
            break

    search_start = (udk_idx + 1) if udk_idx != -1 else 0

    title_start_idx = -1
    for idx in range(search_start, len(lines)):
        line = lines[idx]
        if 15 < len(line) < 300 and not _TITLE_SKIP.match(line) and not _is_author_header_line(line):
            ratio = sum(char.isupper() for char in line) / max(len(line), 1)
            if ratio > 0.40 and is_plausible_title(line):
                title_start_idx = idx
                break
    if title_start_idx == -1:
        for idx in range(search_start, len(lines)):
            line = lines[idx]
            if (20 < len(line) < 300 and not _TITLE_SKIP.match(line)
                    and not _is_author_header_line(line)
                    and re.search(r"[а-яёa-z]{3,}", line, re.IGNORECASE)
                    and is_plausible_title(line)):
                title_start_idx = idx
                break
    if title_start_idx == -1 and udk_idx != -1:
        for idx in range(0, udk_idx):
            line = lines[idx]
            if (20 < len(line) < 300 and not _TITLE_SKIP.match(line)
                    and not _is_author_header_line(line)
                    and is_plausible_title(line)):
                title_start_idx = idx
                break

    if title_start_idx != -1:
        full_title_parts = [lines[title_start_idx]]
        for next_line in lines[title_start_idx + 1: title_start_idx + 4]:
            if _TITLE_SKIP.match(next_line):
                break
            if _author_boundary_re.search(next_line) or _is_author_header_line(next_line):
                break
            if _AFFILIATION.search(next_line):
                break
            if next_line[0].isupper() and len(next_line) > 110:
                break
            if len(next_line) > 2 and (
                next_line[0].islower()
                or (len(next_line) <= 110 and (
                    next_line.split()[0].lower() in ('on', 'of', 'in', 'and', 'for', 'with', 'by', 'на', 'в', 'и', 'по', 'для', 'из', 'к')
                    or not full_title_parts[-1].endswith(('.', '!', '?'))
                ))
            ):
                full_title_parts.append(next_line)
            else:
                break
        combined_title = re.sub(r'\s+', ' ', ' '.join(full_title_parts)).strip()
        if is_plausible_title(combined_title):
            return combined_title
        return re.sub(r'\s+', ' ', lines[title_start_idx]).strip()

    return str(fallback or "")


def is_plausible_title(value: str) -> bool:
    value = (value or "").strip()
    if not (15 <= len(value) <= 450):
        return False
    if _TITLE_SKIP.match(value):
        return False
    clean = re.sub(r'^[ .:\t\-–—]+|[ .:\t\-–—]+$', '', value.casefold())
    if clean in _EXPANDED_RUBRICS:
        return False
    if _RUBRIC_PREFIX_RE.match(value):
        return False
    if len(value) <= 50 and any(r == clean or clean.startswith(r + ' ') for r in _EXPANDED_RUBRICS):
        return False
    if re.search(r"\b(?:журнал|journal|том|volume|выпуск|issue|issn|doi)\b", value, re.I):
        return False
    return True


_TITLE_ACRONYMS = frozenset({
    "МГТУ", "НИИ", "РФ", "СССР", "ГОСТ", "АСУ", "АСУТП", "ТП", "ПЛК", "ЧРП",
    "ШИМ", "ПИД", "ЭВМ", "СВЧ", "УВЧ", "ТЭЦ", "ГЭС", "АЭС", "ГРЭС", "КИИ",
    "ИБ", "МНЛЗ", "УНРС", "ККЦ", "ДСП", "ЭСПЦ", "ЛЭП", "БПЛА", "БЛА", "КПД",
    "ГТД", "КВД", "СЛП", "БИНС", "СНС", "ДУС", "МБПЛА", "КИССН", "РФФИ", "РНФ",
    "РАН", "СО", "ЦОД", "ПК", "ДН", "ЗИИ", "КСИИ",
    "ЭДС", "МДС", "ДПТ", "ДПР", "ТВЭЛ", "ТН", "ВЭД", "ЕАЭС", "ФСТЭК", "ЭК",
    "ВОО", "LED", "LCD", "OLED", "MATLAB", "SIMULINK", "SCADA", "PLC", "PWM",
    "PID", "IGBT", "MOSFET", "DSP", "FPGA", "RF", "AC", "DC", "UAV", "CNN",
    "LLM", "AI", "IT", "OT", "IP", "USB", "CAD", "FEM", "CFD", "XRD", "SEM",
    "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
})

_TITLE_UNITS = {
    "ВТ": "Вт", "КВТ": "кВт", "МВТ": "МВт",
    "ГЦ": "Гц", "КГЦ": "кГц", "МГЦ": "МГц", "ГГЦ": "ГГц",
    "МПА": "МПа", "ГПА": "ГПа",
}


def normalize_display_title(title: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(title or "")).strip()
    if not cleaned:
        return ""
    alpha = [ch for ch in cleaned if ch.isalpha()]
    if len(alpha) >= 12 and (sum(ch.isupper() for ch in alpha) / len(alpha)) > 0.70:
        tokens = cleaned.split(" ")
        rebuilt: list[str] = []
        first_alpha_done = False
        for tok in tokens:
            parts = tok.split("-")
            new_parts: list[str] = []
            for part in parts:
                m = re.match(r"^([^А-ЯЁA-Zа-яёa-z0-9]*)(.*?)([^А-ЯЁA-Zа-яёa-z0-9]*)$", part)
                prefix, core, suffix = (m.group(1), m.group(2), m.group(3)) if m else ("", part, "")
                upper_core = core.upper()
                if not core:
                    new_parts.append(part)
                elif upper_core in _TITLE_UNITS:
                    new_parts.append(prefix + _TITLE_UNITS[upper_core] + suffix)
                    first_alpha_done = True
                elif upper_core in _TITLE_ACRONYMS or re.fullmatch(r"(?:[А-ЯЁA-Z]\.){1,2}[А-ЯЁA-Z]?", core):
                    new_parts.append(prefix + upper_core + suffix)
                    first_alpha_done = True
                elif not first_alpha_done and any(c.isalpha() for c in core):
                    new_parts.append(prefix + core[:1].upper() + core[1:].lower() + suffix)
                    first_alpha_done = True
                else:
                    new_parts.append(prefix + core.lower() + suffix)
            rebuilt.append("-".join(new_parts))
        return " ".join(rebuilt)
    return cleaned


def extract_model_title(
    text: str,
    current: str,
    provider: Any | None,
    model: str,
    *,
    prompt_prefix: str = "",
) -> tuple[str, str]:
    if provider is None:
        return current, "not_configured"
    default_prompt = (
        'Определи заголовок научной статьи в начале текста. Верни только JSON: '
        '{"title":"..."}. Если заголовка нет, верни пустую строку. Не включай авторов, '
        "организации, журнал или аннотацию."
    )
    prompt = (prompt_prefix or default_prompt) + "\n\nНачало статьи:\n" + (text or "")[:6000]
    try:
        raw = provider.complete(
            [{"role": "user", "content": prompt}],
            model=model, json_mode=True,
            options={"temperature": 0.1, "max_tokens": 400, "timeout": 60},
        )
        decoded = json.loads(str(raw or "{}"))
        candidate = decoded.get("title", "") if isinstance(decoded, dict) else ""
        if isinstance(candidate, str):
            candidate = candidate.strip()
        if (candidate and is_plausible_title(candidate)
                and ' '.join(candidate.casefold().split()) in ' '.join((text or "")[:6000].casefold().split())):
            cur_norm = ' '.join((current or "").strip().split())
            cand_norm = ' '.join(candidate.split())
            if (cur_norm and len(cur_norm) > len(cand_norm) + 8
                    and cur_norm.casefold().startswith(cand_norm.casefold())
                    and is_plausible_title(cur_norm)):
                tail = cur_norm[len(cand_norm):].lstrip()
                return (cand_norm + ' ' + tail).strip(), "complete"
            return candidate, "complete"
        return current, "complete"
    except Exception:
        return current, "failed"


def extract_model_authors(text: str, provider: Any, model: str) -> tuple[str, str]:
    head = re.split(r'(?im)^\s*(?:abstract|аннотация|introduction|введение)\b', (text or '')[:6000])[0]
    source = ' '.join(head.casefold().split())
    try:
        raw = provider.complete([{'role':'user','content':
            'Extract ALL article authors literally from this front matter. Preserve full names, '
            'initials, accents, hyphens and surname particles. Do not include journal editors, '
            'affiliations, institute founders or reference authors. Return JSON '
            '{"authors":["..."]}.\n'+head}],model=model,json_mode=True,
            options={'temperature':0,'max_tokens':1800})
        values = json.loads(raw).get('authors', [])
        if not isinstance(values, list): return '', 'failed'
        names = []
        for value in values:
            if not isinstance(value, str): continue
            value = clean_author_name(' '.join(value.split()))
            if (len(value.split()) >= 2 and not _AFFILIATION.search(value)
                    and value.casefold() in source and value not in names):
                names.append(value)
        return '; '.join(names), 'complete' if names else 'not_found'
    except Exception:
        return '', 'failed'


def extract_authors(text: str) -> tuple[str, str]:
    return extract_authors_and_affiliation(text)


def extract_authors_and_affiliation(text: str) -> tuple[str, str]:
    sample = (text or "")[:10000]
    sample = sample.replace("\u2009", " ").replace("\u200a", " ").replace("\u202f", " ").replace("\xa0", " ").replace("\u00ad", "")
    if _PROCEEDINGS_RE.search(sample[:2000]):
        return "", ""

    sample = re.split(
        r'(?im)^\s*(?:список\s+литературы|литература|библиографический\s+список|references|благодарност\w*|acknowledg\w*|финансирован\w*|funding|вклад\s+авторов)\b',
        sample,
    )[0]
    front_only = re.split(r'(?im)^\s*(?:\d+\.?\s+)?(?:аннотация|abstract|ключевые\s+слова|keywords|введение|introduction)\b', sample)[0]
    author_zone = front_only if len(front_only.strip()) >= 40 else sample[:2200]

    sample_no_star = re.sub(r"\*", "", author_zone)
    clean = re.sub(
        r"(?:имени|им\.)\s+"
        r"(?:(?:академика|профессора|маршала|адмирала|генерала|героя|лауреата)\s+)?"
        r"[А-ЯЁA-Z][\w.\s]{0,60}",
        " ", sample_no_star, flags=re.IGNORECASE,
    )
    hits: list[str] = []
    
    pat_full = re.compile(
        r"\b[А-ЯЁ][а-яё]{1,}\s+[А-ЯЁ][а-яё]{1,}\s+[А-ЯЁ][а-яё]+"
        r"(?:ович|евич|овна|евна|ич\b)", re.U
    )
    hits += pat_full.findall(clean)

    pat_init_cyr1 = re.compile(r'\b([А-ЯЁ]\.(?:\s*[А-ЯЁ]\.)?)\s*([А-ЯЁ][а-яё]{2,})', re.U)
    pat_init_cyr2 = re.compile(r'\b([А-ЯЁ][а-яё]{2,})\s*([А-ЯЁ]\.(?:\s*[А-ЯЁ]\.)?)', re.U)
    
    noise = {
        "государственный", "технический", "федеральный", "национальный",
        "исследовательский", "магнитогорский", "московский", "санкт", "петербургский",
        "университет", "институт", "академия", "высшая", "школа", "образования", "развития",
        "центр", "лаборатория", "кафедра", "факультет", "петровский", "великого", "суворова",
        "ломоносова", "менделеева", "носова", "раззакова", "вуз", "вуза", "спбpu", "спбпу", "мгту", "урфy", "урфу",
        "челгу", "мгу", "спбгу", "великий", "наук", "научный", "союз",
        "политехнический", "инженерный", "физический", "аспирант", "профессор", "доцент",
        "ассистент", "преподаватель", "студент", "магистрант", "кандидат", "доктор",
        "феррозондовый", "магнетометр", "магнитометр", "переменного", "постоянного",
        "полуфабрикаты", "материалы", "свойства", "результаты", "таблица", "рисунок", "выводы", "сплавы"
    }

    has_cyr_footnotes = bool(
        re.search(r'(?m)^\s*[абвгд][А-ЯЁ][а-яё]{3,}', clean)
        or re.search(r'[А-ЯЁ][а-яё]{3,}\s*,\s*[бвгд]\b', clean)
        or re.search(r'[А-ЯЁ][а-яё]{3,}[вгд]\b', clean)
    )
    has_en_footnotes = bool(
        re.search(r'(?m)^\s*[a-d][A-Z][a-z]{3,}', clean)
        or re.search(r'[A-Z][a-z]{3,}\s*,\s*[b-d]\b', clean)
        or re.search(r'[A-Z][a-z]{3,}[bc]\*?', clean)
    )

    def _strip_cyr_footnote(surname: str, match_end: int) -> str:
        if len(surname) > 4 and surname[-1] in ('а', 'б', 'в', 'г', 'д') and surname[:-1].endswith(('ин', 'ов', 'ев', 'ий', 'ый', 'ой')):
            tail = clean[match_end:match_end + 8]
            is_gender = surname.endswith(('ова', 'ева', 'ёва', 'ина', 'ына'))
            if not is_gender:
                return surname[:-1]
            line_start = clean.rfind('\n', 0, match_end) + 1
            line_end = clean.find('\n', match_end)
            line = clean[line_start:(line_end if line_end != -1 else len(clean))]
            line_has_fn = bool(
                re.match(r'\s*,\s*[бвгд]\b', tail)
                or re.search(r'(?:,\s*[бвгд]\b|[а-яё]+(?:ов|ев|ёв|ин|ий|ый|ой|ский|цкий)[бвгд]\b)', line)
                or (has_cyr_footnotes and re.search(rf'\b{re.escape(surname[:-1])}\b', clean))
            )
            if line_has_fn:
                return surname[:-1]
        return surname

    for m in pat_init_cyr1.finditer(clean):
        inits = m.group(1).replace(' ', '')
        surname = _strip_cyr_footnote(m.group(2), m.end())
        if surname.lower() not in noise:
            hits.append(f"{surname} {inits}")

    for m in pat_init_cyr2.finditer(clean):
        surname = _strip_cyr_footnote(m.group(1), m.end())
        inits = m.group(2).replace(' ', '')
        if surname.lower() not in noise:
            hits.append(f"{surname} {inits}")

    _two_word_stop = {
        "анод", "катод", "применение", "выпрямительные", "импульсные", "малое",
        "диод", "диоды", "шоттки", "варикап", "варикапы", "управляемая",
        "светодиод", "светодиоды", "излучательная", "фотодиод", "фотодиоды",
        "фотогенерация", "основные", "понятия", "электронная", "техника",
        "лекция", "прямое", "обратное", "включение", "схема", "таблица",
        "рисунок", "график", "выводы", "заключение", "введение", "аннотация",
        "материалы", "свойства", "параметры", "результаты", "обсуждение",
        "насосные", "станции", "оборотного", "водоснабжения", "частотное",
        "регулирование", "энергетическая", "эффективность", "питательные", "насосы",
    }
    if not hits:
        head_only = "\n".join(clean.splitlines()[:14])
        pat_two = re.compile(
            r"(?:^|[,;\n])\s*(?:автор(?:ы)?\s*:\s*)?"
            r"([А-ЯЁ][а-яё]{2,}\s+[А-ЯЁ][а-яё]{2,})"
            r"(?=\s*(?:\d+\s*,?\s*)?(?:[a-zа-я](?:\s*,\s*[a-zа-я])*\s*)?(?:[,;\n]|$))",
            re.U,
        )
        candidates = pat_two.findall(head_only)
        for candidate in candidates:
            c_words = candidate.lower().split()
            if not any(word in noise or word in _two_word_stop for word in c_words):
                hits.append(candidate)

    if not hits:
        pat_en_full = re.compile(r'\b([A-Z][a-z]{2,})[ \t]+([A-Z]\.?[ \t]+)?([A-Z][a-z]{2,})\b')
        stop_en = {
            "fluxgate", "magnetometer", "power", "industry", "siberian", "federal",
            "university", "journal", "engineering", "driver", "choke", "state",
            "technical", "national", "academy", "sciences", "institute", "mechanical",
            "automation", "geomechanics", "kyrgyz", "republic", "russia", "russian",
            "federation", "magnitogorsk", "nosov", "razzakov", "based",
        }
        for m in pat_en_full.finditer(clean):
            first, mid, last = m.group(1), (m.group(2) or '').strip(), m.group(3)
            if any(w in first.lower() or w in last.lower() for w in stop_en):
                continue
            if (len(last) > 4 and last[-1] in ('a', 'b', 'c', 'd')
                    and (last[:-1].endswith(('in', 'ov', 'ev', 'yi', 'iy', 'oy')) or has_en_footnotes)):
                last = last[:-1]
            if mid:
                hits.append(f"{last} {first[0]}.{mid[0]}.")
            else:
                hits.append(f"{last} {first[0]}.")

    seen: set[str] = set()
    result: list[str] = []
    for hit in hits:
        hit = clean_author_name(hit.strip())
        if hit and hit not in seen:
            seen.add(hit)
            result.append(hit)
    authors = "; ".join(result)
    affiliation = ""
    org_kw = re.compile(
        r"университет|институт|академия|university|institute|academy|лаборатори|laboratory|кафедр|department|мгту|фгбоу|фгаоу|фгбун",
        re.IGNORECASE,
    )
    orgs = []
    lines = [l.strip() for l in sample.splitlines() if l.strip()]
    _author_line_guard_re = re.compile(
        r'(?:\b[A-Z][a-z]{2,}\s+[A-Z]\.\s*[A-Z][a-z]+|'
        r'\b[А-ЯЁ][а-яё-]+\s+[А-ЯЁ]\.\s*[А-ЯЁ]\.?|'
        r'\b[А-ЯЁ]\.\s*[А-ЯЁ]\.?\s+[А-ЯЁ][а-яё-]+|'
        r'\b(?:a|b|c|d),\s*(?:a|b|c|d)\s+and\b)'
    )
    for i, line in enumerate(lines[:40]):
        if any(author.lower() in line.lower() for author in result):
            continue
        if re.search(r"(?:©|наука и образование|\bdoi\s*:|https?://|выпуск\s*№|том\s+\d+)", line, re.I):
            continue
        if line.rstrip().endswith("-") and not line.lower().startswith(("санкт-", "северо-", "южно-")):
            continue
        if org_kw.search(line) and len(line) > 8 and not line.lower().startswith(('journal', 'вестник', 'известия', 'citation', 'of ')):
            clean_line = re.sub(r'^(?:[a-zа-яё](?:,\s*[a-zа-яё])*)+(?=[A-ZА-ЯЁ])', '', line).strip()
            clean_line = re.sub(
                r'^.*?\b[A-Z]\.\s+[A-Z][a-z]+[a-d]?\s*(?:[a-z](?:,[a-z])*)?(?=(?:Institute|University|Academy|Laboratory|Department|National|Kyrgyz|Nosov)\b)',
                '', clean_line,
            ).strip()
            clean_line = re.sub(r'^(?:[a-zа-яё](?:,\s*[a-zа-яё])*)+(?=[A-ZА-ЯЁ])', '', clean_line).strip()
            clean_line = re.sub(
                r'^(?:\d+(?:\s*,\s*[a-zа-яё\d]+)*|[a-zа-яё](?:\s*,\s*[a-zа-яё\d]+)*)(?:[\s.,)\-–—]+|(?=[A-ZА-ЯЁ]))',
                '', clean_line,
            ).strip()
            clean_line = re.sub(r'[*†‡§]', '', clean_line).strip()
            if not clean_line or clean_line[0].islower() or clean_line.rstrip().endswith("-"):
                continue
            if clean_line.lower().startswith(('of the', 'of ')):
                continue
            if i > 0 and not re.match(r'^(?:\d+|[a-zа-яё])[\s.)]+', line) and (
                clean_line.lower().startswith(('университет', 'институт', 'академия', 'university', 'institute', 'мгту'))
                or clean_line.count('»') > clean_line.count('«')
            ):
                back_parts = []
                j = i - 1
                while j >= 0 and len(back_parts) < 2:
                    prev_l = re.sub(r'[*†‡§]', '', lines[j]).strip()
                    if (
                        not prev_l
                        or prev_l.endswith(('.', '!', '?'))
                        or len(prev_l) >= 120
                        or _author_line_guard_re.search(prev_l)
                        or (org_kw.search(prev_l) and prev_l.count('«') == prev_l.count('»'))
                        or re.search(r'(?:д-р|канд\.|проф\.|доц\.|\bудк\b|\budc\b|e-?mail)', prev_l, re.I)
                    ):
                        break
                    back_parts.insert(0, prev_l)
                    if prev_l.startswith(('ФГБОУ', 'ФГАОУ', 'ФГАУ', 'ФГБУН', 'ГБОУ')) or '«' in prev_l:
                        break
                    j -= 1
                if back_parts:
                    clean_line = ' '.join(back_parts) + ' ' + clean_line
            if i + 1 < len(lines):
                next_l = lines[i + 1]
                if (
                    clean_line.count('«') > clean_line.count('»')
                    or any(
                        next_l.lower().startswith(p)
                        for p in (
                            'of the', 'им.', 'имени', 'национальн', 'университет', 'институт',
                            'академия', 'named after', 'state', 'г.', 'кв.', 'д.',
                        )
                    )
                ):
                    clean_line += ' ' + next_l
            clean_line = clean_line.strip(" ,.;:")
            if clean_line and len(clean_line) > 10 and not any(clean_line in existing for existing in orgs):
                orgs = [existing for existing in orgs if existing not in clean_line]
                orgs.append(clean_line)

    mgtu_org = next((o for o in orgs if re.search(r'носов|мгту|nosov|magnitogorsk', o, re.I)), None)
    if mgtu_org:
        orgs.remove(mgtu_org)
        orgs.insert(0, mgtu_org)

    affiliation = '; '.join(orgs[:3]) if orgs else ""
    return authors, affiliation


def extract_author_keywords(text: str) -> list[str]:
    match = _AUTHOR_KEYWORDS.search((text or "")[:4000])
    if not match:
        return []
    block = match.group(1).strip().rstrip(".;")
    separator = ";" if ";" in block else "," if "," in block else None
    if not separator:
        return []
    parts = [part.strip(" .;,") for part in block.split(separator)]
    valid = [part for part in parts if 2 < len(part) <= 80]
    return valid[:20]


def keyword_body_chunks(text: str, page_count: int | None = None) -> list[str]:
    source = text or ""
    chunks = [source[index:index + 3000] for index in range(0, len(source), 3000)]
    body = chunks[1:] if len(chunks) > 1 else chunks
    if page_count is None:
        page_count = max(1, math.ceil(len(source) / 2000))
    if page_count > 20 and len(body) > 25:
        body = body[:25] + body[-5:]
    return body


def _english_keyword_hint(text: str) -> str:
    sample = (text or "")[:4000]
    latin = sum(1 for char in sample if "a" <= char.lower() <= "z")
    cyrillic = sum(1 for char in sample if "а" <= char.lower() <= "я" or char.lower() == "ё")
    if latin + cyrillic >= 50 and latin > cyrillic:
        return (
            "\nВАЖНО: статья написана на английском языке. Переводи ключевые слова "
            "на русский язык; не оставляй английские термины.\n"
        )
    return ""


def extract_keywords_from_chunk(
    chunk: str,
    provider: Any | None,
    model: str,
    *,
    prompt_prefix: str = "",
    additional_instruction: str = "",
    language_hint: str = "",
) -> tuple[list[str], str]:
    if provider is None:
        return [], "not_configured"
    default_prefix = (
        "Извлеки не более 10 ключевых слов только о собственном исследовании авторов; "
        "не включай термины, упомянутые лишь в обзоре чужих работ. Не выдумывай. "
        'Верни только JSON: {"keywords":["..."]}.'
    )
    prompt = (prompt_prefix or default_prefix) + "\n" + additional_instruction + language_hint
    prompt += "\nТекст фрагмента:\n" + (chunk or "")[:3500]
    try:
        response = provider.complete(
            [{"role": "user", "content": prompt}],
            model=model, json_mode=True,
            options={"temperature": 0.1, "max_tokens": 800, "timeout": 90},
        )
        decoded = json.loads(str(response or "{}"))
        values = decoded.get("keywords", []) if isinstance(decoded, dict) else []
        if not isinstance(values, list):
            raise ValueError("keywords_not_a_list")
        keywords = [value.strip() for value in values
                    if isinstance(value, str) and 3 < len(value.strip()) <= 100]
        return keywords, "complete"
    except Exception:
        raw = str(locals().get("response", ""))
        recovered = re.findall(r'"([^"\n]{3,80})"', raw)
        return recovered, "recovered" if recovered else "failed"


def extract_model_keywords(
    text: str,
    provider: Any | None,
    model: str,
    *,
    page_count: int | None = None,
    custom_prompt: str = "",
    additional_instruction: str = "",
    progress_cb: Any | None = None,
) -> tuple[list[str], str]:
    if provider is None:
        return [], "not_configured"
    language_hint = _english_keyword_hint(text)
    prompt_prefix = str(custom_prompt or "").strip()
    extra_instruction = str(additional_instruction or "")
    found: list[str] = []
    failed = False
    recovered = False
    chunks = list(keyword_body_chunks(text, page_count))
    total = len(chunks)
    for idx, chunk in enumerate(chunks, 1):
        if progress_cb is not None:
            progress_cb(idx, total)
        values, status = extract_keywords_from_chunk(
            chunk,
            provider,
            model,
            prompt_prefix=prompt_prefix,
            additional_instruction=extra_instruction,
            language_hint=language_hint,
        )
        found.extend(values)
        failed = failed or status == "failed"
        recovered = recovered or status == "recovered"
    unique = list(dict.fromkeys(value.casefold() for value in found))
    display = {}
    for value in found:
        display.setdefault(value.casefold(), value)
    status = (
        "partial_failure" if failed and found else "failed" if failed else
        "recovered" if recovered else "complete"
    )
    return [display[key] for key in unique], status


_BIBLIO_HEADING_RE = re.compile(
    r"(?im)^\s*(?:\d+\s*\.\s*)?(?:список\s+(?:использованн\w+\s+)?литературы|"
    r"библиографическ\w+\s+список|использованн\w+\s+источники|"
    r"references|bibliography|литература)\s*:?\s*$"
)
_CITATION_SENTENCE_RE = re.compile(
    r"(?:\[\d+(?:\s*[-–,]\s*\d+)*\]|/\s*[А-ЯЁA-Z]\.\s*[А-ЯЁA-Z]\.|"
    r"отображен[оаы]?\s+в\s*\[\d+|описан[оаы]?\s+в\s*\[\d+|рассмотрен[оаы]?\s+в\s*\[\d+)",
    re.IGNORECASE,
)


def strip_front_matter_and_bibliography(text: str, *, title: str = "") -> str:
    raw = str(text or "")
    if not raw.strip():
        return ""

    min_biblio_pos = min(len(raw) // 4, 400) if len(raw) > 250 else 0
    for m_bib in _BIBLIO_HEADING_RE.finditer(raw):
        if m_bib.start() >= min_biblio_pos:
            raw = raw[:m_bib.start()]
            break

    lines = raw.splitlines()
    title_norm = re.sub(r"\s+", " ", (title or "").strip()).casefold()
    start_idx = 0
    max_header_lines = min(len(lines), 18)
    while start_idx < max_header_lines:
        ln = lines[start_idx].strip()
        if not ln:
            start_idx += 1
            continue
        ln_cf = re.sub(r"\s+", " ", ln).casefold()
        if title_norm and (ln_cf == title_norm or (len(ln_cf) >= 20 and (ln_cf in title_norm or title_norm.startswith(ln_cf)))):
            start_idx += 1
            continue
        if _TITLE_SKIP.match(ln) or _AFFILIATION.search(ln) or _AUTHOR_KEYWORDS.match(ln):
            start_idx += 1
            continue
        if re.search(r"(?:\be-?mail\s*:|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", ln, re.I):
            start_idx += 1
            continue
        if _NAME.search(ln) and len(ln) < 160 and not re.search(r"\b(?:в\s+работе|исследу|применя|показан|модел)\w*\b", ln, re.I):
            start_idx += 1
            continue
        letters = [ch for ch in ln if ch.isalpha()]
        if letters and sum(1 for ch in letters if ch.isupper()) / len(letters) >= 0.75 and len(ln) >= 15 and start_idx < 8:
            start_idx += 1
            continue
        break

    body = "\n".join(lines[start_idx:]).strip()
    return body or raw.strip()


def _stem_phrase_pattern(term: str) -> re.Pattern | None:
    tokens = [t for t in re.split(r"[\s\-–—]+", str(term or "").strip()) if len(t) >= 2]
    if not tokens:
        return None
    parts: list[str] = []
    for tok in tokens[:5]:
        clean_tok = re.sub(r"[^\wА-ЯЁа-яё]", "", tok)
        if not clean_tok:
            continue
        if re.fullmatch(r"[а-яё]{6,}", clean_tok, re.I):
            parts.append(re.escape(clean_tok[:-2]) + r"[а-яё]{0,6}")
        elif re.fullmatch(r"[а-яё]{4,5}", clean_tok, re.I):
            parts.append(re.escape(clean_tok[:-1]) + r"[а-яё]{0,5}")
        else:
            parts.append(re.escape(clean_tok))
    if not parts:
        return None
    return re.compile(r"(?<!\w)" + r"[\s\-–—]+".join(parts) + r"(?!\w)", re.IGNORECASE)


def find_clean_occurrence_context(
    text: str,
    term: str,
    *,
    title: str = "",
    window: tuple[int, int] = (220, 320),
) -> str:
    body = strip_front_matter_and_bibliography(text, title=title)
    if not body:
        return ""
    before, after = window
    matches: list[re.Match] = []
    exact_re = re.compile(r"(?<!\w)" + re.escape(str(term or "").strip()) + r"(?!\w)", re.IGNORECASE) if str(term or "").strip() else None
    if exact_re:
        matches = list(exact_re.finditer(body))
    if not matches:
        base_term = re.sub(r"\([^)]*\)", " ", str(term or "")).strip()
        base_term = re.sub(r"\s+", " ", base_term)
        if base_term and base_term != str(term or "").strip():
            stem_re = _stem_phrase_pattern(base_term)
            if stem_re:
                matches = list(stem_re.finditer(body))
        if not matches:
            stem_re = _stem_phrase_pattern(term)
            if stem_re:
                matches = list(stem_re.finditer(body))
        if not matches:
            aliases = [a.strip() for a in re.findall(r"\(([^)]+)\)", str(term or "")) if len(a.strip()) >= 2]
            if any(a.upper() == "ПЛК" for a in aliases):
                aliases.append("PLC")
            elif any(a.upper() == "PLC" for a in aliases):
                aliases.append("ПЛК")
            for alias in aliases:
                alias_re = re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", re.IGNORECASE)
                matches = list(alias_re.finditer(body))
                if matches:
                    break

    chosen: re.Match | None = None
    if matches:
        def _score_match(m: re.Match) -> tuple[int, int]:
            s_ls = body.rfind("\n", 0, m.start()) + 1
            s_le = body.find("\n", m.end())
            line = body[s_ls:(s_le if s_le != -1 else len(body))]
            is_cit = 1 if _CITATION_SENTENCE_RE.search(line) else 0
            has_num = 1 if re.search(r"\d+(?:[.,]\d+)?\s*[а-яёa-z%]+", line, re.I) else 0
            return (is_cit, -has_num, m.start())

        chosen = min(matches, key=_score_match)

    if chosen is None:
        snippet = re.sub(r"\s+", " ", body[:before + after]).strip()
        return snippet

    raw_start = max(0, chosen.start() - before)
    raw_end = min(len(body), chosen.end() + after)
    if chosen.start() > raw_start:
        prefix = body[raw_start:chosen.start()]
        m_nl = prefix.rfind("\n")
        m_sent = None
        for ms in re.finditer(r"(?<=[.!?])\s+(?=[А-ЯЁA-Z«\"\d])", prefix):
            m_sent = ms
        snap = max(
            (m_nl + 1) if m_nl != -1 else -1,
            m_sent.end() if m_sent else -1,
        )
        if snap > 0:
            raw_start += snap
    return re.sub(r"\s+", " ", body[raw_start:raw_end]).strip()

