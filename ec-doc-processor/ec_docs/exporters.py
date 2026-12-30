from __future__ import annotations

import io
import os
import re
from datetime import datetime
from typing import Any, Iterable

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

try:
    import openpyxl
    OPENPYXL_OK = True
except ImportError:
    openpyxl = None
    OPENPYXL_OK = False


_CODE_RE = re.compile(r"\D+")
_STRICT_NEGATIVE_NUMBER_RE = re.compile(r"^-\d+(?:\.\d+)?$")
_EXCEL_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

_DECREE_FULL_NAMES = {
    "1299": "Указ Президента РФ № 1299 от 17.12.2011 г. (Список ДН)",
    "1288": "Указ Президента РФ № 1288 от 17.12.2011 г.",
    "1287": "Постановление Правительства РФ № 1287 от 16.07.2022 г.",
    "1286": "Указ Президента РФ № 1286 от 17.12.2011 г.",
    "1285": "Постановление Правительства РФ № 1285 от 16.07.2022 г.",
    "1284": "Указ Президента РФ № 1284 от 17.12.2011 г.",
    "1003": "Указ Президента РФ № 1003 от 20.08.2007 г.",
    "1030": "Указ Президента РФ № 1030 от 08.08.2001 г.",
}


def sanitize_excel_cell(value: Any) -> Any:
    if isinstance(value, str) and value:
        if value[0] in _EXCEL_FORMULA_PREFIXES:
            if value[0] == "-" and _STRICT_NEGATIVE_NUMBER_RE.fullmatch(value):
                return value
            return "'" + value
    return value


def clean_tnved_code(value: object) -> str:
    code = _CODE_RE.sub("", str(value or ""))
    return code if len(code) in (4, 6, 8, 10) else ""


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
        "A": "1", "B": "2", "C": "3", "D": "4", "E": "5",
        "a": "1", "b": "2", "c": "3", "d": "4", "e": "5",
    }
    sub_subcat = {
        "a": "1", "b": "2", "c": "3", "d": "4", "e": "5",
        "f": "6", "g": "7", "h": "8", "i": "9", "j": "10", "k": "11", "l": "12",
    }

    pattern = r"\b(\d+)\.([A-Ea-e])\.(\d+)(?:\.([a-zA-Z\d]+))?(?:\.([a-zA-Z\d]+))?\b"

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


def strip_trailing_allcaps_banner(text: str) -> str:
    src = str(text or "").strip()
    banner_re = re.compile(
        r"(?<=[а-яёa-z0-9.)»])\s+(?:[А-ЯЁA-Z0-9«\"\-]{1,24}\s+){2,}[А-ЯЁA-Z]{4,}(?:[\s,:\-–—()\"«»]+[А-ЯЁA-Z0-9«\"\-]{1,24})*(?=[\r\n]|$|\s+(?=[А-ЯЁA-Z][а-яёa-z]))"
    )
    for m in banner_re.finditer(src):
        seg = m.group(0).strip()
        words = re.findall(r"[А-ЯЁA-Z]{4,}", seg)
        if len(seg) >= 22 and len(words) >= 2:
            after = src[m.end() :].strip()
            if not after or m.start() >= 45:
                return src[: m.start()].rstrip(" ,;:-")
            src = (src[: m.start()].rstrip() + " " + after).strip()
            break
    return src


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
            for m in raw_metrics
            if m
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
            r"^(?:(?:[А-ЯЁ]\.\s*[А-ЯЁ]\.\s*[А-ЯЁ][а-яё-]+|[А-ЯЁ][а-яё-]+\s+[А-ЯЁ]\.\s*[А-ЯЁ]\.)(?:,\s*)?){1,}[^.\n]{0,160}\b(?:университет|институт|кафедр\w*|Россия|РФ)\b[,.\s»\"]*",
            "",
            ctx,
        ).strip()
        ctx = re.sub(r"^УДК\s*[\d.:/-]+\s*", "", ctx, flags=re.IGNORECASE).strip()
        ctx = re.sub(r"^(?:[.,:;—–\-]+\s*\d{1,3}\.?\s*|рис\.?\s*\d+\.?\s*|таблица\s*\d+\.?\s*)+", "", ctx, flags=re.IGNORECASE).strip()
        m_ann = re.match(r"^[А-ЯЁA-Z0-9\s,«»\"\-–—()/:;]{8,140}?(?=(?:Аннотация|Abstract)\s*:)", ctx)
        if m_ann:
            ctx = ctx[m_ann.end() :].strip()
        ctx = re.sub(r"^(?:[А-ЯЁA-Z]{3,}[\s,:\-–—()\"«»]+){3,}(?=[А-ЯЁA-Z][а-яёa-z])", "", ctx).strip()
        ctx = strip_trailing_allcaps_banner(ctx)
        if len(ctx) > 220:
            ctx = ctx[:220].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
        metrics = ctx.strip()
    reason = item.get("reason") or ""
    tnved = item.get("tnved_hint") or item.get("code") or ""
    violator = item.get("violator_category") or ""
    decree_disp = (
        f"Постановление Правительства РФ № {str(decree).strip()}"
        if str(decree).strip().isdigit()
        else str(decree)
    )

    lines = [
        f"1. Объект экспертизы: {term}" + (f" (код ТН ВЭД: {tnved})" if tnved else "") + ".",
        f"2. Контрольный пункт перечня: {clause} ({decree_disp}).",
    ]
    if metrics and threshold and used_ctx_fallback:
        lines.append(
            f"3. Сравнительный анализ технических характеристик: количественные значения по порогу ({threshold}) в статье не указаны; контекст упоминания: «{metrics}»."
        )
    elif metrics and threshold:
        lines.append(
            f"3. Сравнительный анализ технических характеристик: фактические параметры объекта ({metrics}) сопоставлены с нормативным пороговым значением перечня ({threshold})."
        )
    elif threshold:
        lines.append(
            f"3. Сравнительный анализ технических характеристик: нормативное пороговое значение перечня — {threshold}."
        )
    elif metrics:
        lines.append(
            f"3. Сравнительный анализ характеристик: в тексте статьи зафиксированы параметры: {metrics}."
        )
    else:
        lines.append(
            "3. Сравнительный анализ технических характеристик: качественные характеристики сопоставлены с функциональным назначением по перечню."
        )

    if violator:
        lines.append(f"4. Модель нарушителя ФСТЭК: категория {violator}.")

    is_green = "не подпадает" in status.lower() or "не контролируется" in status.lower() or "зелен" in status.lower()
    is_red = "подпадает" in status.lower() or "контролируется" in status.lower() or "запрещен" in status.lower()

    if is_green:
        lines.append(
            f"5. Экспертный вывод: По результатам сравнительного анализа объект «{term}» НЕ подпадает под действие контрольного списка {clause}. Специального разрешения / лицензии ФСТЭК России на открытое опубликование не требуется (ст. 8 Федерального закона № 183-ФЗ)."
        )
    elif is_red:
        lines.append(
            f"5. Экспертный вывод: Внимание! Параметры объекта «{term}» соответствуют критериям контролируемого пункта {clause}. Требуется получение заключения идентификационной экспертизы и разрешения ФСТЭК России (Федеральный закон № 183-ФЗ). "
            + reason
        )
    else:
        lines.append(
            f"5. Экспертный вывод: Требуется экспертная оценка комиссии по пункту {clause}. "
            + (reason or "Необходимо уточнить количественные технические характеристики.")
        )

    return "\n".join(lines)


