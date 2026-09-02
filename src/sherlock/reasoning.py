"""Sherlock evidence-grounded reasoning service.

Sherlock coordinates; ERIE reasons. This service scopes the investigator's
question to the current investigation's evidence through ERIE retrieval, hands
the grounded evidence set to ERIE's ReasoningEngine, and transports the result.

When ERIE retrieval returns no support, Sherlock returns an explicit
unsupported result. Sherlock never manufactures an answer itself: no term
extraction, no keyword matching, no snippet selection, no constructed
inference. An empty support answer stays empty.

Service failures (ERIE engine unavailable, timed out, or violating its
contract) are surfaced as :class:`ReasoningUnavailableError` — a service
state, never as ``NO_SUPPORT``, which is an epistemic statement about the
evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from erie.api.evidence import EvidenceSet
from erie.api.intelligence import InferenceRequest, InferenceResult
from erie.docket import DocketedAnswer, DocketRepository

from sherlock.exceptions import (
    ReasoningUnavailableError,
    SherlockValidationError,
)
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
    """Epistemic outcome of a Sherlock reasoning operation.

    ``SUCCESS`` means the current investigation's evidence supports the
    answer; ``NO_SUPPORT`` means the reasoning path completed normally but
    the evidence does not support one. Service failure is not represented
    here at all: it raises :class:`ReasoningUnavailableError`.
    """

    SUCCESS = "success"
    NO_SUPPORT = "no_support"


@dataclass(frozen=True)
class ReasoningResultView:
    """Sherlock's immutable application view of an ERIE inference result.

    ``claims`` are the transient inference strings returned by ERIE's
    ReasoningEngine for this answer only — they are not ``SherlockClaim``
    objects and are never persisted into the investigator-owned claim model.
    """

    question: str
    output: str = ""
    evidence_ids: tuple[str, ...] = ()
    result_count: int = 0
    status: ReasoningStatus = ReasoningStatus.SUCCESS
    claims: tuple[str, ...] = ()
    docketed_answer: DocketedAnswer | None = None
    provenance_error: str | None = None


def _attach_docket(
    question: str,
    evidence_ids: tuple[str, ...],
    result: InferenceResult,
    docket_repository: DocketRepository | None,
) -> tuple[DocketedAnswer | None, str | None]:
    """Attach a Docket to an ERIE result when a repository is available."""
    if docket_repository is None:
        return None, None
    try:
        return (
            attach_docket_to_inference_result(
                question, evidence_ids, result, docket_repository
            ),
            None,
        )
    except Exception as exc:
        return None, provenance_failure_reason(exc)


def reason(
    context: InvestigationContext | None,
    question: str,
    *,
    limit: int = 10,
    docket_repository: DocketRepository | None = None,
) -> ReasoningResultView:
    """Reason over investigation-scoped evidence through ERIE.

    Sherlock scopes the question to the investigation (ERIE retrieval),
    hands the resolved evidence set to ERIE's ReasoningEngine, and returns
    the transported result. When retrieval finds no supporting evidence in
    the investigation, the result is an explicit ``NO_SUPPORT`` with an
    empty answer — Sherlock does not synthesize one itself.

    Raises :class:`SherlockValidationError` for invalid caller input and
    :class:`ReasoningUnavailableError` when the ERIE service cannot
    complete (engine failure, unbound engine, or an ungrounded result).
    """
    if context is None:
        raise SherlockValidationError("Cannot reason on a None context.")
    if context.reasoning_engine is None:
        raise ReasoningUnavailableError(
            "No ERIE ReasoningEngine is available."
        )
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

    normalized_question = str(question).strip()
    scoped = _retrieve(context, normalized_question, limit=limit)
    if scoped.result_count == 0:
        docketed_answer, provenance_error = _attach_docket(
            normalized_question,
            (),
            InferenceResult(output="", evidence=EvidenceSet(), claims=()),
            docket_repository,
        )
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
            raise ReasoningUnavailableError(
                f"supporting evidence {evidence_id!r} is unavailable in the "
                "ERIE Evidence Store."
            )
        evidence_items.append(evidence)
    evidence_set = EvidenceSet(items=tuple(evidence_items))

    request = InferenceRequest(prompt=normalized_question, evidence=evidence_set)
    try:
        result = context.reasoning_engine.infer(request)
    except Exception as exc:
        raise ReasoningUnavailableError(f"ERIE reasoning failed: {exc}") from None

    if result.evidence != evidence_set:
        raise ReasoningUnavailableError(
            "ERIE reasoning result is not grounded in the supplied evidence."
        )

    docketed_answer, provenance_error = _attach_docket(
        normalized_question,
        scoped.evidence_ids,
        result,
        docket_repository,
    )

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
