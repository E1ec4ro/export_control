from __future__ import annotations

import io
import json
import re
from typing import Any


EXPORT_CONTROL_LISTS = {
    "ХО,01": [r"хим\w*\s+оружи", r"отравляющ\w*\s+вещест", r"зарин", r"\bVX\b", r"люизит", r"нервно.паралитич"],
    "БО,02": [r"биологич\w*\s+оружи", r"патоген\w*\s+микроорганизм", r"\bтоксин\b", r"биологич\w*\s+агент"],
    "ЯО,03": [r"ядерн\w*\s+(?:оружи|взрывч|боеприпас|материал|топлив)", r"критич\w*\s+масс", r"обогащ\w+\s+уран", r"\bплутони[йя]\b", r"делени\w*\s+яд"],
    "РО,04": [r"ракетн\w*\s+оружи", r"баллистич\w*\s+ракет", r"крылат\w*\s+ракет", r"межконтинент\w*\s+ракет"],
    "ДН,05": [r"двойн\w*\s+назначени", r"военн\w*\s+применени", r"вооружени\w", r"военн\w*\s+техник"],
    "ИС,06": [r"ядерн\w*\s+материал", r"ядерн\w*\s+топлив", r"специальн\w*\s+неядерн"],
}

_DRONE_PATTERNS = (
    r"\bдрон\w*\b", r"\bбпла\b", r"\bбеспилотник\w*\b",
    r"\bбеспилотн\w+\s+летательн\w+\s+аппарат\w*\b",
    r"\buav\b", r"\bquadcopter\w*\b", r"\bквадрокоптер\w*\b",
)
_LOCATION_PATTERNS = (
    r"\bг\.[ \t]*[А-ЯЁ][а-яё-]+(?:[ \t]+(?!(?:Аннотация|Ключевые|Введение|Заключение|Литература|Список|Таблица|Рисунок|Abstract|Keywords|Introduction)\b)[А-ЯЁ][а-яё-]+)?",
    r"\bгород[ \t]+[А-ЯЁ][а-яё-]+(?:[ \t]+(?!(?:Аннотация|Ключевые|Введение|Заключение|Литература|Список|Таблица|Рисунок|Abstract|Keywords|Introduction)\b)[А-ЯЁ][а-яё-]+)?",
    r"\bул\.[ \t]*[А-ЯЁ][а-яё-]+(?:[ \t]*,?[ \t]*(?:д\.?[ \t]*)?\d+[а-яА-Я]?)?",
    r"\b(?:проспект|пр-т|переулок|пер\.)[ \t]+[А-ЯЁ][а-яё-]+(?:[ \t]*,?[ \t]*(?:д\.?[ \t]*)?\d+[а-яА-Я]?)?",
    r"\b(?:ООО|АО|ПАО)[ \t]+«[^»\n]+»",
    r"\bНИИ[ \t]+[А-ЯЁа-яё \t]{5,50}",
    r"\bМГТУ[ \t]+им\.[ \t]*[А-ЯЁ]\.[ \t]*[А-ЯЁ]\.[ \t]*[А-ЯЁ][а-яё]+",
)
_FOREIGN_AGENT_MARKER = re.compile(
    r"(?:признан[а-я]*\s+(?:иностранн[а-я]*\s+)?агент"
    r"|иностранн[а-я]*\s+агент"
    r"|внес[её]н[а-я]*\s+в\s+реестр\s+иностранн[а-я]*\s+агент"
    r"|foreign\s+agent)", re.IGNORECASE,
)


def detect_export_categories(text: str) -> list[str]:
    lowered = (text or "").lower()
    return [code for code, patterns in EXPORT_CONTROL_LISTS.items()
            if any(re.search(pattern, lowered) for pattern in patterns)]


def detect_item_export_category(term: str, context: str) -> str | None:
    combined = f"{term} {context}".lower()
    for code, patterns in EXPORT_CONTROL_LISTS.items():
        if any(re.search(pattern, combined) for pattern in patterns):
            return code
    return None


def detect_verified_topics(text: str) -> list[dict[str, Any]]:
    source = text or ""
    mentions = [match.group(0) for pattern in _DRONE_PATTERNS
                for match in re.finditer(pattern, source, re.IGNORECASE)]
    if not mentions:
        return []
    return [{"topic": "Дроны / БПЛА", "mentions": list(dict.fromkeys(mentions))[:5],
             "count": len(mentions)}]


