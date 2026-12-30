from __future__ import annotations

import json
import re
from typing import Any, Callable

from .contracts import AnalysisRequest, AnalysisResult

_ALLOWED_EXPLICIT_TNVED = frozenset({"9031200000", "2804210000", "8543708000", "9015809300"})
_FERROZOND_RE = re.compile(r"(?:феррозонд|ferrozond|fluxgate)", re.IGNORECASE)
_SOFTWARE_TECH_GUIDANCE = (
    "РЕЖИМ УГЛУБЛЕННОГО АНАЛИЗА ПРОГРАММНЫХ СРЕДСТВ И ТЕХНОЛОГИЙ (Списки 4, 5 Указа № 1299):\n"
    "Особое внимание удели программному обеспечению, исходному коду, алгоритмам, "
    "криптографическим примитивам, протоколам связи, КИИ/АСУ ТП и нематериальной передаче "
    "технологий (Списки 4D, 4E, 5D, 5E).\n"
)


def _normalize_keywords(raw: Any, limit: int = 50) -> list[str]:
    if isinstance(raw, str):
        items = [part.strip() for part in re.split(r"[;\n,]+", raw)]
    elif isinstance(raw, (list, tuple, set)):
        items = [str(item).strip() for item in raw if item is not None]
    else:
        items = []
    return _merge_keywords(items)[:limit]


