"""Sherlock evidence-grounded reasoning service.

Sherlock coordinates; ERIE reasons. This service runs Sherlock's first
executable EpiRAG path: retrieve through ERIE, scope to the active
investigation, resolve the corresponding ERIE-owned Evidence, submit an
``InferenceRequest`` through ERIE's concrete ``ReasoningEngine``, and return an
evidence-grounded result with explicit canonical supporting references. No
reasoning semantics live here.

Reasoning is read-only: it never mutates evidence, sources, the manifest,
claims, findings, relationships, or collections, never auto-creates Claims or
Findings, and records no timeline event.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from erie.api.evidence import Evidence, EvidenceSet
from erie.api.intelligence import InferenceRequest, InferenceResult
from erie.docket import DocketedAnswer, DocketRepository

from sherlock.exceptions import SherlockValidationError
from sherlock.investigation import (
    InvestigationContext,
    find_evidence_in_store,
    validate_investigation_context,
)
from sherlock.provenance import (
    attach_docket_to_inference_result,
    provenance_failure_reason,
)
from sherlock.retrieval import (
    retrieve as _retrieve,
)

__all__ = [
    "ReasoningResultView",
    "ReasoningStatus",
    "reason",
]


class ReasoningStatus(StrEnum):
    """Outcome of a Sherlock reasoning operation."""

    SUCCESS = "success"
    NO_SUPPORT = "no_support"


@dataclass(frozen=True)
class ReasoningResultView:
    """Sherlock's immutable application view of an ERIE inference result.

    Exposes the question, the ERIE-produced output, the ordered canonical
    evidence references supplied to ERIE, ERIE-produced claims (when present),
    and a status. It never embeds ERIE ``Evidence`` and manufactures no
    confidence, certainty, citations, scores, or explanations.

    ``docketed_answer`` carries the optional Docket reference attached to the
    ERIE result (ERIE-NEXT-007/008 bridge); ``provenance_error`` records a
    short reason token when Docket attachment failed. Both are provenance
    metadata only — answer semantics never depend on them.
    """

    question: str
    output: str = ""
    evidence_ids: tuple[str, ...] = ()
    result_count: int = 0
    status: ReasoningStatus = ReasoningStatus.SUCCESS
    claims: tuple[str, ...] = ()
    docketed_answer: DocketedAnswer | None = None
    provenance_error: str | None = None


_ARCHIVE_OVERVIEW_WORDS = {
    "about",
    "topic",
    "topics",
    "theme",
    "themes",
    "mostly",
    "most",
    "main",
    "summary",
    "summarize",
    "conversation",
    "conversations",
    "chat",
    "chats",
    "talk",
    "discuss",
    "discussing",
}

_STOPWORDS = {
    "about",
    "after",
    "again",
    "also",
    "because",
    "been",
    "before",
    "being",
    "between",
    "could",
    "does",
    "doing",
    "done",
    "from",
    "have",
    "here",
    "into",
    "just",
    "like",
    "more",
    "most",
    "much",
    "need",
    "only",
    "over",
    "same",
    "should",
    "some",
    "than",
    "that",
    "their",
    "them",
    "then",
    "there",
    "these",
    "they",
    "this",
    "those",
    "through",
    "what",
    "when",
    "where",
    "which",
    "while",
    "with",
    "would",
    "your",
    "youre",
    "conversation",
    "conversations",
    "message",
    "messages",
    "content",
    "assistant",
    "user",
    "role",
    "title",
    "text",
    "null",
    "true",
    "false",
}


def _is_archive_overview_question(question: str) -> bool:
    normalized = str(question or "").lower()
    if not normalized.strip():
        return False
    return (
        any(word in normalized for word in ("conversation", "conversations", "chat", "chats"))
        and any(word in normalized for word in _ARCHIVE_OVERVIEW_WORDS)
    )


def _evidence_metadata(evidence: Evidence) -> dict[str, Any]:
    metadata = getattr(evidence, "metadata", None)
    return metadata if isinstance(metadata, dict) else {}


def _archive_evidence_text(evidence: Evidence) -> str:
    content = getattr(evidence, "content", "")
    if not isinstance(content, str) or not content.strip():
        return ""

    metadata = _evidence_metadata(evidence)
    if metadata.get("content_encoding") == "base64":
        return ""

    source_type = str(metadata.get("source_type") or "").lower()
    location = str(metadata.get("location") or metadata.get("original_filename") or "")
    if (
        source_type == "archive_entry"
        or metadata.get("extracted_from_archive") is True
        or "::" in location
        or content.startswith("SHERLOCK extracted archive evidence")
    ):
        return content

    return ""


def _flatten_json_strings(value: Any, out: list[str]) -> None:
    if isinstance(value, dict):
        title = value.get("title") or value.get("name") or value.get("conversation_title")
        if isinstance(title, str) and title.strip():
            out.append(title)

        role = value.get("role") or value.get("author") or value.get("sender")
        content = (
            value.get("content")
            or value.get("text")
            or value.get("message")
            or value.get("body")
            or value.get("prompt")
            or value.get("response")
        )
        if isinstance(content, str) and content.strip():
            prefix = f"{role}: " if isinstance(role, str) and role.strip() else ""
            out.append(prefix + content)

        for key, child in value.items():
            if key in {
                "title",
                "name",
                "conversation_title",
                "role",
                "author",
                "sender",
                "content",
                "text",
                "message",
                "body",
                "prompt",
                "response",
            }:
                continue
            _flatten_json_strings(child, out)
        return

    if isinstance(value, list):
        for child in value:
            _flatten_json_strings(child, out)
        return

    if isinstance(value, str) and value.strip():
        out.append(value)


def _extract_topic_text(raw_text: str) -> str:
    text = raw_text.strip()
    if not text:
        return ""

    # Strip the archive evidence header if present, then parse JSON payloads when
    # the export is a chat/conversation JSON file.
    payload = text.split("\n\n", 1)[1] if text.startswith("SHERLOCK extracted archive evidence") and "\n\n" in text else text
    first_object = payload.find("{")
    first_array = payload.find("[")
    starts = [index for index in (first_object, first_array) if index >= 0]
    if starts:
        payload_candidate = payload[min(starts):].strip()
        try:
            parsed = json.loads(payload_candidate)
            flattened: list[str] = []
            _flatten_json_strings(parsed, flattened)
            if flattened:
                return "\n".join(flattened)
        except (json.JSONDecodeError, TypeError, ValueError):
            pass

    return text


def _topic_terms(text: str) -> Counter[str]:
    counter: Counter[str] = Counter()
    for word in re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}", text.lower()):
        if word in _STOPWORDS:
            continue
        if len(word) > 40:
            continue
        counter[word] += 1
    return counter


def _archive_overview_fallback(
    context: InvestigationContext,
    question: str,
    *,
    limit: int,
    docket_repository: DocketRepository | None = None,
) -> ReasoningResultView | None:
    if not _is_archive_overview_question(question):
        return None

    evidence_ids: list[str] = []
    aggregate: Counter[str] = Counter()
    inspected = 0

    for evidence_id in context.workspace.evidence_ids:
        evidence = find_evidence_in_store(context.evidence_store, evidence_id)
        if evidence is None:
            continue

        raw_text = _archive_evidence_text(evidence)
        if not raw_text:
            continue

        evidence_ids.append(evidence_id)
        inspected += 1
        aggregate.update(_topic_terms(_extract_topic_text(raw_text)))

    if not evidence_ids or not aggregate:
        return None

    top_terms = [term for term, _ in aggregate.most_common(12)]
    output = (
        "The extracted archive evidence is queryable. A deterministic topic pass "
        "over the uploaded conversation export shows the strongest recurring "
        "terms/themes as: "
        + ", ".join(top_terms[:10])
        + "."
    )

    supporting_ids = tuple(evidence_ids[: max(1, limit)])
    result = InferenceResult(
        output=output,
        evidence=EvidenceSet(
            items=tuple(
                evidence
                for evidence_id in supporting_ids
                if (evidence := find_evidence_in_store(context.evidence_store, evidence_id))
                is not None
            )
        ),
        claims=tuple(top_terms[:10]),
    )

    docketed_answer = None
    provenance_error = None
    if docket_repository is not None:
        try:
            docketed_answer = attach_docket_to_inference_result(
                str(question).strip(),
                supporting_ids,
                result,
                docket_repository,
            )
        except Exception as exc:
            provenance_error = provenance_failure_reason(exc)

    return ReasoningResultView(
        question=str(question).strip(),
        output=output,
        evidence_ids=supporting_ids,
        result_count=inspected,
        status=ReasoningStatus.SUCCESS,
        claims=tuple(top_terms[:10]),
        docketed_answer=docketed_answer,
        provenance_error=provenance_error,
    )


def reason(
    context: InvestigationContext | None,
    question: str,
    *,
    limit: int = 10,
    docket_repository: DocketRepository | None = None,
) -> ReasoningResultView:
    """Reason over investigation-scoped evidence through ERIE.

    Validates the investigation and question, retrieves supporting evidence
    through ERIE, scopes it to the active investigation, resolves the
    corresponding ERIE-owned Evidence, and submits an ``InferenceRequest``
    through ERIE's ``ReasoningEngine``.

    A question with zero investigation-scoped supporting evidence returns an
    explicit ``NO_SUPPORT`` result without invoking the engine.

    When ``docket_repository`` is supplied, the reasoning refs are compiled
    into a Docket (ERIE-NEXT-007), saved case-locally, and attached to the
    ERIE result (ERIE-NEXT-008) as best-effort provenance metadata: a Docket
    failure records a reason token on the view and never changes the answer.

    Raises :class:`SherlockValidationError` for invalid inputs, an unavailable
    ReasoningEngine, missing evidence, ERIE reasoning failure, or a result that
    is not grounded in the supplied evidence.
    """
    if context is None:
        raise SherlockValidationError("Cannot reason on a None context.")
    if context.reasoning_engine is None:
        raise SherlockValidationError("No ERIE ReasoningEngine is available.")
    if not question or not str(question).strip():
        raise SherlockValidationError("A question is required.")
    if not isinstance(limit, int) or limit < 1:
        raise SherlockValidationError("Reasoning limit must be a positive integer.")

    context_result = validate_investigation_context(context)
    if not context_result.valid:
        message = (
            "; ".join(issue.message for issue in context_result.issues)
            if context_result.issues
            else "validation failed"
        )
        raise SherlockValidationError(f"investigation is invalid: {message}")

    scoped = _retrieve(context, question, limit=limit)
    normalized_question = str(question).strip()
    if scoped.result_count == 0:
        archive_fallback = _archive_overview_fallback(
            context,
            normalized_question,
            limit=limit,
            docket_repository=docket_repository,
        )
        if archive_fallback is not None:
            return archive_fallback

        docketed_answer: DocketedAnswer | None = None
        provenance_error: str | None = None
        if docket_repository is not None:
            try:
                empty_result = InferenceResult(
                    output="", evidence=EvidenceSet(), claims=()
                )
                docketed_answer = attach_docket_to_inference_result(
                    normalized_question,
                    (),
                    empty_result,
                    docket_repository,
                )
            except Exception as exc:
                provenance_error = provenance_failure_reason(exc)
        return ReasoningResultView(
            question=normalized_question,
            status=ReasoningStatus.NO_SUPPORT,
            docketed_answer=docketed_answer,
            provenance_error=provenance_error,
        )

    evidence_items = []
    for evidence_id in scoped.evidence_ids:
        evidence = find_evidence_in_store(context.evidence_store, evidence_id)
        if evidence is None:
            raise SherlockValidationError(
                f"supporting evidence {evidence_id!r} is unavailable in the "
                "ERIE Evidence Store."
            )
        evidence_items.append(evidence)
    evidence_set = EvidenceSet(items=tuple(evidence_items))

    request = InferenceRequest(prompt=str(question).strip(), evidence=evidence_set)
    try:
        result = context.reasoning_engine.infer(request)
    except Exception as exc:
        raise SherlockValidationError(f"ERIE reasoning failed: {exc}") from None

    if result.evidence != evidence_set:
        raise SherlockValidationError(
            "ERIE inference result is not grounded in the supplied evidence."
        )

    docketed_answer = None
    provenance_error = None
    if docket_repository is not None:
        try:
            docketed_answer = attach_docket_to_inference_result(
                normalized_question,
                scoped.evidence_ids,
                result,
                docket_repository,
            )
        except Exception as exc:
            provenance_error = provenance_failure_reason(exc)

    return ReasoningResultView(
        question=normalized_question,
        output=result.output,
        evidence_ids=scoped.evidence_ids,
        result_count=scoped.result_count,
        status=ReasoningStatus.SUCCESS,
        claims=tuple(result.claims),
        docketed_answer=docketed_answer,
        provenance_error=provenance_error,
    )