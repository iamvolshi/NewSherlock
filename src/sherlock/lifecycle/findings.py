"""Finding lifecycle operations.

Part of the ``sherlock.lifecycle`` package; all public names are
re-exported from ``sherlock.lifecycle`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.exceptions import (
    SherlockValidationError,
)
from sherlock.models import (
    FindingStatus,
    SherlockApplication,
    SherlockFinding,
    SherlockWorkspace,
)

from ._core import _finalize, _find_workspace, _rebuild_application, _with_workspace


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