def check_undesirable_organizations(text: str, policy_store) -> list[dict[str, str]]:
    common = (
        "National Endowment for Democracy",
        "Национальный фонд в поддержку демократии",
        "Open Society Foundations",
        "Atlantic Council",
        "Free Russia Foundation",
    )
    try:
        workbook_bytes = policy_store.read_bytes("Нежелательные организации.xlsx")
    except (AttributeError, FileNotFoundError, OSError, ValueError):
        workbook_bytes = b""
    if not workbook_bytes:
        return [{"name": name, "risk": "Высокий"} for name in common
                if re.search(re.escape(name), text or "", re.IGNORECASE)]

    found = []
    registry_loaded = False
    try:
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(workbook_bytes), data_only=True, read_only=True)
        sheet = workbook.active
        source = (text or "").lower()
        geographic_labels = {
            "австрия", "австралия", "белоруссия", "великобритания", "германия",
            "канада", "латвия", "литва", "польша", "сша", "украина", "франция",
            "чехия", "эстония",
        }
        for row in sheet.iter_rows(min_row=4, values_only=True):
            if not row or len(row) <= 4 or not row[4]:
                continue
            original = str(row[4]).strip()
            clean = re.sub(r"[«»\"'“]", "", original).strip()
            if len(clean) <= 5:
                continue
            registry_loaded = True
            names = [clean]
            for part in re.findall(r"\(([^)]+)\)", original):
                part = part.strip()
                if len(part) > 5 and part.lower() not in geographic_labels:
                    names.append(part)
                    if part.lower().startswith("the "):
                        names.append(part[4:].strip())
            matched = False
            for name in names:
                lowered = name.lower().strip()
                if len(lowered) >= 20:
                    matched = lowered in source or (lowered.endswith("foundation") and lowered + "s" in source)
                elif len(lowered) >= 10:
                    matched = bool(re.search(r"(?<![\w-])" + re.escape(lowered) + r"(?![\w-])", source))
                if matched:
                    break
            if matched:
                found.append({"name": original, "risk": "Высокий"})
        workbook.close()
    except Exception:
        registry_loaded = False
    if not registry_loaded:
        found.extend({"name": name, "risk": "Высокий"} for name in common
                     if re.search(re.escape(name), text or "", re.IGNORECASE))
    return found


def check_foreign_agents(text: str, policy_store) -> list[dict[str, str]]:
    found, seen = [], set()
    try:
        entries = policy_store.read_json("foreign_agents.json").get("agents", [])
    except (AttributeError, OSError, ValueError, json.JSONDecodeError):
        entries = []
    lowered = (text or "").lower()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        names = [entry.get("name", "")] + list(entry.get("aliases", []) or [])
        if any(isinstance(name, str) and name and name.lower() in lowered for name in names):
            name = entry.get("name") or next((value for value in names if isinstance(value, str) and value), "")
            if name and name.lower() not in seen:
                seen.add(name.lower())
                found.append({"name": name, "risk": "ИНОАГЕНТ", "source": "локальный реестр"})
    for match in re.finditer(r"[^.\n]{0,100}" + _FOREIGN_AGENT_MARKER.pattern + r"[^.\n]{0,100}", text or "", re.I):
        marker = match.group(0).strip()
        if re.search(r'\b(?:no|not|never|without)\b|не\s+(?:является|признан|внес[её]н|следует)', marker, re.I):
            continue
        if marker.lower() not in seen:
            seen.add(marker.lower())
            found.append({"name": marker, "risk": "ИНОАГЕНТ", "source": "явное указание в тексте"})
    return found


