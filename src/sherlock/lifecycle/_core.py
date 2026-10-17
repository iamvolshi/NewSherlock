"""Shared plumbing and application/workspace lifecycle operations.

Part of the ``sherlock.lifecycle`` package; all public names are
re-exported from ``sherlock.lifecycle`` so existing imports keep working.
"""

from __future__ import annotations

from typing import Any

from sherlock.exceptions import (
    DuplicateWorkspaceError,
    SherlockValidationError,
    UnknownWorkspaceError,
)
from sherlock.identity import (
    canonical_profile_id as _canonical_profile_id,
)
from sherlock.identity import (
    canonical_sherlock_id as _canonical_sherlock_id,
)
from sherlock.identity import (
    canonical_workspace_id as _canonical_workspace_id,
)
from sherlock.models import (
    SherlockApplication,
    SherlockClaim,
    SherlockCollection,
    SherlockConfiguration,
    SherlockFinding,
    SherlockProfile,
    SherlockRelationship,
    SherlockSource,
    SherlockSummary,
    SherlockWorkspace,
    TimelineEvent,
)
from sherlock.validation import (
    compute_summary,
    validate_sherlock_application,
)


def create_identity(
    application_name: str,
    *,
    schema_version: int = 1,
) -> str:
    """Compute the deterministic Sherlock application id.

    Raises :class:`SherlockValidationError` if the inputs are not stable.
    """
    return _canonical_sherlock_id(
        application_name,
        schema_version=schema_version,
    )


def _rebuild_application(
    application: SherlockApplication, **overrides: Any
) -> SherlockApplication:
    """Return a new SherlockApplication with selected fields overridden."""
    return SherlockApplication(
        application_id=overrides.get("application_id", application.application_id),
        application_name=overrides.get(
            "application_name", application.application_name
        ),
        platform_id=overrides.get("platform_id", application.platform_id),
        host_id=overrides.get("host_id", application.host_id),
        runtime_id=overrides.get("runtime_id", application.runtime_id),
        configuration=overrides.get("configuration", application.configuration),
        workspaces=overrides.get("workspaces", application.workspaces),
        profile=overrides.get("profile", application.profile),
        summary=overrides.get("summary", application.summary),
        metadata=overrides.get("metadata", dict(application.metadata)),
    )


def _finalize(application: SherlockApplication) -> SherlockApplication:
    """Rebuild an application with its derived summary and validate it."""
    rebuilt = _rebuild_application(
        application,
        summary=compute_summary(application),
    )

    result = validate_sherlock_application(rebuilt)
    if not result.valid:
        raise SherlockValidationError("; ".join(i.message for i in result.issues))
    return rebuilt


def _find_workspace(
    application: SherlockApplication, workspace_id: str
) -> SherlockWorkspace:
    for workspace in application.workspaces:
        if workspace.workspace_id == workspace_id:
            return workspace
    raise UnknownWorkspaceError(
        f"workspace {workspace_id!r} is not in this application."
    )


def _append_unique(values: tuple[str, ...], value: str) -> tuple[str, ...]:
    if value in values:
        return values
    return values + (value,)


def create_application(
    application_name: str,
    *,
    platform_id: str,
    host_id: str,
    runtime_id: str,
    configuration: SherlockConfiguration | None = None,
    metadata: dict[str, Any] | None = None,
    schema_version: int = 1,
) -> SherlockApplication:
    """Create a deterministic :class:`SherlockApplication`.

    Sherlock references a Platform, an Application Host, and an Application
    Runtime by id — it never owns them.

    Raises :class:`SherlockValidationError` for invalid references.
    """
    if not application_name or not str(application_name).strip():
        raise SherlockValidationError(
            "A Sherlock application requires an application name."
        )

    application_id = _canonical_sherlock_id(
        application_name,
        schema_version=schema_version,
    )

    application = SherlockApplication(
        application_id=application_id,
        application_name=str(application_name).strip(),
        platform_id=str(platform_id).strip(),
        host_id=str(host_id).strip(),
        runtime_id=str(runtime_id).strip(),
        configuration=(
            configuration if configuration is not None else SherlockConfiguration()
        ),
        workspaces=(),
        profile=SherlockProfile(profile_id=_canonical_profile_id(application_id)),
        summary=SherlockSummary(),
        metadata=dict(metadata or {}),
    )

    return _finalize(application)


