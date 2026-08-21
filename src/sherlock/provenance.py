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

A second surface (``serialize_docket_provenance``) inspects a stored Docket
directly by id through ERIE's repository and custody traversal boundaries —
for callers that hold a Docket id without an answer. A third surface
(``serialize_docket_index``) lists a case's stored Dockets as reference-only
records for discovery before inspection.

No Docket ids, source references, evidence references, or custody edges are
invented here; no evidence content, source content, answer content, or
rendered explanation is copied into the payload. Serialization carries
reference ids only.

Provenance is best-effort but explicit: attachment failures are recorded as a
short reason token and surfaced as ``provenance.available = false`` — never
hidden and never silently replaced with an empty chain.
"""

from __future__ import annotations

from dataclasses import dataclass

from erie.api.intelligence import InferenceResult
from erie.docket import (
    CustodyEdge,
    CustodyNode,
    Docket,
    DocketedAnswer,
    DocketedAnswerProvenance,
    DocketRepository,
    attach_docket_to_answer,
    build_docket_lineage_chain,
    create_docket_from_retrieved_refs,
    inspect_docketed_answer,
    is_docket_id,
    validate_docket_custody_chain,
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
    "serialize_docket_index",
    "serialize_docket_index_entry",
    "serialize_docket_provenance",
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


def serialize_docket_provenance(
    docket_id: str,
    docket_repository: DocketRepository,
) -> dict[str, object]:
    """Serialize a Docket's provenance directly from a case-local repository.

    Validates the Docket id shape, loads the Docket through the repository
    (failing clearly when absent), computes its lineage custody chain through
    ERIE's existing traversal, validates the chain, and serializes it with the
    shared node/edge serializers. Read-only: nothing is created, saved, or
    attached; no content is embedded.

    Raises ``ValueError`` for a malformed Docket id and
    :class:`~erie.docket.exceptions.DocketNotFoundError` for an absent Docket;
    callers map these to HTTP statuses.
    """
    if not is_docket_id(docket_id):
        raise ValueError(f"docket_id must be a valid 'docket_' id: {docket_id!r}.")
    docket = docket_repository.get(docket_id)
    if docket is None:
        raise DocketNotFoundError(
            f"Docket {docket_id!r} is not in this case's Docket repository."
        )
    chain = build_docket_lineage_chain(docket_id, docket_repository)
    validate_docket_custody_chain(chain)
    return {
        "available": True,
        "docket_id": docket_id,
        "custody": {
            "nodes": [serialize_custody_node(node) for node in chain.nodes],
            "edges": [serialize_custody_edge(edge) for edge in chain.edges],
            "missing_docket_ids": list(chain.missing_docket_ids),
        },
    }


def serialize_docket_index_entry(docket: Docket) -> dict[str, object]:
    """Serialize one Docket record as a reference-only index entry.

    Docket model fields only, tuples as lists. No custody chain, no answer
    object, no evidence or source content.
    """
    return {
        "docket_id": docket.docket_id,
        "target": docket.target,
        "member_evidence_ids": list(docket.member_evidence_ids),
        "source_ids": list(docket.source_ids),
        "retrieval_context_id": docket.retrieval_context_id,
        "parent_docket_id": docket.parent_docket_id,
        "unresolved": list(docket.unresolved),
        "derived_output_ids": list(docket.derived_output_ids),
        "revision": docket.revision,
    }


@dataclass(frozen=True, slots=True)
class _DocketIndexFilters:
    """Normalized, validated Docket index filter values ready to apply."""

    target: str | None
    unresolved: bool | None
    unresolved_supplied: bool
    status: str | None
    source_id: str | None
    evidence_id: str | None
    parent_docket_id: str | None
    has_parent: bool | None
    revision: int | None
    retrieval_context_id: str | None
    has_retrieval_context: bool | None
    derived_output_id: str | None
    has_derived_outputs: bool | None


def _normalize_docket_index_filters(
    *,
    target: str | None,
    unresolved: bool | None,
    status: str | None,
    source_id: str | None,
    evidence_id: str | None,
    parent_docket_id: str | None,
    has_parent: bool | None,
    revision: int | None,
    retrieval_context_id: str | None,
    has_retrieval_context: bool | None,
    derived_output_id: str | None,
    has_derived_outputs: bool | None,
) -> _DocketIndexFilters:
    """Validate and normalize incoming filter args into a ready-to-apply object.

    Raises ``ValueError`` for invalid values, empty refs, conflicting
    status/unresolved flags, or conflicting ref + has_* = false pairs.
    """
    normalized_target = target.strip().lower() if target is not None else None

    status_flag: bool | None = None
    normalized_status: str | None = None
    if status is not None:
        normalized_status = status.strip().lower()
        if not normalized_status or normalized_status not in ("resolved", "unresolved"):
            raise ValueError("status filter must be 'resolved' or 'unresolved'.")
        status_flag = normalized_status == "unresolved"
    if (
        unresolved is not None
        and status_flag is not None
        and unresolved != status_flag
    ):
        raise ValueError("conflicting filters: unresolved and status disagree.")
    unresolved_flag = unresolved if unresolved is not None else status_flag

    normalized_source_id = source_id.strip() if source_id is not None else None
    if source_id is not None and not normalized_source_id:
        raise ValueError("source_id filter must be non-empty.")
    normalized_evidence_id = evidence_id.strip() if evidence_id is not None else None
    if evidence_id is not None and not normalized_evidence_id:
        raise ValueError("evidence_id filter must be non-empty.")

    normalized_parent = (
        parent_docket_id.strip() if parent_docket_id is not None else None
    )
    if parent_docket_id is not None and not normalized_parent:
        raise ValueError("parent_docket_id filter must be non-empty.")
    if normalized_parent is not None and not is_docket_id(normalized_parent):
        raise ValueError(
            f"parent_docket_id must be a valid 'docket_' id: {normalized_parent!r}."
        )
    if parent_docket_id is not None and has_parent is False:
        raise ValueError(
            "conflicting filters: parent_docket_id cannot be combined with "
            "has_parent=false."
        )
    if revision is not None and revision < 0:
        raise ValueError("revision filter must be 0 or a positive integer.")

    normalized_retrieval_context = (
        retrieval_context_id.strip() if retrieval_context_id is not None else None
    )
    if retrieval_context_id is not None and not normalized_retrieval_context:
        raise ValueError("retrieval_context_id filter must be non-empty.")
    if retrieval_context_id is not None and has_retrieval_context is False:
        raise ValueError(
            "conflicting filters: retrieval_context_id cannot be combined "
            "with has_retrieval_context=false."
        )
    normalized_derived_output = (
        derived_output_id.strip() if derived_output_id is not None else None
    )
    if derived_output_id is not None and not normalized_derived_output:
        raise ValueError("derived_output_id filter must be non-empty.")
    if derived_output_id is not None and has_derived_outputs is False:
        raise ValueError(
            "conflicting filters: derived_output_id cannot be combined with "
            "has_derived_outputs=false."
        )

    return _DocketIndexFilters(
        target=normalized_target,
        unresolved=unresolved_flag,
        unresolved_supplied=unresolved is not None,
        status=normalized_status,
        source_id=normalized_source_id,
        evidence_id=normalized_evidence_id,
        parent_docket_id=normalized_parent,
        has_parent=has_parent,
        revision=revision,
        retrieval_context_id=normalized_retrieval_context,
        has_retrieval_context=has_retrieval_context,
        derived_output_id=normalized_derived_output,
        has_derived_outputs=has_derived_outputs,
    )


def _apply_docket_index_filters(
    dockets: list[Docket],
    filters: _DocketIndexFilters,
) -> list[Docket]:
    """Apply deterministic AND filters over stored Docket fields."""
    if filters.target is not None:
        dockets = [d for d in dockets if d.target == filters.target]
    if filters.unresolved is not None:
        dockets = [d for d in dockets if bool(d.unresolved) == filters.unresolved]
    if filters.source_id is not None:
        dockets = [d for d in dockets if filters.source_id in d.source_ids]
    if filters.evidence_id is not None:
        dockets = [d for d in dockets if filters.evidence_id in d.member_evidence_ids]
    if filters.parent_docket_id is not None:
        dockets = [d for d in dockets if d.parent_docket_id == filters.parent_docket_id]
    if filters.has_parent is not None:
        dockets = [
            d for d in dockets if (d.parent_docket_id is not None) == filters.has_parent
        ]
    if filters.revision is not None:
        dockets = [d for d in dockets if d.revision == filters.revision]
    if filters.retrieval_context_id is not None:
        dockets = [
            d for d in dockets if d.retrieval_context_id == filters.retrieval_context_id
        ]
    if filters.has_retrieval_context is not None:
        dockets = [
            d
            for d in dockets
            if (d.retrieval_context_id is not None) == filters.has_retrieval_context
        ]
    if filters.derived_output_id is not None:
        dockets = [
            d for d in dockets if filters.derived_output_id in d.derived_output_ids
        ]
    if filters.has_derived_outputs is not None:
        dockets = [
            d for d in dockets if bool(d.derived_output_ids) == filters.has_derived_outputs
        ]
    return dockets


def _docket_index_filters_supplied(filters: _DocketIndexFilters) -> bool:
    """Return whether any filter field was supplied (not None)."""
    return any(
        getattr(filters, field) is not None
        for field in (
            "target",
            "unresolved",
            "status",
            "source_id",
            "evidence_id",
            "parent_docket_id",
            "has_parent",
            "revision",
            "retrieval_context_id",
            "has_retrieval_context",
            "derived_output_id",
            "has_derived_outputs",
        )
    )


def _serialize_docket_index_filter_block(
    filters: _DocketIndexFilters,
) -> dict[str, object]:
    """Build the normalized filter echo block for filtered responses."""
    block: dict[str, object] = {}
    if filters.target is not None:
        block["target"] = filters.target
    if filters.unresolved_supplied and filters.unresolved is not None:
        block["unresolved"] = filters.unresolved
    if filters.status is not None:
        block["status"] = filters.status
    if filters.source_id is not None:
        block["source_id"] = filters.source_id
    if filters.evidence_id is not None:
        block["evidence_id"] = filters.evidence_id
    if filters.parent_docket_id is not None:
        block["parent_docket_id"] = filters.parent_docket_id
    if filters.has_parent is not None:
        block["has_parent"] = filters.has_parent
    if filters.revision is not None:
        block["revision"] = filters.revision
    if filters.retrieval_context_id is not None:
        block["retrieval_context_id"] = filters.retrieval_context_id
    if filters.has_retrieval_context is not None:
        block["has_retrieval_context"] = filters.has_retrieval_context
    if filters.derived_output_id is not None:
        block["derived_output_id"] = filters.derived_output_id
    if filters.has_derived_outputs is not None:
        block["has_derived_outputs"] = filters.has_derived_outputs
    return block


def serialize_docket_index(
    case_id: str,
    docket_repository: DocketRepository,
    *,
    target: str | None = None,
    unresolved: bool | None = None,
    status: str | None = None,
    source_id: str | None = None,
    evidence_id: str | None = None,
    parent_docket_id: str | None = None,
    has_parent: bool | None = None,
    revision: int | None = None,
    retrieval_context_id: str | None = None,
    has_retrieval_context: bool | None = None,
    derived_output_id: str | None = None,
    has_derived_outputs: bool | None = None,
) -> dict[str, object]:
    """Serialize the Docket index for one case from its local repository.

    Lists stored Dockets through the repository boundary and sorts
    deterministically by ``docket_id`` ascending. Read-only: nothing is
    created, saved, traversed, or reasoned over.

    Filters are deterministic metadata filters over stored Docket records.
    Reference ids are stripped but never lowercased; empty reference filters
    are rejected. All supplied filters compose as AND. A ``filter`` block is
    added only for filtered responses, echoing each supplied filter, so the
    unfiltered response shape remains unchanged.

    Raises ``ValueError`` for invalid values, empty refs, conflicting
    status/unresolved flags, or conflicting ref + has_* = false pairs.
    """
    filters = _normalize_docket_index_filters(
        target=target,
        unresolved=unresolved,
        status=status,
        source_id=source_id,
        evidence_id=evidence_id,
        parent_docket_id=parent_docket_id,
        has_parent=has_parent,
        revision=revision,
        retrieval_context_id=retrieval_context_id,
        has_retrieval_context=has_retrieval_context,
        derived_output_id=derived_output_id,
        has_derived_outputs=has_derived_outputs,
    )

    dockets = _apply_docket_index_filters(
        sorted(docket_repository.list(), key=lambda d: d.docket_id),
        filters,
    )

    body: dict[str, object] = {
        "case_id": case_id,
        "count": len(dockets),
        "dockets": [serialize_docket_index_entry(docket) for docket in dockets],
    }
    if _docket_index_filters_supplied(filters):
        body["filter"] = _serialize_docket_index_filter_block(filters)
    return body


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
