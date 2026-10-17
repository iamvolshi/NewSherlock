"""Integration tests: Sherlock raw file evidence intake.

These prove Sherlock can accept an investigator-supplied file, preserve it as
canonical ERIE evidence, register it in the ERIE EvidenceStore, reference it
from the workspace, and optionally organize it under an Evidence Source,
without parsing or interpreting the file.
"""

from __future__ import annotations

import base64
from collections.abc import Iterator
from pathlib import Path

import pytest
from erie.evidence import canonical_id

from sherlock import (
    SherlockValidationError,
    close_investigation,
    create_source,
    evidence_count,
    get_source,
    list_evidence,
    list_sources,
    open_investigation,
    register_file,
    retrieve_evidence,
    shutdown,
    start,
    validate_investigation_context,
)
from sherlock.exceptions import DuplicateEvidenceError
from sherlock.investigation import InvestigationContext


@pytest.fixture
def context() -> Iterator[InvestigationContext]:
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


def _write(tmp_path: Path, name: str, data: bytes) -> str:
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


class TestTextFile:
    def test_registers_text_file(self, context: InvestigationContext, tmp_path: Path) -> None:
        path = _write(tmp_path, "note.txt", "hello investigator".encode("utf-8"))
        updated = register_file(context, path)
        assert evidence_count(updated) == 1
        evidence_id = list_evidence(updated)[0]
        assert retrieve_evidence(updated, evidence_id).content == "hello investigator"

    def test_identity_is_content_based(self, context: InvestigationContext, tmp_path: Path) -> None:
        first = _write(tmp_path, "a.txt", "same bytes".encode("utf-8"))
        second = _write(tmp_path, "b.txt", "same bytes".encode("utf-8"))
        updated = register_file(context, first)
        # identical content at a different path -> identical canonical identity,
        # so the duplicate is surfaced explicitly (no competing canonical record)
        with pytest.raises(DuplicateEvidenceError, match="already registered"):
            register_file(updated, second)
        assert evidence_count(updated) == 1


class TestBinaryFile:
    def test_registers_binary_file_losslessly(self, context: InvestigationContext, tmp_path: Path) -> None:
        raw = bytes(range(256))  # not valid UTF-8
        path = _write(tmp_path, "blob.bin", raw)
        updated = register_file(context, path)
        assert evidence_count(updated) == 1
        evidence_id = list_evidence(updated)[0]
        evidence = retrieve_evidence(updated, evidence_id)
        assert evidence.metadata["content_encoding"] == "base64"
        recovered = base64.b64decode(evidence.content.encode("ascii"))
        assert recovered == raw

    def test_binary_identity_deterministic(self, context: InvestigationContext, tmp_path: Path) -> None:
        path = _write(tmp_path, "blob.bin", bytes(range(256)))
        first = register_file(context, path)
        second = register_file(context, path)
        with pytest.raises(DuplicateEvidenceError, match="already registered"):
            register_file(first, path)
        assert list_evidence(second) == list_evidence(first)


class TestCanonicalIdentity:
    def test_identity_supplied_by_erie(self, context: InvestigationContext, tmp_path: Path) -> None:
        path = _write(tmp_path, "doc.txt", "some text".encode("utf-8"))
        updated = register_file(context, path)
        assert list_evidence(updated) == (canonical_id("some text"),)


class TestSourceAssociation:
    def test_attaches_to_specified_source(self, context: InvestigationContext, tmp_path: Path) -> None:
        with_source = create_source(context, "Documents")
        source_id = get_source(with_source, list_sources(with_source)[0]).source_id
        path = _write(tmp_path, "doc.txt", "filed".encode("utf-8"))
        updated = register_file(with_source, path, source_id=source_id)
        evidence_id = list_evidence(updated)[0]
        assert evidence_id in get_source(updated, source_id).evidence_ids
        assert validate_investigation_context(updated).valid

    def test_unknown_source_rejected(self, context: InvestigationContext, tmp_path: Path) -> None:
        path = _write(tmp_path, "doc.txt", "filed".encode("utf-8"))
        with pytest.raises(SherlockValidationError, match="not in the workspace"):
            register_file(context, path, source_id="evidence_source_0000000000000000")


class TestFailure:
    def test_nonexistent_path(self, context: InvestigationContext) -> None:
        with pytest.raises(SherlockValidationError, match="does not exist"):
            register_file(context, "no/such/file.txt")

    def test_directory_rejected(self, context: InvestigationContext, tmp_path: Path) -> None:
        with pytest.raises(SherlockValidationError, match="not a file"):
            register_file(context, str(tmp_path))

    def test_empty_file_rejected(self, context: InvestigationContext, tmp_path: Path) -> None:
        path = _write(tmp_path, "empty.txt", b"")
        with pytest.raises(SherlockValidationError, match="empty"):
            register_file(context, path)


class TestEndToEnd:
    def test_full_flow(self, tmp_path: Path) -> None:
        running = start("sherlock")
        context = open_investigation(running, "default", "case-001")
        context = create_source(context, "Documents")
        source_id = get_source(context, list_sources(context)[0]).source_id
        path = _write(tmp_path, "fixture.txt", "original material".encode("utf-8"))
        context = register_file(context, path, source_id=source_id)
        assert evidence_count(context) == 1
        assert validate_investigation_context(context).valid
        context = close_investigation(context)
        stopped = shutdown(running)
        assert stopped.state.value == "stopped"


class TestConversationTranscriptBounds:
    """Extracted-transcript bounds match the previously deployed behavior.

    Production ran these bounds through the old sitecustomize patch layer;
    after the migration to sherlock.intake they must hold identically:
    at most 240 conversations per export become transcripts, and each
    transcript is truncated at 256KB with an explicit marker.
    """

    def test_candidate_count_bounded_at_240(self) -> None:
        from sherlock.intake import _MAX_CANDIDATES, _conversation_candidates

        assert _MAX_CANDIDATES == 240
        export = [
            {"title": f"c{n}", "messages": [{"role": "user", "content": f"m{n}"}]}
            for n in range(300)
        ]
        assert len(_conversation_candidates(export)) == 240

    def test_oversized_transcript_truncated_with_marker(self) -> None:
        from sherlock.intake import (
            _MAX_TRANSCRIPT_CHARS,
            _render_transcript,
        )

        big = "x" * (400 * 1024)
        transcript = _render_transcript(
            {"title": "big", "messages": [{"role": "user", "content": big}]},
            title="big",
            archive_name="a.zip",
            member_name="c.json",
            index=1,
        )
        assert len(transcript) <= _MAX_TRANSCRIPT_CHARS + len(
            "\n\n[Transcript truncated by SHERLOCK intake size guard.]\n"
        )
        assert "truncated by SHERLOCK" in transcript

    def test_reasonable_transcript_untruncated(self) -> None:
        from sherlock.intake import _render_transcript

        transcript = _render_transcript(
            {"title": "ok", "messages": [{"role": "user", "content": "y" * (200 * 1024)}]},
            title="ok",
            archive_name="a.zip",
            member_name="c.json",
            index=1,
        )
        assert "truncated by SHERLOCK" not in transcript
