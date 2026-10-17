"""Focused tests for the grounded Vertex Gemini case-brief path.

These cover exactly four behaviors and nothing more:

1. Missing Google Gen AI SDK returns a structured error without crashing.
2. The configured helper path calls the Vertex client exactly once.
3. The prompt uses only the supplied report/manifest facts.
4. The endpoint fails cleanly for an invalid case.
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sherlock import gemini_brief
from sherlock.api import create_app
from sherlock.auth import get_current_user
from sherlock.gemini_brief import (
    build_grounded_brief_prompt,
    gemini_available,
    generate_gemini_brief,
)


class _FakeVertexResponse:
    def __init__(self, text: str) -> None:
        self.text = text


class _FakeModels:
    def __init__(self, calls: list[dict[str, Any]]) -> None:
        self._calls = calls

    def generate_content(self, **kwargs: Any) -> _FakeVertexResponse:
        self._calls.append(kwargs)
        return _FakeVertexResponse("- bullet one\n- bullet two")


class _FakeClient:
    calls: list[dict[str, Any]] = []
    client_args: list[dict[str, Any]] = []

    def __init__(self, **kwargs: Any) -> None:
        self.client_args.append(kwargs)
        self.models = _FakeModels(self.calls)


class _FakeGenAI:
    Client = _FakeClient


def test_not_configured_returns_structured_error_without_crashing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gemini_brief, "genai", None)
    assert gemini_available() is False
    result = generate_gemini_brief(
        case_id="investigation_0000000000000001",
        report_markdown="# Case Report\n",
        manifest_summary="evidence_count=0",
    )
    assert result.ok is False
    assert result.provider == "gemini"
    assert result.error == "GEMINI_VERTEX_NOT_CONFIGURED"
    assert result.brief == ""


def test_configured_path_calls_vertex_client_exactly_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _FakeClient.calls = []
    _FakeClient.client_args = []
    monkeypatch.setattr(gemini_brief, "genai", _FakeGenAI)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-model")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "sherlock-fire")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")

    result = generate_gemini_brief(
        case_id="investigation_0000000000000002",
        report_markdown="# Case Report\n- evidence exists",
        manifest_summary="evidence_count=1 available=1 registered=1",
    )

    assert len(_FakeClient.client_args) == 1
    assert _FakeClient.client_args[0] == {
        "vertexai": True,
        "project": "sherlock-fire",
        "location": "global",
    }
    assert len(_FakeClient.calls) == 1
    assert _FakeClient.calls[0]["model"] == "gemini-test-model"
    assert _FakeClient.calls[0]["contents"].startswith(
        "You are generating a concise operator brief"
    )
    assert _FakeClient.calls[0]["config"]["temperature"] == 0.2
    assert _FakeClient.calls[0]["config"]["max_output_tokens"] == 512
    assert result.ok is True
    assert result.provider == "gemini"
    assert result.model == "gemini-test-model"
    assert "bullet one" in result.brief
    assert result.grounding["manifest_bound"] is True
    assert result.grounding["api"] == "aiplatform.googleapis.com"
    assert result.grounding["auth"] == "adc"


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
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    app = create_app(case_store=tmp_path)
    # Tests act as one verified user (ownership gate satisfied by dependency override;
    # Firebase verification does not run offline).
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": "test-user-a", "email": "a@test.example", "name": "Test A"
    }
    with TestClient(app) as test_client:
        yield test_client


def test_endpoint_fails_cleanly_for_invalid_case(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gemini_brief, "genai", None)
    invalid_format = client.post("/api/cases/not-a-case/gemini-brief", json={})
    # Ownership gate fails closed: malformed ids are "not found", never a
    # shape oracle.
    assert invalid_format.status_code == 404
    missing_case = client.post(
        "/api/cases/investigation_00000000000000ff/gemini-brief", json={}
    )
    assert missing_case.status_code == 404
