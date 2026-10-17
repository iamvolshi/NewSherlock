"""Integration tests: Sherlock claims.

These prove Sherlock can create, manage, validate, and relate investigator-owned
Claims to Findings, while Claims reference canonical ERIE evidence and Findings
become higher-level conclusions built upon Claims.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from erie.evidence import canonical_id

from sherlock import (
    SherlockValidationError,
    attach_claim_to_finding,
    attach_evidence_to_claim,
    attach_source_to_claim,
    close_claim,
    close_investigation,
    create_claim,
    create_finding,
    create_source,
    detach_claim_from_finding,
    detach_evidence_from_claim,
    get_claim,
    get_finding,
    inspect_claim,
    list_claims,
    list_events,
    list_findings,
    open_investigation,
    register_investigator_evidence,
    shutdown,
    start,
    update_claim,
    validate_investigation_context,
)
from sherlock.identity import canonical_claim_id
from sherlock.investigation import InvestigationContext, inspect_investigation
from sherlock.models import ClaimStatus, TimelineEventType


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
    def test_creates_claim(self, context: InvestigationContext) -> None:
        updated = create_claim(context, "The transfer occurred.")
        claim_id = canonical_claim_id("The transfer occurred.", context.workspace.workspace_id)
        assert list_claims(updated) == (claim_id,)
        assert get_claim(updated, claim_id).status == ClaimStatus.DRAFT

    def test_duplicate_statement_rejected(self, context: InvestigationContext) -> None:
        created = create_claim(context, "Duplicate.")
        with pytest.raises(SherlockValidationError, match="already exists"):
            create_claim(created, "Duplicate.")

    def test_update_keeps_identity(self, context: InvestigationContext) -> None:
        created = create_claim(context, "Original.")
        claim_id = list_claims(created)[0]
        updated = update_claim(created, claim_id, "Revised.")
        assert list_claims(updated) == (claim_id,)
        assert get_claim(updated, claim_id).statement == "Revised."


class TestEvidence:
    def test_attach_evidence(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(created)[0]
        registered, evidence_id = _register(created, "doc A")
        attached = attach_evidence_to_claim(registered, claim_id, evidence_id)
        assert evidence_id in get_claim(attached, claim_id).evidence_ids

    def test_attach_requires_evidence_in_workspace(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(created)[0]
        with pytest.raises(SherlockValidationError, match="not in the workspace"):
            attach_evidence_to_claim(created, claim_id, canonical_id("not stored"))

    def test_detach_evidence(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(created)[0]
        registered, evidence_id = _register(created, "doc A")
        attached = attach_evidence_to_claim(registered, claim_id, evidence_id)
        detached = detach_evidence_from_claim(attached, claim_id, evidence_id)
        assert evidence_id not in get_claim(detached, claim_id).evidence_ids


class TestSources:
    def test_attach_source(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(created)[0]
        with_source = create_source(created, "Email")
        source_id = with_source.workspace.sources[0].source_id
        attached = attach_source_to_claim(with_source, claim_id, source_id)
        assert source_id in get_claim(attached, claim_id).source_ids


class TestFindingRelationships:
    def test_attach_claim_to_finding(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(created)[0]
        with_finding = create_finding(created, "The account was altered.")
        finding_id = list_findings(with_finding)[0]
        attached = attach_claim_to_finding(with_finding, finding_id, claim_id)
        assert claim_id in get_finding(attached, finding_id).claim_ids

    def test_detach_claim_from_finding(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(created)[0]
        with_finding = create_finding(created, "The account was altered.")
        finding_id = list_findings(with_finding)[0]
        attached = attach_claim_to_finding(with_finding, finding_id, claim_id)
        detached = detach_claim_from_finding(attached, finding_id, claim_id)
        assert claim_id not in get_finding(detached, finding_id).claim_ids


class TestLifecycle:
    def test_close_claim(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(created)[0]
        closed = close_claim(created, claim_id)
        assert get_claim(closed, claim_id).status == ClaimStatus.CLOSED


class TestTimeline:
    def test_claim_events_recorded(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(created)[0]
        with_finding = create_finding(created, "The account was altered.")
        finding_id = list_findings(with_finding)[0]
        linked = attach_claim_to_finding(with_finding, finding_id, claim_id)
        closed = close_claim(linked, claim_id)
        types = [e.event_type for e in list_events(closed)]
        assert TimelineEventType.CLAIM_CREATED in types
        assert TimelineEventType.CLAIM_ATTACHED_TO_FINDING in types
        assert TimelineEventType.CLAIM_CLOSED in types


class TestValidation:
    def test_finding_references_unknown_claim(self, context: InvestigationContext) -> None:
        from sherlock.models import SherlockFinding, SherlockWorkspace

        finding_id = canonical_claim_id("F", context.workspace.workspace_id)
        workspace = SherlockWorkspace(
            workspace_id=context.workspace.workspace_id,
            workspace_name=context.workspace.workspace_name,
            investigation_ids=context.workspace.investigation_ids,
            active_session_id=context.workspace.active_session_id,
            evidence_ids=context.workspace.evidence_ids,
            findings=(
                SherlockFinding(
                    finding_id=finding_id,
                    statement="F",
                    claim_ids=("claim_" + "a" * 16,),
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
        assert "finding_claim_not_in_workspace" in codes

    def test_valid_claim_validates(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(created)[0]
        registered, evidence_id = _register(created, "doc A")
        attached = attach_evidence_to_claim(registered, claim_id, evidence_id)
        assert validate_investigation_context(attached).valid


class TestInspection:
    def test_inspect_claim(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(created)[0]
        assert "draft" in inspect_claim(created, claim_id)

    def test_investigation_inspection_reports_claims(self, context: InvestigationContext) -> None:
        created = create_claim(context, "The transfer occurred.")
        assert "1 claim(s)" in inspect_investigation(created)


class TestEndToEnd:
    def test_full_flow(self) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        context, evidence_id = _register(context, "doc A")
        context = create_claim(context, "The transfer occurred.")
        claim_id = list_claims(context)[0]
        context = attach_evidence_to_claim(context, claim_id, evidence_id)
        context = create_finding(context, "The account was altered.")
        finding_id = list_findings(context)[0]
        context = attach_claim_to_finding(context, finding_id, claim_id)
        assert validate_investigation_context(context).valid
        context = close_claim(context, claim_id)
        assert get_claim(context, claim_id).status == ClaimStatus.CLOSED
        context = close_investigation(context)
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"
