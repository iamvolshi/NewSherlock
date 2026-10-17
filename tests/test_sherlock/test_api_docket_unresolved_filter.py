"""Tests for OCME-025: the Docket index unresolved/status filters.

GET /api/cases/{case_id}/dockets gains two derived metadata filters over
stored case-local Dockets:

- unresolved=true|false -> Dockets whose stored unresolved refs are
  non-empty / empty
- status=unresolved|resolved -> a derived alias over the same state
  (there is no stored Docket status field)

Filters compose with the target filter. Invalid tokens, empty values, and
conflicting unresolved/status filters are 400. The unfiltered response shape
stays byte-compatible with OCME-023/024; ``filter`` metadata appears only on
filtered responses and echoes each supplied filter.

No reasoning, no retrieval, no custody, no content, no Docket creation.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from erie.docket import FileDocketRepository, create_docket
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
    body = client.post("/api/cases", json={"name": "Unresolved Case"}).json()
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


def _index(
    client: TestClient,
    case_id: str,
    *,
    target: str | None = None,
    unresolved: str | None = None,
    status: str | None = None,
) -> Any:
    params: dict[str, str] = {}
    if target is not None:
        params["target"] = target
    if unresolved is not None:
        params["unresolved"] = unresolved
    if status is not None:
        params["status"] = status
    return client.get(f"/api/cases/{case_id}/dockets", params=params or None)


def _store_path(tmp_path: Path, case_id: str) -> Path:
    return tmp_path / "dockets" / f"case_{case_id}.json"


def _seed_resolved_and_unresolved(
    client: TestClient, case_id: str
) -> dict[str, str]:
    """One resolved Docket (supported ask) + one unresolved (no-support)."""
    _upload(client, case_id)
    supported = _ask(client, case_id, "contract")
    assert supported["status"] == "SUPPORTED"
    no_support = _ask(client, case_id, "zebra")
    assert no_support["status"] == "NO_SUPPORT"
    return {
        "resolved": str(supported["provenance"]["docket_id"]),
        "unresolved": str(no_support["provenance"]["docket_id"]),
    }


class TestFiltering:
    def test_unfiltered_response_remains_unchanged(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        body = _index(client, case_id).json()
        assert set(body) == {"case_id", "count", "dockets"}
        assert body["count"] == 2

    def test_unresolved_true_returns_only_unresolved_dockets(
        self, client: TestClient, case_id: str
    ) -> None:
        ids = _seed_resolved_and_unresolved(client, case_id)
        body = _index(client, case_id, unresolved="true").json()
        assert [e["docket_id"] for e in body["dockets"]] == [ids["unresolved"]]

    def test_unresolved_false_returns_only_resolved_dockets(
        self, client: TestClient, case_id: str
    ) -> None:
        ids = _seed_resolved_and_unresolved(client, case_id)
        body = _index(client, case_id, unresolved="false").json()
        assert [e["docket_id"] for e in body["dockets"]] == [ids["resolved"]]

    def test_status_unresolved_returns_only_unresolved_dockets(
        self, client: TestClient, case_id: str
    ) -> None:
        ids = _seed_resolved_and_unresolved(client, case_id)
        body = _index(client, case_id, status="unresolved").json()
        assert [e["docket_id"] for e in body["dockets"]] == [ids["unresolved"]]

    def test_status_resolved_returns_only_resolved_dockets(
        self, client: TestClient, case_id: str
    ) -> None:
        ids = _seed_resolved_and_unresolved(client, case_id)
        body = _index(client, case_id, status="resolved").json()
        assert [e["docket_id"] for e in body["dockets"]] == [ids["resolved"]]

    def test_agreeing_unresolved_and_status_filters_work(
        self, client: TestClient, case_id: str
    ) -> None:
        ids = _seed_resolved_and_unresolved(client, case_id)
        body = _index(
            client, case_id, unresolved="true", status="unresolved"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [ids["unresolved"]]
        assert body["filter"] == {"unresolved": True, "status": "unresolved"}

    def test_agreeing_false_resolved_filters_work(
        self, client: TestClient, case_id: str
    ) -> None:
        ids = _seed_resolved_and_unresolved(client, case_id)
        body = _index(
            client, case_id, unresolved="false", status="resolved"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [ids["resolved"]]
        assert body["filter"] == {"unresolved": False, "status": "resolved"}

    def test_unresolved_status_conflict_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        assert (
            _index(client, case_id, unresolved="true", status="resolved").status_code
            == 400
        )
        assert (
            _index(
                client, case_id, unresolved="false", status="unresolved"
            ).status_code
            == 400
        )

    def test_invalid_unresolved_token_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        for token in ("yes", "no", "1", "0", "maybe"):
            assert _index(client, case_id, unresolved=token).status_code == 400

    def test_invalid_status_token_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        for token in ("open", "closed", "supported", "no_support", "pending"):
            assert _index(client, case_id, status=token).status_code == 400

    def test_empty_unresolved_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        assert _index(client, case_id, unresolved="").status_code == 400
        assert _index(client, case_id, unresolved="  ").status_code == 400

    def test_empty_status_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        assert _index(client, case_id, status="").status_code == 400
        assert _index(client, case_id, status="  ").status_code == 400

    def test_filter_metadata_includes_unresolved_when_supplied(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        body = _index(client, case_id, unresolved="true").json()
        assert body["filter"] == {"unresolved": True}

    def test_filter_metadata_includes_status_when_supplied(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        body = _index(client, case_id, status="RESOLVED").json()
        assert body["filter"] == {"status": "resolved"}

    def test_target_and_unresolved_filters_compose(
        self, client: TestClient, case_id: str
    ) -> None:
        ids = _seed_resolved_and_unresolved(client, case_id)
        body = _index(
            client, case_id, target="zebra", unresolved="true"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [ids["unresolved"]]
        assert body["filter"] == {"target": "zebra", "unresolved": True}

    def test_target_and_status_filters_compose(
        self, client: TestClient, case_id: str
    ) -> None:
        ids = _seed_resolved_and_unresolved(client, case_id)
        body = _index(
            client, case_id, target="contract", status="resolved"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [ids["resolved"]]
        empty = _index(client, case_id, target="zebra", status="resolved").json()
        assert empty["count"] == 0
        assert empty["dockets"] == []

    def test_no_matches_returns_200_count_0(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        body = _index(client, case_id, status="unresolved", target="missing").json()
        assert body["count"] == 0
        assert body["dockets"] == []

    def test_results_remain_sorted_by_docket_id(
        self, client: TestClient, case_id: str
    ) -> None:
        _ask(client, case_id, "unicorn")
        _ask(client, case_id, "zebra")
        body = _index(client, case_id, unresolved="true").json()
        ids = [entry["docket_id"] for entry in body["dockets"]]
        assert len(ids) == 2
        assert ids == sorted(ids)


class TestReferenceOnlyAndReadOnly:
    def test_no_evidence_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        body = _index(client, case_id, unresolved="true").json()
        assert CONTENT not in json.dumps(body)

    def test_no_source_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        payload = json.dumps(_index(client, case_id, status="resolved").json())
        assert "contract.txt" not in payload
        assert "signed" not in payload

    def test_no_answer_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        answer = _ask(client, case_id, "contract")["answer"]
        assert answer
        body = _index(client, case_id, status="resolved").json()
        assert answer not in json.dumps(body)

    def test_filter_does_not_run_reasoning(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        before = client.get(f"/api/cases/{case_id}").json()
        _index(client, case_id, status="unresolved")
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_filter_does_not_run_retrieval(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        before = client.get(f"/api/cases/{case_id}").json()
        body = _index(client, case_id, status="unresolved").json()
        assert body["count"] == 0
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_filter_does_not_compute_custody(
        self, client: TestClient, case_id: str
    ) -> None:
        _seed_resolved_and_unresolved(client, case_id)
        body = _index(client, case_id, status="unresolved").json()
        assert "custody" not in body
        assert "nodes" not in body
        assert "edges" not in body

    def test_filter_does_not_create_or_save_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        store_path = _store_path(tmp_path, case_id)
        assert not store_path.exists()
        body = _index(client, case_id, status="resolved").json()
        assert body["count"] == 0
        assert not store_path.exists()


class TestNoSupportParentAndScoping:
    def test_no_support_docket_matches_unresolved_filters(
        self, client: TestClient, case_id: str
    ) -> None:
        ids = _seed_resolved_and_unresolved(client, case_id)
        by_flag = _index(client, case_id, unresolved="true").json()
        assert [e["docket_id"] for e in by_flag["dockets"]] == [ids["unresolved"]]
        entry = by_flag["dockets"][0]
        assert entry["member_evidence_ids"] == []
        assert entry["unresolved"] == ["no_support:zebra"]
        by_status = _index(client, case_id, status="unresolved").json()
        assert [e["docket_id"] for e in by_status["dockets"]] == [ids["unresolved"]]

    def test_parent_docket_included_only_when_own_state_matches(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        repository = FileDocketRepository(_store_path(tmp_path, case_id))
        parent = create_docket(
            target="resolved parent", evidence_ids=(), allow_empty=True
        )
        child = create_docket(
            target="unresolved child",
            evidence_ids=(),
            parent_docket_id=parent.docket_id,
            unresolved=("missing_output",),
            allow_empty=True,
        )
        repository.save(parent)
        repository.save(child)

        unresolved_body = _index(client, case_id, status="unresolved").json()
        unresolved_ids = {e["docket_id"] for e in unresolved_body["dockets"]}
        assert child.docket_id in unresolved_ids
        assert parent.docket_id not in unresolved_ids

        resolved_body = _index(client, case_id, status="resolved").json()
        resolved_ids = {e["docket_id"] for e in resolved_body["dockets"]}
        assert parent.docket_id in resolved_ids
        assert child.docket_id not in resolved_ids

    def test_case_scoping_prevents_cross_case_leakage(
        self, client: TestClient
    ) -> None:
        case_a = client.post("/api/cases", json={"name": "Case A"}).json()["case_id"]
        case_b = client.post("/api/cases", json={"name": "Case B"}).json()["case_id"]
        _seed_resolved_and_unresolved(client, case_a)
        assert _index(client, case_a, status="unresolved").json()["count"] == 1
        assert _index(client, case_b, status="unresolved").json()["count"] == 0