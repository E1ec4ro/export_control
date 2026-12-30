from __future__ import annotations

import json
import os
import re
import threading
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import DEFAULT_PROMPT_CONTENT, DEFAULT_SETTINGS, get_default_ollama_model

_COMMISSION_LOCK = threading.RLock()
_POLICY_LOCK = threading.RLock()
_SETTINGS_LOCK = threading.RLock()
_SAFE_DOC_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.txt$")
_ALLOWED_PUB_MODES = frozenset({
    "Открытое опубликование",
    "Не предназначено для открытого опубликования",
    "Требуется дополнительная экспертиза",
})
_SECRET_SETTINGS_KEYS = ("api_key", "apikey", "secret", "token", "password", "passwd", "database_url")

DEFAULT_COMMISSION_PROFILES: dict[str, dict[str, Any]] = {
    "Институт энергетики и автоматизированных систем": {
        "institution": "Институт энергетики и автоматизированных систем",
        "director": "А.В. Варганов",
        "director_title": "директор института энергетики и автоматизированных систем",
        "commission_order": "приказ № 105/ОД от 15.02.2024 г.",
        "izek_code": "15",
        "expert_group_leader": "Варганов А.В.",
        "commission": "Комиссия внутреннего экспортного контроля организации",
        "experts": [
            {"fio": "Ю.Н. Кондрашова", "position": "зам. директора ИЭиАС по НР"},
            {"fio": "А.А. Николаев", "position": "зав. кафедрой АЭПиМ"},
            {"fio": "Е.А. Панова", "position": "зав. кафедрой ЭСРЗ"},
        ],
        "commission_members": ["Ю.Н. Кондрашова", "А.А. Николаев", "Е.А. Панова"],
        "publication_mode": "Открытое опубликование",
        "expert_recommendation": "",
    },
    "Институт металлургии, машиностроения и материалообработки": {
        "institution": "Институт металлургии, машиностроения и материалообработки",
        "director": "А.С. Савинов",
        "director_title": "директор института металлургии, машиностроения и материалообработки",
        "commission_order": "приказ № 108/ОД от 18.02.2024 г.",
        "izek_code": "16",
        "expert_group_leader": "Корчунов А.Г.",
        "commission": "Комиссия внутреннего экспортного контроля организации",
        "experts": [
            {"fio": "М.В. Андросенко", "position": "зам. директора ИМММ по НР"},
            {"fio": "С.В. Юдина", "position": "зам. директора ИМММ по УР"},
            {"fio": "А.С. Харченко", "position": "зав. кафедрой МиС"},
        ],
        "commission_members": ["М.В. Андросенко", "С.В. Юдина", "А.С. Харченко", "А.Б. Моллер", "С.И. Платов"],
        "publication_mode": "Открытое опубликование",
        "expert_recommendation": "",
    },
    "Институт горного дела и транспорта": {
        "institution": "Институт горного дела и транспорта",
        "director": "С.Е. Гавришев",
        "director_title": "директор института горного дела и транспорта",
        "commission_order": "приказ № 109/ОД от 18.02.2024 г.",
        "izek_code": "17",
        "expert_group_leader": "Гавришев С.Е.",
        "commission": "Комиссия внутреннего экспортного контроля организации",
        "experts": [
            {"fio": "А.А. Корнилов", "position": "зам. директора ИГДиТ по НР"},
            {"fio": "М.В. Пыталев", "position": "доцент каф. ГМиТТ"},
            {"fio": "К.В. Бурмистров", "position": "зав. кафедрой РМПИ"},
        ],
        "commission_members": ["А.А. Корнилов", "М.В. Пыталев", "К.В. Бурмистров"],
        "publication_mode": "Открытое опубликование",
        "expert_recommendation": "",
    },
    "Институт строительства, архитектуры и искусства": {
        "institution": "Институт строительства, архитектуры и искусства",
        "director": "А.С. Федосихин",
        "director_title": "директор института строительства, архитектуры и искусства",
        "commission_order": "приказ № 110/ОД от 18.02.2024 г.",
        "izek_code": "18",
        "expert_group_leader": "Федосихин А.С.",
        "commission": "Комиссия внутреннего экспортного контроля организации",
        "experts": [
            {"fio": "К.М. Воронин", "position": "зам. директора ИСАиИ по НР"},
            {"fio": "О.А. Вахрушева", "position": "доцент каф. СПиЭН"},
            {"fio": "М.В. Григорьев", "position": "доцент каф. СКиМ"},
        ],
        "commission_members": ["К.М. Воронин", "О.А. Вахрушева", "М.В. Григорьев"],
        "publication_mode": "Открытое опубликование",
        "expert_recommendation": "",
    },
    "Институт естествознания и стандартизации": {
        "institution": "Институт естествознания и стандартизации",
        "director": "Н.Н. Зеркина",
        "director_title": "директор института естествознания и стандартизации",
        "commission_order": "приказ № 111/ОД от 18.02.2024 г.",
        "izek_code": "19",
        "expert_group_leader": "Зеркина Н.Н.",
        "commission": "Комиссия внутреннего экспортного контроля организации",
        "experts": [
            {"fio": "О.В. Зеркина", "position": "зам. директора ИЕиС по НР"},
            {"fio": "Е.В. Чернова", "position": "доцент каф. ПиПМ"},
            {"fio": "А.В. Макаров", "position": "зав. кафедрой ФиХ"},
        ],
        "commission_members": ["О.В. Зеркина", "Е.В. Чернова", "А.В. Макаров"],
        "publication_mode": "Открытое опубликование",
        "expert_recommendation": "",
    },
    "Институт гуманитарного образования": {
        "institution": "Институт гуманитарного образования",
        "director": "Т.Е. Абрамзон",
        "director_title": "директор института гуманитарного образования",
        "commission_order": "приказ № 112/ОД от 18.02.2024 г.",
        "izek_code": "20",
        "expert_group_leader": "Абрамзон Т.Е.",
        "commission": "Комиссия внутреннего экспортного контроля организации",
        "experts": [
            {"fio": "С.В. Рудакова", "position": "зам. директора ИГО по НР"},
            {"fio": "Е.А. Баранова", "position": "доцент каф. филологии"},
            {"fio": "Н.В. Постникова", "position": "доцент каф. ВД"},
        ],
        "commission_members": ["С.В. Рудакова", "Е.А. Баранова", "Н.В. Постникова"],
        "publication_mode": "Открытое опубликование",
        "expert_recommendation": "",
    },
}


