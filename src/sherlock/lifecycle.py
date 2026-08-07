"""Sherlock-domain lifecycle operations.

Pure functions: they never mutate. Each operation returns a new immutable
object and validates its result. No I/O, no storage, no LLMs, no dependency
injection, no service locators, no provider invocation.

Sherlock consumes the Platform, the Runtime, and the Engine. Lifecycle
operations never execute investigations, never invoke the Runtime, and never
invoke Platform services.
"""

from __future__ import annotations

from typing import Any

from sherlock.exceptions import (
    DuplicateWorkspaceError,
    SherlockValidationError,
    UnknownWorkspaceError,
)
from sherlock.identity import (
    canonical_event_id as _canonical_event_id,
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
    ClaimStatus,
    CollectionMember,
    CollectionStatus,
    FindingStatus,
    RelationshipStatus,
    SherlockApplication,
    SherlockClaim,
    SherlockCollection,
    SherlockConfiguration,
    SherlockFinding,
    SherlockIdentity,
    SherlockProfile,
    SherlockRelationship,
    SherlockSource,
    SherlockSummary,
    SherlockWorkspace,
    TimelineEvent,
    TimelineEventType,
)
from sherlock.validation import (
    compute_summary,
    validate_sherlock_application,
    validate_sherlock_profile,
)

__all__ = [
    "create_application",
    "create_identity",
    "add_workspace",
    "remove_workspace",
    "attach_investigation",
    "clear_active_session",
    "add_evidence_reference",
    "remove_evidence_reference",
    "add_source",
    "rename_source",
    "attach_source_evidence",
    "detach_source_evidence",
    "append_timeline_event",
    "add_finding",
    "update_finding_statement",
    "attach_finding_evidence",
    "detach_finding_evidence",
    "attach_finding_source",
    "detach_finding_source",
    "change_finding_status",
    "attach_claim_to_finding",
    "detach_claim_from_finding",
    "add_claim",
    "update_claim_statement",
    "attach_claim_evidence",
    "detach_claim_evidence",
    "attach_claim_source",
    "detach_claim_source",
    "change_claim_status",
    "add_relationship",
    "update_relationship_notes",
    "change_relationship_status",
    "add_collection",
    "rename_collection",
    "update_collection_description",
    "add_collection_member",
    "remove_collection_member",
    "change_collection_status",
    "change_configuration",
    "update_profile",
    "derive_summary",
    "validate",
]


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


def _sorted_findings(
    findings: tuple[SherlockFinding, ...],
) -> tuple[SherlockFinding, ...]:
    """Return ``findings`` sorted deterministically by statement."""
    return tuple(sorted(findings, key=lambda finding: finding.statement))


def _find_finding(workspace: SherlockWorkspace, finding_id: str) -> SherlockFinding:
    for finding in workspace.findings:
        if finding.finding_id == finding_id:
            return finding
    raise SherlockValidationError(f"finding {finding_id!r} is not in the workspace.")


def _replace_finding(
    workspace: SherlockWorkspace, finding: SherlockFinding
) -> SherlockWorkspace:
    findings = tuple(
        finding if candidate.finding_id == finding.finding_id else candidate
        for candidate in workspace.findings
    )
    return SherlockWorkspace(
        workspace_id=workspace.workspace_id,
        workspace_name=workspace.workspace_name,
        investigation_ids=workspace.investigation_ids,
        active_session_id=workspace.active_session_id,
        evidence_ids=workspace.evidence_ids,
        sources=workspace.sources,
        active_source_id=workspace.active_source_id,
        findings=_sorted_findings(findings),
        timeline_events=workspace.timeline_events,
        metadata=dict(workspace.metadata),
    )


