"""Claim lifecycle operations.

Part of the ``sherlock.lifecycle`` package; all public names are
re-exported from ``sherlock.lifecycle`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.exceptions import (
    SherlockValidationError,
)
from sherlock.models import (
    ClaimStatus,
    SherlockApplication,
    SherlockClaim,
    SherlockFinding,
    SherlockWorkspace,
)

from ._core import _finalize, _find_workspace, _rebuild_application, _with_workspace
from .findings import _find_finding, _sorted_findings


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
