"""Search fixes: K-record retrieval, low-confidence answers, licence strip, rerank.

Synthetic corpus only. The reranker is tested with a stub transport; no test
calls the network or needs a real key.
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sherlock import search_index as ix
from sherlock import search_rerank as rr
from sherlock.api import create_app

B = "/api/search"

LICENCE_HEAD = """The Project Gutenberg EBook of Harbor Tales

This eBook is for the use of anyone anywhere at no cost. You may copy it, give it
away or re-use it under the terms of the Project Gutenberg License. Donations to the
Project Gutenberg Literary Archive Foundation are welcome.

*** START OF THIS PROJECT GUTENBERG EBOOK HARBOR TALES ***
"""
LICENCE_FOOT = """
End of the Project Gutenberg EBook of Harbor Tales

*** END OF THIS PROJECT GUTENBERG EBOOK HARBOR TALES ***

Project Gutenberg license donation terms: send a donation to the Foundation.
"""
BODY = """CHAPTER 1

Pell kept the brass compass in a locked drawer. The compass pointed true north.
Orrin trusted the navigator Pell with the ship Marlowe.

CHAPTER 2

Vance studied lichen on Karst Island. The lichen glowed at night.
"""
K_RECORD = {
    "record": "harbor-k",
    "entries": [
        {"what": "Orrin relies on Pell because sailors fear storms.", "when": "at sea",
         "why": "Fear of storms makes the captain lean on his navigator.",
         "authority": 8, "quote": "Orrin trusted the navigator Pell.", "kid": "K-0007", "source": "Chapter 1"},
        {"what": "The narrator describes lichen.", "when": None, "why": None,
         "authority": 7, "quote": "The lichen glowed at night.", "kid": "K-0008", "source": "Chapter 2"},
    ],
}


@pytest.fixture(autouse=True)
def _no_live_rerank(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("NIM_API_KEY", "NIM_BASE_URL", "SHERLOCK_RERANK_URL", "SHERLOCK_RERANK_MODEL", "SHERLOCK_SEARCH_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    with TestClient(create_app(case_store=tmp_path, static_dir=None)) as c:
        yield c


def _load(c: TestClient, text: str = LICENCE_HEAD + BODY + LICENCE_FOOT, **extra: Any) -> None:
    assert c.post(f"{B}/cases", json={"case_id": "h", "name": "Harbor"}).status_code == 201
    r = c.post(f"{B}/cases/h/load", json={"text": text, "filename": "harbor.txt", **extra})
    assert r.status_code == 200, r.text


def _ask(c: TestClient, q: str) -> dict[str, Any]:
    return c.post(f"{B}/cases/h/ask", json={"question": q}).json()


# 1. K-record ---------------------------------------------------------------

def test_k_entry_answers_carry_kid_and_authority(client: TestClient) -> None:
    _load(client, k_record=K_RECORD)
    # "fear" and "storms" appear only in the K entry, not in any passage.
    a = _ask(client, "Why does the captain fear storms?")
    k = [p for p in a["provenance"] if p["kind"] == "k_entry"]
    assert k and k[0]["kid_label"] == "K-0007" and k[0]["authority"] == 8 and k[0]["kid"] == 7
    assert "[KID K-0007, Chapter 1]" in a["text"]


def test_without_k_record_nothing_is_a_k_entry(client: TestClient) -> None:
    _load(client)
    a = _ask(client, "Why does the captain fear storms?")
    assert all(p["kind"] == "passage" for p in a["provenance"])
    assert client.get(f"{B}/cases/h").json()["k_entry_count"] == 0


def test_bad_k_record_is_422(client: TestClient) -> None:
    client.post(f"{B}/cases", json={"case_id": "h", "name": "Harbor"})
    r = client.post(f"{B}/cases/h/load", json={"text": BODY, "k_record": {"entries": [{"kid": "K-1"}]}})
    assert r.status_code == 422


def test_chat_links_k_entries_to_k_ids(client: TestClient) -> None:
    _load(client, k_record=K_RECORD)
    t = client.post(f"{B}/cases/h/chat", json={"message": "Why does the captain fear storms?"}).json()
    assert any(link["entry_id"] == "k-7" for link in t["links"])


# 2. cut-off ----------------------------------------------------------------

def test_weak_match_returns_best_passages_not_not_found(client: TestClient) -> None:
    _load(client)
    # One term ("compass") matches out of many: low share, but passages exist.
    a = _ask(client, "What colour was the compass cabin wallpaper on Sundays in winter?")
    assert a["state"] == "found" and a["provenance"], a
    assert a["low_confidence"] is True and a["status"] == "WEAK_SUPPORT"
    assert a["confidence"] < 0.5 and a["ranked_by"] == "erie"


def test_no_shared_term_is_still_not_found(client: TestClient) -> None:
    _load(client)
    a = _ask(client, "What is the speed of a zeppelin?")
    assert a["state"] == "not_found" and a["provenance"] == [] and a["text"] == ""


def test_strong_match_is_not_flagged(client: TestClient) -> None:
    _load(client)
    a = _ask(client, "Where did Pell keep the brass compass?")
    assert a["state"] == "found" and a["low_confidence"] is False and a["status"] == "SUPPORTED"


# 3. licence strip ----------------------------------------------------------

def test_strip_gutenberg_keeps_body_and_offset() -> None:
    text = LICENCE_HEAD + BODY + LICENCE_FOOT
    clean, base = ix.strip_gutenberg(text)
    assert clean.startswith("\n\n\nCHAPTER 1") or clean.lstrip().startswith("CHAPTER 1")
    assert "Gutenberg" not in clean and "Donations" not in clean
    assert text[base:].startswith(clean[:20])
    assert ix.strip_gutenberg("plain text") == ("plain text", 0)


def test_licence_text_is_not_indexed(client: TestClient) -> None:
    _load(client)
    r = client.post(f"{B}/cases/h/retrieve", json={"query": "Project Gutenberg license donation", "limit": 10}).json()
    assert all("Gutenberg" not in x["excerpt"] and "donation" not in x["excerpt"].lower() for x in r["results"])
    first = client.get(f"{B}/cases/h/entries").json()[0]
    assert first["evidence"].startswith("Pell kept")  # first passage is the story, not the licence


def test_passage_offsets_still_point_into_the_original_file(client: TestClient) -> None:
    text = LICENCE_HEAD + BODY + LICENCE_FOOT
    _load(client, text)
    e = client.post(f"{B}/cases/h/retrieve", json={"query": "lichen glowed", "limit": 1}).json()["results"][0]
    assert text[e["offset"]:].startswith(e["excerpt"][:30])


# 4. rerank -----------------------------------------------------------------

class Stub:
    """Stub transport: records the call, answers with fixed logits by passage text."""

    def __init__(self, logit_of: Any = None, boom: Exception | None = None) -> None:
        self.calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []
        self.logit_of, self.boom = logit_of, boom

    def __call__(self, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
        self.calls.append((url, headers, payload))
        if self.boom:
            raise self.boom
        rows = [{"index": i, "logit": self.logit_of(p["text"])} for i, p in enumerate(payload["passages"])]
        return {"rankings": sorted(rows, key=lambda r: -r["logit"])}


def _logit(text: str) -> float:
    if "lichen glowed" in text:
        return 5.0
    if "locked drawer" in text:
        return 3.0
    return -9.0  # near misses


def test_rerank_orders_by_logit_and_cuts_near_misses(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _load(client)
    stub = Stub(_logit)
    monkeypatch.setattr(rr, "post_json", stub)
    monkeypatch.setenv("NIM_API_KEY", "dummy-key")
    # Two terms: "pell"/"compass" match the drawer passage, "lichen" the other one.
    a = _ask(client, "Pell compass lichen")
    assert a["ranked_by"] == "rerank" and a["rerank"]["used"] is True
    assert "lichen glowed" in a["provenance"][0]["excerpt"]  # reranker put it first (BM25 would not)
    assert "locked drawer" in a["provenance"][1]["excerpt"]
    assert a["provenance"][0]["rerank_score"] == 5.0
    assert len(a["provenance"]) <= 3  # 3 floor; the -9 near misses beyond the margin are cut
    url, headers, payload = stub.calls[0]
    assert url == "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-8b/reranking"
    assert headers["Authorization"] == "Bearer dummy-key"
    assert payload["model"] == "nvidia/nemotron-3.5-rerank-8b" and payload["query"] == {"text": "Pell compass lichen"}
    assert "dummy-key" not in str(a)  # the key never reaches the result


def test_rerank_flags_low_confidence_when_best_logit_is_negative(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _load(client)
    monkeypatch.setattr(rr, "post_json", Stub(lambda t: -4.0))
    monkeypatch.setenv("NIM_API_KEY", "dummy-key")
    a = _ask(client, "Where did Pell keep the brass compass?")
    assert a["state"] == "found" and a["low_confidence"] is True and a["status"] == "WEAK_SUPPORT"


def test_model_and_url_come_from_env(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _load(client)
    stub = Stub(_logit)
    monkeypatch.setattr(rr, "post_json", stub)
    monkeypatch.setenv("NIM_API_KEY", "dummy-key")
    monkeypatch.setenv("SHERLOCK_RERANK_MODEL", "nvidia/other-rerank")
    _ask(client, "Pell compass")
    assert stub.calls[0][2]["model"] == "nvidia/other-rerank"
    assert stub.calls[0][0].endswith("/nvidia/other-rerank/reranking")


def test_no_key_falls_back_to_erie_order_and_says_so(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _load(client)
    stub = Stub(_logit)
    monkeypatch.setattr(rr, "post_json", stub)
    a = _ask(client, "Where did Pell keep the brass compass?")
    assert stub.calls == [] and a["ranked_by"] == "erie"
    assert a["rerank"]["used"] is False and "NIM_API_KEY" in a["rerank"]["error"]
    assert a["state"] == "found"


@pytest.mark.parametrize("fail", ["boom", "garbage"])
def test_transport_failure_never_breaks_the_answer(client: TestClient, monkeypatch: pytest.MonkeyPatch, fail: str) -> None:
    _load(client)
    monkeypatch.setenv("NIM_API_KEY", "dummy-key")
    if fail == "boom":
        monkeypatch.setattr(rr, "post_json", Stub(boom=OSError("net down dummy-key")))
    else:
        monkeypatch.setattr(rr, "post_json", lambda *a, **k: {"rankings": [{"index": 99, "logit": 1.0}]})
    a = _ask(client, "Where did Pell keep the brass compass?")
    assert a["state"] == "found" and a["ranked_by"] == "erie" and a["rerank"]["used"] is False
    assert "failed" in a["rerank"]["error"] and "dummy-key" not in str(a)