def add_finding(
    application: SherlockApplication,
    *,
    workspace_id: str,
    finding: SherlockFinding,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with a finding added.

    Raises :class:`SherlockValidationError` when the finding's statement is
    already used in the workspace.
    """
    if application is None:
        raise SherlockValidationError("Cannot add a finding to None.")

    workspace = _find_workspace(application, workspace_id)
    for existing in workspace.findings:
        if existing.statement == finding.statement:
            raise SherlockValidationError(
                f"a finding with statement {finding.statement!r} already exists."
            )
        if existing.finding_id == finding.finding_id:
            raise SherlockValidationError(
                f"finding {finding.finding_id!r} is already in this workspace."
            )

    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                findings=_sorted_findings(workspace.findings + (finding,)),
            ),
        )
    )


def update_finding_statement(
    application: SherlockApplication,
    *,
    workspace_id: str,
    finding_id: str,
    new_statement: str,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with a finding's statement updated.

    Renaming updates the statement but never the immutable ``finding_id``.

    Raises :class:`SherlockValidationError` for a blank or duplicate statement.
    """
    if application is None:
        raise SherlockValidationError("Cannot update a finding on None.")
    if not new_statement or not str(new_statement).strip():
        raise SherlockValidationError("A finding requires a non-empty statement.")

    workspace = _find_workspace(application, workspace_id)
    finding = _find_finding(workspace, finding_id)
    cleaned = str(new_statement).strip()

    for existing in workspace.findings:
        if existing.statement == cleaned and existing.finding_id != finding_id:
            raise SherlockValidationError(
                f"a finding with statement {cleaned!r} already exists."
            )

    updated = SherlockFinding(
        finding_id=finding.finding_id,
        statement=cleaned,
        status=finding.status,
        evidence_ids=finding.evidence_ids,
        source_ids=finding.source_ids,
        claim_ids=finding.claim_ids,
        notes=finding.notes,
        metadata=dict(finding.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                findings=_sorted_findings(
                    tuple(
                        updated if candidate.finding_id == finding_id else candidate
                        for candidate in workspace.findings
                    )
                ),
            ),
        )
    )


def attach_finding_evidence(
    application: SherlockApplication,
    *,
    workspace_id: str,
    finding_id: str,
    evidence_id: str,
) -> SherlockApplication:
    """Return a new application with evidence attached to a finding (dedup, sorted)."""
    if application is None:
        raise SherlockValidationError("Cannot attach evidence on None.")

    workspace = _find_workspace(application, workspace_id)
    finding = _find_finding(workspace, finding_id)

    from sherlock.validation import is_evidence_id

    if not is_evidence_id(evidence_id):
        raise SherlockValidationError(
            "evidence_id must be a canonical ERIE evidence identity "
            "(an 'artifact_' or 'canonical_' id)."
        )
    if evidence_id in finding.evidence_ids:
        return application

    updated = SherlockFinding(
        finding_id=finding.finding_id,
        statement=finding.statement,
        status=finding.status,
        evidence_ids=tuple(sorted(finding.evidence_ids + (evidence_id,))),
        source_ids=finding.source_ids,
        claim_ids=finding.claim_ids,
        notes=finding.notes,
        metadata=dict(finding.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                findings=_sorted_findings(
                    tuple(
                        updated if candidate.finding_id == finding_id else candidate
                        for candidate in workspace.findings
                    )
                ),
            ),
        )
    )


def detach_finding_evidence(
    application: SherlockApplication,
    *,
    workspace_id: str,
    finding_id: str,
    evidence_id: str,
) -> SherlockApplication:
    """Return a new application with evidence detached from a finding (idempotent)."""
    if application is None:
        raise SherlockValidationError("Cannot detach evidence on None.")

    workspace = _find_workspace(application, workspace_id)
    finding = _find_finding(workspace, finding_id)
    if evidence_id not in finding.evidence_ids:
        return application

    updated = SherlockFinding(
        finding_id=finding.finding_id,
        statement=finding.statement,
        status=finding.status,
        evidence_ids=tuple(
            candidate for candidate in finding.evidence_ids if candidate != evidence_id
        ),
        source_ids=finding.source_ids,
        claim_ids=finding.claim_ids,
        notes=finding.notes,
        metadata=dict(finding.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                findings=_sorted_findings(
                    tuple(
                        updated if candidate.finding_id == finding_id else candidate
                        for candidate in workspace.findings
                    )
                ),
            ),
        )
    )


