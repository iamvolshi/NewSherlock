"""Sherlock evidence source service.

The application-layer boundary for organizing evidence into investigator-facing
sources. A source is an application organization mechanism only — it is neither
storage nor evidence. ERIE remains the authoritative owner of evidence and
evidence semantics; Sherlock references canonical ERIE evidence identities while
grouping them into sources.

All operations are pure and immutable; each returns a new
:class:`InvestigationContext`.
"""

from __future__ import annotations

from typing import Any

from sherlock.exceptions import SherlockValidationError
from sherlock.identity import (
    canonical_source_id as _canonical_source_id,
)
from sherlock.investigation import (
    InvestigationContext,
    _workspace_by_id,
    find_evidence_in_store,
)
from sherlock.lifecycle import (
    add_source as _add_source,
)
from sherlock.lifecycle import (
    append_timeline_event as _append_timeline_event,
)
from sherlock.lifecycle import (
    attach_source_evidence as _attach_source_evidence,
)
from sherlock.lifecycle import (
    detach_source_evidence as _detach_source_evidence,
)
from sherlock.lifecycle import (
    rename_source as _rename_source,
)
from sherlock.models import SherlockApplication, SherlockSource, TimelineEventType

__all__ = [
    "create_source",
    "rename_source",
    "attach_evidence_to_source",
    "detach_evidence_from_source",
    "list_sources",
    "get_source",
    "inspect_source",
]


def _rebuilt_context(
    context: InvestigationContext, application: SherlockApplication
) -> InvestigationContext:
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


def _find_source(
    context: InvestigationContext | None, source_id: str
) -> SherlockSource:
    if context is None:
        raise SherlockValidationError("Cannot inspect a None context.")
    for source in context.workspace.sources:
        if source.source_id == source_id:
            return source
    raise SherlockValidationError(f"source {source_id!r} is not in the workspace.")


def create_source(
    context: InvestigationContext | None,
    source_name: str,
    source_type: str = "",
    *,
    metadata: dict[str, Any] | None = None,
) -> InvestigationContext:
    """Create a new evidence source in the context's workspace.

    Returns a new :class:`InvestigationContext` with the source added and made
    active.

    Raises :class:`SherlockValidationError` for a blank or duplicate name.
    """
    if context is None:
        raise SherlockValidationError("Cannot create a source on a None context.")
    if not source_name or not str(source_name).strip():
        raise SherlockValidationError("A source requires a non-empty name.")

    source_id = _canonical_source_id(source_name, context.workspace.workspace_id)
    source = SherlockSource(
        source_id=source_id,
        source_name=str(source_name).strip(),
        source_type=str(source_type).strip(),
        evidence_ids=(),
        metadata=dict(metadata or {}),
    )
    application = _add_source(
        context.application,
        workspace_id=context.workspace.workspace_id,
        source=source,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.SOURCE_CREATED,
        investigation_id=context.investigation.canonical_id,
        source_id=source.source_id,
    )
    return _rebuilt_context(context, application)


def rename_source(
    context: InvestigationContext | None,
    source_id: str,
    new_name: str,
) -> InvestigationContext:
    """Rename an evidence source, keeping its immutable identity."""
    if context is None:
        raise SherlockValidationError("Cannot rename a source on a None context.")

    application = _rename_source(
        context.application,
        workspace_id=context.workspace.workspace_id,
        source_id=source_id,
        new_name=new_name,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.SOURCE_RENAMED,
        investigation_id=context.investigation.canonical_id,
        source_id=source_id,
    )
    return _rebuilt_context(context, application)


def attach_evidence_to_source(
    context: InvestigationContext | None,
    source_id: str,
    evidence_id: str,
) -> InvestigationContext:
    """Attach a canonical evidence identity to a source.

    The evidence must already be registered in the ERIE Evidence Store.
    Idempotent for an already-attached reference.

    Raises :class:`SherlockValidationError` when the evidence is not in the store
    or the identity is invalid.
    """
    if context is None:
        raise SherlockValidationError("Cannot attach evidence on a None context.")

    if find_evidence_in_store(context.evidence_store, evidence_id) is None:
        raise SherlockValidationError(
            f"Evidence {evidence_id!r} is not registered in the ERIE Evidence "
            "Store and cannot be attached to a source."
        )

    application = _attach_source_evidence(
        context.application,
        workspace_id=context.workspace.workspace_id,
        source_id=source_id,
        evidence_id=evidence_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.EVIDENCE_ATTACHED,
        investigation_id=context.investigation.canonical_id,
        source_id=source_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def detach_evidence_from_source(
    context: InvestigationContext | None,
    source_id: str,
    evidence_id: str,
) -> InvestigationContext:
    """Detach a canonical evidence identity from a source. Idempotent."""
    if context is None:
        raise SherlockValidationError("Cannot detach evidence on a None context.")

    application = _detach_source_evidence(
        context.application,
        workspace_id=context.workspace.workspace_id,
        source_id=source_id,
        evidence_id=evidence_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.EVIDENCE_DETACHED,
        investigation_id=context.investigation.canonical_id,
        source_id=source_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def list_sources(context: InvestigationContext | None) -> tuple[str, ...]:
    """Return the ordered source identities in the context's workspace."""
    if context is None:
        raise SherlockValidationError("Cannot list sources of a None context.")
    return tuple(source.source_id for source in context.workspace.sources)


def get_source(context: InvestigationContext | None, source_id: str) -> SherlockSource:
    """Return the :class:`SherlockSource` for a source identity."""
    return _find_source(context, source_id)


def inspect_source(context: InvestigationContext | None, source_id: str) -> str:
    """Return a concise one-line status summary of an evidence source."""
    source = _find_source(context, source_id)
    if not source.evidence_ids:
        return (
            f"source {source.source_name!r} ({source.source_id}) holds no "
            "evidence references."
        )
    listing = ", ".join(repr(reference) for reference in source.evidence_ids)
    return (
        f"source {source.source_name!r} ({source.source_id}) holds "
        f"{len(source.evidence_ids)} evidence reference(s): {listing}."
    )
