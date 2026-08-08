"""Sherlock evidence store service.

The application-layer boundary between Sherlock and ERIE for evidence. Sherlock
coordinates a real ERIE ``EvidenceStore`` obtained through the container; it
never implements its own evidence repository and never copies ERIE's Evidence
model. The store is authoritative for evidence; Sherlock's workspace remains a
validated application view of canonical ERIE evidence identities.

All operations are pure and immutable; each returns a new
:class:`InvestigationContext` where relevant.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from erie.api.evidence import Evidence, EvidenceReference
from erie.evidence import (
    canonicalize as _canonicalize,
)
from erie.evidence import (
    create_artifact as _create_artifact,
)
from erie.evidence import (
    create_source as _create_source,
)
from erie.evidence.exceptions import EvidenceError

from sherlock.exceptions import (
    DuplicateEvidenceError,
    SherlockValidationError,
    UnknownEvidenceError,
)
from sherlock.investigation import (
    InvestigationContext,
    _workspace_by_id,
    evidence_canonical_id,
    find_evidence_in_store,
)
from sherlock.lifecycle import (
    add_evidence_reference as _add_evidence_reference,
)
from sherlock.lifecycle import (
    append_timeline_event as _append_timeline_event,
)
from sherlock.lifecycle import (
    remove_evidence_reference as _remove_evidence_reference,
)
from sherlock.models import SherlockApplication, TimelineEventType

__all__ = [
    "register_investigator_evidence",
    "register_evidence",
    "retrieve_evidence",
    "list_evidence",
    "remove_evidence",
    "evidence_count",
    "inspect_evidence",
]

_EPOCH = datetime(1970, 1, 1)


def _rebuilt_context(
    context: InvestigationContext, application: SherlockApplication
) -> InvestigationContext:
    """Return ``context`` with its application and workspace rebuilt."""
    workspace = _workspace_by_id(application, context.workspace.workspace_id)
    return InvestigationContext(
        application=application,
        workspace=workspace,
        investigation=context.investigation,
        session=context.session,
        evidence_store=context.evidence_store,
        retriever=context.retriever,
        reasoning_engine=context.reasoning_engine,
    )


def register_investigator_evidence(
    context: InvestigationContext | None,
    *,
    content: str,
    source_type: str,
    location: str,
    acquired_at: datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> InvestigationContext:
    """Register investigator-supplied material as a new ERIE ``Evidence``.

    Constructs the evidence through ERIE's own lifecycle (``create_source``,
    ``create_artifact``, ``canonicalize``), stores it through the authoritative
    ``EvidenceStore``, and adds the canonical identity ERIE produced to the
    context's workspace.

    Sherlock never derives or rewrites the canonical identity — it uses the
    ``canonical_`` id that ERIE's construction produces.

    Raises :class:`DuplicateEvidenceError` when identical content is already
    referenced, and :class:`SherlockValidationError` for invalid inputs.
    """
    if context is None:
        raise SherlockValidationError("Cannot register evidence on a None context.")
    if not content or not str(content).strip():
        raise SherlockValidationError("Investigator evidence requires non-empty content.")
    if not source_type or not str(source_type).strip():
        raise SherlockValidationError("Investigator evidence requires a source type.")
    if not location or not str(location).strip():
        raise SherlockValidationError("Investigator evidence requires a source location.")

    try:
        source = _create_source(source_type, location)
        artifact = _create_artifact(source, content, acquired_at=acquired_at)
        canonical = _canonicalize(artifact)
    except EvidenceError as exc:
        raise SherlockValidationError(f"could not construct evidence: {exc}") from None

    evidence_id = canonical.canonical_id
    if evidence_id in context.workspace.evidence_ids:
        raise DuplicateEvidenceError(
            f"Evidence {evidence_id!r} is already registered in this workspace."
        )

    evidence = Evidence(
        content=artifact.content,
        reference=EvidenceReference(
            source_id=source.source_id,
            location=location,
            acquired_at=acquired_at if acquired_at is not None else _EPOCH,
        ),
        metadata=dict(metadata or {}),
    )
    context.evidence_store.put(evidence)

    application = _add_evidence_reference(
        context.application,
        workspace_id=context.workspace.workspace_id,
        evidence_id=evidence_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.EVIDENCE_REGISTERED,
        investigation_id=context.investigation.canonical_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def register_evidence(
    context: InvestigationContext | None,
    evidence: Evidence,
) -> InvestigationContext:
    """Register an :class:`Evidence` with the ERIE Evidence Store.

    Stores the evidence in the authoritative store and adds its canonical
    evidence identity to the context's workspace, keeping the two synchronized.

    Raises :class:`DuplicateEvidenceError` when the canonical identity is
    already referenced in the workspace.
    """
    if context is None:
        raise SherlockValidationError("Cannot register evidence on a None context.")

    evidence_id = evidence_canonical_id(evidence)
    if evidence_id in context.workspace.evidence_ids:
        raise DuplicateEvidenceError(
            f"Evidence {evidence_id!r} is already registered in this workspace."
        )

    context.evidence_store.put(evidence)

    application = _add_evidence_reference(
        context.application,
        workspace_id=context.workspace.workspace_id,
        evidence_id=evidence_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.EVIDENCE_REGISTERED,
        investigation_id=context.investigation.canonical_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def retrieve_evidence(
    context: InvestigationContext | None,
    evidence_id: str,
) -> Evidence:
    """Retrieve the :class:`Evidence` for a canonical evidence identity.

    Reads from the authoritative ERIE Evidence Store.

    Raises :class:`UnknownEvidenceError` when no stored evidence matches.
    """
    if context is None:
        raise SherlockValidationError("Cannot retrieve evidence from a None context.")

    evidence = find_evidence_in_store(context.evidence_store, evidence_id)
    if evidence is None:
        raise UnknownEvidenceError(
            f"Evidence {evidence_id!r} is not present in the ERIE Evidence Store."
        )
    return evidence


def list_evidence(context: InvestigationContext | None) -> tuple[str, ...]:
    """Return the canonical ERIE evidence references in the context's workspace."""
    if context is None:
        raise SherlockValidationError("Cannot list evidence of a None context.")
    return context.workspace.evidence_ids