def add_workspace(
    application: SherlockApplication,
    workspace_name: str,
    *,
    investigation_ids: tuple[str, ...] = (),
    active_session_id: str = "",
    metadata: dict[str, Any] | None = None,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with a workspace added.

    Raises :class:`DuplicateWorkspaceError` when the workspace name or its
    deterministic id already exists.
    """
    if application is None:
        raise SherlockValidationError("Cannot add a workspace to None.")
    if not workspace_name or not str(workspace_name).strip():
        raise SherlockValidationError("A workspace requires a workspace name.")

    workspace_id = _canonical_workspace_id(workspace_name, application.application_id)

    for workspace in application.workspaces:
        if workspace.workspace_id == workspace_id:
            raise DuplicateWorkspaceError(
                f"workspace {workspace_name!r} is already in this application."
            )

    workspace = SherlockWorkspace(
        workspace_id=workspace_id,
        workspace_name=str(workspace_name).strip(),
        investigation_ids=tuple(investigation_ids),
        active_session_id=str(active_session_id).strip(),
        metadata=dict(metadata or {}),
    )

    return _finalize(
        _rebuild_application(
            application,
            workspaces=application.workspaces + (workspace,),
        )
    )


def remove_workspace(
    application: SherlockApplication, workspace_id: str
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` without a workspace.

    Raises :class:`UnknownWorkspaceError` when the workspace is not present.
    """
    if application is None:
        raise SherlockValidationError("Cannot remove a workspace from None.")
    _find_workspace(application, workspace_id)

    workspaces = tuple(
        workspace
        for workspace in application.workspaces
        if workspace.workspace_id != workspace_id
    )

    configuration = application.configuration
    if configuration.default_workspace == workspace_id:
        configuration = SherlockConfiguration(
            default_workspace="",
            enabled_modules=configuration.enabled_modules,
            enabled_specialists=configuration.enabled_specialists,
            default_strategy=configuration.default_strategy,
            metadata=dict(configuration.metadata),
        )

    return _finalize(
        _rebuild_application(
            application,
            workspaces=workspaces,
            configuration=configuration,
        )
    )


def attach_investigation(
    application: SherlockApplication,
    *,
    workspace_id: str,
    investigation_id: str,
    session_id: str,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with an investigation bound.

    Associates the given ``investigation_id`` with the workspace (appending it
    to ``investigation_ids`` if not already present) and sets ``session_id`` as
    the workspace's active session.

    The workspace references ERIE investigation/session identities only; it
    never duplicates their semantics.

    Raises :class:`SherlockValidationError` for invalid reference ids and
    :class:`UnknownWorkspaceError` when the workspace is not present.
    """
    if application is None:
        raise SherlockValidationError("Cannot attach an investigation to None.")

    _find_workspace(application, workspace_id)

    if not investigation_id or not str(investigation_id).startswith("investigation_"):
        raise SherlockValidationError(
            "investigation_id must be an 'investigation_' id."
        )
    if not session_id or not str(session_id).startswith("session_"):
        raise SherlockValidationError("session_id must be a 'session_' id.")

    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                investigation_ids=_append_unique(
                    _find_workspace(application, workspace_id).investigation_ids,
                    investigation_id,
                ),
                active_session_id=session_id,
            ),
        )
    )


def clear_active_session(
    application: SherlockApplication,
    *,
    workspace_id: str,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with the active session cleared.

    Removes the workspace's ``active_session_id`` while preserving its
    ``investigation_ids`` (historical investigation references are never
    rewritten when an investigation context is closed).

    Raises :class:`UnknownWorkspaceError` when the workspace is not present.
    """
    if application is None:
        raise SherlockValidationError("Cannot clear a session on None.")

    _find_workspace(application, workspace_id)

    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                active_session_id="",
            ),
        )
    )


