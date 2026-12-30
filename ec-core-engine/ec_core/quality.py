from __future__ import annotations

import re
from collections import Counter
from typing import Any, Iterable


_CODE_RE = re.compile(r"\D+")
_ELECTRICAL_CONTEXT = re.compile(
    r"электр|электрон|энергет|сеть|генератор|двигател|трансформатор|"
    r"привод|силов|напряжени|ток|подстанц|магнитн", re.IGNORECASE)
_MATERIAL_CONTEXT = re.compile(
    r"сплав|чистот|массов[а-я]* дол|содержани[ея]|порош|волокн|композит|"
    r"изостат|ядерн|реактор|графитизац|бериллиев|магниев", re.IGNORECASE)
_AMBIGUOUS_MATERIALS = {"графит", "графитовый", "магний", "магниевый", "бериллий", "бериллиевый"}


def validate_control_list_links(results: Iterable[dict[str, Any]], candidates: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    source_by_term: dict[str, list[dict[str, Any]]] = {}
    for candidate in candidates:
        source_by_term.setdefault(str(candidate.get('term', '')).casefold().strip(), []).append(candidate)
    checked: list[dict[str, Any]] = []
    for result in results or []:
        item = dict(result)
        sources = source_by_term.get(str(item.get("term", "")).casefold().strip(), [])
        source = next((c for c in sources if c.get('id') == item.get('candidate_id')), None)
        if source is None and len(sources) == 1:
            source = sources[0]
        if source is not None and source.get('legal_position_verified') is not False:
            decree = str(source.get('decree', '')).strip()
            position = str(source.get('id', '')).split('::', 1)[0].strip().rstrip('.')
            item['article_context'] = source.get('article_context', '')
            item['threshold'] = source.get('threshold', '')
            item['metrics'] = source.get('line_metrics') or source.get('metrics') or []
            item['required_param'] = source.get('required_param', '')
            item['param_status'] = source.get('param_status', 'unknown')
            item['decree'] = decree
            item['position'] = position
            clause = str(item.get("clause", ""))
            valid_decree = re.search(r'(?:№|N)\s*' + re.escape(decree) + r'(?!\d)', clause)
            valid_position = bool(position) and re.search(
                r"(?<!\d)" + re.escape(position) + r"(?!\w|\.\w)", clause)
            if not (valid_decree and valid_position):
                item["clause"] = f"Постановление №{decree}, позиция {position}"
                item["control_link_verified"] = False
                item['status'] = 'Требует уточнения'
                item['reason'] = str(item.get('reason') or '') + ' Ссылка ИИ исправлена по локальному перечню; применимость не подтверждена.'
            else:
                item["control_link_verified"] = True
                if item.get('param_status') == 'below_threshold':
                    item['status'] = 'Не контролируется'
        else:
            item["control_link_verified"] = False
            item['clause'] = 'Точная позиция локального перечня не подтверждена'
            item['status'] = 'Требует уточнения'
        checked.append(item)
    return checked


def clean_tnved_code(value: object) -> str:
    code = _CODE_RE.sub("", str(value or ""))
    return code if len(code) in (4, 6, 8, 10) else ""


def code_precision_label(code: str) -> str:
    return "10-значный код — классификацию подтверждает эксперт" if len(code) == 10 else f"код уровня {len(code)} знаков — требует уточнения"


def _term_spans(text: str, term: str) -> set[tuple[int, int]]:
    from ec_core.export_control import _ABBREVS, _EN_TERMS, _CRITICAL_TRIGGERS, _compile_primary_trigger_re, _RU_NOUN_FLEX
    _CHEM_NAMES = {
        'b': 'бор', 'th': 'торий', 'u': 'уран', 'pu': 'плутоний',
        'li': 'литий', 'zr': 'цирконий', 'hf': 'гафний', 'ta': 'тантал',
        'nb': 'ниобий', 'w': 'вольфрам', 'mo': 'молибден', 'co': 'кобальт',
        'ni': 'никель', 'ti': 'титан', 'mg': 'магний', 'be': 'бериллий'
    }
    text_clean = re.sub(r'[‐-―−]', '-', text)
    term_clean = re.sub(r'[‐-―−]', '-', str(term))
    variants = {term_clean.casefold()}
    variants.update(k.casefold() for k, v in {**_ABBREVS, **_EN_TERMS}.items()
                    if v.casefold() == term_clean.casefold())
    spans: set[tuple[int, int]] = set()
    for variant in variants:
        words = [re.escape(w) for w in re.findall(r"[\w-]{2,}", variant)]
        if words:
            spans.update(m.span() for m in re.finditer(
                r"(?<!\w)" + r"\s+".join(words) + r"(?!\w)", text_clean.casefold()))
    inflections = {
        'бериллий': r'берилли(?:й|я|ю|ем|и)',
        'магний': r'магни(?:й|я|ю|ем|и)',
        'графит': r'графит(?:а|у|ом|е|ы|ов|ам|ами|ах)?',
        'бор': r'бор(?:а|у|ом|е|ы|ов|ам|ами|ах)?',
    }
    if term_clean.casefold() in inflections:
        spans.update(m.span() for m in re.finditer(
            r'(?<!\w)' + inflections[term_clean.casefold()] + r'(?!\w)', text_clean.casefold()))
    elif term_clean.casefold() in {key.casefold() for key in _CRITICAL_TRIGGERS}:
        spans.update(match.span() for match in _compile_primary_trigger_re(term_clean).finditer(text_clean.casefold()))
    elif re.fullmatch(r'[а-яё]{4,}', term_clean.casefold()):
        t_cf = term_clean.casefold()
        if t_cf[-1] not in 'аеёиоуыэюя':
            spans.update(match.span() for match in re.finditer(
                r'(?<!\w)' + re.escape(t_cf) + _RU_NOUN_FLEX + r'(?!\w)', text_clean.casefold()))
        else:
            stem = t_cf[:-2] if len(t_cf) >= 6 else t_cf[:-1]
            spans.update(match.span() for match in re.finditer(
                r'(?<!\w)' + re.escape(stem) + r'[а-яё]{1,4}(?!\w)', text_clean.casefold()))

    chem_alias = _CHEM_NAMES.get(term_clean.casefold())
    if chem_alias and chem_alias in inflections:
        spans.update(m.span() for m in re.finditer(
            r'(?<!\w)' + inflections[chem_alias] + r'(?!\w)', text_clean.casefold()))

    raw_words = re.findall(r'[а-яёa-z0-9-]{3,}', term_clean.casefold())
    if len(raw_words) >= 2:
        stems = [
            re.escape(w[:-2] if (re.search(r'[а-яё]', w) and len(w) > 5) else (w[:-1] if (re.search(r'[а-яё]', w) and len(w) > 3) else w))
            for w in raw_words
        ]
        pattern = r'(?<!\w)' + r'[а-яёa-z0-9]*\s+(?:[а-яёa-z0-9-]+\s+)?'.join(stems) + r'[а-яёa-z0-9]*(?!\w)'
        spans.update(m.span() for m in re.finditer(pattern, text_clean.casefold()))
        if not spans and len(raw_words) >= 2:
            for i in range(len(stems)):
                for j in range(i + 1, len(stems)):
                    pair_pat = (
                        r'(?<!\w)(?:'
                        + stems[i] + r'[а-яёa-z0-9]*\s+(?:[а-яёa-z0-9-]+\s+){0,2}' + stems[j]
                        + r'|'
                        + stems[j] + r'[а-яёa-z0-9]*\s+(?:[а-яёa-z0-9-]+\s+){0,2}' + stems[i]
                        + r')[а-яёa-z0-9]*(?!\w)'
                    )
                    spans.update(m.span() for m in re.finditer(pair_pat, text_clean.casefold()))
    return spans


def term_mentions(text: str, term: str) -> int:
    return len(_term_spans(text, term))


_AMBIGUOUS_STEMS = {
    "графит": re.compile(r"\bграфит(?:а|у|ом|е|ы|ов|ам|ами|ах|ов[а-я]+)?\b", re.I),
    "магний": re.compile(r"\bмагни[йяюем](?:е[а-я]+)?\b", re.I),
    "бериллий": re.compile(r"\bберилли[йяюем](?:е[а-я]+)?\b", re.I),
}

_NON_CHEMICAL_CONFUSERS = {
    "магний": re.compile(r"\bмагнит(?:н[а-я]*|опровод[а-я]*|омягк[а-я]*|оэлектр[а-я]*|ное\s+поле|ами?|ов)?\b", re.I),
    "графит": re.compile(r"\bграфик[а-я]*|графическ[а-я]*|инфографик[а-я]*|библиограф[а-я]*\b", re.I),
}


def remove_electrical_false_positives(text: str, items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    electrical = bool(_ELECTRICAL_CONTEXT.search(text))
    kept: list[dict[str, Any]] = []
    for item in items:
        term = str(item.get("term", "")).lower().strip()
        context = str(item.get("article_context") or item.get("context") or "")
        
        matched_elem = None
        for elem in _AMBIGUOUS_MATERIALS:
            if elem in term:
                matched_elem = elem
                break
        
        if matched_elem:
            base_elem = "графит" if "графит" in matched_elem else ("магний" if "магни" in matched_elem else "бериллий")
            stem_re = _AMBIGUOUS_STEMS.get(base_elem)
            if stem_re and not (stem_re.search(text) or stem_re.search(context)):
                continue
            
            if electrical and not _MATERIAL_CONTEXT.search(context):
                continue
                
        kept.append(item)
    return kept


def resolve_domain_abbreviations(text: str) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    if not text:
        return results

    dsp_matches = list(re.finditer(r"\bДСП\b", text))
    if dsp_matches:
        metal_terms = re.compile(r"печ|дугов|сталеплавильн|выплавк|металлург|шлак|электрод|ковш|перенапряжен", re.I)
        wood_terms = re.compile(r"древесин|плит|стружк|смол|мебел|клей", re.I)
        metal_score = len(metal_terms.findall(text))
        wood_score = len(wood_terms.findall(text))
        
        if metal_score >= wood_score:
            results.append({
                "term": "ДСП (дуговая сталеплавильная печь)",
                "code": "8514 20",
                "description": "Печи и камеры промышленные дуговые (дуговые сталеплавильные печи ДСП)",
                "evidence_term": "ДСП",
                "mentions_count": len(dsp_matches),
                "control_tag": "ДН",
                "category_name": "Категория 2: Обработка материалов (Дуговые печи)",
                "precision": "6-значный уровень ТН ВЭД",
                "selected": True
            })
        elif wood_score > metal_score:
            results.append({
                "term": "ДСП (древесно-стружечная плита)",
                "code": "4410",
                "description": "Плиты древесно-стружечные",
                "evidence_term": "ДСП",
                "mentions_count": len(dsp_matches),
                "control_tag": "ДН",
                "category_name": "Товары деревообработки",
                "precision": "4-значный уровень ТН ВЭД",
                "selected": True
            })

    bpla_matches = list(re.finditer(r"\b(?:БПЛА|БАС|дроны?|дрон|квадрокоптер[а-я]*)\b", text, re.I))
    if bpla_matches:
        results.append({
            "term": "БПЛА (беспилотные летательные аппараты)",
            "code": "8806",
            "description": "Беспилотные летательные аппараты (БПЛА)",
            "evidence_term": bpla_matches[0].group(0),
            "mentions_count": len(bpla_matches),
            "control_tag": "РО",
            "category_name": "Категория 9: Авиация и космос (Беспилотные летательные аппараты)",
            "precision": "4-значный уровень ТН ВЭД",
            "selected": True
        })

    chpu_matches = list(re.finditer(r"\b(?:ЧПУ|станок\s+с\s+ЧПУ)\b", text, re.I))
    if chpu_matches:
        results.append({
            "term": "Станки с ЧПУ (числовое программное управление)",
            "code": "8458 11",
            "description": "Станки металлообрабатывающие токарные с числовым программным управлением (ЧПУ)",
            "evidence_term": "ЧПУ",
            "mentions_count": len(chpu_matches),
            "control_tag": "ДН",
            "category_name": "Категория 2: Обработка материалов (Станки с ЧПУ)",
            "precision": "6-значный уровень ТН ВЭД",
            "selected": True
        })

    plis_matches = list(re.finditer(r"\b(?:ПЛИС|FPGA)\b", text))
    if plis_matches:
        results.append({
            "term": "ПЛИС (программируемые логические интегральные схемы)",
            "code": "8542 31",
            "description": "Схемы интегральные электронные: процессоры и контроллеры (ПЛИС)",
            "evidence_term": plis_matches[0].group(0),
            "mentions_count": len(plis_matches),
            "control_tag": "ДН",
            "category_name": "Категория 3: Электроника (Интегральные микросхемы)",
            "precision": "6-значный уровень ТН ВЭД",
            "selected": True
        })

    ain_matches = list(re.finditer(
        r"\b(?:АИН|ЧРП|ПЧВ?|инвертор[а-я]*|преобразовател[а-я]+\s+частот[а-я]*|частотн[а-я]+\s+преобразовател[а-я]*)\b",
        text,
        re.I,
    ))
    if ain_matches:
        results.append({
            "term": "АИН (автономный инвертор / статический преобразователь)",
            "code": "8504 40",
            "description": "Преобразователи статические (инверторы, выпрямители)",
            "evidence_term": ain_matches[0].group(0),
            "mentions_count": len(ain_matches),
            "control_tag": "ДН",
            "category_name": "Электротехническое оборудование",
            "precision": "6-значный уровень ТН ВЭД",
            "selected": True
        })

    argon_matches = list(re.finditer(r"\bаргон[ауые]?\b", text, re.I))
    if argon_matches:
        results.append({
            "term": "аргон",
            "code": "2804 21",
            "description": "ГАЗЫ ИНЕРТНЫЕ — АРГОН",
            "evidence_term": "аргон",
            "mentions_count": len(argon_matches),
            "control_tag": "ДН",
            "category_name": "Химическая продукция / Инертные газы",
            "precision": "6-значный уровень ТН ВЭД",
            "selected": True
        })

    return results


def build_ranked_codes(
    text: str,
    sources: Iterable[dict[str, Any]],
    limit: int | None = None,
    *,
    manual_keywords: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    code_spans: dict[str, set[tuple[int, int]]] = {}
    seen: set[tuple[str, str]] = set()
    manual_text = "\n".join(str(kw).strip() for kw in (manual_keywords or []) if str(kw).strip())
    for source in sources:
        code = clean_tnved_code(source.get("tnved_hint") or source.get("code"))
        term = str(source.get("evidence_term") or source.get("term") or source.get("object_name") or source.get("description") or "").strip()
        if not code or not term:
            continue
        spans = _term_spans(text, term)
        if not spans and source.get("object_name") and str(source.get("object_name")).strip() != term:
            alt_term = str(source.get("object_name")).strip()
            spans = _term_spans(text, alt_term)
            if spans:
                term = alt_term
        if not spans and manual_text:
            spans = _term_spans(manual_text, term)
            if not spans and source.get("object_name") and str(source.get("object_name")).strip() != term:
                alt_term = str(source.get("object_name")).strip()
                spans = _term_spans(manual_text, alt_term)
                if spans:
                    term = alt_term
        count = len(spans)
        if count <= 0:
            continue
        if code == "9031200000" and "стенд" not in text.lower():
            continue
        from ec_core.export_control import _is_invalid_legal_variant
        if not source.get("object_name") and "code" not in source and _is_invalid_legal_variant(term):
            continue
        key = (code, term.casefold())
        if key in seen:
            continue
        seen.add(key)
        from ec_core.fstec import TNVED_CATEGORY_MAP
        tag_info = TNVED_CATEGORY_MAP.get(code[:4])
        control_tag = tag_info["control_tag"] if tag_info else "ДН"
        cat_name = tag_info["category_name"] if tag_info else "Товары (общепромышленная / двойного назначения номенклатура)"

        desc = str(source.get("description") or "").strip()
        try:
            from ec_core.tnved_catalog import get_tnved_node, is_offdomain_tnved_node
            cat_node = get_tnved_node(code)
        except Exception:
            cat_node = None
            is_offdomain_tnved_node = None
        exact_node_ok = bool(
            cat_node is not None
            and (cat_node.get("code") == code or (len(code) == 10 and cat_node.get("code") == code[:6]))
        )
        if (
            source.get("tnved_hint")
            and "code" not in source
            and not exact_node_ok
            and code not in ("9031200000", "2804210000", "8543708000")
        ):
            continue
        if is_offdomain_tnved_node is not None and (cat_node or desc):
            probe_node = cat_node or {"code": code, "short_name": desc}
            if is_offdomain_tnved_node(probe_node, term, text):
                continue
        if not desc or desc.startswith(("Контролируемый термин:", "Объект контроля:")):
            if cat_node and cat_node.get("short_name"):
                desc = f"{cat_node['short_name']} — {term}" if term.casefold() not in cat_node["short_name"].casefold() else cat_node["short_name"]
            elif code == "9031200000":
                desc = "Стенды испытательные"
            elif code == "2804210000":
                desc = "Аргон (газ инертный чистый)"
            elif code == "8543708000":
                desc = "Генераторы плазмы (плазматроны)"
            elif not desc:
                desc = f"Товарная позиция по признаку: {term}"

        row = rows.setdefault(code, {
            "code": code,
            "description": desc,
            "object_name": str(source.get("object_name") or term).strip(),
            "evidence_term": term,
            "mentions_count": 0,
            "precision": code_precision_label(code),
            "control_tag": control_tag,
            "category_name": cat_name,
            "selected": True,
        })
        code_spans.setdefault(code, set()).update(spans)
        row["mentions_count"] = len(code_spans[code])

    all_codes = list(rows.keys())
    filtered_rows = [
        r for r in rows.values()
        if not any(
            other != r["code"] and len(other) > len(r["code"]) and other.startswith(r["code"])
            for other in all_codes
        )
    ]
    ranked = sorted(filtered_rows, key=lambda r: (-r["mentions_count"], -len(r["code"]), r["code"]))
    return ranked if limit is None else ranked[:limit]


def selected_codes(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for item in items or []:
        if isinstance(item, dict) and item.get("selected", True):
            item = dict(item)
            item["code"] = clean_tnved_code(item.get("code"))
            if item["code"]:
                result.append(item)
    return result


def convert_latin_to_russian_clause(clause: str, decree: str = "") -> str:
    if not clause:
        return ""
    clause_str = str(clause).strip()
    
    letter_subcat = {
        'A': '1', 'B': '2', 'C': '3', 'D': '4', 'E': '5',
        'a': '1', 'b': '2', 'c': '3', 'd': '4', 'e': '5',
    }
    sub_subcat = {
        'a': '1', 'b': '2', 'c': '3', 'd': '4', 'e': '5',
        'f': '6', 'g': '7', 'h': '8', 'i': '9', 'j': '10', 'k': '11', 'l': '12'
    }

    pattern = r'\b(\d+)\.([A-Ea-e])\.(\d+)(?:\.([a-zA-Z\d]+))?(?:\.([a-zA-Z\d]+))?\b'
    
    def _repl(m):
        cat = m.group(1)
        sub1 = letter_subcat.get(m.group(2).upper(), m.group(2))
        sub2 = m.group(3)
        sub3 = m.group(4) or ""
        sub4 = m.group(5) or ""

        if sub3 and sub3.lower() in sub_subcat:
            sub3 = sub_subcat[sub3.lower()]
        if sub4 and sub4.lower() in sub_subcat:
            sub4 = sub_subcat[sub4.lower()]

        pref = "ДН"
        d_str = str(decree or "")
        if "1286" in d_str or "1003" in d_str or "ЯО" in d_str.upper():
            pref = "ЯО"
        elif "1284" in d_str or "ХО" in d_str.upper():
            pref = "ХО"
        elif "1288" in d_str or "РО" in d_str.upper():
            pref = "РО"

        parts = [f"{pref}.{cat}", sub1, sub2]
        if sub3:
            parts.append(sub3)
        if sub4:
            parts.append(sub4)
        return ".".join(parts)

    return re.sub(pattern, _repl, clause_str)

def expert_recommendation(item: dict[str, Any]) -> str:
    term = str(item.get("term") or item.get("description") or "Объект")
    raw_clause = str(item.get("clause") or "Контрольный список")
    clause = convert_latin_to_russian_clause(raw_clause, str(item.get("decree", "")))
    status = str(item.get("status") or "")
    if not item.get('control_link_verified', True) or item.get('param_status') in ('missing', 'unknown'):
        return f"По объекту «{term}» связь с пунктом {clause} требует подтверждения параметров экспертной комиссией."
    if "не подпадает" in status.lower() or "зелен" in status.lower():
        return f"Объект «{term}» не подпадает под действие пункта {clause}; разрешено открытое опубликование."
    return f"Объект «{term}» требует специального контроля в соответствии с пунктом {clause}; требуется оформление заключения комиссии."


def comparison_text(item: dict[str, Any]) -> str:
    term = item.get("object_of_expertise") or item.get("term") or item.get("description") or "Объект исследования"
    raw_clause = item.get("clause") or item.get("control_clause") or "Контрольный список не определен"
    decree = item.get("decree") or "Указ Президента РФ № 1299 (Список ДН)"
    clause = convert_latin_to_russian_clause(raw_clause, str(decree))
    
    status = str(item.get("status") or item.get("verdict") or "Требует экспертизы")
    threshold = item.get("threshold") or item.get("required_param") or ""
    raw_metrics = item.get("metrics") or ""
    if isinstance(raw_metrics, list):
        formatted = [
            str(m.get("raw") or m) if isinstance(m, dict) else str(m)
            for m in raw_metrics if m
        ]
        metrics = ", ".join(dict.fromkeys(formatted[:8]))
    else:
        metrics = str(raw_metrics).strip()
    used_ctx_fallback = False
    if not metrics and item.get("article_context"):
        used_ctx_fallback = True
        ctx = re.sub(r"\s+", " ", str(item.get("article_context") or "")).strip().lstrip(" ,.;:—–-\t")
        if ctx and ctx[0].islower() and " " in ctx[:25]:
            ctx = ctx.split(" ", 1)[1].strip().lstrip(" ,.;:—–-\t")
        ctx = re.sub(
            r"^(?:УДК\s*[\d.:/-]+\s*)?(?:.{0,120}?[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}.{0,220}?(?:\b(?:Россия|РФ|Russia)\b[,.\s]*))",
            "",
            ctx,
            flags=re.IGNORECASE,
        ).strip()
        ctx = re.sub(
            r"^(?:УДК\s*[\d.:/-]+\s*)?(?:.{0,120}?[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:,\s*(?:ФГБОУ|ФГАОУ|МГТУ|г\.)[^.\n]{0,160}?(?:[»\"]|,\s*(?:Россия|РФ)))?)",
            "",
            ctx,
            flags=re.IGNORECASE,
        ).strip()
        ctx = re.sub(
            r"^(?:.*?\b(?:вычислительные\s+технологии|специальный\s+выпуск|том\s+\d+)\b.{0,220}?)?(?:.{0,180}?\be-?mail\s*:\s*[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}[,.\s]*)",
            "",
            ctx,
            flags=re.IGNORECASE,
        ).strip()
        ctx = re.sub(
            r"^(?:(?:[А-ЯЁ]\.\s*[А-ЯЁ]\.\s*[А-ЯЁ][а-яё-]+|[А-ЯЁ][а-яё-]+\s+[А-ЯЁ]\.\s*[А-ЯЁ]\.)(?:,\s*)?){1,}[^.\n]{0,160}\b(?:университет|институт|кафедр\w*|Россия|РФ)\b[,.\s»\"]*",
            "",
            ctx,
        ).strip()
        ctx = re.sub(r"^УДК\s*[\d.:/-]+\s*", "", ctx, flags=re.IGNORECASE).strip()
        ctx = re.sub(r"^(?:[.,:;—–\-]+\s*\d{1,3}\.?\s+|рис\.?\s*\d+\.?\s*|таблица\s*\d+\.?\s*)+", "", ctx, flags=re.IGNORECASE).strip()
        m_ann = re.match(r"^[А-ЯЁA-Z0-9\s,«»\"\-–—()/:;]{8,140}?(?=(?:Аннотация|Abstract)\s*:)", ctx)
        if m_ann:
            ctx = ctx[m_ann.end():].strip()
        ctx = re.sub(r"^(?:[А-ЯЁA-Z]{3,}[\s,:\-–—()\"«»]+){3,}(?=[А-ЯЁA-Z][а-яёa-z])", "", ctx).strip()
        from ec_core.export_control import strip_trailing_allcaps_banner
        ctx = strip_trailing_allcaps_banner(ctx)
        if len(ctx) > 220:
            ctx = ctx[:220].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
        metrics = ctx.strip()
    reason = item.get("reason") or ""
    tnved = item.get("tnved_hint") or item.get("code") or ""
    violator = item.get("violator_category") or ""
    decree_disp = f"Постановление Правительства РФ № {str(decree).strip()}" if str(decree).strip().isdigit() else str(decree)

    lines = [
        f"1. Объект экспертизы: {term}" + (f" (код ТН ВЭД: {tnved})" if tnved else "") + ".",
        f"2. Контрольный пункт перечня: {clause} ({decree_disp}).",
    ]
    if metrics and threshold and used_ctx_fallback:
        lines.append(f"3. Сравнительный анализ технических характеристик: количественные значения по порогу ({threshold}) в статье не указаны; контекст упоминания: «{metrics}».")
    elif metrics and threshold:
        lines.append(f"3. Сравнительный анализ технических характеристик: фактические параметры объекта ({metrics}) сопоставлены с нормативным пороговым значением перечня ({threshold}).")
    elif threshold:
        lines.append(f"3. Сравнительный анализ технических характеристик: нормативное пороговое значение перечня — {threshold}.")
    elif metrics:
        lines.append(f"3. Сравнительный анализ характеристик: в тексте статьи зафиксированы параметры: {metrics}.")
    else:
        lines.append("3. Сравнительный анализ технических характеристик: качественные характеристики сопоставлены с функциональным назначением по перечню.")

    if violator:
        lines.append(f"4. Модель нарушителя ФСТЭК: категория {violator}.")

    is_green = "не подпадает" in status.lower() or "не контролируется" in status.lower() or "зелен" in status.lower()
    is_red = "подпадает" in status.lower() or "контролируется" in status.lower() or "запрещен" in status.lower()

    if is_green:
        lines.append(f"5. Экспертный вывод: По результатам сравнительного анализа объект «{term}» НЕ подпадает под действие контрольного списка {clause}. Специального разрешения / лицензии ФСТЭК России на открытое опубликование не требуется (ст. 8 Федерального закона № 183-ФЗ).")
    elif is_red:
        lines.append(f"5. Экспертный вывод: Внимание! Параметры объекта «{term}» соответствуют критериям контролируемого пункта {clause}. Требуется получение заключения идентификационной экспертизы и разрешения ФСТЭК России (Федеральный закон № 183-ФЗ). " + reason)
    else:
        lines.append(f"5. Экспертный вывод: Требуется экспертная оценка комиссии по пункту {clause}. " + (reason or "Необходимо уточнить количественные технические характеристики."))

    return "\n".join(lines)


def risk_level_to_ru(risk_level: str) -> str:
    lvl = str(risk_level or "").lower().replace("ё", "е")
    if "high" in lvl or "высок" in lvl:
        return "Высокий"
    if "medium" in lvl or "средн" in lvl:
        return "Средний"
    if "low" in lvl or "низк" in lvl:
        return "Низкий"
    return risk_level or "Низкий"
