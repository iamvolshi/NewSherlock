"""Integration tests: Sherlock evidence manifest.

These prove Sherlock can produce a complete, validated Evidence Manifest that
accurately represents every canonical ERIE evidence reference participating in
an investigation, without duplicating ERIE evidence semantics.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from erie.evidence import canonical_id

from sherlock import (
    attach_evidence_to_source,
    build_manifest,
    close_investigation,
    create_source,
    inspect_manifest,
    list_manifest_entries,
    list_sources,
    open_investigation,
    register_investigator_evidence,
    shutdown,
    start,
    validate_manifest,
)
from sherlock.exceptions import DuplicateEvidenceError
from sherlock.investigation import InvestigationContext, inspect_investigation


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


def _attach(context: InvestigationContext, source_name: str, evidence_id: str) -> InvestigationContext:
    source_id = next(
        s.source_id for s in context.workspace.sources if s.source_name == source_name
    )
    return attach_evidence_to_source(context, source_id, evidence_id)


class TestBuild:
    def test_empty_manifest(self, context: InvestigationContext) -> None:
        manifest = build_manifest(context)
        assert manifest.evidence_count == 0
        assert manifest.integrity is True
        assert manifest.entries == ()

    def test_reflects_registered_evidence(self, context: InvestigationContext) -> None:
        updated, evidence_id = _register(context, "doc A")
        manifest = build_manifest(updated)
        assert manifest.evidence_count == 1
        entry = manifest.entries[0]
        assert entry.evidence_id == evidence_id
        assert entry.registered is True
        assert entry.available is True
        assert manifest.integrity is True

    def test_multiple_evidence(self, context: InvestigationContext) -> None:
        updated, first = _register(context, "doc A")
        updated, second = _register(updated, "doc B")
        manifest = build_manifest(updated)
        assert manifest.evidence_count == 2
        assert {e.evidence_id for e in manifest.entries} == {first, second}


class TestSources:
    def test_manifest_reports_source_membership(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        registered, evidence_id = _register(created, "doc A")
        updated = _attach(registered, "Email", evidence_id)
        entry = list_manifest_entries(updated)[0]
        assert entry.evidence_id == evidence_id
        assert len(entry.source_ids) == 1
        assert entry.source_ids[0] in list_sources(updated)

    def test_shared_evidence_across_sources(self, context: InvestigationContext) -> None:
        created = create_source(create_source(context, "Email"), "Slack")
        registered, evidence_id = _register(created, "doc A")
        updated = _attach(_attach(registered, "Email", evidence_id), "Slack", evidence_id)
        manifest = build_manifest(updated)
        # shared evidence -> a single manifest entry listing both sources
        assert manifest.evidence_count == 1
        entry = manifest.entries[0]
        assert set(entry.source_ids) == {
            s.source_id for s in updated.workspace.sources
        }
        assert manifest.integrity is True


class TestIntegrity:
    def test_workspace_reference_missing_from_store(self, context: InvestigationContext) -> None:
        from sherlock.models import SherlockWorkspace

        missing = canonical_id("never stored")
        workspace = SherlockWorkspace(
            workspace_id=context.workspace.workspace_id,
            workspace_name=context.workspace.workspace_name,
            investigation_ids=context.workspace.investigation_ids,
            active_session_id=context.workspace.active_session_id,
            evidence_ids=(missing,),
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
        result = validate_manifest(broken)
        assert not result.valid
        codes = {issue.code for issue in result.issues}
        assert "workspace_reference_missing_from_store" in codes

    def test_orphaned_source_reference(self, context: InvestigationContext) -> None:
        from sherlock.models import SherlockSource, SherlockWorkspace

        source_id = "evidence_source_" + "a" * 16
        orphan = canonical_id("orphaned")
        workspace = SherlockWorkspace(
            workspace_id=context.workspace.workspace_id,
            workspace_name=context.workspace.workspace_name,
            investigation_ids=context.workspace.investigation_ids,
            active_session_id=context.workspace.active_session_id,
            evidence_ids=(),
            sources=(
                SherlockSource(
                    source_id=source_id, source_name="Ghost", evidence_ids=(orphan,)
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
        result = validate_manifest(broken)
        assert not result.valid
        codes = {issue.code for issue in result.issues}
        assert "source_reference_missing_from_workspace" in codes
        assert "source_reference_missing_from_store" in codes

    def test_valid_inventory_validates(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        registered, evidence_id = _register(created, "doc A")
        updated = _attach(registered, "Email", evidence_id)
        assert validate_manifest(updated).valid

    def test_duplicate_registration_surfaced(self, context: InvestigationContext) -> None:
        registered, _ = _register(context, "doc A")
        with pytest.raises(DuplicateEvidenceError, match="already registered"):
            _register(registered, "doc A")


class TestInspection:
    def test_inspect_manifest(self, context: InvestigationContext) -> None:
        updated, _ = _register(context, "doc A")
        assert "1 evidence reference(s)" in inspect_manifest(updated)

    def test_investigation_inspection_reports_manifest(self, context: InvestigationContext) -> None:
        updated, _ = _register(context, "doc A")
        assert "manifest entry/ies" in inspect_investigation(updated)


class TestEndToEnd:
    def test_full_flow(self) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        context = create_source(context, "Email")
        context = create_source(context, "Slack")
        context, first = _register(context, "doc A")
        context, second = _register(context, "doc B")
        context = _attach(context, "Email", first)
        context = _attach(context, "Slack", second)
        manifest = build_manifest(context)
        assert manifest.evidence_count == 2
        assert manifest.integrity is True
        assert validate_manifest(context).valid
        context = close_investigation(context)
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"