def attach_finding_source(
    application: SherlockApplication,
    *,
    workspace_id: str,
    finding_id: str,
    source_id: str,
) -> SherlockApplication:
    """Return a new application with a source referenced by a finding (dedup, sorted)."""
    if application is None:
        raise SherlockValidationError("Cannot attach a source on None.")

    workspace = _find_workspace(application, workspace_id)
    finding = _find_finding(workspace, finding_id)

    if not any(source.source_id == source_id for source in workspace.sources):
        raise SherlockValidationError(f"source {source_id!r} is not in the workspace.")
    if source_id in finding.source_ids:
        return application

    updated = SherlockFinding(
        finding_id=finding.finding_id,
        statement=finding.statement,
        status=finding.status,
        evidence_ids=finding.evidence_ids,
        source_ids=tuple(sorted(finding.source_ids + (source_id,))),
        claim_ids=finding.claim_ids,
        notes=finding.notes,
        metadata=dict(finding.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                findings=_sorted_findings(
                    tuple(
                        updated if candidate.finding_id == finding_id else candidate
                        for candidate in workspace.findings
                    )
                ),
            ),
        )
    )


def detach_finding_source(
    application: SherlockApplication,
    *,
    workspace_id: str,
    finding_id: str,
    source_id: str,
) -> SherlockApplication:
    """Return a new application with a source no longer referenced (idempotent)."""
    if application is None:
        raise SherlockValidationError("Cannot detach a source on None.")

    workspace = _find_workspace(application, workspace_id)
    finding = _find_finding(workspace, finding_id)
    if source_id not in finding.source_ids:
        return application

    updated = SherlockFinding(
        finding_id=finding.finding_id,
        statement=finding.statement,
        status=finding.status,
        evidence_ids=finding.evidence_ids,
        source_ids=tuple(
            candidate for candidate in finding.source_ids if candidate != source_id
        ),
        claim_ids=finding.claim_ids,
        notes=finding.notes,
        metadata=dict(finding.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                findings=_sorted_findings(
                    tuple(
                        updated if candidate.finding_id == finding_id else candidate
                        for candidate in workspace.findings
                    )
                ),
            ),
        )
    )


def change_finding_status(
    application: SherlockApplication,
    *,
    workspace_id: str,
    finding_id: str,
    status: FindingStatus,
) -> SherlockApplication:
    """Return a new application with a finding's status changed (explicit)."""
    if application is None:
        raise SherlockValidationError("Cannot change status on None.")
    if not isinstance(status, FindingStatus):
        raise SherlockValidationError(
            f"status must be a FindingStatus, got {status!r}."
        )

    workspace = _find_workspace(application, workspace_id)
    finding = _find_finding(workspace, finding_id)

    updated = SherlockFinding(
        finding_id=finding.finding_id,
        statement=finding.statement,
        status=status,
        evidence_ids=finding.evidence_ids,
        source_ids=finding.source_ids,
        claim_ids=finding.claim_ids,
        notes=finding.notes,
        metadata=dict(finding.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                findings=_sorted_findings(
                    tuple(
                        updated if candidate.finding_id == finding_id else candidate
                        for candidate in workspace.findings
                    )
                ),
            ),
        )
    )


def _sorted_claims(
    claims: tuple[SherlockClaim, ...],
) -> tuple[SherlockClaim, ...]:
    """Return ``claims`` sorted deterministically by statement."""
    return tuple(sorted(claims, key=lambda claim: claim.statement))


def _find_claim(workspace: SherlockWorkspace, claim_id: str) -> SherlockClaim:
    for claim in workspace.claims:
        if claim.claim_id == claim_id:
            return claim
    raise SherlockValidationError(f"claim {claim_id!r} is not in the workspace.")


