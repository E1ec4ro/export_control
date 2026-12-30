from __future__ import annotations

import json
import re
from typing import Any

from .tnved_catalog import (
    CORE_INDUSTRIAL_CHAPTERS,
    expand_query_text,
    get_tnved_node,
    infer_article_chapters_deterministic,
    is_offdomain_tnved_node,
    list_tnved_chapters,
    search_tnved,
)

_STEEL_GRADE_RE = re.compile(
    r"\b(?:DX5\dD|DC0[1-6]|SGCC|S\d{3}GD|IF[-\s]?стал[а-я]*|"
    r"08(?:Ю|ПС|КП)|ВОСВ|ОСВ|Ст\s*\d+[а-я]*|"
    r"09Г2С|17Г1С(?:-У)?|10ХСНД|65Г|40Х\w*|30ХГСА|12Х18Н\d+Т|"
    r"\d{2}[ГХНМСТЮРБФДЦ]{1,4}\d{0,2}|Fe-Si-B|5БДСР|Finemet)\b",
    re.UNICODE,
)

_EQUIPMENT_NOUN_RE = re.compile(
    r"\b(?:[а-яё-]{3,}\s+)?(?:"
    r"насос[а-я]*|насосн\w+\s+агрегат[а-я]*|компрессор[а-я]*|турбин[а-я]*|"
    r"электродвигател[а-я]*|двигател[а-я]*|генератор[а-я]*|трансформатор[а-я]*|"
    r"преобразовател[а-я]*(?:\s+частоты)?|инвертор[а-я]*|выпрямител[а-я]*|"
    r"(?:частотн\w+\s+)?конвертор[а-я]*(?:\s+частоты)?|"
    r"резервуар[а-я]*|зумпф[а-я]*|цистерн[а-я]*|"
    r"реактор[а-я]*|теплообменник[а-я]*|котел|котл[а-я]+|редуктор[а-я]*|"
    r"ковш[а-я]*|кристаллизатор[а-я]*|разливочн\w+\s+стакан[а-я]*|"
    r"клапан[а-я]*|задвижк[а-я]*|арматур[а-я]*|труб[аыу]|трубопровод[а-я]*|"
    r"подшипник[а-я]*|датчик[а-я]*|магнетометр[а-я]*|магнитометр[а-я]*|феррозонд[а-я]*|"
    r"fluxgate(?:\s+(?:magnetometer|sensor))?|magnetometer[s]?|"
    r"спектрометр[а-я]*|микроскоп[а-я]*|осциллограф[а-я]*|лазер[а-я]*|"
    r"диод[а-я]*(?:\s+Шоттки)?|светодиод[а-я]*|фотодиод[а-я]*|транзистор[а-я]*|"
    r"микросхем[а-я]*|контроллер[а-я]*|прокат[а-я]*|стал[ьию]|чугун[а-я]*|"
    r"сплав[а-я]*|порошо?к[а-я]*|полимер[а-я]*|керамик[а-я]*|катализатор[а-я]*|"
    r"станок|станк[а-я]+|манипулятор[а-я]*|аккумулятор[а-я]*|конденсатор[а-я]*"
    r")\b",
    re.IGNORECASE | re.UNICODE,
)

_NON_COMMODITY_OBJECT_WORDS = frozenset({
    "метод", "анализ", "модель", "моделирование", "исследование", "оптимизация",
    "эффективность", "энергоэффективность", "режим", "регулирование", "управление",
    "работа", "система", "процесс", "технология", "характеристика", "параметр",
    "уровень", "давление", "расход", "собственные нужды", "статья", "лекция",
    "схема", "алгоритм", "расчет", "оценка", "прогнозирование",
    "ток", "напряжение", "сопротивление", "емкость", "ёмкость", "мощность",
    "частота", "скорость", "температура", "время", "заряд", "переход",
    "ток диода", "прямой ток", "обратный ток",
    "устойчивость", "стабильность", "надежность", "надёжность", "точность",
    "прочность", "жесткость", "вязкость", "производительность", "способность",
    "качество", "безопасность", "быстродействие", "вода", "техническая вода",
    "оборотная вода", "питательная вода",
})

_MODIFIER_STRIP_RE = re.compile(
    r"^(?:ток|токи|тока|напряжение|напряжения|мощность|частота|скорость|время|"
    r"температура|режим|работа|выбор|применение|тип|типа|класс|характеристики)\s+",
    re.IGNORECASE,
)


