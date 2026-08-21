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

from dataclasses import dataclass
from enum import StrEnum

from erie.api.evidence import EvidenceSet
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