def add_evidence_reference(
    application: SherlockApplication,
    *,
    workspace_id: str,
    evidence_id: str,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with an evidence reference added.

    Appends the canonical ERIE evidence identity to the workspace's
    ``evidence_ids``, preserving deterministic sorted order and rejecting
    duplicates.

    Raises :class:`SherlockValidationError` for an invalid evidence identity and
    :class:`UnknownWorkspaceError` when the workspace is not present.
    """
    if application is None:
        raise SherlockValidationError("Cannot add evidence to None.")

    workspace = _find_workspace(application, workspace_id)

    from sherlock.validation import is_evidence_id

    if not is_evidence_id(evidence_id):
        raise SherlockValidationError(
            "evidence_id must be a canonical ERIE evidence identity "
            "(an 'artifact_' or 'canonical_' id)."
        )

    evidence_ids = workspace.evidence_ids
    if evidence_id in evidence_ids:
        return application

    evidence_ids = tuple(sorted(evidence_ids + (evidence_id,)))

    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                evidence_ids=evidence_ids,
            ),
        )
    )


def remove_evidence_reference(
    application: SherlockApplication,
    *,
    workspace_id: str,
    evidence_id: str,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with an evidence reference removed.

    Removes the canonical ERIE evidence identity from the workspace's
    ``evidence_ids``, preserving deterministic sorted order. Idempotent: removing
    an absent reference returns the application unchanged.

    Raises :class:`UnknownWorkspaceError` when the workspace is not present.
    """
    if application is None:
        raise SherlockValidationError("Cannot remove evidence from None.")

    _find_workspace(application, workspace_id)

    workspace = _find_workspace(application, workspace_id)
    if evidence_id not in workspace.evidence_ids:
        return application

    evidence_ids = tuple(
        candidate for candidate in workspace.evidence_ids if candidate != evidence_id
    )

    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                evidence_ids=evidence_ids,
            ),
        )
    )


def _with_workspace(
    workspaces: tuple[SherlockWorkspace, ...],
    workspace_id: str,
    *,
    investigation_ids: tuple[str, ...] | None = None,
    active_session_id: str | None = None,
    evidence_ids: tuple[str, ...] | None = None,
    sources: tuple[SherlockSource, ...] | None = None,
    active_source_id: str | None = None,
    findings: tuple[SherlockFinding, ...] | None = None,
    claims: tuple[SherlockClaim, ...] | None = None,
    relationships: tuple[SherlockRelationship, ...] | None = None,
    collections: tuple[SherlockCollection, ...] | None = None,
    timeline_events: tuple[TimelineEvent, ...] | None = None,
) -> tuple[SherlockWorkspace, ...]:
    """Return ``workspaces`` with the selected workspace rebuilt with overrides."""
    updated: list[SherlockWorkspace] = []
    for workspace in workspaces:
        if workspace.workspace_id != workspace_id:
            updated.append(workspace)
            continue
        updated.append(
            SherlockWorkspace(
                workspace_id=workspace.workspace_id,
                workspace_name=workspace.workspace_name,
                investigation_ids=(
                    investigation_ids
                    if investigation_ids is not None
                    else workspace.investigation_ids
                ),
                active_session_id=(
                    active_session_id
                    if active_session_id is not None
                    else workspace.active_session_id
                ),
                evidence_ids=(
                    evidence_ids
                    if evidence_ids is not None
                    else workspace.evidence_ids
                ),
                sources=sources if sources is not None else workspace.sources,
                active_source_id=(
                    active_source_id
                    if active_source_id is not None
                    else workspace.active_source_id
                ),
                timeline_events=(
                    timeline_events
                    if timeline_events is not None
                    else workspace.timeline_events
                ),
                findings=findings if findings is not None else workspace.findings,
                claims=claims if claims is not None else workspace.claims,
                relationships=(
                    relationships
                    if relationships is not None
                    else workspace.relationships
                ),
                collections=(
                    collections
                    if collections is not None
                    else workspace.collections
                ),
                metadata=dict(workspace.metadata),
            )
        )
    return tuple(updated)
