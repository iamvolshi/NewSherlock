"""Relationship lifecycle operations.

Part of the ``sherlock.lifecycle`` package; all public names are
re-exported from ``sherlock.lifecycle`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.exceptions import (
    SherlockValidationError,
)
from sherlock.models import (
    RelationshipStatus,
    SherlockApplication,
    SherlockRelationship,
    SherlockWorkspace,
)

from ._core import _finalize, _find_workspace, _rebuild_application, _with_workspace


def _sorted_relationships(
    relationships: tuple[SherlockRelationship, ...],
) -> tuple[SherlockRelationship, ...]:
    """Return ``relationships`` sorted deterministically by relationship id."""
    return tuple(sorted(relationships, key=lambda relationship: relationship.relationship_id))


def _find_relationship(
    workspace: SherlockWorkspace, relationship_id: str
) -> SherlockRelationship:
    for relationship in workspace.relationships:
        if relationship.relationship_id == relationship_id:
            return relationship
    raise SherlockValidationError(
        f"relationship {relationship_id!r} is not in the workspace."
    )


def add_relationship(
    application: SherlockApplication,
    *,
    workspace_id: str,
    relationship: SherlockRelationship,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with a relationship added.

    Raises :class:`SherlockValidationError` when a relationship with the same
    deterministic identity (type + endpoints) already exists.
    """
    if application is None:
        raise SherlockValidationError("Cannot add a relationship to None.")

    workspace = _find_workspace(application, workspace_id)
    for existing in workspace.relationships:
        if existing.relationship_id == relationship.relationship_id:
            raise SherlockValidationError(
                f"relationship {relationship.relationship_id!r} already exists "
                "in this workspace."
            )

    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                relationships=_sorted_relationships(
                    workspace.relationships + (relationship,)
                ),
            ),
        )
    )


def update_relationship_notes(
    application: SherlockApplication,
    *,
    workspace_id: str,
    relationship_id: str,
    new_notes: str,
) -> SherlockApplication:
    """Return a new application with a relationship's notes updated."""
    if application is None:
        raise SherlockValidationError("Cannot update a relationship on None.")

    workspace = _find_workspace(application, workspace_id)
    relationship = _find_relationship(workspace, relationship_id)

    updated = SherlockRelationship(
        relationship_id=relationship.relationship_id,
        relationship_type=relationship.relationship_type,
        source=relationship.source,
        target=relationship.target,
        status=relationship.status,
        notes=str(new_notes),
        metadata=dict(relationship.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                relationships=_sorted_relationships(
                    tuple(
                        updated
                        if candidate.relationship_id == relationship_id
                        else candidate
                        for candidate in workspace.relationships
                    )
                ),
            ),
        )
    )


def change_relationship_status(
    application: SherlockApplication,
    *,
    workspace_id: str,
    relationship_id: str,
    status: RelationshipStatus,
) -> SherlockApplication:
    """Return a new application with a relationship's status changed (explicit)."""
    if application is None:
        raise SherlockValidationError("Cannot change status on None.")
    if not isinstance(status, RelationshipStatus):
        raise SherlockValidationError(
            f"status must be a RelationshipStatus, got {status!r}."
        )

    workspace = _find_workspace(application, workspace_id)
    relationship = _find_relationship(workspace, relationship_id)

    updated = SherlockRelationship(
        relationship_id=relationship.relationship_id,
        relationship_type=relationship.relationship_type,
        source=relationship.source,
        target=relationship.target,
        status=status,
        notes=relationship.notes,
        metadata=dict(relationship.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                relationships=_sorted_relationships(
                    tuple(
                        updated
                        if candidate.relationship_id == relationship_id
                        else candidate
                        for candidate in workspace.relationships
                    )
                ),
            ),
        )
    )
