from __future__ import annotations

from copy import copy
import re
from typing import Any

import openpyxl


_STRICT_NEGATIVE_NUMBER_RE = re.compile(r"^-\d+(?:\.\d+)?$")
_EXCEL_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_cell_value(value: Any) -> Any:
    if isinstance(value, str) and value:
        if value[0] in _EXCEL_FORMULA_PREFIXES:
            if value[0] == "-" and _STRICT_NEGATIVE_NUMBER_RE.fullmatch(value):
                return value
            return "'" + value
    return value


def add_publication_form(workbook: Any, template_path: str, data: dict[str, Any]):
    source_book = openpyxl.load_workbook(template_path)
    source = source_book["Закл._о_возм._ОО"]
    sheet = workbook.create_sheet("Откр. опубликование")
    for row in source:
        for cell in row:
            target = sheet.cell(cell.row, cell.column)
            target.value = None if cell.data_type == "f" else cell.value
            if cell.has_style:
                for attr in ("font", "fill", "border", "alignment", "protection"):
                    setattr(target, attr, copy(getattr(cell, attr)))
                target.number_format = cell.number_format
    for key, dimension in source.row_dimensions.items():
        sheet.row_dimensions[key] = copy(dimension)
        sheet.row_dimensions[key]._style = None
        sheet.row_dimensions[key].parent = sheet
    for key, dimension in source.column_dimensions.items():
        sheet.column_dimensions[key] = copy(dimension)
        sheet.column_dimensions[key]._style = None
        sheet.column_dimensions[key].parent = sheet
    for merge in source.merged_cells.ranges:
        sheet.merge_cells(str(merge))
    for merge in ("BB7:DE7", "BP8:DE8", "BW10:DE10", "B33:DE33"):
        sheet.merge_cells(merge)
    for attr in ("sheet_format", "page_setup", "page_margins", "print_options"):
        setattr(sheet, attr, copy(getattr(source, attr)))
    sheet.sheet_view.showGridLines = False
    sheet.print_area = "B2:DE112"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    members = data.get("commission_members") or []
    expert = members[0] if members else ""
    fields = {
        "BB7": data.get("approver_position") or "____________________",
        "BP8": "___________________ " + (data.get("approver") or data.get("director") or ""),
        "BW10": data.get("publication_date") or "«___» __________ 20___ г.",
        "B17": data.get("title") or "",
        "B35": data.get("title") or "",
        "B20": data.get("authors") or "",
        "B25": (data.get("commission") or "") + ", " + (data.get("institution") or ""),
        "B28": expert,
        "AD28": data.get("commission_order") or "",
        "B33": "Экспертиза материала проведена: " + (data.get("examination_dates") or "____________________"),
        "B41": data.get("expert_recommendation") or "Решение эксперта по вопросам компетенции МГТУ: ____________________.",
        "B55": "Сведения, относящиеся к компетенции других органов: ____________________.",
        "B73": (data.get("expert_recommendation") or "Заключение о возможности опубликования заполняется и подписывается экспертом.")
        + "\nРежим: "
        + (data.get("publication_mode") or "Открытое опубликование")
        + "\nСостав экспертной группы: "
        + "; ".join(str(m) for m in members),
        "B107": data.get("commission") or "",
        "BS107": expert,
    }
    for address, value in fields.items():
        sheet[address] = _sanitize_cell_value(value)
        alignment = copy(sheet[address].alignment)
        alignment.wrap_text = True
        sheet[address].alignment = alignment
    for row, text in ((17, fields["B17"]), (20, fields["B20"]), (35, fields["B35"])):
        sheet.row_dimensions[row].height = max(
            sheet.row_dimensions[row].height or 15,
            15 * (len(str(text)) // 95 + 1),
        )
    for row in (7, 8, 10, 33):
        sheet.row_dimensions[row].height = max(sheet.row_dimensions[row].height or 15, 30)
    source_book.close()
    return sheet
