"""Rosie relay: a local agent on a person's computer feeds one folder into their own case.

Contract: ``docs/rosie-contract.md``. Rosie reaches OUT to this service (long poll +
uploads); Sherlock never connects to her and never reads the person's disk. The command
list sent to Rosie is closed (choose_folder, detach, unpair) and none of them writes.
Ingest goes through the same ERIE intake and passage index as the GitHub adapter.

Scope: the app's ``X-Sherlock-Session`` token maps to the private case ``ro-`` + a hash of
the token. Rosie's bearer machine token maps to the same case; only its sha256 is stored.
shortcut: pairing codes, the command queue and uploaded text live in memory, one ingest at
a time per process, long polls hold a worker thread each; use a queue/job runner if Sherlock
ever runs more than one worker or many Rosies.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import shutil
import threading
import time
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel

from sherlock.github_adapter import (
    _SESSION,
    BINARY_EXT,
    CAPS,
    IGNORED_DIRS,
    IGNORED_NAMES,
)

__all__ = ["add_rosie_routes"]

log = logging.getLogger("sherlock.rosie")

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_TTL, AWAKE_S, POLL_MAX, REQ_MAX, FILES_PER_CALL = 600, 45, 25, 1_500_000, 50
STALL_S, CHOOSE_TTL, FAIL_LIMIT = 120, 600, 20
_MACHINE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,59}$")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")
BUSY = ("reading", "indexing")


def pid(case: str) -> str:
    """Pairing record dir. Separate from the case dir: dropping files must not unpair."""
    return "rp-" + case[3:]


def _err(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": code, "message": message, **extra})


class RedeemBody(BaseModel):
    code: str
    machine_name: str
    rosie_version: str = ""


class FolderBody(BaseModel):
    folder: str


class FilesBody(BaseModel):
    ingest_id: str
    files: list[dict[str, Any]]


class FinishBody(BaseModel):
    ingest_id: str
    skipped: dict[str, int] = {}


class AskBody(BaseModel):
    question: str


def bad_path(path: Any) -> bool:
    if not isinstance(path, str) or not path or len(path) > 400 or _CTRL.search(path) or "\\" in path:
        return True
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        return True
    return any(p in ("", ".", "..") for p in path.split("/"))


def skip_reason(path: str, text: Any) -> str | None:
    """Why a file is not read, or None. Mirrors the GitHub adapter's rules."""
    if bad_path(path):
        return "bad_path"
    parts = path.split("/")
    ext = parts[-1].rsplit(".", 1)[-1].lower() if "." in parts[-1] else ""
    if any(p in IGNORED_DIRS for p in parts[:-1]) or parts[-1] in IGNORED_NAMES:
        return "ignored_dir"
    if ext in BINARY_EXT or not isinstance(text, str) or "\x00" in text[:8192]:
        return "binary"
    try:
        size = len(text.encode("utf-8"))
    except UnicodeEncodeError:
        return "binary"
    if not text.strip():
        return "empty"
    return "too_large" if size > CAPS["max_file_bytes"] else None


