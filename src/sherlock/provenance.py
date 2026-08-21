"""Sherlock adapter over ERIE's Docket-backed answer provenance.

ERIE owns Docket provenance; Sherlock transports it. This module is the
Sherlock-side bridge between the reasoning service and ERIE's existing
boundaries:

    reasoning result evidence refs
    -> create Docket from retrieved refs (ERIE-NEXT-007)
    -> save Docket in a case-local Docket repository
    -> attach Docket to the InferenceResult (ERIE-NEXT-008)
    -> inspect the DocketedAnswer (ERIE-NEXT-009)
    -> serialize a reference-only provenance payload

No Docket ids, source references, evidence references, or custody edges are
invented here; no evidence content, source content, answer content, or
rendered explanation is copied into the payload. Serialization carries
reference ids only.

Provenance is best-effort but explicit: attachment failures are recorded as a
short reason token and surfaced as ``provenance.available = false`` — never
hidden and never silently replaced with an empty chain.
"""

from __future__ import annotations

from erie.api.intelligence import InferenceResult
from erie.docket import (
    CustodyEdge,
    CustodyNode,
    DocketedAnswer,
    DocketedAnswerProvenance,
    DocketRepository,
    attach_docket_to_answer,
    create_docket_from_retrieved_refs,
    inspect_docketed_answer,
)
from erie.docket.exceptions import (
    DocketError,
    DocketNotFoundError,
    DocketRepositoryError,
)

__all__ = [
    "attach_docket_to_inference_result",
    "provenance_failure_reason",
    "provenance_unavailable",
    "serialize_ask_provenance",
    "serialize_custody_edge",
    "serialize_custody_node",
    "serialize_docketed_answer_provenance",
]

_NO_SUPPORT_MARKER = "no_support"


def attach_docket_to_inference_result(
    question: str,
    evidence_ids: tuple[str, ...],
    result: InferenceResult,
    docket_repository: DocketRepository,
) -> DocketedAnswer:
    """Create a Docket from reasoning refs, save it, and attach it (ERIE bridge).

    The Docket is composed from the canonical evidence ids the reasoning view
    already exposes, saved into the case-local Docket repository (idempotent:
    Docket identity is deterministic, so a repeated compilation saves as a
    no-op), and attached to the untouched ERIE ``InferenceResult``.

    An empty compilation creates an explicit no-support Docket
    (``allow_empty``) that preserves the no-support reason as an unresolved
    reference. Answer wording and support logic are never changed. Raises on
    failure; callers decide the policy.
    """
    no_support = not evidence_ids
    docket = create_docket_from_retrieved_refs(
        target=question,
        evidence_ids=evidence_ids,
        unresolved=(f"{_NO_SUPPORT_MARKER}:{question}",) if no_support else (),
        allow_empty=no_support,
    )
    docket_repository.save(docket)
    return attach_docket_to_answer(result, docket)


def provenance_failure_reason(exc: BaseException) -> str:
    """Map a Docket failure to a short, stable reason token."""
    if isinstance(exc, DocketNotFoundError):
        return "docket_not_found"
    if isinstance(exc, DocketRepositoryError):
        return "docket_store_error"
    if isinstance(exc, DocketError):
        return "docket_error"
    return "docket_error"


def serialize_custody_node(node: CustodyNode) -> dict[str, str]:
    """Serialize a custody node as kind/ref_id only. Reference-only."""
    return {"kind": node.kind.value, "ref_id": node.ref_id}


def serialize_custody_edge(edge: CustodyEdge) -> dict[str, object]:
    """Serialize a custody edge as kind/from/to only. Reference-only."""
    return {
        "kind": edge.kind.value,
        "from": serialize_custody_node(edge.from_node),
        "to": serialize_custody_node(edge.to_node),
    }


def serialize_docketed_answer_provenance(
    provenance: DocketedAnswerProvenance,
) -> dict[str, object]:
    """Serialize inspected provenance as a reference-only payload.

    Includes the Docket id and the custody chain (nodes, edges,
    missing_docket_ids). The answer object and the Docket object are never
    serialized inside provenance; no content is embedded.
    """
    chain = provenance.custody_chain
    return {
        "available": True,
        "docket_id": provenance.docket_id,
        "custody": {
            "nodes": [serialize_custody_node(node) for node in chain.nodes],
            "edges": [serialize_custody_edge(edge) for edge in chain.edges],
            "missing_docket_ids": list(chain.missing_docket_ids),
        },
    }


def provenance_unavailable(reason: str) -> dict[str, object]:
    """Explicit unavailable-provenance payload. Never an empty fake chain."""
    return {"available": False, "reason": reason}


def serialize_ask_provenance(
    docketed_answer: DocketedAnswer | None,
    provenance_error: str | None,
    docket_repository: DocketRepository,
) -> dict[str, object]:
    """Build the /ask provenance payload from a reasoned view.

    Inspects the attached DocketedAnswer through ERIE's existing inspection
    boundary and serializes the reference-only custody view. Absent or failed
    attachment yields an explicit ``available=false`` payload with a reason —
    the answer itself is unaffected.
    """
    if docketed_answer is None:
        return provenance_unavailable(provenance_error or "not_created")
    try:
        inspected = inspect_docketed_answer(docketed_answer, docket_repository)
    except DocketError as exc:
        return provenance_unavailable(provenance_failure_reason(exc))
    return serialize_docketed_answer_provenance(inspected)