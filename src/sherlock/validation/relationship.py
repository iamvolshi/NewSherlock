"""Relationship validation.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.identity import (
    is_relationship_id,
)
from sherlock.models import (
    RelationshipEndpoint,
    RelationshipEndpointKind,
    RelationshipStatus,
    RelationshipType,
    SherlockRelationship,
    SherlockWorkspace,
)

from ._core import ValidationIssue, ValidationResult, _issue, is_evidence_id


def _endpoint_resolves(
    endpoint: RelationshipEndpoint, workspace: SherlockWorkspace
) -> bool:
    """Return whether a relationship endpoint references an existing workspace object."""
    reference = endpoint.reference
    if endpoint.kind == RelationshipEndpointKind.CLAIM:
        return any(claim.claim_id == reference for claim in workspace.claims)
    if endpoint.kind == RelationshipEndpointKind.FINDING:
        return any(finding.finding_id == reference for finding in workspace.findings)
    if endpoint.kind == RelationshipEndpointKind.EVIDENCE:
        return reference in workspace.evidence_ids
    if endpoint.kind == RelationshipEndpointKind.SOURCE:
        return any(source.source_id == reference for source in workspace.sources)
    return False


def validate_sherlock_relationship(
    relationship: SherlockRelationship | None,
) -> ValidationResult:
    """Validate a :class:`SherlockRelationship`: identity, type, endpoints, status."""
    if relationship is None:
        return ValidationResult.fail(
            _issue("missing_relationship", "SherlockRelationship must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not relationship.relationship_id or not is_relationship_id(
        relationship.relationship_id
    ):
        issues.append(
            _issue(
                "invalid_relationship_id",
                "relationship_id must be a 'relationship_' id.",
            )
        )

    if relationship.relationship_type not in RelationshipType:
        issues.append(
            _issue(
                "invalid_relationship_type",
                f"Unknown relationship type {relationship.relationship_type!r}.",
            )
        )

    if relationship.status not in RelationshipStatus:
        issues.append(
            _issue(
                "invalid_relationship_status",
                f"Unknown relationship status {relationship.status!r}.",
            )
        )

    _validate_endpoint(issues, "source", relationship.source)
    _validate_endpoint(issues, "target", relationship.target)

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def _validate_endpoint(
    issues: list[ValidationIssue], label: str, endpoint: RelationshipEndpoint
) -> None:
    if endpoint.kind not in RelationshipEndpointKind:
        issues.append(
            _issue(
                "invalid_endpoint_kind",
                f"relationship {label} endpoint kind is unsupported: "
                f"{endpoint.kind!r}.",
            )
        )
    if not endpoint.reference or not str(endpoint.reference).strip():
        issues.append(
            _issue(
                "missing_endpoint_reference",
                f"relationship {label} endpoint reference is required.",
            )
        )
    if endpoint.kind == RelationshipEndpointKind.EVIDENCE and not is_evidence_id(
        endpoint.reference
    ):
        issues.append(
            _issue(
                "invalid_evidence_reference",
                f"relationship {label} endpoint must reference a canonical ERIE "
                f"evidence identity, got {endpoint.reference!r}.",
            )
        )
