"""End-to-end integration test for the Sherlock Docket provenance chain (OCME-033).

Proves the full backend Docket spine works as a user-visible API chain:

    case created
    -> evidence uploaded
    -> /ask produces an answer
    -> ERIE Docket is created and attached
    -> /dockets discovers the Docket
    -> filters narrow the Docket list
    -> /dockets/{docket_id}/provenance inspects the Docket

This is an integration proof, not a behavior retest.
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sherlock.api import create_app
from sherlock.auth import get_current_user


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
    body = client.post("/api/cases", json={"name": "E2E Case"}).json()
    return str(body["case_id"])


def _upload(client: TestClient, case_id: str) -> None:
    for name, content in (
        ("sam.txt", b"Sam traveled to Japan in April."),
        ("kyoto.txt", b"Sam visited Kyoto before returning home."),
    ):
        response = client.post(
            f"/api/cases/{case_id}/evidence",
            files={"files": (name, content, "text/plain")},
        )
        assert response.status_code == 200, response.text


def _ask(client: TestClient, case_id: str, question: str) -> dict[str, Any]:
    response = client.post(f"/api/cases/{case_id}/ask", json={"question": question})
    assert response.status_code == 200, response.text
    return dict(response.json())


def _index(client: TestClient, case_id: str, **params: str) -> dict[str, Any]:
    response = client.get(f"/api/cases/{case_id}/dockets", params=params or None)
    assert response.status_code == 200, response.text
    return dict(response.json())


def _direct_provenance(client: TestClient, case_id: str, docket_id: str) -> dict[str, Any]:
    response = client.get(f"/api/cases/{case_id}/dockets/{docket_id}/provenance")
    assert response.status_code == 200, response.text
    return dict(response.json())


class TestDocketProvenanceEndToEnd:
    def test_full_docket_spine(self, client: TestClient, case_id: str) -> None:
        # 1-2. Upload evidence
        _upload(client, case_id)

        # 3. Ask a question
        ask_body = _ask(client, case_id, "Where did Sam travel?")

        # 4-5. Assert provenance is available
        provenance = ask_body["provenance"]
        assert provenance["available"] is True

        # 6. Extract the Docket id
        docket_id = provenance["docket_id"]
        assert docket_id.startswith("docket_")

        # 7-8. Discover the Docket in the index
        index_body = _index(client, case_id)
        index_ids = [e["docket_id"] for e in index_body["dockets"]]
        assert docket_id in index_ids

        # 9-10. Target filter still finds it
        target_body = _index(client, case_id, target="where did sam travel?")
        target_ids = [e["docket_id"] for e in target_body["dockets"]]
        assert docket_id in target_ids
        assert target_body["filter"]["target"] == "where did sam travel?"

        # 11-12. Reference filter still finds it (evidence_id from the entry)
        entry = next(e for e in index_body["dockets"] if e["docket_id"] == docket_id)
        evidence_ids = entry["member_evidence_ids"]
        if evidence_ids:
            ref_body = _index(client, case_id, evidence_id=evidence_ids[0])
            ref_ids = [e["docket_id"] for e in ref_body["dockets"]]
            assert docket_id in ref_ids

        # 13-15. Direct provenance inspection
        direct = _direct_provenance(client, case_id, docket_id)
        assert direct["provenance"]["available"] is True
        assert direct["provenance"]["docket_id"] == docket_id
        custody = direct["provenance"]["custody"]
        assert isinstance(custody["nodes"], list)
        assert isinstance(custody["edges"], list)
        assert isinstance(custody["missing_docket_ids"], list)

    def test_no_support_provenance_is_explicit(self, client: TestClient, case_id: str) -> None:
        """Ask a question with no investigation-scoped support.

        Provenance should be explicit and not fake a custody chain.
        """
        ask_body = _ask(client, case_id, "What is the meaning of life?")
        provenance = ask_body["provenance"]
        assert provenance["available"] is True
        docket_id = provenance["docket_id"]
        assert docket_id.startswith("docket_")

        index_body = _index(client, case_id)
        index_ids = [e["docket_id"] for e in index_body["dockets"]]
        assert docket_id in index_ids

        direct = _direct_provenance(client, case_id, docket_id)
        assert direct["provenance"]["available"] is True
        assert direct["provenance"]["docket_id"] == docket_id