def inst_genitive(institution: str) -> str:
    inst = (institution or "").strip()
    if not inst:
        return "института"
    if inst.lower().startswith("институт "):
        return f"института {inst[len('институт '):].lower()}"
    return inst.lower()


def director_title_for_inst(institution: str) -> str:
    return f"директор {inst_genitive(institution)}"


def format_experts_as_members(experts: Any) -> list[str]:
    out: list[str] = []
    if not isinstance(experts, list):
        return out
    for e in experts:
        if isinstance(e, dict):
            fio = str(e.get("fio") or e.get("name") or "").strip()
            pos = str(e.get("position") or e.get("role") or "").strip()
            if fio:
                out.append(f"{fio} — {pos}" if pos else fio)
    return out


def _set_cell_bg(cell: Any, color: str) -> None:
    cell._tc.get_or_add_tcPr().append(
        parse_xml(f'<w:shd xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" w:fill="{color}"/>')
    )


def _add_hyperlink(paragraph: Any, text: str, url: str) -> None:
    part = paragraph.part
    r_id = part.relate_to(url, RT.HYPERLINK, is_external=True)
    hyperlink = parse_xml(
        f'<w:hyperlink xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" r:id="{r_id}" '
        f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/>'
    )
    run = parse_xml(
        '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:rPr><w:color w:val="1976D2"/><w:u w:val="single"/></w:rPr><w:t></w:t></w:r>'
    )
    run.find(qn("w:t")).text = text
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def resolve_template_path(base_dir: str | None = None) -> str:
    pkg_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    search_dirs: list[str] = []
    if base_dir:
        search_dirs.extend([os.path.join(base_dir, "data"), base_dir])
    env_dir = (os.environ.get("EC_POLICY_DATA_DIR") or "").strip()
    if env_dir:
        search_dirs.extend([env_dir, os.path.join(env_dir, "data")])
    sibling_policy_data = os.path.normpath(os.path.join(pkg_root, "..", "ec-policy-data", "data"))
    search_dirs.extend(
        [
            sibling_policy_data,
            os.path.join(pkg_root, "data"),
            pkg_root,
            "data",
            ".",
        ]
    )

    preferred_names = ("template_unified.xlsx", "template_unified.xlsx")
    for sdir in search_dirs:
        for fname in preferred_names:
            cand = os.path.join(sdir, fname)
            if os.path.exists(cand):
                return cand

    for sdir in search_dirs:
        if os.path.isdir(sdir):
            for f in os.listdir(sdir):
                if f.endswith(".xlsx") and not f.startswith("~$"):
                    fl = f.lower()
                    if "един" in fl or "шаблон" in fl or "template" in fl or "экивоо" in fl:
                        return os.path.join(sdir, f)

    for sdir in search_dirs:
        if os.path.isdir(sdir):
            for f in os.listdir(sdir):
                if f.endswith(".xlsx") and not f.startswith("~$"):
                    return os.path.join(sdir, f)

    return os.path.join(pkg_root, "data", "template_unified.xlsx")


