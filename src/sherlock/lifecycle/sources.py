"""Source lifecycle operations.

Part of the ``sherlock.lifecycle`` package; all public names are
re-exported from ``sherlock.lifecycle`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.exceptions import (
    SherlockValidationError,
)
from sherlock.models import (
    SherlockApplication,
    SherlockSource,
    SherlockWorkspace,
)

from ._core import _finalize, _find_workspace, _rebuild_application, _with_workspace


def _sorted_sources(sources: tuple[SherlockSource, ...]) -> tuple[SherlockSource, ...]:
    """Return ``sources`` sorted deterministically by source name."""
    return tuple(sorted(sources, key=lambda source: source.source_name))


def _find_source(workspace: SherlockWorkspace, source_id: str) -> SherlockSource:
    for source in workspace.sources:
        if source.source_id == source_id:
            return source
    raise SherlockValidationError(f"source {source_id!r} is not in the workspace.")


def _replace_source(
    workspace: SherlockWorkspace, source: SherlockSource
) -> SherlockWorkspace:
    sources = tuple(
        source if candidate.source_id == source.source_id else candidate
        for candidate in workspace.sources
    )
    return SherlockWorkspace(
        workspace_id=workspace.workspace_id,
        workspace_name=workspace.workspace_name,
        investigation_ids=workspace.investigation_ids,
        active_session_id=workspace.active_session_id,
        evidence_ids=workspace.evidence_ids,
        sources=_sorted_sources(sources),
        active_source_id=workspace.active_source_id,
        metadata=dict(workspace.metadata),
    )


def add_source(
    application: SherlockApplication,
    *,
    workspace_id: str,
    source: SherlockSource,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with a source added.

    Adds ``source`` to the workspace and makes it the active source.

    Raises :class:`SherlockValidationError` when the source name is already used
    in the workspace.
    """
    if application is None:
        raise SherlockValidationError("Cannot add a source to None.")

    workspace = _find_workspace(application, workspace_id)
    for existing in workspace.sources:
        if existing.source_name == source.source_name:
            raise SherlockValidationError(
                f"a source named {source.source_name!r} already exists."
            )
        if existing.source_id == source.source_id:
            raise SherlockValidationError(
                f"source {source.source_id!r} is already in this workspace."
            )

    new_sources = _sorted_sources(workspace.sources + (source,))
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                sources=new_sources,
                active_source_id=source.source_id,
            ),
        )
    )


def rename_source(
    application: SherlockApplication,
    *,
    workspace_id: str,
    source_id: str,
    new_name: str,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with a source renamed.

    Renaming changes the source's ``source_name`` but never its immutable
    ``source_id``.

    Raises :class:`SherlockValidationError` for a blank or duplicate name.
    """
    if application is None:
        raise SherlockValidationError("Cannot rename a source on None.")
    if not new_name or not str(new_name).strip():
        raise SherlockValidationError("A source requires a non-empty name.")

    workspace = _find_workspace(application, workspace_id)
    source = _find_source(workspace, source_id)
    cleaned = str(new_name).strip()

    for existing in workspace.sources:
        if existing.source_name == cleaned and existing.source_id != source_id:
            raise SherlockValidationError(
                f"a source named {cleaned!r} already exists."
            )

    renamed = SherlockSource(
        source_id=source.source_id,
        source_name=cleaned,
        source_type=source.source_type,
        evidence_ids=source.evidence_ids,
        metadata=dict(source.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                sources=_sorted_sources(
                    tuple(
                        renamed
                        if candidate.source_id == source_id
                        else candidate
                        for candidate in workspace.sources
                    )
                ),
            ),
        )
    )


def attach_source_evidence(
    application: SherlockApplication,
    *,
    workspace_id: str,
    source_id: str,
    evidence_id: str,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with evidence attached to a source.

    Appends the canonical evidence identity to the source's ``evidence_ids``,
    preserving deterministic sorted order and rejecting duplicates. Idempotent
    for an already-attached reference.

    Raises :class:`SherlockValidationError` for an invalid evidence identity.
    """
    if application is None:
        raise SherlockValidationError("Cannot attach evidence to a None application.")

    workspace = _find_workspace(application, workspace_id)
    source = _find_source(workspace, source_id)

    from sherlock.validation import is_evidence_id

    if not is_evidence_id(evidence_id):
        raise SherlockValidationError(
            "evidence_id must be a canonical ERIE evidence identity "
            "(an 'artifact_' or 'canonical_' id)."
        )
    if evidence_id in source.evidence_ids:
        return application

    attached = SherlockSource(
        source_id=source.source_id,
        source_name=source.source_name,
        source_type=source.source_type,
        evidence_ids=tuple(sorted(source.evidence_ids + (evidence_id,))),
        metadata=dict(source.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                sources=_sorted_sources(
                    tuple(
                        attached
                        if candidate.source_id == source_id
                        else candidate
                        for candidate in workspace.sources
                    )
                ),
            ),
        )
    )


def detach_source_evidence(
    application: SherlockApplication,
    *,
    workspace_id: str,
    source_id: str,
    evidence_id: str,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with evidence detached from a source.

    Removes the canonical evidence identity from the source's ``evidence_ids``.
    Idempotent for an absent reference.
    """
    if application is None:
        raise SherlockValidationError("Cannot detach evidence on None.")

    workspace = _find_workspace(application, workspace_id)
    source = _find_source(workspace, source_id)
    if evidence_id not in source.evidence_ids:
        return application

    detached = SherlockSource(
        source_id=source.source_id,
        source_name=source.source_name,
        source_type=source.source_type,
        evidence_ids=tuple(
            candidate for candidate in source.evidence_ids if candidate != evidence_id
        ),
        metadata=dict(source.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                sources=_sorted_sources(
                    tuple(
                        detached
                        if candidate.source_id == source_id
                        else candidate
                        for candidate in workspace.sources
                    )
                ),
            ),
        )
    )
