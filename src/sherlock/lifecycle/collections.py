"""Collection lifecycle operations.

Part of the ``sherlock.lifecycle`` package; all public names are
re-exported from ``sherlock.lifecycle`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.exceptions import (
    SherlockValidationError,
)
from sherlock.models import (
    CollectionMember,
    CollectionStatus,
    SherlockApplication,
    SherlockCollection,
    SherlockWorkspace,
)

from ._core import _finalize, _find_workspace, _rebuild_application, _with_workspace


def _sorted_collections(
    collections: tuple[SherlockCollection, ...],
) -> tuple[SherlockCollection, ...]:
    """Return ``collections`` sorted deterministically by name."""
    return tuple(sorted(collections, key=lambda collection: collection.name))


def _find_collection(
    workspace: SherlockWorkspace, collection_id: str
) -> SherlockCollection:
    for collection in workspace.collections:
        if collection.collection_id == collection_id:
            return collection
    raise SherlockValidationError(
        f"collection {collection_id!r} is not in the workspace."
    )


def add_collection(
    application: SherlockApplication,
    *,
    workspace_id: str,
    collection: SherlockCollection,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with a collection added.

    Raises :class:`SherlockValidationError` when the collection's name is
    already used in the workspace.
    """
    if application is None:
        raise SherlockValidationError("Cannot add a collection to None.")

    workspace = _find_workspace(application, workspace_id)
    for existing in workspace.collections:
        if existing.name == collection.name:
            raise SherlockValidationError(
                f"a collection named {collection.name!r} already exists."
            )
        if existing.collection_id == collection.collection_id:
            raise SherlockValidationError(
                f"collection {collection.collection_id!r} is already in this "
                "workspace."
            )

    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                collections=_sorted_collections(workspace.collections + (collection,)),
            ),
        )
    )


def _replace_collection(
    workspace: SherlockWorkspace, collection: SherlockCollection
) -> SherlockWorkspace:
    collections = tuple(
        collection if candidate.collection_id == collection.collection_id else candidate
        for candidate in workspace.collections
    )
    return SherlockWorkspace(
        workspace_id=workspace.workspace_id,
        workspace_name=workspace.workspace_name,
        investigation_ids=workspace.investigation_ids,
        active_session_id=workspace.active_session_id,
        evidence_ids=workspace.evidence_ids,
        sources=workspace.sources,
        active_source_id=workspace.active_source_id,
        findings=workspace.findings,
        claims=workspace.claims,
        relationships=workspace.relationships,
        collections=_sorted_collections(collections),
        timeline_events=workspace.timeline_events,
        metadata=dict(workspace.metadata),
    )


def rename_collection(
    application: SherlockApplication,
    *,
    workspace_id: str,
    collection_id: str,
    new_name: str,
) -> SherlockApplication:
    """Return a new application with a collection renamed (id immutable)."""
    if application is None:
        raise SherlockValidationError("Cannot rename a collection on None.")
    if not new_name or not str(new_name).strip():
        raise SherlockValidationError("A collection requires a non-empty name.")

    workspace = _find_workspace(application, workspace_id)
    collection = _find_collection(workspace, collection_id)
    cleaned = str(new_name).strip()

    for existing in workspace.collections:
        if existing.name == cleaned and existing.collection_id != collection_id:
            raise SherlockValidationError(
                f"a collection named {cleaned!r} already exists."
            )

    updated = SherlockCollection(
        collection_id=collection.collection_id,
        name=cleaned,
        description=collection.description,
        members=collection.members,
        status=collection.status,
        notes=collection.notes,
        metadata=dict(collection.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                collections=_sorted_collections(
                    tuple(
                        updated if candidate.collection_id == collection_id else candidate
                        for candidate in workspace.collections
                    )
                ),
            ),
        )
    )


def update_collection_description(
    application: SherlockApplication,
    *,
    workspace_id: str,
    collection_id: str,
    description: str,
) -> SherlockApplication:
    """Return a new application with a collection's description updated."""
    if application is None:
        raise SherlockValidationError("Cannot update a collection on None.")

    workspace = _find_workspace(application, workspace_id)
    collection = _find_collection(workspace, collection_id)

    updated = SherlockCollection(
        collection_id=collection.collection_id,
        name=collection.name,
        description=str(description),
        members=collection.members,
        status=collection.status,
        notes=collection.notes,
        metadata=dict(collection.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                collections=_sorted_collections(
                    tuple(
                        updated if candidate.collection_id == collection_id else candidate
                        for candidate in workspace.collections
                    )
                ),
            ),
        )
    )


def add_collection_member(
    application: SherlockApplication,
    *,
    workspace_id: str,
    collection_id: str,
    member: CollectionMember,
) -> SherlockApplication:
    """Return a new application with a member added to a collection (dedup)."""
    if application is None:
        raise SherlockValidationError("Cannot add a member on None.")

    workspace = _find_workspace(application, workspace_id)
    collection = _find_collection(workspace, collection_id)

    if any(
        existing.kind == member.kind and existing.reference == member.reference
        for existing in collection.members
    ):
        return application

    updated = SherlockCollection(
        collection_id=collection.collection_id,
        name=collection.name,
        description=collection.description,
        members=collection.members + (member,),
        status=collection.status,
        notes=collection.notes,
        metadata=dict(collection.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                collections=_sorted_collections(
                    tuple(
                        updated if candidate.collection_id == collection_id else candidate
                        for candidate in workspace.collections
                    )
                ),
            ),
        )
    )


def remove_collection_member(
    application: SherlockApplication,
    *,
    workspace_id: str,
    collection_id: str,
    member: CollectionMember,
) -> SherlockApplication:
    """Return a new application with a member removed from a collection (idempotent)."""
    if application is None:
        raise SherlockValidationError("Cannot remove a member on None.")

    workspace = _find_workspace(application, workspace_id)
    collection = _find_collection(workspace, collection_id)

    if not any(
        existing.kind == member.kind and existing.reference == member.reference
        for existing in collection.members
    ):
        return application

    updated = SherlockCollection(
        collection_id=collection.collection_id,
        name=collection.name,
        description=collection.description,
        members=tuple(
            existing
            for existing in collection.members
            if not (
                existing.kind == member.kind
                and existing.reference == member.reference
            )
        ),
        status=collection.status,
        notes=collection.notes,
        metadata=dict(collection.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                collections=_sorted_collections(
                    tuple(
                        updated if candidate.collection_id == collection_id else candidate
                        for candidate in workspace.collections
                    )
                ),
            ),
        )
    )


def change_collection_status(
    application: SherlockApplication,
    *,
    workspace_id: str,
    collection_id: str,
    status: CollectionStatus,
) -> SherlockApplication:
    """Return a new application with a collection's status changed (explicit)."""
    if application is None:
        raise SherlockValidationError("Cannot change status on None.")
    if not isinstance(status, CollectionStatus):
        raise SherlockValidationError(
            f"status must be a CollectionStatus, got {status!r}."
        )

    workspace = _find_workspace(application, workspace_id)
    collection = _find_collection(workspace, collection_id)

    updated = SherlockCollection(
        collection_id=collection.collection_id,
        name=collection.name,
        description=collection.description,
        members=collection.members,
        status=status,
        notes=collection.notes,
        metadata=dict(collection.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                collections=_sorted_collections(
                    tuple(
                        updated if candidate.collection_id == collection_id else candidate
                        for candidate in workspace.collections
                    )
                ),
            ),
        )
    )