def render_report_docx(data: dict[str, Any]) -> bytes:
    clean_doc_title = re.sub(r"\s+", " ", str(data.get("title") or "Отчет")).strip()
    doc = Document()
    doc.add_heading(clean_doc_title, 0)
    raw_authors = data.get("authors")
    if raw_authors:
        authors_str = ", ".join(raw_authors) if isinstance(raw_authors, list) else str(raw_authors).strip()
        if authors_str:
            p_auth = doc.add_paragraph()
            r_auth_title = p_auth.add_run("Авторы: ")
            r_auth_title.bold = True
            p_auth.add_run(authors_str)
    inst_affil = (data.get("institution") or data.get("affiliation") or "").strip()
    if inst_affil:
        p_aff = doc.add_paragraph()
        r_aff_title = p_aff.add_run("Организация: ")
        r_aff_title.bold = True
        p_aff.add_run(inst_affil)
    comm_order = data.get("commission_order")
    comm_members = data.get("commission_members")
    if not comm_members and data.get("experts"):
        comm_members = format_experts_as_members(data.get("experts"))
    comm_leader = (data.get("expert_group_leader") or "").strip()
    if comm_order or comm_members or comm_leader:
        p_c = doc.add_paragraph()
        r_c_title = p_c.add_run("Комиссия ЭК: ")
        r_c_title.bold = True
        comm_parts = []
        if comm_order:
            comm_parts.append(f"Основание: {comm_order}")
        if comm_leader:
            comm_parts.append(f"Руководитель ЭГ: {comm_leader}")
        if comm_members:
            m_str = ", ".join(comm_members) if isinstance(comm_members, list) else str(comm_members)
            comm_parts.append(f"Состав: {m_str}")
        p_c.add_run("; ".join(comm_parts))
    custom_rec = (data.get("expert_recommendation") or "").strip()
    if custom_rec:
        p_rec = doc.add_paragraph()
        r_rec = p_rec.add_run("Особое мнение эксперта: ")
        r_rec.bold = True
        p_rec.add_run(custom_rec)
    merged_kws = []
    seen_kws = set()
    for _k in list(data.get("article_keywords") or []) + list(data.get("keywords") or []):
        _ks = str(_k or "").strip()
        if _ks and _ks.casefold() not in seen_kws:
            seen_kws.add(_ks.casefold())
            merged_kws.append(_ks)
    doc.add_heading("Ключевые слова:", level=1)
    doc.add_paragraph(", ".join(merged_kws))

    codes = selected_codes(data.get("tn_ved_codes", []))
    if codes:
        doc.add_heading("Коды ТН ВЭД:", level=1)
        t = doc.add_table(rows=1, cols=3)
        t.style = "Table Grid"
        h = t.rows[0].cells
        h[0].text = "Код"
        h[1].text = "Упоминаний"
        h[2].text = "Описание"
        for i in codes:
            r = t.add_row().cells
            code = re.sub(r"[\s.]", "", str(i.get("code", ""))).strip()
            mentions = i.get("mentions_count", 0)
            desc = i.get("description", "")
            code_p = r[0].paragraphs[0]
            if code:
                _add_hyperlink(code_p, code, f"https://www.alta.ru/tnved/code/{code}/")
            r[1].text = str(mentions)
            r[2].text = desc

    topics = data.get("verified_topics", [])
    if topics:
        doc.add_heading("Проверяемые темы:", level=1)
        t = doc.add_table(rows=1, cols=3)
        t.style = "Table Grid"
        h = t.rows[0].cells
        h[0].text = "Тема"
        h[1].text = "Кол-во"
        h[2].text = "Примеры упоминаний"
        for i in topics:
            r = t.add_row().cells
            r[0].text = i.get("topic", "")
            r[1].text = str(i.get("count", 0))
            r[2].text = ", ".join(i.get("mentions", []))

    locs = data.get("locations", [])
    if locs:
        doc.add_heading("Местоположение / Объекты:", level=1)
        t = doc.add_table(rows=1, cols=1)
        t.style = "Table Grid"
        t.rows[0].cells[0].text = "Наименование / Адрес"
        for i in locs:
            r = t.add_row().cells
            r[0].text = i.get("name", "")
            _set_cell_bg(r[0], "FFEBEE")

    undesirable = data.get("undesirable_orgs", [])
    if undesirable:
        doc.add_heading("Нежелательные организации:", level=1)
        t = doc.add_table(rows=1, cols=2)
        t.style = "Table Grid"
        h = t.rows[0].cells
        h[0].text = "Организация"
        h[1].text = "Статус"
        for i in undesirable:
            r = t.add_row().cells
            r[0].text = i.get("name", "")
            r[1].text = "НЕЖЕЛАТЕЛЬНАЯ"
            _set_cell_bg(r[0], "FFCDD2")
            _set_cell_bg(r[1], "FFCDD2")

    foreign_agents = data.get("foreign_agents", [])
    if foreign_agents:
        doc.add_heading("Иноагенты:", level=1)
        t = doc.add_table(rows=1, cols=2)
        t.style = "Table Grid"
        h = t.rows[0].cells
        h[0].text = "Упоминание"
        h[1].text = "Источник проверки"
        for item in foreign_agents:
            r = t.add_row().cells
            r[0].text = item.get("name", "")
            r[1].text = item.get("source", "локальный реестр")

    fstec = data.get("fstec_analysis", [])
    if fstec:
        doc.add_heading("Экспертиза ФСТЭК:", level=1)
        doc.add_paragraph(f"Риск: {data.get('risk_level', 'Низкий')}")
        t = doc.add_table(rows=1, cols=4)
        t.style = "Table Grid"
        h = t.rows[0].cells
        h[0].text = "Объект"
        h[1].text = "Статус"
        h[2].text = "Обоснование"
        h[3].text = "Пункт"
        for i in fstec:
            r = t.add_row().cells
            r[0].text = i.get("term", "")
            r[1].text = i.get("status", "")
            r[2].text = i.get("reason", "")
            r[3].text = i.get("clause", "")
            st = r[1].text.lower()
            clr = "E8F5E9"
            if "контр" in st and "не" not in st:
                clr = "FFEBEE"
            elif "уточн" in st:
                clr = "FFF3E0"
            for c in r:
                _set_cell_bg(c, clr)

    export_control = data.get("export_control", [])
    if export_control:
        doc.add_heading("Экспортный контроль (Двойное назначение):", level=1)
        t = doc.add_table(rows=1, cols=5)
        t.style = "Table Grid"
        h = t.rows[0].cells
        h[0].text = "Объект / Термин"
        h[1].text = "Статус"
        h[2].text = "Раздел / Списки"
        h[3].text = "Параметры и рекомендации"
        h[4].text = "ТН ВЭД"
        for i in export_control:
            r = t.add_row().cells
            r[0].text = i.get("term", "")
            r[1].text = i.get("status", "")
            r[2].text = i.get("clause", "")
            rec = i.get("recommendation", "")
            param = i.get("parameter_match", "")
            if param:
                rec += f"\nПараметры: {param}"
            r[3].text = rec
            r[4].text = i.get("tnved_code") or i.get("tn_ved") or i.get("tnved_hint") or ""

            st = r[1].text.lower()
            clr = "E8F5E9"
            if "контр" in st and "не" not in st and "вероят" not in st:
                clr = "FFEBEE"
            elif "вероят" in st:
                clr = "FFF3E0"
            elif "уточн" in st:
                clr = "FFFDE7"
            for c in r:
                _set_cell_bg(c, clr)

    f = io.BytesIO()
    doc.save(f)
    return f.getvalue()


