"""Integration tests: Sherlock application API boundary (OCME-019 + OCME-020).

These prove the HTTP surface forwards to the existing Sherlock services
without altering their semantics, and that cases survive process restart
through the durable case library over the existing OCME-015
FileSherlockRepository. The backend owns all case truth, evidence identity,
manifest state, reasoning output, and the report.
"""

from __future__ import annotations

import shutil
from collections.abc import Generator
from pathlib import Path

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
    body = client.post("/api/cases", json={"name": "Test Case"}).json()
    case = str(body["case_id"])
    return case


def _upload(client: TestClient, case_id: str, name: str, content: str) -> None:
    response = client.post(
        f"/api/cases/{case_id}/evidence",
        files={"files": (name, content.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 200, response.text


# --------------------------------------------------------------------------- #
# OCME-019: API boundary over existing services
# --------------------------------------------------------------------------- #


def test_health_endpoint_returns_ok(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert body["service"] == "sherlock"
    assert body["erie_bound"] is True


def test_readiness_endpoint_returns_ship_gate(client: TestClient) -> None:
    response = client.get("/api/readiness")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["service"] == "sherlock"
    assert body["readiness"] == "ready"
    checks = body["checks"]
    assert checks["erie_bound"]["ok"] is True
    assert checks["case_store"]["ok"] is True
    assert checks["export_config"]["ok"] is True
    assert checks["export_config"]["mode"] == "judging_demo_free_export"
    assert checks["routes"]["ok"] is True
    routes = checks["routes"]["required"]
    assert routes["/api/cases/{case_id}/evidence"]["ok"] is True
    assert routes["/api/cases/{case_id}/files"]["ok"] is True
    assert routes["/api/cases/{case_id}/ask"]["ok"] is True
    assert routes["/api/cases/{case_id}/exports/files"]["ok"] is True


def test_create_case_returns_backend_owned_identity(client: TestClient) -> None:
    body = client.post("/api/cases", json={"name": "Project Reconstruction"}).json()
    assert body["case_id"].startswith("investigation_")
    assert body["workspace_id"].startswith("workspace_")
    assert body["name"] == "Project Reconstruction"
    assert body["status"] == "open"


def test_create_case_defaults_name(client: TestClient) -> None:
    body = client.post("/api/cases", json={}).json()
    assert body["name"] == "Untitled Case"


def test_case_snapshot_is_read_only_and_counts(client: TestClient, case_id: str) -> None:
    body = client.get(f"/api/cases/{case_id}").json()
    assert body["case_id"] == case_id
    assert body["evidence_count"] == 0
    assert body["timeline_event_count"] >= 1


def test_evidence_upload_registers_through_sherlock_erie(
    client: TestClient, case_id: str
) -> None:
    _upload(client, case_id, "note.txt", "The contract was signed on June 4.")
    manifest = client.get(f"/api/cases/{case_id}/manifest").json()
    assert manifest["evidence_count"] == 1
    assert manifest["entries"][0]["available"] is True
    assert manifest["entries"][0]["registered"] is True
    assert manifest["integrity"] is True


def test_duplicate_evidence_is_explicit(client: TestClient, case_id: str) -> None:
    _upload(client, case_id, "dup.txt", "duplicate contract text")
    response = client.post(
        f"/api/cases/{case_id}/evidence",
        files={"files": ("dup.txt", b"duplicate contract text", "text/plain")},
    )
    assert response.status_code == 409


def test_retrieve_returns_investigation_scoped_results(
    client: TestClient, case_id: str
) -> None:
    _upload(client, case_id, "contract.txt", "The contract was signed on June 4.")
    body = client.post(
        f"/api/cases/{case_id}/retrieve", json={"query": "contract", "limit": 10}
    ).json()
    assert body["count"] >= 1
    assert body["results"][0]["canonical_id"].startswith("canonical_")


def test_ask_returns_supported_or_no_support_without_mutation(
    client: TestClient, case_id: str
) -> None:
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


def test_ask_no_support_remains_explicit(client: TestClient, case_id: str) -> None:
    body = client.post(
        f"/api/cases/{case_id}/ask", json={"question": "anything"}
    ).json()
    assert body["status"] == "NO_SUPPORT"
    assert body["answer"] == ""
    assert body["supporting_refs"] == []


def test_report_builds_from_validated_case_state(
    client: TestClient, case_id: str
) -> None:
    _upload(client, case_id, "report.txt", "Evidence content for the report.")
    body = client.post(f"/api/cases/{case_id}/report").json()
    assert body["format"] == "markdown"
    assert "# Case Report" in body["content"]


def test_unknown_case_returns_404(client: TestClient) -> None:
    assert client.get("/api/cases/investigation_deadbeefdeadbeef").status_code == 404


def test_frontend_is_served_and_mock_warning_removed(client: TestClient) -> None:
    root = client.get("/")
    assert root.status_code == 200
    assert '<div id="app">' in root.text
    # The authoritative production frontend is served from /public/assets.
    script = client.get("/public/assets/app.js")
    assert script.status_code == 200
    assert "SHERLOCK" in script.text
    assert "not connected" not in script.text


# --------------------------------------------------------------------------- #
# OCME-020: durable case library
# --------------------------------------------------------------------------- #


def test_create_case_persists_to_library(client: TestClient) -> None:
    client.post("/api/cases", json={"name": "Durable"})
    names = {c["name"] for c in client.get("/api/cases").json()["cases"]}
    assert "Durable" in names


def test_list_cases_returns_created_cases(client: TestClient) -> None:
    client.post("/api/cases", json={"name": "First"})
    client.post("/api/cases", json={"name": "Second"})
    names = {c["name"] for c in client.get("/api/cases").json()["cases"]}
    assert {"First", "Second"} <= names


def test_duplicate_case_is_explicit(client: TestClient) -> None:
    client.post("/api/cases", json={"name": "Dup Case"})
    response = client.post("/api/cases", json={"name": "Dup Case"})
    assert response.status_code == 409


def test_save_close_reopen_preserves_manifest(client: TestClient, case_id: str) -> None:
    _upload(client, case_id, "note.txt", "The contract was signed on June 4.")
    assert client.post(f"/api/cases/{case_id}/save").json()["saved"] is True
    client.post(f"/api/cases/{case_id}/close")
    reopened = client.post(f"/api/cases/{case_id}/open").json()
    assert reopened["evidence_count"] == 1
    manifest = client.get(f"/api/cases/{case_id}/manifest").json()
    assert manifest["evidence_count"] == 1
    assert manifest["integrity"] is True


def test_restart_preserves_state(tmp_path: Path) -> None:
    first = create_app(case_store=tmp_path)
    # Tests act as one verified user (ownership gate satisfied by dependency override;
    # Firebase verification does not run offline).
    first.dependency_overrides[get_current_user] = lambda: {
        "uid": "test-user-a", "email": "a@test.example", "name": "Test A"
    }
    with TestClient(first) as c1:
        cid = c1.post("/api/cases", json={"name": "Persistent"}).json()["case_id"]
        c1.post(
            f"/api/cases/{cid}/evidence",
            files={"files": ("note.txt", b"The contract was signed on June 4.", "text/plain")},
        )
        c1.post(f"/api/cases/{cid}/save")

    second = create_app(case_store=tmp_path)
    # Tests act as one verified user (ownership gate satisfied by dependency override;
    # Firebase verification does not run offline).
    second.dependency_overrides[get_current_user] = lambda: {
        "uid": "test-user-a", "email": "a@test.example", "name": "Test A"
    }
    with TestClient(second) as c2:
        names = {c["name"] for c in c2.get("/api/cases").json()["cases"]}
        assert "Persistent" in names
        reopened = c2.post(f"/api/cases/{cid}/open").json()
        assert reopened["evidence_count"] == 1
        manifest = c2.get(f"/api/cases/{cid}/manifest").json()
        assert manifest["integrity"] is True


def test_restart_auto_reopens_persisted_case_for_case_endpoints(tmp_path: Path) -> None:
    first = create_app(case_store=tmp_path)
    # Tests act as one verified user (ownership gate satisfied by dependency override;
    # Firebase verification does not run offline).
    first.dependency_overrides[get_current_user] = lambda: {
        "uid": "test-user-a", "email": "a@test.example", "name": "Test A"
    }
    with TestClient(first) as c1:
        cid = c1.post("/api/cases", json={"name": "Auto Reopen"}).json()["case_id"]
        c1.post(
            f"/api/cases/{cid}/evidence",
            files={"files": ("note.txt", b"The contract was signed on June 4.", "text/plain")},
        )
        c1.post(f"/api/cases/{cid}/save")

    second = create_app(case_store=tmp_path)
    # Tests act as one verified user (ownership gate satisfied by dependency override;
    # Firebase verification does not run offline).
    second.dependency_overrides[get_current_user] = lambda: {
        "uid": "test-user-a", "email": "a@test.example", "name": "Test A"
    }
    with TestClient(second) as c2:
        manifest = c2.get(f"/api/cases/{cid}/manifest")
        assert manifest.status_code == 200, manifest.text
        assert manifest.json()["evidence_count"] == 1

        files = c2.get(f"/api/cases/{cid}/files")
        assert files.status_code == 200, files.text
        assert files.json()["count"] >= 1

        answer = c2.post(f"/api/cases/{cid}/ask", json={"question": "June 4"})
        assert answer.status_code == 200, answer.text
        assert answer.json()["status"] in ("SUPPORTED", "NO_SUPPORT")

        report = c2.post(f"/api/cases/{cid}/report")
        assert report.status_code == 200, report.text
        assert "# Case Report" in report.json()["content"]


def test_open_missing_evidence_fails_explicitly(tmp_path: Path) -> None:
    lib_a = tmp_path / "a"
    app = create_app(case_store=lib_a)
    # Tests act as one verified user (ownership gate satisfied by dependency override;
    # Firebase verification does not run offline).
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": "test-user-a", "email": "a@test.example", "name": "Test A"
    }
    with TestClient(app) as c:
        cid = c.post("/api/cases", json={"name": "X"}).json()["case_id"]
        c.post(
            f"/api/cases/{cid}/evidence",
            files={"files": ("n.txt", b"The contract was signed on June 4.", "text/plain")},
        )
        c.post(f"/api/cases/{cid}/save")
        c.post(f"/api/cases/{cid}/close")

    # lib B shares no evidence store: opening a case whose evidence lives in
    # lib A's store must fail explicitly rather than repair or hide the gap.
    lib_b = tmp_path / "b"
    app_b = create_app(case_store=lib_b)
    # Copy the index entry alongside the repository file so lib B sees the
    # case at all (ownership gate) and the missing-evidence failure is what
    # surfaces.
    from sherlock.case_library import CaseLibrary

    CaseLibrary(lib_b).register(
        cid, name="X", workspace_id="", evidence_count=1, state="closed",
        owner_id="test-user-a",
    )
    # Tests act as one verified user (ownership gate satisfied by dependency override;
    # Firebase verification does not run offline).
    app_b.dependency_overrides[get_current_user] = lambda: {
        "uid": "test-user-a", "email": "a@test.example", "name": "Test A"
    }
    shutil.copyfile(
        lib_a / "cases" / f"case_{cid}.json",
        lib_b / "cases" / f"case_{cid}.json",
    )
    with TestClient(app_b) as c2:
        response = c2.post(f"/api/cases/{cid}/open")
        assert response.status_code == 400