def detect_locations(
    text: str,
    *,
    local_provider: Any | None = None,
    model: str = "",
) -> tuple[list[dict[str, str]], str]:
    raw_source = text or ""
    source = re.split(
        r"(?im)^\s*(?:список\s+(?:использованн\w+\s+)?литературы|библиографический\s+список|литература|references|bibliography)\b",
        raw_source,
    )[0]
    source = re.sub(r"https?://\S+|www\.\S+|\borcid\.org/\S+|\bdoi\s*:\s*\S+", " ", source, flags=re.IGNORECASE)
    source = re.sub(r"([А-ЯЁа-яё])-\s*\n\s*([А-ЯЁа-яё])", r"\1-\2", source)
    values = [match.group(0) for pattern in _LOCATION_PATTERNS
              for match in re.finditer(pattern, source)]
    status = "not_configured" if local_provider is None else "complete"
    if local_provider is not None:
      llm_source = source[:15000]
      for offset in range(0, len(llm_source), 3800):
        prompt = (
            "Извлеки из текста только дословно присутствующие названия городов, "
            "организаций и адреса. Не включай ссылки, URL, ORCID, названия журналов и издательств. "
            'Верни JSON вида {"locations":["..."]}.\nТекст:\n' + llm_source[offset:offset + 4000]
        )
        try:
            response = local_provider.complete(
                [{"role": "user", "content": prompt}],
                model=model, json_mode=True,
                options={"temperature": 0, "max_tokens": 800},
            )
            parsed = json.loads(str(response or "{}"))
            suggestions = parsed.get("locations", []) if isinstance(parsed, dict) else []
            if isinstance(suggestions, list):
                lowered = llm_source.casefold()
                values.extend(value for value in suggestions
                              if isinstance(value, str) and value.strip()
                              and value.strip().casefold() in lowered)
        except Exception:
            status = "failed"
    unique_by_key: dict[str, str] = {}
    _NON_LOCATION_RE = re.compile(
        r"(?:\b(?:matlab|simulink|python|ansys|solidworks|comsol|mathcad|labview|"
        r"юнга|первом\s+экране|втором\s+экране|детектирующ\w*\s+экран\w*|"
        r"materials?\s+and\s+design|acta\s+materialia|scripta\s+materialia|"
        r"гироскопия\s+и\s+навигация|обработка\s+металлов|"
        r"лвс(?:\s+асу\s*тп)?|дмз|dmz|демилитаризованн\w*\s+зон\w*|корпоративн\w*\s+(?:лвс|сет[ией]))\b|"
        r"https?://|orcid\.org|doi:|www\.)",
        re.I,
    )
    _MGTU_NOSOV_RE = re.compile(
        r"(?:мгту(?:\s+им\.?\s*г\.?\s*и\.?\s*носова)?|"
        r"магнитогорск\w*\s+государственн\w*\s+техническ\w*\s+университет\w*(?:\s+им\.?\s*г\.?\s*и\.?\s*носова)?|"
        r"nosov\s+magnitogorsk\s+state\s+technical\s+university)",
        re.I,
    )
    for value in values:
        normalized = re.sub(r"\s+", " ", str(value)).strip()
        if normalized.endswith("-"):
            continue
        normalized = re.sub(r"([А-ЯЁ]\.)([А-ЯЁ][а-яё])", r"\1 \2", normalized)
        normalized = re.sub(r"\bг\.\s+", "г. ", normalized)
        if len(normalized) > 3:
            if re.match(r'^[А-ЯЁA-Z]{1,4}\d+$', normalized):
                continue
            if normalized.upper() in ('ДПТ', 'ДПР', 'LED', 'AC', 'DC', 'UHF', 'VHF', 'ПЛК', 'АРМ', 'СКАДА', 'SCADA'):
                continue
            if _NON_LOCATION_RE.search(normalized):
                continue
            stripped_quotes = re.sub(r'[«»"\']', '', normalized).strip()
            canon_key = stripped_quotes.casefold()
            if _MGTU_NOSOV_RE.search(stripped_quotes):
                canon_key = "__org_mgtu_nosova__"
            else:
                canon_key = re.sub(r"^(?:фгбоу|гбоу|фгаоу|ано|фгбун)\s+во\s+", "", canon_key).strip()
            existing = unique_by_key.get(canon_key)
            if existing is None:
                unique_by_key[canon_key] = normalized
            else:
                has_ru_new = bool(re.search(r"[а-яёА-ЯЁ]", normalized))
                has_ru_old = bool(re.search(r"[а-яёА-ЯЁ]", existing))
                if (has_ru_new and not has_ru_old) or (has_ru_new == has_ru_old and len(normalized) > len(existing)):
                    unique_by_key[canon_key] = normalized
    final_names = list(unique_by_key.values())
    filtered_locations = [
        {"name": n}
        for n in final_names
        if not any(other != n and other.casefold().startswith(n.casefold() + "-") for other in final_names)
    ]
    return filtered_locations, status