def atomic_write_text(path: Path, content: str) -> None:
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
            except OSError:
                pass
        raise


def atomic_write_json(path: Path, payload: Any) -> None:
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2))


def _resolve_safe_data_path(data_dir: Path, filename: str) -> Path:
    if not isinstance(filename, str) or not filename or "\x00" in filename:
        raise ValueError("Invalid normative document filename")
    if filename.startswith(("/", "\\")) or "/" in filename or "\\" in filename:
        raise ValueError("Path separators are not allowed in normative document filename")
    parsed = Path(filename)
    if parsed.is_absolute() or ".." in parsed.parts:
        raise ValueError("Path traversal and absolute paths are forbidden")
    if not _SAFE_DOC_FILENAME_RE.match(filename):
        raise ValueError("Normative document filename must match ^[A-Za-z0-9_.-]+\\.txt$")
    root = data_dir.resolve()
    candidate = (root / filename).resolve()
    if candidate.parent != root:
        raise ValueError("Resolved path escapes data directory")
    return candidate


def _resolve_readable_data_path(data_dir: Path, filename: str) -> Path:
    if isinstance(filename, str) and filename.lower().endswith(".rtf"):
        if not filename or "\x00" in filename or filename.startswith(("/", "\\")) or "/" in filename or "\\" in filename:
            raise ValueError("Invalid normative RTF filename")
        parsed = Path(filename)
        if parsed.is_absolute() or ".." in parsed.parts:
            raise ValueError("Path traversal and absolute paths are forbidden")
        root = data_dir.resolve()
        candidate = (root / filename).resolve()
        if candidate.parent != root:
            raise ValueError("Resolved path escapes data directory")
        return candidate
    return _resolve_safe_data_path(data_dir, filename)


