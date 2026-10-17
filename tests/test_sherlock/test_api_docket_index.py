"""Tests for OCME-023: the case-local Docket index endpoint.

GET /api/cases/{case_id}/dockets lists stored Docket records for one case
through the case-local FileDocketRepository. Entries are reference-only
(Docket model fields, tuples as lists), deterministically sorted by
docket_id ascending. No custody chains, no reasoning, no retrieval, no
content, no Docket creation.

Unknown case -> 404, broken Docket store -> 400, existing case with no
Dockets -> 200 with count 0 and an empty list.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sherlock.api import create_app
from sherlock.auth import get_current_user

CONTENT = "The contract was signed on June 4."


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
    body = client.post("/api/cases", json={"name": "Index Case"}).json()
    case = str(body["case_id"])
    return case


def _upload(client: TestClient, case_id: str) -> None:
    response = client.post(
        f"/api/cases/{case_id}/evidence",
        files={"files": ("contract.txt", CONTENT.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 200, response.text


def _ask(client: TestClient, case_id: str, question: str) -> dict[str, Any]:
    response = client.post(f"/api/cases/{case_id}/ask", json={"question": question})
    assert response.status_code == 200, response.text
    return dict(response.json())


def _index(client: TestClient, case_id: str) -> dict[str, Any]:
    response = client.get(f"/api/cases/{case_id}/dockets")
    assert response.status_code == 200, response.text
    return dict(response.json())


class TestErrorAndEmptyHandling:
    def test_unknown_case_returns_404(self, client: TestClient) -> None:
        response = client.get("/api/cases/investigation_deadbeefdeadbeef/dockets")
        assert response.status_code == 404

    def test_existing_case_with_no_dockets_returns_empty_index(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _index(client, case_id)
        assert body["count"] == 0
        assert body["dockets"] == []


class TestIndexContent:
    def test_existing_case_with_dockets_returns_count(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        _ask(client, case_id, "zebra")
        body = _index(client, case_id)
        assert body["count"] == 2

    def test_response_includes_case_id(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        body = _index(client, case_id)
        assert body["case_id"] == case_id

    def test_entry_includes_docket_id(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        entry = _index(client, case_id)["dockets"][0]
        assert entry["docket_id"].startswith("docket_")

    def test_entry_includes_target(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        entry = _index(client, case_id)["dockets"][0]
        assert entry["target"] == "contract"

    def test_entry_includes_member_evidence_ids(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        asked = _ask(client, case_id, "contract")
        entry = _index(client, case_id)["dockets"][0]
        assert entry["member_evidence_ids"] == asked["supporting_refs"]

    def test_entry_includes_source_ids(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        entry = _index(client, case_id)["dockets"][0]
        assert entry["source_ids"] == []

    def test_entry_includes_retrieval_context_id(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        entry = _index(client, case_id)["dockets"][0]
        assert entry["retrieval_context_id"] is None

    def test_entry_includes_parent_docket_id(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        entry = _index(client, case_id)["dockets"][0]
        assert entry["parent_docket_id"] is None

    def test_entry_includes_unresolved(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        entry = _index(client, case_id)["dockets"][0]
        assert entry["unresolved"] == []

    def test_entry_includes_derived_output_ids(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        entry = _index(client, case_id)["dockets"][0]
        assert entry["derived_output_ids"] == []

    def test_entry_includes_revision(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        entry = _index(client, case_id)["dockets"][0]
        assert entry["revision"] == 1

    def test_entries_are_sorted_deterministically(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        _ask(client, case_id, "payment")
        _ask(client, case_id, "june")
        body = _index(client, case_id)
        ids = [entry["docket_id"] for entry in body["dockets"]]
        assert ids == sorted(ids)
        assert len(ids) == 3


class TestReferenceOnlyAndReadOnly:
    def test_no_evidence_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        body = _index(client, case_id)
        assert CONTENT not in json.dumps(body)

    def test_no_source_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        body = _index(client, case_id)
        payload = json.dumps(body)
        assert "contract.txt" not in payload
        assert "signed" not in payload

    def test_no_answer_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        answer = _ask(client, case_id, "contract")["answer"]
        assert answer
        body = _index(client, case_id)
        assert answer not in json.dumps(body)

    def test_endpoint_does_not_run_reasoning(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        before = client.get(f"/api/cases/{case_id}").json()
        _index(client, case_id)
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_endpoint_does_not_run_retrieval(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        before = client.get(f"/api/cases/{case_id}").json()
        body = _index(client, case_id)
        assert body["count"] == 0
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_endpoint_does_not_create_or_save_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        docket_path = tmp_path / "dockets" / f"case_{case_id}.json"
        assert not docket_path.exists()
        body = _index(client, case_id)
        assert body["count"] == 0
        assert not docket_path.exists()


class TestNoSupportAndScoping:
    def test_no_support_dockets_appear_in_index(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _ask(client, case_id, "zebra")
        assert body["status"] == "NO_SUPPORT"
        index = _index(client, case_id)
        assert index["count"] == 1
        entry = index["dockets"][0]
        assert entry["member_evidence_ids"] == []
        assert entry["source_ids"] == []
        assert entry["unresolved"] == ["no_support:zebra"]

    def test_case_scoping_prevents_cross_case_leakage(
        self, client: TestClient
    ) -> None:
        case_a = client.post("/api/cases", json={"name": "Case A"}).json()["case_id"]
        case_b = client.post("/api/cases", json={"name": "Case B"}).json()["case_id"]
        _upload(client, case_a)
        _ask(client, case_a, "contract")
        assert _index(client, case_a)["count"] == 1
        assert _index(client, case_b)["count"] == 0