"""HTTP search service: overview -> nouns -> graph -> ask, for one corpus per case.

Mounted on the Sherlock FastAPI app by ``add_search_routes``. The contract is
``docs/sherlock-search-contract.md``. A corpus is registered through Sherlock
intake as canonical ERIE evidence; the passage view is built deterministically
by ``sherlock.search_index`` (no model calls).
"""

from __future__ import annotations

import hmac
import json
import os
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from sherlock import search_index as ix
from sherlock import search_record as rec
from sherlock import search_rerank as rr
from sherlock.binding import SherlockBinding
from sherlock.exceptions import SherlockError
from sherlock.github_adapter import add_github_routes
from sherlock.intake import register_file
from sherlock.investigation import open_investigation

__all__ = ["add_search_routes"]

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
STAGES = ("overview", "nouns", "graph")
MAX_BATCH = 200
MAX_TEXT_BYTES = 20 * 1024 * 1024
RERANK_COVER = 0.75  # rerank path: a negative logit needs this share of question terms to count as supported (picked on the demo battery, checked on 24 Frankenstein questions)
FOUND_AT = 0.5  # below this share of question terms the best hit is flagged low confidence
CANDIDATES = 30  # first-stage hits handed to the reranker
ANSWER_MIN, ANSWER_MAX = 3, 5  # hits returned: at least 3, up to 5 if the reranker rates them close
GH_PREFIX = "gh-"  # cases owned by sherlock.github_adapter


class CreateBody(BaseModel):
    case_id: str | None = None
    name: str


class LoadBody(BaseModel):
    text: str | None = None
    filename: str | None = None
    path: str | None = None
    k_record: dict[str, Any] | list[Any] | None = None
    k_record_path: str | None = None
    questions: list[str | dict[str, Any]] | None = None


class ChatBody(BaseModel):
    message: str
    persona: str | None = None
    register: str | None = None


class RetrieveBody(BaseModel):
    query: str
    limit: int = 10


class AskBody(BaseModel):
    question: str


class BatchBody(BaseModel):
    questions: list[str | dict[str, Any]]


class _Store:
    """Per-case JSON files under ``<root>/search/<case_id>/``."""

    def __init__(self, root: Path) -> None:
        self.root = root / "search"
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    def path(self, case_id: str, name: str) -> Path:
        return self.root / case_id / f"{name}.json"

    def read(self, case_id: str, name: str) -> Any | None:
        p = self.path(case_id, name)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def write(self, case_id: str, name: str, data: Any) -> None:
        p = self.path(case_id, name)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)

    def drop_derived(self, case_id: str) -> None:
        for n in STAGES:
            self.path(case_id, n).unlink(missing_ok=True)


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:63]
    return s or "case"


