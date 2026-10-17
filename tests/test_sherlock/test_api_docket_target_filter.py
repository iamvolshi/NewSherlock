"""Tests for OCME-024: the Docket index target filter.

GET /api/cases/{case_id}/dockets?target=<target> filters stored case-local
Dockets by deterministic exact match on the stored Docket target after
minimal normalization (strip + lowercase, matching ERIE Docket target
canonicalization). Unfiltered responses keep the exact OCME-023 shape; only
filtered responses add the ``filter`` metadata block.

The filter is a flat metadata filter: no reasoning, no retrieval, no custody
traversal, no content, no Docket creation. Empty target -> 400, unknown case
-> 404, broken store -> 400, no matches -> 200 with count 0.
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
    body = client.post("/api/cases", json={"name": "Filter Case"}).json()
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
    client: TestClient, case_id: str, target: str | None = None
) -> Any:
    params = {"target": target} if target is not None else None
    return client.get(f"/api/cases/{case_id}/dockets", params=params)


def _store_path(tmp_path: Path, case_id: str) -> Path:
    return tmp_path / "dockets" / f"case_{case_id}.json"


class TestFiltering:
    def test_unfiltered_response_remains_unchanged(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        _ask(client, case_id, "zebra")
        body = _index(client, case_id).json()
        assert set(body) == {"case_id", "count", "dockets"}
        assert body["count"] == 2

    def test_target_filter_returns_only_matching_dockets(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        _ask(client, case_id, "zebra")
        body = _index(client, case_id, target="contract").json()
        assert body["count"] == 1
        assert body["dockets"][0]["target"] == "contract"

    def test_target_filter_returns_count(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        _ask(client, case_id, "contract")
        body = _index(client, case_id, target="contract").json()
        assert body["count"] == 1
        assert len(body["dockets"]) == body["count"]

    def test_target_filter_includes_filter_metadata(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        body = _index(client, case_id, target="contract").json()
        assert body["filter"] == {"target": "contract"}

    def test_target_filter_with_no_matches_returns_200_count_0(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        response = _index(client, case_id, target="missing target")
        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 0
        assert body["dockets"] == []
        assert body["filter"] == {"target": "missing target"}

    def test_target_filter_trims_whitespace(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        body = _index(client, case_id, target="  contract  ").json()
        assert body["count"] == 1
        assert body["filter"] == {"target": "contract"}

    def test_target_filter_lowercases(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        body = _index(client, case_id, target="CONTRACT").json()
        assert body["count"] == 1
        assert body["dockets"][0]["target"] == "contract"

    def test_results_remain_sorted_by_docket_id(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        repository = FileDocketRepository(_store_path(tmp_path, case_id))
        for evidence_id in ("canonical_zzz", "canonical_aaa"):
            repository.save(
                create_docket(
                    target="shared target",
                    evidence_ids=(evidence_id,),
                )
            )
        body = _index(client, case_id, target="shared target").json()
        ids = [entry["docket_id"] for entry in body["dockets"]]
        assert len(ids) == 2
        assert ids == sorted(ids)


class TestErrorHandling:
    def test_empty_target_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, target="").status_code == 400

    def test_whitespace_only_target_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, target="   ").status_code == 400

    def test_unknown_case_returns_404(self, client: TestClient) -> None:
        response = _index(client, "investigation_deadbeefdeadbeef", target="contract")
        assert response.status_code == 404

    def test_broken_docket_store_returns_400(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        _store_path(tmp_path, case_id).write_text("not json{{{", encoding="utf-8")
        assert _index(client, case_id, target="contract").status_code == 400


class TestReferenceOnlyAndReadOnly:
    def test_no_evidence_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        body = _index(client, case_id, target="contract").json()
        assert CONTENT not in json.dumps(body)

    def test_no_source_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        payload = json.dumps(_index(client, case_id, target="contract").json())
        assert "contract.txt" not in payload
        assert "signed" not in payload

    def test_no_answer_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        answer = _ask(client, case_id, "contract")["answer"]
        assert answer
        body = _index(client, case_id, target="contract").json()
        assert answer not in json.dumps(body)

    def test_filter_does_not_run_reasoning(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        before = client.get(f"/api/cases/{case_id}").json()
        _index(client, case_id, target="contract")
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_filter_does_not_run_retrieval(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        before = client.get(f"/api/cases/{case_id}").json()
        body = _index(client, case_id, target="contract").json()
        assert body["count"] == 0
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_filter_does_not_compute_custody(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        body = _index(client, case_id, target="contract").json()
        assert "custody" not in body
        assert "nodes" not in body
        assert "edges" not in body

    def test_filter_does_not_create_or_save_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        store_path = _store_path(tmp_path, case_id)
        assert not store_path.exists()
        body = _index(client, case_id, target="contract").json()
        assert body["count"] == 0
        assert not store_path.exists()


class TestNoSupportParentAndScoping:
    def test_no_support_docket_is_filterable_by_target(
        self, client: TestClient, case_id: str
    ) -> None:
        asked = _ask(client, case_id, "zebra")
        assert asked["status"] == "NO_SUPPORT"
        body = _index(client, case_id, target="zebra").json()
        assert body["count"] == 1
        entry = body["dockets"][0]
        assert entry["member_evidence_ids"] == []
        assert entry["unresolved"] == ["no_support:zebra"]

    def test_parent_docket_not_included_unless_own_target_matches(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        repository = FileDocketRepository(_store_path(tmp_path, case_id))
        parent = create_docket(target="parent target", evidence_ids=(), allow_empty=True)
        child = create_docket(
            target="child target",
            evidence_ids=(),
            parent_docket_id=parent.docket_id,
            allow_empty=True,
        )
        repository.save(parent)
        repository.save(child)

        child_body = _index(client, case_id, target="child target").json()
        child_ids = {entry["docket_id"] for entry in child_body["dockets"]}
        assert child.docket_id in child_ids
        assert parent.docket_id not in child_ids

        parent_body = _index(client, case_id, target="parent target").json()
        parent_ids = {entry["docket_id"] for entry in parent_body["dockets"]}
        assert parent.docket_id in parent_ids
        assert child.docket_id not in parent_ids

    def test_case_scoping_prevents_cross_case_target_leakage(
        self, client: TestClient
    ) -> None:
        case_a = client.post("/api/cases", json={"name": "Case A"}).json()["case_id"]
        case_b = client.post("/api/cases", json={"name": "Case B"}).json()["case_id"]
        _upload(client, case_a)
        _ask(client, case_a, "contract")
        assert _index(client, case_a, target="contract").json()["count"] == 1
        assert _index(client, case_b, target="contract").json()["count"] == 0

    def test_unfiltered_index_still_works_after_filtering(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        _ask(client, case_id, "zebra")
        filtered = _index(client, case_id, target="contract").json()
        unfiltered = _index(client, case_id).json()
        assert filtered["count"] == 1
        assert unfiltered["count"] == 2
        assert "filter" not in unfiltered