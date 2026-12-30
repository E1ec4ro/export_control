import io
import os
import pathlib
import sys
import unittest
from docx import Document

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ec_docs.api import create_app
from ec_docs.author_certificate import parse_author_certificate


class TestAuthorCertificate(unittest.TestCase):
    def setUp(self):
        os.environ["EC_DOCS_API_TOKEN"] = "test-docs-secret"
        self.app = create_app()
        self.client = self.app.test_client()
        self.headers = {"Authorization": "Bearer test-docs-secret"}

    def test_parse_text_certificate(self):
        sample_text = (
            "АВТОРСКАЯ СПРАВКА\n"
            "к статье \"Исследование процессов перенапряжений в дуговой печи\"\n"
            "1. Тугульбаев Серик Аманжолович - канд. техн. наук, доцент каф. ЭЭБ\n"
            "2. Корнилов Геннадий Петрович - д-р техн. наук, профессор каф. ЭЭБ\n"
            "3. Кондрашова Юлия Николаевна - канд. техн. наук, доцент\n"
            "Организация: ФГБОУ ВО «МГТУ им. Г.И. Носова»\n"
        )
        res = parse_author_certificate(sample_text.encode("utf-8"), "справка.txt")
        self.assertTrue(res.get("success"))
        authors = res.get("authors", "")
        self.assertTrue("Тугульбаев" in authors or "Корнилов" in authors or "Кондрашова" in authors)

    def test_parse_doc_certificate_uses_injected_doc_converter(self):
        doc = Document()
        doc.add_paragraph("АВТОРСКАЯ СПРАВКА")
        doc.add_paragraph("1. Петров Иван Сергеевич - доцент каф. АСУ")
        doc.add_paragraph("Организация: ФГБОУ ВО «МГТУ им. Г.И. Носова»")
        buf = io.BytesIO()
        doc.save(buf)
        converted_bytes = buf.getvalue()

        called = []

        def fake_converter(raw: bytes) -> bytes:
            called.append(raw)
            return converted_bytes

        ole_stub = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32
        res = parse_author_certificate(ole_stub, "cert.doc", doc_converter=fake_converter)
        self.assertEqual(len(called), 1)
        self.assertTrue(res.get("success"))
        self.assertIn("Петров", res.get("authors", ""))

    def test_api_parse_author_certificate(self):
        sample_text = (
            "СВЕДЕНИЯ ОБ АВТОРАХ:\n"
            "Левандовский Сергей Анатольевич, д-р техн. наук, профессор\n"
            "Тулупов Олег Николаевич, д-р техн. наук, проректор\n"
            "Моллер Александр Борисович, д-р техн. наук, зав. кафедрой\n"
        )
        data = {"file": (io.BytesIO(sample_text.encode("utf-8")), "author_cert.txt")}
        resp = self.client.post(
            "/v1/parse_author_certificate",
            data=data,
            headers=self.headers,
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200)
        res_json = resp.get_json()
        self.assertTrue(res_json.get("success"))
        self.assertIn("Левандовский", res_json.get("authors", ""))


if __name__ == "__main__":
    unittest.main()
