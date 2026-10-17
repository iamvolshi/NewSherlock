"""Tests for OCME-027: the Docket index parent/revision filters.

GET /api/cases/{case_id}/dockets gains three flat metadata filters over
stored case-local Dockets:

- parent_docket_id=<id> -> equality with stored parent_docket_id (the
  parent is never loaded or verified)
- has_parent=true|false -> whether stored parent_docket_id is not None
- revision=<int> -> equality with stored revision

parent_docket_id must carry the docket_ prefix; combining it with
has_parent=false is a 400 conflict. revision accepts 0 and positive integers
only. ERIE's Docket model bounds revision to >= 1, so no stored Docket can
have revision 0: a revision=0 filter is a valid 200-empty result. No lineage
traversal, no custody, no parent lookup, no revision reconstruction.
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
    body = client.post("/api/cases", json={"name": "Lineage Case"}).json()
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
    parent_docket_id: str | None = None,
    has_parent: str | None = None,
    revision: str | None = None,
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
    if parent_docket_id is not None:
        params["parent_docket_id"] = parent_docket_id
    if has_parent is not None:
        params["has_parent"] = has_parent
    if revision is not None:
        params["revision"] = revision
    return client.get(f"/api/cases/{case_id}/dockets", params=params or None)


def _store_path(tmp_path: Path, case_id: str) -> Path:
    return tmp_path / "dockets" / f"case_{case_id}.json"


def _save_dockets(tmp_path: Path, case_id: str, dockets: Any) -> None:
    repository = FileDocketRepository(_store_path(tmp_path, case_id))
    for docket in dockets:
        repository.save(docket)


def _seed_lineage(
    client: TestClient, tmp_path: Path, case_id: str
) -> dict[str, Any]:
    """A root parent, one child, plus ask-created root Dockets."""
    parent = create_docket(
        target="root parent",
        evidence_ids=("evidence_parent",),
        source_ids=("source_parent",),
    )
    child = create_docket(
        target="child",
        evidence_ids=("evidence_child",),
        source_ids=("source_child",),
        parent_docket_id=parent.docket_id,
        unresolved=("missing_output",),
    )
    _save_dockets(tmp_path, case_id, (parent, child))
    _upload(client, case_id)
    supported = _ask(client, case_id, "contract")
    assert supported["status"] == "SUPPORTED"
    return {
        "parent": parent,
        "child": child,
        "ask_docket_id": supported["provenance"]["docket_id"],
    }


def _parent_with_letters() -> Any:
    for target in ("a", "b", "c", "d", "e", "f", "g", "h"):
        docket = create_docket(target=target, evidence_ids=(), allow_empty=True)
        if any(char in "abcdef" for char in docket.docket_id):
            return docket
    raise AssertionError("no letter-containing docket id found")


class TestParentFilter:
    def test_unfiltered_response_remains_unchanged(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id).json()
        assert set(body) == {"case_id", "count", "dockets"}
        assert body["count"] == 3

    def test_parent_docket_id_returns_only_matching_children(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client, case_id, parent_docket_id=seeded["parent"].docket_id
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_parent_docket_id_no_match_returns_200_count_0(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client, case_id, parent_docket_id="docket_0123456789abcdef"
        ).json()
        assert body["count"] == 0
        assert body["dockets"] == []

    def test_parent_docket_id_trims_whitespace(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client,
            case_id,
            parent_docket_id=f"  {seeded['parent'].docket_id}  ",
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_parent_docket_id_preserves_case(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        parent = _parent_with_letters()
        child = create_docket(
            target="case child",
            evidence_ids=(),
            parent_docket_id=parent.docket_id,
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_id, (parent, child))
        matched = _index(
            client, case_id, parent_docket_id=parent.docket_id
        ).json()
        assert [e["docket_id"] for e in matched["dockets"]] == [child.docket_id]
        shifted_hash = "docket_" + parent.docket_id[len("docket_"):].upper()
        unmatched = _index(client, case_id, parent_docket_id=shifted_hash).json()
        assert unmatched["count"] == 0
        full_upper = _index(
            client, case_id, parent_docket_id=parent.docket_id.upper()
        )
        assert full_upper.status_code == 400

    def test_empty_parent_docket_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, parent_docket_id="").status_code == 400

    def test_whitespace_parent_docket_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, parent_docket_id="   ").status_code == 400

    def test_malformed_parent_docket_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        for bad in ("not_a_docket", "evidence_abc", "docket"):
            assert _index(client, case_id, parent_docket_id=bad).status_code == 400


class TestHasParentFilter:
    def test_has_parent_true_returns_only_child_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, has_parent="true").json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_has_parent_false_returns_only_root_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, has_parent="false").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {
            seeded["parent"].docket_id,
            seeded["ask_docket_id"],
        }

    def test_has_parent_invalid_token_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        for token in ("yes", "no", "1", "0", "maybe"):
            assert _index(client, case_id, has_parent=token).status_code == 400

    def test_has_parent_empty_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, has_parent="").status_code == 400
        assert _index(client, case_id, has_parent="  ").status_code == 400

    def test_parent_docket_id_with_has_parent_true_works(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client,
            case_id,
            parent_docket_id=seeded["parent"].docket_id,
            has_parent="true",
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_parent_docket_id_with_has_parent_false_returns_400(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        response = _index(
            client,
            case_id,
            parent_docket_id=seeded["parent"].docket_id,
            has_parent="false",
        )
        assert response.status_code == 400


class TestRevisionFilter:
    def test_revision_0_returns_only_revision_0_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        # ERIE's Docket model bounds revision to >= 1, so no stored Docket
        # can carry revision 0: this is an honest 200-empty result.
        _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, revision="0").json()
        assert body["count"] == 0
        assert body["dockets"] == []

    def test_revision_1_returns_only_revision_1_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, revision="1").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {
            seeded["parent"].docket_id,
            seeded["child"].docket_id,
            seeded["ask_docket_id"],
        }

    def test_revision_no_match_returns_200_count_0(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, revision="7").json()
        assert body["count"] == 0
        assert body["dockets"] == []

    def test_revision_negative_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, revision="-1").status_code == 400

    def test_revision_float_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, revision="1.0").status_code == 400

    def test_revision_empty_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, revision="").status_code == 400

    def test_revision_whitespace_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, revision="   ").status_code == 400

    def test_revision_non_numeric_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, revision="abc").status_code == 400


class TestCompositionAndMetadata:
    def test_parent_and_revision_filters_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client,
            case_id,
            parent_docket_id=seeded["parent"].docket_id,
            revision="1",
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_has_parent_and_revision_filters_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, has_parent="false", revision="1").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert seeded["parent"].docket_id in ids
        assert seeded["child"].docket_id not in ids

    def test_target_and_parent_filters_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client,
            case_id,
            target="child",
            parent_docket_id=seeded["parent"].docket_id,
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_status_and_parent_filters_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client,
            case_id,
            status="unresolved",
            parent_docket_id=seeded["parent"].docket_id,
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_source_and_parent_filters_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client,
            case_id,
            source_id="source_child",
            parent_docket_id=seeded["parent"].docket_id,
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_evidence_and_parent_filters_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client,
            case_id,
            evidence_id="evidence_child",
            parent_docket_id=seeded["parent"].docket_id,
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_source_and_revision_filters_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client, case_id, source_id="source_child", revision="1"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_evidence_and_revision_filters_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client, case_id, evidence_id="evidence_child", revision="1"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [
            seeded["child"].docket_id
        ]

    def test_filter_metadata_includes_parent_docket_id(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client, case_id, parent_docket_id=seeded["parent"].docket_id
        ).json()
        assert body["filter"] == {"parent_docket_id": seeded["parent"].docket_id}

    def test_filter_metadata_includes_has_parent(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, has_parent="false").json()
        assert body["filter"] == {"has_parent": False}

    def test_filter_metadata_includes_revision(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, revision="1").json()
        assert body["filter"] == {"revision": 1}

    def test_full_filter_metadata_composes(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(
            client,
            case_id,
            target="child",
            status="unresolved",
            source_id="source_child",
            evidence_id="evidence_child",
            parent_docket_id=seeded["parent"].docket_id,
            revision="1",
        ).json()
        assert body["filter"] == {
            "target": "child",
            "status": "unresolved",
            "source_id": "source_child",
            "evidence_id": "evidence_child",
            "parent_docket_id": seeded["parent"].docket_id,
            "revision": 1,
        }

    def test_results_remain_sorted_by_docket_id(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        parent = create_docket(
            target="multi parent", evidence_ids=(), allow_empty=True
        )
        child_a = create_docket(
            target="child a",
            evidence_ids=(),
            parent_docket_id=parent.docket_id,
            allow_empty=True,
        )
        child_b = create_docket(
            target="child b",
            evidence_ids=(),
            parent_docket_id=parent.docket_id,
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_id, (parent, child_a, child_b))
        body = _index(
            client, case_id, parent_docket_id=parent.docket_id
        ).json()
        ids = [e["docket_id"] for e in body["dockets"]]
        assert len(ids) == 2
        assert ids == sorted(ids)


class TestReferenceOnlyAndReadOnly:
    def test_no_evidence_content_appears(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, has_parent="true").json()
        assert CONTENT not in json.dumps(body)

    def test_no_source_content_appears(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        payload = json.dumps(_index(client, case_id, revision="1").json())
        assert "contract.txt" not in payload
        assert "signed" not in payload

    def test_no_answer_content_appears(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        answer = _ask(client, case_id, "contract")["answer"]
        assert answer
        body = _index(client, case_id, has_parent="false").json()
        assert answer not in json.dumps(body)

    def test_filter_does_not_run_reasoning(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        before = client.get(f"/api/cases/{case_id}").json()
        _index(client, case_id, has_parent="true")
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_filter_does_not_run_retrieval(
        self, client: TestClient, case_id: str
    ) -> None:
        before = client.get(f"/api/cases/{case_id}").json()
        body = _index(client, case_id, revision="1").json()
        assert body["count"] == 0
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_filter_does_not_compute_custody(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, has_parent="true").json()
        assert "custody" not in body
        assert "nodes" not in body
        assert "edges" not in body

    def test_filter_does_not_call_provenance_inspection(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, revision="1").json()
        assert "provenance" not in body
        assert "available" not in body

    def test_filter_does_not_create_or_save_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        store_path = _store_path(tmp_path, case_id)
        assert not store_path.exists()
        body = _index(client, case_id, has_parent="false").json()
        assert body["count"] == 0
        assert not store_path.exists()


class TestParentChildAndScoping:
    def test_parent_docket_not_included_unless_own_fields_match(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, has_parent="true").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert seeded["parent"].docket_id not in ids
        assert seeded["child"].docket_id in ids

    def test_child_docket_not_included_unless_own_fields_match(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_lineage(client, tmp_path, case_id)
        body = _index(client, case_id, has_parent="false").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert seeded["child"].docket_id not in ids
        assert seeded["parent"].docket_id in ids

    def test_case_scoping_prevents_cross_case_leakage(
        self, client: TestClient, tmp_path: Path
    ) -> None:
        case_a = client.post("/api/cases", json={"name": "Case A"}).json()["case_id"]
        case_b = client.post("/api/cases", json={"name": "Case B"}).json()["case_id"]
        parent = create_docket(target="root parent", evidence_ids=(), allow_empty=True)
        child = create_docket(
            target="child",
            evidence_ids=(),
            parent_docket_id=parent.docket_id,
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_a, (parent, child))
        assert (
            _index(client, case_a, parent_docket_id=parent.docket_id).json()["count"]
            == 1
        )
        assert (
            _index(client, case_b, parent_docket_id=parent.docket_id).json()["count"]
            == 0
        )