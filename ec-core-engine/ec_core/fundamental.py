from __future__ import annotations

import json
import re
from typing import Any


_SIGNAL = re.compile(
    r"фундамент|теоретическ|уравнен|теорем|математическ|моделирован|"
    r"эксперимент|опытн\w* образ|производств|сплав|материал|оборудован|"
    r"технолог|изготовлен|испытан|применен|внедрен|конструкц|алгоритм|"
    r"результат\w* исследован|практическ",
    re.IGNORECASE,
)


def representative_excerpts(text: str, *, max_excerpts: int = 6, width: int = 1200) -> list[str]:
    source = text or ""
    if not source.strip():
        return []
    excerpts: list[str] = [source[:width]]
    spans = [(0, min(width, len(source)))]
    for match in _SIGNAL.finditer(source):
        start = max(0, match.start() - width // 2)
        end = min(len(source), start + width)
        if any(start < old_end and end > old_start for old_start, old_end in spans):
            continue
        excerpts.append(source[start:end])
        spans.append((start, end))
        if len(excerpts) >= max_excerpts:
            break
    return excerpts


def assess_fundamental_science(
    text: str, provider: Any | None, model: str = "",
) -> dict[str, Any]:
    if provider is None:
        return {"is_fundamental": None, "reason": "", "evidence_excerpt": "",
                "status": "not_configured"}
    excerpts = representative_excerpts(text)
    if not excerpts:
        return {"is_fundamental": None, "reason": "", "evidence_excerpt": "",
                "status": "insufficient_text"}
    material = "\n\n--- ФРАГМЕНТ ---\n\n".join(excerpts)
    prompt = (
        "Оцени, является ли работа ИСКЛЮЧИТЕЛЬНО фундаментальной теоретической работой "
        "(теоремы, математические модели или теория без конкретных изделий, материалов, "
        "оборудования, технологий и производственного применения), или прикладной работой. "
        "Судить можно только по переданным фрагментам. Не считай одно наличие слов доказательством. "
        "Верни JSON: {\"is_fundamental\":true|false,\"reason\":\"краткое объяснение\","
        "\"evidence_excerpt\":\"дословная подтверждающая цитата\"}. Цитата обязана быть "
        "непрерывной и дословной из фрагментов; если оснований недостаточно, верни null для "
        "is_fundamental и пустую цитату.\nФРАГМЕНТЫ:\n" + material
    )
    try:
        raw = provider.complete(
            [{"role": "user", "content": prompt}],
            model=model, json_mode=True,
            options={"temperature": 0, "max_tokens": 400, "timeout": 90},
        )
        decoded = json.loads(str(raw or "{}"))
        if not isinstance(decoded, dict):
            raise ValueError("invalid_assessment")
        verdict = decoded.get("is_fundamental")
        quote = decoded.get("evidence_excerpt")
        reason = decoded.get("reason")
        if type(verdict) is not bool or not isinstance(quote, str) or not quote.strip():
            return {"is_fundamental": None, "reason": "", "evidence_excerpt": "",
                    "status": "insufficient_evidence"}
        quote = quote.strip()
        norm_quote = " ".join(re.sub(r"([А-ЯЁа-яёA-Za-z])-\s*\n\s*([А-ЯЁа-яёA-Za-z])", r"\1\2", quote).split()).rstrip(" .…")
        if not norm_quote or not any(
            quote in excerpt
            or norm_quote in " ".join(re.sub(r"([А-ЯЁа-яёA-Za-z])-\s*\n\s*([А-ЯЁа-яёA-Za-z])", r"\1\2", excerpt).split())
            for excerpt in excerpts
        ):
            return {"is_fundamental": None, "reason": "", "evidence_excerpt": "",
                    "status": "unverified_evidence"}
        return {
            "is_fundamental": verdict,
            "reason": str(reason or "")[:1000],
            "evidence_excerpt": quote,
            "status": "complete",
        }
    except Exception:
        return {"is_fundamental": None, "reason": "", "evidence_excerpt": "",
                "status": "failed"}