def render_voo_docx(data: dict[str, Any]) -> tuple[bytes, str]:
    title = (data.get("title") or "Без названия").strip()
    raw_authors = data.get("authors")
    if isinstance(raw_authors, list):
        authors = ", ".join(str(a) for a in raw_authors if a)
    else:
        authors = str(raw_authors or "Автор не указан").strip()
    full_text = data.get("full_text_original") or ""
    institution = (data.get("institution") or "Институт энергетики и автоматизированных систем").strip()
    director = (data.get("director") or "А.В. Варганов").strip()
    director_title = (data.get("director_title") or director_title_for_inst(institution)).strip()
    commission_order = (data.get("commission_order") or "приказом ректора № 105/ОД от 15.02.2024 г.").strip()
    commission_order = re.sub(r"^приказ(?=\s|№)", "приказа", commission_order, flags=re.IGNORECASE)
    commission_members = data.get("commission_members") or []
    if isinstance(commission_members, str):
        commission_members = [line.strip() for line in commission_members.splitlines() if line.strip()]
    if not commission_members and data.get("experts"):
        commission_members = format_experts_as_members(data.get("experts"))

    expert_leader = (
        data.get("expert_group_leader")
        or (commission_members[0] if commission_members else "Руководитель экспертной группы")
    ).strip()
    if commission_members:
        leader_fio = expert_leader.split("—")[0].split(",")[0].strip()
        if expert_leader in commission_members:
            experts_list = [m for m in commission_members if m != expert_leader]
        else:
            experts_list = [m for m in commission_members if m.split("—")[0].split(",")[0].strip() != leader_fio]
    else:
        experts_list = []

    pub_details = (data.get("publication_details") or "").strip()
    if not pub_details:
        for line in full_text.splitlines()[:50]:
            stripped = line.strip()
            low_l = stripped.lower()
            if any(hdr in low_l for hdr in ("список литературы", "библиографический список", "литература:", "references")):
                break
            if "//" in stripped or re.match(r"^\s*(?:\[\d+\]|\d{1,3}[\.\)])\s+[А-ЯЁA-Z]", stripped):
                continue
            if any(w in low_l for w in ("conference", "journal", "сборник", "вестник", "известия")):
                pub_details = stripped
                break
    if not pub_details:
        pub_details = "в открытой печати / научно-техническом сборнике"

    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(0.8)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(0.8)

    p_stamp = doc.add_paragraph()
    p_stamp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = p_stamp.add_run("УТВЕРЖДАЮ\n")
    r.bold = True
    p_stamp.add_run(
        f"{director_title.capitalize()}\nОрганизация\n\n_________________ / {director} /\n«___» ____________ 2026 г.\n"
    )

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_t = p_title.add_run("ЗАКЛЮЧЕНИЕ\nО ВОЗМОЖНОСТИ ОТКРЫТОГО ОПУБЛИКОВАНИЯ\n(АКТ ЭКСПЕРТИЗЫ)")
    r_t.bold = True
    r_t.font.size = Pt(13)

    p_comm = doc.add_paragraph()
    p_comm.paragraph_format.first_line_indent = Inches(0.4)
    p_comm.paragraph_format.line_spacing = 1.15
    p_comm.add_run(f"Экспертная комиссия {inst_genitive(institution)} Организация в составе:\n")
    p_comm.add_run(f"Руководитель экспертной группы: {expert_leader}\n")
    for idx, exp in enumerate(experts_list, start=1):
        p_comm.add_run(f"Член экспертной группы {idx}: {exp}\n")
    p_comm.add_run(f"действующая на основании {commission_order}, рассмотрела представленные материалы:\n")

    p_mat = doc.add_paragraph()
    p_mat.paragraph_format.first_line_indent = Inches(0.4)
    r_mat = p_mat.add_run(f"«{title}»\n")
    r_mat.bold = True
    p_mat.add_run(f"Автор(ы): {authors}\n")
    p_mat.add_run(f"Место предполагаемой публикации / доклада: {pub_details}.\n")
    p_mat.add_run("и подтверждает отсутствие сведений, составляющих государственную тайну, а также сведений конфиденциального характера.")

    p_law = doc.add_paragraph()
    p_law.paragraph_format.first_line_indent = Inches(0.4)
    p_law.paragraph_format.line_spacing = 1.15
    p_law.add_run(
        "Экспертиза проведена в соответствии с Законом РФ «О государственной тайне», "
        "Перечнем сведений, отнесенных к государственной тайне (утв. Указом Президента РФ от 30 ноября 1995 г. № 1203), "
        "и локальными нормативными актами университета. Комиссия установила, что:\n"
    )
    p_law.add_run("1. Сведения, содержащиеся в публикации, не подпадают под действие Перечня сведений Организация.\n")
    p_law.add_run("2. В материалах отсутствуют сведения о результатах НИОКР, подлежащих правовой охране, либо они уже защищены (ст. 5 Закона о коммерческой тайне).\n")
    p_law.add_run("3. Информация не содержит сведений об объектах военного или двойного назначения, подлежащих экспортному контролю по Указу № 1203, и не подпадает под специальные ограничения.\n")
    p_law.add_run("4. Публикуемые материалы не наносят ущерба безопасности РФ и ее внешнеэкономическим интересам (в т.ч. в сфере экспортного контроля (ФЗ-183), военно-технического сотрудничества).\n")
    p_law.add_run("5. В публикации соблюдены авторские права и требования к использованию результатов интеллектуальной деятельности (ст. ст. 1284, 1285, 1286, 1287, 1288, 1299 ГК РФ).\n")

    p_verdict = doc.add_paragraph()
    p_verdict.paragraph_format.first_line_indent = Inches(0.4)
    r_v = p_verdict.add_run("ЗАКЛЮЧЕНИЕ:\n")
    r_v.bold = True
    pub_phrase = pub_details if re.match(r"^(?:в|во|на)\s+", pub_details, re.IGNORECASE) else f"в {pub_details}"
    p_verdict.add_run(
        f"Материалы «{title}» (авторы: {authors}) могут быть опубликованы в открытой печати, в том числе размещены "
        f"в открытом доступе и представлены {pub_phrase}."
    )
    custom_rec = (data.get("expert_recommendation") or "").strip()
    if custom_rec:
        p_rec_voo = doc.add_paragraph()
        p_rec_voo.paragraph_format.first_line_indent = Inches(0.4)
        r_rv = p_rec_voo.add_run("Особое мнение / комментарий эксперта: ")
        r_rv.bold = True
        p_rec_voo.add_run(custom_rec)

    p_sig = doc.add_paragraph()
    p_sig.paragraph_format.line_spacing = 1.3
    p_sig.add_run(f"\nРуководитель экспертной группы: _________________ / {expert_leader} /\n\n")
    p_sig.add_run("Члены экспертной группы:\n")
    for exp in experts_list:
        p_sig.add_run(f"_________________ / {exp} /\n")

    f = io.BytesIO()
    doc.save(f)
    safe_name = re.sub(r'[\\/:*?"<>|\n\r\t]', "", title).strip()
    safe_name = re.sub(r"\s+", " ", safe_name)[:60] or "заключение"
    return f.getvalue(), f"Акт_ВОО_{safe_name}.docx"


