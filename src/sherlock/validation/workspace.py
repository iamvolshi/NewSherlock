"""Workspace validation (delegates to per-entity validators).

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.identity import (
    is_claim_id,
)
from sherlock.models import (
    SherlockWorkspace,
)

from ._core import (
    ValidationIssue,
    ValidationResult,
    _is_investigation_id,
    _is_session_id,
    _is_source_id,
    _issue,
    is_evidence_id,
)
from .claim import validate_sherlock_claim
from .collection import _collection_member_exists, validate_sherlock_collection
from .finding import validate_sherlock_finding
from .relationship import _endpoint_resolves, validate_sherlock_relationship
from .source import validate_sherlock_source
from .timeline import validate_timeline_events


def validate_sherlock_workspace(
    workspace: SherlockWorkspace | None,
) -> ValidationResult:
    """Validate a :class:`SherlockWorkspace`: identity and references."""
    if workspace is None:
        return ValidationResult.fail(
            _issue("missing_workspace", "SherlockWorkspace must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not workspace.workspace_id or not str(workspace.workspace_id).strip():
        issues.append(
            _issue(
                "missing_workspace_id",
                "workspace_id must be non-empty.",
            )
        )

    if not workspace.workspace_name or not str(workspace.workspace_name).strip():
        issues.append(
            _issue(
                "missing_workspace_name",
                "workspace_name must be non-empty.",
            )
        )

    for i, investigation_id in enumerate(workspace.investigation_ids):
        if not _is_investigation_id(investigation_id):
            issues.append(
                _issue(
                    "invalid_investigation_reference",
                    f"investigation_ids[{i}] has an invalid reference "
                    f"{investigation_id!r}.",
                )
            )

    if workspace.active_session_id and not _is_session_id(workspace.active_session_id):
        issues.append(
            _issue(
                "invalid_session_reference",
                "active_session_id must be a 'session_' id.",
            )
        )

    seen_evidence: set[str] = set()
    for i, evidence_id in enumerate(workspace.evidence_ids):
        if not is_evidence_id(evidence_id):
            issues.append(
                _issue(
                    "invalid_evidence_reference",
                    f"evidence_ids[{i}] must be a canonical ERIE evidence "
                    f"identity, got {evidence_id!r}.",
                )
            )
        if evidence_id in seen_evidence:
            issues.append(
                _issue(
                    "duplicate_evidence_reference",
                    f"evidence_ids contains duplicate {evidence_id!r}.",
                )
            )
        seen_evidence.add(evidence_id)

    if tuple(sorted(workspace.evidence_ids)) != workspace.evidence_ids:
        issues.append(
            _issue(
                "evidence_ids_not_ordered",
                "evidence_ids must be in deterministic sorted order.",
            )
        )

    if workspace.active_source_id and not _is_source_id(workspace.active_source_id):
        issues.append(
            _issue(
                "invalid_active_source",
                "active_source_id must be an 'evidence_source_' id.",
            )
        )

    for source in workspace.sources:
        source_result = validate_sherlock_source(source)
        for issue in source_result.issues:
            issues.append(issue)

    timeline_result = validate_timeline_events(workspace.timeline_events)
    for issue in timeline_result.issues:
        issues.append(issue)

    source_ids = {source.source_id for source in workspace.sources}
    claim_ids = {claim.claim_id for claim in workspace.claims}
    finding_statements: set[str] = set()
    for finding in workspace.findings:
        finding_result = validate_sherlock_finding(finding)
        for issue in finding_result.issues:
            issues.append(issue)

        if finding.statement in finding_statements:
            issues.append(
                _issue(
                    "duplicate_finding_statement",
                    f"finding statement {finding.statement!r} is used more than "
                    "once in the workspace.",
                )
            )
        finding_statements.add(finding.statement)

        for evidence_id in finding.evidence_ids:
            if evidence_id not in workspace.evidence_ids:
                issues.append(
                    _issue(
                        "finding_evidence_not_in_workspace",
                        f"finding {finding.finding_id!r} references evidence "
                        f"{evidence_id!r} that is not in the workspace.",
                    )
                )

        for source_id in finding.source_ids:
            if source_id not in source_ids:
                issues.append(
                    _issue(
                        "finding_source_not_in_workspace",
                        f"finding {finding.finding_id!r} references source "
                        f"{source_id!r} that is not in the workspace.",
                    )
                )

        seen_claims: set[str] = set()
        for claim_id in finding.claim_ids:
            if not is_claim_id(claim_id):
                issues.append(
                    _issue(
                        "invalid_claim_reference",
                        f"finding {finding.finding_id!r} references an invalid "
                        f"claim id {claim_id!r}.",
                    )
                )
            if claim_id not in claim_ids:
                issues.append(
                    _issue(
                        "finding_claim_not_in_workspace",
                        f"finding {finding.finding_id!r} references claim "
                        f"{claim_id!r} that is not in the workspace.",
                    )
                )
            if claim_id in seen_claims:
                issues.append(
                    _issue(
                        "duplicate_claim_reference",
                        f"finding {finding.finding_id!r} references claim "
                        f"{claim_id!r} more than once.",
                    )
                )
            seen_claims.add(claim_id)

        if tuple(sorted(finding.claim_ids)) != finding.claim_ids:
            issues.append(
                _issue(
                    "claim_ids_not_ordered",
                    f"finding {finding.finding_id!r} claim_ids must be in "
                    "deterministic sorted order.",
                )
            )

    claim_statements: set[str] = set()
    for claim in workspace.claims:
        claim_result = validate_sherlock_claim(claim)
        for issue in claim_result.issues:
            issues.append(issue)

        if claim.statement in claim_statements:
            issues.append(
                _issue(
                    "duplicate_claim_statement",
                    f"claim statement {claim.statement!r} is used more than "
                    "once in the workspace.",
                )
            )
        claim_statements.add(claim.statement)

        for evidence_id in claim.evidence_ids:
            if evidence_id not in workspace.evidence_ids:
                issues.append(
                    _issue(
                        "claim_evidence_not_in_workspace",
                        f"claim {claim.claim_id!r} references evidence "
                        f"{evidence_id!r} that is not in the workspace.",
                    )
                )

        for source_id in claim.source_ids:
            if source_id not in source_ids:
                issues.append(
                    _issue(
                        "claim_source_not_in_workspace",
                        f"claim {claim.claim_id!r} references source "
                        f"{source_id!r} that is not in the workspace.",
                    )
                )

    relationship_ids: set[str] = set()
    for relationship in workspace.relationships:
        relationship_result = validate_sherlock_relationship(relationship)
        for issue in relationship_result.issues:
            issues.append(issue)

        if relationship.relationship_id in relationship_ids:
            issues.append(
                _issue(
                    "duplicate_relationship",
                    f"duplicate relationship {relationship.relationship_id!r}.",
                )
            )
        relationship_ids.add(relationship.relationship_id)

        if not _endpoint_resolves(relationship.source, workspace):
            issues.append(
                _issue(
                    "unresolved_relationship_endpoint",
                    f"relationship {relationship.relationship_id!r} source "
                    f"endpoint {relationship.source.reference!r} does not "
                    "resolve in the workspace.",
                )
            )
        if not _endpoint_resolves(relationship.target, workspace):
            issues.append(
                _issue(
                    "unresolved_relationship_endpoint",
                    f"relationship {relationship.relationship_id!r} target "
                    f"endpoint {relationship.target.reference!r} does not "
                    "resolve in the workspace.",
                )
            )

        if (
            relationship.source.kind == relationship.target.kind
            and relationship.source.reference == relationship.target.reference
        ):
            issues.append(
                _issue(
                    "self_referential_relationship",
                    f"relationship {relationship.relationship_id!r} is "
                    "self-referential and not allowed.",
                )
            )

    collection_names: set[str] = set()
    for collection in workspace.collections:
        collection_result = validate_sherlock_collection(collection)
        for issue in collection_result.issues:
            issues.append(issue)

        if collection.name in collection_names:
            issues.append(
                _issue(
                    "duplicate_collection_name",
                    f"collection name {collection.name!r} is used more than "
                    "once in the workspace.",
                )
            )
        collection_names.add(collection.name)

        for member in collection.members:
            if not _collection_member_exists(member, workspace):
                issues.append(
                    _issue(
                        "unresolved_collection_member",
                        f"collection {collection.collection_id!r} member "
                        f"{member.kind.value}:{member.reference} does not "
                        "resolve in the workspace.",
                    )
                )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
