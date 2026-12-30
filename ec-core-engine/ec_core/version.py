from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def product_version_info(policy_metadata: dict[str, Any] | None = None) -> dict[str, str]:
    configured_version = os.getenv("MSTU_VERSION", "").strip()
    version_file = Path(__file__).resolve().parents[1] / "VERSION"
    if configured_version:
        version = configured_version
    else:
        try:
            version = version_file.read_text(encoding="utf-8").strip()
        except OSError:
            version = "0+unknown"

    policy = policy_metadata or {}
    source_revision = str(policy.get("source_revision") or "").strip()
    build_date = str(policy.get("build_date") or "").strip()
    result = {
        "version": version or "0+unknown",
        "commit": os.getenv("MSTU_BUILD_COMMIT", "").strip() or source_revision or "unknown",
        "build": os.getenv("MSTU_BUILD_ID", "").strip() or build_date or "unbuilt",
        "policy_version": str(policy.get("policy_version") or "directory"),
    }
    return result
