"""Integration tests: Sherlock investigation timeline.

These prove Sherlock maintains a deterministic, validated timeline of
investigator-visible application events recording the evolution of an
investigation, without duplicating ERIE semantics or introducing temporal
reasoning.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from sherlock import (
    attach_evidence_to_source,
    close_investigation,
    create_source,
    detach_evidence_from_source,
    list_events,
    open_investigation,
    register_investigator_evidence,
    rename_source,
    shutdown,
    start,
    validate_timeline,
)
from sherlock.investigation import InvestigationContext, inspect_investigation
from sherlock.models import TimelineEvent, TimelineEventType
from sherlock.timeline import inspect_timeline


@pytest.fixture
def context() -> Iterator[InvestigationContext]:
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


def _register(context: InvestigationContext, content: str) -> InvestigationContext:
    return register_investigator_evidence(
        context, content=content, source_type="test", location=content
    )


def _last(context: InvestigationContext) -> TimelineEvent:
    return list_events(context)[-1]


class TestOpenClose:
    def test_open_appends_opened_event(self, context: InvestigationContext) -> None:
        assert len(list_events(context)) == 1
        event = _last(context)
        assert event.event_type == TimelineEventType.INVESTIGATION_OPENED
        assert event.sequence == 1
        assert event.event_id.startswith("timeline_event_")

    def test_close_appends_closed_event(self, context: InvestigationContext) -> None:
        closed = close_investigation(context)
        assert _last(closed).event_type == TimelineEventType.INVESTIGATION_CLOSED


class TestSourceEvents:
    def test_source_created(self, context: InvestigationContext) -> None:
        updated = create_source(context, "Email")
        event = _last(updated)
        assert event.event_type == TimelineEventType.SOURCE_CREATED
        assert event.source_id in {s.source_id for s in updated.workspace.sources}

    def test_source_renamed(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        source_id = _last(created).source_id
        renamed = rename_source(created, source_id, "Correspondence")
        event = _last(renamed)
        assert event.event_type == TimelineEventType.SOURCE_RENAMED
        assert event.source_id == source_id


class TestEvidenceEvents:
    def test_evidence_registered(self, context: InvestigationContext) -> None:
        updated = _register(context, "doc A")
        event = _last(updated)
        assert event.event_type == TimelineEventType.EVIDENCE_REGISTERED
        assert event.evidence_id in updated.workspace.evidence_ids

    def test_evidence_attached(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        registered = _register(created, "doc A")
        evidence_id = registered.workspace.evidence_ids[-1]
        source_id = _last(created).source_id
        attached = attach_evidence_to_source(registered, source_id, evidence_id)
        event = _last(attached)
        assert event.event_type == TimelineEventType.EVIDENCE_ATTACHED
        assert event.source_id == source_id
        assert event.evidence_id == evidence_id

    def test_evidence_detached(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        registered = _register(created, "doc A")
        evidence_id = registered.workspace.evidence_ids[-1]
        source_id = _last(created).source_id
        attached = attach_evidence_to_source(registered, source_id, evidence_id)
        detached = detach_evidence_from_source(attached, source_id, evidence_id)
        assert _last(detached).event_type == TimelineEventType.EVIDENCE_DETACHED


class TestOrdering:
    def test_sequences_are_monotonic(self, context: InvestigationContext) -> None:
        updated = create_source(context, "Email")
        updated = _register(updated, "doc A")
        updated = create_source(updated, "Slack")
        events = list_events(updated)
        assert [e.sequence for e in events] == list(range(1, len(events) + 1))

    def test_event_ids_are_deterministic_and_unique(self, context: InvestigationContext) -> None:
        updated = _register(context, "doc A")
        updated = _register(updated, "doc B")
        events = list_events(updated)
        assert all(e.event_id.startswith("timeline_event_") for e in events)
        assert len({e.event_id for e in events}) == len(events)

    def test_timeline_validates(self, context: InvestigationContext) -> None:
        updated = create_source(context, "Email")
        updated = _register(updated, "doc A")
        assert validate_timeline(updated).valid


class TestValidation:
    def test_duplicate_sequence_rejected(self, context: InvestigationContext) -> None:
        broken = _with_timeline(
            context,
            (
                _event(context, 1, TimelineEventType.INVESTIGATION_OPENED),
                _event(context, 1, TimelineEventType.SOURCE_CREATED),
            ),
        )
        result = validate_timeline(broken)
        assert not result.valid
        codes = {issue.code for issue in result.issues}
        assert "duplicate_sequence" in codes

    def test_non_monotonic_sequence_rejected(self, context: InvestigationContext) -> None:
        broken = _with_timeline(
            context,
            (
                _event(context, 1, TimelineEventType.INVESTIGATION_OPENED),
                _event(context, 3, TimelineEventType.SOURCE_CREATED),
            ),
        )
        result = validate_timeline(broken)
        assert not result.valid
        codes = {issue.code for issue in result.issues}
        assert "non_monotonic_sequence" in codes

    def test_invalid_evidence_reference_rejected(self, context: InvestigationContext) -> None:
        broken = _with_timeline(
            context,
            (
                _event(
                    context, 1, TimelineEventType.EVIDENCE_REGISTERED, evidence_id="not-an-id"
                ),
            ),
        )
        result = validate_timeline(broken)
        assert not result.valid
        codes = {issue.code for issue in result.issues}
        assert "invalid_evidence_reference" in codes


class TestInspection:
    def test_inspect_timeline(self, context: InvestigationContext) -> None:
        assert "investigation timeline holds 1 event(s)" in inspect_timeline(context)

    def test_investigation_inspection_reports_timeline(self, context: InvestigationContext) -> None:
        assert "timeline event(s)" in inspect_investigation(context)


class TestEndToEnd:
    def test_full_flow(self) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        context = create_source(context, "Email")
        context = _register(context, "doc A")
        source_id = context.workspace.sources[0].source_id
        evidence_id = context.workspace.evidence_ids[-1]
        context = attach_evidence_to_source(context, source_id, evidence_id)
        events = list_events(context)
        types = [e.event_type for e in events]
        assert types == [
            TimelineEventType.INVESTIGATION_OPENED,
            TimelineEventType.SOURCE_CREATED,
            TimelineEventType.EVIDENCE_REGISTERED,
            TimelineEventType.EVIDENCE_ATTACHED,
        ]
        assert validate_timeline(context).valid
        closed = close_investigation(context)
        assert _last(closed).event_type == TimelineEventType.INVESTIGATION_CLOSED
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"


def _event(
    context: InvestigationContext,
    sequence: int,
    event_type: TimelineEventType,
    *,
    evidence_id: str = "",
) -> TimelineEvent:
    return TimelineEvent(
        event_id=f"timeline_event_{sequence:016d}",
        sequence=sequence,
        event_type=event_type,
        investigation_id=context.investigation.canonical_id,
        evidence_id=evidence_id,
    )


def _with_timeline(
    context: InvestigationContext, events: tuple[TimelineEvent, ...]
) -> InvestigationContext:
    from sherlock.models import SherlockWorkspace

    workspace = SherlockWorkspace(
        workspace_id=context.workspace.workspace_id,
        workspace_name=context.workspace.workspace_name,
        investigation_ids=context.workspace.investigation_ids,
        active_session_id=context.workspace.active_session_id,
        evidence_ids=context.workspace.evidence_ids,
        sources=context.workspace.sources,
        active_source_id=context.workspace.active_source_id,
        timeline_events=events,
    )
    return context.__class__(
        application=context.application,
        workspace=workspace,
        investigation=context.investigation,
        session=context.session,
        evidence_store=context.evidence_store,
        retriever=context.retriever,
        reasoning_engine=context.reasoning_engine,
    )
