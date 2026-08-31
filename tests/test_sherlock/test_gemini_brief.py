"""Focused tests for the grounded Gemini case-brief path (OCME-118).

These cover exactly four behaviors and nothing more:

1. Gemini not configured returns ``GEMINI_NOT_CONFIGURED`` without crashing.
2. The configured helper path calls the Gemini client exactly once.
3. The prompt uses only the supplied report/manifest facts.
4. The endpoint fails cleanly for an invalid case.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sherlock import gemini_brief
from sherlock.api import create_app
from sherlock.gemini_brief import (
    build_grounded_brief_prompt,
    generate_gemini_brief,
    gemini_available,
)


class _FakeResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None) -> None:
        self.status_code = status_code
        self._payload = payload if payload is not None else {}

    def json(self) -> dict:
        return self._payload


def _gemini_payload(text: str) -> dict:
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def test_not_configured_returns_structured_error_without_crashing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert gemini_available() is False
    result = generate_gemini_brief(
        case_id="investigation_0000000000000001",
        report_markdown="# Case Report\n",
        manifest_summary="evidence_count=0",
    )
    assert result.ok is False
    assert result.provider == "gemini"
    assert result.error == "GEMINI_NOT_CONFIGURED"
    assert result.brief == ""


def test_configured_path_calls_gemini_client_exactly_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-nonsecret-value")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-model")
    calls: list[dict] = []

    def _fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
        calls.append(
            {
                "url": url,
                "has_key_header": bool(headers and headers.get("x-goog-api-key")),
                "prompt": json["contents"][0]["parts"][0]["text"],
            }
        )
        return _FakeResponse(200, _gemini_payload("- bullet one\n- bullet two"))

    monkeypatch.setattr(gemini_brief.requests, "post", _fake_post)

    result = generate_gemini_brief(
        case_id="investigation_0000000000000002",
        report_markdown="# Case Report\n- evidence exists",
        manifest_summary="evidence_count=1 available=1 registered=1",
    )

    assert len(calls) == 1
    assert "gemini-test-model" in calls[0]["url"]
    assert calls[0]["has_key_header"] is True
    assert calls[0]["prompt"].startswith(
        "You are generating a concise operator brief"
    )
    assert result.ok is True
    assert result.provider == "gemini"
    assert result.model == "gemini-test-model"
    assert "bullet one" in result.brief
    assert result.grounding["manifest_bound"] is True


def test_prompt_uses_supplied_report_and_manifest_facts_only() -> None:
    report = "# Case Report\n\nSENTINEL_REPORT_FACT_12345"
    manifest = "evidence_count=3 available=3 registered=3 SENTINEL_MANIFEST_67890"
    prompt = build_grounded_brief_prompt(
        case_id="investigation_0000000000000003",
        report_markdown=report,
        manifest_summary=manifest,
    )
    assert "investigation_0000000000000003" in prompt
    assert "SENTINEL_REPORT_FACT_12345" in prompt
    assert "SENTINEL_MANIFEST_67890" in prompt
    assert "Do not introduce new facts" in prompt
    assert "Do not infer beyond the report" in prompt
    assert "3 to 5 bullets" in prompt


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    app = create_app(case_store=tmp_path)
    with TestClient(app) as test_client:
        yield test_client


def test_endpoint_fails_cleanly_for_invalid_case(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    invalid_format = client.post("/api/cases/not-a-case/gemini-brief", json={})
    assert invalid_format.status_code == 400
    missing_case = client.post(
        "/api/cases/investigation_00000000000000ff/gemini-brief", json={}
    )
    assert missing_case.status_code == 404
