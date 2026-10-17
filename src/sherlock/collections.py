"""Sherlock collections service.

A Collection is an investigator-owned grouping of investigation objects created
for organization and workflow. It does not imply semantic meaning. Collections
may contain Claims, Findings, Relationships, Evidence (canonical identities
only), and Evidence Sources. They contain references only.

Sherlock owns investigator organization; ERIE owns evidence semantics.
"""

from __future__ import annotations

from typing import Any

from sherlock.exceptions import SherlockValidationError
from sherlock.identity import (
    canonical_collection_id as _canonical_collection_id,
)
from sherlock.investigation import (
    InvestigationContext,
    find_evidence_in_store,
    rebuild_context,
    require_context,
)
from sherlock.lifecycle import (
    add_collection as _add_collection,
)
from sherlock.lifecycle import (
    add_collection_member as _add_collection_member,
)
from sherlock.lifecycle import (
    append_timeline_event as _append_timeline_event,
)
from sherlock.lifecycle import (
    change_collection_status as _change_collection_status,
)
from sherlock.lifecycle import (
    remove_collection_member as _remove_collection_member,
)
from sherlock.lifecycle import (
    rename_collection as _rename_collection,
)
from sherlock.lifecycle import (
    update_collection_description as _update_collection_description,
)
from sherlock.models import (
    CollectionMember,
    CollectionMemberKind,
    CollectionStatus,
    SherlockCollection,
    TimelineEventType,
)

__all__ = [
    "create_collection",
    "rename_collection",
    "update_collection_description",
    "add_member",
    "remove_member",
    "close_collection",
    "get_collection",
    "list_collections",
    "inspect_collection",
]


def _coerce_kind(value: CollectionMemberKind | str) -> CollectionMemberKind:
    if isinstance(value, CollectionMemberKind):
        return value
    try:
        return CollectionMemberKind(str(value))
    except ValueError:
        raise SherlockValidationError(
            f"collection member kind {value!r} is unsupported."
        ) from None


def _member_exists(
    context: InvestigationContext, member: CollectionMember
) -> bool:
    if member.kind == CollectionMemberKind.CLAIM:
        return any(c.claim_id == member.reference for c in context.workspace.claims)
    if member.kind == CollectionMemberKind.FINDING:
        return any(f.finding_id == member.reference for f in context.workspace.findings)
    if member.kind == CollectionMemberKind.RELATIONSHIP:
        return any(
            r.relationship_id == member.reference
            for r in context.workspace.relationships
        )
    if member.kind == CollectionMemberKind.EVIDENCE:
        return (
            member.reference in context.workspace.evidence_ids
            and find_evidence_in_store(context.evidence_store, member.reference)
            is not None
        )
    if member.kind == CollectionMemberKind.SOURCE:
        return any(s.source_id == member.reference for s in context.workspace.sources)
    return False


def create_collection(
    context: InvestigationContext | None,
    name: str,
    description: str = "",
    notes: str = "",
    *,
    metadata: dict[str, Any] | None = None,
) -> InvestigationContext:
    """Create a new investigator collection in the context's workspace."""
    context = require_context(context, "create a collection on")
    if not name or not str(name).strip():
        raise SherlockValidationError("A collection requires a non-empty name.")

    collection_id = _canonical_collection_id(name, context.workspace.workspace_id)
    collection = SherlockCollection(
        collection_id=collection_id,
        name=str(name).strip(),
        description=str(description).strip(),
        members=(),
        status=CollectionStatus.ACTIVE,
        notes=str(notes).strip(),
        metadata=dict(metadata or {}),
    )
    application = _add_collection(
        context.application,
        workspace_id=context.workspace.workspace_id,
        collection=collection,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.COLLECTION_CREATED,
        investigation_id=context.investigation.canonical_id,
        collection_id=collection_id,
    )
    return rebuild_context(context, application)