def add_claim(
    application: SherlockApplication,
    *,
    workspace_id: str,
    claim: SherlockClaim,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with a claim added.

    Raises :class:`SherlockValidationError` when the claim's statement is
    already used in the workspace.
    """
    if application is None:
        raise SherlockValidationError("Cannot add a claim to None.")

    workspace = _find_workspace(application, workspace_id)
    for existing in workspace.claims:
        if existing.statement == claim.statement:
            raise SherlockValidationError(
                f"a claim with statement {claim.statement!r} already exists."
            )
        if existing.claim_id == claim.claim_id:
            raise SherlockValidationError(
                f"claim {claim.claim_id!r} is already in this workspace."
            )

    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                claims=_sorted_claims(workspace.claims + (claim,)),
            ),
        )
    )


def update_claim_statement(
    application: SherlockApplication,
    *,
    workspace_id: str,
    claim_id: str,
    new_statement: str,
) -> SherlockApplication:
    """Return a new application with a claim's statement updated (id immutable)."""
    if application is None:
        raise SherlockValidationError("Cannot update a claim on None.")
    if not new_statement or not str(new_statement).strip():
        raise SherlockValidationError("A claim requires a non-empty statement.")

    workspace = _find_workspace(application, workspace_id)
    claim = _find_claim(workspace, claim_id)
    cleaned = str(new_statement).strip()

    for existing in workspace.claims:
        if existing.statement == cleaned and existing.claim_id != claim_id:
            raise SherlockValidationError(
                f"a claim with statement {cleaned!r} already exists."
            )

    updated = SherlockClaim(
        claim_id=claim.claim_id,
        statement=cleaned,
        status=claim.status,
        evidence_ids=claim.evidence_ids,
        source_ids=claim.source_ids,
        notes=claim.notes,
        metadata=dict(claim.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                claims=_sorted_claims(
                    tuple(
                        updated if candidate.claim_id == claim_id else candidate
                        for candidate in workspace.claims
                    )
                ),
            ),
        )
    )


def attach_claim_evidence(
    application: SherlockApplication,
    *,
    workspace_id: str,
    claim_id: str,
    evidence_id: str,
) -> SherlockApplication:
    """Return a new application with evidence attached to a claim (dedup, sorted)."""
    if application is None:
        raise SherlockValidationError("Cannot attach evidence on None.")

    workspace = _find_workspace(application, workspace_id)
    claim = _find_claim(workspace, claim_id)

    from sherlock.validation import is_evidence_id

    if not is_evidence_id(evidence_id):
        raise SherlockValidationError(
            "evidence_id must be a canonical ERIE evidence identity "
            "(an 'artifact_' or 'canonical_' id)."
        )
    if evidence_id in claim.evidence_ids:
        return application

    updated = SherlockClaim(
        claim_id=claim.claim_id,
        statement=claim.statement,
        status=claim.status,
        evidence_ids=tuple(sorted(claim.evidence_ids + (evidence_id,))),
        source_ids=claim.source_ids,
        notes=claim.notes,
        metadata=dict(claim.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                claims=_sorted_claims(
                    tuple(
                        updated if candidate.claim_id == claim_id else candidate
                        for candidate in workspace.claims
                    )
                ),
            ),
        )
    )


def detach_claim_evidence(
    application: SherlockApplication,
    *,
    workspace_id: str,
    claim_id: str,
    evidence_id: str,
) -> SherlockApplication:
    """Return a new application with evidence detached from a claim (idempotent)."""
    if application is None:
        raise SherlockValidationError("Cannot detach evidence on None.")

    workspace = _find_workspace(application, workspace_id)
    claim = _find_claim(workspace, claim_id)
    if evidence_id not in claim.evidence_ids:
        return application

    updated = SherlockClaim(
        claim_id=claim.claim_id,
        statement=claim.statement,
        status=claim.status,
        evidence_ids=tuple(
            candidate for candidate in claim.evidence_ids if candidate != evidence_id
        ),
        source_ids=claim.source_ids,
        notes=claim.notes,
        metadata=dict(claim.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                claims=_sorted_claims(
                    tuple(
                        updated if candidate.claim_id == claim_id else candidate
                        for candidate in workspace.claims
                    )
                ),
            ),
        )
    )


