"""Tests for OCME-022: the direct Docket provenance inspection endpoint.

GET /api/cases/{case_id}/dockets/{docket_id}/provenance inspects a stored
case-local Docket by id through ERIE's repository and custody traversal
boundaries. It is reference-only, case-scoped, read-only, and requires no
answer object: the Docket id from an /ask response is the inspection key.

Unknown case -> 404, malformed docket_id -> 400, missing Docket -> 404,
broken Docket store -> 400. Nothing is created, saved, reasoned over, or
retrieved; no evidence, source, or answer content appears in the payload.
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
PLAUSIBLE_ABSENT_DOCKET_ID = "docket_0123456789abcdef"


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
    body = client.post("/api/cases", json={"name": "Inspection Case"}).json()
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


def _get_provenance(
    client: TestClient, case_id: str, docket_id: str
) -> Any:
    return client.get(
        f"/api/cases/{case_id}/dockets/{docket_id}/provenance"
    )


def _stored_docket_id(client: TestClient, case_id: str) -> str:
    _upload(client, case_id)
    body = _ask(client, case_id, "contract")
    assert body["status"] == "SUPPORTED"
    return str(body["provenance"]["docket_id"])


class TestErrorHandling:
    def test_unknown_case_returns_404(self, client: TestClient) -> None:
        response = _get_provenance(client, "investigation_deadbeefdeadbeef", PLAUSIBLE_ABSENT_DOCKET_ID)
        assert response.status_code == 404

    def test_malformed_docket_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        response = _get_provenance(client, case_id, "evidence_bogus")
        assert response.status_code == 400

    def test_missing_docket_returns_404(
        self, client: TestClient, case_id: str
    ) -> None:
        response = _get_provenance(client, case_id, PLAUSIBLE_ABSENT_DOCKET_ID)
        assert response.status_code == 404


class TestInspection:
    def test_endpoint_returns_available_true_for_stored_docket(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        body = _get_provenance(client, case_id, docket_id).json()
        assert body["provenance"]["available"] is True

    def test_response_includes_case_id(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        body = _get_provenance(client, case_id, docket_id).json()
        assert body["case_id"] == case_id

    def test_response_includes_provenance_docket_id(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        body = _get_provenance(client, case_id, docket_id).json()
        assert body["provenance"]["docket_id"] == docket_id

    def test_response_includes_custody_nodes(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        body = _get_provenance(client, case_id, docket_id).json()
        nodes = body["provenance"]["custody"]["nodes"]
        kinds = {n["kind"] for n in nodes}
        assert "evidence" in kinds
        assert "docket" in kinds

    def test_response_includes_custody_edges(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        body = _get_provenance(client, case_id, docket_id).json()
        edges = body["provenance"]["custody"]["edges"]
        kinds = {e["kind"] for e in edges}
        assert "evidence_member_of_docket" in kinds

    def test_response_includes_missing_docket_ids(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        body = _get_provenance(client, case_id, docket_id).json()
        assert body["provenance"]["custody"]["missing_docket_ids"] == []

    def test_nodes_are_kind_ref_id_only(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        body = _get_provenance(client, case_id, docket_id).json()
        for node in body["provenance"]["custody"]["nodes"]:
            assert set(node) == {"kind", "ref_id"}
            assert all(isinstance(v, str) for v in node.values())

    def test_edges_are_kind_from_to_only(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        body = _get_provenance(client, case_id, docket_id).json()
        for edge in body["provenance"]["custody"]["edges"]:
            assert set(edge) == {"kind", "from", "to"}
            assert set(edge["from"]) == {"kind", "ref_id"}
            assert set(edge["to"]) == {"kind", "ref_id"}

    def test_no_evidence_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        body = _get_provenance(client, case_id, docket_id).json()
        assert CONTENT not in json.dumps(body["provenance"])

    def test_no_source_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        body = _get_provenance(client, case_id, docket_id).json()
        payload = json.dumps(body["provenance"])
        assert "contract.txt" not in payload
        assert "signed" not in payload

    def test_no_answer_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        answer = _ask(client, case_id, "contract")["answer"]
        assert answer
        body = _get_provenance(client, case_id, docket_id).json()
        assert answer not in json.dumps(body["provenance"])


class TestReadOnlyAndScoping:
    def test_endpoint_runs_no_reasoning_or_retrieval(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        before = client.get(f"/api/cases/{case_id}").json()
        response = _get_provenance(client, case_id, PLAUSIBLE_ABSENT_DOCKET_ID)
        assert response.status_code == 404
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_endpoint_does_not_create_or_save_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        docket_path = tmp_path / "dockets" / f"case_{case_id}.json"
        assert not docket_path.exists()
        response = _get_provenance(client, case_id, PLAUSIBLE_ABSENT_DOCKET_ID)
        assert response.status_code == 404
        assert not docket_path.exists()

    def test_no_support_docket_provenance_is_inspectable(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _ask(client, case_id, "zebra")
        assert body["status"] == "NO_SUPPORT"
        docket_id = str(body["provenance"]["docket_id"])
        inspected = _get_provenance(client, case_id, docket_id).json()
        assert inspected["provenance"]["available"] is True
        nodes = inspected["provenance"]["custody"]["nodes"]
        assert {"kind": "unresolved", "ref_id": "no_support:zebra"} in nodes
        assert all(n["kind"] != "evidence" for n in nodes)

    def test_case_scoping_prevents_cross_case_inspection(
        self, client: TestClient
    ) -> None:
        case_a = client.post("/api/cases", json={"name": "Case A"}).json()["case_id"]
        case_b = client.post("/api/cases", json={"name": "Case B"}).json()["case_id"]
        docket_id = _stored_docket_id(client, case_a)
        response = _get_provenance(client, case_b, docket_id)
        assert response.status_code == 404

    def test_endpoint_works_for_closed_cases(
        self, client: TestClient, case_id: str
    ) -> None:
        docket_id = _stored_docket_id(client, case_id)
        assert client.post(f"/api/cases/{case_id}/close").status_code == 200
        response = _get_provenance(client, case_id, docket_id)
        assert response.status_code == 200
        assert response.json()["provenance"]["available"] is True