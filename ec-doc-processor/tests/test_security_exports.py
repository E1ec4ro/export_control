import io
import pathlib
import sys
import openpyxl
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ec_docs.exporters import render_excel_conclusion, sanitize_excel_cell
from ec_docs.publication_form import add_publication_form


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("=CMD|'/C calc'!A0", "'=CMD|'/C calc'!A0"),
        ("+1+1", "'+1+1"),
        ("+1", "'+1"),
        ("@SUM(1,2)", "'@SUM(1,2)"),
        ("-CMD", "'-CMD"),
        ("-1+2", "'-1+2"),
        ("\t=1", "'\t=1"),
        ("\r=1", "'\r=1"),
        ("-12.5", "-12.5"),
        ("-7", "-7"),
        ("-0.25", "-0.25"),
        (-12.5, -12.5),
        (42, 42),
        (None, None),
        ("", ""),
        ("Обычный текст", "Обычный текст"),
    ],
)
def test_sanitize_excel_cell_rules(raw, expected):
    assert sanitize_excel_cell(raw) == expected


def test_render_excel_conclusion_sanitizes_formula_injection():
    payload = {
        "title": "=CMD|'/C calc'!A0",
        "authors": ["+1+1 Иванов И.И.", "@SUM(A1:A2)"],
        "institution": "-EVIL_INST",
        "director": "\t=HYPERLINK(\"http://evil\")",
        "publication_details": "\r+100500",
        "cat_code": "=1+1",
        "export_control": [
            {
                "term": "=IMPORTXML(\"http://evil\",\"//a\")",
                "clause": "+2.1.1",
                "decree": "1299",
                "status": "Не подпадает",
                "reason": "@SUM(1,2)",
                "tnved_hint": "8514 10",
            }
        ],
        "tn_ved_codes": [
            {"code": "8514 10", "description": "=CMD()", "selected": True}
        ],
    }
    excel_bytes, _ = render_excel_conclusion(payload)
    wb = openpyxl.load_workbook(io.BytesIO(excel_bytes), data_only=False)

    menu = wb["МЕНЮ_ввода_данных"]
    assert str(menu["C7"].value).startswith("'=CMD")
    assert str(menu["C21"].value).startswith("'+1+1")
    assert str(menu["B40"].value).startswith("'=HYPERLINK")
    assert str(menu["C72"].value).startswith("'+100500")
    assert str(menu["C164"].value).startswith("'=1+1")

    id_ws = wb["Идент._закл."]
    assert str(id_ws["B12"].value).startswith("'-EVIL_INST")
    assert str(id_ws["G16"].value).startswith("'=CMD")
    assert str(id_ws["B36"].value).startswith("'=CMD()")
    assert str(id_ws["G40"].value).startswith("'+2.1.1")


def test_publication_form_sanitizes_formula_injection():
    template_path = ROOT / "data" / "template_unified.xlsx"
    wb = openpyxl.Workbook()
    ws = add_publication_form(
        wb,
        str(template_path),
        {
            "title": "=CMD()",
            "authors": "+1 Автор",
            "approver_position": "@SUM(1,1)",
            "approver": "-EVIL",
            "publication_date": "\t=DATE()",
            "commission": "=1+1",
            "institution": "+INST",
            "commission_members": ["=EXPERT"],
            "commission_order": "@ORDER",
            "expert_recommendation": "=REC",
            "publication_mode": "+MODE",
        },
    )
    assert str(ws["B17"].value).startswith("'=CMD()")
    assert str(ws["B20"].value).startswith("'+1")
    assert str(ws["BB7"].value).startswith("'@SUM")
    assert str(ws["BW10"].value).startswith("'\t=DATE()")
    assert str(ws["B25"].value).startswith("'=1+1")
    assert str(ws["B28"].value).startswith("'=EXPERT")
    assert str(ws["AD28"].value).startswith("'@ORDER")
    assert str(ws["B41"].value).startswith("'=REC")
    assert str(ws["B73"].value).startswith("'=REC")
