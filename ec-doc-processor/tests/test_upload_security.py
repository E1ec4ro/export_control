import ast
import io
import pathlib
import subprocess
import sys
import zipfile
import pytest
from docx import Document

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ec_docs.documents import (
    UploadValidationError,
    convert_doc_via_libreoffice,
    extract_document_text,
    validate_uploaded_bytes,
)


def _make_valid_docx_bytes(text: str = "Тестовый документ") -> bytes:
    doc = Document()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_rejects_fake_pdf_html():
    with pytest.raises(UploadValidationError):
        validate_uploaded_bytes(b"<html><body>not a pdf</body></html>", "report.pdf")


def test_accepts_valid_pdf_magic():
    ext = validate_uploaded_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n", "article.PDF")
    assert ext == ".pdf"


def test_rejects_disallowed_extension():
    with pytest.raises(UploadValidationError):
        validate_uploaded_bytes(b"console.log(1)", "script.js")
    with pytest.raises(UploadValidationError):
        validate_uploaded_bytes(b"<html></html>", "page.html")


def test_rejects_empty_bytes():
    with pytest.raises(UploadValidationError):
        validate_uploaded_bytes(b"", "empty.txt")


def test_rejects_docx_zip_bomb_over_50mb():
    buf = io.BytesIO()
    big_xml = b"<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>" + (b"A" * (51 * 1024 * 1024)) + b"</w:document>"
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", big_xml)
    with pytest.raises(UploadValidationError):
        validate_uploaded_bytes(buf.getvalue(), "bomb.docx")


def test_rejects_docx_too_many_entries():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", b"<w:document/>")
        for i in range(105):
            zf.writestr(f"extra_{i}.xml", b"<x/>")
    with pytest.raises(UploadValidationError):
        validate_uploaded_bytes(buf.getvalue(), "many.docx")


def test_rejects_docx_missing_word_document_xml():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("other.xml", b"<x/>")
    with pytest.raises(UploadValidationError):
        validate_uploaded_bytes(buf.getvalue(), "invalid.docx")


def test_accepts_valid_docx():
    ext = validate_uploaded_bytes(_make_valid_docx_bytes(), "valid.docx")
    assert ext == ".docx"


def test_doc_magic_bytes():
    assert validate_uploaded_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32, "a.doc") == ".doc"
    assert validate_uploaded_bytes(_make_valid_docx_bytes(), "b.doc") == ".doc"
    assert validate_uploaded_bytes(b"{\\rtf1\\ansi test}", "c.doc") == ".doc"
    with pytest.raises(UploadValidationError):
        validate_uploaded_bytes(b"MZ\x90\x00not_a_doc", "d.doc")


def test_rtf_magic_bytes():
    assert validate_uploaded_bytes(b"{\\rtf1\\ansi hello}", "sample.rtf") == ".rtf"
    with pytest.raises(UploadValidationError):
        validate_uploaded_bytes(b"plain text", "sample.rtf")


def test_txt_validation_utf8_cp1251_and_nul():
    assert validate_uploaded_bytes("Привет мир".encode("utf-8"), "note.txt") == ".txt"
    assert validate_uploaded_bytes("Привет мир".encode("cp1251"), "note_cp.txt") == ".txt"
    with pytest.raises(UploadValidationError):
        validate_uploaded_bytes(b"hello\x00world", "bad.txt")


def test_defusedxml_blocks_xxe_in_docx_fallback():
    xxe_xml = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b'<w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", b"<Types/>")
        zf.writestr("word/document.xml", xxe_xml)
    result = extract_document_text(buf.getvalue(), "xxe.docx")
    assert "root:" not in result["text"]


def test_libreoffice_uses_unique_per_invocation_user_installation(monkeypatch, tmp_path):
    doc_file = tmp_path / "sample.doc"
    doc_file.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32)
    observed_profiles = []

    def fake_run(cmd, **kwargs):
        profile_arg = next((a for a in cmd if a.startswith("-env:UserInstallation=")), None)
        assert profile_arg is not None
        assert profile_arg.startswith("-env:UserInstallation=file://")
        observed_profiles.append(profile_arg)
        outdir = cmd[cmd.index("--outdir") + 1]
        out_docx = pathlib.Path(outdir) / "sample.docx"
        out_docx.write_bytes(_make_valid_docx_bytes("converted"))
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    p1 = convert_doc_via_libreoffice(str(doc_file))
    p2 = convert_doc_via_libreoffice(str(doc_file))
    try:
        assert p1 is not None and pathlib.Path(p1).exists()
        assert p2 is not None and pathlib.Path(p2).exists()
        assert len(observed_profiles) == 2
        assert observed_profiles[0] != observed_profiles[1]
    finally:
        for p in (p1, p2):
            if p and pathlib.Path(p).exists():
                pathlib.Path(p).unlink()


def test_ast_zero_imports_of_app_or_ec_core_in_ec_docs():
    ec_docs_dir = ROOT / "ec_docs"
    forbidden = []
    for py_file in sorted(ec_docs_dir.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top in ("app", "ec_core"):
                        forbidden.append(f"{py_file.name}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = (node.module or "").split(".", 1)[0]
                if mod in ("app", "ec_core"):
                    forbidden.append(f"{py_file.name}: from {node.module}")
    assert forbidden == []
