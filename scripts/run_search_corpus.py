"""Drive a running Sherlock search service over HTTP: load a corpus, save outputs.

    python scripts/run_search_corpus.py --base http://127.0.0.1:8090 (or inprocess) \
        --corpus frankenstein.txt --out outputs [--questions questions.json]

The API key, if the service needs one, comes from env SHERLOCK_SEARCH_API_KEY.
Questions are optional. Without them nothing is asked and nothing is scored.
questions.json is read as a list of objects with a question text field
("question" or "q") and optional "id" / "key_facts" (list of strings). Scoring
is plain: a key fact counts as hit when every content word of it appears in
the text of the returned passages. That is a lexical check, not a judgement.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import requests

START = re.compile(r"\*\*\* ?START OF (THE|THIS) PROJECT GUTENBERG[^\n]*\n")
END = re.compile(r"\*\*\* ?END OF (THE|THIS) PROJECT GUTENBERG")
WORD = re.compile(r"[a-z0-9]+")


def trim_gutenberg(text: str) -> str:
    m = START.search(text)
    if m:
        text = text[m.end():]
    e = END.search(text)
    return text[: e.start()] if e else text


def _fact_hit(fact: str, haystack: str) -> bool:
    words = [w for w in WORD.findall(fact.lower()) if len(w) > 2]
    hay = set(WORD.findall(haystack.lower()))
    return bool(words) and all(w in hay for w in words)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8090")
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--case", default="frankenstein")
    ap.add_argument("--out", required=True)
    ap.add_argument("--questions")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    h = {"X-API-Key": os.environ["SHERLOCK_SEARCH_API_KEY"]} if os.environ.get("SHERLOCK_SEARCH_API_KEY") else {}
    b = ("" if a.base == "inprocess" else a.base.rstrip("/")) + "/api/search"

    client = None
    if a.base == "inprocess":  # same ASGI app, no socket (for machines where a server cannot be started)
        from fastapi.testclient import TestClient

        from sherlock.api import create_app

        client = TestClient(create_app(case_store=out / "_store", static_dir=None))
        client.__enter__()

    def call(method: str, path: str, **kw):  # type: ignore[no-untyped-def]
        if client is not None:
            return client.request(method, b + path, headers=h, **kw)
        return requests.request(method, b + path, headers=h, timeout=300, **kw)

    def save(name: str, data) -> None:  # type: ignore[no-untyped-def]
        (out / name).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    text = trim_gutenberg(Path(a.corpus).read_text(encoding="utf-8-sig", errors="replace"))
    r = call("POST", "/cases", json={"case_id": a.case, "name": a.case})
    if r.status_code not in (201, 409):
        print(r.status_code, r.text)
        return 1
    # Order check: asking before the load must be refused.
    early = call("POST", f"/cases/{a.case}/ask", json={"question": "who"})
    save("order-check.json", {"ask_before_load_status": early.status_code, "body": early.json()})
    r = call("POST", f"/cases/{a.case}/load", json={"text": text, "filename": Path(a.corpus).name})
    r.raise_for_status()
    save("status.json", r.json())
    for stage in ("overview", "nouns", "graph"):
        g = call("GET", f"/cases/{a.case}/{stage}")
        g.raise_for_status()
        save(f"{stage}.json", g.json())
    print("loaded:", r.json()["entry_count"], "passages,", r.json()["word_count"], "words")

    if not a.questions:
        save("questions-run.json", {"run": False, "reason": "no questions file given"})
        return 0
    qs = json.loads(Path(a.questions).read_text(encoding="utf-8"))
    qs = qs.get("questions", qs) if isinstance(qs, dict) else qs
    items = [
        {"id": str(q.get("id", i + 1)), "question": q.get("question") or q.get("q")}
        for i, q in enumerate(qs)
    ]
    br = call("POST", f"/cases/{a.case}/batch", json={"questions": items})
    br.raise_for_status()
    answers = br.json()["answers"]
    scored, total_hit, total_facts = [], 0, 0
    for q, ans in zip(qs, answers):
        facts = q.get("key_facts") or []
        hay = " ".join(p["excerpt"] for p in ans["provenance"])
        hits = [_fact_hit(f if isinstance(f, str) else json.dumps(f), hay) for f in facts]
        total_hit += sum(hits)
        total_facts += len(facts)
        scored.append({"id": ans["id"], "question": ans["question"], "state": ans["state"],
                       "facts": len(facts), "facts_hit": sum(hits), "hits": hits,
                       "kids": [p["kid"] for p in ans["provenance"]]})
    save("answers.json", answers)
    save("score.json", {"questions": len(qs), "facts": total_facts, "facts_hit": total_hit,
                        "method": "lexical: all content words of a key fact appear in returned passages",
                        "per_question": scored})
    print("scored:", total_hit, "/", total_facts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
