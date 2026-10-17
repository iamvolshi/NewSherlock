"""Tests for OCME-028: the Docket index retrieval-context/derived-output
filters.

GET /api/cases/{case_id}/dockets gains four flat metadata/reference filters
over stored case-local Dockets:

- retrieval_context_id=<ref> -> equality with stored retrieval_context_id
  (the context is never loaded or verified)
- has_retrieval_context=true|false -> whether stored retrieval_context_id
  is not None
- derived_output_id=<ref> -> membership in stored derived_output_ids (the
  output is never loaded or verified)
- has_derived_outputs=true|false -> whether stored derived_output_ids is
  non-empty

Refs are stripped but never lowercased; empty refs are 400. Supplying a
specific ref together with its conflicting has_* flag is a 400. No lookup,
no replay, no content, no reasoning, no retrieval, no custody.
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
    body = client.post("/api/cases", json={"name": "Context Case"}).json()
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
    retrieval_context_id: str | None = None,
    has_retrieval_context: str | None = None,
    derived_output_id: str | None = None,
    has_derived_outputs: str | None = None,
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
    if retrieval_context_id is not None:
        params["retrieval_context_id"] = retrieval_context_id
    if has_retrieval_context is not None:
        params["has_retrieval_context"] = has_retrieval_context
    if derived_output_id is not None:
        params["derived_output_id"] = derived_output_id
    if has_derived_outputs is not None:
        params["has_derived_outputs"] = has_derived_outputs
    return client.get(f"/api/cases/{case_id}/dockets", params=params or None)


def _store_path(tmp_path: Path, case_id: str) -> Path:
    return tmp_path / "dockets" / f"case_{case_id}.json"


def _save_dockets(tmp_path: Path, case_id: str, dockets: Any) -> None:
    repository = FileDocketRepository(_store_path(tmp_path, case_id))
    for docket in dockets:
        repository.save(docket)


def _seed_contexts(tmp_path: Path, case_id: str) -> dict[str, Any]:
    """Three dockets: full context+output, empty, and output-only."""
    alpha = create_docket(
        target="alpha",
        evidence_ids=("evidence_abc",),
        source_ids=("source_abc",),
        retrieval_context_id="retrieval_abc",
        derived_output_ids=("output_abc",),
    )
    beta = create_docket(target="beta", evidence_ids=(), allow_empty=True)
    delta = create_docket(
        target="delta",
        evidence_ids=(),
        derived_output_ids=("output_abc",),
        allow_empty=True,
    )
    _save_dockets(tmp_path, case_id, (alpha, beta, delta))
    return {"alpha": alpha, "beta": beta, "delta": delta}


class TestRetrievalContextFilter:
    def test_unfiltered_response_remains_unchanged(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id).json()
        assert set(body) == {"case_id", "count", "dockets"}
        assert body["count"] == 3

    def test_retrieval_context_id_returns_only_matching(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, retrieval_context_id="retrieval_abc").json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_retrieval_context_id_no_match_returns_200_count_0(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, retrieval_context_id="retrieval_missing").json()
        assert body["count"] == 0
        assert body["dockets"] == []

    def test_retrieval_context_id_trims_whitespace(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, retrieval_context_id="  retrieval_abc  ").json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_retrieval_context_id_preserves_case(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        docket = create_docket(
            target="case context",
            evidence_ids=(),
            retrieval_context_id="Retrieval_ABC",
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_id, (docket,))
        matched = _index(client, case_id, retrieval_context_id="Retrieval_ABC").json()
        assert [e["docket_id"] for e in matched["dockets"]] == [docket.docket_id]
        unmatched = _index(client, case_id, retrieval_context_id="retrieval_abc").json()
        assert unmatched["count"] == 0

    def test_empty_retrieval_context_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, retrieval_context_id="").status_code == 400

    def test_whitespace_retrieval_context_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, retrieval_context_id="   ").status_code == 400

    def test_has_retrieval_context_true_returns_only_context_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, has_retrieval_context="true").json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_has_retrieval_context_false_returns_only_contextless_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, has_retrieval_context="false").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {seeded["beta"].docket_id, seeded["delta"].docket_id}

    def test_has_retrieval_context_invalid_token_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        for token in ("yes", "no", "1", "0", "maybe"):
            assert (
                _index(client, case_id, has_retrieval_context=token).status_code == 400
            )

    def test_has_retrieval_context_empty_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, has_retrieval_context="").status_code == 400
        assert _index(client, case_id, has_retrieval_context="  ").status_code == 400

    def test_retrieval_context_id_with_has_retrieval_context_true_works(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client,
            case_id,
            retrieval_context_id="retrieval_abc",
            has_retrieval_context="true",
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_retrieval_context_id_with_has_retrieval_context_false_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        response = _index(
            client,
            case_id,
            retrieval_context_id="retrieval_abc",
            has_retrieval_context="false",
        )
        assert response.status_code == 400


class TestDerivedOutputFilter:
    def test_derived_output_id_returns_only_membership_matches(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, derived_output_id="output_abc").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {seeded["alpha"].docket_id, seeded["delta"].docket_id}

    def test_derived_output_id_no_match_returns_200_count_0(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, derived_output_id="output_missing").json()
        assert body["count"] == 0
        assert body["dockets"] == []

    def test_derived_output_id_trims_whitespace(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, derived_output_id="  output_abc  ").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {seeded["alpha"].docket_id, seeded["delta"].docket_id}

    def test_derived_output_id_preserves_case(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        docket = create_docket(
            target="case output",
            evidence_ids=(),
            derived_output_ids=("Output_ABC",),
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_id, (docket,))
        matched = _index(client, case_id, derived_output_id="Output_ABC").json()
        assert [e["docket_id"] for e in matched["dockets"]] == [docket.docket_id]
        unmatched = _index(client, case_id, derived_output_id="output_abc").json()
        assert unmatched["count"] == 0

    def test_empty_derived_output_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, derived_output_id="").status_code == 400

    def test_whitespace_derived_output_id_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, derived_output_id="   ").status_code == 400

    def test_has_derived_outputs_true_returns_only_output_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, has_derived_outputs="true").json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {seeded["alpha"].docket_id, seeded["delta"].docket_id}

    def test_has_derived_outputs_false_returns_only_outputless_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, has_derived_outputs="false").json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["beta"].docket_id]

    def test_has_derived_outputs_invalid_token_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        for token in ("yes", "no", "1", "0", "maybe"):
            assert _index(client, case_id, has_derived_outputs=token).status_code == 400

    def test_has_derived_outputs_empty_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        assert _index(client, case_id, has_derived_outputs="").status_code == 400
        assert _index(client, case_id, has_derived_outputs="  ").status_code == 400

    def test_derived_output_id_with_has_derived_outputs_true_works(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client,
            case_id,
            derived_output_id="output_abc",
            has_derived_outputs="true",
        ).json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {seeded["alpha"].docket_id, seeded["delta"].docket_id}

    def test_derived_output_id_with_has_derived_outputs_false_returns_400(
        self, client: TestClient, case_id: str
    ) -> None:
        response = _index(
            client,
            case_id,
            derived_output_id="output_abc",
            has_derived_outputs="false",
        )
        assert response.status_code == 400


class TestCompositionAndMetadata:
    def test_retrieval_context_and_derived_output_compose_as_and(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client,
            case_id,
            retrieval_context_id="retrieval_abc",
            derived_output_id="output_abc",
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_target_and_retrieval_context_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client, case_id, target="alpha", retrieval_context_id="retrieval_abc"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_status_and_retrieval_context_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client, case_id, status="resolved", retrieval_context_id="retrieval_abc"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_source_and_retrieval_context_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client,
            case_id,
            source_id="source_abc",
            retrieval_context_id="retrieval_abc",
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_evidence_and_retrieval_context_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client,
            case_id,
            evidence_id="evidence_abc",
            retrieval_context_id="retrieval_abc",
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_parent_and_retrieval_context_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        parent = create_docket(target="ctx parent", evidence_ids=(), allow_empty=True)
        child = create_docket(
            target="ctx child",
            evidence_ids=(),
            retrieval_context_id="retrieval_abc",
            parent_docket_id=parent.docket_id,
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_id, (parent, child))
        body = _index(
            client,
            case_id,
            parent_docket_id=parent.docket_id,
            retrieval_context_id="retrieval_abc",
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [child.docket_id]

    def test_revision_and_retrieval_context_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client, case_id, revision="1", retrieval_context_id="retrieval_abc"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_target_and_derived_output_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client, case_id, target="delta", derived_output_id="output_abc"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["delta"].docket_id]

    def test_status_and_derived_output_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client, case_id, status="resolved", derived_output_id="output_abc"
        ).json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {seeded["alpha"].docket_id, seeded["delta"].docket_id}

    def test_source_and_derived_output_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client, case_id, source_id="source_abc", derived_output_id="output_abc"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_evidence_and_derived_output_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client, case_id, evidence_id="evidence_abc", derived_output_id="output_abc"
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_parent_and_derived_output_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        parent = create_docket(target="out parent", evidence_ids=(), allow_empty=True)
        child = create_docket(
            target="out child",
            evidence_ids=(),
            derived_output_ids=("output_abc",),
            parent_docket_id=parent.docket_id,
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_id, (parent, child))
        body = _index(
            client,
            case_id,
            parent_docket_id=parent.docket_id,
            derived_output_id="output_abc",
        ).json()
        assert [e["docket_id"] for e in body["dockets"]] == [child.docket_id]

    def test_revision_and_derived_output_compose(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client, case_id, revision="1", derived_output_id="output_abc"
        ).json()
        ids = {e["docket_id"] for e in body["dockets"]}
        assert ids == {seeded["alpha"].docket_id, seeded["delta"].docket_id}

    def test_filter_metadata_includes_retrieval_context_id(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, retrieval_context_id="retrieval_abc").json()
        assert body["filter"] == {"retrieval_context_id": "retrieval_abc"}

    def test_filter_metadata_includes_has_retrieval_context(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, has_retrieval_context="false").json()
        assert body["filter"] == {"has_retrieval_context": False}

    def test_filter_metadata_includes_derived_output_id(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, derived_output_id="output_abc").json()
        assert body["filter"] == {"derived_output_id": "output_abc"}

    def test_filter_metadata_includes_has_derived_outputs(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, has_derived_outputs="true").json()
        assert body["filter"] == {"has_derived_outputs": True}

    def test_full_filter_metadata_composes(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        seeded = _seed_contexts(tmp_path, case_id)
        body = _index(
            client,
            case_id,
            target="alpha",
            status="resolved",
            source_id="source_abc",
            evidence_id="evidence_abc",
            parent_docket_id=None,
            revision="1",
            retrieval_context_id="retrieval_abc",
            derived_output_id="output_abc",
        ).json()
        assert body["filter"] == {
            "target": "alpha",
            "status": "resolved",
            "source_id": "source_abc",
            "evidence_id": "evidence_abc",
            "revision": 1,
            "retrieval_context_id": "retrieval_abc",
            "derived_output_id": "output_abc",
        }
        assert [e["docket_id"] for e in body["dockets"]] == [seeded["alpha"].docket_id]

    def test_results_remain_sorted_by_docket_id(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, derived_output_id="output_abc").json()
        ids = [e["docket_id"] for e in body["dockets"]]
        assert len(ids) == 2
        assert ids == sorted(ids)


class TestReferenceOnlyAndReadOnly:
    def test_no_evidence_content_appears(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, retrieval_context_id="retrieval_abc").json()
        assert CONTENT not in json.dumps(body)

    def test_no_source_content_appears(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        payload = json.dumps(
            _index(client, case_id, derived_output_id="output_abc").json()
        )
        assert "contract.txt" not in payload
        assert "signed" not in payload

    def test_no_answer_content_appears(self, client: TestClient, case_id: str) -> None:
        _upload(client, case_id)
        answer = _ask(client, case_id, "contract")["answer"]
        assert answer
        body = _index(client, case_id, has_derived_outputs="false").json()
        assert answer not in json.dumps(body)

    def test_no_retrieval_context_content_appears(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, retrieval_context_id="retrieval_abc").json()
        payload = json.dumps(body)
        assert "context body" not in payload
        assert "retrieved query text" not in payload

    def test_no_derived_output_content_appears(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, derived_output_id="output_abc").json()
        payload = json.dumps(body)
        assert "output body" not in payload
        assert "report text" not in payload

    def test_filter_does_not_run_reasoning(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        before = client.get(f"/api/cases/{case_id}").json()
        _index(client, case_id, has_retrieval_context="true")
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_filter_does_not_run_retrieval(
        self, client: TestClient, case_id: str
    ) -> None:
        before = client.get(f"/api/cases/{case_id}").json()
        body = _index(client, case_id, has_derived_outputs="true").json()
        assert body["count"] == 0
        after = client.get(f"/api/cases/{case_id}").json()
        assert before == after

    def test_filter_does_not_compute_custody(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, retrieval_context_id="retrieval_abc").json()
        assert "custody" not in body
        assert "nodes" not in body
        assert "edges" not in body

    def test_filter_does_not_call_provenance_inspection(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        _seed_contexts(tmp_path, case_id)
        body = _index(client, case_id, derived_output_id="output_abc").json()
        assert "provenance" not in body
        assert "available" not in body

    def test_filter_does_not_create_or_save_dockets(
        self, client: TestClient, tmp_path: Path, case_id: str
    ) -> None:
        store_path = _store_path(tmp_path, case_id)
        assert not store_path.exists()
        body = _index(client, case_id, has_derived_outputs="false").json()
        assert body["count"] == 0
        assert not store_path.exists()


class TestScoping:
    def test_case_scoping_prevents_cross_case_leakage(
        self, client: TestClient, tmp_path: Path
    ) -> None:
        case_a = client.post("/api/cases", json={"name": "Case A"}).json()["case_id"]
        case_b = client.post("/api/cases", json={"name": "Case B"}).json()["case_id"]
        docket = create_docket(
            target="alpha",
            evidence_ids=(),
            retrieval_context_id="retrieval_abc",
            derived_output_ids=("output_abc",),
            allow_empty=True,
        )
        _save_dockets(tmp_path, case_a, (docket,))
        assert (
            _index(client, case_a, retrieval_context_id="retrieval_abc").json()["count"]
            == 1
        )
        assert (
            _index(client, case_b, retrieval_context_id="retrieval_abc").json()["count"]
            == 0
        )
        assert (
            _index(client, case_b, derived_output_id="output_abc").json()["count"] == 0
        )
