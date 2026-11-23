"""Tests: the KATIE write bridge (sherlock.katie_writer) and its intake hook.

The bridge is verified with a mocked HTTP layer only; no live API is ever
touched. The intake tests prove the hook calls the writer when configured,
skips cleanly when not, and never lets a failed KATIE write break the ERIE
registration.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from sherlock import (
    close_investigation,
    evidence_count,
    open_investigation,
    register_file,
    shutdown,
    start,
)
from sherlock.investigation import InvestigationContext
from sherlock.katie_writer import (
    KatieConfig,
    KatieWriter,
    build_account_id,
    is_katie_enabled,
)


def _mock_response(status_code: int = 200) -> Mock:
    response = Mock()
    response.status_code = status_code
    response.text = "ok"
    return response


def _test_writer(session: Mock | None = None) -> tuple[KatieWriter, Mock]:
    mock_session = session or Mock()
    mock_session.post.return_value = _mock_response(200)
    config = KatieConfig(api_url="https://katie.test", api_key="test-key")
    return KatieWriter(config=config, session=mock_session), mock_session


class TestBuildAccountId:
    def test_plain_filename(self) -> None:
        assert build_account_id("My Notes.TXT") == "acct-sherlock-my-notes-txt"

    def test_prefixed_namespaced_form_kept(self) -> None:
        assert (
            build_account_id("notes.txt", prefix="u-abcdef12")
            == "u-abcdef12-acct-sherlock-notes-txt"
        )

    def test_bad_prefix_falls_back_to_plain(self) -> None:
        assert (
            build_account_id("notes.txt", prefix="not a valid prefix!!")
            == "acct-sherlock-notes-txt"
        )

    def test_empty_filename(self) -> None:
        assert build_account_id("") == "acct-sherlock-file"


class TestConfig:
    def test_enabled_needs_url_and_auth(self) -> None:
        assert not is_katie_enabled({})
        assert not is_katie_enabled({"TRIFACTA_API_URL": "https://katie.test"})
        assert is_katie_enabled(
            {"TRIFACTA_API_URL": "https://katie.test", "TRIFACTA_API_KEY": "k"}
        )
        assert is_katie_enabled(
            {"TRIFACTA_API_URL": "https://katie.test", "GOOGLE_ID_TOKEN": "t"}
        )

    def test_bearer_token_sent_when_present(self) -> None:
        writer, session = _test_writer()
        writer.config = KatieConfig(
            api_url="https://katie.test",
            api_key="test-key",
            google_id_token="google-token",
        )
        result = writer.write_evidence(
            filename="notes.txt", evidence_id="ev-1", content="hello"
        )
        assert result.ok
        _, kwargs = session.post.call_args
        assert kwargs["headers"]["X-API-Key"] == "test-key"
        assert kwargs["headers"]["Authorization"] == "Bearer google-token"


class TestWriter:
    def test_create_account_then_updates(self) -> None:
        writer, session = _test_writer()
        first = writer.write_evidence(
            filename="notes.txt", evidence_id="ev-1", content="hello"
        )
        assert first.ok
        assert first.created_account
        assert first.account_id == "acct-sherlock-notes-txt"
        assert first.fields_written == 3
        create_url, create_kwargs = session.post.call_args_list[0]
        assert create_url[0] == "https://katie.test/accounts"
        payload = create_kwargs["json"]
        assert payload["account_id"] == "acct-sherlock-notes-txt"
        fields = {item["field"]: item for item in payload["fields"]}
        assert fields["source"]["value"] == "notes.txt"
        assert fields["erie_evidence_id"]["value"] == "ev-1"
        assert fields["content"]["value"] == "hello"
        assert all(item["authority"] == 2 for item in payload["fields"])
        assert all(
            item["reason"].startswith("sherlock-ingest:") for item in payload["fields"]
        )

        session.post.reset_mock()
        second = writer.write_evidence(
            filename="notes.txt", evidence_id="ev-2", content="more"
        )
        assert second.ok
        assert not second.created_account
        assert second.fields_written == 3
        urls = [call.args[0] for call in session.post.call_args_list]
        assert urls == ["https://katie.test/update"] * 3
        update_payload = session.post.call_args_list[0].kwargs["json"]
        assert update_payload["account_id"] == "acct-sherlock-notes-txt"
        assert update_payload["field"] == "source"

    def test_create_conflict_falls_back_to_updates(self) -> None:
        writer, session = _test_writer()

        def _fake_post(url: str, **kwargs: object) -> Mock:
            if url.endswith("/accounts"):
                return _mock_response(409)
            return _mock_response(200)

        session.post.side_effect = _fake_post
        result = writer.write_evidence(
            filename="notes.txt", evidence_id="ev-1", content="hello"
        )
        assert result.ok
        assert not result.created_account
        assert result.fields_written == 3
        urls = [call.args[0] for call in session.post.call_args_list]
        assert urls[0] == "https://katie.test/accounts"
        assert urls[1:] == ["https://katie.test/update"] * 3

    def test_create_failure_reports_error(self) -> None:
        writer, session = _test_writer()
        session.post.return_value = _mock_response(500)
        result = writer.write_evidence(
            filename="notes.txt", evidence_id="ev-1", content="hello"
        )
        assert not result.ok
        assert result.error is not None
        assert "500" in result.error

    def test_http_exception_never_raises(self) -> None:
        writer, session = _test_writer()
        session.post.side_effect = requests.ConnectionError("down")
        result = writer.write_evidence(
            filename="notes.txt", evidence_id="ev-1", content="hello"
        )
        assert not result.ok
        assert result.error is not None
        assert "down" in result.error

    def test_disabled_writer_is_noop(self) -> None:
        writer, session = _test_writer()
        writer.config = KatieConfig(api_url="https://katie.test")
        result = writer.write_evidence(
            filename="notes.txt", evidence_id="ev-1", content="hello"
        )
        assert not result.enabled
        assert result.fields_written == 0
        session.post.assert_not_called()

    def test_binary_content_not_copied(self) -> None:
        writer, session = _test_writer()
        result = writer.write_evidence(
            filename="blob.bin",
            evidence_id="ev-1",
            content="aGVsbG8=",
            content_encoding="base64",
            content_length=5,
        )
        assert result.ok
        payload = session.post.call_args.kwargs["json"]
        content_field = next(
            item for item in payload["fields"] if item["field"] == "content"
        )
        assert "binary content" in content_field["value"]
        assert "aGVsbG8=" not in content_field["value"]

    def test_long_content_truncated(self) -> None:
        writer, session = _test_writer()
        result = writer.write_evidence(
            filename="notes.txt", evidence_id="ev-1", content="x" * 9000
        )
        assert result.ok
        payload = session.post.call_args.kwargs["json"]
        content_field = next(
            item for item in payload["fields"] if item["field"] == "content"
        )
        assert len(content_field["value"]) < 9000
        assert "truncated" in content_field["value"]


@pytest.fixture
def context() -> Iterator[InvestigationContext]:
    binding = start("sherlock")
    ctx = open_investigation(binding, "default", "case-001")
    yield ctx
    close_investigation(ctx)
    shutdown(binding)


def _write(tmp_path: Path, name: str, data: bytes) -> str:
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


class TestIntakeHook:
    def test_hook_calls_writer_when_configured(
        self,
        context: InvestigationContext,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        writer, session = _test_writer()
        monkeypatch.setattr("sherlock.katie_writer._DEFAULT_WRITER", writer)
        path = _write(tmp_path, "note.txt", b"hello investigator")
        updated = register_file(context, path)
        assert evidence_count(updated) == 1
        session.post.assert_called()
        create_payload = session.post.call_args_list[0].kwargs["json"]
        assert create_payload["account_id"] == "acct-sherlock-note-txt"

    def test_hook_skips_cleanly_when_not_configured(
        self,
        context: InvestigationContext,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        writer, session = _test_writer()
        writer.config = KatieConfig(api_url="https://katie.test")
        monkeypatch.setattr("sherlock.katie_writer._DEFAULT_WRITER", writer)
        path = _write(tmp_path, "note.txt", b"hello investigator")
        updated = register_file(context, path)
        assert evidence_count(updated) == 1
        session.post.assert_not_called()

    def test_failed_katie_write_leaves_erie_registration_intact(
        self,
        context: InvestigationContext,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        writer, session = _test_writer()
        session.post.side_effect = requests.ConnectionError("down")
        monkeypatch.setattr("sherlock.katie_writer._DEFAULT_WRITER", writer)
        path = _write(tmp_path, "note.txt", b"hello investigator")
        updated = register_file(context, path)
        assert evidence_count(updated) == 1