def add_rosie_routes(app: FastAPI, hooks: Any, dep: list[Any]) -> None:
    """``hooks`` comes from ``add_search_routes``: store, load_files, ask, drop, ready."""
    store = hooks.store
    lock = threading.RLock()
    cond = threading.Condition(lock)
    codes: dict[str, dict[str, Any]] = {}  # normalised code -> {case, exp}
    fails: list[float] = []
    cmds: dict[str, list[dict[str, str]]] = {}
    seen: dict[str, float] = {}  # case -> last agent contact (seconds)
    choose: dict[str, float] = {}  # case -> when the app asked for a folder
    jobs: dict[str, dict[str, Any]] = {}
    texts: dict[str, dict[str, str]] = {}  # case -> path -> text, while reading
    cancels: dict[str, threading.Event] = {}
    active: dict[str, str | None] = {"case": None}  # the one case ingesting now
    base = "/api/rosie"

    # ---- scope and auth ----
    def scope(token: str) -> str:
        if not token:
            raise _err(401, "missing_session", "send the X-Sherlock-Session header")
        if not _SESSION.match(token):
            raise _err(401, "invalid_session", "X-Sherlock-Session must be 32-128 chars of A-Z a-z 0-9 _ -")
        return "ro-" + hashlib.sha256(token.encode()).hexdigest()[:32]

    def machine_case(authorization: str) -> tuple[str, dict[str, Any]]:
        if not authorization.startswith("Bearer ") or not authorization[7:].strip():
            raise _err(401, "missing_machine_token", "Rosie must send Authorization: Bearer <machine token>")
        h = hashlib.sha256(authorization[7:].strip().encode()).hexdigest()
        idx = store.read("rt-" + h[:32], "machine")
        rec = store.read(pid(idx["case"]), "rosie") if idx else None
        if not rec or not hmac.compare_digest(rec["machine_hash"], h):
            raise _err(401, "invalid_machine_token", "this Rosie is not paired (any more); pair her again")
        with lock:
            seen[idx["case"]] = time.time()
        return idx["case"], rec

    def awake(case: str) -> bool:
        return time.time() - seen.get(case, 0) <= AWAKE_S

    # ---- ingest state ----
    def save(case: str, st: dict[str, Any]) -> None:
        try:
            store.write(case, "rostatus", st)
        except OSError:
            log.warning("could not persist rosie status")

    def expire(case: str) -> None:
        """A reading ingest with no upload for STALL_S fails and frees the slot."""
        with lock:
            st = jobs.get(case)
            if st and st["state"] == "reading" and time.time() - st["activity"] > STALL_S:
                st.update(state="failed", finished_ms=int(time.time() * 1000),
                          error={"code": "rosie_went_away", "message": "Rosie stopped sending files; choose the folder again"})
                texts.pop(case, None)
                hooks.drop(case)
                save(case, st)
            if active["case"] and (active["case"] not in jobs or jobs[active["case"]]["state"] not in BUSY):
                active["case"] = None

    def current(case: str) -> dict[str, Any] | None:
        expire(case)
        st = jobs.get(case)
        if st is None:
            st = store.read(case, "rostatus")
            if st and st["state"] in BUSY:
                st = {**st, "state": "failed", "error": {"code": "interrupted", "message": "service restarted during ingest; choose the folder again"}}
        return dict(st) if st else None

    def view(case: str) -> dict[str, Any]:
        rec = store.read(pid(case), "rosie")
        st = current(case)
        age = time.time() - seen[case] if case in seen else None
        conn = "not_paired" if not rec else ("connected" if awake(case) else "asleep")
        if not rec:
            state, msg = "not_paired", "Rosie is not paired yet. Download her and use your pairing code."
        elif st:
            state = st["state"]
            n, sk = st["files_read"], sum(st["skipped"].values())
            msg = {
                "reading": f"Rosie is reading your folder ({n} files so far).",
                "indexing": f"Sherlock is indexing {n} files.",
                "ready": f"Ready. {n} files read, {sk} skipped, {st['passages']} passages."
                         + (" Rosie is asleep, but your folder is still here." if conn == "asleep" else ""),
                "failed": (st.get("error") or {}).get("message", "Something went wrong."),
            }.get(state, "")
        elif case in choose and time.time() - choose[case] < CHOOSE_TTL and conn == "connected":
            state, msg = "choosing_folder", "Rosie is waiting for you to pick a folder on your computer."
        elif conn == "connected":
            state, msg = "connected", "Rosie is here. Choose a folder."
        else:
            state, msg = "asleep", "Rosie is asleep. Start her again on your computer."
        s = st or {}
        return {
            "state": state, "connection": conn, "message": msg,
            "machine": {"name": rec["name"], "version": rec["version"], "paired_ms": rec["paired_ms"]} if rec else None,
            "last_seen_ms": int(seen[case] * 1000) if case in seen else 0,
            "last_seen_age_s": round(age) if age is not None else None,
            "folder": s.get("folder"), "files_read": s.get("files_read", 0),
            "files_skipped": sum(s.get("skipped", {}).values()), "skipped": dict(s.get("skipped", {})),
            "bytes_ingested": s.get("bytes_ingested", 0), "passages": s.get("passages", 0),
            "truncated": s.get("truncated", False), "error": s.get("error"),
            "pairing": {"code_open": any(c["case"] == case and c["exp"] > time.time() for c in codes.values())},
            "caps": dict(CAPS), "started_ms": s.get("started_ms", 0), "finished_ms": s.get("finished_ms", 0),
        }

    def forget_files(case: str) -> None:
        with lock:
            if case in cancels:
                cancels[case].set()
            texts.pop(case, None)
            jobs.pop(case, None)
            choose.pop(case, None)
            hooks.drop(case)
            store.path(case, "rostatus").unlink(missing_ok=True)
            if active["case"] == case:
                active["case"] = None

    def queue(case: str, kind: str) -> None:
        with cond:
            q = cmds.setdefault(case, [])
            if not any(c["type"] == kind for c in q):  # repeats do not pile up
                q.append({"id": "c" + secrets.token_hex(4), "type": kind})
            cond.notify_all()

    def index(case: str, st: dict[str, Any], cancel: threading.Event, machine: str) -> None:
        try:
            files = texts.get(case, {})
            def alive() -> bool:
                return not cancel.is_set()
            out = hooks.load_files(case, st["folder"], ((p, t.replace("\r\n", "\n")) for p, t in list(files.items())),
                                   repo=st["folder"], branch="", on_file=alive, machine=machine)
            if out["rejected"]:
                st["skipped"]["rejected"] = out["rejected"]
                st["files_read"] -= out["rejected"]
            st["passages"] = out["passages"]
            if cancel.is_set():
                raise InterruptedError("detached")
            st.update(state="ready", error=None)
        except InterruptedError:
            hooks.drop(case)
            st["state"] = "detached"
        except ValueError as e:
            st.update(state="failed", error={"code": "no_text_files", "message": str(e) or "no text files"})
        except Exception as e:  # keep the service up; status shows why
            log.exception("rosie ingest failed")
            st.update(state="failed", error={"code": "intake_failed", "message": f"could not index the files ({type(e).__name__})"})
        finally:
            texts.pop(case, None)
            st["finished_ms"] = int(time.time() * 1000)
            if st["state"] == "failed":
                hooks.drop(case)
            if st["state"] != "detached":
                save(case, st)
            with lock:
                if active["case"] == case:
                    active["case"] = None

    # ---- app routes ----
    @app.post(f"{base}/pair", status_code=201, dependencies=dep)
    def pair(x_sherlock_session: str = Header(default="")) -> dict[str, Any]:
        case = scope(x_sherlock_session)
        with lock:
            now = time.time()
            for c in [k for k, v in codes.items() if v["case"] == case or v["exp"] < now]:
                del codes[c]
            code = "".join(secrets.choice(ALPHABET) for _ in range(8))
            codes[code] = {"case": case, "exp": now + CODE_TTL}
        return {"code": f"{code[:4]}-{code[4:]}", "expires_in": CODE_TTL, "expires_ms": int((now + CODE_TTL) * 1000)}

    @app.get(f"{base}/status", dependencies=dep)
    def status(x_sherlock_session: str = Header(default="")) -> dict[str, Any]:
        return view(scope(x_sherlock_session))

    @app.post(f"{base}/choose-folder", status_code=202, dependencies=dep)
    def choose_folder(x_sherlock_session: str = Header(default="")) -> dict[str, bool]:
        case = scope(x_sherlock_session)
        if not store.read(pid(case), "rosie"):
            raise _err(409, "not_paired", "pair Rosie first")
        st = current(case)
        if st and st["state"] in BUSY:
            raise _err(409, "ingest_in_progress", "Rosie is still reading the current folder")
        if not awake(case):
            raise _err(409, "rosie_asleep", "Rosie is asleep. Start her again on your computer.")
        with lock:
            choose[case] = time.time()
        queue(case, "choose_folder")
        return {"requested": True}

    @app.post(f"{base}/ask", dependencies=dep)
    def ask(body: AskBody, x_sherlock_session: str = Header(default="")) -> dict[str, Any]:
        case = scope(x_sherlock_session)
        st = current(case)
        if st is None or st["state"] == "detached":
            raise _err(404, "no_folder_attached", "choose a folder first")
        if st["state"] != "ready" or not hooks.ready(case):
            raise _err(409, "not_ready", f"folder is {st['state']}", state=st["state"], last_error=st.get("error"))
        if not body.question.strip():
            raise _err(422, "empty_question", "question is empty")
        out = hooks.ask(case, body.question)
        out["folder"] = {"folder": st["folder"], "machine": (store.read(pid(case), "rosie") or {}).get("name")}
        return out

    @app.post(f"{base}/detach", dependencies=dep)
    def detach(x_sherlock_session: str = Header(default="")) -> dict[str, str]:
        case = scope(x_sherlock_session)
        had = store.read(pid(case), "rosie") is not None
        forget_files(case)
        if had:
            queue(case, "detach")
        return {"state": "detached"}

    @app.post(f"{base}/unpair", dependencies=dep)
    def unpair(x_sherlock_session: str = Header(default="")) -> dict[str, str]:
        case = scope(x_sherlock_session)
        rec = store.read(pid(case), "rosie")
        forget_files(case)
        if rec:
            queue(case, "unpair")
            shutil.rmtree(store.root / ("rt-" + rec["machine_hash"][:32]), ignore_errors=True)
            shutil.rmtree(store.root / pid(case), ignore_errors=True)
        return {"state": "not_paired"}

    # ---- agent routes ----
    @app.post(f"{base}/agent/redeem")
    def redeem(body: RedeemBody) -> dict[str, Any]:
        now = time.time()
        with lock:
            fails[:] = [t for t in fails if now - t < 60]
            if len(fails) >= FAIL_LIMIT:
                raise HTTPException(status_code=429, headers={"Retry-After": "30"},
                                    detail={"error": "too_many_attempts", "message": "too many wrong codes; wait a little"})
            key = re.sub(r"[\s-]", "", body.code).upper()
            hit = codes.pop(key, None)
            if not hit or hit["exp"] < now:
                fails.append(now)
                raise _err(400, "invalid_code", "that code is wrong or has run out; ask for a new one")
            case = hit["case"]
        if not _MACHINE.match(body.machine_name.strip()) or len(body.rosie_version) > 40 or _CTRL.search(body.rosie_version):
            raise _err(400, "bad_request", "machine_name must be 1-60 letters, digits, spaces or . _ -")
        token = secrets.token_urlsafe(32)
        h = hashlib.sha256(token.encode()).hexdigest()
        old = store.read(pid(case), "rosie")
        if old:  # a new machine replaces the old one
            shutil.rmtree(store.root / ("rt-" + old["machine_hash"][:32]), ignore_errors=True)
        rec = {"machine_hash": h, "name": body.machine_name.strip(), "version": body.rosie_version.strip(),
               "machine_id": "m-" + h[:12], "paired_ms": int(now * 1000)}
        store.write("rt-" + h[:32], "machine", {"case": case})
        store.write(pid(case), "rosie", rec)
        with lock:
            seen[case] = now
        return {"machine_token": token, "machine_id": rec["machine_id"], "poll_wait_s": POLL_MAX, "caps": dict(CAPS)}

    @app.get(f"{base}/agent/poll")
    def poll(wait: int = POLL_MAX, authorization: str = Header(default="")) -> dict[str, Any]:
        case, _ = machine_case(authorization)
        deadline = time.time() + max(1, min(wait, POLL_MAX))
        with cond:
            while not cmds.get(case):
                left = deadline - time.time()
                if left <= 0:
                    break
                cond.wait(timeout=left)
            out = cmds.pop(case, [])
            seen[case] = time.time()
        return {"commands": out, "server_ms": int(time.time() * 1000)}

    @app.post(f"{base}/agent/bye")
    def bye(authorization: str = Header(default="")) -> dict[str, bool]:
        case, _ = machine_case(authorization)
        with lock:
            seen[case] = 0
        return {"ok": True}

    @app.get(f"{base}/agent/status")
    def agent_status(authorization: str = Header(default="")) -> dict[str, Any]:
        return view(machine_case(authorization)[0])

    @app.post(f"{base}/agent/folder", status_code=202)
    def folder(body: FolderBody, authorization: str = Header(default="")) -> dict[str, Any]:
        case, _ = machine_case(authorization)
        label = body.folder.strip()
        if not label or len(label) > 300 or _CTRL.search(label):
            raise _err(400, "bad_request", "folder must be a label of 1-300 characters")
        expire(case)
        with lock:
            cur = jobs.get(case)
            if cur and cur["state"] in BUSY:
                raise _err(409, "ingest_in_progress", "this person is already ingesting; wait or detach")
            if active["case"] and active["case"] != case:
                raise HTTPException(status_code=429, headers={"Retry-After": "15"},
                                    detail={"error": "busy", "message": "another folder is being read; retry shortly"})
            hooks.drop(case)  # one folder per person: replace the previous one
            st = {"state": "reading", "ingest_id": "i-" + secrets.token_hex(4), "folder": label, "files_read": 0,
                  "skipped": {}, "bytes_ingested": 0, "passages": 0, "truncated": False, "error": None,
                  "started_ms": int(time.time() * 1000), "finished_ms": 0, "activity": time.time()}
            jobs[case], texts[case], cancels[case] = st, {}, threading.Event()
            active["case"] = case
            choose.pop(case, None)
        return {"ingest_id": st["ingest_id"], "caps": dict(CAPS)}

    def reading(case: str, ingest_id: str) -> dict[str, Any]:
        expire(case)
        st = jobs.get(case)
        if st is None or st["ingest_id"] != ingest_id:
            raise _err(404, "unknown_ingest", "that ingest_id is not the current one")
        if st["state"] != "reading":
            raise _err(409, "not_reading", f"this ingest is {st['state']}")
        return st

    @app.post(f"{base}/agent/files")
    async def files(request: Request, authorization: str = Header(default="")) -> dict[str, Any]:
        case, _ = machine_case(authorization)
        if int(request.headers.get("content-length") or 0) > REQ_MAX:
            raise _err(413, "too_large", "one request may be at most 1.5 MB")
        raw = await request.body()
        if len(raw) > REQ_MAX:
            raise _err(413, "too_large", "one request may be at most 1.5 MB")
        try:
            body = FilesBody(**json.loads(raw))
        except (ValueError, TypeError):
            raise _err(400, "bad_request", "body must be {ingest_id, files:[{path, text}]}") from None
        if len(body.files) > FILES_PER_CALL:
            raise _err(400, "bad_request", f"at most {FILES_PER_CALL} files per call")
        rejected: list[dict[str, str]] = []
        with lock:
            st = reading(case, body.ingest_id)
            got = texts[case]
            for f in body.files:
                path, text = f.get("path"), f.get("text")
                why = skip_reason(path, text)
                if why is None:
                    size = len(text.encode("utf-8"))
                    if path in got:
                        why = "duplicate"
                    elif len(got) >= CAPS["max_files"]:
                        why = "over_file_cap"
                    elif st["bytes_ingested"] + size > CAPS["max_total_bytes"]:
                        why = "over_total_cap"
                if why:
                    st["skipped"][why] = st["skipped"].get(why, 0) + 1
                    rejected.append({"path": path if isinstance(path, str) else "", "reason": why})
                    st["truncated"] = st["truncated"] or why in ("over_file_cap", "over_total_cap")
                else:
                    got[path] = text
                    st["bytes_ingested"] += size
                    st["files_read"] += 1
            st["activity"] = time.time()
            full = len(got) >= CAPS["max_files"] or st["bytes_ingested"] >= CAPS["max_total_bytes"]
            return {"accepted": len(body.files) - len(rejected), "rejected": rejected, "files_read": st["files_read"],
                    "bytes_ingested": st["bytes_ingested"], "full": full}

    @app.post(f"{base}/agent/finish", status_code=202)
    def finish(body: FinishBody, authorization: str = Header(default="")) -> dict[str, str]:
        case, rec = machine_case(authorization)
        with lock:
            st = reading(case, body.ingest_id)
            for k, v in body.skipped.items():
                if re.match(r"^[a-z_]{1,30}$", k) and 0 <= v <= 1_000_000:
                    st["skipped"][k] = st["skipped"].get(k, 0) + v
            if not texts[case]:
                st.update(state="failed", finished_ms=int(time.time() * 1000),
                          error={"code": "no_text_files", "message": "no text or code files were found in that folder"})
                save(case, st)
                active["case"] = None
                raise _err(400, "no_text_files", "no text or code files were found in that folder")
            st["state"] = "indexing"
        threading.Thread(target=index, args=(case, st, cancels[case], rec["name"]), daemon=True).start()
        return {"state": "indexing"}
