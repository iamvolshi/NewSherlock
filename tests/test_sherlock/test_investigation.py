"""Integration tests: Sherlock investigation contexts backed by ERIE.

These prove Sherlock can open, inspect, validate, and close an investigation
context using ERIE's investigation and session lifecycle.
"""

from __future__ import annotations

import pytest
from erie.session.identity import canonical_session_id
from erie.session.models import SessionState

from sherlock import (
    InvestigationContext,
    SherlockBinding,
    close_investigation,
    inspect_investigation,
    open_investigation,
    shutdown,
    start,
    validate_investigation_context,
)
from sherlock.exceptions import SherlockValidationError
from sherlock.models import SherlockApplication, SherlockWorkspace


@pytest.fixture
def binding() -> SherlockBinding:
    return start("sherlock")


class TestOpenInvestigation:
    def test_returns_context(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        assert isinstance(context, InvestigationContext)
        assert isinstance(context.application, SherlockApplication)
        assert isinstance(context.workspace, SherlockWorkspace)

    def test_creates_erie_investigation(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        assert context.investigation.canonical_id.startswith("investigation_")

    def test_creates_erie_session(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        assert context.session.session_id.startswith("session_")
        assert context.session.state == SessionState.ACTIVE

    def test_session_belongs_to_investigation(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        assert context.session.investigation_canonical_id == (
            context.investigation.canonical_id
        )

    def test_workspace_references_investigation(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        assert context.investigation.canonical_id in context.workspace.investigation_ids

    def test_workspace_references_active_session(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        assert context.workspace.active_session_id == context.session.session_id

    def test_deterministic_identity(self, binding: SherlockBinding) -> None:
        first = open_investigation(binding, "default", "case-001")
        second = open_investigation(binding, "default", "case-001")
        assert first.investigation.canonical_id == second.investigation.canonical_id
        assert first.session.session_id == second.session.session_id

    def test_session_id_matches_deterministic(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        expected = canonical_session_id(context.investigation.investigation_id)
        assert context.session.session_id == expected

    def test_context_validates(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        assert validate_investigation_context(context).valid

    def test_inspect_reports_open(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        assert "active" in inspect_investigation(context)

    def test_rejects_not_running(self) -> None:
        stopped = shutdown(start("sherlock"))
        with pytest.raises(SherlockValidationError, match="started"):
            open_investigation(stopped, "default", "case-001")

    def test_rejects_blank_investigation_name(self, binding: SherlockBinding) -> None:
        with pytest.raises(SherlockValidationError, match="investigation name"):
            open_investigation(binding, "default", "   ")


class TestCloseInvestigation:
    def test_returns_closed_context(self, binding: SherlockBinding) -> None:
        context = close_investigation(
            open_investigation(binding, "default", "case-001")
        )
        assert isinstance(context, InvestigationContext)
        assert context.session.state == SessionState.COMPLETED

    def test_active_session_cleared(self, binding: SherlockBinding) -> None:
        context = close_investigation(
            open_investigation(binding, "default", "case-001")
        )
        assert context.workspace.active_session_id == ""

    def test_investigation_identity_preserved(self, binding: SherlockBinding) -> None:
        opened = open_investigation(binding, "default", "case-001")
        closed = close_investigation(opened)
        assert (
            closed.investigation.canonical_id == opened.investigation.canonical_id
        )
        assert (
            closed.workspace.investigation_ids == opened.workspace.investigation_ids
        )

    def test_closed_context_validates(self, binding: SherlockBinding) -> None:
        closed = close_investigation(
            open_investigation(binding, "default", "case-001")
        )
        assert validate_investigation_context(closed).valid

    def test_close_is_idempotent(self, binding: SherlockBinding) -> None:
        closed = close_investigation(
            open_investigation(binding, "default", "case-001")
        )
        assert close_investigation(closed) is closed


class TestInvalidRelationships:
    def test_rejects_session_for_other_investigation(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        other = open_investigation(binding, "other", "case-002")
        broken = InvestigationContext(
            application=context.application,
            workspace=context.workspace,
            investigation=context.investigation,
            session=other.session,
            evidence_store=context.evidence_store,
            retriever=context.retriever,
        reasoning_engine=context.reasoning_engine,
        )
        result = validate_investigation_context(broken)
        assert not result.valid
        codes = {issue.code for issue in result.issues}
        assert "session_investigation_mismatch" in codes

    def test_rejects_missing_investigation_reference(self, binding: SherlockBinding) -> None:
        context = open_investigation(binding, "default", "case-001")
        workspace = _without_investigations(context.workspace)
        application = _replace_workspace(context.application, workspace)
        broken = InvestigationContext(
            application=application,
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
        assert "investigation_not_referenced" in codes


class TestFullPath:
    def test_start_open_close_shutdown(self) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        assert validate_investigation_context(context).valid
        closed = close_investigation(context)
        assert validate_investigation_context(closed).valid
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"


def _without_investigations(workspace: SherlockWorkspace) -> SherlockWorkspace:
    return SherlockWorkspace(
        workspace_id=workspace.workspace_id,
        workspace_name=workspace.workspace_name,
        investigation_ids=(),
        active_session_id=workspace.active_session_id,
        metadata=dict(workspace.metadata),
    )


def _replace_workspace(
    application: SherlockApplication, workspace: SherlockWorkspace
) -> SherlockApplication:
    workspaces = tuple(
        workspace if candidate.workspace_id == workspace.workspace_id else candidate
        for candidate in application.workspaces
    )
    rebuilt = SherlockApplication(
        application_id=application.application_id,
        application_name=application.application_name,
        platform_id=application.platform_id,
        host_id=application.host_id,
        runtime_id=application.runtime_id,
        configuration=application.configuration,
        workspaces=workspaces,
        profile=application.profile,
        metadata=dict(application.metadata),
    )
    from sherlock.lifecycle import derive_summary

    return SherlockApplication(
        application_id=rebuilt.application_id,
        application_name=rebuilt.application_name,
        platform_id=rebuilt.platform_id,
        host_id=rebuilt.host_id,
        runtime_id=rebuilt.runtime_id,
        configuration=rebuilt.configuration,
        workspaces=rebuilt.workspaces,
        profile=rebuilt.profile,
        summary=derive_summary(rebuilt),
        metadata=dict(rebuilt.metadata),
    )
