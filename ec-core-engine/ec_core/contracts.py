from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class AnalysisRequest:
    text: str
    document_metadata: dict[str, Any] = field(default_factory=dict)
    options: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("AnalysisRequest.text must be a string")


@dataclass
class AnalysisResult:
    title: str = ""
    authors: str = ""
    affiliation: str = ""
    author_keywords: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)
    locations: list[dict[str, Any]] = field(default_factory=list)
    verified_topics: list[dict[str, Any]] = field(default_factory=list)
    undesirable_orgs: list[dict[str, Any]] = field(default_factory=list)
    foreign_agents: list[dict[str, Any]] = field(default_factory=list)
    export_categories: list[str] = field(default_factory=list)
    fstec_candidates: list[dict[str, Any]] = field(default_factory=list)
    fstec_evidence: list[dict[str, Any]] = field(default_factory=list)
    fstec_analysis: list[dict[str, Any]] = field(default_factory=list)
    export_control: list[dict[str, Any]] = field(default_factory=list)
    tnved: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_web_report_dict(self) -> dict[str, Any]:
        payload = self.to_dict()
        metadata = self.metadata
        fundamental = metadata.get("fundamental_assessment") or {}
        order_names = list(dict.fromkeys(
            str(order.get("order_name"))
            for evidence in self.fstec_evidence
            for order in evidence.get("orders", [])
            if order.get("order_name")
        ))
        payload.update({
            "article_keywords": list(self.author_keywords),
            "tn_ved_codes": list(self.tnved),
            "export_control_candidates": list(self.candidates),
            "is_fundamental_science": metadata.get("is_fundamental"),
            "fundamental_reason": metadata.get("fundamental_reason", ""),
            "fundamental_status": fundamental.get("status", "unknown"),
            "fundamental_evidence_excerpt": fundamental.get("evidence_excerpt", ""),
            "state_secret_hits": list(metadata.get("state_secret_hits", [])),
            "title_extraction_status": metadata.get("title_llm_status", "unknown"),
            "keyword_extraction_status": metadata.get("keywords_llm_status", "unknown"),
            "warning": "; ".join(self.warnings),
            "applied_order": metadata.get("applied_order") or ", ".join(order_names),
            "risk_level": metadata.get("risk_level"),
        })
        if "verdict" in metadata:
            payload["verdict"] = metadata["verdict"]
        if "page_count" in metadata:
            payload["page_count"] = metadata["page_count"]
        if "model" in metadata:
            payload["model"] = metadata["model"]
        if "software_tech_mode" in metadata:
            payload["software_tech_mode"] = bool(metadata["software_tech_mode"])
        if "manual_keywords" in metadata:
            payload["manual_keywords"] = list(metadata["manual_keywords"] or [])
        return payload