def remove_evidence(
    context: InvestigationContext | None,
    evidence_id: str,
) -> InvestigationContext:
    """Remove an evidence reference from the context's workspace.

    The workspace no longer references the evidence; the store retains the
    record (evidence is durable and never destroyed). Idempotent for an absent
    reference.
    """
    if context is None:
        raise SherlockValidationError("Cannot remove evidence from a None context.")

    application = _remove_evidence_reference(
        context.application,
        workspace_id=context.workspace.workspace_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def evidence_count(context: InvestigationContext | None) -> int:
    """Return the number of evidence references in the context's workspace."""
    if context is None:
        raise SherlockValidationError("Cannot count evidence of a None context.")
    return len(context.workspace.evidence_ids)


def inspect_evidence(context: InvestigationContext | None) -> str:
    """Return a concise one-line status summary of the evidence workspace.

    Reports the workspace evidence reference count together with the store
    record count (the store's authoritative view), without exposing storage
    internals.
    """
    if context is None:
        raise SherlockValidationError("Cannot inspect evidence of a None context.")
    references = context.workspace.evidence_ids
    store_count = len(context.evidence_store.find("").items)
    if not references:
        return (
            f"workspace {context.workspace.workspace_name!r} holds no evidence "
            f"references ({store_count} record(s) in the ERIE Evidence Store)."
        )
    listing = ", ".join(repr(reference) for reference in references)
    return (
        f"workspace {context.workspace.workspace_name!r} holds "
        f"{len(references)} evidence reference(s): {listing} "
        f"({store_count} record(s) in the ERIE Evidence Store)."
    )
