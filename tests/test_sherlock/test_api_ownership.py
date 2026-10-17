"""Ownership contract tests: creator-owned private investigations.

Invariant under test: an authenticated user + ownership grants case access;
possession of a case id alone grants nothing. Ownership comes from the
server-verified identity (Firebase ``uid``), never from client-supplied
fields.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, NoReturn

from fastapi import HTTPException
from fastapi.testclient import TestClient

from sherlock.api import create_app
from sherlock.auth import get_current_user
from sherlock.case_library import CaseLibrary

USER_A = {"uid": "uid-user-a", "email": "a@example.com", "name": "User A"}
USER_B = {"uid": "uid-user-b", "email": "b@example.com", "name": "User B"}


def _app(tmp_path: Path) -> Any:
    app = create_app(case_store=tmp_path)
    # Tests substitute the verified-identity dependency; Firebase's verifier
    # cannot run offline. The override injects exactly the decoded-token shape
    # the dependency produces in production.
    app.dependency_overrides[get_current_user] = lambda: dict(USER_A)
    return app


def _as_user(app: Any, user: dict[str, str]) -> None:
    app.dependency_overrides[get_current_user] = lambda: dict(user)


def _as_anonymous(app: Any) -> None:
    def _deny() -> NoReturn:
        raise HTTPException(status_code=401, detail="authentication required")

    app.dependency_overrides[get_current_user] = _deny


def _create_case(client: TestClient, name: str = "Owned Case") -> str:
    response = client.post("/api/cases", json={"name": name})
    assert response.status_code == 200, response.text
    return str(response.json()["case_id"])


def _upload(client: TestClient, case_id: str, name: str, content: str) -> None:
    response = client.post(
        f"/api/cases/{case_id}/evidence",
        files={"files": (name, content.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 200, response.text


class TestCreation:
    def test_creation_requires_authentication(self, tmp_path: Path) -> None:
        app = _app(tmp_path)
        _as_anonymous(app)
        with TestClient(app) as client:
            response = client.post("/api/cases", json={"name": "Nope"})
            assert response.status_code == 401
            # Nothing was created behind the wall.
            assert library_cases(tmp_path) == []

    def test_owner_is_the_verified_identity(self, tmp_path: Path) -> None:
        app = _app(tmp_path)
        with TestClient(app) as client:
            case_id = _create_case(client)
        meta = CaseLibrary(tmp_path).get_meta(case_id)
        assert meta is not None
        assert meta.owner_id == USER_A["uid"]

    def test_client_cannot_choose_owner(self, tmp_path: Path) -> None:
        app = _app(tmp_path)
        with TestClient(app) as client:
            response = client.post(
                "/api/cases",
                json={"name": "Hijack", "owner_id": USER_B["uid"]},
            )
            assert response.status_code == 200
            case_id = str(response.json()["case_id"])
        meta = CaseLibrary(tmp_path).get_meta(case_id)
        assert meta is not None
        assert meta.owner_id == USER_A["uid"]


class TestCrossUserDenied:
    def _setup_owned_case(self, tmp_path: Path) -> tuple[Any, str]:
        app = _app(tmp_path)
        with TestClient(app) as client:
            case_id = _create_case(client)
            _upload(client, case_id, "note.txt", "The contract was signed on June 4.")
            supported = client.post(
                f"/api/cases/{case_id}/ask", json={"question": "contract"}
            ).json()
            assert supported["status"] == "SUPPORTED"
        _as_user(app, USER_B)
        return app, case_id

    def test_user_b_gets_404_on_case_read(self, tmp_path: Path) -> None:
        app, case_id = self._setup_owned_case(tmp_path)
        with TestClient(app) as client:
            assert client.get(f"/api/cases/{case_id}").status_code == 404

    def test_user_b_gets_404_on_case_operations(self, tmp_path: Path) -> None:
        app, case_id = self._setup_owned_case(tmp_path)
        with TestClient(app) as client:
            assert client.get(f"/api/cases/{case_id}/manifest").status_code == 404
            assert client.get(f"/api/cases/{case_id}/files").status_code == 404
            assert client.post(
                f"/api/cases/{case_id}/ask", json={"question": "contract"}
            ).status_code == 404
            assert client.post(
                f"/api/cases/{case_id}/retrieve", json={"query": "contract"}
            ).status_code == 404
            assert client.post(f"/api/cases/{case_id}/report").status_code == 404
            assert client.post(f"/api/cases/{case_id}/open").status_code == 404
            assert client.post(f"/api/cases/{case_id}/save").status_code == 404
            assert client.post(f"/api/cases/{case_id}/close").status_code == 404
            assert client.get(f"/api/cases/{case_id}/dockets").status_code == 404
            assert client.post(
                f"/api/cases/{case_id}/gemini-brief", json={}
            ).status_code == 404
            export = client.post(
                f"/api/cases/{case_id}/exports/files",
                json={"selected_evidence_ids": ["canonical_x"]},
            )
            assert export.status_code in (402, 404)

    def test_user_b_does_not_see_case_in_listing(self, tmp_path: Path) -> None:
        app, case_id = self._setup_owned_case(tmp_path)
        with TestClient(app) as client:
            listing = client.get("/api/cases").json()
            assert all(c["case_id"] != case_id for c in listing["cases"])

    def test_user_b_sees_own_cases(self, tmp_path: Path) -> None:
        app, case_id = self._setup_owned_case(tmp_path)
        with TestClient(app) as client:
            own = _create_case(client, "Belongs To B")
            listing = client.get("/api/cases").json()
            ids = {c["case_id"] for c in listing["cases"]}
            assert own in ids
            assert case_id not in ids


class TestUnauthenticatedDenied:
    def test_unauthenticated_case_operations_401(self, tmp_path: Path) -> None:
        app = _app(tmp_path)
        with TestClient(app) as client:
            case_id = _create_case(client)
        _as_anonymous(app)
        with TestClient(app) as client:
            assert client.get(f"/api/cases/{case_id}").status_code == 401
            assert client.get("/api/cases").status_code == 401
            assert client.get(f"/api/cases/{case_id}/manifest").status_code == 401
            assert client.post(
                f"/api/cases/{case_id}/ask", json={"question": "contract"}
            ).status_code == 401


class TestUnownedLegacyCaseFailsClosed:
    def test_case_without_recorded_owner_is_invisible(self, tmp_path: Path) -> None:
        # Hand-craft a pre-ownership record: library entry with no owner_id.
        library = CaseLibrary(tmp_path)
        library.register(
            "investigation_deadbeefdeadbeef",
            name="Legacy",
            workspace_id="ws",
            evidence_count=0,
            state="closed",
        )
        app = _app(tmp_path)
        with TestClient(app) as client:
            assert (
                client.get("/api/cases/investigation_deadbeefdeadbeef").status_code
                == 404
            )
            listing = client.get("/api/cases").json()
            assert listing["cases"] == []


class TestSemanticContractPreserved:
    def test_supported_and_no_support_semantics_intact_for_owner(
        self, tmp_path: Path
    ) -> None:
        app = _app(tmp_path)
        with TestClient(app) as client:
            case_id = _create_case(client)
            _upload(client, case_id, "note.txt", "The contract was signed on June 4.")
            supported = client.post(
                f"/api/cases/{case_id}/ask", json={"question": "contract"}
            ).json()
            assert supported["status"] == "SUPPORTED"
            assert supported["service_state"] == "ok"
            no_support = client.post(
                f"/api/cases/{case_id}/ask", json={"question": "aircraft"}
            ).json()
            assert no_support["status"] == "NO_SUPPORT"
            assert no_support["service_state"] == "ok"
            assert no_support["answer"] == ""

    def test_auth_failure_is_not_an_epistemic_result(self, tmp_path: Path) -> None:
        app = _app(tmp_path)
        with TestClient(app) as client:
            case_id = _create_case(client)
        _as_anonymous(app)
        with TestClient(app) as client:
            response = client.post(
                f"/api/cases/{case_id}/ask", json={"question": "contract"}
            )
        assert response.status_code == 401
        body = response.json()
        assert body.get("status") != "NO_SUPPORT"
        assert body.get("service_state") != "ok"


def library_cases(root: Path) -> list[str]:
    return [meta.case_id for meta in CaseLibrary(root).list_cases()]