def _strip_json_fences(raw: str) -> str:
    txt = (raw or "").strip()
    txt = re.sub(r"<think>.*?</think>\s*", "", txt, flags=re.IGNORECASE | re.DOTALL)
    txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s*```$", "", txt)
    return txt.strip()


def _parse_json_dict(raw: str) -> dict[str, Any] | None:
    txt = _strip_json_fences(raw)
    s, e = txt.find("{"), txt.rfind("}")
    if s != -1 and e > s:
        try:
            obj = json.loads(txt[s:e + 1])
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass
    return None


_THEORETICAL_OR_SOFTWARE_RE = re.compile(
    r"\b(?:"
    r"matlab|simulink|ansys|solidworks|comsol|mathcad|labview|python|"
    r"программн\w*\s+(?:обеспечени\w*|комплекс\w*|продукт\w*|средств\w*|модул\w*)|"
    r"пакет\w*\s+прикладных\s+программ|"
    r"математическ\w*\s+модел\w*|имитационн\w*\s+модел\w*|численн\w*\s+модел\w*|"
    r"детектирующ\w*\s+экран\w*|экран\w*\s+с\s+апертур\w*|приемн\w*\s+камер\w*|"
    r"(?:перв|втор)\w*\s+экран\w*|волновод\w*\s+апертур\w*|"
    r"корпускулярн\w*|интерференционн\w*\s+картин\w*|дифракционн\w*\s+картин\w*"
    r")\b",
    re.I,
)


_SYSTEM_ABSTRACTION_RE = re.compile(
    r"\b(?:"
    r"систем\w*\s+(?:электроснабжен\w*|водоснабжен\w*|энергоснабжен\w*|теплоснабжен\w*|охлажден\w*|отоплен\w*|управлен\w*)|"
    r"заводск\w*\s+систем\w*\s+электроснабжен\w*|"
    r"(?:электросетев|энергетическ|технолог\w*)\w*\s+комплекс\w*|"
    r"(?:комплекс\w*\s+)?оборотн\w*\s+водоснабжен\w*|"
    r"(?:электрическ|распределительн|питающ)\w*\s+сет[иейью]\w*|"
    r"(?:устойчивост\w*|стабильност\w*|надежност\w*|надёжност\w*|прочност\w*|эффективност\w*|точност\w*)\s+\w+|"
    r"^частотн\w*\s+регулирован\w*$|"
    r"(?:техническ|оборотн|питательн|холодн|горяч)\w*\s+вод[аеыу]\b"
    r")\b",
    re.I,
)


_PROCESS_PHRASE_RE = re.compile(
    r"^(?:процесс\w*\s+|технолог\w*\s+)?"
    r"(?:(?:непрерывн\w+\s+)?(?:разливк[аиеу]\w*|выплавк[аиеу]\w*|прокатк[аиеу]\w*|ковк[аиеу]\w*|"
    r"штамповк[аиеу]\w*|термообработк[аиеу]\w*|течени[ея]\w*|подач[аиеу]\s+аргон\w*|насыщени[ея]\w*)|"
    r"поток\w*\s+(?:жидк\w+\s+)?(?:стал[ьиею]|металл\w*)|"
    r"стру[яиюей]\s+(?:жидк\w+\s+)?(?:стал[ьиею]|металл\w*)|"
    r"жидк\w+\s+(?:стал[ьиею]|металл\w*)|"
    r"движени[ея]\s+(?:поток\w*\s+)?(?:жидк\w+\s+)?(?:стал[ьиею]|металл\w*))"
    r"(?:\s+(?:жидк\w+\s+)?(?:стал[ьиею]|металл\w*|заготовк\w*|аргон\w*|азот\w*))?$",
    re.I,
)


def _is_meaningful_commodity_phrase(phrase: str) -> bool:
    clean = re.sub(r"\s+", " ", str(phrase or "")).strip(" .,;:-")
    if len(clean) < 3 or len(clean) > 100:
        return False
    low = clean.casefold()
    if low in _NON_COMMODITY_OBJECT_WORDS:
        return False
    if _THEORETICAL_OR_SOFTWARE_RE.search(low) or _SYSTEM_ABSTRACTION_RE.search(low) or _PROCESS_PHRASE_RE.match(low):
        return False
    words = low.split()
    if all(w in _NON_COMMODITY_OBJECT_WORDS for w in words):
        return False
    return True


def _is_offdomain_match(node: dict[str, Any], entity_text: str, full_text: str) -> bool:
    return is_offdomain_tnved_node(node, entity_text, full_text)


_UNIT_FAMILIES = {
    "мвт": r"\b\d+(?:[.,]\d+)?\s*(?:мвт|квт|ква|мва|вт)\b",
    "квт": r"\b\d+(?:[.,]\d+)?\s*(?:мвт|квт|ква|мва|вт)\b",
    "ква": r"\b\d+(?:[.,]\d+)?\s*(?:мвт|квт|ква|мва|вт)\b",
    "мва": r"\b\d+(?:[.,]\d+)?\s*(?:мвт|квт|ква|мва|вт)\b",
    "вт": r"\b\d+(?:[.,]\d+)?\s*(?:мвт|квт|ква|мва|вт)\b",
    "кв": r"\b\d+(?:[.,]\d+)?\s*(?:кв|мв|в)\b",
    "в": r"\b\d+(?:[.,]\d+)?\s*(?:кв|мв|в)\b",
    "мпа": r"\b\d+(?:[.,]\d+)?\s*(?:мпа|кпа|па|бар|атм)\b",
    "кпа": r"\b\d+(?:[.,]\d+)?\s*(?:мпа|кпа|па|бар|атм)\b",
    "мм": r"\b\d+(?:[.,]\d+)?\s*(?:мм|см|м)\b",
    "см": r"\b\d+(?:[.,]\d+)?\s*(?:мм|см|м)\b",
    "кг": r"\b\d+(?:[.,]\d+)?\s*(?:кг|т|г)\b",
    "гц": r"\b\d+(?:[.,]\d+)?\s*(?:гц|кгц|мгц)\b",
    "кгц": r"\b\d+(?:[.,]\d+)?\s*(?:гц|кгц|мгц)\b",
}

_THRESHOLD_IN_DESC_RE = re.compile(
    r"(?:(?:более|свыше|не\s+более|не\s+менее|менее|до|от|равн\w*|состав\w*|высот\w*[^,\d]{0,20}|мощност\w*[^,\d]{0,20}|диаметр\w*[^,\d]{0,20})\s*)?"
    r"\d+(?:[.,]\d+)?\s*"
    r"(мвт|квт|ква|мва|вт|кв|в|мпа|кпа|мм|см|кг|гц|кгц)\b",
    re.I,
)

_STRICT_QUALIFIERS = (
    ("однофазн", "однофаз"),
    ("многофазн", "многофаз"),
    ("постоянного тока", "постоян"),
    ("взрывозащищен", "взрывозащищ"),
    ("погружн", "погружн"),
    ("лазерн", "лазер"),
    ("ультразвуков", "ультразвук"),
    ("вакуумн", "вакуум"),
    ("танталов", "тантал"),
    ("электролитич", "электролит"),
    ("керамическ", "керамик"),
    ("фольгов", "фольг"),
)

_LEAF_MEDIUM_RULES: tuple[tuple[str, str, str], ...] = (
    (
        r"для\s+тверд(?:ых|ого)\s+веществ",
        r"(?:сыпуч\w*|порошк\w*|бункер\w*|силос\w*|руд[аыу]\w*|угл[яею]\w*|зерн[ао]\w*|тверд\w+\s+веществ[^.\n]{0,30}(?:хранен|загруз|накоп))",
        r"(?<!\w)(?:вод[аыеу]\w*|водоснабжен\w*|пульп\w*|жидкост\w*|сточн\w*|орошен\w*|гидро)",
    ),
    (
        r"для\s+(?:сжат(?:ого|ых)|сжиженн(?:ого|ых))\s+газ|для\s+газов\s*\(",
        r"(?<!\w)(?:газгольдер\w*|баллон\w*|сжат\w+\s+газ\w*|сжижен\w+\s+газ\w*|природн\w+\s+газ\w*)",
        "",
    ),
    (
        r"для\s+(?:горюче-смазочн\w*|топлив\w*)",
        r"(?<!\w)(?:горюче-смазочн\w*|бензин\w*|дизельн\w+\s+топлив\w*|азс|топливораздаточ\w*)",
        "",
    ),
    (
        r"для\s+(?:гражданской\s+авиации|ядерных\s+реакторов|морских\s+судов)",
        r"(?<!\w)(?:авиац\w*|самолет\w*|ядерн\w+\s+реактор\w*|морск\w+\s+суд\w*)",
        "",
    ),
)


def _node_has_unverified_constraints(node: dict[str, Any], full_text: str, entity_name: str = "") -> bool:
    desc_cf = str(node.get("short_name") or "").casefold().replace("ё", "е")
    ctx_cf = f"{entity_name} {full_text}".casefold().replace("ё", "е")

    for desc_pat, req_pat, conflict_pat in _LEAF_MEDIUM_RULES:
        if re.search(desc_pat, desc_cf, re.I):
            has_req = bool(re.search(req_pat, ctx_cf, re.I))
            has_conflict = bool(conflict_pat and re.search(conflict_pat, ctx_cf, re.I))
            if has_conflict or not has_req:
                return True

    for m in _THRESHOLD_IN_DESC_RE.finditer(desc_cf):
        num_val = re.search(r"\d+(?:[.,]\d+)?", m.group(0))
        unit = m.group(1).casefold()
        unit_pat = _UNIT_FAMILIES.get(unit)
        if re.search(r"\b(?:более|свыше|не\s+более|не\s+менее|менее|до|от)\b", m.group(0), re.I):
            if unit_pat and not re.search(unit_pat, ctx_cf, re.I):
                return True
        elif num_val:
            exact_num = re.escape(num_val.group(0).replace(",", "."))
            exact_pat = rf"\b{exact_num.replace(chr(92) + '.', '[.,]')}\s*(?:мм|см|м|квт|мвт|ква|мва|вт|кв|в|мпа|кпа|гц|кгц|кг)\b"
            if not re.search(exact_pat, ctx_cf, re.I):
                return True

    for desc_stem, ctx_stem in _STRICT_QUALIFIERS:
        if desc_stem in desc_cf and not re.search(r"(?<!\w)" + re.escape(ctx_stem), ctx_cf):
            return True
    if "однофазн" in desc_cf and re.search(r"(?<!\w)(?:трехфазн|многофазн|асинхронн)", ctx_cf) and "однофаз" not in ctx_cf:
        return True
    return False


def finalize_tnved_node(
    node: dict[str, Any],
    full_text: str,
    *,
    entity_name: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    chosen = node
    code = str(chosen.get("code") or "")
    pos4 = chosen.get("pos4") or code[:4]

    if len(code) == 10 and "проч" in str(chosen.get("short_name") or "").lower():
        parent6 = get_tnved_node(code[:6], db_path=db_path)
        if parent6:
            chosen = parent6

    def _constraints_triggered(cand: dict[str, Any]) -> bool:
        if _node_has_unverified_constraints(cand, full_text, entity_name):
            return True
        c_code = str(cand.get("code") or "")
        if len(c_code) > 6:
            p6 = get_tnved_node(c_code[:6], db_path=db_path)
            if p6 and _node_has_unverified_constraints(p6, full_text, entity_name):
                return True
        return False

    if len(str(chosen.get("code") or "")) > 4 and _constraints_triggered(chosen):
        if len(str(chosen.get("code") or "")) > 6:
            p6 = get_tnved_node(str(chosen["code"])[:6], db_path=db_path)
            if p6 and not _node_has_unverified_constraints(p6, full_text, entity_name):
                chosen = p6
            else:
                p4 = get_tnved_node(pos4, db_path=db_path)
                if p4:
                    chosen = p4
        else:
            p4 = get_tnved_node(pos4, db_path=db_path)
            if p4:
                chosen = p4

    if len(entity_name.split()) == 1 and int(chosen.get("level") or len(str(chosen.get("code") or ""))) > 4 and not _STEEL_GRADE_RE.search(entity_name):
        short_cf = str(chosen.get("short_name") or "").casefold().replace("ё", "е")
        ent_stem = entity_name.casefold().replace("ё", "е")[:5]
        leaf_tail = re.split(r"[-—:]", short_cf)[-1].strip()
        if not (len(ent_stem) >= 4 and ent_stem in leaf_tail):
            qual_words = [
                w[:5] for w in re.findall(r"[а-яё]{6,}", short_cf)
                if w not in {"прибор", "аппаратур", "устройств", "машин", "оборуд", "электр", "полупр", "постоян", "емкост"}
            ]
            non_ent_quals = [q for q in qual_words if q != ent_stem]
            if non_ent_quals and not any(q in (full_text or "").casefold().replace("ё", "е") for q in non_ent_quals):
                parent4 = get_tnved_node(pos4, db_path=db_path)
                if parent4:
                    chosen = parent4
    return chosen


downgrade_unverified_node = finalize_tnved_node


def _extract_deterministic_entities(
    text: str,
    title: str = "",
    author_keywords: list[str] | None = None,
    ai_keywords: list[str] | None = None,
    manual_keywords: list[str] | None = None,
) -> list[dict[str, str]]:
    entities: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(phrase: str, evidence: str = "", source: str = "text") -> None:
        clean = re.sub(r"\s+", " ", str(phrase or "")).strip(" .,;:-«»\"'")
        ev = re.sub(r"\s+", " ", str(evidence or clean)).strip(" .,;:-«»\"'")
        if not _is_meaningful_commodity_phrase(clean):
            return
        k = clean.casefold()
        if k in seen:
            return
        seen.add(k)
        entities.append({"name": clean, "evidence_term": ev, "source": source})

    for kw in (manual_keywords or []) + (author_keywords or []) + (ai_keywords or []):
        m_eq = _EQUIPMENT_NOUN_RE.search(kw)
        if m_eq:
            phrase = m_eq.group(0).strip()
            phrase = re.sub(r"^(?:режим\s+работы|работа|оптимизация|управление|регулирование|выбор|анализ)\s+", "", phrase, flags=re.I).strip()
            if re.search(r"насосн\w*$", phrase, re.I):
                phrase = "насос"
            elif re.search(r"компрессорн\w*$", phrase, re.I):
                phrase = "компрессор"
            elif re.search(r"двигательн\w*$", phrase, re.I):
                phrase = "двигатель"
            elif re.search(r"трансформаторн\w*$", phrase, re.I):
                phrase = "трансформатор"
            if re.match(r"^(?:режим\s+работы|работа|оптимизация|управление|регулирование|выбор|анализ)\s+", kw, re.I):
                _add(phrase, kw, "keywords")
            else:
                _add(kw, kw, "keywords")
        elif _STEEL_GRADE_RE.search(kw) or (manual_keywords and kw in manual_keywords):
            _add(kw, kw, "keywords")

    from ec_core.article_metadata import strip_front_matter_and_bibliography
    body_only = strip_front_matter_and_bibliography(text, title=title)
    sample_text = f"{title}\n{body_only}"[:25000]
    steel_hits: list[str] = []
    for m in _STEEL_GRADE_RE.finditer(sample_text):
        g = m.group(0).strip()
        if g not in steel_hits and len(g) >= 2:
            steel_hits.append(g)
    if steel_hits:
        for g in steel_hits[:6]:
            _add(g, g, "steel_grade")

    freq: dict[str, tuple[int, str]] = {}
    for m in _EQUIPMENT_NOUN_RE.finditer(sample_text):
        raw_m = re.sub(r"\s+", " ", m.group(0)).strip(" .,;:-")
        raw_m = _MODIFIER_STRIP_RE.sub("", raw_m).strip(" .,;:-")
        if not _is_meaningful_commodity_phrase(raw_m):
            continue
        stem_tokens = [
            w[:5] for w in re.findall(r"[а-яёa-z0-9]+", raw_m.casefold())
            if len(w) >= 3
        ]
        key = " ".join(stem_tokens) if stem_tokens else raw_m.casefold()
        cnt, orig = freq.get(key, (0, raw_m))
        freq[key] = (cnt + 1, orig)

    for _, (cnt, raw_m) in sorted(freq.items(), key=lambda kv: (-kv[1][0], -len(kv[1][1]))):
        if cnt >= 2 or (title and raw_m.casefold() in title.casefold()):
            _add(raw_m, raw_m, "body_freq")
        if len(entities) >= 14:
            break

    if len(entities) < 14 and re.search(r"(?<!\w)(?:насос\w*|двигат\w*|электропривод\w*|привод\w*)", sample_text, re.I):
        m_vfd = re.search(r"\b(?:ЧРП|ПЧВ?|АИН)\b", sample_text)
        if m_vfd:
            _add("преобразователи статические частотные", m_vfd.group(0), "acronym")
    m_conv = re.search(
        r"(?<!\w)(?:частотн\w+\s+(?:конвертор\w*|преобразовател\w+)|(?:конвертор|преобразовател)\w+\s+частот\w*)",
        sample_text,
        re.I,
    )
    if len(entities) < 14 and m_conv:
        _add("преобразователи статические частотные", m_conv.group(0), "explicit_vfd")

    return entities[:14]


def infer_article_chapters(
    text: str,
    title: str,
    keywords: list[str],
    llm_complete: Any | None = None,
    db_path: str | None = None,
) -> set[str]:
    det_chapters = infer_article_chapters_deterministic(text, title=title, keywords=keywords)
    if llm_complete is None:
        return det_chapters

    chapters = [c for c in list_tnved_chapters(db_path=db_path) if c["code"] in det_chapters]
    if not chapters:
        return det_chapters

    chap_lines = "\n".join(f"{c['code']}: {c['short_name'][:65]}" for c in chapters)
    prompt = (
        "Определи предметную область научной статьи и выбери 3–10 двузначных глав ТН ВЭД ЕАЭС, "
        "к которым МОГУТ относиться физические объекты, материалы, оборудование или вещества из этой статьи.\n"
        "НЕ включай непрофильные главы, если статья не посвящена этой отрасли.\n"
        "Верни СТРОГО JSON без markdown:\n"
        '{"chapters":["72","73","84","28"]}\n\n'
        f"Название статьи: {title}\n"
        f"Ключевые слова: {', '.join(keywords[:15])}\n"
        f"Фрагмент текста:\n{(text or '')[:1500]}\n\n"
        f"Список глав ТН ВЭД ЕАЭС:\n{chap_lines}"
    )
    try:
        raw = llm_complete(prompt)
        parsed = _parse_json_dict(raw)
        llm_chs = {
            re.sub(r"\D", "", str(c)).zfill(2)[:2]
            for c in ((parsed or {}).get("chapters") or [])
            if re.sub(r"\D", "", str(c))
        }
        if not llm_chs:
            return det_chapters
        validated = {c for c in llm_chs if c in det_chapters}
        if not validated:
            return det_chapters
        det_specialized = det_chapters - CORE_INDUSTRIAL_CHAPTERS
        domain_cf = f"{title} {' '.join(keywords)} {(text or '')[:12000]}".casefold().replace("ё", "е")
        core_grounded: set[str] = set()
        if re.search(
            r"(?<!\w)(?:ток\w*|напряжен\w*|электр\w*|катушк\w*|дроссел\w*|choke\w*|конденсатор\w*|"
            r"диод\w*|светодиод\w*|led|транзистор\w*|резистор\w*|магнит\w*|индуктив\w*|"
            r"генератор\w*|электропривод\w*|электродвигат\w*|преобразовател\w*|чрп|пч)\b",
            domain_cf,
        ):
            core_grounded.add("85")
        if re.search(
            r"(?<!\w)(?:датчик\w*|сенсор\w*|sensor\w*|магнетометр\w*|магнитометр\w*|magnetometer\w*|"
            r"феррозонд\w*|fluxgate\w*|измерен\w*|измерител\w*|осциллограф\w*|спектрометр\w*|микроскоп\w*|прибор\w*)",
            domain_cf,
        ):
            core_grounded.add("90")
        if re.search(
            r"(?<!\w)(?:насос\w*|турбин\w*|компрессор\w*|двигател\w*|реактор\w*|ковш\w*|мнлз|станок|станк\w+|прокатн\w+\s+стан\w*)",
            domain_cf,
        ):
            core_grounded.add("84")
        if re.search(
            r"(?<!\w)(?:стал[ьиею]\w*|чугун\w*|ферросплав\w*|металлопрокат\w*|труб[аеуы]\w*|резервуар\w*|зумпф\w*|ковка|слитк\w*)",
            domain_cf,
        ):
            core_grounded.update({"72", "73"})
        return validated | det_specialized | (det_chapters & core_grounded)
    except Exception:
        return det_chapters


def _llm_extract_commodities(
    text: str,
    title: str,
    keywords: list[str],
    llm_complete: Any,
) -> list[dict[str, str]]:
    if llm_complete is None:
        return []
    prompt = (
        "Ты таможенный классификатор ТН ВЭД ЕАЭС.\n"
        "Перечисли ВСЕ реальные физические товары, оборудование, приборы, машины, узлы, "
        "материалы, марки стали/сплавов или химические вещества, "
        "которые ЯВНО упомянуты в тексте статьи и являются объектами исследования/применения (даже если это обычное гражданское оборудование!).\n"
        "НЕ придумывай объекты, которых нет в статье, НЕ копируй примеры, НЕ включай абстрактные понятия («эффективность», «моделирование», «управление», «режим работы»), "
        "программные пакеты (MATLAB, Simulink, Ansys, Python) и общие инфраструктурные системы («система электроснабжения», «сетевой комплекс»).\n"
        "Верни СТРОГО JSON без markdown:\n"
        '{"items":[{"name":"краткое наименование физического объекта","evidence_term":"точная фраза из текста статьи","specs":"характеристика при наличии"}]}\n\n'
        f"Название: {title}\n"
        f"Ключевые слова: {', '.join(keywords[:15])}\n"
        f"Фрагмент текста:\n{(text or '')[:2200]}"
    )
    try:
        raw = llm_complete(prompt)
        parsed = _parse_json_dict(raw)
        items = (parsed or {}).get("items") or []
        out: list[dict[str, str]] = []
        ground_cf = f"{title}\n{text}\n{' '.join(keywords)}".casefold().replace("ё", "е")
        for it in items[:10]:
            if isinstance(it, dict) and it.get("name"):
                name = str(it.get("name") or "").strip()
                ev = str(it.get("evidence_term") or name).strip()
                specs = str(it.get("specs") or "").strip()
                if not _is_meaningful_commodity_phrase(name):
                    continue
                tokens = [
                    t[:5] if len(t) >= 5 else t
                    for t in re.findall(r"[а-яёa-z0-9]{3,}", f"{ev} {name}".casefold().replace("ё", "е"))
                    if t not in _NON_COMMODITY_OBJECT_WORDS
                ]
                if tokens and not any(re.search(r"(?<!\w)" + re.escape(tok), ground_cf) for tok in tokens):
                    continue
                out.append({"name": name, "evidence_term": ev, "specs": specs, "source": "llm"})
        return out
    except Exception:
        return []


def classify_article_tnved(
    text: str,
    *,
    title: str = "",
    author_keywords: list[str] | None = None,
    ai_keywords: list[str] | None = None,
    manual_keywords: list[str] | None = None,
    llm_complete: Any | None = None,
    db_path: str | None = None,
    is_fundamental: bool | None = None,
) -> list[dict[str, Any]]:
    if is_fundamental and not manual_keywords:
        return []

    all_kws = list(dict.fromkeys((manual_keywords or []) + (author_keywords or []) + (ai_keywords or [])))

    allowed_chapters = infer_article_chapters(text, title, all_kws, llm_complete=llm_complete, db_path=db_path)

    llm_entities = _llm_extract_commodities(text, title, all_kws, llm_complete) if llm_complete else []
    det_entities = _extract_deterministic_entities(text, title, author_keywords, ai_keywords, manual_keywords)
    det_name_set = {e["name"].casefold() for e in det_entities}

    merged_entities: list[dict[str, str]] = []
    seen_ent: set[str] = set()
    raw_merged = []
    for ent in llm_entities + det_entities:
        k = ent["name"].casefold()
        if k not in seen_ent:
            seen_ent.add(k)
            raw_merged.append(ent)

    multi_word_stems = [
        w[:5]
        for ent in raw_merged
        if len(ent["name"].split()) >= 2
        for w in re.findall(r"[а-яёa-z]{5,}", ent["name"].casefold())
    ]
    for ent in raw_merged:
        words_e = ent["name"].split()
        if len(words_e) == 1 and len(words_e[0]) >= 5:
            stem = words_e[0].casefold()[:5]
            if stem in multi_word_stems and ent.get("source") == "body_freq":
                continue
        merged_entities.append(ent)

    if not merged_entities:
        return []

    text_cf_disambig = (text or "").casefold().replace("ё", "е")
    has_electric_drive_ctx = bool(
        re.search(r"(?<!\w)(?:асинхронн\w*|синхронн\w*|электропривод\w*|электродвигат\w*|частотн\w*\s+преобразоват\w*|чрп|пч)\b", text_cf_disambig)
    )
    has_combustion_or_fluid_ctx = bool(
        re.search(r"(?<!\w)(?:дизел\w*|двс|внутренн\w+\s+сгоран\w*|турбореактив\w*|гидродвигател\w*|пневмодвигател\w*|ракетн\w+\s+двигател\w*)", text_cf_disambig)
    )

    det_part = [e for e in merged_entities if e.get("source") != "llm"]
    llm_part = [e for e in merged_entities if e.get("source") == "llm"]
    prioritized_entities: list[dict[str, str]] = []
    for idx in range(max(len(det_part), len(llm_part))):
        if idx < len(llm_part):
            prioritized_entities.append(llm_part[idx])
        if idx < len(det_part):
            prioritized_entities.append(det_part[idx])

    candidates_pack: list[dict[str, Any]] = []
    for ent in prioritized_entities[:12]:
        query = ent["name"].strip()
        if (
            re.fullmatch(r"(?:электро)?двигател[а-я]*|асинхронн\w+\s+двигател[а-я]*", query, re.I)
            and has_electric_drive_ctx
            and not has_combustion_or_fluid_ctx
        ):
            query = "двигатели электрические 8501"
        elif (
            re.search(r"частотн\w+\s+регулирован\w*", query, re.I)
            and re.search(r"частотн\w+\s+(?:преобразоват|конвертор)|(?:преобразовател|конвертор)\w+\s+частот|\b(?:чрп|пч)\b", text_cf_disambig, re.I)
        ) or re.search(r"(?:частотн\w+\s+конвертор\w*|конвертор\w+\s+частот)", query, re.I):
            query = "преобразователи статические частотные 8504"
        elif re.search(r"\b(?:choke|дроссел\w*|катушк\w*\s+индуктивност\w*)\b", query, re.I):
            query = "катушки индуктивности дроссели 850450"
        elif re.search(r"\b(?:феррозонд\w*|fluxgate\w*|магнитометр\w*|магнетометр\w*|magnetometer\w*)\b", query, re.I):
            query = "магнитометр геофизический 901580"
        elif re.search(r"\bled[- ]?(?:драйвер\w*|driver\w*)\b", query, re.I):
            query = "преобразователи статические драйвер 8504"
        elif re.search(r"\bсветодиод\w*", query, re.I) and not re.search(r"(?:светильник|освещени\w*|люстр\w*|прожектор\w*)", query, re.I):
            query = "светодиоды полупроводниковые 854141"
        elif re.search(r"\bконденсатор\w*\b", query, re.I) and not re.search(r"(?:пароводян\w*|паросилов\w*|котел|котельн\w*)", text_cf_disambig, re.I):
            query = "конденсаторы электрические 8532"
        hits = [
            h for h in search_tnved(query, limit=8, levels=(6, 10, 4), allowed_chapters=allowed_chapters, db_path=db_path)
            if not _is_offdomain_match(h, f"{query} {ent.get('evidence_term', '')}", text)
        ][:6]
        if not hits and ent.get("evidence_term") and ent["evidence_term"] != ent["name"]:
            hits = [
                h for h in search_tnved(ent["evidence_term"], limit=8, levels=(6, 10, 4), allowed_chapters=allowed_chapters, db_path=db_path)
                if not _is_offdomain_match(h, f"{ent['evidence_term']} {query}", text)
            ][:6]
        if hits:
            candidates_pack.append({
                "entity": ent,
                "catalog_options": hits,
            })

    if not candidates_pack:
        return []

    final_items: list[dict[str, Any]] = []
    if llm_complete is not None:
        blocks = []
        for idx, pack in enumerate(candidates_pack[:8], 1):
            ent = pack["entity"]
            opts = "\n".join(
                f"  - {o['code']} [Гл.{o.get('chapter') or o['code'][:2]}]: {o['short_name'][:80]}"
                for o in pack["catalog_options"][:4]
            )
            blocks.append(
                f"{idx}. Объект статьи: «{ent['name']}» (в тексте: «{ent.get('evidence_term', ent['name'])}»)\n"
                f"Варианты из справочника ТН ВЭД ЕАЭС:\n{opts}"
            )
        select_prompt = (
            "Выбери точные коды ТН ВЭД ЕАЭС для реальных объектов из научной статьи.\n"
            "ПРАВИЛА:\n"
            "1) Выбирай код ТОЛЬКО из предложенных вариантов справочника (либо первые 4/6 знаков этого кода, "
            "если в статье нет точных технических характеристик вроде диаметра, мощности или толщины для 10 знаков).\n"
            "2) ПРОВЕРЬ СМЫСЛ ТОВАРНОЙ ПОЗИЦИИ (полное наименование в скобках): СТРОГО ПРОПУСТИ объект, если предложенный "
            "вариант относится к другой отрасли (ковш != химические связующие, шина электростанции != автопокрышка, "
            "статор генератора != сварочный аппарат, процесс != товар), либо это ПО / математическая модель / абстракция.\n"
            "3) Выбирай НЕ БОЛЕЕ ОДНОГО (наиболее точного) кода ТН ВЭД на один объект/термин.\n"
            "4) В поле `evidence_term` укажи точное слово/словосочетание из текста статьи.\n"
            "Верни СТРОГО JSON без markdown:\n"
            '{"tn_ved_codes":[{"code":"8413708900","evidence_term":"питательные насосы","object_name":"питательный насос"}]}\n\n'
            f"Название статьи: {title}\n"
            + "\n\n".join(blocks)
        )
        try:
            raw_sel = llm_complete(select_prompt)
            parsed_sel = _parse_json_dict(raw_sel)
            seen_entities_sel: set[str] = set()
            seen_codes_sel: set[str] = set()

            def _allowed_codes_for_pack(pack: dict[str, Any]) -> set[str]:
                allowed: set[str] = set()
                for opt in pack["catalog_options"]:
                    c = re.sub(r"\D", "", str(opt.get("code") or ""))
                    if len(c) >= 4:
                        allowed.add(c)
                        allowed.add(c[:4])
                    if len(c) >= 6:
                        allowed.add(c[:6])
                return allowed

            def _match_pack(obj_name: str, ev: str) -> dict[str, Any] | None:
                keys = [k.casefold() for k in (obj_name, ev) if k]
                for pack in candidates_pack:
                    e = pack["entity"]
                    p_keys = [e.get("name", "").casefold(), e.get("evidence_term", "").casefold()]
                    if any(k == pk for k in keys for pk in p_keys if k and pk):
                        return pack
                for pack in candidates_pack:
                    e = pack["entity"]
                    p_keys = [e.get("name", "").casefold(), e.get("evidence_term", "").casefold()]
                    if any((k in pk or pk in k) for k in keys for pk in p_keys if len(k) >= 4 and len(pk) >= 4):
                        return pack
                return None

            all_candidate_codes: set[str] = set()
            for _pk in candidates_pack:
                all_candidate_codes |= _allowed_codes_for_pack(_pk)

            for row in (parsed_sel or {}).get("tn_ved_codes") or []:
                if not isinstance(row, dict):
                    continue
                node = get_tnved_node(row.get("code", ""), db_path=db_path)
                if not node or (allowed_chapters and node.get("chapter") not in allowed_chapters):
                    continue
                ev = str(row.get("evidence_term") or row.get("object_name") or "").strip()
                obj_name = str(row.get("object_name") or ev).strip()
                if not _is_meaningful_commodity_phrase(obj_name) or _is_offdomain_match(node, f"{obj_name} {ev}", text):
                    continue
                sel_code = re.sub(r"\D", "", str(row.get("code") or ""))
                matched_pack = _match_pack(obj_name, ev)
                if matched_pack is None:
                    continue
                allowed_for_ent = _allowed_codes_for_pack(matched_pack)
                if sel_code not in allowed_for_ent and node["code"] not in allowed_for_ent:
                    continue
                from .tnved_catalog import validate_llm_tnved_item
                if validate_llm_tnved_item({"code": node["code"], "evidence_term": ev, "object_name": obj_name}, text, db_path=db_path, allowed_chapters=allowed_chapters) is None:
                    continue
                node = finalize_tnved_node(node, text, entity_name=obj_name, db_path=db_path)
                if _is_offdomain_match(node, f"{obj_name} {ev}", text):
                    continue
                ent_key = (ev or obj_name).casefold()
                if ent_key in seen_entities_sel or node["code"] in seen_codes_sel:
                    continue
                seen_entities_sel.add(ent_key)
                seen_codes_sel.add(node["code"])
                desc = node["short_name"]
                if obj_name and obj_name.casefold() not in desc.casefold():
                    desc = f"{desc} — {obj_name}"
                final_items.append({
                    "code": node["code"],
                    "description": desc,
                    "object_name": obj_name,
                    "evidence_term": ev or obj_name,
                })
        except Exception:
            final_items = []

    covered_sub6 = {
        str(it.get("code") or "")[:6]
        for it in final_items
        if len(re.sub(r"\D", "", str(it.get("code") or ""))) >= 6
    }
    covered_pos4_generic = {
        str(it.get("code") or "")
        for it in final_items
        if len(re.sub(r"\D", "", str(it.get("code") or ""))) == 4
    }
    for pack in candidates_pack:
        ent = pack["entity"]
        if (
            final_items
            and ent.get("source") not in ("body_freq", "steel_grade", "acronym", "keywords")
            and ent.get("name", "").casefold() not in det_name_set
        ):
            continue
        top = None
        for cand_opt in pack["catalog_options"]:
            if float(cand_opt.get("score") or 0.0) < 2.0:
                continue
            if _is_offdomain_match(cand_opt, f"{ent['name']} {ent.get('evidence_term', '')}", text):
                continue
            top = cand_opt
            break
        if not top:
            continue
        code_digits = re.sub(r"\D", "", str(top.get("code") or ""))
        pos4 = top.get("pos4") or code_digits[:4]
        if len(code_digits) >= 6:
            if code_digits[:6] in covered_sub6:
                continue
        elif pos4 in covered_pos4_generic or any(c.startswith(pos4) for c in covered_sub6):
            continue
        chosen = finalize_tnved_node(top, text, entity_name=ent["name"], db_path=db_path)
        if _is_offdomain_match(chosen, f"{ent['name']} {ent.get('evidence_term', '')}", text):
            continue
        chosen_digits = re.sub(r"\D", "", str(chosen.get("code") or ""))
        if len(chosen_digits) >= 6:
            if chosen_digits[:6] in covered_sub6:
                continue
            covered_sub6.add(chosen_digits[:6])
        else:
            covered_pos4_generic.add(chosen_digits[:4])
        obj_name = ent["name"]
        desc = chosen["short_name"]
        if obj_name.casefold() not in desc.casefold():
            desc = f"{desc} — {obj_name}"
        final_items.append({
            "code": chosen["code"],
            "description": desc,
            "object_name": obj_name,
            "evidence_term": ent.get("evidence_term") or obj_name,
        })

    return final_items
