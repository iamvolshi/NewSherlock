"""Integration tests: Sherlock collections.

These prove Sherlock can create, manage, validate, and inspect investigator-owned
Collections that organize Claims, Findings, Relationships, Evidence, and
Evidence Sources without introducing new semantics or duplicating ERIE ownership.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from erie.evidence import canonical_id

from sherlock import (
    SherlockValidationError,
    add_member,
    close_collection,
    close_investigation,
    create_claim,
    create_collection,
    create_finding,
    create_relationship,
    create_source,
    get_collection,
    inspect_collection,
    list_collections,
    list_events,
    open_investigation,
    register_investigator_evidence,
    remove_member,
    rename_collection,
    shutdown,
    start,
    update_collection_description,
    validate_investigation_context,
)
from sherlock.identity import canonical_collection_id
from sherlock.investigation import InvestigationContext, inspect_investigation
from sherlock.models import CollectionStatus, TimelineEventType


@pytest.fixture
def context() -> Iterator[InvestigationContext]:
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


class TestCreate:
    def test_creates_collection(self, context: InvestigationContext) -> None:
        updated = create_collection(context, "Financial")
        collection_id = canonical_collection_id(
            "Financial", context.workspace.workspace_id
        )
        assert list_collections(updated) == (collection_id,)
        assert get_collection(updated, collection_id).status == CollectionStatus.ACTIVE

    def test_duplicate_name_rejected(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        with pytest.raises(SherlockValidationError, match="already exists"):
            create_collection(created, "Financial")

    def test_blank_name_rejected(self, context: InvestigationContext) -> None:
        with pytest.raises(SherlockValidationError, match="name"):
            create_collection(context, "   ")


class TestRenameDescription:
    def test_rename_keeps_identity(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        renamed = rename_collection(created, collection_id, "Financial Records")
        assert list_collections(renamed) == (collection_id,)
        assert get_collection(renamed, collection_id).name == "Financial Records"

    def test_update_description(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        updated = update_collection_description(created, collection_id, "Accounts.")
        assert get_collection(updated, collection_id).description == "Accounts."


class TestMembers:
    def test_add_claim_member(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        with_claim = create_claim(created, "The transfer occurred.")
        claim_id = with_claim.workspace.claims[0].claim_id
        updated = add_member(with_claim, collection_id, "claim", claim_id)
        members = get_collection(updated, collection_id).members
        assert any(m.kind.value == "claim" and m.reference == claim_id for m in members)

    def test_add_evidence_member(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        registered, evidence_id = _register(created, "doc A")
        updated = add_member(registered, collection_id, "evidence", evidence_id)
        members = get_collection(updated, collection_id).members
        assert any(m.kind.value == "evidence" and m.reference == evidence_id for m in members)

    def test_add_source_member(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Interview")
        collection_id = list_collections(created)[0]
        with_source = create_source(created, "Email")
        source_id = with_source.workspace.sources[0].source_id
        updated = add_member(with_source, collection_id, "source", source_id)
        members = get_collection(updated, collection_id).members
        assert any(m.kind.value == "source" and m.reference == source_id for m in members)

    def test_add_relationship_member(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        with_a = create_claim(created, "A.")
        with_b = create_claim(with_a, "B.")
        a_id = with_b.workspace.claims[0].claim_id
        b_id = with_b.workspace.claims[1].claim_id
        with_rel = create_relationship(
            with_b, "supports", "claim", a_id, "claim", b_id
        )
        rel_id = with_rel.workspace.relationships[0].relationship_id
        updated = add_member(with_rel, collection_id, "relationship", rel_id)
        members = get_collection(updated, collection_id).members
        assert any(
            m.kind.value == "relationship" and m.reference == rel_id for m in members
        )

    def test_unresolved_member_rejected(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        with pytest.raises(SherlockValidationError, match="does not resolve"):
            add_member(created, collection_id, "claim", "claim_" + "a" * 16)

    def test_remove_member(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        with_claim = create_claim(created, "The transfer occurred.")
        claim_id = with_claim.workspace.claims[0].claim_id
        added = add_member(with_claim, collection_id, "claim", claim_id)
        removed = remove_member(added, collection_id, "claim", claim_id)
        members = get_collection(removed, collection_id).members
        assert not any(
            m.kind.value == "claim" and m.reference == claim_id for m in members
        )


class TestLifecycle:
    def test_close_collection(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        closed = close_collection(created, collection_id)
        assert get_collection(closed, collection_id).status == CollectionStatus.CLOSED


class TestTimeline:
    def test_collection_events_recorded(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        with_claim = create_claim(created, "The transfer occurred.")
        claim_id = with_claim.workspace.claims[0].claim_id
        updated = add_member(with_claim, collection_id, "claim", claim_id)
        closed = close_collection(updated, collection_id)
        types = [e.event_type for e in list_events(closed)]
        assert TimelineEventType.COLLECTION_CREATED in types
        assert TimelineEventType.COLLECTION_MEMBER_ADDED in types
        assert TimelineEventType.COLLECTION_CLOSED in types


class TestValidation:
    def test_collection_member_missing_from_store(self, context: InvestigationContext) -> None:
        from sherlock.models import (
            CollectionMember,
            CollectionMemberKind,
            SherlockCollection,
            SherlockWorkspace,
        )

        collection_id = canonical_collection_id("Financial", context.workspace.workspace_id)
        missing = canonical_id("never stored")
        workspace = SherlockWorkspace(
            workspace_id=context.workspace.workspace_id,
            workspace_name=context.workspace.workspace_name,
            investigation_ids=context.workspace.investigation_ids,
            active_session_id=context.workspace.active_session_id,
            evidence_ids=context.workspace.evidence_ids,
            collections=(
                SherlockCollection(
                    collection_id=collection_id,
                    name="Financial",
                    members=(
                        CollectionMember(
                            kind=CollectionMemberKind.EVIDENCE, reference=missing
                        ),
                    ),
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
        assert "collection_evidence_missing_from_store" in codes

    def test_valid_collection_validates(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        with_claim = create_claim(created, "The transfer occurred.")
        claim_id = with_claim.workspace.claims[0].claim_id
        updated = add_member(with_claim, collection_id, "claim", claim_id)
        assert validate_investigation_context(updated).valid


class TestInspection:
    def test_inspect_collection(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        collection_id = list_collections(created)[0]
        assert "active" in inspect_collection(created, collection_id)

    def test_investigation_inspection_reports_collections(self, context: InvestigationContext) -> None:
        created = create_collection(context, "Financial")
        assert "1 collection(s)" in inspect_investigation(created)


class TestEndToEnd:
    def test_full_flow(self) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        context = create_collection(context, "Financial")
        collection_id = list_collections(context)[0]
        context, evidence_id = _register(context, "doc A")
        context = create_claim(context, "The transfer occurred.")
        claim_id = context.workspace.claims[0].claim_id
        context = create_finding(context, "The account was altered.")
        finding_id = context.workspace.findings[0].finding_id
        context = add_member(context, collection_id, "evidence", evidence_id)
        context = add_member(context, collection_id, "claim", claim_id)
        context = add_member(context, collection_id, "finding", finding_id)
        assert validate_investigation_context(context).valid
        context = close_collection(context, collection_id)
        assert get_collection(context, collection_id).status == CollectionStatus.CLOSED
        context = close_investigation(context)
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"


def _register(context: InvestigationContext, content: str) -> tuple[InvestigationContext, str]:
    return register_investigator_evidence(
        context, content=content, source_type="test", location=content
    ), canonical_id(content)
