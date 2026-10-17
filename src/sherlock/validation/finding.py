"""Finding validation.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.identity import (
    is_finding_id,
)
from sherlock.models import (
    FindingStatus,
    SherlockFinding,
)

from ._core import (
    ValidationIssue,
    ValidationResult,
    _is_source_id,
    _issue,
    is_evidence_id,
)


def validate_sherlock_finding(
    finding: SherlockFinding | None,
) -> ValidationResult:
    """Validate a :class:`SherlockFinding`: identity, status, and references."""
    if finding is None:
        return ValidationResult.fail(
            _issue("missing_finding", "SherlockFinding must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not finding.finding_id or not is_finding_id(finding.finding_id):
        issues.append(
            _issue(
                "invalid_finding_id",
                "finding_id must be a 'finding_' id.",
            )
        )

    if not finding.statement or not str(finding.statement).strip():
        issues.append(
            _issue(
                "missing_statement",
                "finding statement must be non-empty.",
            )
        )

    if finding.status not in FindingStatus:
        issues.append(
            _issue(
                "invalid_finding_status",
                f"Unknown finding status {finding.status!r}.",
            )
        )

    seen_evidence: set[str] = set()
    for i, evidence_id in enumerate(finding.evidence_ids):
        if not is_evidence_id(evidence_id):
            issues.append(
                _issue(
                    "invalid_evidence_reference",
                    f"finding.evidence_ids[{i}] must be a canonical ERIE "
                    f"evidence identity, got {evidence_id!r}.",
                )
            )
        if evidence_id in seen_evidence:
            issues.append(
                _issue(
                    "duplicate_evidence_reference",
                    f"finding.evidence_ids contains duplicate {evidence_id!r}.",
                )
            )
        seen_evidence.add(evidence_id)

    if tuple(sorted(finding.evidence_ids)) != finding.evidence_ids:
        issues.append(
            _issue(
                "evidence_ids_not_ordered",
                "finding.evidence_ids must be in deterministic sorted order.",
            )
        )

    seen_sources: set[str] = set()
    for i, source_id in enumerate(finding.source_ids):
        if not _is_source_id(source_id):
            issues.append(
                _issue(
                    "invalid_source_reference",
                    f"finding.source_ids[{i}] must be an 'evidence_source_' id.",
                )
            )
        if source_id in seen_sources:
            issues.append(
                _issue(
                    "duplicate_source_reference",
                    f"finding.source_ids contains duplicate {source_id!r}.",
                )
            )
        seen_sources.add(source_id)

    if tuple(sorted(finding.source_ids)) != finding.source_ids:
        issues.append(
            _issue(
                "source_ids_not_ordered",
                "finding.source_ids must be in deterministic sorted order.",
            )
        )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
