import base64
import io
import json
import logging
import pathlib
import sys
import pymupdf
import pytest
from docx import Document

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ec_docs.api import MAX_BODY_BYTES, create_app
from ec_docs.observability import JsonlFormatter, RedactionFilter, bind_trace, get_trace_context


@pytest.fixture
def api_client(monkeypatch):
    monkeypatch.setenv("EC_DOCS_API_TOKEN", "secret-token-123")
    app = create_app()
    return app.test_client()


def _auth_headers(extra=None):
    headers = {"Authorization": "Bearer secret-token-123"}
    if extra:
        headers.update(extra)
    return headers


def _make_docx_bytes(text: str = "Дуговая печь и титановый сплав") -> bytes:
    doc = Document()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_pdf_bytes(text: str = "Laser rangefinder and titanium alloy") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_health_endpoint(api_client):
    resp = api_client.get("/v1/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "ok"


def test_auth_required_on_v1_endpoints(api_client):
    for path in ("/v1/extract", "/v1/parse_author_certificate", "/v1/export/excel", "/v1/export/docx", "/v1/export/voo", "/v1/highlight"):
        resp = api_client.post(path, json={})
        assert resp.status_code == 401
        resp_bad = api_client.post(path, json={}, headers={"Authorization": "Bearer wrong"})
        assert resp_bad.status_code == 401


def test_trace_headers_echoed(api_client):
    resp = api_client.get(
        "/v1/health",
        headers={"X-Request-ID": "req-abc-1", "X-Job-ID": "job-xyz-9"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("X-Request-ID") == "req-abc-1"
    assert resp.headers.get("X-Job-ID") == "job-xyz-9"


def test_extract_multipart_and_base64_json(api_client):
    docx_bytes = _make_docx_bytes("Исследование титановых сплавов")
    resp_mp = api_client.post(
        "/v1/extract",
        data={"file": (io.BytesIO(docx_bytes), "article.docx")},
        headers=_auth_headers(),
        content_type="multipart/form-data",
    )
    assert resp_mp.status_code == 200
    d1 = resp_mp.get_json()
    assert d1["ext"] == ".docx"
    assert "титановых" in d1["text"]
    assert len(d1["sha256"]) == 64

    resp_json = api_client.post(
        "/v1/extract",
        json={
            "filename": "article.docx",
            "content_base64": base64.b64encode(docx_bytes).decode("ascii"),
        },
        headers=_auth_headers(),
    )
    assert resp_json.status_code == 200
    d2 = resp_json.get_json()
    assert d2["sha256"] == d1["sha256"]
    assert d2["ext"] == ".docx"

    resp_bad = api_client.post(
        "/v1/extract",
        json={
            "filename": "fake.pdf",
            "content_base64": base64.b64encode(b"<html>fake</html>").decode("ascii"),
        },
        headers=_auth_headers(),
    )
    assert resp_bad.status_code == 400


def test_extract_pdf(api_client):
    pdf_bytes = _make_pdf_bytes("Laser rangefinder analysis")
    resp = api_client.post(
        "/v1/extract",
        data={"file": (io.BytesIO(pdf_bytes), "paper.pdf")},
        headers=_auth_headers(),
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ext"] == ".pdf"
    assert data["page_count"] == 1
    assert "Laser rangefinder" in data["text"]


def test_export_docx_and_voo(api_client):
    payload = {
        "title": "Исследование алгоритмов",
        "authors": "Иванов И.И.",
        "institution": "Институт энергетики и автоматизированных систем",
        "keywords": ["алгоритм", "печь"],
    }
    r_docx = api_client.post("/v1/export/docx", json=payload, headers=_auth_headers())
    assert r_docx.status_code == 200
    assert r_docx.data.startswith(b"PK\x03\x04")
    assert "attachment" in (r_docx.headers.get("Content-Disposition") or "")

    r_voo = api_client.post("/v1/export/voo", json=payload, headers=_auth_headers())
    assert r_voo.status_code == 200
    assert r_voo.data.startswith(b"PK\x03\x04")
    assert "attachment" in (r_voo.headers.get("Content-Disposition") or "")


def test_highlight_docx_and_pdf(api_client):
    docx_bytes = _make_docx_bytes("В статье изучен бериллий и графит.")
    r_docx = api_client.post(
        "/v1/highlight",
        json={
            "original_filename": "paper.docx",
            "original_extension": ".docx",
            "original_file_base64": base64.b64encode(docx_bytes).decode("ascii"),
            "fstec_analysis": [{"term": "бериллий", "status": "Контролируется"}],
        },
        headers=_auth_headers(),
    )
    assert r_docx.status_code == 200
    assert r_docx.data.startswith(b"PK\x03\x04")
    highlighted_doc = Document(io.BytesIO(r_docx.data))
    assert any(run.font.highlight_color is not None for p in highlighted_doc.paragraphs for run in p.runs)

    pdf_bytes = _make_pdf_bytes("Laser rangefinder test document")
    r_pdf = api_client.post(
        "/v1/highlight",
        json={
            "original_filename": "paper.pdf",
            "original_extension": ".pdf",
            "original_file_base64": base64.b64encode(pdf_bytes).decode("ascii"),
            "export_control": [{"term": "laser rangefinder", "status": "Контролируется"}],
        },
        headers=_auth_headers(),
    )
    assert r_pdf.status_code == 200
    assert r_pdf.data.startswith(b"%PDF-")


def test_apply_highlight_to_pdf_falls_back_on_broken_xref(monkeypatch):
    from ec_docs import documents

    pdf_bytes = _make_pdf_bytes("Laser rangefinder test document")
    calls = {"count": 0}
    real_open = documents.fitz.open

    def _wrapped_open(*args, **kwargs):
        doc = real_open(*args, **kwargs)
        if args or kwargs:
            real_tobytes = doc.tobytes

            def _flaky_tobytes(*tb_args, **tb_kwargs):
                calls["count"] += 1
                if calls["count"] == 1:
                    raise RuntimeError("cannot find object in xref")
                return real_tobytes(*tb_args, **tb_kwargs)

            monkeypatch.setattr(doc, "tobytes", _flaky_tobytes)
        return doc

    monkeypatch.setattr(documents.fitz, "open", _wrapped_open)
    out = documents.apply_highlight_to_pdf_bytes(
        pdf_bytes, [{"term": "laser", "status": "Контролируется"}]
    )
    assert out.startswith(b"%PDF-")
    reopened = real_open(stream=out, filetype="pdf")
    assert len(list(reopened[0].annots() or [])) >= 1
    reopened.close()


def test_max_body_bytes_enforcement(api_client):
    assert MAX_BODY_BYTES == 60 * 1024 * 1024
    oversized = b"x" * (MAX_BODY_BYTES + 1)
    resp = api_client.post(
        "/v1/extract",
        data=oversized,
        headers=_auth_headers(),
        content_type="application/json",
    )
    assert resp.status_code == 413


def test_observability_redaction_and_bind_trace():
    with bind_trace(request_id="req-99", job_id="job-77"):
        ctx = get_trace_context()
        assert ctx["request_id"] == "req-99"
        assert ctx["job_id"] == "job-77"
        record = logging.LogRecord(
            name="ec_docs",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Authorization: Bearer supersecret123 token=mysecret",
            args=(),
            exc_info=None,
        )
        flt = RedactionFilter()
        assert flt.filter(record) is True
        formatted = JsonlFormatter().format(record)
        parsed = json.loads(formatted)
        assert parsed["request_id"] == "req-99"
        assert parsed["job_id"] == "job-77"
        assert "supersecret123" not in formatted
        assert "mysecret" not in formatted
