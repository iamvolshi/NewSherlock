"""Source validation.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.models import (
    SherlockSource,
)

from ._core import (
    ValidationIssue,
    ValidationResult,
    _is_source_id,
    _issue,
    is_evidence_id,
)


def validate_sherlock_source(
    source: SherlockSource | None,
) -> ValidationResult:
    """Validate a :class:`SherlockSource`: identity and evidence references."""
    if source is None:
        return ValidationResult.fail(
            _issue("missing_source", "SherlockSource must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not source.source_id or not _is_source_id(source.source_id):
        issues.append(
            _issue(
                "invalid_source_id",
                "source_id must be an 'evidence_source_' id.",
            )
        )

    if not source.source_name or not str(source.source_name).strip():
        issues.append(
            _issue(
                "missing_source_name",
                "source_name must be non-empty.",
            )
        )

    seen_evidence: set[str] = set()
    for i, evidence_id in enumerate(source.evidence_ids):
        if not is_evidence_id(evidence_id):
            issues.append(
                _issue(
                    "invalid_evidence_reference",
                    f"source.evidence_ids[{i}] must be a canonical ERIE "
                    f"evidence identity, got {evidence_id!r}.",
                )
            )
        if evidence_id in seen_evidence:
            issues.append(
                _issue(
                    "duplicate_evidence_reference",
                    f"source.evidence_ids contains duplicate {evidence_id!r}.",
                )
            )
        seen_evidence.add(evidence_id)

    if tuple(sorted(source.evidence_ids)) != source.evidence_ids:
        issues.append(
            _issue(
                "evidence_ids_not_ordered",
                "source.evidence_ids must be in deterministic sorted order.",
            )
        )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
