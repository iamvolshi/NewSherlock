"""Tests: provenance presentation at the /ask API boundary.

ERIE claim/answer strings embed the ERIE provenance token (source id plus the
backend intake location — for uploads, a temporary processing path). The
presentation must cite the artifact the investigator actually supplied; the
underlying provenance payload and evidence store stay untouched.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sherlock.api import create_app
from sherlock.auth import get_current_user


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(case_store=tmp_path)
    # Tests act as one verified user (ownership gate satisfied by dependency override;
    # Firebase verification does not run offline).
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": "test-user-a", "email": "a@test.example", "name": "Test A"
    }
    with TestClient(app) as test_client:
        yield test_client


def _upload(client: TestClient, case_id: str, name: str, content: str) -> None:
    response = client.post(
        f"/api/cases/{case_id}/evidence",
        files={"files": (name, content.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 200, response.text


def test_supported_answer_cites_uploaded_filename(client: TestClient) -> None:
    case_id = client.post("/api/cases", json={"name": "Presentation"}).json()["case_id"]
    _upload(client, case_id, "note.txt", "The contract was signed on June 4.")
    body = client.post(
        f"/api/cases/{case_id}/ask", json={"question": "contract"}
    ).json()
    assert body["status"] == "SUPPORTED"
    assert body["service_state"] == "ok"
    serialized = json.dumps(
        {"answer": body["answer"], "claims": body["claims"]}
    )
    # The artifact identity the investigator knows is presented...
    assert "note.txt" in serialized
    # ...and the backend temporary processing path is not.
    assert "\\AppData\\Local\\Temp" not in serialized
    assert "/tmp/" not in serialized


def test_provenance_payload_left_untouched(client: TestClient) -> None:
    case_id = client.post("/api/cases", json={"name": "Provenance"}).json()["case_id"]
    _upload(client, case_id, "note.txt", "The contract was signed on June 4.")
    body = client.post(
        f"/api/cases/{case_id}/ask", json={"question": "contract"}
    ).json()
    provenance = body["provenance"]
    assert provenance["available"] is True
    # Docket custody stays reference-only and byte-identical in shape.
    for node in provenance["custody"]["nodes"]:
        assert set(node) == {"kind", "ref_id"}


def test_no_support_presentation_unchanged(client: TestClient) -> None:
    case_id = client.post("/api/cases", json={"name": "Empty"}).json()["case_id"]
    body = client.post(
        f"/api/cases/{case_id}/ask", json={"question": "anything"}
    ).json()
    assert body["status"] == "NO_SUPPORT"
    assert body["answer"] == ""
    assert body["claims"] == []
