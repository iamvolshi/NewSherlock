"""Integration tests: Sherlock retrieval through ERIE.

These prove a Sherlock investigation can submit an investigator query through
ERIE's concrete Retriever, receive deterministic ERIE-owned retrieval results,
constrain those results to the active investigation's Evidence Manifest, and
perform the same retrieval after durable restart without implementing retrieval
semantics locally.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from erie.api.retrieval import Retriever

from sherlock import (
    ReasoningUnavailableError,
    SherlockValidationError,
    close_investigation,
    evidence_count,
    list_claims,
    list_events,
    list_findings,
    list_sources,
    open_investigation,
    register_investigator_evidence,
    shutdown,
    start,
)
from sherlock.investigation import InvestigationContext
from sherlock.retrieval import RetrievalResultView, retrieve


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


class TestBinding:
    def test_retriever_resolved_at_startup(self) -> None:
        binding = start("sherlock")
        assert binding.retriever is not None
        shutdown(binding)

    def test_retriever_available_in_context(self, context: InvestigationContext) -> None:
        assert context.retriever is not None
        assert isinstance(context.retriever, Retriever)


class TestQuery:
    def test_one_matching_result(self, context: InvestigationContext) -> None:
        context = _register(context, "signed employment contract")
        view = retrieve(context, "contract")
        assert isinstance(view, RetrievalResultView)
        assert view.result_count == 1
        assert len(view.evidence_ids) == 1
        assert view.evidence_ids[0].startswith("canonical_")

    def test_multiple_results(self, context: InvestigationContext) -> None:
        context = _register(context, "first contract clause")
        context = _register(context, "second contract clause")
        view = retrieve(context, "contract")
        assert view.result_count == 2
        assert len(view.evidence_ids) == 2

    def test_zero_result_query(self, context: InvestigationContext) -> None:
        context = _register(context, "signed employment contract")
        view = retrieve(context, "aircraft")
        assert view.result_count == 0
        assert view.evidence_ids == ()

    def test_empty_query_rejected(self, context: InvestigationContext) -> None:
        with pytest.raises(SherlockValidationError, match="query"):
            retrieve(context, "   ")

    def test_invalid_limit_rejected(self, context: InvestigationContext) -> None:
        with pytest.raises(SherlockValidationError, match="limit"):
            retrieve(context, "contract", limit=0)

    def test_limit_handled_through_erie(self, context: InvestigationContext) -> None:
        context = _register(context, "first contract clause")
        context = _register(context, "second contract clause")
        view = retrieve(context, "contract", limit=1)
        assert view.result_count == 1


class TestScoping:
    def test_unrelated_stored_evidence_excluded(self) -> None:
        binding = start("sherlock")
        context_a = open_investigation(binding, "ws_a", "case-a")
        context_b = open_investigation(binding, "ws_b", "case-b")
        context_a = _register(context_a, "contract belongs to A")
        context_b = _register(context_b, "contract belongs to B")
        view = retrieve(context_a, "contract")
        assert view.result_count == 1
        contents = {_content_for(context_a, eid) for eid in view.evidence_ids}
        assert "contract belongs to A" in contents
        assert "contract belongs to B" not in contents
        close_investigation(context_a)
        close_investigation(context_b)
        shutdown(binding)

    def test_no_investigation_mutation(self, context: InvestigationContext) -> None:
        context = _register(context, "contract clause")
        evidence_before = evidence_count(context)
        sources_before = len(list_sources(context))
        claims_before = len(list_claims(context))
        findings_before = len(list_findings(context))
        events_before = len(list_events(context))
        retrieve(context, "contract")
        assert evidence_count(context) == evidence_before
        assert len(list_sources(context)) == sources_before
        assert len(list_claims(context)) == claims_before
        assert len(list_findings(context)) == findings_before
        assert len(list_events(context)) == events_before


class TestStores:
    def test_retrieval_with_file_store(self, tmp_path: Path) -> None:
        binding = start("sherlock", evidence_store_path=str(tmp_path / "store.json"))
        context = open_investigation(binding, "default", "case-001")
        context = _register(context, "contract from file store")
        view = retrieve(context, "contract")
        assert view.result_count == 1
        close_investigation(context)
        shutdown(binding)

    def test_erie_failure_propagation(self, context: InvestigationContext) -> None:
        from sherlock.investigation import _workspace_by_id

        class _BrokenRetriever:
            def retrieve(self, request: object) -> object:
                raise RuntimeError("retrieval exploded")

        workspace = _workspace_by_id(context.application, context.workspace.workspace_id)
        broken = context.__class__(
            application=context.application,
            workspace=workspace,
            investigation=context.investigation,
            session=context.session,
            evidence_store=context.evidence_store,
            retriever=_BrokenRetriever(),
            reasoning_engine=context.reasoning_engine,
        )
        with pytest.raises(ReasoningUnavailableError, match="ERIE retrieval failed"):
            retrieve(broken, "contract")


class TestDurableRestart:
    def test_retrieval_across_process_boundary(self, tmp_path: Path) -> None:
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
            "ctx = register_investigator_evidence(ctx, content='signed employment contract', source_type='test', location='x')\n"
            "ctx = register_investigator_evidence(ctx, content='bank statement', source_type='test', location='y')\n"
            "save(ctx, FileSherlockRepository(repo_path))\n"
            "shutdown(binding)\n"
            "print('saved')\n"
        )
        reader = (
            "import sys\n"
            "from sherlock import shutdown, start, inspect_investigation\n"
            "from sherlock.persistence import load\n"
            "from sherlock.repository import FileSherlockRepository\n"
            "from sherlock.lifecycle import create_identity\n"
            "from sherlock.retrieval import retrieve\n"
            "repo_path, store_path = sys.argv[1], sys.argv[2]\n"
            "binding = start('Sherlock', evidence_store_path=store_path)\n"
            "ctx = load(create_identity('Sherlock'),\n"
            "          repository=FileSherlockRepository(repo_path),\n"
            "          evidence_store=binding.evidence_store,\n"
            "          retriever=binding.retriever,\n"
            "          reasoning_engine=binding.reasoning_engine)\n"
            "view = retrieve(ctx, 'contract')\n"
            "assert view.result_count == 1, view\n"
            "assert retrieve(ctx, 'aircraft').result_count == 0\n"
            "print('retrieved', view.evidence_ids[0])\n"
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
        assert "retrieved canonical_" in reader_result.stdout


def _content_for(context: InvestigationContext, evidence_id: str) -> str:
    from sherlock import retrieve_evidence

    content: str = retrieve_evidence(context, evidence_id).content
    return content
