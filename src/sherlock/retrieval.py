"""Sherlock retrieval service.

Sherlock asks; ERIE retrieves. This service coordinates an investigator query
through ERIE's concrete ``Retriever`` and constrains the returned ERIE-owned
evidence to the active investigation's Evidence Manifest. It implements no
retrieval semantics: candidate search, deterministic ordering, and limit
handling all belong to ERIE.

Retrieval is read-only: it never mutates evidence membership, sources, the
manifest, claims, findings, relationships, collections, or ERIE Evidence, and it
records no timeline event.
"""

from __future__ import annotations

from dataclasses import dataclass

from erie.api.retrieval import RetrievalRequest

from sherlock.exceptions import (
    ReasoningUnavailableError,
    SherlockValidationError,
)
from sherlock.investigation import (
    InvestigationContext,
    evidence_canonical_id,
)
from sherlock.manifest import (
    build_manifest,
)

__all__ = [
    "RetrievalResultView",
    "retrieve",
]


@dataclass(frozen=True)
class RetrievalResultView:
    """Sherlock's immutable application view of an ERIE retrieval result.

    Contains the original query and the ordered canonical evidence references
    that belong to the active investigation. It never embeds ERIE ``Evidence``
    and manufactures no scores, confidence, ranking, or explanations.
    """

    query: str
    evidence_ids: tuple[str, ...] = ()
    result_count: int = 0


def retrieve(
    context: InvestigationContext | None,
    query: str,
    *,
    limit: int = 10,
) -> RetrievalResultView:
    """Retrieve evidence relevant to an investigator query, scoped to the investigation.

    Validates the investigation context and query, builds an ERIE
    ``RetrievalRequest``, calls the ERIE ``Retriever``, and surfaces only those
    canonical evidence references that participate in the active investigation's
    Evidence Manifest.

    Raises :class:`SherlockValidationError` for an invalid context or query,
    and :class:`ReasoningUnavailableError` when the ERIE retrieval service is
    unavailable or fails — a service state, never an evidence-support
    statement.
    """
    if context is None:
        raise SherlockValidationError("Cannot retrieve on a None context.")
    if context.retriever is None:
        raise ReasoningUnavailableError("No ERIE Retriever is available.")
    if not query or not str(query).strip():
        raise SherlockValidationError("A retrieval query is required.")
    if not isinstance(limit, int) or limit < 1:
        raise SherlockValidationError("Retrieval limit must be a positive integer.")

    request = RetrievalRequest(query=str(query).strip(), limit=limit)
    try:
        result = context.retriever.retrieve(request)
    except Exception as exc:
        raise ReasoningUnavailableError(
            f"ERIE retrieval failed: {exc}"
        ) from None

    manifest_ids = {
        entry.evidence_id for entry in build_manifest(context).entries
    }
    evidence_ids = tuple(
        sorted(
            {
                evidence_canonical_id(evidence)
                for evidence in result.evidence
                if evidence_canonical_id(evidence) in manifest_ids
            }
        )
    )

    return RetrievalResultView(
        query=str(query).strip(),
        evidence_ids=evidence_ids,
        result_count=len(evidence_ids),
    )
