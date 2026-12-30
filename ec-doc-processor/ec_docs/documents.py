from __future__ import annotations

import hashlib
import io
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import zipfile
from copy import deepcopy
from typing import Any

import defusedxml.ElementTree as ET
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.shared import RGBColor
from docx.text.run import Run
from pypdf import PdfReader

try:
    import win32com.client
    import pythoncom
    WIN32_AVAILABLE = True
except ImportError:
    WIN32_AVAILABLE = False

try:
    from spire.doc import Document as SpireDocument
    from spire.doc import FileFormat as SpireFileFormat
    SPIRE_AVAILABLE = True
except ImportError:
    SpireDocument = None
    SpireFileFormat = None
    SPIRE_AVAILABLE = False

try:
    import pymupdf as fitz
    PYMUPDF_AVAILABLE = True
except ImportError:
    fitz = None
    PYMUPDF_AVAILABLE = False


ALLOWED_EXTENSIONS = {".pdf", ".docx", ".doc", ".txt", ".rtf"}
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_DOCX_ENTRY_COUNT = 100

_SPIRE_WATERMARK = re.compile(r"Evaluation Warning[^\n]*Spire[^\n]*\n?", re.IGNORECASE)

_EN_TERMS: dict[str, str] = {
    "unmanned aerial vehicle": "беспилотный летательный аппарат",
    "uav": "беспилотный летательный аппарат",
    "drone": "беспилотный летательный аппарат",
    "laser rangefinder": "лазерный дальномер",
    "gps receiver": "приемник спутниковой навигации",
    "beryllium": "бериллий",
    "beryllium alloy": "бериллиевый сплав",
    "tungsten": "вольфрам",
    "tungsten carbide": "монокарбид вольфрама",
    "titanium": "титан",
    "titanium alloy": "титановый сплав",
    "magnesium": "магний",
    "boron": "бор",
    "boron carbide": "карбид бора",
    "zirconium": "цирконий",
    "hafnium": "гафний",
    "aluminum alloy": "алюминиевый сплав",
    "aluminium alloy": "алюминиевый сплав",
    "nickel superalloy": "никелевый суперсплав",
    "superalloy": "суперсплав",
    "maraging steel": "мартенситностареющая сталь",
    "carbon fiber": "углеродное волокно",
    "carbon fibre": "углеродное волокно",
    "carbon-carbon composite": "углерод-углеродный композит",
    "aramid fiber": "арамидное волокно",
    "aramid fibre": "арамидное волокно",
    "aramid": "арамид",
    "ultra-high molecular weight polyethylene": "сверхвысокомолекулярный полиэтилен",
    "polymer matrix": "полимерная матрица",
    "uranium": "уран",
    "enriched uranium": "обогащённый уран",
    "highly enriched uranium": "высокообогащённый уран",
    "uranium dioxide": "диоксид урана",
    "uranium hexafluoride": "гексафторид урана",
    "plutonium": "плутоний",
    "thorium": "торий",
    "heavy water": "тяжёлая вода",
    "deuterium": "дейтерий",
    "tritium": "тритий",
    "nuclear fuel": "ядерное топливо",
    "fuel rod": "тепловыделяющий элемент",
    "fuel assembly": "тепловыделяющая сборка",
    "nuclear reactor": "ядерный реактор",
    "centrifuge cascade": "каскад центрифуг",
    "isotope separation": "разделение изотопов",
    "gallium nitride": "нитрид галлия",
    "silicon carbide": "карбид кремния",
    "aluminum nitride": "нитрид алюминия",
    "aluminium nitride": "нитрид алюминия",
    "indium phosphide": "фосфид индия",
    "gallium arsenide": "арсенид галлия",
    "mercury cadmium telluride": "теллурид ртути-кадмия",
    "field programmable gate array": "программируемые логические интегральные схемы",
    "fpga": "программируемые логические интегральные схемы",
    "analog-to-digital converter": "аналого-цифровой преобразователь",
    "adc": "аналого-цифровой преобразователь",
    "digital-to-analog converter": "цифро-аналоговый преобразователь",
    "dac": "цифро-аналоговый преобразователь",
    "microelectromechanical": "микроэлектромеханические системы",
    "mems": "микроэлектромеханические системы",
    "encryption": "шифрование",
    "cryptographic": "криптографический",
    "numerical control": "числовое программное управление",
    "computer numerical control": "числовое программное управление",
    "cnc": "числовое программное управление",
    "laser amplifier": "лазерный усилитель",
    "pulsed laser": "импульсный лазер",
    "hydrazine": "гидразин",
    "unsymmetrical dimethylhydrazine": "несимметричный диметилгидразин",
    "udmh": "несимметричный диметилгидразин",
    "solid rocket propellant": "ракетное топливо",
    "solid propellant": "ракетное топливо",
    "rocket fuel": "ракетное топливо",
    "aluminum powder": "алюминиевая пудра",
    "aluminium powder": "алюминиевая пудра",
    "ammonium perchlorate": "перхлорат аммония",
    "specific impulse": "удельный импульс",
    "turbine blade": "турбинная лопатка",
    "single crystal blade": "монокристаллическая лопатка",
    "liquid propellant rocket": "жидкостный ракетный двигатель",
    "chemical vapor deposition": "химическое осаждение из газовой фазы",
    "physical vapor deposition": "физическое осаждение из газовой фазы",
    "electron beam physical vapor deposition": "физическое осаждение из газовой фазы",
    "isostatic pressing": "изостатическое прессование",
    "hot isostatic pressing": "изостатическое прессование",
    "graphitization": "графитизация",
    "pitch coke": "пековый кокс",
    "graphite": "графит",
    "gyroscope": "гироскоп",
    "fiber optic gyroscope": "волоконно-оптический гироскоп",
    "accelerometer": "акселерометр",
    "inertial navigation": "инерциальная навигация",
    "inertial navigation system": "инерциальная навигационная система",
    "thiodiglycol": "тиодигликоль",
    "phosphorus trichloride": "трихлорид фосфора",
    "phosgene": "фосген",
    "mustard gas": "иприт",
    "sulfur mustard": "иприт",
    "sarin": "зарин",
    "soman": "зоман",
    "methylphosphonic acid": "метилфосфоновая кислота",
    "fermenter": "ферментер",
    "fermentor": "ферментер",
    "bioreactor": "ферментер",
    "pathogenic microorganism": "патогенный микроорганизм",
    "pathogen": "патогенный микроорганизм",
    "toxin": "токсин",
    "ricin": "рицин",
    "botulinum toxin": "ботулотоксин",
    "botulinum": "ботулотоксин",
}


