"""Integration tests: Sherlock findings.

These prove Sherlock can create, manage, validate, and close investigator-owned
Findings that reference canonical ERIE evidence and Sherlock Evidence Sources
while preserving the separation between evidence and conclusions.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from erie.evidence import canonical_id

from sherlock import (
    SherlockValidationError,
    attach_evidence_to_finding,
    attach_source_to_finding,
    close_finding,
    close_investigation,
    create_finding,
    create_source,
    detach_evidence_from_finding,
    get_finding,
    inspect_finding,
    list_events,
    list_findings,
    open_investigation,
    register_investigator_evidence,
    shutdown,
    start,
    update_finding_statement,
    validate_investigation_context,
)
from sherlock.identity import canonical_finding_id
from sherlock.investigation import InvestigationContext, inspect_investigation
from sherlock.models import FindingStatus, TimelineEventType


@pytest.fixture
def context() -> Iterator[InvestigationContext]:
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


def _register(context: InvestigationContext, content: str) -> tuple[InvestigationContext, str]:
    return register_investigator_evidence(
        context, content=content, source_type="test", location=content
    ), canonical_id(content)


class TestCreate:
    def test_creates_finding(self, context: InvestigationContext) -> None:
        updated = create_finding(context, "The account was altered.")
        finding_id = canonical_finding_id(
            "The account was altered.", context.workspace.workspace_id
        )
        assert list_findings(updated) == (finding_id,)
        assert get_finding(updated, finding_id).status == FindingStatus.DRAFT

    def test_duplicate_statement_rejected(self, context: InvestigationContext) -> None:
        created = create_finding(context, "Duplicate statement.")
        with pytest.raises(SherlockValidationError, match="already exists"):
            create_finding(created, "Duplicate statement.")

    def test_blank_statement_rejected(self, context: InvestigationContext) -> None:
        with pytest.raises(SherlockValidationError, match="statement"):
            create_finding(context, "   ")


class TestUpdate:
    def test_update_keeps_identity(self, context: InvestigationContext) -> None:
        created = create_finding(context, "Original statement.")
        finding_id = list_findings(created)[0]
        updated = update_finding_statement(created, finding_id, "Revised statement.")
        assert list_findings(updated) == (finding_id,)
        assert get_finding(updated, finding_id).statement == "Revised statement."

    def test_update_to_duplicate_rejected(self, context: InvestigationContext) -> None:
        created = create_finding(create_finding(context, "A"), "B")
        a_id = canonical_finding_id("A", context.workspace.workspace_id)
        with pytest.raises(SherlockValidationError, match="already exists"):
            update_finding_statement(created, a_id, "B")


class TestEvidence:
    def test_attach_evidence(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        registered, evidence_id = _register(created, "doc A")
        attached = attach_evidence_to_finding(registered, finding_id, evidence_id)
        assert evidence_id in get_finding(attached, finding_id).evidence_ids

    def test_attach_requires_evidence_in_workspace(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        with pytest.raises(SherlockValidationError, match="not in the workspace"):
            attach_evidence_to_finding(created, finding_id, canonical_id("not stored"))

    def test_attach_duplicate_is_idempotent(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        registered, evidence_id = _register(created, "doc A")
        once = attach_evidence_to_finding(registered, finding_id, evidence_id)
        twice = attach_evidence_to_finding(once, finding_id, evidence_id)
        assert get_finding(twice, finding_id).evidence_ids == (evidence_id,)

    def test_detach_evidence(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        registered, evidence_id = _register(created, "doc A")
        attached = attach_evidence_to_finding(registered, finding_id, evidence_id)
        detached = detach_evidence_from_finding(attached, finding_id, evidence_id)
        assert evidence_id not in get_finding(detached, finding_id).evidence_ids


class TestSources:
    def test_attach_source(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        with_source = create_source(created, "Email")
        source_id = with_source.workspace.sources[0].source_id
        attached = attach_source_to_finding(with_source, finding_id, source_id)
        assert source_id in get_finding(attached, finding_id).source_ids

    def test_attach_unknown_source_rejected(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        with pytest.raises(SherlockValidationError, match="not in the workspace"):
            attach_source_to_finding(
                created, finding_id, "evidence_source_0000000000000000"
            )


class TestLifecycle:
    def test_close_finding(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        closed = close_finding(created, finding_id)
        assert get_finding(closed, finding_id).status == FindingStatus.CLOSED

    def test_active_transition_via_lifecycle(self, context: InvestigationContext) -> None:
        from sherlock.lifecycle import change_finding_status

        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        application = change_finding_status(
            created.application,
            workspace_id=created.workspace.workspace_id,
            finding_id=finding_id,
            status=FindingStatus.ACTIVE,
        )
        from sherlock.investigation import _workspace_by_id

        workspace = _workspace_by_id(application, created.workspace.workspace_id)
        finding = next(f for f in workspace.findings if f.finding_id == finding_id)
        assert finding.status == FindingStatus.ACTIVE


class TestTimeline:
    def test_finding_events_recorded(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        registered, evidence_id = _register(created, "doc A")
        attached = attach_evidence_to_finding(registered, finding_id, evidence_id)
        closed = close_finding(attached, finding_id)
        types = [e.event_type for e in list_events(closed)]
        assert TimelineEventType.FINDING_CREATED in types
        assert TimelineEventType.FINDING_EVIDENCE_ATTACHED in types
        assert TimelineEventType.FINDING_CLOSED in types


class TestValidation:
    def test_finding_evidence_missing_from_store(self, context: InvestigationContext) -> None:
        from sherlock.models import SherlockFinding, SherlockWorkspace

        finding_id = canonical_finding_id(
            "The account was altered.", context.workspace.workspace_id
        )
        missing = canonical_id("never stored")
        workspace = SherlockWorkspace(
            workspace_id=context.workspace.workspace_id,
            workspace_name=context.workspace.workspace_name,
            investigation_ids=context.workspace.investigation_ids,
            active_session_id=context.workspace.active_session_id,
            evidence_ids=context.workspace.evidence_ids,
            findings=(
                SherlockFinding(
                    finding_id=finding_id,
                    statement="The account was altered.",
                    evidence_ids=(missing,),
                ),
            ),
        )
        broken = context.__class__(
            application=context.application,
            workspace=workspace,
            investigation=context.investigation,
            session=context.session,
            evidence_store=context.evidence_store,
            retriever=context.retriever,
        reasoning_engine=context.reasoning_engine,
        )
        result = validate_investigation_context(broken)
        assert not result.valid
        codes = {issue.code for issue in result.issues}
        assert "finding_evidence_missing_from_store" in codes

    def test_valid_finding_validates(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        registered, evidence_id = _register(created, "doc A")
        attached = attach_evidence_to_finding(registered, finding_id, evidence_id)
        assert validate_investigation_context(attached).valid


class TestInspection:
    def test_inspect_finding(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        finding_id = list_findings(created)[0]
        assert "draft" in inspect_finding(created, finding_id)

    def test_investigation_inspection_reports_findings(self, context: InvestigationContext) -> None:
        created = create_finding(context, "The account was altered.")
        assert "1 finding(s)" in inspect_investigation(created)


class TestEndToEnd:
    def test_full_flow(self) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        context, evidence_id = _register(context, "doc A")
        context = create_finding(context, "The account was altered.")
        finding_id = list_findings(context)[0]
        context = attach_evidence_to_finding(context, finding_id, evidence_id)
        assert validate_investigation_context(context).valid
        context = close_finding(context, finding_id)
        assert get_finding(context, finding_id).status == FindingStatus.CLOSED
        context = close_investigation(context)
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"
