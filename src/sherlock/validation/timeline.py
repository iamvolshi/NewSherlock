"""Timeline-event validation.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.identity import (
    is_claim_id,
    is_collection_id,
    is_finding_id,
    is_relationship_id,
    is_timeline_event_id,
)
from sherlock.models import (
    TimelineEvent,
    TimelineEventType,
)

from ._core import (
    ValidationIssue,
    ValidationResult,
    _is_source_id,
    _issue,
    is_evidence_id,
)


def validate_timeline_event(
    event: TimelineEvent | None,
) -> ValidationResult:
    """Validate a single :class:`TimelineEvent`: identity and references."""
    if event is None:
        return ValidationResult.fail(
            _issue("missing_timeline_event", "TimelineEvent must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not event.event_id or not is_timeline_event_id(event.event_id):
        issues.append(
            _issue(
                "invalid_event_id",
                "event_id must be a 'timeline_event_' id.",
            )
        )

    if event.sequence < 1:
        issues.append(
            _issue(
                "invalid_sequence",
                "TimelineEvent.sequence must be >= 1.",
            )
        )

    if event.event_type not in TimelineEventType:
        issues.append(
            _issue(
                "invalid_event_type",
                f"Unknown timeline event type {event.event_type!r}.",
            )
        )

    if not event.investigation_id or not str(event.investigation_id).strip():
        issues.append(
            _issue(
                "missing_investigation_reference",
                "investigation_id must be non-empty.",
            )
        )

    if event.source_id and not _is_source_id(event.source_id):
        issues.append(
            _issue(
                "invalid_source_reference",
                "source_id must be an 'evidence_source_' id when set.",
            )
        )

    if event.evidence_id and not is_evidence_id(event.evidence_id):
        issues.append(
            _issue(
                "invalid_evidence_reference",
                "evidence_id must be a canonical ERIE evidence identity when set.",
            )
        )

    if event.finding_id and not is_finding_id(event.finding_id):
        issues.append(
            _issue(
                "invalid_finding_reference",
                "finding_id must be a 'finding_' id when set.",
            )
        )

    if event.claim_id and not is_claim_id(event.claim_id):
        issues.append(
            _issue(
                "invalid_claim_reference",
                "claim_id must be a 'claim_' id when set.",
            )
        )

    if event.relationship_id and not is_relationship_id(event.relationship_id):
        issues.append(
            _issue(
                "invalid_relationship_reference",
                "relationship_id must be a 'relationship_' id when set.",
            )
        )

    if event.collection_id and not is_collection_id(event.collection_id):
        issues.append(
            _issue(
                "invalid_collection_reference",
                "collection_id must be a 'collection_' id when set.",
            )
        )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_timeline_events(
    events: tuple[TimelineEvent, ...],
) -> ValidationResult:
    """Validate a timeline: unique events and monotonic, gapless ordering."""
    issues: list[ValidationIssue] = []

    event_ids: set[str] = set()
    sequences: set[int] = set()
    expected_sequence = 1
    for index, event in enumerate(events):
        event_result = validate_timeline_event(event)
        for issue in event_result.issues:
            issues.append(_issue(issue.code, f"TimelineEvent[{index}]: {issue.message}"))

        if event.event_id in event_ids:
            issues.append(
                _issue(
                    "duplicate_event_id",
                    f"duplicate timeline event id {event.event_id!r}.",
                )
            )
        event_ids.add(event.event_id)

        if event.sequence in sequences:
            issues.append(
                _issue(
                    "duplicate_sequence",
                    f"duplicate timeline sequence number {event.sequence}.",
                )
            )
        sequences.add(event.sequence)

        if event.sequence != expected_sequence:
            issues.append(
                _issue(
                    "non_monotonic_sequence",
                    f"timeline sequence {event.sequence} at position {index} "
                    f"must be {expected_sequence} (monotonic and gapless).",
                )
            )
        expected_sequence += 1

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