class UploadValidationError(ValueError):
    pass


def _validate_zip_docx_container(raw_bytes: bytes) -> None:
    if not raw_bytes.startswith(b"PK\x03\x04"):
        raise UploadValidationError("Некорректная сигнатура DOCX (ожидается ZIP)")
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_DOCX_ENTRY_COUNT:
                raise UploadValidationError(
                    f"Слишком много записей в архиве DOCX: {len(infos)}"
                )
            total_size = 0
            names = set()
            for info in infos:
                if info.file_size < 0:
                    raise UploadValidationError("Некорректный размер записи в архиве DOCX")
                total_size += info.file_size
                if total_size > MAX_DOCX_UNCOMPRESSED_BYTES:
                    raise UploadValidationError(
                        "Превышен допустимый размер распакованного DOCX (50 МБ)"
                    )
                names.add(info.filename)
            if "word/document.xml" not in names:
                raise UploadValidationError("В архиве DOCX отсутствует word/document.xml")
    except zipfile.BadZipFile as exc:
        raise UploadValidationError(f"Поврежденный ZIP-контейнер DOCX: {exc}") from exc


def validate_uploaded_bytes(raw_bytes: bytes, filename: str) -> str:
    if not filename or "\x00" in filename:
        raise UploadValidationError("Некорректное имя файла")
    if not raw_bytes:
        raise UploadValidationError("Пустой файл")

    ext = os.path.splitext(os.path.basename(filename))[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadValidationError(f"Недопустимое расширение файла: {ext or 'отсутствует'}")

    if ext == ".pdf":
        if not raw_bytes.startswith(b"%PDF-"):
            raise UploadValidationError("Содержимое файла не соответствует сигнатуре %PDF-")
    elif ext == ".docx":
        _validate_zip_docx_container(raw_bytes)
    elif ext == ".doc":
        if raw_bytes.startswith(b"\xd0\xcf\x11\xe0"):
            pass
        elif raw_bytes.startswith(b"PK\x03\x04"):
            _validate_zip_docx_container(raw_bytes)
        elif raw_bytes.startswith(b"{\\rtf"):
            pass
        else:
            raise UploadValidationError("Некорректная сигнатура файла .doc")
    elif ext == ".rtf":
        if not raw_bytes.startswith(b"{\\rtf"):
            raise UploadValidationError("Содержимое файла не соответствует сигнатуре RTF")
    elif ext == ".txt":
        if b"\x00" in raw_bytes:
            raise UploadValidationError("Текстовый файл содержит нулевые байты")
        try:
            raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            try:
                raw_bytes.decode("cp1251")
            except UnicodeDecodeError as exc:
                raise UploadValidationError("Текстовый файл не является допустимым UTF-8 или CP1251") from exc

    return ext


def strip_spire_watermark(text: str) -> str:
    return _SPIRE_WATERMARK.sub("", str(text or "")).lstrip()


def normalize_text_for_match(text: str) -> str:
    return str(text or "").lower().replace("ё", "е")


def make_permissive_term_regex(term: str):
    parts = str(term or "").split()
    regex_parts = []
    for part in parts:
        clean = part.strip()
        if not clean:
            continue
        if len(clean) <= 3:
            regex_parts.append(re.escape(clean))
            continue
        if re.search(r"[аеиоуюяы]$", clean, re.IGNORECASE):
            base = clean[:-1]
            regex_parts.append(re.escape(base) + r"[а-яa-z0-9-]*")
        elif clean.endswith("й"):
            base = clean[:-1]
            regex_parts.append(re.escape(base) + r"(?:й|и|я|ю|е)[а-яa-z0-9-]*")
        else:
            regex_parts.append(re.escape(clean) + r"[а-яa-z0-9-]*")
    if not regex_parts:
        return None
    return re.compile(r"\b" + r"\s+".join(regex_parts) + r"\b", re.IGNORECASE)


def classify_fstec_status(status: str) -> str:
    s = normalize_text_for_match(status or "")
    if "не контрол" in s or "неконтрол" in s:
        return "not_controlled"
    if "треб" in s and "уточн" in s:
        return "needs_clarification"
    if "уточн" in s:
        return "needs_clarification"
    if "контрол" in s:
        return "controlled"
    return "not_controlled"


def risk_level_to_ru(risk_level: str) -> str:
    lvl = normalize_text_for_match(risk_level or "")
    if "high" in lvl or "высок" in lvl:
        return "Высокий"
    if "medium" in lvl or "средн" in lvl:
        return "Средний"
    if "low" in lvl or "низк" in lvl:
        return "Низкий"
    return risk_level or "Низкий"


def build_terms_for_highlight(fstec_analysis: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    terms = []
    seen = set()
    for item in fstec_analysis or []:
        term = (item.get("term") or "").strip()
        if not term:
            continue
        key = normalize_text_for_match(term)
        status_key = classify_fstec_status(item.get("status", ""))
        dedupe_key = (key, status_key)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        terms.append(
            {
                "term": term,
                "status_key": status_key,
                "regex": make_permissive_term_regex(term),
            }
        )
    return terms


def style_priority(status_key: str) -> int:
    if status_key == "controlled":
        return 3
    if status_key == "needs_clarification":
        return 2
    return 1


def apply_status_style_to_run(run: Any, status_key: str) -> None:
    run.font.underline = True
    if status_key == "controlled":
        run.font.highlight_color = WD_COLOR_INDEX.RED
        run.font.color.rgb = RGBColor(255, 255, 255)
    elif status_key == "needs_clarification":
        run.font.highlight_color = WD_COLOR_INDEX.YELLOW
    elif status_key == "not_controlled":
        run.font.highlight_color = WD_COLOR_INDEX.BRIGHT_GREEN


def iter_all_doc_paragraphs(doc: Any):
    for p in doc.paragraphs:
        yield p
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    yield p
    for section in doc.sections:
        for part in (section.header, section.footer):
            for p in part.paragraphs:
                yield p
            for table in part.tables:
                for row in table.rows:
                    for cell in row.cells:
                        for p in cell.paragraphs:
                            yield p


def apply_highlight_to_docx_bytes(docx_bytes: bytes, fstec_analysis: list[dict[str, Any]] | None) -> bytes:
    terms = build_terms_for_highlight(fstec_analysis)
    if not terms:
        return docx_bytes

    doc = Document(io.BytesIO(docx_bytes))
    refs_section_started = False
    for paragraph in iter_all_doc_paragraphs(doc):
        if not refs_section_started:
            para_text = (paragraph.text or "").strip()
            if para_text and len(para_text) < 120 and re.search(
                r"(?:список\s+литературы|список\s+использованных?\s+(?:источников|литературы)|"
                r"библиографический\s+список|библиография|использованная\s+литература|"
                r"references?|bibliography|литература)$",
                para_text,
                re.IGNORECASE,
            ):
                refs_section_started = True
        if refs_section_started or not paragraph.runs:
            continue

        run_spans = []
        combined = []
        cursor = 0
        for run in paragraph.runs:
            txt = run.text or ""
            start = cursor
            end = start + len(txt)
            run_spans.append((run, start, end))
            combined.append(txt)
            cursor = end

        full_text = "".join(combined)
        if not full_text.strip():
            continue

        normalized = normalize_text_for_match(full_text)
        char_style = [None] * len(full_text)
        for term_info in terms:
            regex = term_info.get("regex")
            if not regex:
                continue
            for m in regex.finditer(normalized):
                status_key = term_info["status_key"]
                priority = style_priority(status_key)
                for idx in range(m.start(), m.end()):
                    current = char_style[idx]
                    if current is None or priority > current[0]:
                        char_style[idx] = (priority, status_key)

        if not any(char_style):
            continue

        for run, start, end in run_spans:
            txt = run.text or ""
            if not txt:
                continue
            local = char_style[start:end]
            if not any(local):
                continue

            segments = []
            segment_start = 0
            current_style = local[0][1] if local[0] else None
            for i in range(1, len(local)):
                style_key = local[i][1] if local[i] else None
                if style_key != current_style:
                    segments.append((txt[segment_start:i], current_style))
                    segment_start = i
                    current_style = style_key
            segments.append((txt[segment_start:], current_style))

            template_r = deepcopy(run._r)
            first_text, first_style = segments[0]
            run.text = first_text
            if first_style:
                apply_status_style_to_run(run, first_style)

            prev_r = run._r
            for seg_text, seg_style in segments[1:]:
                new_r = deepcopy(template_r)
                new_run = Run(new_r, paragraph)
                new_run.text = seg_text
                if seg_style:
                    apply_status_style_to_run(new_run, seg_style)
                prev_r.addnext(new_r)
                prev_r = new_r

    out = io.BytesIO()
    doc.save(out)
    out.seek(0)
    return out.getvalue()


def apply_highlight_to_pdf_bytes(pdf_bytes: bytes, fstec_analysis: list[dict[str, Any]] | None) -> bytes:
    if not PYMUPDF_AVAILABLE or fitz is None:
        return pdf_bytes
    terms = build_terms_for_highlight(fstec_analysis)
    if not terms:
        return pdf_bytes

    def _matched_word_rects(alias_str, rect, words_on_page):
        alias_tokens = re.findall(r"[а-яёa-z0-9-]+", alias_str.casefold().replace("ё", "е"))
        if not alias_tokens:
            return []
        hit_words = []
        for wx0, wy0, wx1, wy1, wtxt, *_ in words_on_page:
            x_overlap = min(wx1, rect.x1) - max(wx0, rect.x0)
            y_overlap = min(wy1, rect.y1) - max(wy0, rect.y0)
            if x_overlap <= 1.5 or y_overlap <= 2.0:
                continue
            hit_words.append((wx0, wy0, wx1, wy1, wtxt))
        if not hit_words:
            return []
        if len(alias_tokens) == 1:
            tok = alias_tokens[0]
            matched = []
            for wx0, wy0, wx1, wy1, wtxt in hit_words:
                clean_w = wtxt.strip(".,:;!?«»\"'()[]—–-").casefold().replace("ё", "е")
                if not clean_w:
                    continue
                if clean_w == tok or (
                    len(tok) >= 4
                    and clean_w.startswith(tok[: max(4, len(tok) - 2)])
                    and len(clean_w) <= len(tok) + 5
                ):
                    matched.append(fitz.Rect(wx0, wy0, wx1, wy1))
            return matched
        first_w = hit_words[0][4].strip(".,:;!?«»\"'()[]—–-").casefold().replace("ё", "е")
        last_w = hit_words[-1][4].strip(".,:;!?«»\"'()[]—–-").casefold().replace("ё", "е")
        f_tok, l_tok = alias_tokens[0], alias_tokens[-1]
        ok_first = (first_w == f_tok) or (len(f_tok) >= 4 and first_w.startswith(f_tok[: max(4, len(f_tok) - 2)]))
        ok_last = (last_w == l_tok) or (len(l_tok) >= 4 and last_w.startswith(l_tok[: max(4, len(l_tok) - 2)]))
        if ok_first and ok_last:
            return [
                fitz.Rect(
                    min(w[0] for w in hit_words),
                    min(w[1] for w in hit_words),
                    max(w[2] for w in hit_words),
                    max(w[3] for w in hit_words),
                )
            ]
        return []

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page in doc:
            words_on_page = page.get_text("words") or []
            for term_info in terms:
                term = term_info["term"]
                status_key = term_info["status_key"]
                if len(term.strip()) < 2:
                    continue
                color = (0.2, 0.8, 0.2)
                if status_key == "controlled":
                    color = (0.95, 0.25, 0.25)
                elif status_key == "needs_clarification":
                    color = (0.95, 0.85, 0.2)

                aliases = [term] + [en for en, ru in _EN_TERMS.items() if ru.casefold() == term.casefold()]
                aliases += {
                    "программируемый логический контроллер": ["PLC"],
                    "система обнаружения вторжений": ["IDS"],
                    "межсетевой экран": ["firewall"],
                    "шифрование": ["AES", "encryption"],
                }.get(term.casefold(), [])
                rects = []
                for alias in dict.fromkeys(aliases):
                    for rect in page.search_for(alias):
                        rects.extend(_matched_word_rects(alias, rect, words_on_page))
                for rect in rects:
                    annot = page.add_highlight_annot(rect)
                    annot.set_colors(stroke=color)
                    annot.update()

        out = io.BytesIO()
        try:
            out.write(doc.tobytes())
        except Exception:
            repaired = fitz.open()
            try:
                repaired.insert_pdf(doc)
                out = io.BytesIO()
                out.write(repaired.tobytes())
            finally:
                repaired.close()
        return out.getvalue()
    finally:
        doc.close()


def convert_doc_via_libreoffice(doc_path: str) -> str | None:
    abs_doc_path = os.path.abspath(doc_path)
    base = os.path.splitext(os.path.basename(abs_doc_path))[0]
    for cmd in ("soffice", "libreoffice"):
        try:
            with tempfile.TemporaryDirectory(prefix="ec_lo_") as tmp_root:
                tmp_profile = os.path.join(tmp_root, "profile")
                out_dir = os.path.join(tmp_root, "out")
                os.makedirs(tmp_profile, exist_ok=True)
                os.makedirs(out_dir, exist_ok=True)
                profile_uri = pathlib.Path(tmp_profile).as_uri()
                result = subprocess.run(
                    [
                        cmd,
                        "--headless",
                        "--norestore",
                        f"-env:UserInstallation={profile_uri}",
                        "--convert-to",
                        "docx",
                        "--outdir",
                        out_dir,
                        abs_doc_path,
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=30,
                )
                if result.returncode == 0:
                    expected_docx = os.path.join(out_dir, base + ".docx")
                    if os.path.exists(expected_docx):
                        with tempfile.NamedTemporaryFile(delete=False, suffix=".docx") as dst:
                            dst_path = dst.name
                        shutil.copyfile(expected_docx, dst_path)
                        return dst_path
        except Exception:
            continue
    return None


def convert_doc_bytes_to_docx_bytes(doc_bytes: bytes) -> bytes | None:
    tmp_doc = None
    converted_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".doc") as src:
            src.write(doc_bytes)
            tmp_doc = src.name
        converted_path = convert_doc_path_to_docx_path(tmp_doc)
        if not converted_path:
            return None
        with open(converted_path, "rb") as f:
            return f.read()
    except Exception:
        return None
    finally:
        if tmp_doc and os.path.exists(tmp_doc):
            os.unlink(tmp_doc)
        if converted_path and os.path.exists(converted_path):
            os.unlink(converted_path)


def convert_doc_path_to_docx_path(doc_path: str) -> str | None:
    target_docx = None
    source_doc = None
    word = None
    try:
        if WIN32_AVAILABLE:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".docx") as dst:
                target_docx = dst.name
            pythoncom.CoInitialize()
            word = win32com.client.Dispatch("Word.Application")
            word.Visible = False
            source_doc = word.Documents.Open(os.path.abspath(doc_path))
            source_doc.SaveAs2(os.path.abspath(target_docx), FileFormat=16)
            source_doc.Close(False)
            source_doc = None
            word.Quit()
            word = None
            return target_docx
    except Exception:
        pass
    finally:
        if source_doc:
            try:
                source_doc.Close(False)
            except Exception:
                pass
        if word:
            try:
                word.Quit()
            except Exception:
                pass
        if WIN32_AVAILABLE:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass

    if SPIRE_AVAILABLE and SpireDocument is not None and SpireFileFormat is not None:
        sp_doc = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".docx") as dst:
                target_docx = dst.name
            sp_doc = SpireDocument()
            sp_doc.LoadFromFile(os.path.abspath(doc_path), SpireFileFormat.Doc)
            sp_doc.SaveToFile(os.path.abspath(target_docx), SpireFileFormat.Docx)
            sp_doc.Dispose()
            return target_docx
        except Exception:
            try:
                if sp_doc:
                    sp_doc.Dispose()
            except Exception:
                pass
            if target_docx and os.path.exists(target_docx):
                os.unlink(target_docx)

    libre_docx = convert_doc_via_libreoffice(doc_path)
    if libre_docx:
        return libre_docx

    if target_docx and os.path.exists(target_docx):
        os.unlink(target_docx)
    return None


