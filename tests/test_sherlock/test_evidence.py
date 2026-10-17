"""Integration tests: Sherlock evidence store backed by a real ERIE EvidenceStore.

These prove Sherlock coordinates a real ERIE Evidence Store (resolved through
the container) while its workspace remains a validated application view of
canonical ERIE evidence identities.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime

import pytest
from erie.api.evidence import Evidence, EvidenceReference
from erie.evidence import canonical_id, source_id

from sherlock import (
    SherlockValidationError,
    close_investigation,
    evidence_count,
    inspect_evidence,
    list_evidence,
    open_investigation,
    register_evidence,
    register_investigator_evidence,
    remove_evidence,
    retrieve_evidence,
    shutdown,
    start,
    validate_investigation_context,
)
from sherlock.exceptions import DuplicateEvidenceError, UnknownEvidenceError
from sherlock.investigation import InvestigationContext, evidence_canonical_id


def _evidence(content: str) -> Evidence:
    return Evidence(
        content=content,
        reference=EvidenceReference(
            source_id=source_id("test", content),
            location=content,
            acquired_at=datetime(1970, 1, 1),
        ),
    )


@pytest.fixture
def context() -> Iterator[InvestigationContext]:
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


class TestRegister:
    def test_registers_evidence_to_store(self, context: InvestigationContext) -> None:
        evidence = _evidence("doc A")
        updated = register_evidence(context, evidence)
        assert evidence_count(updated) == 1
        assert retrieve_evidence(updated, evidence_canonical_id(evidence)).content == "doc A"

    def test_workspace_references_canonical_id(self, context: InvestigationContext) -> None:
        evidence = _evidence("doc A")
        updated = register_evidence(context, evidence)
        expected = canonical_id("doc A")
        assert list_evidence(updated) == (expected,)

    def test_workspace_and_store_synchronized(self, context: InvestigationContext) -> None:
        updated = register_evidence(context, _evidence("doc A"))
        assert validate_investigation_context(updated).valid

    def test_duplicate_registration_rejected(self, context: InvestigationContext) -> None:
        updated = register_evidence(context, _evidence("doc A"))
        with pytest.raises(DuplicateEvidenceError, match="already registered"):
            register_evidence(updated, _evidence("doc A"))

    def test_keeps_deterministic_order(self, context: InvestigationContext) -> None:
        updated = register_evidence(context, _evidence("b"))
        updated = register_evidence(updated, _evidence("a"))
        assert list_evidence(updated) == tuple(sorted((canonical_id("a"), canonical_id("b"))))

    def test_rejects_none(self) -> None:
        with pytest.raises(SherlockValidationError, match="None context"):
            register_evidence(None, _evidence("doc A"))


class TestRetrieve:
    def test_retrieves_stored_evidence(self, context: InvestigationContext) -> None:
        evidence = _evidence("doc A")
        updated = register_evidence(context, evidence)
        retrieved = retrieve_evidence(updated, evidence_canonical_id(evidence))
        assert isinstance(retrieved, Evidence)
        assert retrieved.content == "doc A"

    def test_retrieve_unknown_raises(self, context: InvestigationContext) -> None:
        with pytest.raises(UnknownEvidenceError, match="not present"):
            retrieve_evidence(context, canonical_id("never stored"))


class TestRemove:
    def test_removes_workspace_reference(self, context: InvestigationContext) -> None:
        evidence = _evidence("doc A")
        evidence_id = evidence_canonical_id(evidence)
        registered = register_evidence(context, evidence)
        removed = remove_evidence(registered, evidence_id)
        assert evidence_id not in list_evidence(removed)
        assert evidence_count(removed) == 0

    def test_store_retains_record_after_remove(self, context: InvestigationContext) -> None:
        evidence = _evidence("doc A")
        evidence_id = evidence_canonical_id(evidence)
        registered = register_evidence(context, evidence)
        removed = remove_evidence(registered, evidence_id)
        assert retrieve_evidence(removed, evidence_id).content == "doc A"

    def test_removed_evidence_no_longer_referenced(self, context: InvestigationContext) -> None:
        evidence = _evidence("doc A")
        removed = remove_evidence(register_evidence(context, evidence), evidence_canonical_id(evidence))
        assert validate_investigation_context(removed).valid

    def test_remove_absent_is_idempotent(self, context: InvestigationContext) -> None:
        removed = remove_evidence(context, canonical_id("absent"))
        assert remove_evidence(removed, canonical_id("absent")) == removed


class TestInspect:
    def test_inspect_empty(self, context: InvestigationContext) -> None:
        assert "no evidence" in inspect_evidence(context)

    def test_inspect_reports_store_count(self, context: InvestigationContext) -> None:
        updated = register_evidence(context, _evidence("doc A"))
        assert "1 record" in inspect_evidence(updated)


class TestValidationFailures:
    def test_workspace_reference_missing_from_store(self, context: InvestigationContext) -> None:
        from sherlock.models import SherlockWorkspace

        workspace = SherlockWorkspace(
            workspace_id=context.workspace.workspace_id,
            workspace_name=context.workspace.workspace_name,
            investigation_ids=context.workspace.investigation_ids,
            active_session_id=context.workspace.active_session_id,
            evidence_ids=(canonical_id("not stored"),),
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
        assert "evidence_missing_from_store" in codes


class TestInvestigatorRegistration:
    def test_registers_content_as_evidence(self, context: InvestigationContext) -> None:
        updated = register_investigator_evidence(
            context, content="a bank statement", source_type="document", location="stmt/001"
        )
        assert evidence_count(updated) == 1
        expected = canonical_id("a bank statement")
        assert list_evidence(updated) == (expected,)

    def test_stores_and_retrieves(self, context: InvestigationContext) -> None:
        updated = register_investigator_evidence(
            context, content="a ledger excerpt", source_type="document", location="ledger/001"
        )
        evidence = retrieve_evidence(updated, canonical_id("a ledger excerpt"))
        assert evidence.content == "a ledger excerpt"

    def test_canonical_identity_matches_erie_construction(self, context: InvestigationContext) -> None:
        updated = register_investigator_evidence(
            context, content="same content", source_type="document", location="x"
        )
        assert list_evidence(updated) == (canonical_id("same content"),)

    def test_duplicate_content_rejected(self, context: InvestigationContext) -> None:
        updated = register_investigator_evidence(
            context, content="dup content", source_type="document", location="a"
        )
        with pytest.raises(DuplicateEvidenceError, match="already registered"):
            register_investigator_evidence(
                updated, content="dup content", source_type="document", location="b"
            )

    def test_workspace_and_store_synchronized(self, context: InvestigationContext) -> None:
        updated = register_investigator_evidence(
            context, content="sync content", source_type="document", location="x"
        )
        assert validate_investigation_context(updated).valid

    def test_rejects_blank_content(self, context: InvestigationContext) -> None:
        with pytest.raises(SherlockValidationError, match="content"):
            register_investigator_evidence(
                context, content="   ", source_type="document", location="x"
            )

    def test_rejects_blank_source(self, context: InvestigationContext) -> None:
        with pytest.raises(SherlockValidationError, match="source"):
            register_investigator_evidence(
                context, content="content", source_type="   ", location="x"
            )


class TestEndToEnd:
    def test_full_flow(self) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        first = _evidence("doc A")
        second = _evidence("doc B")
        context = register_evidence(context, first)
        context = register_evidence(context, second)
        assert list_evidence(context) == tuple(
            sorted((evidence_canonical_id(first), evidence_canonical_id(second)))
        )
        assert retrieve_evidence(context, evidence_canonical_id(first)).content == "doc A"
        context = remove_evidence(context, evidence_canonical_id(first))
        assert list_evidence(context) == (evidence_canonical_id(second),)
        assert validate_investigation_context(context).valid
        context = close_investigation(context)
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"