def render_fstec_check_docx(data: dict[str, Any], evidence_entries: list[dict[str, Any]]) -> bytes:
    fstec = data.get("fstec_analysis", [])
    title = data.get("title", "ФСТЭК проверка")
    risk = data.get("risk_level", "Низкий")

    doc = Document()
    doc.add_heading("ФСТЭК проверка", 0)
    doc.add_paragraph(f"Документ: {title}")
    doc.add_paragraph(f"Риск: {risk}")

    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    hdr = table.rows[0].cells
    hdr[0].text = "Объект"
    hdr[1].text = "Статус"
    hdr[2].text = "Обоснование"
    hdr[3].text = "Пункт"

    for item in fstec:
        row = table.add_row().cells
        row[0].text = item.get("term", "")
        row[1].text = item.get("status", "")
        row[2].text = item.get("reason", "")
        row[3].text = item.get("clause", "")

        st = (row[1].text or "").lower()
        color = "E8F5E9"
        if "контр" in st and "не" not in st:
            color = "FFEBEE"
        elif "уточн" in st:
            color = "FFF3E0"
        for cell in row:
            _set_cell_bg(cell, color)

    doc.add_page_break()
    doc.add_heading("Вырезки из Приказа ФСТЭК №17", level=1)
    if not evidence_entries:
        doc.add_paragraph("Вырезки по пунктам не найдены.")
    else:
        for ev in evidence_entries:
            doc.add_heading(ev["clause"], level=2)
            doc.add_paragraph(ev["excerpt"] or "Фрагмент не найден в тексте приказа.")

    f = io.BytesIO()
    doc.save(f)
    return f.getvalue()


