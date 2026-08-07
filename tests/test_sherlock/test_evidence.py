"""Integration tests: Sherlock evidence workspace backed by canonical ERIE evidence identities.

These prove Sherlock can maintain a validated collection of ERIE evidence
references inside an investigation without duplicating ERIE evidence semantics.
"""

from __future__ import annotations

import pytest
from erie.evidence.identity import artifact_id, canonical_id, content_fingerprint

from sherlock import (
    SherlockValidationError,
    attach_evidence,
    close_investigation,
    detach_evidence,
    evidence_count,
    inspect_evidence,
    list_evidence,
    open_investigation,
    shutdown,
    start,
)


@pytest.fixture
def context():
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


def _canonical(descriptor: str) -> str:
    return canonical_id(descriptor)


def _artifact(descriptor: str) -> str:
    source = "source_" + "e" * 16
    return artifact_id(source, content_fingerprint(descriptor))


class TestAttach:
    def test_attach_evidence(self, context) -> None:
        evidence_id = _canonical("doc A")
        updated = attach_evidence(context, evidence_id)
        assert evidence_id in list_evidence(updated)
        assert evidence_count(updated) == 1

    def test_attach_is_idempotent_on_duplicate(self, context) -> None:
        evidence_id = _canonical("doc A")
        once = attach_evidence(context, evidence_id)
        twice = attach_evidence(once, evidence_id)
        assert list_evidence(twice) == (evidence_id,)
        assert evidence_count(twice) == 1

    def test_attach_accepts_artifact_identity(self, context) -> None:
        evidence_id = _artifact("doc B")
        updated = attach_evidence(context, evidence_id)
        assert evidence_id in list_evidence(updated)

    def test_attach_keeps_deterministic_order(self, context) -> None:
        second = _canonical("b")
        first = _canonical("a")
        updated = attach_evidence(attach_evidence(context, second), first)
        assert list_evidence(updated) == tuple(sorted((first, second)))

    def test_attach_rejects_invalid_identity(self, context) -> None:
        with pytest.raises(SherlockValidationError, match="evidence identity"):
            attach_evidence(context, "evidence_001")

    def test_attach_rejects_source_identity(self, context) -> None:
        with pytest.raises(SherlockValidationError, match="evidence identity"):
            attach_evidence(context, "source_" + "f" * 16)

    def test_attach_rejects_none(self) -> None:
        with pytest.raises(SherlockValidationError, match="None context"):
            attach_evidence(None, _canonical("doc A"))


class TestDetach:
    def test_detach_evidence(self, context) -> None:
        evidence_id = _canonical("doc A")
        attached = attach_evidence(context, evidence_id)
        detached = detach_evidence(attached, evidence_id)
        assert evidence_id not in list_evidence(detached)
        assert evidence_count(detached) == 0

    def test_detach_absent_is_idempotent(self, context) -> None:
        evidence_id = _canonical("doc A")
        updated = detach_evidence(context, evidence_id)
        assert detach_evidence(updated, evidence_id) == updated


class TestInspect:
    def test_inspect_empty(self, context) -> None:
        assert "no evidence" in inspect_evidence(context)

    def test_inspect_lists_references(self, context) -> None:
        evidence_id = _canonical("doc A")
        updated = attach_evidence(context, evidence_id)
        assert evidence_id in inspect_evidence(updated)


class TestWorkspaceLifecycle:
    def test_workspace_preserves_investigation_context(self, context) -> None:
        evidence_id = _canonical("doc A")
        updated = attach_evidence(context, evidence_id)
        assert updated.workspace.investigation_ids == context.workspace.investigation_ids
        assert updated.workspace.active_session_id == context.workspace.active_session_id

    def test_workspace_remains_immutable(self, context) -> None:
        evidence_id = _canonical("doc A")
        updated = attach_evidence(context, evidence_id)
        with pytest.raises(AttributeError):
            updated.workspace.evidence_ids = ()  # type: ignore[misc]


class TestValidation:
    def test_workspace_validates_with_evidence(self, context) -> None:
        evidence_id = _canonical("doc A")
        updated = attach_evidence(context, evidence_id)
        from sherlock.investigation import validate_investigation_context

        assert validate_investigation_context(updated).valid

    def test_invalid_evidence_rejected_by_workspace_validation(self, context) -> None:
        from sherlock.models import SherlockWorkspace
        from sherlock.validation import validate_sherlock_workspace

        workspace = SherlockWorkspace(
            workspace_id=context.workspace.workspace_id,
            workspace_name=context.workspace.workspace_name,
            investigation_ids=context.workspace.investigation_ids,
            active_session_id=context.workspace.active_session_id,
            evidence_ids=("evidence_001",),
        )
        result = validate_sherlock_workspace(workspace)
        assert not result.valid
        codes = {issue.code for issue in result.issues}
        assert "invalid_evidence_reference" in codes

    def test_duplicate_evidence_rejected_by_workspace_validation(self, context) -> None:
        from sherlock.models import SherlockWorkspace
        from sherlock.validation import validate_sherlock_workspace

        evidence_id = _canonical("doc A")
        workspace = SherlockWorkspace(
            workspace_id=context.workspace.workspace_id,
            workspace_name=context.workspace.workspace_name,
            investigation_ids=context.workspace.investigation_ids,
            active_session_id=context.workspace.active_session_id,
            evidence_ids=(evidence_id, evidence_id),
        )
        result = validate_sherlock_workspace(workspace)
        assert not result.valid
        codes = {issue.code for issue in result.issues}
        assert "duplicate_evidence_reference" in codes


class TestEndToEnd:
    def test_full_flow(self) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        first = _canonical("doc A")
        second = _canonical("doc B")
        context = attach_evidence(context, first)
        context = attach_evidence(context, second)
        assert list_evidence(context) == tuple(sorted((first, second)))
        context = detach_evidence(context, first)
        assert list_evidence(context) == (second,)
        context = close_investigation(context)
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"
