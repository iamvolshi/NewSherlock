"""GitHub adapter: attach a person's PUBLIC repo, ask questions about it.

Contract: ``docs/github-adapter-contract.md``. Fetch uses only the GitHub REST
tree API and raw.githubusercontent.com, with no user credentials. Ingest goes
through the same ERIE intake and passage index as the Frankenstein corpus
(``search_service``); this module owns parsing, fetching, state and routes.

Scope: the caller's ``X-Sherlock-Session`` token maps to a private case id
(``gh-`` + a hash of the token). The token is never stored.
shortcut: ingest state lives in memory plus a small JSON file per case, one
ingest at a time per process; use a job queue if Sherlock ever runs >1 worker.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlparse

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

__all__ = ["GhError", "Target", "add_github_routes", "default_transport", "list_repo_files", "parse_target"]

log = logging.getLogger("sherlock.github")

API_HOST, RAW_HOST = "api.github.com", "raw.githubusercontent.com"
CAPS = {"max_file_bytes": 200_000, "max_files": 300, "max_total_bytes": 3_000_000}
MAX_TREE_BYTES = 8_000_000  # the recursive tree response itself
TIMEOUT = 20
_SESSION = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_BAD_REF = re.compile(r"[\s\x00-\x1f\x7f~^:?*\[\\]|\.\.|^[-/]|[/.]$|//|@\{")

IGNORED_DIRS = frozenset(
    ".git node_modules vendor dist build out target .venv venv __pycache__ .next .idea .vscode "
    "coverage .gradle .mypy_cache .pytest_cache bower_components site-packages".split()
)
BINARY_EXT = frozenset(
    "png jpg jpeg gif webp ico bmp tif tiff svgz pdf zip gz tgz bz2 xz 7z rar jar war class exe dll so dylib "
    "o a bin dat db sqlite sqlite3 pyc woff woff2 ttf otf eot mp3 mp4 mov avi mkv wav ogg flac psd ai "
    "wasm pb onnx pt pth npy npz parquet lock".split()
)
IGNORED_NAMES = frozenset("package-lock.json yarn.lock pnpm-lock.yaml poetry.lock Cargo.lock composer.lock".split())

Transport = Callable[[str, dict[str, str], int], "tuple[int, dict[str, str], bytes]"]


class GhError(Exception):
    def __init__(self, code: str, message: str, reset_at: int | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.reset_at = code, message, reset_at


@dataclass(frozen=True)
class Target:
    owner: str
    repo: str
    branch: str | None
    folder: str

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.repo}"


def _clean_folder(folder: str) -> str:
    f = folder.strip().strip("/")
    if not f:
        return ""
    if "\\" in f or any(p in ("", ".", "..") for p in f.split("/")) or re.search(r"[\x00-\x1f\x7f]", f):
        raise GhError("invalid_repo", "folder must be a relative path without '..'")
    return f


def _clean_branch(branch: str | None) -> str | None:
    if branch is None or not branch.strip():
        return None
    b = branch.strip()
    if len(b) > 200 or _BAD_REF.search(b):
        raise GhError("invalid_repo", "branch name is not valid")
    return b


def parse_target(repo: str, branch: str | None = None, folder: str | None = None) -> Target:
    """Strict parse of ``owner/name`` or a github.com URL. Any other host is refused."""
    raw = (repo or "").strip()
    if not raw or len(raw) > 300 or re.search(r"[\s\x00-\x1f\x7f]", raw):
        raise GhError("invalid_repo", "repo must be owner/name or a github.com URL")
    url_branch = url_folder = ""
    if "://" in raw or raw.lower().startswith(("github.com", "www.github.com")):
        u = urlparse(raw if "://" in raw else "https://" + raw)
        if u.scheme != "https" or u.hostname not in ("github.com", "www.github.com") or u.port or u.username or u.password:
            raise GhError("invalid_repo", "only https://github.com URLs are accepted")
        parts = [p for p in u.path.split("/") if p]
    else:
        parts = raw.split("/")
        if len(parts) != 2:
            raise GhError("invalid_repo", "repo must be owner/name or a github.com URL")
    if len(parts) < 2:
        raise GhError("invalid_repo", "URL needs owner and repo")
    owner, name = parts[0], parts[1][:-4] if parts[1].endswith(".git") else parts[1]
    if not _NAME.match(owner) or not _NAME.match(name) or name in (".", "..") or owner in (".", ".."):
        raise GhError("invalid_repo", "owner or repo name is not valid")
    if len(parts) > 2:
        if parts[2] != "tree" or len(parts) < 4:
            raise GhError("invalid_repo", "only /tree/<branch>[/<folder>] URL paths are accepted")
        url_branch, url_folder = parts[3], "/".join(parts[4:])
    return Target(owner, name, _clean_branch(branch or url_branch), _clean_folder(folder if folder is not None and folder != "" else url_folder))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:  # a redirect could leave github hosts
        return None


def default_transport(url: str, headers: dict[str, str], max_bytes: int) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, headers=headers)  # noqa: S310 (host checked by the caller)
    opener = urllib.request.build_opener(_NoRedirect)
    for attempt in range(3):  # connection resets happen; retry network errors only
        try:
            with opener.open(req, timeout=TIMEOUT) as r:
                return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(max_bytes + 1)
        except urllib.error.HTTPError as e:
            return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read(4096)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt == 2:
                raise GhError("github_error", f"could not reach GitHub: {type(e).__name__}") from None
            time.sleep(0.5 * (attempt + 1))
    raise AssertionError("unreachable")


def _get(transport: Transport, url: str, max_bytes: int) -> tuple[int, dict[str, str], bytes]:
    u = urlparse(url)
    if u.scheme != "https" or u.hostname not in (API_HOST, RAW_HOST):
        raise GhError("github_error", "refusing to fetch from a non-GitHub host")
    headers = {"User-Agent": "sherlock-github-adapter", "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"  # never logged
    status, h, body = transport(url, headers, max_bytes)
    if status == 429 or (status == 403 and h.get("x-ratelimit-remaining") == "0"):
        reset = h.get("x-ratelimit-reset", "")
        raise GhError("github_rate_limited", "GitHub rate limit reached; try again later",
                      int(reset) if reset.isdigit() else None)
    return status, h, body


def _is_binary(data: bytes) -> bool:
    if b"\x00" in data[:8192]:
        return True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def list_repo_files(t: Target, transport: Transport) -> tuple[str, list[dict[str, Any]], bool]:
    """(branch, blob entries under the folder, tree_truncated). Public repos only."""
    status, _, body = _get(transport, f"https://{API_HOST}/repos/{t.owner}/{t.repo}", 1_000_000)
    if status == 404:
        raise GhError("repo_not_found", "repo not found or not public")
    if status != 200:
        raise GhError("github_error", f"GitHub answered {status}")
    info = json.loads(body)
    if info.get("private"):
        raise GhError("repo_not_found", "repo not found or not public")
    branch = t.branch or info.get("default_branch") or "main"
    status, _, body = _get(transport, f"https://{API_HOST}/repos/{t.owner}/{t.repo}/git/trees/{quote(branch, safe='')}?recursive=1", MAX_TREE_BYTES)
    if status in (404, 422):
        raise GhError("branch_not_found", f"branch '{branch}' not found")
    if status != 200:
        raise GhError("github_error", f"GitHub answered {status}")
    if len(body) > MAX_TREE_BYTES:
        raise GhError("github_error", "repo file list is too large")
    tree = json.loads(body)
    prefix = t.folder + "/" if t.folder else ""
    blobs = [e for e in tree.get("tree", []) if e.get("type") == "blob" and e["path"].startswith(prefix)]
    return branch, blobs, bool(tree.get("truncated"))


def _rank(path: str) -> tuple[int, int, str]:
    base = path.rsplit("/", 1)[-1].lower()
    return (0 if base.startswith("readme") else 1, path.count("/"), path)


def select_files(blobs: list[dict[str, Any]], skipped: dict[str, int],
                 fates: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Apply the skip rules and caps to a tree listing. Counts reasons in ``skipped``.

    When ``fates`` is given, every skipped file is named in it with its reason,
    so the status can identify each file, not just count the skips.
    """
    def skip(path: str, reason: str) -> None:
        skipped[reason] = skipped.get(reason, 0) + 1
        if fates is not None:
            fates[path] = {"path": path, "fate": "skipped", "reason": reason}

    keep, total = [], 0
    for b in sorted(blobs, key=lambda b: _rank(b["path"])):
        parts = b["path"].split("/")
        ext = parts[-1].rsplit(".", 1)[-1].lower() if "." in parts[-1] else ""
        if any(p in IGNORED_DIRS for p in parts[:-1]) or parts[-1] in IGNORED_NAMES:
            skip(b["path"], "ignored_dir")
        elif ext in BINARY_EXT:
            skip(b["path"], "binary")
        elif b.get("size", 0) > CAPS["max_file_bytes"]:
            skip(b["path"], "too_large")
        elif b.get("size", 0) == 0:
            skip(b["path"], "empty")
        elif len(keep) >= CAPS["max_files"]:
            skip(b["path"], "over_file_cap")
        elif total + b.get("size", 0) > CAPS["max_total_bytes"]:
            skip(b["path"], "over_total_cap")
        else:
            keep.append(b)
            total += b.get("size", 0)
    return keep


