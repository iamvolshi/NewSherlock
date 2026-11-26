"""Search service: ordering, shapes, ask/batch, auth, path guard, CORS.

Uses a small synthetic corpus (not Frankenstein).
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sherlock import search_index as ix
from sherlock.api import create_app

B = "/api/search"

CORPUS = """Front matter line about the Harbor Ledger.

LETTER 1

To Mrs. Corwin, in Brindle Port. The ship Marlowe sailed from Brindle Port to Karst Island.
Captain Orrin said the voyage would take nine days. Orrin trusted the navigator Pell.

LETTER 2

Pell kept the brass compass in a locked drawer. The compass pointed true north.
Mrs. Corwin wrote to Orrin about the Marlowe and the cargo of copper.

CHAPTER 1

At Karst Island the crew met Dr. Vance, who studied lichen. Vance said the lichen glowed.
Orrin and Pell carried the lichen to the Marlowe. Vance followed Orrin to Brindle Port.
In Brindle Port, Vance showed Mrs. Corwin the glowing lichen. Corwin was amazed by Vance.
"""


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.delenv("SHERLOCK_SEARCH_API_KEY", raising=False)
    with TestClient(create_app(case_store=tmp_path, static_dir=None)) as c:
        yield c


def _case(c: TestClient, cid: str = "demo") -> str:
    assert c.post(f"{B}/cases", json={"case_id": cid, "name": "Demo"}).status_code == 201
    return cid


def _load(c: TestClient, cid: str) -> dict:
    r = c.post(f"{B}/cases/{cid}/load", json={"text": CORPUS, "filename": "harbor.txt"})
    assert r.status_code == 200, r.text
    return r.json()


def test_health(client: TestClient) -> None:
    assert client.get(f"{B}/health").json()["service"] == "sherlock-search"


def test_questions_blocked_until_stages_exist(client: TestClient) -> None:
    cid = _case(client)
    for call in (
        lambda: client.get(f"{B}/cases/{cid}/overview"),
        lambda: client.get(f"{B}/cases/{cid}/nouns"),
        lambda: client.get(f"{B}/cases/{cid}/graph"),
        lambda: client.post(f"{B}/cases/{cid}/ask", json={"question": "Who is Orrin?"}),
        lambda: client.post(f"{B}/cases/{cid}/retrieve", json={"query": "Orrin"}),
        lambda: client.post(f"{B}/cases/{cid}/batch", json={"questions": ["Orrin?"]}),
    ):
        r = call()
        assert r.status_code == 409
        assert r.json()["detail"]["error"] == "stage_incomplete"


def test_stage_order_enforced_and_questions_wait_for_graph(client: TestClient) -> None:
    cid = _case(client)
    # nouns before load/overview is refused
    assert client.post(f"{B}/cases/{cid}/stages/nouns").status_code == 409
    _load(client, cid)
    # re-run overview only: downstream nouns/graph are dropped, so ask is blocked again
    assert client.post(f"{B}/cases/{cid}/stages/overview").status_code == 200
    r = client.post(f"{B}/cases/{cid}/ask", json={"question": "Who is Orrin?"})
    assert r.status_code == 409 and r.json()["detail"]["missing"] == ["nouns", "graph"]
    assert client.post(f"{B}/cases/{cid}/stages/graph").status_code == 409
    assert client.post(f"{B}/cases/{cid}/stages/nouns").status_code == 200
    assert client.post(f"{B}/cases/{cid}/stages/graph").status_code == 200
    assert client.post(f"{B}/cases/{cid}/ask", json={"question": "Who is Orrin?"}).status_code == 200


def test_load_registers_erie_evidence_and_builds_views(client: TestClient) -> None:
    cid = _case(client)
    st = _load(client, cid)
    assert st["ready"] is True
    assert len(st["erie_evidence_ids"]) == 1 and st["entry_count"] >= 4
    ov = client.get(f"{B}/cases/{cid}/overview").json()
    assert [s["name"] for s in ov["sections"]] == ["Front matter", "Letter 1", "Letter 2", "Chapter 1"]
    nouns = {n["noun"]: n for n in client.get(f"{B}/cases/{cid}/nouns").json()["nouns"]}
    assert {"Orrin", "Pell", "Vance", "Marlowe"} <= set(nouns)
    assert nouns["Brindle"]["count"] >= 2
    g = client.get(f"{B}/cases/{cid}/graph").json()
    pairs = {(e["source"], e["target"]) for e in g["edges"]}
    assert ("Orrin", "Pell") in pairs
    assert all(e["source"] < e["target"] and e["kids"] for e in g["edges"])


def test_ask_returns_evidence_in_erie_answer_shape(client: TestClient) -> None:
    cid = _case(client)
    _load(client, cid)
    a = client.post(f"{B}/cases/{cid}/ask", json={"question": "Where did Pell keep the brass compass?"}).json()
    assert a["state"] == "found" and a["status"] == "SUPPORTED"
    p = a["provenance"][0]
    assert {"source", "content", "excerpt", "kid", "authority", "evidence_id", "score"} <= set(p)
    assert "locked drawer" in p["excerpt"] and p["authority"] == 2 and p["source"] == "harbor.txt"
    assert p["evidence_id"]
    miss = client.post(f"{B}/cases/{cid}/ask", json={"question": "What is the speed of a zeppelin?"}).json()
    assert miss["state"] == "not_found" and miss["provenance"] == [] and miss["text"] == ""


def test_batch_keeps_order_and_ids(client: TestClient) -> None:
    cid = _case(client)
    _load(client, cid)
    qs = [{"id": "q1", "question": "Who studied lichen?"}, "What did the compass point to?"]
    r = client.post(f"{B}/cases/{cid}/batch", json={"questions": qs}).json()
    assert r["count"] == 2 and r["answers"][0]["id"] == "q1" and r["answers"][1]["id"] is None
    assert "Vance" in r["answers"][0]["text"]
    assert client.post(f"{B}/cases/{cid}/batch", json={"questions": []}).status_code == 422


def test_retrieve_ranks_passages(client: TestClient) -> None:
    cid = _case(client)
    _load(client, cid)
    r = client.post(f"{B}/cases/{cid}/retrieve", json={"query": "copper cargo", "limit": 2}).json()
    assert r["count"] >= 1 and "copper" in r["results"][0]["excerpt"]


def test_state_survives_new_app_on_same_store(tmp_path: Path) -> None:
    with TestClient(create_app(case_store=tmp_path, static_dir=None)) as c:
        _load(c, _case(c))
    with TestClient(create_app(case_store=tmp_path, static_dir=None)) as c2:
        assert c2.get(f"{B}/cases/demo").json()["ready"] is True


def test_api_key_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SHERLOCK_SEARCH_API_KEY", "k-test")
    with TestClient(create_app(case_store=tmp_path, static_dir=None)) as c:
        assert c.get(f"{B}/health").status_code == 200
        assert c.get(f"{B}/cases").status_code == 401
        assert c.get(f"{B}/cases", headers={"X-API-Key": "k-test"}).status_code == 200


def test_load_path_is_confined_to_corpus_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "h.txt").write_text(CORPUS, encoding="utf-8")
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    monkeypatch.setenv("SHERLOCK_SEARCH_CORPUS_DIR", str(corpus))
    with TestClient(create_app(case_store=tmp_path / "store", static_dir=None)) as c:
        cid = _case(c)
        assert c.post(f"{B}/cases/{cid}/load", json={"path": "../secret.txt"}).status_code == 403
        assert c.post(f"{B}/cases/{cid}/load", json={"path": "missing.txt"}).status_code == 404
        assert c.post(f"{B}/cases/{cid}/load", json={"path": "h.txt"}).json()["ready"] is True


def test_cors_preflight(client: TestClient) -> None:
    r = client.options(
        f"{B}/cases/x/ask",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "*"


def test_unknown_or_bad_case_is_404(client: TestClient) -> None:
    assert client.get(f"{B}/cases/nope").status_code == 404
    assert client.get(f"{B}/cases/..%2Fx").status_code == 404


def test_index_is_deterministic() -> None:
    a = ix.build_entries(CORPUS, "h.txt")
    b = ix.build_entries(CORPUS, "h.txt")
    assert a == b
    assert [h[1]["kid"] for h in ix.search(a, "Vance lichen")] == [h[1]["kid"] for h in ix.search(b, "Vance lichen")]


def test_possessive_counts_as_the_same_noun() -> None:
    text = "LETTER 1\n\nWe met Orrin today. Then Orrin's hat blew off. Pell saw Orrin's boat. Pell left."
    nouns = ix.build_nouns(ix.build_entries(text, "t.txt"), "c")["nouns"]
    assert {n["noun"]: n["count"] for n in nouns}["Orrin"] == 3
    assert not any(n["noun"].endswith("s") and n["noun"].startswith("Orrin") for n in nouns)