def validate_commission_profile(institution: str, raw_profile: dict[str, Any]) -> dict[str, Any]:
    inst = str(institution or "").strip()
    if not inst or inst == "__custom__" or len(inst) > 256:
        raise ValueError("Укажите корректное наименование института или подразделения")
    if not isinstance(raw_profile, dict):
        raise ValueError("Профиль комиссии должен быть JSON-объектом")

    experts_in = raw_profile.get("experts") or []
    if not isinstance(experts_in, list) or len(experts_in) > 30:
        raise ValueError("Поле experts должно быть списком (не более 30 записей)")
    clean_experts: list[dict[str, str]] = []
    for item in experts_in:
        if not isinstance(item, dict):
            raise ValueError("Каждый эксперт должен быть объектом {fio, position}")
        fio = str(item.get("fio") or item.get("name") or "").strip()[:256]
        pos = str(item.get("position") or item.get("role") or "").strip()[:256]
        if fio or pos:
            clean_experts.append({"fio": fio, "position": pos})

    members_in = raw_profile.get("commission_members") or []
    if not isinstance(members_in, list) or len(members_in) > 30:
        raise ValueError("Поле commission_members должно быть списком")
    clean_members = [str(m).strip()[:256] for m in members_in if str(m).strip()]

    pub_mode = str(raw_profile.get("publication_mode") or "Открытое опубликование").strip()
    if pub_mode not in _ALLOWED_PUB_MODES:
        pub_mode = "Открытое опубликование"

    return {
        "institution": inst,
        "director": str(raw_profile.get("director") or "").strip()[:256],
        "director_title": str(raw_profile.get("director_title") or "").strip()[:256],
        "commission_order": str(raw_profile.get("commission_order") or "").strip()[:256],
        "izek_code": str(raw_profile.get("izek_code") or "").strip()[:64],
        "expert_group_leader": str(raw_profile.get("expert_group_leader") or "").strip()[:256],
        "commission": str(
            raw_profile.get("commission") or "Комиссия внутреннего экспортного контроля организации"
        ).strip()[:512],
        "experts": clean_experts,
        "commission_members": clean_members,
        "publication_mode": pub_mode,
        "expert_recommendation": str(raw_profile.get("expert_recommendation") or "").strip()[:2000],
    }


def _seed_file_if_missing(target_path: Path, seed_dir: Path | None, seed_filename: str | None = None) -> None:
    if target_path.is_file() or seed_dir is None:
        return
    name = seed_filename or target_path.name
    seed_path = seed_dir / name
    try:
        if seed_path.is_file() and seed_path.resolve() != target_path.resolve():
            atomic_write_text(target_path, seed_path.read_text(encoding="utf-8"))
    except OSError:
        pass


def _normative_docs_write_dir(data_dir: Path, seed_dir: Path | None) -> Path:
    if seed_dir is not None and seed_dir.resolve() != data_dir.resolve():
        return data_dir / "normative_docs"
    return data_dir


