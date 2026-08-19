"""Integration tests: Sherlock application API boundary (OCME-019).

These prove the HTTP surface forwards to the existing Sherlock services without
altering their semantics: the backend owns all case truth, evidence identity,
manifest state, reasoning output, and the report. The transport layer holds no
investigative state of its own.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sherlock.api import create_app


@pytest.fixture
def client() -> TestClient:
    app = create_app(evidence_store_path=None)
    with TestClient(app) as test_client:
        yield test_client


def _upload(client: TestClient, case_id: str, name: str, content: str) -> None:
    path = f"/api/cases/{case_id}/evidence"
    files = {"files": (name, content.encode("utf-8"), "text/plain")}
    response = client.post(path, files=files)
    assert response.status_code == 200, response.text


def test_health_endpoint_returns_ok(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["service"] == "sherlock"
    assert body["erie_bound"] is True


def test_create_case_returns_backend_owned_identity(client: TestClient) -> None:
    response = client.post("/api/cases", json={"name": "Project Reconstruction"})
    assert response.status_code == 200
    body = response.json()
    assert body["case_id"].startswith("investigation_")
    assert body["workspace_id"].startswith("workspace_")
    assert body["name"] == "Project Reconstruction"
    assert body["status"] == "open"


def test_create_case_defaults_name(client: TestClient) -> None:
    body = client.post("/api/cases", json={}).json()
    assert body["name"] == "Untitled Case"


def test_case_snapshot_is_read_only_and_counts(client: TestClient) -> None:
    case_id = client.post("/api/cases", json={"name": "Snapshot"}).json()["case_id"]
    body = client.get(f"/api/cases/{case_id}").json()
    assert body["case_id"] == case_id
    assert body["evidence_count"] == 0
    assert body["claim_count"] == 0
    assert body["timeline_event_count"] >= 1


def test_evidence_upload_registers_through_sherlock_erie(client: TestClient) -> None:
    case_id = client.post("/api/cases", json={"name": "Upload"}).json()["case_id"]
    _upload(client, case_id, "note.txt", "The contract was signed on June 4.")
    manifest = client.get(f"/api/cases/{case_id}/manifest").json()
    assert manifest["evidence_count"] == 1
    assert manifest["entries"][0]["available"] is True
    assert manifest["entries"][0]["registered"] is True
    assert manifest["integrity"] is True


def test_duplicate_evidence_is_explicit(client: TestClient) -> None:
    case_id = client.post("/api/cases", json={"name": "Dup"}).json()["case_id"]
    _upload(client, case_id, "dup.txt", "duplicate contract text")
    second = client.post(
        f"/api/cases/{case_id}/evidence",
        files={"files": ("dup.txt", b"duplicate contract text", "text/plain")},
    )
    assert second.status_code == 409


def test_retrieve_returns_investigation_scoped_results(client: TestClient) -> None:
    case_id = client.post("/api/cases", json={"name": "Retrieve"}).json()["case_id"]
    _upload(client, case_id, "contract.txt", "The contract was signed on June 4.")
    body = client.post(
        f"/api/cases/{case_id}/retrieve", json={"query": "contract", "limit": 10}
    ).json()
    assert body["count"] >= 1
    assert body["results"][0]["canonical_id"].startswith("canonical_")


def test_ask_returns_supported_or_no_support_without_mutation(
    client: TestClient,
) -> None:
    case_id = client.post("/api/cases", json={"name": "Ask"}).json()["case_id"]
    _upload(client, case_id, "june.txt", "The payment was issued on June 12.")

    supported = client.post(
        f"/api/cases/{case_id}/ask", json={"question": "June"}
    ).json()
    assert supported["status"] in ("SUPPORTED", "NO_SUPPORT")
    assert supported["question"] == "June"

    before = client.get(f"/api/cases/{case_id}").json()
    client.post(f"/api/cases/{case_id}/ask", json={"question": "June"})
    after = client.get(f"/api/cases/{case_id}").json()
    assert before == after


def test_ask_no_support_remains_explicit(client: TestClient) -> None:
    case_id = client.post("/api/cases", json={"name": "Empty"}).json()["case_id"]
    body = client.post(
        f"/api/cases/{case_id}/ask", json={"question": "anything"}
    ).json()
    assert body["status"] == "NO_SUPPORT"
    assert body["answer"] == ""
    assert body["supporting_refs"] == []


def test_report_builds_from_validated_case_state(client: TestClient) -> None:
    case_id = client.post("/api/cases", json={"name": "Report"}).json()["case_id"]
    _upload(client, case_id, "report.txt", "Evidence content for the report.")
    body = client.post(f"/api/cases/{case_id}/report").json()
    assert body["format"] == "markdown"
    assert "# Case Report" in body["content"]


def test_unknown_case_returns_404(client: TestClient) -> None:
    response = client.get("/api/cases/does-not-exist")
    assert response.status_code == 404


def test_frontend_is_served_and_mock_warning_removed(client: TestClient) -> None:
    root = client.get("/")
    assert root.status_code == 200
    assert '<div id="app">' in root.text

    script = client.get("/src/app.js")
    assert script.status_code == 200
    assert "SHERLOCK" in script.text
    assert "not connected" not in script.text
