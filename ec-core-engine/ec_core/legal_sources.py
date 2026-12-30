from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from .policy_store import resolve_data_dir

_SAFE_DOC_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.txt$")
_LOCK = threading.RLock()
_LOGGER = logging.getLogger("ec_core.observability")

_DEFAULT_SOURCES_PATH = str(resolve_data_dir() / "legal_sources.json")
_LEGAL_SOURCES_PATH = _DEFAULT_SOURCES_PATH


def _current_sources_path() -> Path:
    if _LEGAL_SOURCES_PATH != _DEFAULT_SOURCES_PATH:
        return Path(_LEGAL_SOURCES_PATH)
    return resolve_data_dir() / "legal_sources.json"


def _resolve_safe_data_path(filename: str) -> Path:
    if not isinstance(filename, str) or not filename or "\x00" in filename:
        raise ValueError("Invalid normative document filename")
    if filename.startswith(("/", "\\")) or "/" in filename or "\\" in filename:
        raise ValueError("Path separators are not allowed in normative document filename")
    parsed = Path(filename)
    if parsed.is_absolute() or ".." in parsed.parts:
        raise ValueError("Path traversal and absolute paths are forbidden")
    if not _SAFE_DOC_FILENAME_RE.match(filename):
        raise ValueError("Normative document filename must match ^[A-Za-z0-9_.-]+\\.txt$")
    data_dir = _current_sources_path().parent.resolve()
    candidate = (data_dir / filename).resolve()
    if candidate.parent != data_dir:
        raise ValueError("Resolved path escapes data directory")
    return candidate


def _resolve_readable_data_path(filename: str) -> Path:
    if isinstance(filename, str) and filename.lower().endswith(".rtf"):
        if not filename or "\x00" in filename or filename.startswith(("/", "\\")) or "/" in filename or "\\" in filename:
            raise ValueError("Invalid normative RTF filename")
        parsed = Path(filename)
        if parsed.is_absolute() or ".." in parsed.parts:
            raise ValueError("Path traversal and absolute paths are forbidden")
        data_dir = _current_sources_path().parent.resolve()
        candidate = (data_dir / filename).resolve()
        if candidate.parent != data_dir:
            raise ValueError("Resolved path escapes data directory")
        return candidate
    return _resolve_safe_data_path(filename)


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError as cleanup_exc:
                _LOGGER.warning(
                    "Failed to remove temporary file: %s",
                    cleanup_exc,
                    extra={"event": "legal_sources_tmp_cleanup_failed"},
                )
        raise


def _load_raw_data() -> Dict[str, Any]:
    with _LOCK:
        path = _current_sources_path()
        if not path.exists():
            return {"schema_version": 1, "sources": []}
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            _LOGGER.warning(
                "Failed to load legal_sources.json: %s",
                exc,
                extra={"event": "legal_sources_load_failed"},
            )
            return {"schema_version": 1, "sources": []}


def _save_raw_data(data: Dict[str, Any]) -> bool:
    with _LOCK:
        path = _current_sources_path()
        try:
            serialized = json.dumps(data, ensure_ascii=False, indent=2)
            _atomic_write_text(path, serialized)
            return True
        except Exception as exc:
            _LOGGER.error(
                "Failed to save legal_sources.json: %s",
                exc,
                extra={"event": "legal_sources_save_failed"},
            )
            return False


def get_normative_docs() -> List[Dict[str, Any]]:
    with _LOCK:
        data = _load_raw_data()
        sources = data.get("sources", [])
        changed = False
        for s in sources:
            if "enabled" not in s:
                s["enabled"] = True
                changed = True
        if changed:
            _save_raw_data(data)
        return sources


def set_normative_doc_status(doc_id: str, enabled: bool) -> bool:
    with _LOCK:
        data = _load_raw_data()
        sources = data.get("sources", [])
        found = False
        doc_id_clean = str(doc_id).strip()
        for s in sources:
            if str(s.get("id")).strip() == doc_id_clean:
                s["enabled"] = bool(enabled)
                found = True
                break
        if found:
            return _save_raw_data(data)
        return False


def is_normative_doc_enabled(identifier_or_text: str) -> bool:
    if not identifier_or_text:
        return True
    text = str(identifier_or_text).strip()
    docs = get_normative_docs()

    for d in docs:
        d_id = str(d.get("id", "")).strip()
        if d_id.lower() == text.lower():
            return bool(d.get("enabled", True))

    for d in docs:
        if d.get("enabled", True) is False:
            d_id = str(d.get("id", "")).strip()
            if d_id.isdigit():
                if re.search(r"\b" + re.escape(d_id) + r"\b", text):
                    return False
            elif d_id.upper().startswith("FSTEC-"):
                num = d_id.split("-", 1)[1]
                if (
                    re.search(r"(?:приказ|фстэк).*?\b" + re.escape(num) + r"\b", text, re.IGNORECASE)
                    or re.search(r"\b" + re.escape(d_id) + r"\b", text, re.IGNORECASE)
                    or re.search(r"\b" + re.escape(num) + r"\b", text)
                ):
                    return False
            else:
                if d_id.lower() in text.lower():
                    return False
    return True