def fetch_texts(t: Target, branch: str, files: list[dict[str, Any]], transport: Transport,
                skipped: dict[str, int], progress: dict[str, Any],
                fates: dict[str, dict[str, Any]] | None = None) -> Iterator[tuple[str, str]]:
    """Yield (path, text) one file at a time; the raw bytes are dropped after each.

    When ``fates`` is given, each file's outcome is named in it: read, or
    skipped with the reason.
    """
    def fate(path: str, kind: str, reason: str | None = None) -> None:
        if fates is not None:
            fates[path] = {"path": path, "fate": kind, "reason": reason}

    for b in files:
        url = f"https://{RAW_HOST}/{t.owner}/{t.repo}/{quote(branch, safe='')}/{quote(b['path'], safe='/')}"
        try:
            status, _, data = _get(transport, url, CAPS["max_file_bytes"])
        except GhError as e:
            if e.code == "github_rate_limited":
                raise
            status, data = 0, b""
        if status != 200:
            skipped["fetch_failed"] = skipped.get("fetch_failed", 0) + 1
            fate(b["path"], "skipped", "fetch_failed")
            continue
        if len(data) > CAPS["max_file_bytes"]:
            skipped["too_large"] = skipped.get("too_large", 0) + 1
            fate(b["path"], "skipped", "too_large")
        elif _is_binary(data) or not data.strip():
            skipped["binary"] = skipped.get("binary", 0) + 1
            fate(b["path"], "skipped", "binary")
        elif progress["bytes_ingested"] + len(data) > CAPS["max_total_bytes"]:
            skipped["over_total_cap"] = skipped.get("over_total_cap", 0) + 1
            fate(b["path"], "skipped", "over_total_cap")
        else:
            progress["bytes_ingested"] += len(data)
            progress["files_ingested"] += 1
            fate(b["path"], "read")
            yield b["path"], data.decode("utf-8").replace("\r\n", "\n")


