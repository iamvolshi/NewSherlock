"""Sherlock investigation timeline service.

The Investigation Timeline is Sherlock's immutable application record of the
chronological history of an investigation. It records investigator-visible
events that Sherlock performs — it never infers events and never interprets
evidence. Ordering is deterministic and derives from immutable sequence numbers
maintained by Sherlock, not from timestamps.

ERIE owns evidence, investigation, and session semantics. Sherlock owns the
investigator's case history and timeline construction.
"""

from __future__ import annotations

from sherlock.exceptions import SherlockValidationError
from sherlock.investigation import InvestigationContext
from sherlock.models import TimelineEvent
from sherlock.validation import (
    ValidationResult,
    validate_timeline_events,
)

__all__ = [
    "list_events",
    "inspect_timeline",
    "validate_timeline",
]


def list_events(context: InvestigationContext | None) -> tuple[TimelineEvent, ...]:
    """Return the ordered timeline events of an investigation context."""
    if context is None:
        raise SherlockValidationError("Cannot list events of a None context.")
    return context.workspace.timeline_events


def validate_timeline(context: InvestigationContext | None) -> ValidationResult:
    """Validate the investigation timeline without raising.

    Checks unique event identities, monotonic gapless sequence ordering, valid
    referenced source/evidence ids, and investigation consistency. Nothing is
    silently repaired.
    """
    if context is None:
        from sherlock.validation import ValidationIssue

        return ValidationResult.fail(
            ValidationIssue("missing_context", "InvestigationContext must not be null.")
        )

    issues = list(validate_timeline_events(context.workspace.timeline_events).issues)

    for event in context.workspace.timeline_events:
        if event.investigation_id != context.investigation.canonical_id:
            from sherlock.validation import ValidationIssue

            issues.append(
                ValidationIssue(
                    "investigation_consistency",
                    f"Timeline event {event.event_id!r} references investigation "
                    f"{event.investigation_id!r}, not the context investigation "
                    f"{context.investigation.canonical_id!r}.",
                )
            )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def inspect_timeline(context: InvestigationContext | None) -> str:
    """Return a concise one-line status summary of the investigation timeline."""
    if context is None:
        raise SherlockValidationError("Cannot inspect a None context.")
    events = context.workspace.timeline_events
    if not events:
        return "the investigation timeline is empty."
    last = events[-1]
    return (
        f"investigation timeline holds {len(events)} event(s); "
        f"last: {last.event_type.value} (#{last.sequence})."
    )
