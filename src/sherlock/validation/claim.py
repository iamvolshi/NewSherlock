"""Claim validation.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.identity import (
    is_claim_id,
)
from sherlock.models import (
    ClaimStatus,
    SherlockClaim,
)

from ._core import (
    ValidationIssue,
    ValidationResult,
    _is_source_id,
    _issue,
    is_evidence_id,
)


def validate_sherlock_claim(
    claim: SherlockClaim | None,
) -> ValidationResult:
    """Validate a :class:`SherlockClaim`: identity, status, and references."""
    if claim is None:
        return ValidationResult.fail(
            _issue("missing_claim", "SherlockClaim must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not claim.claim_id or not is_claim_id(claim.claim_id):
        issues.append(
            _issue(
                "invalid_claim_id",
                "claim_id must be a 'claim_' id.",
            )
        )

    if not claim.statement or not str(claim.statement).strip():
        issues.append(
            _issue(
                "missing_statement",
                "claim statement must be non-empty.",
            )
        )

    if claim.status not in ClaimStatus:
        issues.append(
            _issue(
                "invalid_claim_status",
                f"Unknown claim status {claim.status!r}.",
            )
        )

    seen_evidence: set[str] = set()
    for i, evidence_id in enumerate(claim.evidence_ids):
        if not is_evidence_id(evidence_id):
            issues.append(
                _issue(
                    "invalid_evidence_reference",
                    f"claim.evidence_ids[{i}] must be a canonical ERIE "
                    f"evidence identity, got {evidence_id!r}.",
                )
            )
        if evidence_id in seen_evidence:
            issues.append(
                _issue(
                    "duplicate_evidence_reference",
                    f"claim.evidence_ids contains duplicate {evidence_id!r}.",
                )
            )
        seen_evidence.add(evidence_id)

    if tuple(sorted(claim.evidence_ids)) != claim.evidence_ids:
        issues.append(
            _issue(
                "evidence_ids_not_ordered",
                "claim.evidence_ids must be in deterministic sorted order.",
            )
        )

    seen_sources: set[str] = set()
    for i, source_id in enumerate(claim.source_ids):
        if not _is_source_id(source_id):
            issues.append(
                _issue(
                    "invalid_source_reference",
                    f"claim.source_ids[{i}] must be an 'evidence_source_' id.",
                )
            )
        if source_id in seen_sources:
            issues.append(
                _issue(
                    "duplicate_source_reference",
                    f"claim.source_ids contains duplicate {source_id!r}.",
                )
            )
        seen_sources.add(source_id)

    if tuple(sorted(claim.source_ids)) != claim.source_ids:
        issues.append(
            _issue(
                "source_ids_not_ordered",
                "claim.source_ids must be in deterministic sorted order.",
            )
        )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
