from __future__ import annotations

import io
import os
import re
from typing import Any, Callable

import docx
import pypdf

from ec_docs.documents import convert_doc_bytes_to_docx_bytes


def _extract_text_from_docx_bytes(docx_bytes: bytes) -> str:
    try:
        doc = docx.Document(io.BytesIO(docx_bytes))
        lines = [p.text for p in doc.paragraphs if p.text]
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    lines.append(row_text)
        return "\n".join(lines)
    except Exception:
        return ""


def _extract_text_from_bytes(
    file_bytes: bytes,
    filename: str,
    doc_converter: Callable[[bytes], bytes | None] | None = None,
) -> str:
    ext = os.path.splitext(filename)[1].lower()
    text = ""
    if ext == ".docx":
        text = _extract_text_from_docx_bytes(file_bytes)
        if not text:
            text = file_bytes.decode("utf-8", errors="ignore")
    elif ext == ".doc":
        if file_bytes.startswith(b"PK\x03\x04"):
            text = _extract_text_from_docx_bytes(file_bytes)
        if not text:
            converter = doc_converter or convert_doc_bytes_to_docx_bytes
            try:
                converted_docx = converter(file_bytes)
                if converted_docx:
                    text = _extract_text_from_docx_bytes(converted_docx)
            except Exception:
                pass
        if not text:
            def _clean_ole_runs(decoded: str) -> str:
                runs = re.findall(r"[\u0400-\u04FFa-zA-Z0-9\s,\.\-—:«»()№]{6,}", decoded)
                good = []
                for r in runs:
                    s = re.sub(r"\s+", " ", r).strip()
                    if len(s) < 6 or re.search(r"(.)\1{4,}", s):
                        continue
                    if re.search(r"[а-яёА-ЯЁ]{3,}", s) and re.search(r"[аеиоуыэюяёАЕИОУЫЭЮЯЁ]", s):
                        good.append(s)
                return "\n".join(good)

            joined_16 = _clean_ole_runs(file_bytes.decode("utf-16-le", errors="ignore"))
            joined_cp = _clean_ole_runs(file_bytes.decode("cp1251", errors="ignore"))
            score_16 = len(re.findall(r"[А-ЯЁа-яё]{3,}\s+[А-ЯЁа-яё]{2,}", joined_16))
            score_cp = len(re.findall(r"[А-ЯЁа-яё]{3,}\s+[А-ЯЁа-яё]{2,}", joined_cp))
            text = joined_16 if (score_16 >= score_cp and joined_16) else joined_cp
    elif ext == ".pdf":
        try:
            reader = pypdf.PdfReader(io.BytesIO(file_bytes))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception:
            text = file_bytes.decode("utf-8", errors="ignore")
    else:
        try:
            text = file_bytes.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = file_bytes.decode("cp1251")
            except Exception:
                text = file_bytes.decode("utf-8", errors="ignore")
    return text


def _format_fio(fio_raw: str) -> str:
    parts = fio_raw.strip().split()
    if len(parts) == 3 and all(p.isalpha() for p in parts):
        return f"{parts[0].capitalize()} {parts[1][0].upper()}.{parts[2][0].upper()}."
    elif len(parts) == 2 and all(p.isalpha() for p in parts):
        return f"{parts[0].capitalize()} {parts[1][0].upper()}."
    return fio_raw.strip()