def attach_claim_source(
    application: SherlockApplication,
    *,
    workspace_id: str,
    claim_id: str,
    source_id: str,
) -> SherlockApplication:
    """Return a new application with a source referenced by a claim (dedup, sorted)."""
    if application is None:
        raise SherlockValidationError("Cannot attach a source on None.")

    workspace = _find_workspace(application, workspace_id)
    claim = _find_claim(workspace, claim_id)

    if not any(source.source_id == source_id for source in workspace.sources):
        raise SherlockValidationError(f"source {source_id!r} is not in the workspace.")
    if source_id in claim.source_ids:
        return application

    updated = SherlockClaim(
        claim_id=claim.claim_id,
        statement=claim.statement,
        status=claim.status,
        evidence_ids=claim.evidence_ids,
        source_ids=tuple(sorted(claim.source_ids + (source_id,))),
        notes=claim.notes,
        metadata=dict(claim.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                claims=_sorted_claims(
                    tuple(
                        updated if candidate.claim_id == claim_id else candidate
                        for candidate in workspace.claims
                    )
                ),
            ),
        )
    )


def detach_claim_source(
    application: SherlockApplication,
    *,
    workspace_id: str,
    claim_id: str,
    source_id: str,
) -> SherlockApplication:
    """Return a new application with a source no longer referenced (idempotent)."""
    if application is None:
        raise SherlockValidationError("Cannot detach a source on None.")

    workspace = _find_workspace(application, workspace_id)
    claim = _find_claim(workspace, claim_id)
    if source_id not in claim.source_ids:
        return application

    updated = SherlockClaim(
        claim_id=claim.claim_id,
        statement=claim.statement,
        status=claim.status,
        evidence_ids=claim.evidence_ids,
        source_ids=tuple(
            candidate for candidate in claim.source_ids if candidate != source_id
        ),
        notes=claim.notes,
        metadata=dict(claim.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                claims=_sorted_claims(
                    tuple(
                        updated if candidate.claim_id == claim_id else candidate
                        for candidate in workspace.claims
                    )
                ),
            ),
        )
    )


def change_claim_status(
    application: SherlockApplication,
    *,
    workspace_id: str,
    claim_id: str,
    status: ClaimStatus,
) -> SherlockApplication:
    """Return a new application with a claim's status changed (explicit)."""
    if application is None:
        raise SherlockValidationError("Cannot change status on None.")
    if not isinstance(status, ClaimStatus):
        raise SherlockValidationError(f"status must be a ClaimStatus, got {status!r}.")

    workspace = _find_workspace(application, workspace_id)
    claim = _find_claim(workspace, claim_id)

    updated = SherlockClaim(
        claim_id=claim.claim_id,
        statement=claim.statement,
        status=status,
        evidence_ids=claim.evidence_ids,
        source_ids=claim.source_ids,
        notes=claim.notes,
        metadata=dict(claim.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                claims=_sorted_claims(
                    tuple(
                        updated if candidate.claim_id == claim_id else candidate
                        for candidate in workspace.claims
                    )
                ),
            ),
        )
    )