def update_normative_doc(doc_id: str, title: Optional[str] = None, revision: Optional[str] = None) -> bool:
    with _LOCK:
        data = _load_raw_data()
        sources = data.get("sources", [])
        found = False
        doc_id_clean = str(doc_id).strip()
        for s in sources:
            if str(s.get("id")).strip() == doc_id_clean:
                if title is not None:
                    s["title"] = str(title).strip()
                if revision is not None:
                    s["revision"] = str(revision).strip()
                found = True
                break
        if found:
            return _save_raw_data(data)
        return False


def add_normative_doc(
    doc_id: str,
    title: str,
    revision: str = "",
    filename: str = "",
    file_content: str = "",
    enabled: bool = True,
) -> bool:
    with _LOCK:
        doc_id_clean = str(doc_id).strip()
        if not doc_id_clean:
            return False

        if not filename:
            safe_name = "".join(c for c in doc_id_clean if c.isalnum() or c in ("-", "_", "."))
            if not safe_name:
                return False
            filename = f"{safe_name}.txt"
        else:
            filename = str(filename).strip()

        target_path = _resolve_safe_data_path(filename)

        data = _load_raw_data()
        sources = data.get("sources", [])

        for s in sources:
            if str(s.get("id")).strip().lower() == doc_id_clean.lower():
                s["title"] = str(title).strip() or s.get("title", "")
                s["revision"] = str(revision).strip() or s.get("revision", "")
                s["local_text"] = filename
                s["enabled"] = bool(enabled)
                ok = _save_raw_data(data)
                if ok and file_content:
                    try:
                        _atomic_write_text(target_path, file_content)
                    except Exception as exc:
                        _LOGGER.error(
                            "Failed to write normative doc content: %s",
                            exc,
                            extra={"event": "legal_sources_doc_write_failed"},
                        )
                        return False
                return ok

        new_doc = {
            "id": doc_id_clean,
            "title": str(title).strip() or f"Документ {doc_id_clean}",
            "revision": str(revision).strip() or "Пользовательская редакция",
            "local_text": filename,
            "searchable": True,
            "enabled": bool(enabled),
        }
        sources.append(new_doc)
        data["sources"] = sources
        ok = _save_raw_data(data)
        if ok and file_content:
            try:
                _atomic_write_text(target_path, file_content)
            except Exception as exc:
                _LOGGER.error(
                    "Failed to write normative doc content: %s",
                    exc,
                    extra={"event": "legal_sources_doc_write_failed"},
                )
                return False
        return ok


def delete_normative_doc(doc_id: str) -> bool:
    with _LOCK:
        data = _load_raw_data()
        sources = data.get("sources", [])
        doc_id_clean = str(doc_id).strip().lower()
        new_sources = [s for s in sources if str(s.get("id")).strip().lower() != doc_id_clean]
        if len(new_sources) != len(sources):
            data["sources"] = new_sources
            return _save_raw_data(data)
        return False


def filter_candidates_by_active_docs(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not candidates:
        return []
    filtered = []
    for c in candidates:
        decree = str(c.get("decree") or "").strip()
        section = str(c.get("section") or "").strip()
        clause = str(c.get("clause") or "").strip()
        doc_id = str(c.get("id") or "").strip()

        excluded = False
        for ref in (decree, section, clause, doc_id):
            if ref and not is_normative_doc_enabled(ref):
                excluded = True
                break
        if excluded:
            continue
        filtered.append(c)
    return filtered


def get_normative_doc_file_content(doc_id: str) -> Optional[Dict[str, Any]]:
    docs = get_normative_docs()
    doc_id_clean = str(doc_id).strip()
    target_doc = None
    for d in docs:
        if str(d.get("id")).strip() == doc_id_clean:
            target_doc = d
            break
    if not target_doc:
        return None
    local_text = target_doc.get("local_text")
    if not local_text:
        return None
    file_path = _resolve_readable_data_path(str(local_text))
    if not file_path.exists():
        return {"filename": local_text, "content": "", "found": False}
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
    except UnicodeDecodeError:
        try:
            with open(file_path, "r", encoding="cp1251") as f:
                content = f.read()
        except Exception as e:
            _LOGGER.warning(
                "Failed to decode normative doc in cp1251: %s",
                e,
                extra={"event": "legal_sources_doc_read_failed"},
            )
            content = f"Ошибка чтения файла: {e}"
    except Exception as e:
        _LOGGER.warning(
            "Failed to read normative doc: %s",
            e,
            extra={"event": "legal_sources_doc_read_failed"},
        )
        content = f"Ошибка чтения файла: {e}"
    return {"filename": local_text, "content": content, "found": True}


def save_normative_doc_file_content(doc_id: str, new_content: str) -> bool:
    with _LOCK:
        docs = get_normative_docs()
        doc_id_clean = str(doc_id).strip()
        target_doc = None
        for d in docs:
            if str(d.get("id")).strip() == doc_id_clean:
                target_doc = d
                break
        if not target_doc:
            return False
        local_text = target_doc.get("local_text")
        if not local_text:
            return False
        file_path = _resolve_safe_data_path(str(local_text))
        try:
            _atomic_write_text(file_path, new_content)
            return True
        except Exception as exc:
            _LOGGER.error(
                "Failed to save normative doc content: %s",
                exc,
                extra={"event": "legal_sources_doc_write_failed"},
            )
            return False
