"""Integration tests: Sherlock evidence sources.

These prove Sherlock can organize canonical ERIE evidence into investigator-
owned Evidence Sources while ERIE remains the authoritative owner of evidence.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from erie.evidence import canonical_id

from sherlock import (
    SherlockValidationError,
    attach_evidence_to_source,
    close_investigation,
    create_source,
    detach_evidence_from_source,
    get_source,
    inspect_source,
    list_sources,
    open_investigation,
    register_investigator_evidence,
    rename_source,
    shutdown,
    start,
    validate_investigation_context,
)
from sherlock.identity import canonical_source_id
from sherlock.investigation import InvestigationContext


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
    def test_creates_source(self, context: InvestigationContext) -> None:
        updated = create_source(context, "Email")
        assert list_sources(updated) == (canonical_source_id("Email", context.workspace.workspace_id),)
        assert updated.workspace.active_source_id == canonical_source_id(
            "Email", context.workspace.workspace_id
        )

    def test_deterministic_identity(self, context: InvestigationContext) -> None:
        first = create_source(context, "Email")
        second = create_source(context, "Email")
        assert get_source(first, list_sources(first)[0]).source_id == get_source(
            second, list_sources(second)[0]
        ).source_id

    def test_duplicate_name_rejected(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        with pytest.raises(SherlockValidationError, match="already exists"):
            create_source(created, "Email")

    def test_blank_name_rejected(self, context: InvestigationContext) -> None:
        with pytest.raises(SherlockValidationError, match="non-empty name"):
            create_source(context, "   ")


class TestRename:
    def test_rename_keeps_identity(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        source_id = list_sources(created)[0]
        renamed = rename_source(created, source_id, "Correspondence")
        assert list_sources(renamed) == (source_id,)
        assert get_source(renamed, source_id).source_name == "Correspondence"

    def test_rename_to_existing_rejected(self, context: InvestigationContext) -> None:
        created = create_source(create_source(context, "Email"), "Slack")
        email_id = canonical_source_id("Email", context.workspace.workspace_id)
        with pytest.raises(SherlockValidationError, match="already exists"):
            rename_source(created, email_id, "Slack")


class TestAttachDetach:
    def test_attach_evidence_to_source(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        source_id = list_sources(created)[0]
        registered, evidence_id = _register(created, "an email")
        updated = attach_evidence_to_source(registered, source_id, evidence_id)
        assert evidence_id in get_source(updated, source_id).evidence_ids

    def test_attach_requires_registered_evidence(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        source_id = list_sources(created)[0]
        with pytest.raises(SherlockValidationError, match="not registered"):
            attach_evidence_to_source(created, source_id, canonical_id("not stored"))

    def test_attach_duplicate_is_idempotent(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        source_id = list_sources(created)[0]
        registered, evidence_id = _register(created, "an email")
        once = attach_evidence_to_source(registered, source_id, evidence_id)
        twice = attach_evidence_to_source(once, source_id, evidence_id)
        assert get_source(twice, source_id).evidence_ids == (evidence_id,)

    def test_detach_evidence_from_source(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        source_id = list_sources(created)[0]
        registered, evidence_id = _register(created, "an email")
        attached = attach_evidence_to_source(registered, source_id, evidence_id)
        detached = detach_evidence_from_source(attached, source_id, evidence_id)
        assert evidence_id not in get_source(detached, source_id).evidence_ids


class TestInspect:
    def test_inspect_source_reports_evidence(self, context: InvestigationContext) -> None:
        created = create_source(context, "Email")
        source_id = list_sources(created)[0]
        registered, evidence_id = _register(created, "an email")
        updated = attach_evidence_to_source(registered, source_id, evidence_id)
        assert evidence_id in inspect_source(updated, source_id)

    def test_inspect_investigation_reports_sources(self, context: InvestigationContext) -> None:
        from sherlock.investigation import inspect_investigation

        updated = create_source(context, "Email")
        assert "1 source(s)" in inspect_investigation(updated)


class TestValidationFailures:
    def test_source_evidence_missing_from_store(self, context: InvestigationContext) -> None:
        from sherlock.models import SherlockSource, SherlockWorkspace

        source_id = canonical_source_id("Email", context.workspace.workspace_id)
        missing = canonical_id("never stored")
        workspace = SherlockWorkspace(
            workspace_id=context.workspace.workspace_id,
            workspace_name=context.workspace.workspace_name,
            investigation_ids=context.workspace.investigation_ids,
            active_session_id=context.workspace.active_session_id,
            evidence_ids=context.workspace.evidence_ids,
            sources=(
                SherlockSource(
                    source_id=source_id, source_name="Email", evidence_ids=(missing,)
                ),
            ),
            active_source_id=source_id,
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
        assert "source_evidence_missing_from_store" in codes


class TestEndToEnd:
    def test_full_flow(self) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        context = create_source(context, "Email")
        email_source = list_sources(context)[0]
        context, email_id = _register(context, "an email")
        context = attach_evidence_to_source(context, email_source, email_id)

        context = create_source(context, "Slack")
        slack_source = list_sources(context)[0]
        context, slack_id = _register(context, "a slack message")
        context = attach_evidence_to_source(context, slack_source, slack_id)

        assert email_id in get_source(context, email_source).evidence_ids
        assert slack_id in get_source(context, slack_source).evidence_ids
        assert validate_investigation_context(context).valid

        context = detach_evidence_from_source(context, slack_source, slack_id)
        assert slack_id not in get_source(context, slack_source).evidence_ids

        context = close_investigation(context)
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"