def rename_collection(
    context: InvestigationContext | None,
    collection_id: str,
    new_name: str,
) -> InvestigationContext:
    """Rename a collection, keeping its immutable identity."""
    context = require_context(context, "rename a collection on")

    application = _rename_collection(
        context.application,
        workspace_id=context.workspace.workspace_id,
        collection_id=collection_id,
        new_name=new_name,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.COLLECTION_RENAMED,
        investigation_id=context.investigation.canonical_id,
        collection_id=collection_id,
    )
    return rebuild_context(context, application)


def update_collection_description(
    context: InvestigationContext | None,
    collection_id: str,
    description: str,
) -> InvestigationContext:
    """Update a collection's description."""
    context = require_context(context, "update a collection on")

    application = _update_collection_description(
        context.application,
        workspace_id=context.workspace.workspace_id,
        collection_id=collection_id,
        description=description,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.COLLECTION_DESCRIPTION_UPDATED,
        investigation_id=context.investigation.canonical_id,
        collection_id=collection_id,
    )
    return rebuild_context(context, application)


def add_member(
    context: InvestigationContext | None,
    collection_id: str,
    kind: CollectionMemberKind | str,
    reference: str,
) -> InvestigationContext:
    """Add a member to a collection.

    The referenced object must exist in the workspace (evidence must also be in
    the ERIE EvidenceStore). Idempotent for an already-present member.
    """
    context = require_context(context, "add a member on")

    member = CollectionMember(kind=_coerce_kind(kind), reference=str(reference).strip())
    if not _member_exists(context, member):
        raise SherlockValidationError(
            f"collection member {member.kind.value}:{member.reference} does not "
            "resolve in the workspace."
        )

    application = _add_collection_member(
        context.application,
        workspace_id=context.workspace.workspace_id,
        collection_id=collection_id,
        member=member,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.COLLECTION_MEMBER_ADDED,
        investigation_id=context.investigation.canonical_id,
        collection_id=collection_id,
    )
    return rebuild_context(context, application)


def remove_member(
    context: InvestigationContext | None,
    collection_id: str,
    kind: CollectionMemberKind | str,
    reference: str,
) -> InvestigationContext:
    """Remove a member from a collection. Idempotent."""
    context = require_context(context, "remove a member on")

    member = CollectionMember(kind=_coerce_kind(kind), reference=str(reference).strip())
    application = _remove_collection_member(
        context.application,
        workspace_id=context.workspace.workspace_id,
        collection_id=collection_id,
        member=member,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.COLLECTION_MEMBER_REMOVED,
        investigation_id=context.investigation.canonical_id,
        collection_id=collection_id,
    )
    return rebuild_context(context, application)


def close_collection(
    context: InvestigationContext | None,
    collection_id: str,
) -> InvestigationContext:
    """Close a collection (transition to the closed status)."""
    context = require_context(context, "close a collection on")

    application = _change_collection_status(
        context.application,
        workspace_id=context.workspace.workspace_id,
        collection_id=collection_id,
        status=CollectionStatus.CLOSED,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.COLLECTION_CLOSED,
        investigation_id=context.investigation.canonical_id,
        collection_id=collection_id,
    )
    return rebuild_context(context, application)


def get_collection(
    context: InvestigationContext | None, collection_id: str
) -> SherlockCollection:
    """Return the :class:`SherlockCollection` for a collection identity."""
    context = require_context(context, "get a collection on")
    for collection in context.workspace.collections:
        if collection.collection_id == collection_id:
            return collection
    raise SherlockValidationError(
        f"collection {collection_id!r} is not in the workspace."
    )


def list_collections(context: InvestigationContext | None) -> tuple[str, ...]:
    """Return the ordered collection identities in the context's workspace."""
    context = require_context(context, "list collections of")
    return tuple(
        collection.collection_id for collection in context.workspace.collections
    )


def inspect_collection(
    context: InvestigationContext | None, collection_id: str
) -> str:
    """Return a concise one-line status summary of a collection."""
    collection = get_collection(context, collection_id)
    return (
        f"collection {collection.collection_id!r} [{collection.status.value}] "
        f"\"{collection.name}\" with {len(collection.members)} member(s)."
    )