def render_excel_conclusion(data: dict[str, Any], *, base_dir: str | None = None) -> tuple[bytes, str]:
    if not OPENPYXL_OK or openpyxl is None:
        raise RuntimeError("Библиотека openpyxl не установлена")

    full_title = re.sub(r"\s+", " ", str(data.get("title") or "Научная статья")).strip()
    institution = (data.get("institution") or "Институт энергетики и автоматизированных систем").strip()
    director = (data.get("director") or "А.В. Варганов").strip()
    director_title = (data.get("director_title") or director_title_for_inst(institution)).strip()
    publication_mode = (data.get("publication_mode") or "открытое опубликование").strip()
    pub_details = (data.get("publication_details") or "опубликование статьи в сборнике трудов конференции в 2026 г.").strip()
    page_count = data.get("page_count") or 4
    cat_code = (data.get("cat_code") or "ХО,01 / БО,02 / ЯО,03 / РО,04 / ДН,05 / ИС,06").strip()

    raw_authors = data.get("authors")
    if isinstance(raw_authors, list):
        author_list = [str(a).strip() for a in raw_authors if str(a).strip()]
    elif isinstance(raw_authors, str) and raw_authors.strip():
        author_list = [a.strip() for a in re.split(r"[;,\n]", raw_authors) if a.strip()]
    else:
        author_list = ["Автор не указан"]

    mgtu_authors: list[str] = []
    non_mgtu_authors: list[str] = []

    passed_mgtu = data.get("mgtu_authors")
    passed_non_mgtu = data.get("non_mgtu_authors")
    if passed_mgtu or passed_non_mgtu:
        if isinstance(passed_mgtu, list):
            mgtu_authors = [str(a).strip() for a in passed_mgtu if str(a).strip()]
        elif isinstance(passed_mgtu, str) and passed_mgtu.strip():
            mgtu_authors = [a.strip() for a in re.split(r"[;,\n]", passed_mgtu) if a.strip()]
        if isinstance(passed_non_mgtu, list):
            non_mgtu_authors = [str(a).strip() for a in passed_non_mgtu if str(a).strip()]
        elif isinstance(passed_non_mgtu, str) and passed_non_mgtu.strip():
            non_mgtu_authors = [a.strip() for a in re.split(r"[;,\n]", passed_non_mgtu) if a.strip()]

    if not mgtu_authors and not non_mgtu_authors:
        for auth in author_list:
            auth_lower = auth.lower()
            if any(w in auth_lower for w in ("ммк", "оао", "пао", "институт проблем", "цэтл", "сторонн", "нан ", "бишкек", "кыргыз", "кгту", "институт машин")):
                non_mgtu_authors.append(auth)
            else:
                mgtu_authors.append(auth)
    if not mgtu_authors and author_list:
        mgtu_authors = author_list

    mgtu_authors_str = ", ".join(mgtu_authors)
    non_mgtu_authors_str = ", ".join(non_mgtu_authors) if non_mgtu_authors else ""

    experts_struct: list[tuple[str, str]] = []
    if isinstance(data.get("experts"), list) and data["experts"]:
        for e in data["experts"]:
            if isinstance(e, dict):
                fio = e.get("fio") or e.get("name") or ""
                pos = e.get("position") or e.get("role") or ""
                if fio:
                    experts_struct.append((fio, pos))
    elif isinstance(data.get("commission"), list) and data["commission"]:
        for c in data["commission"]:
            if isinstance(c, dict):
                name = c.get("name") or ""
                role = c.get("role") or ""
                if name:
                    experts_struct.append((name, role))
            elif isinstance(c, str):
                parts = [p.strip() for p in c.split(",", 1)]
                fio = parts[0]
                pos = parts[1] if len(parts) > 1 else "член комиссии"
                experts_struct.append((fio, pos))
    elif data.get("commission_members"):
        cm_raw = data.get("commission_members")
        cm_list = [line.strip() for line in cm_raw.splitlines() if line.strip()] if isinstance(cm_raw, str) else list(cm_raw)
        for c in cm_list:
            s = str(c or "").strip()
            if not s:
                continue
            if "—" in s:
                fio, pos = [p.strip() for p in s.split("—", 1)]
            elif "," in s:
                fio, pos = [p.strip() for p in s.split(",", 1)]
            else:
                fio, pos = s, "член комиссии"
            experts_struct.append((fio, pos))

    real_expert_count = len(experts_struct)
    while len(experts_struct) < 3:
        experts_struct.append(("", ""))

    expert_leader = (
        data.get("expert_group_leader")
        or (experts_struct[0][0] if experts_struct else "Руководитель экспертной группы")
    ).strip()

    tn_items = [t for t in (data.get("tn_ved_codes") or []) if isinstance(t, dict) and t.get("selected", True)]
    tn_codes = [str(t.get("code", "")).strip() for t in tn_items if str(t.get("code", "")).strip()]
    tn_descs = [str(t.get("description", "")).strip() for t in tn_items if str(t.get("description", "")).strip()]

    clean_descs = []
    for d in tn_descs:
        d_clean = re.sub(r"^[\d\s—\-]+", "", d).strip()
        clean_descs.append(d_clean if d_clean else d)

    tn_codes_str = "\n".join(dict.fromkeys(tn_codes)) if tn_codes else "нет"
    tn_descs_str = "\n".join(dict.fromkeys(clean_descs)) if clean_descs else "нет"

    selected_control = [itm for itm in (data.get("export_control") or []) if isinstance(itm, dict)]
    comparison = "\n\n".join(comparison_text(item) for item in selected_control) if selected_control else ""

    has_controlled = any(
        "контрол" in str(itm.get("status", "")).lower() and "не контрол" not in str(itm.get("status", "")).lower()
        for itm in selected_control
    )
    has_clarification = any("уточн" in str(itm.get("status", "")).lower() for itm in selected_control)

    clauses = [
        convert_latin_to_russian_clause(itm.get("clause", ""), itm.get("decree", ""))
        for itm in selected_control
        if itm.get("clause")
    ]
    clause_str = ", ".join(dict.fromkeys(clauses)) if clauses else "нет"

    master_template = resolve_template_path(base_dir=base_dir)
    wb = openpyxl.load_workbook(master_template, data_only=False)

    def safe_write(ws: Any, coordinate_or_row: Any, col_or_none: Any, value: Any) -> None:
        if isinstance(value, (list, tuple, set)):
            value = ", ".join(str(v) for v in value if v is not None)
        elif value is not None and not isinstance(value, (int, float, bool, str)):
            value = str(value)
        value = sanitize_excel_cell(value)
        cell = ws[coordinate_or_row] if isinstance(coordinate_or_row, str) else ws.cell(row=coordinate_or_row, column=col_or_none)
        for merged in ws.merged_cells.ranges:
            if cell.coordinate in merged:
                cell = ws.cell(row=merged.min_row, column=merged.min_col)
                break
        cell.value = value

    menu_name = "МЕНЮ_ввода_данных"
    if menu_name in wb.sheetnames:
        menu = wb[menu_name]
        safe_write(menu, "C7", None, full_title)
        safe_write(menu, "C21", None, mgtu_authors_str)
        safe_write(menu, "D16", None, non_mgtu_authors_str if non_mgtu_authors_str else "")
        safe_write(menu, "H25", None, int(page_count) if str(page_count).isdigit() else page_count)
        safe_write(menu, "C30", None, ":Руководитель - эксперт " if real_expert_count <= 1 else ":Экспертная комиссия в составе")
        safe_write(menu, "B40", None, director)
        safe_write(menu, "B41", None, director)
        safe_write(menu, "B43", None, director_title)
        safe_write(menu, "B44", None, director_title)
        safe_write(menu, "G44", None, experts_struct[0][0])
        safe_write(menu, "I44", None, experts_struct[0][1])
        safe_write(menu, "G55", None, experts_struct[1][0])
        safe_write(menu, "I55", None, experts_struct[1][1])
        safe_write(menu, "G61", None, experts_struct[2][0])
        safe_write(menu, "I61", None, experts_struct[2][1])
        safe_write(menu, "C72", None, pub_details)
        safe_write(menu, "C164", None, cat_code)
        leader_val = expert_leader or experts_struct[0][0]
        leader_short = leader_val.split("—")[0].split(",")[0].strip()
        other_exp_fios = [
            fio
            for fio, _ in experts_struct
            if fio and fio != leader_val and fio.split("—")[0].split(",")[0].strip() != leader_short
        ]
        safe_write(menu, "G180", None, leader_val)
        safe_write(menu, "G182", None, other_exp_fios[0] if len(other_exp_fios) > 0 else "")
        safe_write(menu, "G184", None, other_exp_fios[1] if len(other_exp_fios) > 1 else "")
        safe_write(menu, "G192", None, director)

    voo_name = "Закл._о_возм._ОО"
    if voo_name in wb.sheetnames:
        voo_ws = wb[voo_name]
        safe_write(voo_ws, "B17", None, full_title)
        safe_write(voo_ws, "B20", None, ", ".join(author_list))
        _today_str = datetime.now().strftime("%d.%m.%Y")
        safe_write(voo_ws, "B33", None, f"в период  с {_today_str} г. по {_today_str} г. проведена экспертиза материалов:")
        safe_write(voo_ws, "B35", None, full_title)

    id_name = "Идент._закл."
    izek_code = str(data.get("izek_code") or "").strip()
    if not izek_code:
        inst_l = institution.lower()
        if "металлург" in inst_l or "иммм" in inst_l or "иммим" in inst_l:
            izek_code = "16"
        elif "энергет" in inst_l or "иэиас" in inst_l:
            izek_code = "15"
        elif "горн" in inst_l or "игдит" in inst_l:
            izek_code = "17"
        elif "строит" in inst_l or "исаии" in inst_l:
            izek_code = "18"
        elif "естеств" in inst_l or "иеис" in inst_l:
            izek_code = "19"
        elif "гуманит" in inst_l or "иго" in inst_l:
            izek_code = "20"
        else:
            izek_code = "16"

    if id_name in wb.sheetnames:
        id_ws = wb[id_name]
        safe_write(id_ws, "B12", None, institution)
        safe_write(id_ws, "G16", None, full_title)
        safe_write(id_ws, "G17", None, ", ".join(author_list))
        safe_write(id_ws, "G19", None, int(page_count) if str(page_count).isdigit() else page_count)
        safe_write(id_ws, "G7", None, int(izek_code) if izek_code.isdigit() else izek_code)
        safe_write(id_ws, "B36", None, tn_descs_str)
        safe_write(id_ws, "J36", None, tn_codes_str)
        safe_write(id_ws, "B40", None, tn_codes_str if tn_codes_str else "нет")
        safe_write(id_ws, "G40", None, clause_str if clause_str else "нет")
        decree_refs = []
        seen_dec_keys = set()
        for item in selected_control:
            raw_dec = str(item.get("decree") or "").strip()
            if not raw_dec:
                continue
            dec_digits = re.sub(r"\D", "", raw_dec)
            dec_key = dec_digits or raw_dec
            if dec_key in seen_dec_keys:
                continue
            seen_dec_keys.add(dec_key)
            decree_refs.append(_DECREE_FULL_NAMES.get(dec_digits, raw_dec))
        decree_ref = "; ".join(decree_refs) if decree_refs else _DECREE_FULL_NAMES["1299"]
        safe_write(id_ws, "B41", None, f"6.1.4. Результаты сравнительного анализа ({decree_ref}):")
        safe_write(id_ws, "B42", None, comparison if comparison else "Пунктов для сравнительного анализа не найдено")
        safe_write(id_ws, "B44", None, "Соответствует" if has_controlled else ("Требует уточнения" if has_clarification else "нет"))
        safe_write(
            id_ws,
            "B46",
            None,
            (
                "Соответствует контролируемым товарам (технологиям)"
                if has_controlled
                else (
                    "Требует дополнительной идентификации параметров комиссией"
                    if has_clarification
                    else "Не соответствует контролируемым товарам (технологиям)"
                )
            ),
        )

    exp_name = "Эксп._закл."
    if exp_name in wb.sheetnames:
        exp_ws = wb[exp_name]
        _iz_val = int(izek_code) if str(izek_code).isdigit() else izek_code
        safe_write(exp_ws, "H16", None, _iz_val)
        safe_write(exp_ws, "F35", None, _iz_val)
        if has_controlled:
            safe_write(
                exp_ws,
                "B39",
                None,
                "а) в научно-технических материалах содержатся сведения, подпадающие под действие списков контролируемых товаров и технологий, утвержденных Постановлениями Правительства РФ; ",
            )
            safe_write(exp_ws, "G46", None, "действуют")
        elif has_clarification:
            safe_write(
                exp_ws,
                "B39",
                None,
                "а) в научно-технических материалах содержатся сведения о потенциально контролируемых объектах, требующих дополнительной идентификационной экспертизы по спискам контролируемых товаров и технологий, утвержденным Постановлениями Правительства РФ; ",
            )
            safe_write(exp_ws, "G46", None, "могут действовать")
        for coord in ("L62", "L65", "L68", "L72"):
            if "#REF!" in str(exp_ws[coord].value or ""):
                safe_write(exp_ws, coord, None, "")

    expected_sheets = ["МЕНЮ_ввода_данных", "Закл._о_возм._ОО", "Идент._закл.", "Эксп._закл."]
    for s in list(wb.sheetnames):
        if s not in expected_sheets:
            del wb[s]

    try:
        wb.calculation.fullCalcOnLoad = True
    except Exception:
        pass

    buf = io.BytesIO()
    wb.save(buf)

    safe_title = "".join(c for c in full_title if c.isalnum() or c in (" ", "_", "-")).strip()
    safe_title = re.sub(r"\s+", "_", safe_title)[:60]
    download_name = f"Заключение_ЭК_ВОО_{safe_title}.xlsx" if safe_title else "Заключение_ЭК_ВОО.xlsx"
    return buf.getvalue(), download_name
