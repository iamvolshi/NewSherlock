"""Sherlock relationships service.

A Relationship is an explicit investigator-defined connection between two
objects. Sherlock records how things relate; it never infers relationships.
Endpoints may reference a Claim, Finding, Evidence (canonical identity only),
or Evidence Source. Sherlock owns investigative structure; ERIE owns evidence
semantics.
"""

from __future__ import annotations

from typing import Any

from sherlock.exceptions import SherlockValidationError
from sherlock.identity import (
    canonical_relationship_id as _canonical_relationship_id,
)
from sherlock.investigation import (
    InvestigationContext,
    _workspace_by_id,
    find_evidence_in_store,
)
from sherlock.lifecycle import (
    add_relationship as _add_relationship,
)
from sherlock.lifecycle import (
    append_timeline_event as _append_timeline_event,
)
from sherlock.lifecycle import (
    change_relationship_status as _change_relationship_status,
)
from sherlock.lifecycle import (
    update_relationship_notes as _update_relationship_notes,
)
from sherlock.models import (
    RelationshipEndpoint,
    RelationshipEndpointKind,
    RelationshipStatus,
    RelationshipType,
    SherlockApplication,
    SherlockRelationship,
    TimelineEventType,
)

__all__ = [
    "create_relationship",
    "update_relationship_notes",
    "close_relationship",
    "get_relationship",
    "list_relationships",
    "inspect_relationship",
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


def _coerce_kind(value: RelationshipEndpointKind | str) -> RelationshipEndpointKind:
    if isinstance(value, RelationshipEndpointKind):
        return value
    try:
        return RelationshipEndpointKind(str(value))
    except ValueError:
        raise SherlockValidationError(
            f"relationship endpoint kind {value!r} is unsupported."
        ) from None


def _coerce_type(value: RelationshipType | str) -> RelationshipType:
    if isinstance(value, RelationshipType):
        return value
    try:
        return RelationshipType(str(value))
    except ValueError:
        raise SherlockValidationError(
            f"relationship type {value!r} is unsupported."
        ) from None


def _endpoint_exists(context: InvestigationContext, endpoint: RelationshipEndpoint) -> bool:
    if endpoint.kind == RelationshipEndpointKind.CLAIM:
        return any(c.claim_id == endpoint.reference for c in context.workspace.claims)
    if endpoint.kind == RelationshipEndpointKind.FINDING:
        return any(f.finding_id == endpoint.reference for f in context.workspace.findings)
    if endpoint.kind == RelationshipEndpointKind.EVIDENCE:
        return (
            endpoint.reference in context.workspace.evidence_ids
            and find_evidence_in_store(context.evidence_store, endpoint.reference)
            is not None
        )
    if endpoint.kind == RelationshipEndpointKind.SOURCE:
        return any(
            s.source_id == endpoint.reference for s in context.workspace.sources
        )
    return False


def create_relationship(
    context: InvestigationContext | None,
    relationship_type: RelationshipType | str,
    source_kind: RelationshipEndpointKind | str,
    source_reference: str,
    target_kind: RelationshipEndpointKind | str,
    target_reference: str,
    notes: str = "",
    *,
    metadata: dict[str, Any] | None = None,
) -> InvestigationContext:
    """Create an explicit investigator-defined relationship.

    The source and target endpoints must reference existing workspace objects;
    evidence endpoints must reference canonical evidence in the ERIE
    EvidenceStore. Self-referential relationships are rejected.

    Raises :class:`SherlockValidationError` for invalid types, unresolved
    endpoints, or self-referential relationships.
    """
    if context is None:
        raise SherlockValidationError("Cannot create a relationship on a None context.")

    relationship_type_value = _coerce_type(relationship_type)
    source = RelationshipEndpoint(
        kind=_coerce_kind(source_kind), reference=str(source_reference).strip()
    )
    target = RelationshipEndpoint(
        kind=_coerce_kind(target_kind), reference=str(target_reference).strip()
    )

    if source.kind == target.kind and source.reference == target.reference:
        raise SherlockValidationError(
            "self-referential relationships are not allowed."
        )
    if not _endpoint_exists(context, source):
        raise SherlockValidationError(
            f"relationship source endpoint {source.reference!r} does not "
            "resolve in the workspace."
        )
    if not _endpoint_exists(context, target):
        raise SherlockValidationError(
            f"relationship target endpoint {target.reference!r} does not "
            "resolve in the workspace."
        )

    relationship_id = _canonical_relationship_id(
        relationship_type_value.value,
        source.kind.value,
        source.reference,
        target.kind.value,
        target.reference,
        context.workspace.workspace_id,
    )
    relationship = SherlockRelationship(
        relationship_id=relationship_id,
        relationship_type=relationship_type_value,
        source=source,
        target=target,
        status=RelationshipStatus.ACTIVE,
        notes=str(notes),
        metadata=dict(metadata or {}),
    )
    application = _add_relationship(
        context.application,
        workspace_id=context.workspace.workspace_id,
        relationship=relationship,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.RELATIONSHIP_CREATED,
        investigation_id=context.investigation.canonical_id,
        relationship_id=relationship_id,
    )
    return _rebuilt_context(context, application)


def update_relationship_notes(
    context: InvestigationContext | None,
    relationship_id: str,
    new_notes: str,
) -> InvestigationContext:
    """Update a relationship's investigator notes."""
    if context is None:
        raise SherlockValidationError("Cannot update a relationship on a None context.")

    application = _update_relationship_notes(
        context.application,
        workspace_id=context.workspace.workspace_id,
        relationship_id=relationship_id,
        new_notes=new_notes,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.RELATIONSHIP_UPDATED,
        investigation_id=context.investigation.canonical_id,
        relationship_id=relationship_id,
    )
    return _rebuilt_context(context, application)


def close_relationship(
    context: InvestigationContext | None,
    relationship_id: str,
) -> InvestigationContext:
    """Close a relationship (transition to the closed status)."""
    if context is None:
        raise SherlockValidationError("Cannot close a relationship on a None context.")

    application = _change_relationship_status(
        context.application,
        workspace_id=context.workspace.workspace_id,
        relationship_id=relationship_id,
        status=RelationshipStatus.CLOSED,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.RELATIONSHIP_CLOSED,
        investigation_id=context.investigation.canonical_id,
        relationship_id=relationship_id,
    )
    return _rebuilt_context(context, application)


def get_relationship(
    context: InvestigationContext | None, relationship_id: str
) -> SherlockRelationship:
    """Return the :class:`SherlockRelationship` for a relationship identity."""
    if context is None:
        raise SherlockValidationError("Cannot get a relationship on a None context.")
    for relationship in context.workspace.relationships:
        if relationship.relationship_id == relationship_id:
            return relationship
    raise SherlockValidationError(
        f"relationship {relationship_id!r} is not in the workspace."
    )


def list_relationships(context: InvestigationContext | None) -> tuple[str, ...]:
    """Return the ordered relationship identities in the context's workspace."""
    if context is None:
        raise SherlockValidationError("Cannot list relationships of a None context.")
    return tuple(
        relationship.relationship_id for relationship in context.workspace.relationships
    )


def inspect_relationship(
    context: InvestigationContext | None, relationship_id: str
) -> str:
    """Return a concise one-line status summary of a relationship."""
    relationship = get_relationship(context, relationship_id)
    return (
        f"relationship {relationship.relationship_id!r} [{relationship.status.value}] "
        f"{relationship.relationship_type.value} "
        f"{relationship.source.kind.value}:{relationship.source.reference} -> "
        f"{relationship.target.kind.value}:{relationship.target.reference}."
    )
