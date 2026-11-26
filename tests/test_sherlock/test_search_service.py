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


# ---- record-read routes (seam shapes) ----

SEAM_KEYS = {"id", "kid", "subject", "state", "authority", "pool", "k_start", "t_time",
             "e_time", "k_time", "evidence", "reason", "prev_hash"}


def test_record_routes_blocked_until_ready(client: TestClient) -> None:
    cid = _case(client)
    for path in ("entries", "belief-pool?at=1", "chain?kid=1&subject=x", "kidmap"):
        assert client.get(f"{B}/cases/{cid}/{path}").status_code == 409
    assert client.post(f"{B}/cases/{cid}/chat", json={"message": "Orrin"}).status_code == 409
    assert client.post(f"{B}/cases/{cid}/curator/ask", json={"question": "Orrin"}).status_code == 409


def test_entries_belief_pool_chain_kidmap(client: TestClient) -> None:
    cid = _case(client)
    _load(client, cid)
    rows = client.get(f"{B}/cases/{cid}/entries").json()
    assert rows and set(rows[0]) == SEAM_KEYS
    assert [r["kid"] for r in rows] == list(range(1, len(rows) + 1))
    assert rows[0]["prev_hash"] == "" and rows[1]["prev_hash"] and rows[1]["prev_hash"] != rows[2]["prev_hash"]
    assert all(r["state"] == "confirmed" and r["authority"] == 2 and r["pool"] == cid for r in rows)
    loaded = int(rows[0]["k_start"])
    assert len(client.get(f"{B}/cases/{cid}/belief-pool", params={"at": loaded}).json()) == len(rows)
    assert client.get(f"{B}/cases/{cid}/belief-pool", params={"at": loaded - 1}).json() == []
    ch = client.get(f"{B}/cases/{cid}/chain", params={"kid": 2, "subject": rows[1]["subject"]}).json()
    assert [r["kid"] for r in ch] == [2]
    assert client.get(f"{B}/cases/{cid}/chain", params={"kid": 2, "subject": "nope"}).json() == []
    km = client.get(f"{B}/cases/{cid}/kidmap").json()
    assert km["2"] == rows[1]["subject"] and len(km) == len(rows)


def test_lessons_empty_questions_and_record(client: TestClient) -> None:
    cid = _case(client)
    r = client.post(f"{B}/cases/{cid}/load", json={"text": CORPUS, "filename": "harbor.txt",
                                                    "questions": ["Who is Orrin?", {"id": "x", "question": "Where?"}]})
    assert r.status_code == 200
    assert client.get(f"{B}/cases/{cid}/lessons").json() == []
    assert client.get(f"{B}/cases/{cid}/questions").json() == [
        {"id": "1", "question": "Who is Orrin?"}, {"id": "x", "question": "Where?"}]
    rec = client.get(f"{B}/cases/{cid}/record/acct-sherlock-harbor-txt").json()
    assert rec["account_id"] == "acct-sherlock-harbor-txt"
    assert set(rec["fields"]) == {"Front matter", "Letter 1", "Letter 2", "Chapter 1"}
    assert set(rec["fields"]["Letter 1"][0]) == SEAM_KEYS
    assert client.get(f"{B}/cases/{cid}/record/{cid}").status_code == 200
    assert client.get(f"{B}/cases/{cid}/record/acct-other").status_code == 404


def test_questions_empty_when_none_supplied(client: TestClient) -> None:
    cid = _case(client)
    _load(client, cid)
    assert client.get(f"{B}/cases/{cid}/questions").json() == []


def test_chat_is_chatturn_with_links_and_curator_ask_matches_ask(client: TestClient) -> None:
    cid = _case(client)
    _load(client, cid)
    t = client.post(f"{B}/cases/{cid}/chat", json={"message": "Where did Pell keep the brass compass?",
                                                    "persona": "Elara"}).json()
    assert t["known"] is True and t["engines"]["erie"]["state"] == "found"
    reply = t["engines"]["arche"]["reply"]
    assert t["engines"]["katie"] == [] and t["engines"]["lessons_in_prompt"]["injected"] == []
    assert t["links"]
    for ln in t["links"]:
        assert reply[ln["start"]:ln["end"]].startswith(f"[KID {ln['kid']},")
        assert ln["entry_id"] == f"e-{ln['kid']}"
    miss = client.post(f"{B}/cases/{cid}/chat", json={"message": "speed of a zeppelin"}).json()
    assert miss["known"] is False and miss["engines"]["arche"]["reply"] == "" and miss["links"] == []
    q = {"question": "Who studied lichen?"}
    assert client.post(f"{B}/cases/{cid}/curator/ask", json=q).json() == client.post(f"{B}/cases/{cid}/ask", json=q).json()
