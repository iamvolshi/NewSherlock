"""Timeline-event lifecycle operations.

Part of the ``sherlock.lifecycle`` package; all public names are
re-exported from ``sherlock.lifecycle`` so existing imports keep working.
"""

from __future__ import annotations

from typing import Any

from sherlock.exceptions import (
    SherlockValidationError,
)
from sherlock.identity import (
    canonical_event_id as _canonical_event_id,
)
from sherlock.models import (
    SherlockApplication,
    TimelineEvent,
    TimelineEventType,
)

from ._core import _finalize, _find_workspace, _rebuild_application, _with_workspace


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
