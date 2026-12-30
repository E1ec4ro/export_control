from __future__ import annotations

import subprocess
from pathlib import Path


def test_all_js_files_pass_node_syntax_check():
    root = Path(__file__).resolve().parent.parent
    js_files = sorted((root / "static" / "js").glob("*.js"))
    assert len(js_files) == 8
    for path in js_files:
        proc = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
        assert proc.returncode == 0, f"Syntax error in {path.name}: {proc.stderr}"

    fstec_js = root / "static" / "fstec_risk.js"
    proc = subprocess.run(["node", "--check", str(fstec_js)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_templates_render_with_required_russian_labels(app, client, make_user, auth_client):
    login_html = client.get("/login").get_data(as_text=True)
    assert "Анализ Экспортного Контроля" in login_html
    assert "Вход в рабочий аккаунт сотрудника" in login_html

    reg_html = client.get("/register").get_data(as_text=True)
    assert "Создать аккаунт сотрудника" in reg_html

    active = make_user(email="tpl_user@example.com")
    c, _, _ = auth_client(active)
    index_html = c.get("/").get_data(as_text=True)

    assert "Анализ статьи" in index_html
    assert "Журнал проверок" in index_html
    assert "Актуальные нормативные документы" in index_html
    assert "Прикрепить авторскую справку" in index_html
    assert "Режим ПО и КИИ" in index_html

    js_main = (Path(__file__).resolve().parent.parent / "static" / "js" / "main.js").read_text(encoding="utf-8")
    assert "Заменить файл" in js_main

    for forbidden_emoji in ("🏠", "📋", "📚"):
        assert forbidden_emoji not in index_html