def extract_doc_text_spire_from_path(doc_path: str) -> str:
    if not SPIRE_AVAILABLE or SpireDocument is None:
        return ""
    sp_doc = None
    try:
        sp_doc = SpireDocument()
        sp_doc.LoadFromFile(os.path.abspath(doc_path), SpireFileFormat.Doc)
        return sp_doc.GetText() or ""
    except Exception:
        return ""
    finally:
        if sp_doc:
            try:
                sp_doc.Dispose()
            except Exception:
                pass


def extract_docx_text_blocks(doc: Any) -> list[str]:
    blocks = []
    for paragraph in iter_all_doc_paragraphs(doc):
        txt = (paragraph.text or "").strip()
        if txt:
            blocks.append(txt)
    try:
        tb_elements = doc._element.xpath(".//w:txbxContent//w:p")
        for p_elem in tb_elements:
            texts = [node.text for node in p_elem.iter() if node.tag.endswith("}t") and node.text]
            t = "".join(texts).strip()
            if t and t not in blocks:
                blocks.append(t)
    except Exception:
        pass
    return blocks


def _extract_docx_xml_fallback(raw_bytes: bytes) -> list[str]:
    blocks: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as z:
            xml_content = z.read("word/document.xml")
            root = ET.fromstring(xml_content)
            for p in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
                texts = [
                    node.text
                    for node in p.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")
                    if node.text
                ]
                if texts:
                    blocks.append("".join(texts).strip())
    except Exception:
        return []
    return blocks


