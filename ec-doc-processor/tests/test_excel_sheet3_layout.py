import io
import os
import pathlib
import sys
import unittest
import openpyxl

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ec_docs.api import create_app


class TestExcelSheet3Layout(unittest.TestCase):
    def setUp(self):
        os.environ["EC_DOCS_API_TOKEN"] = "test-docs-secret"
        self.app = create_app()
        self.client = self.app.test_client()
        self.headers = {"Authorization": "Bearer test-docs-secret"}

    def test_excel_sheet3_row41_and_614(self):
        payload = {
            "title": "Исследование сверхмощной дуговой печи",
            "authors": "Тугульбаев С.А., Корнилов Г.П.",
            "institution": "Институт металлургии, машиностроения и материалообработки",
            "director": "Савинов А.С.",
            "director_title": "директор ИМММ",
            "commission_order": "приказ № 108/ОД от 18.02.2024 г.",
            "commission_members": ["Андросенко М.В.", "Юдина С.В.", "Харченко А.С."],
            "experts": [
                {"fio": "Андросенко М.В.", "position": "зам. директора"},
                {"fio": "Юдина С.В.", "position": "зам. директора"},
                {"fio": "Харченко А.С.", "position": "зав. кафедрой"},
            ],
            "export_control": [
                {
                    "term": "дуговая печь",
                    "clause": "2.1.1",
                    "decree": "Указ Президента РФ № 1299 от 17.12.2011 г.",
                    "status": "Не подпадает",
                    "reason": "Параметры открытые",
                    "recommendation": "Разрешено",
                    "tnved_hint": "8514 10",
                    "object_of_expertise": "Дуговая сталеплавильная печь (признак: дуговая печь)",
                }
            ],
            "tn_ved_codes": [
                {"code": "8514 10", "description": "Печи промышленные", "evidence_term": "дуговая печь"}
            ],
        }

        resp = self.client.post("/v1/export/excel", json=payload, headers=self.headers)
        self.assertEqual(resp.status_code, 200)

        wb = openpyxl.load_workbook(io.BytesIO(resp.data), data_only=False)
        self.assertIn("Идент._закл.", wb.sheetnames)
        ws = wb["Идент._закл."]

        b40_val = str(ws["B40"].value or "")
        self.assertIn("8514", b40_val)
        g40_val = str(ws["G40"].value or "")
        self.assertIn("2.1.1", g40_val)

        b41_val = str(ws["B41"].value or "")
        self.assertTrue("1299" in b41_val or "Указ" in b41_val or "Постановление" in b41_val)

        b42_val = str(ws["B42"].value or "")
        self.assertIn("1. Объект экспертизы:", b42_val)
        lines = [l.strip() for l in b42_val.split("\n") if l.strip()]
        self.assertGreaterEqual(len(lines), 3)
        self.assertTrue(lines[-1].startswith("5. Экспертный вывод:"))

        if "Эксп._закл." in wb.sheetnames:
            exp_ws = wb["Эксп._закл."]
            for coord in ("L62", "L65", "L68", "L72"):
                self.assertNotIn("#REF!", str(exp_ws[coord].value or ""))
            self.assertIn("не содержится", str(exp_ws["B39"].value or ""))
            self.assertEqual(str(exp_ws["G46"].value or "").strip(), "не действуют")

    def test_excel_sheet4_updates_when_controlled_or_clarification(self):
        base_payload = {
            "title": "Непрерывный волоконный лазер мощностью 1500 Вт",
            "authors": "Колегов А.А.",
            "institution": "Институт энергетики и автоматизированных систем",
            "export_control": [{
                "term": "волоконный лазер",
                "clause": "6.1.5.1",
                "decree": "1299",
                "status": "Контролируется",
                "reason": "Превышен порог",
                "recommendation": "Требуется лицензия ФСТЭК",
                "tnved_hint": "901320",
            }],
            "tn_ved_codes": [{"code": "901320", "description": "Лазеры", "evidence_term": "лазер"}],
        }
        r1 = self.client.post("/v1/export/excel", json=base_payload, headers=self.headers)
        self.assertEqual(r1.status_code, 200)
        wb1 = openpyxl.load_workbook(io.BytesIO(r1.data), data_only=False)
        exp1 = wb1["Эксп._закл."]
        self.assertNotIn("не содержится сведений", str(exp1["B39"].value or "").lower())
        self.assertEqual(str(exp1["G46"].value or "").strip(), "действуют")

        clar_payload = {**base_payload, "export_control": [{**base_payload["export_control"][0], "status": "Требует уточнения"}]}
        r2 = self.client.post("/v1/export/excel", json=clar_payload, headers=self.headers)
        self.assertEqual(r2.status_code, 200)
        wb2 = openpyxl.load_workbook(io.BytesIO(r2.data), data_only=False)
        exp2 = wb2["Эксп._закл."]
        self.assertNotIn("не содержится сведений", str(exp2["B39"].value or "").lower())
        self.assertEqual(str(exp2["G46"].value or "").strip(), "могут действовать")


if __name__ == "__main__":
    unittest.main()
