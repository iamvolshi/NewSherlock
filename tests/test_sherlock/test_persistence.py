"""Integration tests: Sherlock durable persistence.

These prove a Sherlock investigation can be saved, the application can
terminate, a new Sherlock process can load the investigation, and the complete
investigator-owned workspace can be reconstructed and validated against durable
ERIE-owned evidence without changing identities, losing state, duplicating ERIE
semantics, or silently repairing inconsistencies.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from erie.evidence import canonical_id

from sherlock import (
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
    evidence_count,
    list_claims,
    list_collections,
    list_events,
    list_findings,
    list_sources,
    open_investigation,
    register_investigator_evidence,
    retrieve_evidence,
    shutdown,
    start,
)
from sherlock.exceptions import SherlockValidationError as SVE
from sherlock.investigation import InvestigationContext
from sherlock.persistence import load, save
from sherlock.repository import (
    FileSherlockRepository,
    SherlockRepositoryError,
)


def _non_trivial_context(binding: Any, evidence_store_path: str | None = None) -> InvestigationContext:
    """Build a non-trivial investigation context (1 source, 2 evidence, claim, finding, relationship, collection)."""
    context = open_investigation(binding, "default", "case-001")
    context = create_source(context, "Email")
    source_id = list_sources(context)[0]
    context, eid_a = _register(context, "doc A")
    context = attach_evidence_to_source(context, source_id, eid_a)
    context, eid_b = _register(context, "doc B")
    context = create_claim(context, "The transfer occurred.")
    claim_id = list_claims(context)[0]
    context = attach_evidence_to_claim(context, claim_id, eid_b)
    context = create_finding(context, "The account was altered.")
    finding_id = list_findings(context)[0]
    context = attach_claim_to_finding(context, finding_id, claim_id)
    context = create_relationship(
        context, "derived_from", "claim", claim_id, "evidence", eid_b
    )
    context = create_collection(context, "Financial")
    collection_id = list_collections(context)[0]
    context = add_member(context, collection_id, "claim", claim_id)
    return context


def _register(context: InvestigationContext, content: str) -> tuple[InvestigationContext, str]:
    return register_investigator_evidence(
        context, content=content, source_type="test", location=content
    ), canonical_id(content)


class TestRepository:
    def test_write_and_read(self, tmp_path: Path) -> None:
        repo = FileSherlockRepository(tmp_path / "repo.json")
        application = start("sherlock").application
        repo.upsert_application(application)
        assert repo.get_application(application.application_id) == application

    def test_unknown_application(self, tmp_path: Path) -> None:
        repo = FileSherlockRepository(tmp_path / "repo.json")
        assert repo.get_application("sherlock_" + "a" * 16) is None

    def test_list_applications(self, tmp_path: Path) -> None:
        repo = FileSherlockRepository(tmp_path / "repo.json")
        application = start("sherlock").application
        repo.upsert_application(application)
        assert repo.list_applications() == (application,)

    def test_deterministic_file(self, tmp_path: Path) -> None:
        path_a = tmp_path / "a.json"
        path_b = tmp_path / "b.json"
        application = start("sherlock").application
        FileSherlockRepository(path_a).upsert_application(application)
        FileSherlockRepository(path_b).upsert_application(application)
        assert path_a.read_text(encoding="utf-8") == path_b.read_text(encoding="utf-8")

    def test_unsupported_schema_version(self, tmp_path: Path) -> None:
        path = tmp_path / "repo.json"
        path.write_text(
            json.dumps(
                {"format": "sherlock.repository", "schema_version": 99, "applications": {}}
            ),
            encoding="utf-8",
        )
        with pytest.raises(SherlockRepositoryError, match="schema version"):
            FileSherlockRepository(path)

    def test_malformed_rejection(self, tmp_path: Path) -> None:
        path = tmp_path / "repo.json"
        path.write_text("not json", encoding="utf-8")
        with pytest.raises(SherlockRepositoryError, match="malformed"):
            FileSherlockRepository(path)

    def test_invalid_enum_rejection(self, tmp_path: Path) -> None:
        path = tmp_path / "repo.json"
        binding = start("sherlock")
        context = open_investigation(binding, "default", "case-001")
        repo = FileSherlockRepository(path)
        repo.upsert_application(context.application)
        data = json.loads(path.read_text(encoding="utf-8"))
        app_id = context.application.application_id
        data["applications"][app_id]["application"]["workspaces"][0][
            "timeline_events"
        ][0]["event_type"] = "not_an_event"
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(SherlockRepositoryError):
            FileSherlockRepository(path).get_application(app_id)
        close_investigation(context)
        shutdown(binding)


class TestSaveLoad:
    def _setup(self, tmp_path: Path) -> tuple[Any, InvestigationContext, Path]:
        repo_path = tmp_path / "repo.json"
        store_path = str(tmp_path / "store.json")
        binding = start("sherlock", evidence_store_path=store_path)
        context = _non_trivial_context(binding)
        return binding, context, repo_path

    def test_complete_round_trip(self, tmp_path: Path) -> None:
        binding, context, repo_path = self._setup(tmp_path)
        save(context, FileSherlockRepository(repo_path))

        fresh_binding = start("sherlock", evidence_store_path=str(tmp_path / "store.json"))
        loaded = load(
            context.application.application_id,
            repository=FileSherlockRepository(repo_path),
            evidence_store=fresh_binding.evidence_store,
                retriever=fresh_binding.retriever,
                reasoning_engine=fresh_binding.reasoning_engine,
        )

        assert loaded.application == context.application
        assert loaded.workspace == context.workspace
        assert loaded.investigation.canonical_id == context.investigation.canonical_id
        assert loaded.session.session_id == context.session.session_id
        assert loaded.workspace.evidence_ids == context.workspace.evidence_ids
        assert loaded.workspace.timeline_events == context.workspace.timeline_events
        assert loaded.workspace.sources == context.workspace.sources
        assert loaded.workspace.claims == context.workspace.claims
        assert loaded.workspace.findings == context.workspace.findings
        assert loaded.workspace.relationships == context.workspace.relationships
        assert loaded.workspace.collections == context.workspace.collections
        shutdown(fresh_binding)
        shutdown(binding)

    def test_evidence_recovered_from_durable_erie_store(self, tmp_path: Path) -> None:
        binding, context, repo_path = self._setup(tmp_path)
        save(context, FileSherlockRepository(repo_path))

        fresh_binding = start("sherlock", evidence_store_path=str(tmp_path / "store.json"))
        loaded = load(
            context.application.application_id,
            repository=FileSherlockRepository(repo_path),
            evidence_store=fresh_binding.evidence_store,
                retriever=fresh_binding.retriever,
                reasoning_engine=fresh_binding.reasoning_engine,
        )
        for evidence_id in loaded.workspace.evidence_ids:
            assert retrieve_evidence(loaded, evidence_id).content in (
                "doc A",
                "doc B",
            )
        shutdown(fresh_binding)
        shutdown(binding)

    def test_evidence_count_preserved(self, tmp_path: Path) -> None:
        binding, context, repo_path = self._setup(tmp_path)
        save(context, FileSherlockRepository(repo_path))
        fresh_binding = start("sherlock", evidence_store_path=str(tmp_path / "store.json"))
        loaded = load(
            context.application.application_id,
            repository=FileSherlockRepository(repo_path),
            evidence_store=fresh_binding.evidence_store,
                retriever=fresh_binding.retriever,
                reasoning_engine=fresh_binding.reasoning_engine,
        )
        assert evidence_count(loaded) == evidence_count(context)
        shutdown(fresh_binding)
        shutdown(binding)

    def test_missing_erie_evidence_rejected(self, tmp_path: Path) -> None:
        binding, context, repo_path = self._setup(tmp_path)
        save(context, FileSherlockRepository(repo_path))

        # a fresh store path has no evidence -> load must fail hard
        fresh_binding = start("sherlock", evidence_store_path=str(tmp_path / "empty.json"))
        with pytest.raises(SVE, match="invalid"):
            load(
                context.application.application_id,
                repository=FileSherlockRepository(repo_path),
                evidence_store=fresh_binding.evidence_store,
                retriever=fresh_binding.retriever,
                reasoning_engine=fresh_binding.reasoning_engine,
            )
        shutdown(fresh_binding)
        shutdown(binding)

    def test_unknown_workspace_rejected(self, tmp_path: Path) -> None:
        binding, context, repo_path = self._setup(tmp_path)
        save(context, FileSherlockRepository(repo_path))
        fresh_binding = start("sherlock", evidence_store_path=str(tmp_path / "store.json"))
        with pytest.raises(SVE, match="unknown"):
            load(
                "sherlock_" + "b" * 16,
                repository=FileSherlockRepository(repo_path),
                evidence_store=fresh_binding.evidence_store,
                retriever=fresh_binding.retriever,
                reasoning_engine=fresh_binding.reasoning_engine,
            )
        shutdown(fresh_binding)
        shutdown(binding)

    def test_save_does_not_add_timeline_events(self, tmp_path: Path) -> None:
        binding, context, repo_path = self._setup(tmp_path)
        before = len(list_events(context))
        save(context, FileSherlockRepository(repo_path))
        assert len(list_events(context)) == before


class TestProcessBoundary:
    def test_genuine_process_boundary_round_trip(self, tmp_path: Path) -> None:
        repo_path = str(tmp_path / "repo.json")
        store_path = str(tmp_path / "store.json")

        writer = (
            "import sys\n"
            "from sherlock import (\n"
            "    add_member, attach_claim_to_finding, attach_evidence_to_claim,\n"
            "    attach_evidence_to_source, create_claim, create_collection,\n"
            "    create_finding, create_relationship, create_source,\n"
            "    list_claims, list_collections, list_findings,\n"
            "    list_relationships, list_sources, open_investigation,\n"
            "    register_investigator_evidence, shutdown, start,\n"
            ")\n"
            "from sherlock.persistence import save\n"
            "from sherlock.repository import FileSherlockRepository\n"
            "repo_path, store_path = sys.argv[1], sys.argv[2]\n"
            "binding = start('Sherlock', evidence_store_path=store_path)\n"
            "ctx = open_investigation(binding, 'default', 'case-001')\n"
            "ctx = create_source(ctx, 'Email')\n"
            "sid = list_sources(ctx)[0]\n"
            "ctx = register_investigator_evidence(ctx, content='doc A', source_type='test', location='doc A')\n"
            "e1 = ctx.workspace.evidence_ids[-1]\n"
            "ctx = attach_evidence_to_source(ctx, sid, e1)\n"
            "ctx = register_investigator_evidence(ctx, content='doc B', source_type='test', location='doc B')\n"
            "e2 = ctx.workspace.evidence_ids[-1]\n"
            "ctx = create_claim(ctx, 'The transfer occurred.')\n"
            "cid = list_claims(ctx)[0]\n"
            "ctx = attach_evidence_to_claim(ctx, cid, e2)\n"
            "ctx = create_finding(ctx, 'The account was altered.')\n"
            "fid = list_findings(ctx)[0]\n"
            "ctx = attach_claim_to_finding(ctx, fid, cid)\n"
            "ctx = create_relationship(ctx, 'derived_from', 'claim', cid, 'evidence', e2)\n"
            "ctx = create_collection(ctx, 'Financial')\n"
            "col = list_collections(ctx)[0]\n"
            "ctx = add_member(ctx, col, 'claim', cid)\n"
            "save(ctx, FileSherlockRepository(repo_path))\n"
            "shutdown(binding)\n"
            "print('saved')\n"
        )
        reader = (
            "import sys\n"
            "from sherlock import (\n"
            "    build_manifest, get_claim, get_collection, get_finding,\n"
            "    get_relationship, get_source, inspect_investigation,\n"
            "    list_claims, list_collections, list_events, list_findings,\n"
            "    list_relationships, list_sources, retrieve_evidence, shutdown,\n"
            "    start, validate_investigation_context, validate_manifest,\n"
            "    validate_timeline,\n"
            ")\n"
            "from sherlock.persistence import load\n"
            "from sherlock.repository import FileSherlockRepository\n"
            "from sherlock.lifecycle import create_identity\n"
            "repo_path, store_path = sys.argv[1], sys.argv[2]\n"
            "binding = start('Sherlock', evidence_store_path=store_path)\n"
            "ctx = load(create_identity('Sherlock'),\n"
            "          repository=FileSherlockRepository(repo_path),\n"
            "          evidence_store=binding.evidence_store,\n"
            "          retriever=binding.retriever,\n"
            "          reasoning_engine=binding.reasoning_engine)\n"
            "print('loaded:', inspect_investigation(ctx))\n"
            "assert len(list_sources(ctx)) == 1\n"
            "assert len(ctx.workspace.evidence_ids) == 2\n"
            "assert len(list_claims(ctx)) == 1\n"
            "assert len(list_findings(ctx)) == 1\n"
            "assert len(list_relationships(ctx)) == 1\n"
            "assert len(list_collections(ctx)) == 1\n"
            "for eid in ctx.workspace.evidence_ids:\n"
            "    assert retrieve_evidence(ctx, eid).content in ('doc A', 'doc B')\n"
            "assert build_manifest(ctx).evidence_count == 2\n"
            "assert validate_manifest(ctx).valid\n"
            "assert validate_timeline(ctx).valid\n"
            "assert validate_investigation_context(ctx).valid\n"
            "print('recovered')\n"
            "shutdown(binding)\n"
        )

        writer_result = subprocess.run(
            [sys.executable, "-c", writer, repo_path, store_path],
            capture_output=True,
            text=True,
        )
        assert writer_result.returncode == 0, writer_result.stderr
        assert "saved" in writer_result.stdout

        reader_result = subprocess.run(
            [sys.executable, "-c", reader, repo_path, store_path],
            capture_output=True,
            text=True,
        )
        assert reader_result.returncode == 0, reader_result.stderr
        assert "recovered" in reader_result.stdout
        assert "2 manifest entry/ies" in reader_result.stdout