def load_commission_profiles(profiles_path: Path, seed_dir: Path | None = None) -> dict[str, Any]:
    with _COMMISSION_LOCK:
        _seed_file_if_missing(profiles_path, seed_dir, "commission_profiles.json")
        stored: dict[str, Any] = {}
        if profiles_path.is_file():
            try:
                raw = json.loads(profiles_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    stored = raw
            except (OSError, ValueError):
                stored = {}
        deleted = set(stored.get("deleted") or [])
        saved = stored.get("profiles") if isinstance(stored.get("profiles"), dict) else {}
        merged: dict[str, dict[str, Any]] = {}
        for inst, prof in DEFAULT_COMMISSION_PROFILES.items():
            if inst not in deleted:
                merged[inst] = deepcopy(prof)
        for inst, prof in saved.items():
            if isinstance(inst, str) and inst.strip() and isinstance(prof, dict):
                merged[inst.strip()] = prof
        return {
            "profiles": merged,
            "deleted": sorted(deleted),
            "updated_at": stored.get("updated_at"),
            "updated_by": stored.get("updated_by"),
        }


def save_commission_profile(
    profiles_path: Path,
    institution: str,
    raw_profile: dict[str, Any],
    actor: str,
) -> dict[str, Any]:
    clean_profile = validate_commission_profile(institution, raw_profile)
    inst = clean_profile["institution"]
    with _COMMISSION_LOCK:
        stored: dict[str, Any] = {}
        if profiles_path.is_file():
            try:
                raw = json.loads(profiles_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    stored = raw
            except (OSError, ValueError):
                stored = {}
        saved = stored.get("profiles") if isinstance(stored.get("profiles"), dict) else {}
        saved[inst] = clean_profile
        deleted = [d for d in (stored.get("deleted") or []) if d != inst]
        state = {
            "profiles": saved,
            "deleted": deleted,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "updated_by": actor,
        }
        atomic_write_json(profiles_path, state)
    return load_commission_profiles(profiles_path)


def delete_commission_profile(profiles_path: Path, institution: str, actor: str) -> dict[str, Any]:
    inst = str(institution or "").strip()
    if not inst or inst == "__custom__":
        raise ValueError("Укажите подразделение для удаления")
    with _COMMISSION_LOCK:
        stored: dict[str, Any] = {}
        if profiles_path.is_file():
            try:
                raw = json.loads(profiles_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    stored = raw
            except (OSError, ValueError):
                stored = {}
        saved = stored.get("profiles") if isinstance(stored.get("profiles"), dict) else {}
        saved.pop(inst, None)
        deleted = list(stored.get("deleted") or [])
        if inst in DEFAULT_COMMISSION_PROFILES and inst not in deleted:
            deleted.append(inst)
        state = {
            "profiles": saved,
            "deleted": deleted,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "updated_by": actor,
        }
        atomic_write_json(profiles_path, state)
    return load_commission_profiles(profiles_path)


def _load_legal_sources(data_dir: Path, seed_dir: Path | None = None) -> dict[str, Any]:
    path = data_dir / "legal_sources.json"
    _seed_file_if_missing(path, seed_dir, "legal_sources.json")
    if not path.is_file():
        return {"schema_version": 1, "sources": []}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {"schema_version": 1, "sources": []}
    except (OSError, ValueError):
        return {"schema_version": 1, "sources": []}


def _save_legal_sources(data_dir: Path, data: dict[str, Any]) -> bool:
    path = data_dir / "legal_sources.json"
    atomic_write_json(path, data)
    return True


def get_normative_docs(data_dir: Path, seed_dir: Path | None = None) -> list[dict[str, Any]]:
    with _POLICY_LOCK:
        data = _load_legal_sources(data_dir, seed_dir=seed_dir)
        sources = data.get("sources", [])
        changed = False
        for s in sources:
            if "enabled" not in s:
                s["enabled"] = True
                changed = True
        if changed:
            _save_legal_sources(data_dir, data)
        return sources


def set_normative_doc_status(data_dir: Path, doc_id: str, enabled: bool, seed_dir: Path | None = None) -> bool:
    with _POLICY_LOCK:
        data = _load_legal_sources(data_dir, seed_dir=seed_dir)
        sources = data.get("sources", [])
        clean = str(doc_id).strip()
        for s in sources:
            if str(s.get("id")).strip() == clean:
                s["enabled"] = bool(enabled)
                return _save_legal_sources(data_dir, data)
        return False


def update_normative_doc(
    data_dir: Path,
    doc_id: str,
    title: str | None = None,
    revision: str | None = None,
    seed_dir: Path | None = None,
) -> bool:
    with _POLICY_LOCK:
        data = _load_legal_sources(data_dir, seed_dir=seed_dir)
        sources = data.get("sources", [])
        clean = str(doc_id).strip()
        for s in sources:
            if str(s.get("id")).strip() == clean:
                if title is not None:
                    s["title"] = str(title).strip()
                if revision is not None:
                    s["revision"] = str(revision).strip()
                return _save_legal_sources(data_dir, data)
        return False


def add_normative_doc(
    data_dir: Path,
    doc_id: str,
    title: str,
    revision: str = "",
    filename: str = "",
    file_content: str = "",
    enabled: bool = True,
    seed_dir: Path | None = None,
) -> bool:
    with _POLICY_LOCK:
        clean_id = str(doc_id).strip()
        if not clean_id:
            raise ValueError("Не указан идентификатор документа")
        if not filename:
            safe_name = "".join(c for c in clean_id if c.isalnum() or c in ("-", "_", "."))
            if not safe_name:
                raise ValueError("Недопустимый идентификатор документа")
            filename = f"{safe_name}.txt"
        else:
            filename = str(filename).strip()
        write_dir = _normative_docs_write_dir(data_dir, seed_dir)
        target_path = _resolve_safe_data_path(write_dir, filename)
        data = _load_legal_sources(data_dir, seed_dir=seed_dir)
        sources = data.get("sources", [])
        for s in sources:
            if str(s.get("id")).strip().lower() == clean_id.lower():
                s["title"] = str(title).strip() or s.get("title", "")
                s["revision"] = str(revision).strip() or s.get("revision", "")
                s["local_text"] = filename
                s["enabled"] = bool(enabled)
                _save_legal_sources(data_dir, data)
                if file_content:
                    atomic_write_text(target_path, file_content)
                return True
        sources.append({
            "id": clean_id,
            "title": str(title).strip() or f"Документ {clean_id}",
            "revision": str(revision).strip() or "Пользовательская редакция",
            "local_text": filename,
            "searchable": True,
            "enabled": bool(enabled),
        })
        data["sources"] = sources
        _save_legal_sources(data_dir, data)
        if file_content:
            atomic_write_text(target_path, file_content)
        return True


def delete_normative_doc(data_dir: Path, doc_id: str, seed_dir: Path | None = None) -> bool:
    with _POLICY_LOCK:
        data = _load_legal_sources(data_dir, seed_dir=seed_dir)
        sources = data.get("sources", [])
        clean = str(doc_id).strip()
        filtered = [s for s in sources if str(s.get("id")).strip() != clean]
        if len(filtered) == len(sources):
            return False
        data["sources"] = filtered
        return _save_legal_sources(data_dir, data)


def get_normative_doc_file_content(
    data_dir: Path,
    doc_id: str,
    seed_dir: Path | None = None,
) -> dict[str, Any] | None:
    with _POLICY_LOCK:
        sources = _load_legal_sources(data_dir, seed_dir=seed_dir).get("sources", [])
        clean = str(doc_id).strip()
        entry = next((s for s in sources if str(s.get("id")).strip() == clean), None)
        if not entry:
            return None
        filename = str(entry.get("local_text") or "").strip()
        if not filename:
            return {"doc_id": clean, "filename": "", "content": ""}
        search_dirs = [data_dir / "normative_docs", data_dir]
        if seed_dir is not None and seed_dir.resolve() != data_dir.resolve():
            search_dirs.append(seed_dir)
        content = ""
        for base in search_dirs:
            path = _resolve_readable_data_path(base, filename)
            if path.is_file():
                content = path.read_text(encoding="utf-8", errors="replace")
                break
        return {"doc_id": clean, "filename": filename, "content": content}


def save_normative_doc_file_content(
    data_dir: Path,
    doc_id: str,
    content: str,
    seed_dir: Path | None = None,
) -> bool:
    with _POLICY_LOCK:
        data = _load_legal_sources(data_dir, seed_dir=seed_dir)
        sources = data.get("sources", [])
        clean = str(doc_id).strip()
        entry = next((s for s in sources if str(s.get("id")).strip() == clean), None)
        if not entry:
            return False
        filename = str(entry.get("local_text") or "").strip()
        if not filename:
            safe_name = "".join(c for c in clean if c.isalnum() or c in ("-", "_", "."))
            if not safe_name:
                raise ValueError("Invalid normative document id")
            filename = f"{safe_name}.txt"
            entry["local_text"] = filename
            _save_legal_sources(data_dir, data)
        write_dir = _normative_docs_write_dir(data_dir, seed_dir)
        path = _resolve_safe_data_path(write_dir, filename)
        atomic_write_text(path, str(content))
        return True


def load_settings(settings_path: Path, seed_dir: Path | None = None) -> dict[str, Any]:
    with _SETTINGS_LOCK:
        _seed_file_if_missing(settings_path, seed_dir, "settings.json")
        data: dict[str, Any] = {}
        if settings_path.is_file():
            try:
                raw = json.loads(settings_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    data = raw
            except (OSError, ValueError):
                data = {}
        default_model = get_default_ollama_model()
        if "ollama_models" not in data:
            data["ollama_models"] = [default_model]
        if "active_model" not in data:
            data["active_model"] = default_model
        for k, v in DEFAULT_SETTINGS.items():
            if k not in data:
                data[k] = deepcopy(v)
        data["prefer_local_ollama"] = True
        if not settings_path.is_file():
            try:
                atomic_write_json(settings_path, data)
            except OSError:
                pass
        return data


def save_settings(settings_path: Path, settings: dict[str, Any]) -> None:
    with _SETTINGS_LOCK:
        atomic_write_json(settings_path, settings)


def redact_settings(settings: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for k, v in settings.items():
        low = str(k).lower()
        if any(tok in low for tok in _SECRET_SETTINGS_KEYS):
            continue
        cleaned[k] = v
    return cleaned


def load_prompts(prompts_path: Path, seed_dir: Path | None = None) -> dict[str, Any]:
    with _SETTINGS_LOCK:
        _seed_file_if_missing(prompts_path, seed_dir, "prompts.json")
        if prompts_path.is_file():
            try:
                raw = json.loads(prompts_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and raw:
                    return raw
            except (OSError, ValueError):
                pass
        default_prompts = {
            "default": {
                "title": "Научный анализ (Введение + Заключение)",
                "content": DEFAULT_PROMPT_CONTENT,
            }
        }
        if not prompts_path.is_file():
            try:
                atomic_write_json(prompts_path, default_prompts)
            except OSError:
                pass
        return default_prompts


def save_prompts(prompts_path: Path, prompts: dict[str, Any]) -> None:
    with _SETTINGS_LOCK:
        atomic_write_json(prompts_path, prompts)

