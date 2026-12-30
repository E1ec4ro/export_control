from __future__ import annotations

import io
import json
import re
import subprocess
from pathlib import Path

from ec_web.auth import compute_admin_auth_tag
from ec_web.models import ArticleHistory, db


def _admin_session(app, client, csrf: str) -> None:
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_auth_tag"] = compute_admin_auth_tag(
            app.config["SECRET_KEY"],
            app.config["ADMIN_PASSWORD"],
        )
        sess["_csrf_token"] = csrf


def test_utils_esc_escapes_single_quotes_and_html():
    utils_path = Path(__file__).resolve().parent.parent / "static" / "js" / "utils.js"
    script = (
        f"const fs=require('fs');const vm=require('vm');"
        f"const ctx={{window:{{}},globalThis:{{}}}};ctx.window=ctx;ctx.globalThis=ctx;"
        f"vm.runInNewContext(fs.readFileSync({json.dumps(str(utils_path))},'utf8'),ctx);"
        f"const fn=ctx.esc||ctx.window.esc;"
        f"console.log(JSON.stringify(fn(\"<script>'\\\"&>\")));"
    )
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    escaped = json.loads(proc.stdout.strip())
    assert escaped == "&lt;script&gt;&#39;&quot;&amp;&gt;"


def test_index_html_and_js_have_no_inline_onclick_or_inline_scripts(make_user, auth_client):
    active = make_user(email="ui_user@example.com")
    c, _, _ = auth_client(active)
    resp = c.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert not re.search(r"\son(?:click|input|change|keydown|mouseover|mouseout)\s*=", html, re.I)

    for attrs, body in re.findall(r"<script([^>]*)>([\s\S]*?)</script>", html, re.I):
        if "src=" in attrs:
            continue
        assert 'type="application/json"' in attrs
        assert body.strip()

    js_dir = Path(__file__).resolve().parent.parent / "static" / "js"
    for name in ("normative.js", "journal.js", "commission.js", "jobs.js", "main.js"):
        src = (js_dir / name).read_text(encoding="utf-8")
        assert "onclick=" not in src.lower(), f"Inline onclick found in {name}"
        assert "onmouseover=" not in src.lower(), f"Inline onmouseover found in {name}"


def test_upload_logo_rejects_svg_and_checks_magic_bytes(app, make_user, auth_client):
    active = make_user(email="logo_emp@example.com")
    c, _, csrf = auth_client(active)

    non_admin = c.post(
        "/upload_logo",
        data={"logo": (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16), "logo.png")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert non_admin.status_code == 403

    _admin_session(app, c, csrf)

    svg_res = c.post(
        "/upload_logo",
        data={"logo": (io.BytesIO(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"), "logo.svg")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert svg_res.status_code == 400

    disguised_svg = c.post(
        "/upload_logo",
        data={"logo": (io.BytesIO(b"<svg><script>alert(1)</script></svg>"), "logo.png")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert disguised_svg.status_code == 400

    valid_png = c.post(
        "/upload_logo",
        data={"logo": (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32), "brand.png")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert valid_png.status_code == 200
    assert valid_png.get_json()["success"] is True


def test_csp_and_security_headers_and_export_proxies(app, make_user, auth_client, fake_docs):
    active = make_user(email="exp_user@example.com")
    c, user, csrf = auth_client(active)

    home = c.get("/")
    csp = home.headers.get("Content-Security-Policy", "")
    assert "script-src 'self'" in csp
    assert "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    assert home.headers.get("X-Content-Type-Options") == "nosniff"
    assert home.headers.get("X-Frame-Options") == "DENY"

    for endpoint in ("/download_excel", "/download_docx", "/download_voo_docx"):
        res = c.post(endpoint, json={"title": "Тест"}, headers={"X-CSRF-Token": csrf})
        assert res.status_code == 200
        assert res.data.startswith(b"PK\x03\x04")

    storage_dir = Path(app.config["STORAGE_DIR"])
    storage_dir.mkdir(parents=True, exist_ok=True)
    stored_file = storage_dir / "sample_article.docx"
    stored_file.write_bytes(b"PK\x03\x04DOCX_BYTES")

    with app.app_context():
        entry = ArticleHistory(
            user_id=user.id,
            title="Статья с файлом",
            original_filename="sample_article.docx",
            stored_file_path=str(stored_file),
            result_json=json.dumps({"title": "Статья с файлом"}),
        )
        db.session.add(entry)
        db.session.commit()
        entry_id = entry.id

    hl = c.post(
        "/download_highlighted",
        json={"history_id": entry_id, "original_filename": "sample_article.docx", "fstec_analysis": []},
        headers={"X-CSRF-Token": csrf},
    )
    assert hl.status_code == 200
    assert any(call["op"] == "highlight" and call["has_bytes"] for call in fake_docs.calls)


def test_doc_service_client_errors_return_400_or_502_not_500(app, make_user, auth_client):
    from ec_web.clients import ServiceClientError

    active = make_user(email="doc_err@example.com")
    c, _, csrf = auth_client(active)
    app.config["PROPAGATE_EXCEPTIONS"] = False

    def _fail_cert(*args, **kwargs):
        raise ServiceClientError("bad cert", status_code=400)

    def _fail_hl(*args, **kwargs):
        raise ServiceClientError("upstream down", status_code=502)

    app.extensions["doc_client"].parse_author_certificate = _fail_cert
    app.extensions["doc_client"].highlight = _fail_hl

    r_cert = c.post(
        "/api/parse_author_certificate",
        data={"file": (io.BytesIO(b"bad"), "cert.txt")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert r_cert.status_code == 400
    assert r_cert.get_json()["error"] == "Ошибка обработки документа"

    r_hl = c.post(
        "/download_highlighted",
        json={"original_filename": "paper.docx"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_hl.status_code == 502
    assert r_hl.get_json()["error"] == "Ошибка обработки документа"


def test_index_upload_accept_excludes_md(make_user, auth_client):
    active = make_user(email="accept_user@example.com")
    c, _, _ = auth_client(active)
    html = c.get("/").get_data(as_text=True)
    m = re.search(r'<input[^>]*id="file-upload"[^>]*>', html)
    assert m is not None
    tag = m.group(0)
    assert ".md" not in tag
    assert ".pdf,.docx,.doc,.txt,.rtf" in tag