def attach_claim_to_finding(
    application: SherlockApplication,
    *,
    workspace_id: str,
    finding_id: str,
    claim_id: str,
) -> SherlockApplication:
    """Return a new application with a claim referenced by a finding (dedup, sorted)."""
    if application is None:
        raise SherlockValidationError("Cannot attach a claim on None.")

    workspace = _find_workspace(application, workspace_id)
    finding = _find_finding(workspace, finding_id)
    _find_claim(workspace, claim_id)

    if claim_id in finding.claim_ids:
        return application

    updated = SherlockFinding(
        finding_id=finding.finding_id,
        statement=finding.statement,
        status=finding.status,
        evidence_ids=finding.evidence_ids,
        source_ids=finding.source_ids,
        claim_ids=tuple(sorted(finding.claim_ids + (claim_id,))),
        notes=finding.notes,
        metadata=dict(finding.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                findings=_sorted_findings(
                    tuple(
                        updated if candidate.finding_id == finding_id else candidate
                        for candidate in workspace.findings
                    )
                ),
            ),
        )
    )


def detach_claim_from_finding(
    application: SherlockApplication,
    *,
    workspace_id: str,
    finding_id: str,
    claim_id: str,
) -> SherlockApplication:
    """Return a new application with a claim no longer referenced (idempotent)."""
    if application is None:
        raise SherlockValidationError("Cannot detach a claim on None.")

    workspace = _find_workspace(application, workspace_id)
    finding = _find_finding(workspace, finding_id)
    if claim_id not in finding.claim_ids:
        return application

    updated = SherlockFinding(
        finding_id=finding.finding_id,
        statement=finding.statement,
        status=finding.status,
        evidence_ids=finding.evidence_ids,
        source_ids=finding.source_ids,
        claim_ids=tuple(
            candidate for candidate in finding.claim_ids if candidate != claim_id
        ),
        notes=finding.notes,
        metadata=dict(finding.metadata),
    )
    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                findings=_sorted_findings(
                    tuple(
                        updated if candidate.finding_id == finding_id else candidate
                        for candidate in workspace.findings
                    )
                ),
            ),
        )
    )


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


