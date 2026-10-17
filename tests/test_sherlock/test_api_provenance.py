"""Tests for OCME-021: ERIE Docket-backed answer provenance through the
Sherlock API boundary.

The /ask response gains one additive ``provenance`` key while every existing
field (question/status/answer/supporting_refs/claims) remains byte-for-byte
unchanged. Provenance is reference-only (Docket id + custody nodes/edges by
kind/ref_id), case-local, and durable. Failures are explicit
(``available=false`` + reason), never silent, and never change the answer.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from erie.docket import (
    CustodyEdge,
    CustodyEdgeKind,
    CustodyNode,
    CustodyNodeKind,
)
from erie.docket.exceptions import (
    DocketConflictError,
    DocketError,
    DocketNotFoundError,
    DocketRepositoryError,
)
from fastapi.testclient import TestClient

from sherlock.api import create_app
from sherlock.auth import get_current_user
from sherlock.provenance import (
    provenance_failure_reason,
    serialize_custody_edge,
    serialize_custody_node,
)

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
    body = client.post("/api/cases", json={"name": "Provenance Case"}).json()
    case = str(body["case_id"])
    return case


def _upload(client: TestClient, case_id: str, name: str, content: str) -> None:
    response = client.post(
        f"/api/cases/{case_id}/evidence",
        files={"files": (name, content.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 200, response.text


def _ask(client: TestClient, case_id: str, question: str) -> dict[str, Any]:
    response = client.post(f"/api/cases/{case_id}/ask", json={"question": question})
    assert response.status_code == 200, response.text
    return dict(response.json())


def _supported_body(client: TestClient, case_id: str) -> dict[str, Any]:
    _upload(client, case_id, "contract.txt", CONTENT)
    body = _ask(client, case_id, "contract")
    assert body["status"] == "SUPPORTED"
    return body


def _docket_path(tmp_path: Path, case_id: str) -> Path:
    return tmp_path / "dockets" / f"case_{case_id}.json"


def _corrupt_dockets(tmp_path: Path, case_id: str) -> None:
    _docket_path(tmp_path, case_id).write_text("not json{{{", encoding="utf-8")


class TestExistingFieldsPreserved:
    def test_ask_preserves_existing_fields(self, client: TestClient, case_id: str) -> None:
        body = _supported_body(client, case_id)
        core = {k: v for k, v in body.items() if k != "provenance"}
        assert set(core) == {
            "question", "status", "answer", "supporting_refs", "claims",
            "service_state",
        }
        assert core["service_state"] == "ok"
        assert core["question"] == "contract"
        assert core["status"] == "SUPPORTED"
        assert isinstance(core["supporting_refs"], list)
        assert isinstance(core["claims"], list)

    def test_ask_response_includes_additive_provenance_key(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        assert "provenance" in body

    def test_existing_ask_contract_survives(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _ask(client, case_id, "anything")
        assert body["status"] == "NO_SUPPORT"
        assert body["answer"] == ""
        assert body["supporting_refs"] == []
        assert body["claims"] == []


class TestSupportedProvenance:
    def test_supported_provenance_available_true(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        assert body["provenance"]["available"] is True

    def test_supported_provenance_includes_docket_id(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        assert body["provenance"]["docket_id"].startswith("docket_")

    def test_supported_provenance_includes_custody_nodes(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        nodes = body["provenance"]["custody"]["nodes"]
        kinds = {n["kind"] for n in nodes}
        assert "evidence" in kinds
        assert "docket" in kinds

    def test_supported_provenance_includes_custody_edges(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        edges = body["provenance"]["custody"]["edges"]
        kinds = {e["kind"] for e in edges}
        assert "evidence_member_of_docket" in kinds

    def test_provenance_nodes_are_reference_only(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        for node in body["provenance"]["custody"]["nodes"]:
            assert set(node) == {"kind", "ref_id"}
            assert all(isinstance(v, str) for v in node.values())

    def test_provenance_edges_are_reference_only(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        for edge in body["provenance"]["custody"]["edges"]:
            assert set(edge) == {"kind", "from", "to"}
            assert set(edge["from"]) == {"kind", "ref_id"}
            assert set(edge["to"]) == {"kind", "ref_id"}

    def test_no_evidence_content_in_provenance(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        assert CONTENT not in json.dumps(body["provenance"])

    def test_no_source_content_in_provenance(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        assert "contract.txt" not in json.dumps(body["provenance"])
        assert "signed" not in json.dumps(body["provenance"])

    def test_no_answer_content_duplicated_in_provenance(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        assert body["answer"]
        assert body["answer"] not in json.dumps(body["provenance"])

    def test_no_custody_chain_embedded_in_answer(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _supported_body(client, case_id)
        docket_id = body["provenance"]["docket_id"]
        assert docket_id not in body["answer"]
        assert "custody" not in body["answer"]


class TestNoSupportProvenance:
    def test_no_support_answer_keeps_status(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _ask(client, case_id, "zebra")
        assert body["status"] == "NO_SUPPORT"
        assert body["answer"] == ""
        assert body["supporting_refs"] == []

    def test_no_support_answer_includes_no_support_docket_provenance(
        self, client: TestClient, case_id: str
    ) -> None:
        body = _ask(client, case_id, "zebra")
        provenance = body["provenance"]
        assert provenance["available"] is True
        assert provenance["docket_id"].startswith("docket_")
        nodes = provenance["custody"]["nodes"]
        assert {"kind": "unresolved", "ref_id": "no_support:zebra"} in nodes
        assert all(n["kind"] != "evidence" for n in nodes)


class TestFailureAndDurability:
    def test_provenance_failure_leaves_answer_fields_unchanged(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _supported_body(client, case_id)
        _corrupt_dockets(tmp_path, case_id)
        body = _ask(client, case_id, "contract")
        assert body["question"] == "contract"
        assert body["status"] == "SUPPORTED"
        assert body["answer"]
        assert body["provenance"]["available"] is False

    def test_provenance_failure_is_explicit(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _supported_body(client, case_id)
        _corrupt_dockets(tmp_path, case_id)
        body = _ask(client, case_id, "contract")
        provenance = body["provenance"]
        assert provenance["available"] is False
        assert provenance["reason"] == "docket_store_error"

    def test_docket_repository_is_case_local_and_durable(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _supported_body(client, case_id)
        path = _docket_path(tmp_path, case_id)
        assert path.exists()
        assert not (tmp_path / "dockets.json").exists()
        text = path.read_text(encoding="utf-8")
        assert "docket_" in text
        assert CONTENT not in text

    def test_reopened_case_inspects_stored_docket_provenance(
        self, client: TestClient, case_id: str
    ) -> None:
        first = _supported_body(client, case_id)
        assert client.post(f"/api/cases/{case_id}/close").status_code == 200
        assert client.post(f"/api/cases/{case_id}/open").status_code == 200
        second = _ask(client, case_id, "contract")
        assert second["provenance"]["available"] is True
        assert (
            second["provenance"]["docket_id"]
            == first["provenance"]["docket_id"]
        )

    def test_unknown_case_ask_returns_404(
        self, client: TestClient
    ) -> None:
        response = client.post(
            "/api/cases/investigation_deadbeefdeadbeef/ask", json={"question": "contract"}
        )
        assert response.status_code == 404


class TestSerializers:
    def test_serialize_custody_node(self) -> None:
        node = CustodyNode(CustodyNodeKind.EVIDENCE, "canonical_x")
        assert serialize_custody_node(node) == {
            "kind": "evidence",
            "ref_id": "canonical_x",
        }

    def test_serialize_custody_edge(self) -> None:
        evidence = CustodyNode(CustodyNodeKind.EVIDENCE, "canonical_x")
        docket = CustodyNode(CustodyNodeKind.DOCKET, "docket_abc")
        edge = CustodyEdge(
            CustodyEdgeKind.EVIDENCE_MEMBER_OF_DOCKET, evidence, docket
        )
        assert serialize_custody_edge(edge) == {
            "kind": "evidence_member_of_docket",
            "from": {"kind": "evidence", "ref_id": "canonical_x"},
            "to": {"kind": "docket", "ref_id": "docket_abc"},
        }

    def test_provenance_failure_reason_mapping(self) -> None:
        assert provenance_failure_reason(DocketNotFoundError("x")) == "docket_not_found"
        assert (
            provenance_failure_reason(DocketRepositoryError("x"))
            == "docket_store_error"
        )
        assert provenance_failure_reason(DocketConflictError("x")) == "docket_store_error"
        assert provenance_failure_reason(DocketError("x")) == "docket_error"
        assert provenance_failure_reason(ValueError("x")) == "docket_error"