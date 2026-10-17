"""Integration tests: Sherlock relationships.

These prove Sherlock can create, validate, manage, and inspect investigator-
defined relationships between Claims, Findings, Evidence, and Evidence Sources
while preserving ERIE as the sole owner of evidence semantics.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from erie.evidence import canonical_id

from sherlock import (
    SherlockValidationError,
    close_investigation,
    close_relationship,
    create_claim,
    create_finding,
    create_relationship,
    get_relationship,
    inspect_relationship,
    list_events,
    list_relationships,
    open_investigation,
    register_investigator_evidence,
    shutdown,
    start,
    update_relationship_notes,
    validate_investigation_context,
)
from sherlock.investigation import InvestigationContext, inspect_investigation
from sherlock.models import (
    RelationshipEndpointKind,
    RelationshipStatus,
    RelationshipType,
    TimelineEventType,
)


@pytest.fixture
def context() -> Iterator[InvestigationContext]:
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


def _two_claims(context: InvestigationContext) -> tuple[InvestigationContext, str, str]:
    first = create_claim(context, "Claim A.")
    second = create_claim(first, "Claim B.")
    return second, second.workspace.claims[0].claim_id, second.workspace.claims[1].claim_id


def _claim_supports_claim(context: InvestigationContext) -> tuple[InvestigationContext, str, str]:
    linked, a_id, b_id = _two_claims(context)
    return create_relationship(
        linked, "supports", "claim", a_id, "claim", b_id
    ), a_id, b_id


class TestCreate:
    def test_creates_claim_relationship(self, context: InvestigationContext) -> None:
        created, a_id, b_id = _two_claims(context)
        updated = create_relationship(
            created, RelationshipType.SUPPORTS,
            RelationshipEndpointKind.CLAIM, a_id,
            RelationshipEndpointKind.CLAIM, b_id,
        )
        relationship_id = list_relationships(updated)[0]
        assert get_relationship(updated, relationship_id).relationship_type == RelationshipType.SUPPORTS

    def test_supports_evidence_endpoint(self, context: InvestigationContext) -> None:
        created, a_id, _ = _two_claims(context)
        registered, evidence_id = _register(created, "doc A")
        updated = create_relationship(
            registered, "derived_from", "claim", a_id, "evidence", evidence_id
        )
        relationship = get_relationship(updated, list_relationships(updated)[0])
        assert relationship.relationship_type == RelationshipType.DERIVED_FROM
        assert relationship.target.kind == RelationshipEndpointKind.EVIDENCE

    def test_duplicate_rejected(self, context: InvestigationContext) -> None:
        created, a_id, b_id = _two_claims(context)
        first = create_relationship(created, "supports", "claim", a_id, "claim", b_id)
        with pytest.raises(SherlockValidationError, match="already exists"):
            create_relationship(first, "supports", "claim", a_id, "claim", b_id)

    def test_invalid_endpoint_rejected(self, context: InvestigationContext) -> None:
        created, a_id, _ = _two_claims(context)
        with pytest.raises(SherlockValidationError, match="does not resolve"):
            create_relationship(
                created, "supports", "claim", a_id, "claim", "claim_" + "a" * 16
            )

    def test_unsupported_endpoint_kind_rejected(self, context: InvestigationContext) -> None:
        created, a_id, _ = _two_claims(context)
        with pytest.raises(SherlockValidationError, match="unsupported"):
            create_relationship(created, "supports", "nonsense", "x", "claim", a_id)

    def test_self_referential_rejected(self, context: InvestigationContext) -> None:
        created, a_id, _ = _two_claims(context)
        with pytest.raises(SherlockValidationError, match="self-referential"):
            create_relationship(created, "related_to", "claim", a_id, "claim", a_id)


class TestLifecycle:
    def test_close_relationship(self, context: InvestigationContext) -> None:
        linked, _, _ = _claim_supports_claim(context)
        relationship_id = list_relationships(linked)[0]
        closed = close_relationship(linked, relationship_id)
        assert get_relationship(closed, relationship_id).status == RelationshipStatus.CLOSED

    def test_update_notes(self, context: InvestigationContext) -> None:
        linked, _, _ = _claim_supports_claim(context)
        relationship_id = list_relationships(linked)[0]
        updated = update_relationship_notes(linked, relationship_id, "Investigator note.")
        assert get_relationship(updated, relationship_id).notes == "Investigator note."


class TestTimeline:
    def test_relationship_events_recorded(self, context: InvestigationContext) -> None:
        linked, _, _ = _claim_supports_claim(context)
        relationship_id = list_relationships(linked)[0]
        closed = close_relationship(linked, relationship_id)
        types = [e.event_type for e in list_events(closed)]
        assert TimelineEventType.RELATIONSHIP_CREATED in types
        assert TimelineEventType.RELATIONSHIP_CLOSED in types


class TestInspection:
    def test_inspect_relationship(self, context: InvestigationContext) -> None:
        linked, _, _ = _claim_supports_claim(context)
        relationship_id = list_relationships(linked)[0]
        assert "supports" in inspect_relationship(linked, relationship_id)

    def test_investigation_inspection_reports_relationships(self, context: InvestigationContext) -> None:
        linked, _, _ = _claim_supports_claim(context)
        assert "1 relationship(s)" in inspect_investigation(linked)


class TestEndToEnd:
    def test_full_flow(self) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        context, evidence_id = _register(context, "doc A")
        context = create_claim(context, "The transfer occurred.")
        claim_id = context.workspace.claims[0].claim_id
        context = create_finding(context, "The account was altered.")
        finding_id = context.workspace.findings[0].finding_id
        context = create_relationship(
            context, "derived_from", "claim", claim_id, "evidence", evidence_id
        )
        context = create_relationship(
            context, "references", "finding", finding_id, "claim", claim_id
        )
        assert validate_investigation_context(context).valid
        assert len(list_relationships(context)) == 2
        context = close_investigation(context)
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"


def _register(context: InvestigationContext, content: str) -> tuple[InvestigationContext, str]:
    return register_investigator_evidence(
        context, content=content, source_type="test", location=content
    ), canonical_id(content)