class AttachBody(BaseModel):
    repo: str
    branch: str | None = None
    folder: str | None = None


class AskBody(BaseModel):
    question: str


def _err(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": code, "message": message, **extra})


def add_github_routes(app: FastAPI, hooks: Any, dep: list[Any]) -> None:
    """``hooks`` comes from ``add_search_routes``: store, load_files, ask, drop, ready."""
    app.state.github_transport = default_transport  # tests replace this with a stub
    gate = threading.Semaphore(1)  # one ingest at a time: Render free plan memory
    jobs: dict[str, dict[str, Any]] = {}  # case id -> status dict (live)
    cancels: dict[str, threading.Event] = {}
    lock = threading.Lock()

    def scope(token: str) -> str:
        if not token:
            raise _err(401, "missing_session", "send the X-Sherlock-Session header")
        if not _SESSION.match(token):
            raise _err(401, "invalid_session", "X-Sherlock-Session must be 32-128 chars of A-Z a-z 0-9 _ -")
        return "gh-" + hashlib.sha256(token.encode()).hexdigest()[:32]

    def save(case: str, st: dict[str, Any]) -> None:
        try:
            hooks.store.write(case, "ghstatus", st)
        except OSError:
            log.warning("could not persist github status")

    def load_status(case: str) -> dict[str, Any] | None:
        st = jobs.get(case)
        if st is None:
            st = hooks.store.read(case, "ghstatus")
            if st and st["state"] in ("queued", "fetching", "indexing"):
                st = {**st, "state": "failed", "error": {"code": "interrupted", "message": "service restarted during ingest; attach again"}}
        return dict(st) if st else None

    def run(case: str, t: Target, st: dict[str, Any], cancel: threading.Event) -> None:
        fates: dict[str, dict[str, Any]] = {}

        def sync_files() -> None:
            st["files"] = [fates[p] for p in sorted(fates)]

        try:
            st["state"] = "fetching"
            transport = app.state.github_transport
            branch, blobs, truncated = list_repo_files(t, transport)
            st.update(branch=branch, files_listed=len(blobs), truncated=truncated)
            chosen = select_files(blobs, st["skipped"], fates)
            sync_files()
            if not chosen:
                raise GhError("no_text_files", "no text or code files found under that folder")
            st["truncated"] = truncated or any(k in st["skipped"] for k in ("over_file_cap", "over_total_cap"))
            texts = fetch_texts(t, branch, chosen, transport, st["skipped"], st, fates)

            def alive() -> bool:
                st["state"] = "indexing" if st["files_ingested"] else "fetching"
                sync_files()
                return not cancel.is_set()

            out = hooks.load_files(case, t.slug, texts, repo=t.slug, branch=branch, on_file=alive)
            if out["rejected"]:
                st["skipped"]["rejected"] = out["rejected"]
                st["files_ingested"] -= out["rejected"]
                for p in out.get("rejected_paths", []):
                    fates[p] = {"path": p, "fate": "skipped", "reason": "rejected"}
            for p, n in out.get("per_file", {}).items():
                if p in fates and fates[p]["fate"] == "read":
                    fates[p]["passages"] = n
            sync_files()
            st["passages"] = out["passages"]
            if cancel.is_set():
                raise InterruptedError("detached")
            st.update(state="ready", error=None)
        except InterruptedError:
            hooks.drop(case)
            st["state"] = "detached"
        except GhError as e:
            st.update(state="failed", error={"code": e.code, "message": e.message,
                                             **({"reset_at": e.reset_at} if e.reset_at else {})})
        except ValueError as e:
            st.update(state="failed", error={"code": "no_text_files", "message": str(e)})
        except Exception as e:  # keep the service up; status shows why
            log.exception("github ingest failed")
            st.update(state="failed", error={"code": "internal_error", "message": type(e).__name__})
        finally:
            st["finished_ms"] = int(time.time() * 1000)
            if st["state"] == "failed":
                hooks.drop(case)
            save(case, st)
            gate.release()

    base = "/api/github"

    @app.post(f"{base}/session", dependencies=dep)
    def gh_session() -> dict[str, str]:
        return {"session": secrets.token_urlsafe(32)}

    @app.post(f"{base}/attach", status_code=202, dependencies=dep)
    def gh_attach(body: AttachBody, x_sherlock_session: str = Header(default="")) -> dict[str, Any]:
        case = scope(x_sherlock_session)
        try:
            t = parse_target(body.repo, body.branch, body.folder)
        except GhError as e:
            raise _err(400, e.code, e.message) from None
        with lock:
            cur = jobs.get(case)
            if cur and cur["state"] in ("queued", "fetching", "indexing"):
                raise _err(409, "ingest_in_progress", "this session is already ingesting; wait or detach")
            if not gate.acquire(blocking=False):
                raise HTTPException(status_code=429, headers={"Retry-After": "15"},
                                    detail={"error": "busy", "message": "another repo is being ingested; retry shortly"})
            hooks.drop(case)  # one repo per session: replace the previous one
            st = {"state": "queued", "repo": t.slug, "branch": t.branch, "folder": t.folder, "commit": None,
                  "files_listed": 0, "files_ingested": 0, "files_skipped": 0, "skipped": {}, "bytes_ingested": 0,
                  "passages": 0, "truncated": False, "error": None, "caps": dict(CAPS), "files": [],
                  "started_ms": int(time.time() * 1000), "finished_ms": 0}
            jobs[case], cancels[case] = st, threading.Event()
        threading.Thread(target=run, args=(case, t, st, cancels[case]), daemon=True).start()
        return _public(st)

    def _public(st: dict[str, Any]) -> dict[str, Any]:
        out = dict(st)
        out["files_skipped"] = sum(st["skipped"].values())
        out["skipped"] = dict(st["skipped"])
        out["files"] = [dict(f) for f in st.get("files", [])]
        return out

    @app.get(f"{base}/status", dependencies=dep)
    def gh_status(x_sherlock_session: str = Header(default="")) -> dict[str, Any]:
        st = load_status(scope(x_sherlock_session))
        if st is None:
            raise _err(404, "no_repo_attached", "attach a repo first")
        return _public(st)

    @app.post(f"{base}/ask", dependencies=dep)
    def gh_ask(body: AskBody, x_sherlock_session: str = Header(default="")) -> dict[str, Any]:
        case = scope(x_sherlock_session)
        st = load_status(case)
        if st is None or st["state"] == "detached":
            raise _err(404, "no_repo_attached", "attach a repo first")
        if st["state"] != "ready" or not hooks.ready(case):
            raise _err(409, "not_ready", f"repo is {st['state']}", state=st["state"], last_error=st.get("error"))
        if not body.question.strip():
            raise _err(422, "empty_question", "question is empty")
        out = hooks.ask(case, body.question)
        out["repo"] = {"repo": st["repo"], "branch": st["branch"], "folder": st["folder"]}
        return out

    @app.post(f"{base}/detach", dependencies=dep)
    def gh_detach(x_sherlock_session: str = Header(default="")) -> dict[str, str]:
        case = scope(x_sherlock_session)
        with lock:
            if case in cancels:
                cancels[case].set()
            hooks.drop(case)
            st = jobs.get(case)
            if st and st["state"] not in ("queued", "fetching", "indexing"):
                jobs.pop(case, None)
                cancels.pop(case, None)
        return {"state": "detached"}
