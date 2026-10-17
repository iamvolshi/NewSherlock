"""Service-state vs epistemic-state contract tests for /ask.

A NO_SUPPORT answer is an epistemic statement: the reasoning path completed
and the case evidence does not support the question. A service failure is a
different axis entirely: the reasoning service could not complete. These two
axes must never be conflated in either direction.
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import NoReturn

import pytest
from fastapi.testclient import TestClient

from sherlock.api import create_app
from sherlock.auth import get_current_user
from sherlock.exceptions import ReasoningUnavailableError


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


@pytest.fixture
def case_id(client: TestClient) -> str:
    body = client.post("/api/cases", json={"name": "Contract Case"}).json()
    case = str(body["case_id"])
    return case


def _upload(client: TestClient, case_id: str, name: str, content: str) -> None:
    response = client.post(
        f"/api/cases/{case_id}/evidence",
        files={"files": (name, content.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 200, response.text


class TestEpistemicResult:
    def test_genuine_no_support_has_clean_epistemic_shape(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id, "note.txt", "The contract was signed on June 4.")
        body = client.post(
            f"/api/cases/{case_id}/ask", json={"question": "aircraft"}
        ).json()
        assert body["status"] == "NO_SUPPORT"
        assert body["service_state"] == "ok"
        assert body["answer"] == ""
        assert body["supporting_refs"] == []
        assert body["claims"] == []
        # The epistemic response must never carry service-failure language.
        assert "unavailable" not in str(body).lower()

    def test_empty_case_no_support_is_epistemic(
        self, client: TestClient, case_id: str
    ) -> None:
        body = client.post(
            f"/api/cases/{case_id}/ask", json={"question": "anything"}
        ).json()
        assert body["status"] == "NO_SUPPORT"
        assert body["service_state"] == "ok"


class TestServiceFailure:
    def test_reasoning_failure_is_503_with_service_state(
        self, client: TestClient, case_id: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _upload(client, case_id, "note.txt", "The contract was signed on June 4.")

        def _broken(*args: object, **kwargs: object) -> NoReturn:
            raise ReasoningUnavailableError("ERIE reasoning failed: exploded")

        monkeypatch.setattr("sherlock.api.reason", _broken)
        response = client.post(
            f"/api/cases/{case_id}/ask", json={"question": "contract"}
        )
        assert response.status_code == 503
        body = response.json()
        assert body["ok"] is False
        assert body["service_state"] == "unavailable"
        # Never relabel a service failure as an evidence verdict.
        assert body.get("status") != "NO_SUPPORT"
        # And never describe it as insufficient evidence.
        assert "enough evidence" not in str(body).lower()

    def test_retrieval_failure_is_503_service_state(
        self, client: TestClient, case_id: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _upload(client, case_id, "note.txt", "The contract was signed on June 4.")

        def _broken_retrieve(*args: object, **kwargs: object) -> NoReturn:
            raise ReasoningUnavailableError("ERIE retrieval failed: exploded")

        # reason() calls the retrieval service through sherlock.reasoning's
        # module binding; monkeypatching it simulates a service outage while
        # the rest of the stack is intact.
        monkeypatch.setattr("sherlock.reasoning._retrieve", _broken_retrieve)
        response = client.post(
            f"/api/cases/{case_id}/ask", json={"question": "contract"}
        )
        assert response.status_code == 503
        body = response.json()
        assert body["service_state"] == "unavailable"
        assert body.get("status") != "NO_SUPPORT"