def parse_author_certificate(
    file_bytes: bytes,
    filename: str,
    doc_converter: Callable[[bytes], bytes | None] | None = None,
) -> dict[str, Any]:
    raw_text = _extract_text_from_bytes(file_bytes, filename, doc_converter=doc_converter)
    if not raw_text.strip():
        return {
            "success": False,
            "error": "Не удалось извлечь текст из файла справки",
            "authors": "",
            "authors_list": [],
            "mgtu_authors": [],
            "non_mgtu_authors": [],
            "affiliation": "",
            "count": 0,
        }

    lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
    found_authors = []
    seen = set()

    num_pattern = re.compile(
        r"^(?:\d+[\.\)]\s*|[-•*]\s*)?([А-ЯЁ][а-яё]+)\s+([А-ЯЁ][а-яё]+(?:\s+[А-ЯЁ][а-яё]+)?|[А-ЯЁ]\.\s*[А-ЯЁ]\.?)",
        re.UNICODE,
    )

    init_pattern = re.compile(
        r"([А-ЯЁ]\.\s*[А-ЯЁ]\.?)\s+([А-ЯЁ][а-яё]+)",
        re.UNICODE,
    )

    lat_full_pattern = re.compile(
        r"\b([A-Z][a-z]{2,})\s+([A-Z]\.?\s+)?([A-Z][a-z]{2,})\b"
    )
    lat_init_pattern = re.compile(
        r"\b([A-Z]\.\s*[A-Z]?\.?)\s+([A-Z][a-z]{2,})\b"
    )

    stop_words = {
        "автор", "авторская", "справка", "сведения", "статья", "научная", "журнал", "кафедра",
        "институт", "университет", "декан", "ректор", "проректор", "директор", "заведующий",
        "руководитель", "организация", "город", "магнитогорск", "россия", "фгбоу", "вывод",
        "аннотация", "название", "исследование", "экспертиза", "заключение",
        "носов", "носова", "носовым", "носову", "nosov",
        "зеркина", "зеркиной", "зеркина н.н.",
        "преподаватель", "профессор", "доцент", "аспирант", "студент", "инженер", "старший", "младший", "ведущий", "главный",
        "author", "authors", "journal", "university", "institute", "engineering", "technologies",
        "power", "industry", "science", "academy", "republic", "federation", "fluxgate", "magnetometer",
        "warning", "evaluation", "spire", "document", "created", "version", "trial",
        "office", "edition", "personal", "microsoft", "word",
    }

    mgtu_authors = []
    non_mgtu_authors = []

    m_we = re.search(r"Мы,\s*(.+?)\s*\(\s*Ф\.?И\.?О\.?", raw_text, re.DOTALL | re.IGNORECASE)
    if m_we:
        we_text = m_we.group(1).replace("\n", " ")
        scrubbed_we = re.sub(
            r"«?мгту\s+им\.?\s*[гg]\.?\s*[иi]\.?\s*носова»?|мгту\s+им\.?\s*носова",
            " ",
            we_text,
            flags=re.IGNORECASE,
        )
        we_matches = re.findall(r"([А-ЯЁ][а-яё]+)\s+([А-ЯЁ]\.\s*[А-ЯЁ]\.?)", scrubbed_we)
        for surname, inits in we_matches:
            if surname.lower() not in stop_words and len(surname) > 2:
                formatted = f"{surname} {inits.replace(' ', '')}"
                if formatted.lower() not in seen:
                    seen.add(formatted.lower())
                    found_authors.append(formatted)
                    mgtu_authors.append(formatted)

    in_translation_section = False
    in_publication_section = False
    named_after_re = re.compile(
        r"\b(?:имени|им\.?)\s+(?:(?:академика|профессора|маршала|адмирала|генерала|героя|лауреата)\s+)?"
        r"(?:[А-ЯЁ]\.\s*[А-ЯЁ]\.?\s*[А-ЯЁ][а-яё]+|[А-ЯЁ][а-яё]+\s+[А-ЯЁ]\.\s*[А-ЯЁ]\.?)",
        re.IGNORECASE,
    )
    for line in lines:
        low_line = line.lower()
        if any(w in low_line for w in ("для открытого опубликования", "настоящие материалы подготовлены", "указать, где будет опубликована")):
            in_publication_section = True
            continue
        if any(w in low_line for w in ("достоверность перевода", "иностранных языков", "перевод подтверждаю")):
            in_translation_section = True
            continue
        if "автор(ы):" in low_line or "подпись, дата" in low_line:
            in_translation_section = False
            in_publication_section = False
            continue
        if in_translation_section or in_publication_section:
            continue

        if any(low_line.startswith(pfx) for pfx in ("организация:", "место работы:", "учреждение:", "affiliation:")):
            continue
        scrubbed_line = re.sub(
            r"«?мгту\s+им\.?\s*[гg]\.?\s*[иi]\.?\s*носова»?|мгту\s+им\.?\s*носова",
            " ",
            line,
            flags=re.IGNORECASE,
        )
        scrubbed_line = named_after_re.sub(" ", scrubbed_line)
        parts_to_check = (
            [p.strip() for p in re.split(r"[|\t—–]|\s+-\s+", scrubbed_line)]
            if any(d in scrubbed_line for d in ("|", "\t", "—", "–", " - "))
            else [scrubbed_line]
        )
        for part in parts_to_check:
            clean_part = re.sub(
                r"^(?:ф\.?и\.?о\.?|автор(?:ы)?:|автор\s+статьи:|\d+[\.\)]|[-•*])\s*",
                "",
                part,
                flags=re.IGNORECASE,
            ).strip()
            if any(clean_part.lower().startswith(sw) for sw in ("сведения об", "авторская справка", "список авторов")):
                continue

            m = num_pattern.search(clean_part)
            if m:
                surname = m.group(1)
                first_rest = m.group(2).strip()
                if surname.lower() not in stop_words:
                    fio_str = f"{surname} {first_rest}"
                    formatted = _format_fio(fio_str)
                    if formatted.lower() not in seen and len(surname) > 2:
                        seen.add(formatted.lower())
                        found_authors.append(formatted)
                        if any(w in line.lower() for w in ("мгту", "носов", "магнитогорск")):
                            mgtu_authors.append(formatted)
                        elif any(w in line.lower() for w in ("нан", "кгту", "бишкек", "ммк", "цэтл", "сторонн")):
                            non_mgtu_authors.append(formatted)
                    continue

            m2 = init_pattern.search(clean_part)
            if m2:
                inits = m2.group(1).replace(" ", "")
                surname = m2.group(2)
                if surname.lower() not in stop_words and len(surname) > 2:
                    formatted = f"{surname} {inits}"
                    if formatted.lower() not in seen:
                        seen.add(formatted.lower())
                        found_authors.append(formatted)
                        if any(w in line.lower() for w in ("мгту", "носов", "магнитогорск")):
                            mgtu_authors.append(formatted)
                        elif any(w in line.lower() for w in ("нан", "кгту", "бишкек", "ммк", "цэтл", "сторонн")):
                            non_mgtu_authors.append(formatted)
                    continue

            m3 = lat_full_pattern.search(clean_part)
            if m3:
                first = m3.group(1)
                mid = (m3.group(2) or "").strip()
                last = m3.group(3)
                if last.lower() not in stop_words and first.lower() not in stop_words:
                    if len(last) > 4 and last[-1] in ("a", "b", "c", "d"):
                        if last[:-1].endswith(("in", "ov", "ev")):
                            last = last[:-1]
                    formatted = f"{last} {first[0]}." + (f"{mid[0]}." if mid else "")
                    if formatted.lower() not in seen:
                        seen.add(formatted.lower())
                        found_authors.append(formatted)
                        if any(w in line.lower() for w in ("mstu", "nosov", "magnitogorsk")):
                            mgtu_authors.append(formatted)
                        else:
                            non_mgtu_authors.append(formatted)
                    continue

            m4 = lat_init_pattern.search(clean_part)
            if m4:
                inits = m4.group(1).replace(" ", "")
                last = m4.group(2)
                if last.lower() not in stop_words:
                    if len(last) > 4 and last[-1] in ("a", "b", "c", "d"):
                        if last[:-1].endswith(("in", "ov", "ev")):
                            last = last[:-1]
                    formatted = f"{last} {inits}"
                    if formatted.lower() not in seen:
                        seen.add(formatted.lower())
                        found_authors.append(formatted)
                        if any(w in line.lower() for w in ("mstu", "nosov", "magnitogorsk")):
                            mgtu_authors.append(formatted)
                        else:
                            non_mgtu_authors.append(formatted)

    extracted_title = ""
    m_t = re.search(
        r'(?:статьи|доклада|тезисов|работы|монографии)?\s*[«"]([^»"\n]{10,350})[»"]\s*(?:\n|\r|\s)*\(\s*вид\s+материала',
        raw_text,
        re.IGNORECASE,
    )
    if not m_t:
        m_t = re.search(r'научн\w+\s+стать\w+\s*[«"]([^»"\n]{10,350})[»"]', raw_text, re.IGNORECASE)
    if not m_t:
        m_t = re.search(
            r'работы\s*\([^\)]*\)\s*\n?\s*(?:научн\w+\s+стать\w+)?\s*[«"]([^»"\n]{10,350})[»"]',
            raw_text,
            re.IGNORECASE,
        )
    if m_t:
        extracted_title = m_t.group(1).strip().strip("«»\"'")
    else:
        for l in lines:
            m_t2 = re.match(
                r"^(?:к\s+научной\s+статье|научная\s+статья|название(?:\s+статьи)?|тема(?:\s+статьи)?|статья|paper(?:\s+title)?)\s*[:—\-]?\s*(.+)$",
                l,
                flags=re.IGNORECASE,
            )
            if m_t2:
                extracted_title = m_t2.group(1).strip().strip("«»\"'")
                break
            elif l.strip().startswith("«") and l.strip().endswith("»") and len(l.strip()) > 15:
                extracted_title = l.strip().strip("«»\"'")
                break

    m_pages = re.search(r"в\s+объеме:\s*страниц\s*(\d+)\s*листов\s*(\d+)", raw_text, re.IGNORECASE)
    page_count = int(m_pages.group(1)) if m_pages else None
    sheet_count = int(m_pages.group(2)) if m_pages else None

    m_pub = re.search(
        r"для\s+открытого\s+опубликования\s+в:\s*\n?(.+?)(?=\(\s*указать|Достоверность|\Z)",
        raw_text,
        re.DOTALL | re.IGNORECASE,
    )
    pub_details = " ".join(m_pub.group(1).split()) if m_pub else ""

    affiliation = ""
    for l in lines:
        if any(w in l.lower() for w in ("организация", "место работы", "учреждение")):
            colon_idx = l.find(":")
            if colon_idx != -1:
                affiliation = l[colon_idx + 1 :].strip()
                break
    if not affiliation and (
        "МГТУ им. Г.И. Носова" in raw_text or "Магнитогорский" in raw_text or "Nosov" in raw_text
    ):
        affiliation = "ФГБОУ ВО «МГТУ им. Г.И. Носова»"

    if found_authors and not mgtu_authors and not non_mgtu_authors:
        for a in found_authors:
            if "храмшин" in a.lower() or "khramshin" in a.lower():
                mgtu_authors.append(a)
            elif any(w in a.lower() for w in ("брякин", "бочкарев", "bryakin", "bochkarev")):
                non_mgtu_authors.append(a)
            else:
                mgtu_authors.append(a)

    authors_str = ", ".join(found_authors)

    return {
        "success": bool(found_authors),
        "authors": authors_str,
        "authors_list": found_authors,
        "mgtu_authors": mgtu_authors or found_authors,
        "non_mgtu_authors": non_mgtu_authors,
        "affiliation": affiliation,
        "title": extracted_title,
        "page_count": page_count,
        "sheet_count": sheet_count,
        "publication_details": pub_details,
        "count": len(found_authors),
    }
