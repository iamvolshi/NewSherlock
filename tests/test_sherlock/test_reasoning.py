"""Integration tests: Sherlock evidence-grounded reasoning through ERIE.

These prove a Sherlock investigation can accept an investigator question,
retrieve supporting evidence through ERIE, constrain that evidence to the
active investigation, resolve the corresponding ERIE-owned Evidence, submit it
through ERIE's concrete ReasoningEngine, and return the inference with explicit
canonical supporting references — without Sherlock implementing reasoning
semantics or silently modifying investigator-owned case state.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from sherlock import (
    SherlockValidationError,
    close_investigation,
    evidence_count,
    list_claims,
    list_events,
    list_findings,
    open_investigation,
    register_investigator_evidence,
    shutdown,
    start,
)
from sherlock.reasoning import (
    ReasoningResultView,
    ReasoningStatus,
    _archive_supported_result,
    _snippet_body,
    reason,
)


def _register(context, content: str):
    return register_investigator_evidence(
        context, content=content, source_type="test", location=content
    )


@pytest.fixture
def context():
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


def _evidence_context(context):
    context = _register(context, "The contract was signed on June 4.")
    context = _register(context, "The payment was issued on June 12.")
    return context


class TestBinding:
    def test_reasoning_engine_resolved_at_startup(self) -> None:
        binding = start("sherlock")
        assert binding.reasoning_engine is not None
        shutdown(binding)

    def test_reasoning_engine_available_in_context(self, context) -> None:
        assert context.reasoning_engine is not None


class TestReasoning:
    def test_successful_evidence_grounded_question(self, context) -> None:
        context = _evidence_context(context)
        view = reason(context, "contract")
        assert isinstance(view, ReasoningResultView)
        assert view.status == ReasoningStatus.SUCCESS
        assert view.question == "contract"
        assert view.result_count == 1
        assert len(view.evidence_ids) == 1
        assert view.evidence_ids[0].startswith("canonical_")
        assert "Grounded in evidence" in view.output
        assert view.claims

    def test_multiple_supporting_evidence(self, context) -> None:
        context = _evidence_context(context)
        view = reason(context, "June")
        assert view.status == ReasoningStatus.SUCCESS
        assert view.result_count == 2
        assert len(view.evidence_ids) == 2

    def test_empty_question_rejected(self, context) -> None:
        with pytest.raises(SherlockValidationError, match="question"):
            reason(context, "   ")

    def test_invalid_limit_rejected(self, context) -> None:
        with pytest.raises(SherlockValidationError, match="limit"):
            reason(context, "contract", limit=0)

    def test_zero_support_no_engine(self, context) -> None:
        context = _evidence_context(context)
        view = reason(context, "aircraft")
        assert view.status == ReasoningStatus.NO_SUPPORT
        assert view.output == ""
        assert view.evidence_ids == ()


class TestIsolation:
    def test_cross_investigation_exclusion(self) -> None:
        binding = start("sherlock")
        context_a = open_investigation(binding, "ws_a", "case-a")
        context_b = open_investigation(binding, "ws_b", "case-b")
        context_a = _register(context_a, "contract belongs to A")
        context_b = _register(context_b, "contract belongs to B")
        view = reason(context_a, "contract")
        assert view.status == ReasoningStatus.SUCCESS
        assert view.result_count == 1
        from sherlock import retrieve_evidence

        content = retrieve_evidence(context_a, view.evidence_ids[0]).content
        assert "A" in content
        close_investigation(context_a)
        close_investigation(context_b)
        shutdown(binding)

    def test_no_investigation_mutation(self, context) -> None:
        context = _evidence_context(context)
        evidence_before = evidence_count(context)
        claims_before = len(list_claims(context))
        findings_before = len(list_findings(context))
        events_before = len(list_events(context))
        reason(context, "contract")
        assert evidence_count(context) == evidence_before
        assert len(list_claims(context)) == claims_before
        assert len(list_findings(context)) == findings_before
        assert len(list_events(context)) == events_before

    def test_no_automatic_claims_or_findings(self, context) -> None:
        context = _evidence_context(context)
        reason(context, "contract")
        assert list_claims(context) == ()
        assert list_findings(context) == ()


class TestFailure:
    def test_erie_reasoning_failure_propagation(self, context) -> None:
        from erie.api.intelligence import ReasoningEngine

        from sherlock.investigation import _workspace_by_id

        class _BrokenEngine(ReasoningEngine):
            def infer(self, request):
                raise RuntimeError("inference exploded")

        context = _evidence_context(context)
        workspace = _workspace_by_id(context.application, context.workspace.workspace_id)
        broken = context.__class__(
            application=context.application,
            workspace=workspace,
            investigation=context.investigation,
            session=context.session,
            evidence_store=context.evidence_store,
            retriever=context.retriever,
            reasoning_engine=_BrokenEngine(),
        )
        with pytest.raises(SherlockValidationError, match="ERIE reasoning failed"):
            reason(broken, "contract")

    def test_missing_supporting_evidence_failure(self, context) -> None:
        from erie.api.evidence import EvidenceSet
        from erie.api.intelligence import (
            InferenceResult,
            ReasoningEngine,
        )

        from sherlock.investigation import _workspace_by_id

        class _DetachedEngine(ReasoningEngine):
            def infer(self, request):
                return InferenceResult(
                    output="detached",
                    evidence=EvidenceSet(items=()),
                    claims=(),
                )

        context = _evidence_context(context)
        workspace = _workspace_by_id(context.application, context.workspace.workspace_id)
        broken = context.__class__(
            application=context.application,
            workspace=workspace,
            investigation=context.investigation,
            session=context.session,
            evidence_store=context.evidence_store,
            retriever=context.retriever,
            reasoning_engine=_DetachedEngine(),
        )
        with pytest.raises(SherlockValidationError, match="not grounded"):
            reason(broken, "contract")


class TestDurableRestart:
    def test_reasoning_across_process_boundary(self, tmp_path) -> None:
        repo_path = str(tmp_path / "repo.json")
        store_path = str(tmp_path / "store.json")

        writer = (
            "import sys\n"
            "from sherlock import (\n"
            "    open_investigation, register_investigator_evidence, shutdown, start,\n"
            ")\n"
            "from sherlock.persistence import save\n"
            "from sherlock.repository import FileSherlockRepository\n"
            "repo_path, store_path = sys.argv[1], sys.argv[2]\n"
            "binding = start('Sherlock', evidence_store_path=store_path)\n"
            "ctx = open_investigation(binding, 'default', 'case-001')\n"
            "ctx = register_investigator_evidence(ctx, content='The contract was signed on June 4.', source_type='test', location='x')\n"
            "ctx = register_investigator_evidence(ctx, content='The payment was issued on June 12.', source_type='test', location='y')\n"
            "save(ctx, FileSherlockRepository(repo_path))\n"
            "shutdown(binding)\n"
            "print('saved')\n"
        )
        reader = (
            "import sys\n"
            "from sherlock import shutdown, start\n"
            "from sherlock.persistence import load\n"
            "from sherlock.repository import FileSherlockRepository\n"
            "from sherlock.lifecycle import create_identity\n"
            "from sherlock.reasoning import reason, ReasoningStatus\n"
            "repo_path, store_path = sys.argv[1], sys.argv[2]\n"
            "binding = start('Sherlock', evidence_store_path=store_path)\n"
            "ctx = load(create_identity('Sherlock'),\n"
            "          repository=FileSherlockRepository(repo_path),\n"
            "          evidence_store=binding.evidence_store,\n"
            "          retriever=binding.retriever,\n"
            "          reasoning_engine=binding.reasoning_engine)\n"
            "view = reason(ctx, 'contract')\n"
            "assert view.status == ReasoningStatus.SUCCESS, view\n"
            "assert view.result_count == 1, view\n"
            "assert len(view.evidence_ids) == 1\n"
            "assert reason(ctx, 'aircraft').status == ReasoningStatus.NO_SUPPORT\n"
            "print('grounded', view.evidence_ids[0])\n"
            "shutdown(binding)\n"
        )

        writer_result = subprocess.run(
            [sys.executable, "-c", writer, repo_path, store_path],
            capture_output=True,
            text=True,
        )
        assert writer_result.returncode == 0, writer_result.stderr
        reader_result = subprocess.run(
            [sys.executable, "-c", reader, repo_path, store_path],
            capture_output=True,
            text=True,
        )
        assert reader_result.returncode == 0, reader_result.stderr
        assert "grounded canonical_" in reader_result.stdout


class TestArchiveFallbackSnippets:
    _HEADER = "SHERLOCK extracted archive evidence"

    @staticmethod
    def _archive_content(archive_name: str, entry: str, inner: str) -> str:
        return (
            f"{TestArchiveFallbackSnippets._HEADER}\n"
            "Evidence type: conversation export / uploaded archive text\n"
            f"Archive: {archive_name}\n"
            f"Archive entry: {entry}\n\n"
            f"{inner}"
        )

    def test_inner_passage_surfaced_not_wrapper(self, context) -> None:
        content = self._archive_content(
            "sherlock-ship-gate-20260831.zip",
            "evidence/ship-gate-note.txt",
            "phrase: brass lamp at harbor seven\nrun_id: 20260831t133705z\n",
        )
        context = _register(context, content)
        view = _archive_supported_result(
            context, "What is the SHERLOCK ship gate phrase?", limit=10
        )
        assert view is not None
        assert view.status == ReasoningStatus.SUCCESS
        assert view.evidence_ids
        assert "brass lamp at harbor seven" in view.output.lower()

    def test_inner_passage_surfaced_generic(self, context) -> None:
        content = self._archive_content(
            "mission-dossier.zip",
            "evidence/note.txt",
            "the mission code is zulu-alpha-bravo\n",
        )
        context = _register(context, content)
        view = _archive_supported_result(
            context, "What is the SHERLOCK mission code?", limit=10
        )
        assert view is not None
        assert view.status == ReasoningStatus.SUCCESS
        assert view.evidence_ids
        assert "zulu-alpha-bravo" in view.output.lower()

    def test_snippet_body_strips_wrapper_header(self) -> None:
        text = (
            "SHERLOCK extracted archive evidence\n"
            "Archive: foo.zip\n"
            "Archive entry: evidence/n.txt\n\n"
            "inner passage text\n"
        )
        assert _snippet_body(text) == "inner passage text\n"

    def test_snippet_body_leaves_plain_text_unchanged(self) -> None:
        text = "plain evidence text\nsecond line\n"
        assert _snippet_body(text) == text

    def test_refusal_when_no_archive_evidence(self, context) -> None:
        context = _register(context, "The contract was signed on June 4.")
        view = _archive_supported_result(context, "aircraft", limit=10)
        assert view is None


class TestGeminiFallbackSnippets:
    """Regression tests for the Gemini fallback snippet fix (OCME-114/118).

    These tests verify that the `_snippet_body` helper and the
    `_archive_supported_result` / `_sentence_snippets` interaction does not
    let wrapper metadata lines consume the snippet budget before the inner
    passage containing the answer phrase.
    """

    _HEADER = "SHERLOCK extracted archive evidence"

    @staticmethod
    def _archive_content(archive_name: str, entry: str, inner: str) -> str:
        return (
            f"{'SHERLOCK extracted archive evidence'}\n"
            "Evidence type: conversation export / uploaded archive text\n"
            f"Archive: {archive_name}\n"
            f"Archive entry: {entry}\n\n"
            f"{inner}"
        )

    def test_inner_passage_surfaced_not_wrapper(self, context) -> None:
        """Regression: snippet budget must not be stolen by wrapper lines."""
        content = self._archive_content(
            "sherlock-ship-gate-20260831.zip",
            "evidence/ship-gate-note.txt",
            "phrase: brass lamp at harbor seven\nrun_id: 20260831t133705z\n",
        )
        context = _register(context, content)
        view = _archive_supported_result(
            context, "What is the SHERLOCK ship gate phrase?", limit=10
        )
        assert view is not None
        assert view.status == ReasoningStatus.SUCCESS
        assert view.evidence_ids
        assert "brass lamp at harbor seven" in view.output.lower()

    def test_inner_passage_surfaced_generic(self, context) -> None:
        """Generic: different phrase / question, same wrapper-budget issue."""
        content = self._archive_content(
            "mission-dossier.zip",
            "evidence/note.txt",
            "the mission code is zulu-alpha-bravo\n",
        )
        context = _register(context, content)
        view = _archive_supported_result(
            context, "What is the SHERLOCK mission code?", limit=10
        )
        assert view is not None
        assert view.status == ReasoningStatus.SUCCESS
        assert "zulu-alpha-bravo" in view.output.lower()

    def test_snippet_body_strips_wrapper_header(self) -> None:
        text = (
            "SHERLOCK extracted archive evidence\n"
            "Archive: foo.zip\n"
            "Archive entry: evidence/n.txt\n\n"
            "inner passage text\n"
        )
        assert _snippet_body(text) == "inner passage text\n"

    def test_snippet_body_leaves_plain_text_unchanged(self) -> None:
        text = "plain evidence text\nsecond line\n"
        assert _snippet_body(text) == text

    def test_refusal_when_no_archive_evidence(self, context) -> None:
        context = _register(context, "The contract was signed on June 4.")
        view = _archive_supported_result(context, "aircraft", limit=10)
        assert view is None


class TestDirectTextFallback:
    """Directly uploaded readable text must be eligible for the fallback."""

    def test_direct_text_supports_matching_question(self, context) -> None:
        context = _register(context, "The harbor lamp was made of copper.")
        view = _archive_supported_result(
            context, "What was the harbor lamp made of?", limit=10
        )
        assert view is not None
        assert view.status == ReasoningStatus.SUCCESS
        assert view.evidence_ids
        assert "copper" in view.output.lower()
        assert "harbor lamp was made of copper" in view.output.lower()

    def test_direct_text_unrelated_question_remains_unsupported(
        self, context
    ) -> None:
        context = _register(context, "The harbor lamp was made of copper.")
        view = _archive_supported_result(context, "aircraft", limit=10)
        assert view is None
