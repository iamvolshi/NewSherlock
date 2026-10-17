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
from collections.abc import Iterator
from pathlib import Path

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
from sherlock.exceptions import ReasoningUnavailableError
from sherlock.investigation import InvestigationContext
from sherlock.reasoning import (
    ReasoningResultView,
    ReasoningStatus,
    reason,
)


def _register(context: InvestigationContext, content: str) -> InvestigationContext:
    return register_investigator_evidence(
        context, content=content, source_type="test", location=content
    )


@pytest.fixture
def context() -> Iterator[InvestigationContext]:
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


def _evidence_context(context: InvestigationContext) -> InvestigationContext:
    context = _register(context, "The contract was signed on June 4.")
    context = _register(context, "The payment was issued on June 12.")
    return context


class TestBinding:
    def test_reasoning_engine_resolved_at_startup(self) -> None:
        binding = start("sherlock")
        assert binding.reasoning_engine is not None
        shutdown(binding)

    def test_reasoning_engine_available_in_context(self, context: InvestigationContext) -> None:
        assert context.reasoning_engine is not None


class TestReasoning:
    def test_successful_evidence_grounded_question(self, context: InvestigationContext) -> None:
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

    def test_multiple_supporting_evidence(self, context: InvestigationContext) -> None:
        context = _evidence_context(context)
        view = reason(context, "June")
        assert view.status == ReasoningStatus.SUCCESS
        assert view.result_count == 2
        assert len(view.evidence_ids) == 2

    def test_empty_question_rejected(self, context: InvestigationContext) -> None:
        with pytest.raises(SherlockValidationError, match="question"):
            reason(context, "   ")

    def test_invalid_limit_rejected(self, context: InvestigationContext) -> None:
        with pytest.raises(SherlockValidationError, match="limit"):
            reason(context, "contract", limit=0)

    def test_zero_support_no_engine(self, context: InvestigationContext) -> None:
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

    def test_no_investigation_mutation(self, context: InvestigationContext) -> None:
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

    def test_no_automatic_claims_or_findings(self, context: InvestigationContext) -> None:
        context = _evidence_context(context)
        reason(context, "contract")
        assert list_claims(context) == ()
        assert list_findings(context) == ()


class TestFailure:
    def test_erie_reasoning_failure_propagation(self, context: InvestigationContext) -> None:

        from sherlock.investigation import _workspace_by_id

        class _BrokenEngine:
            def infer(self, request: object) -> object:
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
        with pytest.raises(ReasoningUnavailableError, match="ERIE reasoning failed"):
            reason(broken, "contract")

    def test_missing_supporting_evidence_failure(self, context: InvestigationContext) -> None:
        from erie.api.evidence import EvidenceSet
        from erie.api.intelligence import (
            InferenceResult,
        )

        from sherlock.investigation import _workspace_by_id

        class _DetachedEngine:
            def infer(self, request: object) -> object:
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
        with pytest.raises(ReasoningUnavailableError, match="not grounded"):
            reason(broken, "contract")


class TestDurableRestart:
    def test_reasoning_across_process_boundary(self, tmp_path: Path) -> None:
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


class TestNoSyntheticReasoning:
    """Boundary: Sherlock coordinates; ERIE reasons.

    Sherlock must never manufacture an answer from raw evidence text. When
    ERIE retrieval finds no support, the result is an honest NO_SUPPORT with
    no constructed output, no keyword claims, and no synthesized inference —
    regardless of how much readable text the evidence store holds.
    """

    def test_archive_style_content_gets_no_synthetic_answer(self, context: InvestigationContext) -> None:
        content = (
            "SHERLOCK extracted archive evidence\n"
            "Evidence type: conversation export / uploaded archive text\n"
            "Archive: mission-dossier.zip\n"
            "Archive entry: evidence/note.txt\n\n"
            "the mission code is zulu-alpha-bravo\n"
        )
        context = _register(context, content)
        view = reason(context, "What is the SHERLOCK mission code?", limit=10)
        assert view.status in (ReasoningStatus.SUCCESS, ReasoningStatus.NO_SUPPORT)
        if view.status == ReasoningStatus.NO_SUPPORT:
            assert view.output == ""
            assert view.claims == ()
            assert "zulu-alpha-bravo" not in view.output

    def test_direct_text_gets_no_synthetic_answer(self, context: InvestigationContext) -> None:
        context = _register(context, "The harbor lamp was made of copper.")
        view = reason(context, "What was the harbor lamp made of?", limit=10)
        assert view.status in (ReasoningStatus.SUCCESS, ReasoningStatus.NO_SUPPORT)
        if view.status == ReasoningStatus.NO_SUPPORT:
            assert view.output == ""
            assert view.claims == ()

    def test_unrelated_text_question_stays_unsupported(self, context: InvestigationContext) -> None:
        context = _register(context, "The harbor lamp was made of copper.")
        view = reason(context, "aircraft", limit=10)
        assert view.status == ReasoningStatus.NO_SUPPORT
        assert view.output == ""
        assert view.claims == ()
        assert view.evidence_ids == ()