def append_timeline_event(
    application: SherlockApplication,
    *,
    workspace_id: str,
    event_type: TimelineEventType,
    investigation_id: str,
    source_id: str = "",
    evidence_id: str = "",
    finding_id: str = "",
    claim_id: str = "",
    relationship_id: str = "",
    collection_id: str = "",
    metadata: dict[str, Any] | None = None,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with a timeline event appended.

    Assigns the next monotonic sequence number and a deterministic event
    identity. The timeline is an immutable application record; it never alters
    ERIE evidence.

    Raises :class:`SherlockValidationError` for an invalid event type.
    """
    if application is None:
        raise SherlockValidationError("Cannot append a timeline event to None.")
    if not isinstance(event_type, TimelineEventType):
        raise SherlockValidationError(
            f"event_type must be a TimelineEventType, got {event_type!r}."
        )
    if not investigation_id or not str(investigation_id).strip():
        raise SherlockValidationError("A timeline event requires an investigation id.")

    workspace = _find_workspace(application, workspace_id)
    sequence = len(workspace.timeline_events) + 1
    event = TimelineEvent(
        event_id=_canonical_event_id(
            sequence, event_type.value, investigation_id
        ),
        sequence=sequence,
        event_type=event_type,
        investigation_id=str(investigation_id).strip(),
        source_id=str(source_id).strip(),
        evidence_id=str(evidence_id).strip(),
        finding_id=str(finding_id).strip(),
        claim_id=str(claim_id).strip(),
        relationship_id=str(relationship_id).strip(),
        collection_id=str(collection_id).strip(),
        metadata=dict(metadata or {}),
    )

    return _finalize(
        _rebuild_application(
            application,
            workspaces=_with_workspace(
                application.workspaces,
                workspace_id,
                timeline_events=workspace.timeline_events + (event,),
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


def change_configuration(
    application: SherlockApplication,
    *,
    default_workspace: str | None = None,
    enabled_modules: tuple[str, ...] | None = None,
    enabled_specialists: tuple[str, ...] | None = None,
    default_strategy: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with updated configuration.

    Configuration is descriptive only — it never configures services.
    """
    if application is None:
        raise SherlockValidationError("Cannot configure None.")

    current = application.configuration
    resolved_default_workspace = (
        str(default_workspace).strip()
        if default_workspace is not None
        else current.default_workspace
    )
    if resolved_default_workspace and not any(
        workspace.workspace_id == resolved_default_workspace
        for workspace in application.workspaces
    ):
        raise SherlockValidationError(
            f"default_workspace {resolved_default_workspace!r} is not in "
            "this application."
        )

    configuration = SherlockConfiguration(
        default_workspace=resolved_default_workspace,
        enabled_modules=(
            tuple(enabled_modules)
            if enabled_modules is not None
            else current.enabled_modules
        ),
        enabled_specialists=(
            tuple(enabled_specialists)
            if enabled_specialists is not None
            else current.enabled_specialists
        ),
        default_strategy=(
            str(default_strategy).strip()
            if default_strategy is not None
            else current.default_strategy
        ),
        metadata=dict(metadata if metadata is not None else current.metadata),
    )

    return _finalize(_rebuild_application(application, configuration=configuration))


def update_profile(
    application: SherlockApplication,
    *,
    supported_capabilities: tuple[str, ...] | None = None,
    supported_objectives: tuple[str, ...] | None = None,
    supported_workflows: tuple[str, ...] | None = None,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with an updated profile.

    The profile references Capability, Objective, and Workflow ids only.
    """
    if application is None:
        raise SherlockValidationError("Cannot update a profile on None.")

    current = application.profile
    if current is None:
        raise SherlockValidationError("This application has no profile to update.")

    profile = SherlockProfile(
        profile_id=current.profile_id,
        supported_capabilities=(
            tuple(supported_capabilities)
            if supported_capabilities is not None
            else current.supported_capabilities
        ),
        supported_objectives=(
            tuple(supported_objectives)
            if supported_objectives is not None
            else current.supported_objectives
        ),
        supported_workflows=(
            tuple(supported_workflows)
            if supported_workflows is not None
            else current.supported_workflows
        ),
    )

    profile_result = validate_sherlock_profile(profile)
    if not profile_result.valid:
        raise SherlockValidationError(
            "; ".join(i.message for i in profile_result.issues)
        )

    return _finalize(_rebuild_application(application, profile=profile))


def derive_summary(application: SherlockApplication) -> SherlockSummary:
    """Derive the immutable :class:`SherlockSummary`.

    Summary is derived only.
    """
    if application is None:
        raise SherlockValidationError("Cannot derive a summary for None.")
    return compute_summary(application)


def validate(
    obj: (
        SherlockApplication
        | SherlockConfiguration
        | SherlockWorkspace
        | SherlockProfile
        | SherlockSummary
        | SherlockIdentity
        | None
    ),
) -> Any:
    """Validate a Sherlock object (convenience wrapper).

    Returns :class:`ValidationResult`.
    """
    from sherlock.validation import (
        ValidationIssue,
        ValidationResult,
    )

    if obj is None:
        return ValidationResult.fail(
            ValidationIssue(code="missing_object", message="Object must not be null.")
        )
    if isinstance(obj, SherlockApplication):
        return validate_sherlock_application(obj)
    if isinstance(obj, SherlockConfiguration):
        from sherlock.validation import validate_sherlock_configuration

        return validate_sherlock_configuration(obj)
    if isinstance(obj, SherlockWorkspace):
        from sherlock.validation import validate_sherlock_workspace

        return validate_sherlock_workspace(obj)
    if isinstance(obj, SherlockProfile):
        return validate_sherlock_profile(obj)
    if isinstance(obj, SherlockSummary):
        from sherlock.validation import validate_sherlock_summary

        return validate_sherlock_summary(obj)
    if isinstance(obj, SherlockIdentity):
        from sherlock.validation import validate_sherlock_identity

        return validate_sherlock_identity(obj)
    return ValidationResult.ok()
