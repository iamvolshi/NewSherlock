"""Integration tests: Sherlock case report construction.

These prove Sherlock can construct a deterministic, investigator-readable Case
Report from validated investigation state, preserving evidence traceability,
Claims, Findings, Relationships, Collections, Sources, and Timeline without
generating new conclusions, duplicating ERIE Evidence, mutating the case, or
injecting reasoning output.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from erie.evidence import canonical_id

from sherlock import (
    SherlockValidationError,
    add_member,
    attach_claim_to_finding,
    attach_evidence_to_claim,
    attach_evidence_to_source,
    close_investigation,
    create_claim,
    create_collection,
    create_finding,
    create_relationship,
    create_source,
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
from sherlock.reasoning import reason
from sherlock.report import (
    CaseReport,
    build_report,
    render_report,
)


@pytest.fixture
def context() -> Iterator[InvestigationContext]:
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


def _non_trivial(context: InvestigationContext) -> InvestigationContext:
    context = create_source(context, "Email")
    source_id = list_sources(context)[0]
    context = register_investigator_evidence(
        context, content="The contract was signed on June 4.", source_type="test", location="a"
    )
    e1 = context.workspace.evidence_ids[-1]
    context = attach_evidence_to_source(context, source_id, e1)
    context = create_claim(context, "The transfer occurred.")
    claim_id = list_claims(context)[0]
    context = attach_evidence_to_claim(context, claim_id, e1)
    context = create_finding(context, "The account was altered.")
    finding_id = list_findings(context)[0]
    context = attach_claim_to_finding(context, finding_id, claim_id)
    context = create_relationship(
        context, "derived_from", "claim", claim_id, "evidence", e1
    )
    context = create_collection(context, "Financial")
    collection_id = context.workspace.collections[0].collection_id
    context = add_member(context, collection_id, "claim", claim_id)
    return context


class TestConstruction:
    def test_builds_report(self, context: InvestigationContext) -> None:
        report = build_report(_non_trivial(context))
        assert isinstance(report, CaseReport)
        assert report.investigation.investigation_id == context.investigation.canonical_id
        assert report.evidence.evidence_count == 1
        assert report.evidence.integrity is True
        assert len(report.sources) == 1
        assert len(report.claims) == 1
        assert len(report.findings) == 1
        assert len(report.relationships) == 1
        assert len(report.collections) == 1
        assert len(report.timeline) > 0

    def test_deterministic(self, context: InvestigationContext) -> None:
        case = _non_trivial(context)
        first = build_report(case)
        second = build_report(case)
        assert first == second
        assert render_report(first) == render_report(second)

    def test_timeline_sequence_preserved(self, context: InvestigationContext) -> None:
        case = _non_trivial(context)
        report = build_report(case)
        sequences = [event.sequence for event in report.timeline]
        assert sequences == list(range(1, len(sequences) + 1))

    def test_evidence_references_are_canonical(self, context: InvestigationContext) -> None:
        case = _non_trivial(context)
        report = build_report(case)
        assert all(ref.startswith("canonical_") for ref in report.evidence.evidence_ids)


class TestSections:
    def test_investigation_section(self, context: InvestigationContext) -> None:
        report = build_report(_non_trivial(context))
        assert report.investigation.application_id == context.application.application_id
        assert report.investigation.session_id == context.session.session_id

    def test_source_membership_projection(self, context: InvestigationContext) -> None:
        case = _non_trivial(context)
        report = build_report(case)
        evidence_id = case.workspace.evidence_ids[0]
        entry = next(
            (eid, srcs) for eid, srcs in report.evidence.source_membership if eid == evidence_id
        )
        assert len(entry[1]) == 1


class TestIntegrity:
    def test_missing_erie_evidence_rejected(self, context: InvestigationContext) -> None:
        from sherlock.models import SherlockWorkspace

        case = _non_trivial(context)
        evidence_id = case.workspace.evidence_ids[0]
        workspace = SherlockWorkspace(
            workspace_id=case.workspace.workspace_id,
            workspace_name=case.workspace.workspace_name,
            investigation_ids=case.workspace.investigation_ids,
            active_session_id=case.workspace.active_session_id,
            evidence_ids=(
                evidence_id,
                canonical_id("never stored"),
            ),
        )
        broken = case.__class__(
            application=case.application,
            workspace=workspace,
            investigation=case.investigation,
            session=case.session,
            evidence_store=case.evidence_store,
            retriever=case.retriever,
            reasoning_engine=case.reasoning_engine,
        )
        with pytest.raises(SherlockValidationError, match="invalid|unavailable"):
            build_report(broken)


class TestReadOnly:
    def test_no_investigation_mutation(self, context: InvestigationContext) -> None:
        case = _non_trivial(context)
        events_before = len(list_events(case))
        build_report(case)
        assert len(list_events(case)) == events_before

    def test_no_reasoning_result_injection(self, context: InvestigationContext) -> None:
        case = _non_trivial(context)
        before = build_report(case)
        reason(case, "contract")
        after = build_report(case)
        assert before == after


class TestRendering:
    def test_markdown_render(self, context: InvestigationContext) -> None:
        text = render_report(build_report(_non_trivial(context)))
        assert text.startswith("# Case Report")
        for section in (
            "## Investigation",
            "## Evidence Summary",
            "## Evidence Sources",
            "## Claims",
            "## Findings",
            "## Relationships",
            "## Collections",
            "## Investigation Timeline",
            "## Date Mentions in Evidence",
        ):
            assert section in text

    def test_no_synthetic_specialist_or_temporal_claims(self, context: InvestigationContext) -> None:
        """Reports contain no fabricated execution ledger, no TEMPUS frame, and
        no CHRONOS chronology — none of these are real recorded work."""
        text = render_report(build_report(_non_trivial(context)))
        for fabrication in (
            "Agent Work Ledger",
            "TEMPUS",
            "CHRONOS",
            "WIGGINS",
            "WATSON",
            "LESTRADE",
            "MYCROFT",
            "temporal marker",
        ):
            assert fabrication not in text

    def test_application_history_labeled_as_such(self, context: InvestigationContext) -> None:
        text = render_report(build_report(_non_trivial(context)))
        assert "Application history only" in text

    def test_date_mentions_are_mentions_not_events(self, context: InvestigationContext) -> None:
        # Register evidence containing a date-like string. The report may
        # list it as a mention, but must not promote it to an event or
        # chronology entry.
        case = _non_trivial(context)
        case = register_investigator_evidence(
            case,
            content="The renewal was discussed on June 4, 2025.",
            source_type="test",
            location="dated note",
        )
        report = build_report(case)
        assert report.date_mentions
        assert any(m.token == "June 4, 2025" for m in report.date_mentions)
        text = render_report(report)
        assert "'June 4, 2025' appears in" in text
        assert "not an event" in text


class TestDurableRestart:
    def test_report_rebuild_across_process_boundary(self, tmp_path: Path) -> None:
        repo_path = str(tmp_path / "repo.json")
        store_path = str(tmp_path / "store.json")

        writer = (
            "import sys\n"
            "from sherlock import (\n"
            "    add_member, attach_claim_to_finding, attach_evidence_to_claim,\n"
            "    attach_evidence_to_source, create_claim, create_collection,\n"
            "    create_finding, create_relationship, create_source,\n"
            "    list_claims, list_findings, list_sources, open_investigation,\n"
            "    register_investigator_evidence, shutdown, start,\n"
            ")\n"
            "from sherlock.persistence import save\n"
            "from sherlock.repository import FileSherlockRepository\n"
            "from sherlock.report import build_report, render_report\n"
            "repo_path, store_path = sys.argv[1], sys.argv[2]\n"
            "binding = start('Sherlock', evidence_store_path=store_path)\n"
            "ctx = open_investigation(binding, 'default', 'case-001')\n"
            "ctx = create_source(ctx, 'Email')\n"
            "sid = list_sources(ctx)[0]\n"
            "ctx = register_investigator_evidence(ctx, content='The contract was signed on June 4.', source_type='test', location='a')\n"
            "e1 = ctx.workspace.evidence_ids[-1]\n"
            "ctx = attach_evidence_to_source(ctx, sid, e1)\n"
            "ctx = create_claim(ctx, 'The transfer occurred.')\n"
            "cid = list_claims(ctx)[0]\n"
            "ctx = attach_evidence_to_claim(ctx, cid, e1)\n"
            "ctx = create_finding(ctx, 'The account was altered.')\n"
            "fid = list_findings(ctx)[0]\n"
            "ctx = attach_claim_to_finding(ctx, fid, cid)\n"
            "ctx = create_relationship(ctx, 'derived_from', 'claim', cid, 'evidence', e1)\n"
            "ctx = create_collection(ctx, 'Financial')\n"
            "col = ctx.workspace.collections[0].collection_id\n"
            "ctx = add_member(ctx, col, 'claim', cid)\n"
            "report1 = render_report(build_report(ctx))\n"
            "save(ctx, FileSherlockRepository(repo_path))\n"
            "open(repo_path + '.report1', 'w', encoding='utf-8').write(report1)\n"
            "shutdown(binding)\n"
            "print('saved')\n"
        )
        reader = (
            "import sys\n"
            "from sherlock import shutdown, start\n"
            "from sherlock.persistence import load\n"
            "from sherlock.repository import FileSherlockRepository\n"
            "from sherlock.lifecycle import create_identity\n"
            "from sherlock.report import build_report, render_report\n"
            "repo_path, store_path = sys.argv[1], sys.argv[2]\n"
            "binding = start('Sherlock', evidence_store_path=store_path)\n"
            "ctx = load(create_identity('Sherlock'),\n"
            "          repository=FileSherlockRepository(repo_path),\n"
            "          evidence_store=binding.evidence_store,\n"
            "          retriever=binding.retriever,\n"
            "          reasoning_engine=binding.reasoning_engine)\n"
            "report2 = render_report(build_report(ctx))\n"
            "report1 = open(repo_path + '.report1', encoding='utf-8').read()\n"
            "assert report1 == report2, 'report mismatch'\n"
            "print('equivalent')\n"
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
        assert "equivalent" in reader_result.stdout
