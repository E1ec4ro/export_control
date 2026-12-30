import ast
import io
import pathlib
import re
import tokenize
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP_PARTS = {".pytest_cache", "__pycache__", "scratch", "data", "instance", "docs", ".git", ".venv", "venv"}


def _iter_source_files(suffix: str):
    for p in sorted(ROOT.rglob(f"*{suffix}")):
        if any(part in SKIP_PARTS for part in p.parts):
            continue
        yield p


def _scan_js_comments(src: str) -> list[str]:
    found = []
    i, n = 0, len(src)
    regex_prev = set("=([,:;!&|?{}\n")
    last_non_ws = "\n"
    while i < n:
        ch = src[i]
        if ch in ("'", '"', "`"):
            q = ch
            i += 1
            while i < n:
                if src[i] == "\\":
                    i += 2
                elif src[i] == q:
                    i += 1
                    break
                else:
                    i += 1
            last_non_ws = q
        elif ch == "/" and i + 1 < n and src[i + 1] == "/":
            start = i
            while i < n and src[i] != "\n":
                i += 1
            found.append(src[start:i])
        elif ch == "/" and i + 1 < n and src[i + 1] == "*":
            end = src.find("*/", i + 2)
            end_pos = n if end == -1 else end + 2
            found.append(src[i:end_pos])
            i = end_pos
        elif ch == "/" and last_non_ws in regex_prev:
            i += 1
            in_cls = False
            while i < n:
                if src[i] == "\\":
                    i += 2
                elif src[i] == "[":
                    in_cls = True
                    i += 1
                elif src[i] == "]":
                    in_cls = False
                    i += 1
                elif src[i] == "/" and not in_cls:
                    i += 1
                    while i < n and src[i].isalpha():
                        i += 1
                    break
                elif src[i] == "\n":
                    break
                else:
                    i += 1
            last_non_ws = "/"
        else:
            if not ch.isspace():
                last_non_ws = ch
            i += 1
    return found


def _scan_css_comments(src: str) -> list[str]:
    found = []
    i, n = 0, len(src)
    while i < n:
        ch = src[i]
        if ch in ("'", '"'):
            q = ch
            i += 1
            while i < n:
                if src[i] == "\\":
                    i += 2
                elif src[i] == q:
                    i += 1
                    break
                else:
                    i += 1
        elif ch == "/" and i + 1 < n and src[i + 1] == "*":
            end = src.find("*/", i + 2)
            end_pos = n if end == -1 else end + 2
            found.append(src[i:end_pos])
            i = end_pos
        else:
            i += 1
    return found


class NoCommentsInCodeTests(unittest.TestCase):
    def test_python_files_have_no_comments_and_no_docstrings(self):
        offenders = []
        for path in _iter_source_files(".py"):
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(path))
            for tok in tokenize.generate_tokens(io.StringIO(src).readline):
                if tok.type == tokenize.COMMENT:
                    offenders.append(f"{path.relative_to(ROOT)}:{tok.start[0]} {tok.string[:40]}")
                    break
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    if ast.get_docstring(node, clean=False) is not None:
                        lineno = getattr(node, "lineno", 1)
                        offenders.append(f"{path.relative_to(ROOT)}:{lineno} docstring")
                        break
        self.assertEqual(offenders, [], f"Python comments or docstrings found: {offenders[:10]}")

    def test_templates_css_and_js_have_no_comments(self):
        offenders = []
        for path in list(_iter_source_files(".html")):
            txt = path.read_text(encoding="utf-8")
            if re.search(r"<!--[\s\S]*?-->", txt) or re.search(r"\{#[\s\S]*?#\}", txt):
                offenders.append(f"{path.relative_to(ROOT)}:html_or_jinja_comment")
            for style_body in re.findall(r"<style[^>]*>([\s\S]*?)</style>", txt, re.I):
                if _scan_css_comments(style_body):
                    offenders.append(f"{path.relative_to(ROOT)}:css_comment")
                    break
            for js_body in re.findall(r"<script[^>]*>([\s\S]*?)</script>", txt, re.I):
                c = _scan_js_comments(js_body)
                if c:
                    offenders.append(f"{path.relative_to(ROOT)}:js_comment:{c[0][:40]}")
                    break
        for path in list(_iter_source_files(".js")):
            txt = path.read_text(encoding="utf-8")
            c = _scan_js_comments(txt)
            if c:
                offenders.append(f"{path.relative_to(ROOT)}:js_comment:{c[0][:40]}")
        for path in list(_iter_source_files(".css")):
            txt = path.read_text(encoding="utf-8")
            c = _scan_css_comments(txt)
            if c:
                offenders.append(f"{path.relative_to(ROOT)}:css_comment:{c[0][:40]}")
        self.assertEqual(offenders, [], f"HTML/CSS/JS comments found: {offenders}")

    def test_docker_yaml_and_shell_files_have_no_comments(self):
        offenders = []
        for name in ("Dockerfile", ".dockerignore", ".gitignore", "requirements.txt"):
            p = ROOT / name
            if p.exists():
                for idx, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                    if line.lstrip().startswith("#"):
                        offenders.append(f"{name}:{idx}")
        for suffix in (".yml", ".yaml"):
            for path in _iter_source_files(suffix):
                for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    if line.lstrip().startswith("#"):
                        offenders.append(f"{path.relative_to(ROOT)}:{idx}")
        for path in _iter_source_files(".sh"):
            for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if idx == 1 and line.strip() == "#!/usr/bin/env bash":
                    continue
                if line.lstrip().startswith("#"):
                    offenders.append(f"{path.relative_to(ROOT)}:{idx}")
        self.assertEqual(offenders, [], f"Docker/YAML/shell comments found: {offenders}")


if __name__ == "__main__":
    unittest.main()
