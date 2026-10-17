"""Tests for OCME-026: the Docket index source/evidence reference filters.

GET /api/cases/{case_id}/dockets gains two exact reference-membership
filters over stored case-local Dockets:

- source_id=<ref> -> Dockets whose stored source_ids contain the ref
- evidence_id=<ref> -> Dockets whose stored member_evidence_ids contain
  the ref

Refs are stripped but never lowercased (ids may be case-sensitive); empty
refs are 400. All filters compose as AND. No store lookups, no content, no
reasoning, no retrieval, no custody, no Docket creation.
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
    body = client.post("/api/cases", json={"name": "Reference Case"}).json()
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
    source_id: str | None = None,
    evidence_id: str | None = None,
) -> Any:
    params: dict[str, str] = {}
    if target is not None:
        params["target"] = target
    if unresolved is not None:
        params["unresolved"] = unresolved
    if status is not None:
        params["status"] = status
    if source_id is not None:
        params["source_id"] = source_id
    if evidence_id is not None:
        params["evidence_id"] = evidence_id
    return client.get(f"/api/cases/{case_id}/dockets", params=params or None)


def _store_path(tmp_path: Path, case_id: str) -> Path:
    return tmp_path / "dockets" / f"case_{case_id}.json"


def _save_dockets(
    tmp_path: Path, case_id: str, dockets: Any
) -> None:
    repository = FileDocketRepository(_store_path(tmp_path, case_id))
    for docket in dockets:
        repository.save(docket)


def _seed_reference_dockets(tmp_path: Path, case_id: str) -> dict[str, Any]:
    """Three overlapping dockets for AND-composition coverage."""
    alpha = create_docket(
        target="alpha",
        evidence_ids=("evidence_abc",),
        source_ids=("source_abc",),
    )
    beta = create_docket(
        target="beta",
        evidence_ids=("evidence_xyz",),
        source_ids=("source_abc",),
        unresolved=("missing_output",),
    )
    gamma = create_docket(
        target="gamma",
        evidence_ids=("evidence_abc",),
        source_ids=("source_xyz",),
    )
    _save_dockets(tmp_path, case_id, (alpha, beta, gamma))
    return {"alpha": alpha, "beta": beta, "gamma": gamma}


class TestReferenceFiltering:
    def test_unfiltered_response_remains_unchanged(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id).json()
        assert set(body) == {"case_id", "count", "dockets"}
        assert body["count"] == 3

    def test_source_id_returns_only_membership_matches(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, source_id="source_abc").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {seeded["alpha"].docket_id, seeded["beta"].docket_id}

    def test_evidence_id_returns_only_membership_matches(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, evidence_id="evidence_abc").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {seeded["alpha"].docket_id, seeded["gamma"].docket_id}

    def test_source_and_evidence_compose_as_and(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_reference_dockets(tmp_path, case_id)
        body = _index(
            client, case_id, source_id="source_abc", evidence_id="evidence_abc"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_target_and_source_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, target="alpha", source_id="source_abc").json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_target_and_evidence_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_reference_dockets(tmp_path, case_id)
        body = _index(
            client, case_id, target="gamma", evidence_id="evidence_abc"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["gamma"].docket_id]

    def test_status_and_source_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, status="resolved", source_id="source_abc").json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_status_and_evidence_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_reference_dockets(tmp_path, case_id)
        body = _index(
            client, case_id, status="unresolved", evidence_id="evidence_xyz"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["beta"].docket_id]

    def test_unresolved_flag_and_source_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_reference_dockets(tmp_path, case_id)
        body = _index(
            client, case_id, unresolved="true", source_id="source_abc"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["beta"].docket_id]

    def test_unresolved_flag_and_evidence_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        body = _index(
            client, case_id, unresolved="true", evidence_id="evidence_abc"
        ).json()
        assert body["count"] == 0

    def test_source_id_no_match_returns_200_count_0(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, source_id="source_missing").json()
        assert body["count"] == 0
        assert body["dockets"] == []

    def test_evidence_id_no_match_returns_200_count_0(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, evidence_id="evidence_missing").json()
        assert body["count"] == 0
        assert body["dockets"] == []

    def test_empty_source_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, source_id="").status_code == 400

    def test_whitespace_source_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, source_id="   ").status_code == 400

    def test_empty_evidence_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, evidence_id="").status_code == 400

    def test_whitespace_evidence_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, evidence_id="   ").status_code == 400


class TestCaseSensitivityAndMetadata:
    def test_source_id_preserves_case(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        docket = create_docket(
            target="case sensitive",
            evidence_ids=(),
            source_ids=("Source_ABC",),
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_id, (docket,))
        matched = _index(client, case_id, source_id="Source_ABC").json()
        assert [e["docket_id"] for e in matched["dockets"]] == [docket.docket_id]
        unmatched = _index(client, case_id, source_id="source_abc").json()
        assert unmatched["count"] == 0

    def test_evidence_id_preserves_case(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        docket = create_docket(
            target="case sensitive",
            evidence_ids=("Evidence_ABC",),
            source_ids=(),
        )
        _save_dockets(tmp_path, case_id, (docket,))
        matched = _index(client, case_id, evidence_id="Evidence_ABC").json()
        assert [e["docket_id"] for e in matched["dockets"]] == [docket.docket_id]
        unmatched = _index(client, case_id, evidence_id="evidence_abc").json()
        assert unmatched["count"] == 0

    def test_filter_metadata_includes_source_id(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, source_id="source_abc").json()
        assert body["filter"] == {"source_id": "source_abc"}

    def test_filter_metadata_includes_evidence_id(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, evidence_id="evidence_abc").json()
        assert body["filter"] == {"evidence_id": "evidence_abc"}

    def test_filter_metadata_composes(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        body = _index(
            client,
            case_id,
            target="beta",
            status="unresolved",
            source_id="source_abc",
            evidence_id="evidence_xyz",
        ).json()
        assert body["filter"] == {
            "target": "beta",
            "status": "unresolved",
            "source_id": "source_abc",
            "evidence_id": "evidence_xyz",
        }

    def test_results_remain_sorted_by_docket_id(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, source_id="source_abc").json()
        ids = [e["docket_id"] for e in body["dockets"]]
        assert len(ids) == 2
        assert ids == sorted(ids)


class TestReferenceOnlyAndReadOnly:
    def test_no_evidence_content_appears(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        body = _index(client, case_id, evidence_id="evidence_abc").json()
        assert CONTENT not in json.dumps(body)

    def test_no_source_content_appears(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        payload = json.dumps(_index(client, case_id, source_id="source_abc").json())
        assert "contract.txt" not in payload
        assert "signed" not in payload

    def test_no_answer_content_appears(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        answer = _ask(client, case_id, "contract")["answer"]
        assert answer
        body = _index(client, case_id, evidence_id="evidence_abc").json()
        assert answer not in json.dumps(body)

    def test_filter_does_not_run_reasoning(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        before = client.get(f"/api/cases/{case_id}").json()
        _index(client, case_id, source_id="source_abc")
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_filter_does_not_run_retrieval(
        self, client: TestClient, case_id: str
    ) -> None:
        before = client.get(f"/api/cases/{case_id}").json()
        body = _index(client, case_id, source_id="source_abc").json()
        assert body["count"] == 0
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_filter_does_not_compute_custody(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, source_id="source_abc").json()
        assert "custody" not in body
        assert "nodes" not in body
        assert "edges" not in body

    def test_filter_does_not_call_provenance_inspection(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_reference_dockets(tmp_path, case_id)
        body = _index(client, case_id, source_id="source_abc").json()
        assert "provenance" not in body
        assert "available" not in body

    def test_filter_does_not_create_or_save_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        store_path = _store_path(tmp_path, case_id)
        assert not store_path.exists()
        body = _index(client, case_id, source_id="source_abc").json()
        assert body["count"] == 0
        assert not store_path.exists()


class TestNoSupportParentAndScoping:
    def test_no_support_docket_remains_included_by_status(
        self, client: TestClient, case_id: str
    ) -> None:
        _upload(client, case_id)
        _ask(client, case_id, "contract")
        no_support = _ask(client, case_id, "zebra")
        assert no_support["status"] == "NO_SUPPORT"
        body = _index(client, case_id, status="unresolved").json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            no_support["provenance"]["docket_id"]
        ]

    def test_no_support_docket_does_not_match_arbitrary_refs(
        self, client: TestClient, case_id: str
    ) -> None:
        _ask(client, case_id, "zebra")
        assert _index(client, case_id, source_id="source_abc").json()["count"] == 0
        assert _index(client, case_id, evidence_id="evidence_abc").json()["count"] == 0

    def test_parent_docket_not_included_unless_own_refs_match(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        parent = create_docket(
            target="parent",
            evidence_ids=(),
            source_ids=("source_parent",),
            allow_empty=True,
        )
        child = create_docket(
            target="child",
            evidence_ids=(),
            source_ids=("source_child",),
            parent_docket_id=parent.docket_id,
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_id, (parent, child))
        body = _index(client, case_id, source_id="source_child").json()
        assert [e["docket_id"] for e in body["dockets"]] == [child.docket_id]

    def test_child_docket_not_included_unless_own_refs_match(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        parent = create_docket(
            target="parent",
            evidence_ids=(),
            source_ids=("source_parent",),
            allow_empty=True,
        )
        child = create_docket(
            target="child",
            evidence_ids=(),
            source_ids=("source_child",),
            parent_docket_id=parent.docket_id,
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_id, (parent, child))
        body = _index(client, case_id, source_id="source_parent").json()
        assert [e["docket_id"] for e in body["dockets"]] == [parent.docket_id]

    def test_case_scoping_prevents_cross_case_leakage(
        self, client: TestClient, tmp_path: Path
    ) -> None:
        case_a = client.post("/api/cases", json={"name": "Case A"}).json()["case_id"]
        case_b = client.post("/api/cases", json={"name": "Case B"}).json()["case_id"]
        docket = create_docket(
            target="alpha",
            evidence_ids=("evidence_abc",),
            source_ids=("source_abc",),
        )
        _save_dockets(tmp_path, case_a, (docket,))
        assert _index(client, case_a, source_id="source_abc").json()["count"] == 1
        assert _index(client, case_b, source_id="source_abc").json()["count"] == 0