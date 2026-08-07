"""Integration tests: Sherlock raw file evidence intake.

These prove Sherlock can accept an investigator-supplied file, preserve it as
canonical ERIE evidence, register it in the ERIE EvidenceStore, reference it
from the workspace, and optionally organize it under an Evidence Source,
without parsing or interpreting the file.
"""

from __future__ import annotations

import base64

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


@pytest.fixture
def context():
    binding = start("sherlock")
    context = open_investigation(binding, "default", "case-001")
    yield context
    close_investigation(context)
    shutdown(binding)


def _write(tmp_path, name: str, data: bytes):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


class TestTextFile:
    def test_registers_text_file(self, context, tmp_path) -> None:
        path = _write(tmp_path, "note.txt", "hello investigator".encode("utf-8"))
        updated = register_file(context, path)
        assert evidence_count(updated) == 1
        evidence_id = list_evidence(updated)[0]
        assert retrieve_evidence(updated, evidence_id).content == "hello investigator"

    def test_identity_is_content_based(self, context, tmp_path) -> None:
        first = _write(tmp_path, "a.txt", "same bytes".encode("utf-8"))
        second = _write(tmp_path, "b.txt", "same bytes".encode("utf-8"))
        updated = register_file(context, first)
        # identical content at a different path -> identical canonical identity,
        # so the duplicate is surfaced explicitly (no competing canonical record)
        with pytest.raises(DuplicateEvidenceError, match="already registered"):
            register_file(updated, second)
        assert evidence_count(updated) == 1


class TestBinaryFile:
    def test_registers_binary_file_losslessly(self, context, tmp_path) -> None:
        raw = bytes(range(256))  # not valid UTF-8
        path = _write(tmp_path, "blob.bin", raw)
        updated = register_file(context, path)
        assert evidence_count(updated) == 1
        evidence_id = list_evidence(updated)[0]
        evidence = retrieve_evidence(updated, evidence_id)
        assert evidence.metadata["content_encoding"] == "base64"
        recovered = base64.b64decode(evidence.content.encode("ascii"))
        assert recovered == raw

    def test_binary_identity_deterministic(self, context, tmp_path) -> None:
        path = _write(tmp_path, "blob.bin", bytes(range(256)))
        first = register_file(context, path)
        second = register_file(context, path)
        with pytest.raises(DuplicateEvidenceError, match="already registered"):
            register_file(first, path)
        assert list_evidence(second) == list_evidence(first)


class TestCanonicalIdentity:
    def test_identity_supplied_by_erie(self, context, tmp_path) -> None:
        path = _write(tmp_path, "doc.txt", "some text".encode("utf-8"))
        updated = register_file(context, path)
        assert list_evidence(updated) == (canonical_id("some text"),)


class TestSourceAssociation:
    def test_attaches_to_specified_source(self, context, tmp_path) -> None:
        with_source = create_source(context, "Documents")
        source_id = get_source(with_source, list_sources(with_source)[0]).source_id
        path = _write(tmp_path, "doc.txt", "filed".encode("utf-8"))
        updated = register_file(with_source, path, source_id=source_id)
        evidence_id = list_evidence(updated)[0]
        assert evidence_id in get_source(updated, source_id).evidence_ids
        assert validate_investigation_context(updated).valid

    def test_unknown_source_rejected(self, context, tmp_path) -> None:
        path = _write(tmp_path, "doc.txt", "filed".encode("utf-8"))
        with pytest.raises(SherlockValidationError, match="not in the workspace"):
            register_file(context, path, source_id="evidence_source_0000000000000000")


class TestFailure:
    def test_nonexistent_path(self, context) -> None:
        with pytest.raises(SherlockValidationError, match="does not exist"):
            register_file(context, "no/such/file.txt")

    def test_directory_rejected(self, context, tmp_path) -> None:
        with pytest.raises(SherlockValidationError, match="not a file"):
            register_file(context, str(tmp_path))

    def test_empty_file_rejected(self, context, tmp_path) -> None:
        path = _write(tmp_path, "empty.txt", b"")
        with pytest.raises(SherlockValidationError, match="empty"):
            register_file(context, path)


class TestEndToEnd:
    def test_full_flow(self, tmp_path) -> None:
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
