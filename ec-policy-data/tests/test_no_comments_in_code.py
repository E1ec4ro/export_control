from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "data",
    "build",
    "dist",
}

AST_DOCSTRING_NODES = (
    ast.Module,
    ast.ClassDef,
    ast.FunctionDef,
    ast.AsyncFunctionDef,
)


def _iter_repo_files(root: Path) -> list[Path]:
    collected: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        collected.append(path)
    return collected


def _check_python_file(path: Path) -> list[str]:
    errors: list[str] = []
    source = path.read_text(encoding="utf-8")
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.COMMENT:
            errors.append(f"{path}:{tok.start[0]}: tokenize.COMMENT found: {tok.string!r}")
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, AST_DOCSTRING_NODES):
            doc = ast.get_docstring(node, clean=False)
            if doc is not None:
                lineno = getattr(node, "lineno", 1)
                errors.append(f"{path}:{lineno}: docstring found on {type(node).__name__}")
    return errors


def _strip_quoted_segments(line: str) -> str:
    result: list[str] = []
    quote: str | None = None
    escaped = False
    for ch in line:
        if escaped:
            escaped = False
            if quote is None:
                result.append(ch)
            continue
        if ch == "\\" and quote is not None:
            escaped = True
            continue
        if quote is not None:
            if ch == quote:
                quote = None
            continue
        if ch in ('"', "'", "`"):
            quote = ch
            continue
        result.append(ch)
    return "".join(result)


def _check_hash_comment_lines(path: Path, allow_first_line_shebang: bool = False) -> list[str]:
    errors: list[str] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for idx, line in enumerate(lines, start=1):
        if allow_first_line_shebang and idx == 1 and line.startswith("#!"):
            continue
        unquoted = _strip_quoted_segments(line)
        stripped = unquoted.lstrip()
        if stripped.startswith("#") or re.search(r"\s#", unquoted):
            errors.append(f"{path}:{idx}: hash comment found")
    return errors


def _check_html_file(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    if "<!--" in text or "-->" in text:
        errors.append(f"{path}: HTML comment marker found")
    if "{#" in text or "#}" in text:
        errors.append(f"{path}: Jinja comment marker found")
    return errors


def _check_js_or_css_file(path: Path, allow_double_slash: bool) -> list[str]:
    errors: list[str] = []
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        unquoted = _strip_quoted_segments(line)
        if "/*" in unquoted or "*/" in unquoted:
            errors.append(f"{path}:{idx}: block comment marker found")
        if allow_double_slash and "//" in unquoted:
            errors.append(f"{path}:{idx}: line comment marker found")
    return errors


def find_comment_violations(root: Path = ROOT) -> list[str]:
    violations: list[str] = []
    for path in _iter_repo_files(root):
        name = path.name
        suffix = path.suffix.lower()
        if suffix == ".py":
            violations.extend(_check_python_file(path))
        elif suffix == ".sh":
            violations.extend(_check_hash_comment_lines(path, allow_first_line_shebang=True))
        elif suffix in (".yml", ".yaml") or name == "Dockerfile" or name.startswith("Dockerfile."):
            violations.extend(_check_hash_comment_lines(path, allow_first_line_shebang=False))
        elif suffix in (".html", ".htm"):
            violations.extend(_check_html_file(path))
        elif suffix == ".css":
            violations.extend(_check_js_or_css_file(path, allow_double_slash=False))
        elif suffix == ".js":
            violations.extend(_check_js_or_css_file(path, allow_double_slash=True))
    return violations


def test_zero_comments_and_zero_docstrings_across_repo() -> None:
    violations = find_comment_violations(ROOT)
    assert not violations, "\n".join(violations)


def test_comment_detector_catches_all_disallowed_forms(tmp_path: Path) -> None:
    (tmp_path / "with_comment.py").write_text("x = 1  " + "# bad\n", encoding="utf-8")
    (tmp_path / "with_doc.py").write_text('"""bad"""\ndef f():\n    """bad"""\n    pass\n', encoding="utf-8")
    (tmp_path / "bad.yml").write_text("key: val\n" + "# bad\n", encoding="utf-8")
    (tmp_path / "Dockerfile").write_text("FROM python:3.12\n" + "# bad\n", encoding="utf-8")
    (tmp_path / "good.sh").write_text("#!/usr/bin/env bash\necho ok\n", encoding="utf-8")
    (tmp_path / "bad.sh").write_text("#!/usr/bin/env bash\n" + "# bad\n", encoding="utf-8")
    (tmp_path / "bad.html").write_text("<div>" + "<!-- bad -->" + "</div>\n", encoding="utf-8")
    (tmp_path / "bad.css").write_text("body { " + "/* bad */" + " }\n", encoding="utf-8")
    (tmp_path / "bad.js").write_text("const a = 1; " + "// bad\n", encoding="utf-8")

    violations = find_comment_violations(tmp_path)
    joined = "\n".join(violations)
    assert "with_comment.py" in joined
    assert "with_doc.py" in joined
    assert "bad.yml" in joined
    assert "Dockerfile" in joined
    assert "bad.sh" in joined
    assert "good.sh" not in joined
    assert "bad.html" in joined
    assert "bad.css" in joined
    assert "bad.js" in joined