def _merge_keywords(*groups: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for item in group or ():
            val = str(item or "").strip()
            if not val:
                continue
            key = val.casefold()
            if key in seen:
                continue
            seen.add(key)
            merged.append(val)
    return merged


def _normalize_authors_override(raw: Any) -> str:
    if isinstance(raw, (list, tuple)):
        return "; ".join(str(item).strip() for item in raw if str(item).strip())
    return str(raw or "").strip()


def apply_fstec_order_logic(
    fstec_analysis: list[dict[str, Any]],
    system_type: str,
    *,
    force_fstec_mode: bool = False,
) -> list[dict[str, Any]]:
    from .quality import convert_latin_to_russian_clause
    from .screening import detect_item_export_category

    items = [dict(item) for item in (fstec_analysis or []) if isinstance(item, dict)]
    fstec_orders_ref = ""
    if system_type in ("АСУ_ТП", "КИИ"):
        fstec_orders_ref = (
            "Приказ ФСТЭК России №31 (значимые объекты АСУ ТП); "
            "Приказ ФСТЭК России №239 (значимые объекты КИИ)"
        )
    elif force_fstec_mode:
        fstec_orders_ref = (
            "Приказ ФСТЭК России №17; "
            "Приказ ФСТЭК России №31 (значимые объекты АСУ ТП); "
            "Приказ ФСТЭК России №239 (значимые объекты КИИ)"
        )
    if fstec_orders_ref:
        for item in items:
            if not str(item.get("clause") or "").strip() and item.get("citation_verified") is not False:
                item["clause"] = fstec_orders_ref

    for item in items:
        item["system_type"] = item.get("system_type") or system_type
        item["status"] = item.get("status") or "Требует уточнения"
        if not str(item.get("recommendation") or "").strip():
            item["recommendation"] = (
                f"Проверить отнесение объекта «{item.get('term') or 'объект'}» "
                f"к {system_type} и применимость указанных требований ФСТЭК "
                "в рамках внутренней экспертизы."
            )
        item["control_category"] = detect_item_export_category(
            str(item.get("term") or ""),
            str(item.get("reason") or ""),
        )
        if not isinstance(item.get("violator_categories"), list) or not item.get("violator_categories"):
            ctrl_cat = str(item.get("control_category") or "").lower()
            term_str = str(item.get("term") or "").lower()
            reason_str = str(item.get("reason") or "").lower()
            if any(w in term_str or w in reason_str or w in ctrl_cat for w in ("кибер", "крипт", "связ", "иб", "защит", "cat5", "cat 5", "сеть")):
                item["violator_categories"] = ["Н2 (средний потенциал)", "Н3 (высокий потенциал/спецслужбы)"]
            elif any(w in term_str or w in reason_str or w in ctrl_cat for w in ("ядер", "ому", "ракет", "бпла", "ввт", "cat1", "cat9")):
                item["violator_categories"] = ["Н1 (базовый потенциал)", "Н2 (средний потенциал)"]
            else:
                item["violator_categories"] = ["Н1 (базовый потенциал)", "Н2 (потенциал лаборатории/конкурента)"]
        if item.get("clause"):
            item["clause"] = convert_latin_to_russian_clause(str(item["clause"]))
    return items


_PROMPT_ECHO_RE = re.compile(
    r"(?:до\s+\d+\s+символов|только\s+действие\s+по\s+экспертизе/лицензии|"
    r"4,\s*6,\s*8\s+или\s+10\s+цифр|<кратк\w+|^\s*<[^>]+>\s*$)",
    re.IGNORECASE,
)


def _sanitize_llm_placeholder_fields(items: list[dict[str, Any]]) -> None:
    for item in items:
        for key in ("recommendation", "expert_recommendation", "parameter_match"):
            val = str(item.get(key) or "").strip()
            if val and _PROMPT_ECHO_RE.search(val):
                item[key] = ""


def _apply_tnved_hint_and_recommendations(
    items: list[dict[str, Any]],
    ranked_codes: list[dict[str, Any]],
) -> None:
    from .quality import clean_tnved_code, convert_latin_to_russian_clause, expert_recommendation
    from .tnved_catalog import get_tnved_node

    _sanitize_llm_placeholder_fields(items)
    for item in items:
        if not str(item.get("recommendation") or "").strip():
            item["recommendation"] = expert_recommendation(item)
        if not str(item.get("expert_recommendation") or "").strip():
            item["expert_recommendation"] = item["recommendation"]
        if item.get("clause"):
            item["clause"] = convert_latin_to_russian_clause(str(item["clause"]), str(item.get("decree") or ""))

        raw_hint = clean_tnved_code(item.get("tnved_hint") or item.get("tnved_code") or item.get("tn_ved"))
        hint_node = get_tnved_node(raw_hint) if raw_hint else None
        hint_valid = bool(hint_node is not None and hint_node.get("code") == raw_hint)
        if raw_hint and not hint_valid and raw_hint not in _ALLOWED_EXPLICIT_TNVED:
            raw_hint = ""
            hint_node = None
            item["tnved_hint"] = ""
            item["tnved_code"] = ""
            item["tn_ved"] = ""

        ev_cf = str(item.get("evidence_term") or item.get("term") or "").casefold()
        term_cf = str(item.get("term") or "").casefold()
        match_tokens = [
            tok[:5] if len(tok) >= 5 else tok
            for tok in re.findall(r"[а-яёa-z0-9]{4,}", f"{ev_cf} {term_cf}".replace("ё", "е"))
        ]
        is_ferrozond = bool(_FERROZOND_RE.search(f"{ev_cf} {term_cf}")) or any(
            t in ("ферро", "ferro", "fluxg") for t in match_tokens
        )
        if is_ferrozond:
            match_tokens.extend(["магне", "магни", "magnet"])

        matched_rc = None
        if (ev_cf or match_tokens) and ranked_codes:
            for rc in ranked_codes:
                rc_ctx = f"{rc.get('evidence_term', '')} {rc.get('object_name', '')} {rc.get('description', '')}".casefold().replace("ё", "е")
                if (ev_cf and (ev_cf in rc_ctx or (len(ev_cf) >= 5 and ev_cf[:5] in rc_ctx))) or any(
                    tok in rc_ctx for tok in match_tokens
                ):
                    matched_rc = rc
                    break

        if is_ferrozond:
            target_code = "9015809300"
            if matched_rc and str(matched_rc.get("code") or "").startswith("9015"):
                target_code = str(matched_rc["code"])
            item["tnved_hint"] = target_code
            item["tnved_code"] = target_code
            item["tn_ved"] = target_code
        elif matched_rc and matched_rc.get("code"):
            rc_code = str(matched_rc["code"])
            if not raw_hint or (hint_node and raw_hint[:4] != rc_code[:4]):
                item["tnved_hint"] = rc_code
                item["tnved_code"] = rc_code
                item["tn_ved"] = rc_code
            else:
                item.setdefault("tnved_code", raw_hint)
                item.setdefault("tn_ved", raw_hint)


def _compute_verdict_and_risk(
    *,
    state_secret_hits: list[dict[str, Any]],
    undesirable_orgs: list[dict[str, Any]],
    foreign_agents: list[dict[str, Any]],
    export_control_results: list[dict[str, Any]],
    fstec_analysis: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    fstec_candidates: list[dict[str, Any]],
    export_categories: list[str],
) -> tuple[str, str]:
    from .quality import risk_level_to_ru

    combined = export_control_results + fstec_analysis
    has_controlled = any(
        str(x.get("status") or "").strip().lower() == "контролируется"
        for x in combined
    )
    has_probable = any(
        str(x.get("status") or "").strip().lower() in ("вероятно контролируется", "требует уточнения", "требует внимания")
        for x in combined
    )
    if state_secret_hits or undesirable_orgs or foreign_agents or has_controlled:
        return (
            risk_level_to_ru("Высокий"),
            "Выявлены контролируемые объекты или критические факторы; требуется углублённая экспертиза и оформление разрешительных документов.",
        )
    if has_probable or candidates or fstec_candidates or export_categories:
        return (
            risk_level_to_ru("Средний"),
            "Выявлены потенциально контролируемые признаки; требуется экспертная проверка параметров и подтверждение статуса.",
        )
    return (
        risk_level_to_ru("Низкий"),
        "Признаки контролируемых объектов не выявлены; открытое опубликование допустимо после подтверждения комиссии.",
    )


class ExportControlEngine:
    def __init__(
        self,
        policy_store: Any | None = None,
        *,
        llm_provider: Any | None = None,
        llm_model: str | None = None,
        local_llm_provider: Any | None = None,
        local_llm_model: str | None = None,
        enable_tnved_llm: bool = False,
    ):
        if policy_store is None:
            from .policy_store import default_policy_store
            policy_store = default_policy_store()
        self.policy_store = policy_store
        self.llm_provider = llm_provider
        self.llm_model = llm_model or ""
        self.local_llm_provider = local_llm_provider
        self.local_llm_model = local_llm_model or ""
        self.enable_tnved_llm = bool(enable_tnved_llm)

    def analyze(
        self,
        request: AnalysisRequest,
        progress_cb: Callable[[int, str, str], None] | None = None,
    ) -> AnalysisResult:
        from . import export_control as service
        from .article_metadata import (
            extract_authors, extract_author_keywords, extract_model_keywords,
            extract_model_title, extract_title, normalize_display_title,
        )
        from .fundamental import assess_fundamental_science
        from .fstec import (
            build_isolated_fstec_prompt,
            build_order_evidence,
            classify_system_type,
            extract_it_ot_candidates,
        )
        from .legal_sources import filter_candidates_by_active_docs
        from .quality import (
            build_ranked_codes,
            clean_tnved_code,
            convert_latin_to_russian_clause,
            remove_electrical_false_positives,
            resolve_domain_abbreviations,
            validate_control_list_links,
        )
        from .screening import (
            check_foreign_agents,
            check_undesirable_organizations,
            detect_export_categories,
            detect_locations,
            detect_verified_topics,
        )
        from .tnved_catalog import (
            get_tnved_node,
            infer_article_chapters_deterministic,
            is_offdomain_tnved_node,
        )

        def _emit(progress: int, status: str, message: str) -> None:
            if progress_cb is not None:
                progress_cb(progress, status, message)

        options = request.options if isinstance(request.options, dict) else {}
        doc_metadata = request.document_metadata if isinstance(request.document_metadata, dict) else {}
        local_model = str(options.get("model") or "").strip() or self.local_llm_model
        custom_prompt = str(options.get("prompt_content") or "").strip()
        software_tech_mode = bool(options.get("software_tech_mode"))
        manual_keywords = _normalize_keywords(options.get("manual_keywords"))
        recalculate_only = bool(options.get("recalculate_only"))
        existing_result = options.get("existing_result") if isinstance(options.get("existing_result"), dict) else None
        existing_meta = (
            existing_result.get("metadata")
            if isinstance(existing_result, dict) and isinstance(existing_result.get("metadata"), dict)
            else {}
        )

        _emit(5, "processing", "Первичное сканирование контрольных перечней...")
        payload = service.build_analysis_payload(request.text)
        if manual_keywords:
            manual_ec_hits = service.scan_for_candidates("\n".join(manual_keywords))
            for hit in manual_ec_hits:
                if not str(hit.get("article_context") or "").strip():
                    hit["article_context"] = f"Ключевое слово эксперта: {hit.get('term', '')}"
            if manual_ec_hits:
                payload["candidates"] = service.deduplicate_export_control_candidates(
                    list(payload.get("candidates") or []) + manual_ec_hits,
                )
                payload["total_hits"] = len(payload["candidates"])

        if recalculate_only:
            if existing_result and isinstance(existing_meta.get("fundamental_assessment"), dict):
                fundamental_assessment = dict(existing_meta["fundamental_assessment"])
            elif existing_result and "is_fundamental_science" in existing_result:
                fundamental_assessment = {
                    "is_fundamental": existing_result.get("is_fundamental_science"),
                    "reason": str(existing_result.get("fundamental_reason") or ""),
                    "evidence_excerpt": str(existing_result.get("fundamental_evidence_excerpt") or ""),
                    "status": str(existing_result.get("fundamental_status") or "not_configured"),
                }
            else:
                fundamental_assessment = {
                    "is_fundamental": None,
                    "reason": "",
                    "evidence_excerpt": "",
                    "status": "not_configured",
                }
        else:
            fundamental_assessment = assess_fundamental_science(
                request.text, self.local_llm_provider, local_model,
            )

        _emit(20, "processing", "Извлечение метаданных статьи и ключевых слов...")
        supplied_title = str(doc_metadata.get("title") or "").strip()
        if supplied_title:
            title = supplied_title
            title_llm_status = "not_needed"
        elif recalculate_only and existing_result and str(existing_result.get("title") or "").strip():
            title = str(existing_result["title"]).strip()
            title_llm_status = str(
                existing_result.get("title_extraction_status")
                or existing_meta.get("title_llm_status")
                or "recalculated"
            )
        elif recalculate_only:
            title = extract_title(request.text, str(doc_metadata.get("filename") or ""))
            title_llm_status = "not_needed"
        else:
            title = extract_title(request.text, str(doc_metadata.get("filename") or ""))
            title, title_llm_status = extract_model_title(
                request.text, title, self.local_llm_provider, local_model,
            )
        title = normalize_display_title(title)

        supplied_authors = _normalize_authors_override(doc_metadata.get("authors"))
        supplied_affiliation = str(doc_metadata.get("affiliation") or "").strip()
        existing_authors = (
            _normalize_authors_override(existing_result.get("authors"))
            if recalculate_only and existing_result else ""
        )
        existing_affiliation = (
            str(existing_result.get("affiliation") or "").strip()
            if recalculate_only and existing_result else ""
        )
        if (supplied_authors or existing_authors) and (supplied_affiliation or existing_affiliation):
            regex_authors, regex_affiliation = "", ""
        else:
            regex_authors, regex_affiliation = extract_authors(request.text)
        authors = supplied_authors or existing_authors or regex_authors
        affiliation = supplied_affiliation or existing_affiliation or regex_affiliation

        author_keywords = extract_author_keywords(request.text)
        supplied_page_count = doc_metadata.get("page_count", options.get("page_count"))
        try:
            page_count = int(supplied_page_count) if supplied_page_count is not None else None
            if page_count is not None and page_count < 1:
                page_count = None
        except (TypeError, ValueError):
            page_count = None

        if recalculate_only:
            base_keywords = (
                list(existing_result.get("keywords") or [])
                if existing_result and isinstance(existing_result.get("keywords"), list)
                else []
            )
            keywords_llm_status = (
                str(
                    existing_result.get("keyword_extraction_status")
                    or existing_meta.get("keywords_llm_status")
                    or "recalculated"
                )
                if existing_result else "not_needed"
            )
        else:
            kw_guidance = ""
            if manual_keywords:
                kw_guidance += (
                    "Дополнительные ключевые слова эксперта: "
                    + ", ".join(manual_keywords)
                    + ". Проверь их в тексте с контекстом; не выдумывай отсутствующие объекты.\n"
                )
            if software_tech_mode:
                kw_guidance += _SOFTWARE_TECH_GUIDANCE
            base_keywords, keywords_llm_status = extract_model_keywords(
                request.text,
                self.local_llm_provider,
                local_model,
                page_count=page_count,
                custom_prompt=custom_prompt,
                additional_instruction=kw_guidance,
                progress_cb=lambda idx, total: _emit(
                    22 + int(20 * idx / max(total, 1)),
                    "processing",
                    f"Анализ фрагмента {idx} из {total}...",
                ),
            )
        keywords = _merge_keywords(base_keywords, manual_keywords)

        if keywords_llm_status in {"failed", "partial_failure"}:
            warnings = list(payload.get("warnings") or [])
            warnings.append("local_keyword_extraction_failed")
        else:
            warnings = list(payload.get("warnings") or [])
        if title_llm_status == "failed":
            warnings.append("local_title_extraction_failed")
        if fundamental_assessment["status"] == "not_configured":
            warnings.append("fundamental_llm_not_configured")
        elif fundamental_assessment["status"] not in {"complete", "not_needed"}:
            warnings.append("fundamental_assessment_incomplete")

        candidates = remove_electrical_false_positives(
            request.text, payload.get("candidates", []))
        candidates = filter_candidates_by_active_docs(candidates)

        _emit(45, "processing", "Классификация объектов по справочнику ТН ВЭД ЕАЭС...")
        universal_tnved: list[dict[str, Any]] = []
        judge_candidates = list(candidates)
        try:
            from .tnved_classifier import classify_article_tnved
            tnved_llm_fn = None
            if self.enable_tnved_llm and self.local_llm_provider is not None:
                def tnved_llm_fn(prompt: str) -> str:
                    return self.local_llm_provider.complete(
                        [{"role": "user", "content": prompt}],
                        model=local_model,
                        json_mode=True,
                        options={"temperature": 0, "timeout": 90},
                    )
            universal_tnved = classify_article_tnved(
                request.text,
                title=title,
                author_keywords=author_keywords,
                ai_keywords=keywords,
                manual_keywords=manual_keywords,
                llm_complete=tnved_llm_fn,
                is_fundamental=fundamental_assessment.get("is_fundamental"),
            )
            extra_cands = service.enrich_candidates_from_tnved(
                request.text, universal_tnved, candidates, title=title,
            )
            if extra_cands:
                extra_cands = filter_candidates_by_active_docs(extra_cands)
                judge_candidates = service.deduplicate_export_control_candidates(candidates + extra_cands)
        except Exception:
            pass
        payload["candidates"] = candidates
        payload["total_hits"] = len(candidates)

        _emit(65, "aggregating", "Оценка кандидатов по спискам экспортного контроля...")
        export_control_results: list[dict[str, Any]] = []
        llm_status = "not_needed"
        if recalculate_only:
            if existing_result and isinstance(existing_result.get("export_control"), list):
                export_control_results = [
                    dict(item) for item in existing_result["export_control"] if isinstance(item, dict)
                ]
                export_control_results = validate_control_list_links(
                    export_control_results, judge_candidates,
                )
                export_control_results = filter_candidates_by_active_docs(export_control_results)
                llm_status = str(existing_meta.get("llm_status") or "recalculated")
        elif judge_candidates and self.llm_provider is None:
            llm_status = "not_configured"
            warnings.append("export_control_llm_not_configured")
        elif judge_candidates:
            llm_status = "complete"
            judge_model = (
                local_model
                if (self.llm_provider is self.local_llm_provider or not self.llm_model)
                else self.llm_model
            )
            total_cands = len(judge_candidates)
            for idx, candidate in enumerate(judge_candidates, 1):
                _emit(
                    65 + int(15 * idx / max(total_cands, 1)),
                    "aggregating",
                    f"Проверка по постановлениям: {idx}/{total_cands} — {candidate.get('term', '')}",
                )
                try:
                    ec_prompt = service.build_isolated_export_control_prompt(candidate)
                    if software_tech_mode:
                        ec_prompt = _SOFTWARE_TECH_GUIDANCE + "\n" + ec_prompt
                    raw = self.llm_provider.complete(
                        [{"role": "user", "content": ec_prompt}],
                        model=judge_model,
                        json_mode=True,
                        options={"temperature": 0, "max_tokens": 1200, "timeout": 90},
                    )
                    result = _parse_export_control_response(raw)
                    result["term"] = str(candidate.get("term") or "")
                    result["candidate_id"] = candidate.get("id", "")
                    if candidate.get("id"):
                        result["item_id"] = str(candidate["id"])
                    if result.get("status") not in {
                        "Контролируется", "Вероятно контролируется",
                        "Требует уточнения", "Не контролируется",
                    }:
                        raise ValueError("unsupported_status")
                    result["tnved_hint"] = clean_tnved_code(result.get("tnved_hint"))
                    export_control_results.append(result)
                except Exception:
                    llm_status = "partial_failure"
                    warnings.append("export_control_llm_candidate_failed")
            export_control_results = validate_control_list_links(
                export_control_results, judge_candidates,
            )
            export_control_results = filter_candidates_by_active_docs(export_control_results)

        allowed_llm_chapters = infer_article_chapters_deterministic(
            request.text,
            title=title,
            keywords=(author_keywords or []) + (keywords or []),
        )
        domain_abbrevs = resolve_domain_abbreviations(request.text)
        ec_active_for_tnved = []
        for c in export_control_results:
            if "не контрол" in str(c.get("status") or "").lower():
                continue
            h = re.sub(r"\D", "", str(c.get("tnved_hint") or ""))
            hn = get_tnved_node(h) if h else None
            if hn and (
                (allowed_llm_chapters and hn.get("chapter") not in allowed_llm_chapters)
                or is_offdomain_tnved_node(hn, str(c.get("term") or ""), request.text)
            ):
                continue
            ec_active_for_tnved.append(c)

        ranked_codes = build_ranked_codes(
            request.text,
            ec_active_for_tnved + candidates + universal_tnved + domain_abbrevs,
            manual_keywords=manual_keywords,
        )
        _apply_tnved_hint_and_recommendations(export_control_results, ranked_codes)
        for cand in candidates:
            if cand.get("clause"):
                cand["clause"] = convert_latin_to_russian_clause(str(cand["clause"]), str(cand.get("decree") or ""))

        _emit(80, "aggregating", "Анализ IT/OT объектов по приказам ФСТЭК...")
        fstec_candidates = extract_it_ot_candidates(request.text, force_fstec_mode=software_tech_mode)
        if manual_keywords:
            seen_fstec_terms = {str(item.get("term") or "").casefold() for item in fstec_candidates}
            for item in extract_it_ot_candidates("\n".join(manual_keywords), force_fstec_mode=software_tech_mode):
                term_key = str(item.get("term") or "").casefold()
                if term_key not in seen_fstec_terms:
                    seen_fstec_terms.add(term_key)
                    fstec_candidates.append(item)
        fstec_evidence = build_order_evidence(fstec_candidates, self.policy_store)
        has_fstec_excerpt = any(item.get("orders") for item in fstec_evidence)
        fstec_evidence_status = (
            "retrieved" if has_fstec_excerpt else
            "no_literal_matches" if fstec_candidates else "not_needed"
        )
        if fstec_candidates and not has_fstec_excerpt:
            warnings.append("fstec_order_excerpt_not_found")
        fstec_analysis: list[dict[str, Any]] = []
        fstec_llm_status = "not_needed"
        if recalculate_only:
            if existing_result and isinstance(existing_result.get("fstec_analysis"), list):
                fstec_analysis = [
                    dict(item) for item in existing_result["fstec_analysis"] if isinstance(item, dict)
                ]
                fstec_llm_status = str(existing_meta.get("fstec_llm_status") or "recalculated")
        elif fstec_candidates and self.llm_provider is None:
            fstec_llm_status = "not_configured"
            warnings.append("fstec_llm_not_configured")
        elif fstec_candidates:
            fstec_llm_status = "complete"
            fstec_model = (
                local_model
                if (self.llm_provider is self.local_llm_provider or not self.llm_model)
                else self.llm_model
            )
            evidence_by_term = {item.get("term"): item for item in fstec_evidence}
            for candidate in fstec_candidates:
                evidence = evidence_by_term.get(candidate.get("term"), {"orders": []})
                if not evidence.get("orders"):
                    fstec_llm_status = "partial_failure"
                    warnings.append("fstec_order_excerpt_not_found")
                    continue
                try:
                    fstec_prompt = build_isolated_fstec_prompt(candidate, evidence)
                    if software_tech_mode:
                        fstec_prompt = _SOFTWARE_TECH_GUIDANCE + "\n" + fstec_prompt
                    raw = self.llm_provider.complete(
                        [{"role": "user", "content": fstec_prompt}],
                        model=fstec_model,
                        json_mode=True,
                        options={"temperature": 0, "max_tokens": 1400, "timeout": 90},
                    )
                    item = _parse_list_response(raw, "fstec_analysis")
                    item["term"] = candidate.get("term", "")
                    item["violator_categories"] = [
                        value for value in item.get("violator_categories", [])
                        if value in {"Н1", "Н2", "Н3", "Н4", "Н5", "Н6"}
                    ] if isinstance(item.get("violator_categories", []), list) else []
                    item["reason"] = str(item.get("reason") or "")[:1500]
                    allowed_orders = {str(row.get("order")) for row in evidence["orders"]}
                    cited_orders = set(re.findall(
                        r"(?:№|N)\s*(17|31|239)\b", str(item.get("clause") or ""),
                        flags=re.IGNORECASE,
                    ))
                    clause_str = str(item.get("clause") or "")
                    cited_points = (
                        re.findall(r"(?<!\d)\d+(?:\.\d+){1,4}(?!\d)", clause_str)
                        + re.findall(r"\b[А-ЯЁA-Z]{2,5}\.\d+\b", clause_str)
                        + re.findall(r"(?:п\.?|пункт[а-я]*)\s*(\d+)(?!\.\d)(?!\d)", clause_str, flags=re.IGNORECASE)
                    )
                    excerpt = str(item.get("evidence_excerpt") or "").strip()
                    source_by_order = {
                        str(row.get("order")): str(row.get("excerpt") or "")
                        for row in evidence["orders"]
                    }
                    source_excerpts = list(source_by_order.values())
                    citation_ok = bool(cited_orders) and cited_orders.issubset(allowed_orders)
                    point_ok = bool(cited_points) and all(
                        any(
                            (point in source_by_order.get(order, ""))
                            if ("." in point)
                            else bool(re.search(rf"(?<!\d){re.escape(point)}(?!\d)", source_by_order.get(order, "")))
                            for order in cited_orders
                        )
                        for point in cited_points
                    )
                    norm_excerpt = " ".join(excerpt.split())
                    quote_ok = bool(norm_excerpt) and any(
                        excerpt in source or norm_excerpt in " ".join(source.split())
                        for source in source_excerpts
                    )
                    item["citation_verified"] = citation_ok and point_ok and quote_ok
                    if not item["citation_verified"]:
                        item["status"] = "Требует уточнения"
                        item["clause"] = ""
                        item["evidence_excerpt"] = ""
                        item["reason"] = (
                            item["reason"] + " " if item["reason"] else ""
                        ) + "Автоматическая проверка ссылки/цитаты не пройдена; требуется экспертная сверка."
                    if item.get("status") not in {
                        "Контролируется", "Не контролируется", "Требует уточнения",
                    }:
                        raise ValueError("unsupported_status")
                    fstec_analysis.append(item)
                except Exception:
                    fstec_llm_status = "partial_failure"
                    warnings.append("fstec_llm_candidate_failed")

        system_type = classify_system_type(request.text)
        fstec_analysis = apply_fstec_order_logic(
            fstec_analysis, system_type, force_fstec_mode=software_tech_mode,
        )

        _emit(92, "processing", "Проверка реестров, локаций и итоговая оценка риска...")
        state_secret_hits = service.scan_for_state_secrets(request.text)
        locations, locations_llm_status = detect_locations(
            request.text,
            local_provider=(None if recalculate_only else self.local_llm_provider),
            model=local_model,
        )
        if locations_llm_status == "failed":
            warnings.append("local_location_extraction_failed")
        screening_text = (
            request.text if not manual_keywords
            else f"{request.text}\n" + "\n".join(manual_keywords)
        )
        verified_topics = detect_verified_topics(screening_text)
        undesirable_orgs = check_undesirable_organizations(request.text, self.policy_store)
        foreign_agents = check_foreign_agents(request.text, self.policy_store)
        export_categories = detect_export_categories(screening_text)

        risk_level, verdict = _compute_verdict_and_risk(
            state_secret_hits=state_secret_hits,
            undesirable_orgs=undesirable_orgs,
            foreign_agents=foreign_agents,
            export_control_results=export_control_results,
            fstec_analysis=fstec_analysis,
            candidates=candidates,
            fstec_candidates=fstec_candidates,
            export_categories=export_categories,
        )
        order_names = list(dict.fromkeys(
            str(order.get("order_name"))
            for evidence in fstec_evidence
            for order in evidence.get("orders", [])
            if order.get("order_name")
        ))
        metadata: dict[str, Any] = {
            **doc_metadata,
            "model": local_model,
            "software_tech_mode": software_tech_mode,
            "manual_keywords": manual_keywords,
            "recalculate_only": recalculate_only,
            "state_secret_hits": state_secret_hits,
            "fundamental_assessment": fundamental_assessment,
            "is_fundamental": fundamental_assessment["is_fundamental"],
            "fundamental_reason": fundamental_assessment["reason"],
            "candidate_count": len(candidates),
            "export_control_result_count": len(export_control_results),
            "llm_status": llm_status,
            "fstec_candidate_count": len(fstec_candidates),
            "fstec_evidence_status": fstec_evidence_status,
            "fstec_evidence_count": sum(len(item.get("orders", [])) for item in fstec_evidence),
            "fstec_llm_status": fstec_llm_status,
            "locations_llm_status": locations_llm_status,
            "keywords_llm_status": keywords_llm_status,
            "title_llm_status": title_llm_status,
            "system_type": system_type,
            "applied_order": ", ".join(order_names),
            "risk_level": risk_level,
            "verdict": verdict,
            "policy": self.policy_store.metadata if self.policy_store else {},
        }
        if not fstec_analysis:
            metadata["baseline_violator_category"] = (
                "Н1 (базовый потенциал). Угрозы несанкционированной передачи информации нейтрализованы."
            )

        _emit(100, "done", "Анализ завершён.")
        return AnalysisResult(
            title=title,
            authors=authors,
            affiliation=affiliation,
            author_keywords=author_keywords,
            keywords=keywords,
            candidates=candidates,
            locations=locations,
            verified_topics=verified_topics,
            undesirable_orgs=undesirable_orgs,
            foreign_agents=foreign_agents,
            export_categories=export_categories,
            fstec_candidates=fstec_candidates,
            fstec_evidence=fstec_evidence,
            fstec_analysis=fstec_analysis,
            export_control=export_control_results,
            tnved=ranked_codes,
            warnings=warnings,
            metadata=metadata,
        )


def analyze_document(
    text: str,
    document_metadata: dict[str, Any] | None = None,
    options: dict[str, Any] | None = None,
    *,
    engine: ExportControlEngine | None = None,
    progress_cb: Callable[[int, str, str], None] | None = None,
) -> AnalysisResult:
    request = AnalysisRequest(
        text=text,
        document_metadata=document_metadata or {},
        options=options or {},
    )
    return (engine or ExportControlEngine()).analyze(request, progress_cb=progress_cb)


def _parse_export_control_response(raw: str) -> dict[str, Any]:
    return _parse_list_response(raw, "export_control")


def _parse_list_response(raw: str, field: str) -> dict[str, Any]:
    text = str(raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("invalid_json")
    decoded = json.loads(text[start:end + 1])
    rows = decoded.get(field) if isinstance(decoded, dict) else None
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise ValueError(f"missing_{field}_result")
    return dict(rows[0])