def add_search_routes(
    app: FastAPI,
    *,
    binding: Callable[[], SherlockBinding],
    store_root: Path,
) -> None:
    store = _Store(Path(store_root))

    origins = [o.strip() for o in os.environ.get("SHERLOCK_SEARCH_CORS_ORIGINS", "*").split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        allow_credentials=False,
    )

    def auth(x_api_key: str = Header(default="")) -> None:
        key = os.environ.get("SHERLOCK_SEARCH_API_KEY", "")
        if key and not hmac.compare_digest(x_api_key, key):
            raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")

    def meta_of(case_id: str, *, internal: bool = False) -> dict[str, Any]:
        # "gh-" cases belong to the GitHub adapter: reachable only through its session routes.
        if not _ID.match(case_id) or (case_id.startswith(GH_PREFIX) and not internal):
            raise HTTPException(status_code=404, detail="case not found")
        meta = store.read(case_id, "meta")
        if meta is None:
            raise HTTPException(status_code=404, detail="case not found")
        return dict(meta)

    def status_of(case_id: str, meta: dict[str, Any]) -> dict[str, Any]:
        loaded = store.path(case_id, "entries").exists()
        stages = {"load": loaded, **{s: store.path(case_id, s).exists() for s in STAGES}}
        return {
            "case_id": case_id,
            "name": meta["name"],
            "stages": stages,
            "ready": all(stages.values()),
            "entry_count": meta.get("entry_count", 0),
            "k_entry_count": meta.get("k_entry_count", 0),
            "word_count": meta.get("word_count", 0),
            "erie_evidence_ids": meta.get("erie_evidence_ids", []),
        }

    def need(case_id: str, stage: str) -> None:
        """409 unless every stage up to and including ``stage`` is done."""
        order = ["load", *STAGES]
        missing = [
            s for s in order[: order.index(stage) + 1]
            if not store.path(case_id, "entries" if s == "load" else s).exists()
        ]
        if missing:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "stage_incomplete",
                    "missing": missing,
                    "detail": "Sherlock works in order: load, overview, nouns, graph, then questions.",
                },
            )

    def entries_of(case_id: str) -> list[dict[str, Any]]:
        need(case_id, "graph")
        return list(store.read(case_id, "entries"))

    def run_stage(case_id: str, meta: dict[str, Any], stage: str) -> None:
        need(case_id, "load" if stage == "overview" else STAGES[STAGES.index(stage) - 1])
        entries = store.read(case_id, "entries")
        if stage == "overview":
            out = ix.build_overview(entries, case_id, meta["source"])
        elif stage == "nouns":
            out = ix.build_nouns(entries, case_id)
        else:
            out = ix.build_graph(entries, store.read(case_id, "nouns"), case_id)
        store.write(case_id, stage, out)

    def view(e: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
        out = ix.public_entry(e)
        ids = meta.get("erie_evidence_ids", [])
        out["evidence_id"] = ids[0] if ids else ""
        return out

    def answer(case_id: str, meta: dict[str, Any], entries: list[dict[str, Any]], q: str) -> dict[str, Any]:
        q = (q or "").strip()
        if not q:
            raise HTTPException(status_code=422, detail="question is empty")
        pool = entries + (store.read(case_id, "kentries") or [])
        hits = ix.search(pool, q, limit=CANDIDATES)  # first stage: model-free
        if not hits:
            # Nothing in the corpus shares a term with the question.
            return {"question": q, "state": "not_found", "text": "", "status": "NO_SUPPORT",
                    "confidence": 0.0, "low_confidence": False, "ranked_by": "none",
                    "rerank": {"used": False, "model": None, "error": None}, "provenance": []}
        ranked, info = rr.rerank(q, [e for _, e in hits])
        by_kid = {id(e): s for s, e in hits}
        if info["used"]:
            best = ranked[0][0]
            keep = [r for i, r in enumerate(ranked)
                    if i < ANSWER_MIN or (i < ANSWER_MAX and best - r[0] <= rr.KEEP_MARGIN)]
            conf = ix.confidence(keep[0][1], q)
            # shortcut: logits are uncalibrated; a mildly negative logit alone is not weak when the
            # hit holds the question's terms. Below FLOOR_LOGIT it is weak whatever the coverage.
            low = (best < rr.LOW_LOGIT and conf < RERANK_COVER) or best < rr.FLOOR_LOGIT
        else:
            keep = ranked[:ANSWER_MIN]
            conf = ix.confidence(keep[0][1], q)
            low = conf < FOUND_AT
        prov = []
        for logit, e in keep:
            v = view(e, meta) if e.get("kind") != "k_entry" else {"evidence_id": ""}
            label = e.get("kid_label") or str(e["kid"])
            p = {
                "source": e["source"], "content": f"kid:{label}", "excerpt": e["excerpt"],
                "kid": e["kid"], "kid_label": label, "kind": "k_entry" if e.get("kind") == "k_entry" else "passage",
                "authority": e["authority"], "section": e["section"],
                "evidence_id": e.get("evidence_id") or v["evidence_id"], "score": by_kid[id(e)],
                **{k: e[k] for k in ("repo", "branch", "path") if k in e},
            }
            if logit is not None:
                p["rerank_score"] = round(logit, 4)
            prov.append(p)
        text = " ".join(f"[KID {p['kid_label']}, {p['section']}] {p['excerpt']}" for p in prov)
        return {"question": q, "state": "found", "text": text,
                "status": "WEAK_SUPPORT" if low else "SUPPORTED",
                "confidence": conf, "low_confidence": low,
                "ranked_by": "rerank" if info["used"] else "erie", "rerank": info,
                "provenance": prov}

    def load_files(case_id: str, name: str, files: Any, *, repo: str, branch: str,
                   on_file: Callable[[], bool] | None = None) -> dict[str, Any]:
        """Intake each (path, text) as its own ERIE evidence, index it, run the stages.

        ``files`` is an iterator, so one file's text is held at a time before indexing.
        ``on_file`` returns False to stop (detach). Used by the GitHub adapter.
        """
        with store.lock:
            store.write(case_id, "meta", {"name": name, "source": f"{repo}@{branch}"})
            store.drop_derived(case_id)
            store.path(case_id, "entries").unlink(missing_ok=True)
        ctx = open_investigation(binding(), name, name)
        entries: list[dict[str, Any]] = []
        rejected = 0
        per_file: dict[str, int] = {}
        rejected_paths: list[str] = []
        for path, text in files:
            if on_file is not None and not on_file():
                raise InterruptedError("detached")
            before = set(ctx.workspace.evidence_ids)
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / "f.txt"
                p.write_text(text, encoding="utf-8")
                try:
                    ctx = register_file(ctx, str(p), source_location=f"{repo}@{branch}:{path}")
                except SherlockError:
                    rejected += 1
                    rejected_paths.append(path)
                    continue
            ev = sorted(set(ctx.workspace.evidence_ids) - before)
            built = ix.build_entries(text, f"{repo}@{branch}:{path}")
            per_file[path] = len(built)
            for e in built:
                e.update(kid=len(entries) + 1, section=path, subject=path, kind="file",
                         repo=repo, branch=branch, path=path, evidence_id=ev[0] if ev else "")
                entries.append(e)
        if not entries:
            raise ValueError("no passages found")
        meta = {"name": name, "source": f"{repo}@{branch}", "erie_evidence_ids": sorted(ctx.workspace.evidence_ids),
                "entry_count": len(entries), "k_entry_count": 0,
                "word_count": sum(e["words"] for e in entries), "loaded_ms": int(time.time() * 1000)}
        with store.lock:
            store.write(case_id, "entries", entries)
            store.write(case_id, "kentries", [])
            store.write(case_id, "meta", meta)
            for s in STAGES:
                run_stage(case_id, meta, s)
        return {"passages": len(entries), "rejected": rejected,
                "per_file": per_file, "rejected_paths": rejected_paths}

    def ask_case(case_id: str, question: str) -> dict[str, Any]:
        meta = meta_of(case_id, internal=True)
        return answer(case_id, meta, entries_of(case_id), question)

    def drop_case(case_id: str) -> None:
        with store.lock:
            shutil.rmtree(store.root / case_id, ignore_errors=True)

    add_github_routes(app, SimpleNamespace(
        store=store, load_files=load_files, ask=ask_case, drop=drop_case, ready=lambda c: all(
            store.path(c, "entries" if s == "load" else s).exists() for s in ("load", *STAGES)),
    ), [Depends(auth)])

    dep = [Depends(auth)]
    base = "/api/search"

    @app.get(f"{base}/health")
    def search_health() -> dict[str, Any]:
        return {"ok": True, "service": "sherlock-search", "version": "1"}

    @app.post(f"{base}/cases", status_code=201, dependencies=dep)
    def search_create(body: CreateBody) -> dict[str, Any]:
        case_id = body.case_id or _slug(body.name)
        if not _ID.match(case_id):
            raise HTTPException(status_code=422, detail="invalid case_id")
        with store.lock:
            if store.read(case_id, "meta") is not None:
                raise HTTPException(status_code=409, detail="case already exists")
            meta = {"name": body.name.strip() or case_id, "source": ""}
            store.write(case_id, "meta", meta)
        return status_of(case_id, meta)

    @app.get(f"{base}/cases", dependencies=dep)
    def search_list() -> dict[str, Any]:
        ids = sorted(p.name for p in store.root.iterdir()
                     if p.is_dir() and (p / "meta.json").exists() and not p.name.startswith(GH_PREFIX))
        return {"cases": [status_of(i, meta_of(i)) for i in ids]}

    @app.get(base + "/cases/{case_id}", dependencies=dep)
    def search_status(case_id: str) -> dict[str, Any]:
        return status_of(case_id, meta_of(case_id))

    @app.post(base + "/cases/{case_id}/load", dependencies=dep)
    def search_load(case_id: str, body: LoadBody) -> dict[str, Any]:
        meta = meta_of(case_id)
        if body.text is not None:
            text = body.text
            filename = Path(body.filename or "corpus.txt").name
        elif body.path:
            corpus = os.environ.get("SHERLOCK_SEARCH_CORPUS_DIR", "")
            if not corpus:
                raise HTTPException(status_code=403, detail="SHERLOCK_SEARCH_CORPUS_DIR is not set")
            root = Path(corpus).resolve()
            target = (root / body.path).resolve()
            if root != target and root not in target.parents:
                raise HTTPException(status_code=403, detail="path is outside the corpus directory")
            if not target.is_file():
                raise HTTPException(status_code=404, detail="corpus file not found")
            text = target.read_text(encoding="utf-8-sig", errors="replace")
            filename = target.name
        else:
            raise HTTPException(status_code=422, detail="give text or path")
        if not text.strip():
            raise HTTPException(status_code=422, detail="corpus is empty")
        if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
            raise HTTPException(status_code=413, detail="corpus too large")
        text = text.replace("\r\n", "\n")
        k_raw = body.k_record
        if k_raw is None and body.k_record_path:
            corpus = os.environ.get("SHERLOCK_SEARCH_CORPUS_DIR", "")
            if not corpus:
                raise HTTPException(status_code=403, detail="SHERLOCK_SEARCH_CORPUS_DIR is not set")
            root = Path(corpus).resolve()
            kt = (root / body.k_record_path).resolve()
            if root != kt and root not in kt.parents:
                raise HTTPException(status_code=403, detail="path is outside the corpus directory")
            if not kt.is_file():
                raise HTTPException(status_code=404, detail="k_record file not found")
            try:
                k_raw = json.loads(kt.read_text(encoding="utf-8-sig"))
            except ValueError:
                raise HTTPException(status_code=422, detail="k_record file is not JSON") from None
        try:
            kentries = ix.build_k_entries(k_raw) if k_raw is not None else []
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"k_record: {exc}") from None
        with store.lock:
            store.drop_derived(case_id)
            # Intake: register the file as canonical ERIE evidence.
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / filename
                p.write_text(text, encoding="utf-8")
                try:
                    ctx = open_investigation(binding(), meta["name"], meta["name"])
                    ctx = register_file(ctx, str(p), source_location=filename)
                except SherlockError as exc:
                    raise HTTPException(status_code=422, detail=f"intake failed: {exc}") from None
            # The raw file is the ERIE evidence; the index sees it without the Gutenberg licence.
            clean, base = ix.strip_gutenberg(text)
            entries = ix.build_entries(clean, filename)
            for e in entries:
                e["offset"] += base
            if not entries:
                raise HTTPException(status_code=422, detail="no passages found")
            meta.update(
                source=filename,
                erie_evidence_ids=sorted(ctx.workspace.evidence_ids),
                entry_count=len(entries),
                k_entry_count=len(kentries),
                word_count=sum(e["words"] for e in entries),
                loaded_ms=int(time.time() * 1000),
                questions=[
                    {"id": str(q.get("id", i + 1)), "question": str(q.get("question", ""))}
                    if isinstance(q, dict) else {"id": str(i + 1), "question": q}
                    for i, q in enumerate(body.questions or [])
                ],
            )
            store.write(case_id, "entries", entries)
            store.write(case_id, "kentries", kentries)
            store.write(case_id, "meta", meta)
            for s in STAGES:  # fixed order
                run_stage(case_id, meta, s)
        return status_of(case_id, meta)

    @app.post(base + "/cases/{case_id}/stages/{stage}", dependencies=dep)
    def search_stage(case_id: str, stage: str) -> dict[str, Any]:
        meta = meta_of(case_id)
        if stage not in STAGES:
            raise HTTPException(status_code=404, detail="unknown stage")
        with store.lock:
            run_stage(case_id, meta, stage)
            for later in STAGES[STAGES.index(stage) + 1:]:  # stale downstream
                store.path(case_id, later).unlink(missing_ok=True)
        return status_of(case_id, meta)

    def getter(stage: str) -> Callable[[str], Any]:
        def _get(case_id: str) -> Any:
            meta_of(case_id)
            need(case_id, stage)
            return store.read(case_id, stage)
        _get.__name__ = f"search_get_{stage}"
        return _get

    for st in STAGES:
        app.get(f"{base}/cases/{{case_id}}/{st}", dependencies=dep)(getter(st))

    @app.post(base + "/cases/{case_id}/retrieve", dependencies=dep)
    def search_retrieve(case_id: str, body: RetrieveBody) -> dict[str, Any]:
        meta = meta_of(case_id)
        entries = entries_of(case_id)
        if not body.query.strip() or not 1 <= body.limit <= 100:
            raise HTTPException(status_code=422, detail="query required; limit 1-100")
        res = [{**view(e, meta), "score": s} for s, e in ix.search(entries, body.query, body.limit)]
        return {"query": body.query.strip(), "count": len(res), "results": res}

    @app.post(base + "/cases/{case_id}/ask", dependencies=dep)
    def search_ask(case_id: str, body: AskBody) -> dict[str, Any]:
        meta = meta_of(case_id)
        return answer(case_id, meta, entries_of(case_id), body.question)

    @app.post(base + "/cases/{case_id}/batch", dependencies=dep)
    def search_batch(case_id: str, body: BatchBody) -> JSONResponse:
        meta = meta_of(case_id)
        entries = entries_of(case_id)
        if not body.questions or len(body.questions) > MAX_BATCH:
            raise HTTPException(status_code=422, detail=f"1-{MAX_BATCH} questions")
        out = []
        for item in body.questions:
            qid, q = (item.get("id"), item.get("question")) if isinstance(item, dict) else (None, item)
            out.append({"id": qid, **answer(case_id, meta, entries, str(q or ""))})
        return JSONResponse({"count": len(out), "answers": out})

    # ---- record-read routes (seam shapes), see the contract doc ----

    def seam_rows(case_id: str) -> list[dict[str, Any]]:
        meta = meta_of(case_id)
        return rec.to_seam_entries(entries_of(case_id), case_id, int(meta.get("loaded_ms", 0)))

    @app.get(base + "/cases/{case_id}/entries", dependencies=dep)
    def search_entries(case_id: str) -> list[dict[str, Any]]:
        return seam_rows(case_id)

    @app.get(base + "/cases/{case_id}/belief-pool", dependencies=dep)
    def search_belief_pool(case_id: str, at: int) -> list[dict[str, Any]]:
        return [r for r in seam_rows(case_id) if int(r["k_start"]) <= at < int(r["k_time"])]

    @app.get(base + "/cases/{case_id}/chain", dependencies=dep)
    def search_chain(case_id: str, kid: int, subject: str) -> list[dict[str, Any]]:
        return [r for r in seam_rows(case_id) if r["kid"] == kid and r["subject"] == subject]

    @app.get(base + "/cases/{case_id}/kidmap", dependencies=dep)
    def search_kidmap(case_id: str) -> dict[str, str]:
        return {str(r["kid"]): r["subject"] for r in seam_rows(case_id)}

    @app.get(base + "/cases/{case_id}/lessons", dependencies=dep)
    def search_lessons(case_id: str) -> list[Any]:
        meta_of(case_id)
        return []  # Sherlock records no lessons

    @app.get(base + "/cases/{case_id}/questions", dependencies=dep)
    def search_questions(case_id: str) -> list[dict[str, Any]]:
        return list(meta_of(case_id).get("questions", []))

    @app.get(base + "/cases/{case_id}/record/{account}", dependencies=dep)
    def search_record(case_id: str, account: str) -> dict[str, Any]:
        meta = meta_of(case_id)
        rows = seam_rows(case_id)
        if account not in rec.account_ids(case_id, meta["source"]):
            raise HTTPException(status_code=404, detail="account not found")
        return {"account_id": account, "fields": rec.group_by_subject(rows)}

    @app.post(base + "/cases/{case_id}/curator/ask", dependencies=dep)
    def search_curator_ask(case_id: str, body: AskBody) -> dict[str, Any]:
        return search_ask(case_id, body)

    @app.post(base + "/cases/{case_id}/chat", dependencies=dep)
    def search_chat(case_id: str, body: ChatBody) -> dict[str, Any]:
        meta = meta_of(case_id)
        return rec.chat_turn(body.message, answer(case_id, meta, entries_of(case_id), body.message))