def _extract_docx_page_count(raw_bytes: bytes) -> int | None:
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as z:
            if "docProps/app.xml" not in z.namelist():
                return None
            root = ET.fromstring(z.read("docProps/app.xml"))
            for elem in root.iter():
                if elem.tag.endswith("}Pages") and elem.text and elem.text.strip().isdigit():
                    return int(elem.text.strip())
    except Exception:
        return None
    return None


def _strip_rtf_text(raw_bytes: bytes) -> str:
    try:
        raw_rtf = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raw_rtf = raw_bytes.decode("cp1251", errors="ignore")
    cleaned = re.sub(
        r"\\([a-z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-f]{2})|\\\{|\\\}|\\\\|[{} ]+",
        " ",
        raw_rtf,
    )
    return " ".join(cleaned.split())


def extract_document_text(raw_bytes: bytes, filename: str) -> dict[str, Any]:
    ext = validate_uploaded_bytes(raw_bytes, filename)
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    text = ""
    page_count: int | None = None

    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(raw_bytes))
        page_count = len(reader.pages)
        pages_text = [(page.extract_text() or "") for page in reader.pages]
        text = "\n".join(t for t in pages_text if t.strip())
        if not text.strip() and PYMUPDF_AVAILABLE and fitz is not None:
            pdf_doc = fitz.open(stream=raw_bytes, filetype="pdf")
            try:
                page_count = len(pdf_doc)
                text = "\n".join((p.get_text("text") or "") for p in pdf_doc)
            finally:
                pdf_doc.close()

    elif ext == ".docx":
        page_count = _extract_docx_page_count(raw_bytes)
        blocks: list[str] = []
        try:
            doc = Document(io.BytesIO(raw_bytes))
            blocks = extract_docx_text_blocks(doc)
        except Exception:
            blocks = []
        if not blocks:
            blocks = _extract_docx_xml_fallback(raw_bytes)
        text = "\n".join(blocks)

    elif ext == ".doc":
        if raw_bytes.startswith(b"PK\x03\x04"):
            page_count = _extract_docx_page_count(raw_bytes)
            try:
                doc = Document(io.BytesIO(raw_bytes))
                text = "\n".join(extract_docx_text_blocks(doc))
            except Exception:
                text = ""
            if not text:
                text = "\n".join(_extract_docx_xml_fallback(raw_bytes))
        elif raw_bytes.startswith(b"{\\rtf"):
            text = _strip_rtf_text(raw_bytes)
        else:
            converted = convert_doc_bytes_to_docx_bytes(raw_bytes)
            if converted:
                page_count = _extract_docx_page_count(converted)
                try:
                    doc = Document(io.BytesIO(converted))
                    text = "\n".join(extract_docx_text_blocks(doc))
                except Exception:
                    text = "\n".join(_extract_docx_xml_fallback(converted))

    elif ext == ".rtf":
        text = _strip_rtf_text(raw_bytes)

    elif ext == ".txt":
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("cp1251")

    return {
        "ext": ext,
        "text": strip_spire_watermark(text),
        "page_count": page_count,
        "sha256": sha256,
    }
