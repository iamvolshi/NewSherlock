"""Sherlock application API boundary.

This module is a thin adapter over the existing Sherlock services. It exposes a
minimal HTTP surface that the NewSherlock frontend consumes. It creates no
Sherlock semantics, duplicates no ERIE Evidence, and manufactures no reasoning,
confidence, citations, ranking, or summaries. It returns explicit failures
rather than silently repairing state.

Sherlock remains authoritative: the API holds an in-process registry of open
cases and forwards commands to the existing application services. The durable
case library (``CaseLibrary`` over the existing OCME-015
``FileSherlockRepository``) is the persistent authority; the open registry is
merely a process-local convenience. Nothing investigative is owned by the
transport layer.
"""

from __future__ import annotations

import datetime
import hmac
import logging
import mimetypes
import os
import re
import sqlite3
import tempfile
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests
from erie.docket import FileDocketRepository
from erie.docket.exceptions import (
    DocketError,
    DocketNotFoundError,
    DocketRepositoryError,
)
from erie.session.models import SessionState
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from sherlock.auth import get_current_user
from sherlock.binding import SherlockBinding, is_running, shutdown, start
from sherlock.case_library import CaseLibrary, CaseMeta
from sherlock.exceptions import (
    DuplicateEvidenceError,
    ReasoningUnavailableError,
    SherlockError,
    SherlockValidationError,
)
from sherlock.export_api import add_export_routes
from sherlock.gemini_brief import (
    GeminiBriefResult,
    build_manifest_summary,
    gemini_available,
    generate_gemini_brief,
    get_gemini_model,
)
from sherlock.intake import register_file
from sherlock.investigation import (
    InvestigationContext,
    close_investigation,
    find_evidence_in_store,
    open_investigation,
)
from sherlock.lifecycle import create_identity
from sherlock.manifest import build_manifest, validate_manifest
from sherlock.persistence import load as load_context
from sherlock.persistence import save as save_context
from sherlock.provenance import (
    provenance_failure_reason,
    provenance_unavailable,
    serialize_ask_provenance,
    serialize_docket_index,
    serialize_docket_provenance,
)
from sherlock.reasoning import reason
from sherlock.report import build_report, render_report
from sherlock.repository import FileSherlockRepository, SherlockRepositoryError
from sherlock.retrieval import retrieve

DEFAULT_CASE_STORE = ".sherlock"
_VALID_CASE_ID = re.compile(r"^investigation_[0-9a-fA-F]{16}$")
MAX_EVIDENCE_BYTES = 25 * 1024 * 1024


class CreateCaseBody(BaseModel):
    name: str = "Untitled Case"


class AccessRequestBody(BaseModel):
    email: str
    recover: str = ""


# Mined from the see.io build (58f1a64): the only stateful surface is the
# START RECOVERY form. Access requests live in a small SQLite store under
# /data (the volume is empty on a fresh deploy, so the schema is created on
# first boot) and answer with a SHK- reference.
_ACCESS_DB_DIR = Path(os.environ.get("DATA_DIR", "/data"))
_ACCESS_DB_PATH = _ACCESS_DB_DIR / "app.db"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Optional delivery wiring (resolved from the environment). If unset, access
# requests simply land in SQLite and are mirrored to the structured logs so
# they can be read from Cloud Run without a DB shell.
_ACCESS_WEBHOOK_URL = os.environ.get("ACCESS_REQUEST_WEBHOOK_URL") or None
_ACCESS_EMAIL_TO = os.environ.get("ACCESS_REQUEST_EMAIL_TO") or None
_ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN") or None
_access_logger = logging.getLogger("sherlock.access")
# Ensure delivery logs are visible even if no other logging is configured
# (e.g. `python -m sherlock serve` without uvicorn's default handlers).
if not logging.getLogger().handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    logging.getLogger().addHandler(_handler)
    logging.getLogger().setLevel(logging.INFO)


def _init_access_db() -> None:
    """First-boot initialization: /data may be empty or absent on a fresh deploy."""
    _ACCESS_DB_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(_ACCESS_DB_PATH) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS access_requests ("
            "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "  ts TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,"
            "  email TEXT NOT NULL,"
            "  recover TEXT NOT NULL DEFAULT ''"
            ")"
        )


class RetrieveBody(BaseModel):
    query: str
    limit: int = 10


class AskBody(BaseModel):
    question: str


class GeminiBriefBody(BaseModel):
    report_markdown: str | None = None


@dataclass
class OpenCase:
    """A case currently open in the process: its context and dirty flag."""

    context: InvestigationContext
    dirty: bool = False


@dataclass
class ServerState:
    """In-process API state: one Sherlock binding and the open-case registry."""

    binding: SherlockBinding | None = None
    library: CaseLibrary | None = None
    cases: dict[str, OpenCase] = field(default_factory=dict)


def _default_static_dir() -> str | None:
    """Return the repository root that holds the frontend, if present."""
    root = Path(__file__).resolve().parents[2]
    return str(root) if (root / "index.html").exists() else None


def _resolve_case_store(case_store: str | os.PathLike[str] | None) -> Path:
    if case_store is None:
        return Path.cwd() / DEFAULT_CASE_STORE
    return Path(case_store)


def _artifact_display_map(
    context: InvestigationContext, evidence_ids: tuple[str, ...]
) -> dict[str, str]:
    """Map ERIE provenance tokens to the original artifact identity.

    ERIE claim/answer text embeds the provenance token
    (``source_id//reference-location``) or the bare intake location — a
    truthful but investigator-meaningless backend processing path (for
    uploads, a temporary file path). Where Sherlock recorded the real
    artifact identity at intake, map the token to that identity for
    presentation only. Upload metadata carries two names: ``location`` — the
    investigator-supplied artifact identity (e.g. the uploaded filename),
    which takes precedence — and ``original_filename``, the name of the file
    physically read, which for HTTP uploads is the server's temporary receive
    file and must not be preferred. The stored provenance is untouched.
    Tokens without a truthful mapping are left verbatim — never guessed at.
    """
    pairs: list[tuple[str, str]] = []
    basenames: dict[str, int] = {}
    fullpaths: dict[str, int] = {}
    per_item: list[tuple[str, str, str]] = []  # (source_id, location, name)
    for evidence_id in evidence_ids:
        evidence = find_evidence_in_store(context.evidence_store, evidence_id)
        if evidence is None:
            continue
        reference = getattr(evidence, "reference", None)
        location = str(getattr(reference, "location", "") or "")
        source_id = str(getattr(reference, "source_id", "") or "")
        metadata = getattr(evidence, "metadata", None)
        if not isinstance(metadata, dict):
            continue
        name = metadata.get("location") or metadata.get("original_filename")
        if not isinstance(name, str) or not name.strip():
            continue
        name = name.strip()
        per_item.append((source_id, location, name))
        basename = Path(location).name if location else ""
        if source_id and basename:
            pairs.append((f"{source_id}/{basename}", name))
            pairs.append((f"{source_id}//{basename}", name))
        if source_id and location:
            pairs.append((f"{source_id}//{location}", name))
            pairs.append((f"{source_id}/{location}", name))
        if location:
            fullpaths[location] = fullpaths.get(location, 0) + 1
        if basename:
            basenames[basename] = basenames.get(basename, 0) + 1

    # Full paths and basenames map only when they identify exactly one artifact.
    for _source_id, location, name in per_item:
        if location and fullpaths.get(location) == 1:
            pairs.append((location, name))
        basename = Path(location).name if location else ""
        if basename and basenames.get(basename) == 1:
            pairs.append((basename, name))

    # Longest-first replacement prevents partial-token shadowing.
    mapping = dict(sorted(pairs, key=lambda item: len(item[0]), reverse=True))
    return mapping


def _present_artifact_names(text: str, mapping: dict[str, str]) -> str:
    """Replace provenance tokens with artifact names in display text."""
    for token, name in mapping.items():
        if token in text:
            text = text.replace(token, name)
    return text


def create_app(
    *,
    case_store: str | os.PathLike[str] | None = None,
    evidence_store_path: str | None = None,
    static_dir: object = _default_static_dir,
) -> FastAPI:
    """Build the Sherlock HTTP application.

    Starts a single Sherlock binding for the process lifetime, backed by the
    case library's shared durable ERIE EvidenceStore. When ``static_dir`` is not
    ``None`` the frontend is served from that directory at the root.
    """
    store_root = _resolve_case_store(case_store)
    library = CaseLibrary(store_root)
    store_path = evidence_store_path or library.evidence_store_path()
    state = ServerState(library=library)

    @asynccontextmanager
    async def _lifespan(_app: FastAPI) -> Any:
        _init_access_db()
        state.binding = start("Sherlock", evidence_store_path=store_path)
        try:
            yield
        finally:
            if state.binding is not None:
                binding = state.binding
                state.binding = None
                shutdown(binding)

    app = FastAPI(title="Sherlock API", version="0.1.0", lifespan=_lifespan)

    from sherlock.auth import add_auth_routes
    add_auth_routes(app)

    def _binding() -> SherlockBinding:
        if state.binding is None:
            raise SherlockValidationError("Sherlock is not running.")
        return state.binding

    def _validate_case_id(case_id: str) -> None:
        if not _VALID_CASE_ID.match(case_id):
            raise HTTPException(status_code=400, detail=f"invalid case id: {case_id!r}")

    def _reload_context(case_id: str) -> InvestigationContext:
        """Reload a persisted case from the durable library."""
        _validate_case_id(case_id)
        if not library.exists(case_id):
            raise HTTPException(status_code=404, detail=f"case {case_id!r} not found")
        repository = FileSherlockRepository(library.case_path(case_id))
        return load_context(
            create_identity("Sherlock"),
            repository=repository,
            evidence_store=_binding().evidence_store,
            retriever=_binding().retriever,
            reasoning_engine=_binding().reasoning_engine,
        )

    def _require_case(case_id: str) -> InvestigationContext:
        """Return an open case, reopening persisted state when needed.

        The durable case library is the source of truth. ``state.cases`` is only
        a process-local cache, so a Cloud Run restart, scale-out instance, or
        stale browser tab must not make manifest/ask/report/export endpoints
        fail with a false 404 when the case already exists on disk.
        """
        _validate_case_id(case_id)
        open_case = state.cases.get(case_id)
        if open_case is not None:
            return open_case.context
        context = _reload_context(case_id)
        state.cases[case_id] = OpenCase(context=context, dirty=False)
        _sync_index(case_id, context)
        return context

    def _status(case_id: str) -> str:
        open_case = state.cases.get(case_id)
        if open_case is not None:
            return "dirty" if open_case.dirty else "open"
        meta = library.get_meta(case_id)
        if meta is None:
            return "unknown"
        return "closed" if meta.state == "closed" else "saved"

    def _sync_index(case_id: str, context: InvestigationContext) -> None:
        library.update(
            case_id,
            evidence_count=len(context.workspace.evidence_ids),
            state="open" if case_id in state.cases else "saved",
        )

    def _require_owned_meta(
        case_id: str, user: dict[str, Any]
    ) -> "CaseMeta":
        """Central ownership gate: check only, never loads the case payload.

        Order is deliberate:
        1. the caller has already been authenticated by the route dependency;
        2. the case id must be well-formed (400 for malformed ids);
        3. ownership is checked BEFORE any case content is materialized.

        Fail-closed: an unknown id, a creator-owned case belonging to
        someone else, and a legacy case with no recorded owner all return
        404 — possession of a case id never reveals its existence or content.
        """
        try:
            _validate_case_id(case_id)
        except HTTPException as exc:
            # Malformed ids cannot name a real case: answer as "not found",
            # never as a shape error, so the id format cannot be probed.
            raise HTTPException(
                status_code=404, detail="case not found"
            ) from exc
        meta = library.get_meta(case_id)
        if meta is None:
            raise HTTPException(status_code=404, detail=f"case {case_id!r} not found")
        if not meta.owner_id or meta.owner_id != str(user.get("uid", "")):
            raise HTTPException(status_code=404, detail=f"case {case_id!r} not found")
        return meta

    def _require_owned_case(
        case_id: str, user: dict[str, Any]
    ) -> InvestigationContext:
        """Ownership gate + case load (for operations needing the context)."""
        _require_owned_meta(case_id, user)
        return _require_case(case_id)

    def _route_methods(path: str) -> list[str]:
        methods: set[str] = set()
        for route in app.routes:
            if getattr(route, "path", "") == path:
                methods.update(
                    method
                    for method in getattr(route, "methods", set())
                    if method not in {"HEAD", "OPTIONS"}
                )
        return sorted(methods)

    def _writable_probe(path: Path) -> tuple[bool, str]:
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".readiness_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
        except OSError as exc:
            return False, str(exc)
        return True, "ok"

    def _export_payment_required() -> bool:
        value = (
            os.environ.get("SHERLOCK_EXPORT_PAYMENT_REQUIRED")
            or os.environ.get("REQUIRE_EXPORT_PAYMENT")
            or ""
        )
        return value.strip().lower() in {"1", "true", "yes", "on", "required"}

    def _export_payment_url() -> str:
        return (
            os.environ.get("STRIPE_EXPORT_CHECKOUT_URL")
            or os.environ.get("SHERLOCK_STRIPE_EXPORT_URL")
            or os.environ.get("REPORT_PAYMENT_URL")
            or os.environ.get("SHERLOCK_REPORT_PAYMENT_URL")
            or ""
        )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        bound = state.binding is not None and is_running(state.binding)
        return {"ok": True, "service": "sherlock", "erie_bound": bound}

    @app.post("/api/access-request")
    def access_request(payload: AccessRequestBody) -> JSONResponse:
        email = payload.email.strip()[:180]
        recover = payload.recover.strip()[:1200]
        if not _EMAIL_RE.match(email):
            raise HTTPException(
                status_code=422, detail="A working email address is required."
            )
        ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with sqlite3.connect(_ACCESS_DB_PATH) as conn:
            cur = conn.execute(
                "INSERT INTO access_requests (email, recover) VALUES (?, ?)",
                (email, recover),
            )
            case_id = cur.lastrowid or 0
        reference = "SHK-%04d" % (472 + case_id)
        forward = {
            "id": case_id,
            "ts": ts,
            "email": email,
            "recover": recover,
            "reference": reference,
        }
        if _ACCESS_WEBHOOK_URL:
            try:
                requests.post(_ACCESS_WEBHOOK_URL, json=forward, timeout=5)  # type: ignore[arg-type]
            except Exception as exc:  # noqa: BLE001 - delivery is best-effort
                _access_logger.warning("access_request webhook failed: %s", exc)
        _access_logger.info("access_request delivered", extra=forward)
        return JSONResponse({"ok": True, "reference": reference})

    @app.get("/api/access-requests")
    def list_access_requests(x_admin_token: str = Header(default="")) -> JSONResponse:
        if not _ADMIN_TOKEN:
            raise HTTPException(status_code=404, detail="Not configured.")
        if not hmac.compare_digest(x_admin_token, _ADMIN_TOKEN):
            raise HTTPException(status_code=401, detail="Invalid admin token.")
        with sqlite3.connect(_ACCESS_DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT id, ts, email, recover FROM access_requests "
                "ORDER BY id DESC LIMIT 100"
            ).fetchall()
        requests_out = [
            {
                "id": r["id"],
                "ts": r["ts"],
                "email": r["email"],
                "recover": r["recover"],
                "reference": "SHK-%04d" % (472 + (r["id"] or 0)),
            }
            for r in rows
        ]
        return JSONResponse({"ok": True, "count": len(requests_out), "requests": requests_out})

    @app.post("/api/cases")
    def create_case(
        body: CreateCaseBody,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        binding = _binding()
        name = (body.name or "").strip() or "Untitled Case"
        context = open_investigation(binding, name, name)
        case_id = context.investigation.canonical_id
        if library.exists(case_id):
            raise HTTPException(
                status_code=409,
                detail=f"case {name!r} already exists",
            )
        repository = FileSherlockRepository(library.case_path(case_id))
        save_context(context, repository)
        library.register(
            case_id,
            name=name,
            workspace_id=context.workspace.workspace_id,
            evidence_count=len(context.workspace.evidence_ids),
            state="open",
            owner_id=str(user.get("uid", "")),
        )
        state.cases[case_id] = OpenCase(context=context, dirty=False)
        return {
            "case_id": case_id,
            "workspace_id": context.workspace.workspace_id,
            "name": name,
            "status": "open",
        }

    @app.get("/api/cases")
    def list_cases(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        uid = str(user.get("uid", ""))
        cases: list[dict[str, Any]] = []
        for meta in library.list_cases():
            # Unowned cases (pre-ownership data) are never listed.
            if not meta.owner_id or meta.owner_id != uid:
                continue
            cases.append(
                {
                    "case_id": meta.case_id,
                    "name": meta.name,
                    "status": _status(meta.case_id),
                    "evidence_count": meta.evidence_count,
                    "updated_at": None,
                }
            )
        return {"cases": cases}

    def _snapshot(case_id: str, context: InvestigationContext) -> dict[str, Any]:
        workspace = context.workspace
        status = "closed" if context.session.state != SessionState.ACTIVE else "open"
        return {
            "case_id": case_id,
            "workspace_id": workspace.workspace_id,
            "name": workspace.workspace_name,
            "status": status,
            "evidence_count": len(workspace.evidence_ids),
            "source_count": len(workspace.sources),
            "claim_count": len(workspace.claims),
            "finding_count": len(workspace.findings),
            "relationship_count": len(workspace.relationships),
            "collection_count": len(workspace.collections),
            "timeline_event_count": len(workspace.timeline_events),
        }

    @app.get("/api/cases/{case_id}")
    def get_case(
        case_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        context = _require_owned_case(case_id, user)
        return _snapshot(case_id, context)

    @app.post("/api/cases/{case_id}/open")
    def open_case(
        case_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _require_owned_meta(case_id, user)
        context = _reload_context(case_id)
        state.cases[case_id] = OpenCase(context=context, dirty=False)
        _sync_index(case_id, context)
        return _snapshot(case_id, context)

    @app.post("/api/cases/{case_id}/save")
    def save_case(
        case_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        context = _require_owned_case(case_id, user)
        repository = FileSherlockRepository(library.case_path(case_id))
        save_context(context, repository)
        state.cases[case_id].dirty = False
        _sync_index(case_id, context)
        return {"saved": True, "case_id": case_id}

    @app.post("/api/cases/{case_id}/close")
    def close_case(
        case_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        context = _require_owned_case(case_id, user)
        repository = FileSherlockRepository(library.case_path(case_id))
        closed = close_investigation(context)
        save_context(closed, repository)
        state.cases.pop(case_id, None)
        library.update(
            case_id,
            evidence_count=len(closed.workspace.evidence_ids),
            state="closed",
        )
        return {"saved": True, "case_id": case_id, "status": "closed"}

    @app.post("/api/cases/{case_id}/evidence")
    async def upload_evidence(
        case_id: str,
        files: list[UploadFile] = File(...),
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        context = _require_owned_case(case_id, user)
        registered: list[dict[str, Any]] = []
        for upload in files:
            contents = await upload.read()
            if len(contents) > MAX_EVIDENCE_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"file '{upload.filename}' exceeds maximum size of {MAX_EVIDENCE_BYTES // (1024*1024)} MB",
                )
            suffix = Path(upload.filename or "file").suffix or ".bin"
            temp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
            try:
                temp.write(contents)
                temp.close()
                before = set(context.workspace.evidence_ids)
                context = register_file(context, temp.name, source_location=upload.filename or temp.name)
            finally:
                Path(temp.name).unlink(missing_ok=True)
            new_ids = set(context.workspace.evidence_ids) - before
            evidence_id = next(iter(new_ids)) if new_ids else ""
            registered.append(
                {
                    "canonical_id": evidence_id,
                    "filename": upload.filename or "",
                    "content_type": upload.content_type or "",
                    "size_bytes": len(contents),
                }
            )
        state.cases[case_id] = OpenCase(context=context, dirty=True)
        save_context(context, FileSherlockRepository(library.case_path(case_id)))
        state.cases[case_id].dirty = False
        _sync_index(case_id, context)
        manifest = build_manifest(context)
        return {
            "registered": registered,
            "manifest": {"evidence_count": manifest.evidence_count},
        }

    @app.get("/api/cases/{case_id}/manifest")
    def get_manifest(
        case_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        context = _require_owned_case(case_id, user)
        manifest = build_manifest(context)
        validation = validate_manifest(context)
        return {
            "case_id": case_id,
            "evidence_count": manifest.evidence_count,
            "source_count": manifest.source_count,
            "integrity": manifest.integrity,
            "issues": [issue.message for issue in validation.issues],
            "entries": [
                {
                    "evidence_id": entry.evidence_id,
                    "source_ids": list(entry.source_ids),
                    "available": entry.available,
                    "registered": entry.registered,
                }
                for entry in manifest.entries
            ],
        }

    @app.post("/api/cases/{case_id}/retrieve")
    def retrieve_case(
        case_id: str,
        body: RetrieveBody,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        context = _require_owned_case(case_id, user)
        view = retrieve(context, body.query, limit=body.limit)
        manifest = build_manifest(context)
        source_by_evidence = {
            entry.evidence_id: (entry.source_ids[0] if entry.source_ids else "")
            for entry in manifest.entries
        }
        return {
            "query": view.query,
            "count": view.result_count,
            "results": [
                {
                    "canonical_id": evidence_id,
                    "source_id": source_by_evidence.get(evidence_id, ""),
                    "label": evidence_id,
                }
                for evidence_id in view.evidence_ids
            ],
        }

    @app.post("/api/cases/{case_id}/ask")
    def ask_case(
        case_id: str,
        body: AskBody,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        context = _require_owned_case(case_id, user)
        try:
            docket_repository = FileDocketRepository(library.docket_store_path(case_id))
        except DocketRepositoryError as exc:
            view = reason(context, body.question, limit=10)
            provenance = provenance_unavailable(provenance_failure_reason(exc))
        else:
            view = reason(
                context, body.question, limit=10, docket_repository=docket_repository
            )
            provenance = serialize_ask_provenance(
                view.docketed_answer, view.provenance_error, docket_repository
            )
        status = "SUPPORTED" if view.status.value == "success" else "NO_SUPPORT"
        # Contract: ``status`` is epistemic only (SUPPORTED/NO_SUPPORT —
        # whether the case evidence supports an answer), and ``service_state``
        # tells the client whether the reasoning service completed. A service
        # failure never wears a NO_SUPPORT label.
        # Presentation only: claim/answer strings cite the artifact the
        # investigator actually supplied (e.g. the uploaded filename) instead
        # of the backend's temporary processing location.  The underlying
        # provenance payload is untouched.
        display = _artifact_display_map(context, tuple(view.evidence_ids))
        answer = _present_artifact_names(view.output, display)
        claims = [_present_artifact_names(claim, display) for claim in view.claims]
        return {
            "question": view.question,
            "status": status,
            "service_state": "ok",
            "answer": answer,
            "supporting_refs": list(view.evidence_ids),
            "claims": claims,
            "provenance": provenance,
        }

    @app.post("/api/cases/{case_id}/gemini-brief")
    def gemini_brief_case(
        case_id: str,
        body: GeminiBriefBody | None = None,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        """Generate a grounded operator brief from the case's deterministic report.

        The brief is generated by Gemini using only the validated case report
        and manifest summary as inputs. ERIE remains responsible for evidence
        identity, retrieval, support validation, and provenance. This endpoint
        does not decide support, does not invent evidence, and does not modify
        the underlying case state.
        """
        context = _require_owned_case(case_id, user)
        report_markdown = (
            (body.report_markdown if body else None)
            or render_report(build_report(context))
        )
        manifest = build_manifest(context)
        manifest_summary = build_manifest_summary(manifest.entries)
        result: GeminiBriefResult = generate_gemini_brief(
            case_id=case_id,
            report_markdown=report_markdown,
            manifest_summary=manifest_summary,
        )
        grounding = dict(result.grounding)
        grounding["evidence_count"] = manifest.evidence_count
        return {
            "ok": result.ok,
            "provider": result.provider,
            "model": result.model,
            "brief": result.brief,
            "grounding": grounding,
            "error": result.error,
        }

    @app.get("/api/cases/{case_id}/dockets")
    def docket_index(
        case_id: str,
        user: dict[str, Any] = Depends(get_current_user),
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
    ) -> dict[str, Any]:
        _require_owned_meta(case_id, user)
        if target is not None and not target.strip():
            raise HTTPException(
                status_code=400, detail="target filter must be non-empty."
            )

        def _parse_flag(value: str | None, name: str) -> bool | None:
            if value is None:
                return None
            normalized = value.strip().lower()
            if normalized not in ("true", "false"):
                raise HTTPException(
                    status_code=400,
                    detail=f"{name} filter must be 'true' or 'false'.",
                )
            return normalized == "true"

        unresolved_flag = _parse_flag(unresolved, "unresolved")
        has_parent_flag = _parse_flag(has_parent, "has_parent")
        has_retrieval_context_flag = _parse_flag(
            has_retrieval_context, "has_retrieval_context"
        )
        has_derived_outputs_flag = _parse_flag(
            has_derived_outputs, "has_derived_outputs"
        )
        revision_value: int | None = None
        if revision is not None:
            stripped = revision.strip()
            try:
                revision_value = int(stripped, 10)
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail="revision filter must be a non-negative integer.",
                ) from None
            if revision_value < 0:
                raise HTTPException(
                    status_code=400,
                    detail="revision filter must be a non-negative integer.",
                )
        try:
            repository = FileDocketRepository(library.docket_store_path(case_id))
        except DocketRepositoryError as exc:
            raise HTTPException(
                status_code=400, detail=f"docket store unavailable: {exc}"
            ) from None
        try:
            return serialize_docket_index(
                case_id,
                repository,
                target=target,
                unresolved=unresolved_flag,
                status=status,
                source_id=source_id,
                evidence_id=evidence_id,
                parent_docket_id=parent_docket_id,
                has_parent=has_parent_flag,
                revision=revision_value,
                retrieval_context_id=retrieval_context_id,
                has_retrieval_context=has_retrieval_context_flag,
                derived_output_id=derived_output_id,
                has_derived_outputs=has_derived_outputs_flag,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.get("/api/cases/{case_id}/dockets/{docket_id}/provenance")
    def docket_provenance(
        case_id: str,
        docket_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _require_owned_meta(case_id, user)
        try:
            repository = FileDocketRepository(library.docket_store_path(case_id))
        except DocketRepositoryError as exc:
            raise HTTPException(
                status_code=400, detail=f"docket store unavailable: {exc}"
            ) from None
        try:
            provenance = serialize_docket_provenance(docket_id, repository)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except DocketNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except DocketError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        return {"case_id": case_id, "provenance": provenance}

    @app.post("/api/cases/{case_id}/report")
    def report_case(
        case_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        context = _require_owned_case(case_id, user)
        report = build_report(context)
        return {
            "case_id": case_id,
            "format": "markdown",
            "content": render_report(report),
        }

    add_export_routes(app, _require_owned_case)

    @app.get("/api/readiness")
    def readiness() -> JSONResponse:
        bound = state.binding is not None and is_running(state.binding)
        store_ok, store_detail = _writable_probe(store_root)
        required_routes = {
            "/api/health": {"GET"},
            "/api/config": {"GET"},
            "/api/cases": {"GET", "POST"},
            "/api/cases/{case_id}": {"GET"},
            "/api/cases/{case_id}/evidence": {"POST"},
            "/api/cases/{case_id}/manifest": {"GET"},
            "/api/cases/{case_id}/files": {"GET"},
            "/api/cases/{case_id}/ask": {"POST"},
            "/api/cases/{case_id}/report": {"POST"},
            "/api/cases/{case_id}/exports/files": {"POST"},
        }
        routes = {
            path: {
                "ok": expected.issubset(set(methods := _route_methods(path))),
                "expected_methods": sorted(expected),
                "methods": methods,
            }
            for path, expected in required_routes.items()
        }
        routes_ok = all(route["ok"] for route in routes.values())

        payment_required = _export_payment_required()
        payment_url = _export_payment_url()
        export_ok = (not payment_required) or bool(payment_url)
        gemini_configured = gemini_available()
        gemini_model = get_gemini_model()
        checks = {
            "erie_bound": {"ok": bound},
            "case_store": {
                "ok": store_ok,
                "root": str(store_root),
                "cases_dir": str(library.cases_dir),
                "dockets_dir": str(library.dockets_dir),
                "evidence_store": store_path,
                "detail": store_detail,
            },
            "export_config": {
                "ok": export_ok,
                "payment_required": payment_required,
                "payment_configured": bool(payment_url),
                "mode": "stripe" if payment_required else "judging_demo_free_export",
            },
            "routes": {"ok": routes_ok, "required": routes},
            "gemini": {
                "configured": gemini_configured,
                "model": gemini_model,
                "mode": "vertex_ai_adc",
            },
        }
        gate_checks: dict[str, Any] = {k: v for k, v in checks.items() if k != "gemini"}
        ready = all(check["ok"] for check in gate_checks.values())
        return JSONResponse(
            status_code=200 if ready else 503,
            content={
                "ok": ready,
                "service": "sherlock",
                "readiness": "ready" if ready else "degraded",
                "checks": checks,
            },
        )

    @app.exception_handler(ReasoningUnavailableError)
    async def _reasoning_unavailable(
        _request: Any, exc: ReasoningUnavailableError
    ) -> JSONResponse:
        # Service-state failure: the reasoning service could not complete.
        # Distinct from any epistemic answer state; never NO_SUPPORT.
        return JSONResponse(
            status_code=503,
            content={
                "ok": False,
                "service_state": "unavailable",
                "error": str(exc),
            },
        )

    @app.exception_handler(SherlockValidationError)
    async def _validation_error(
        _request: Any, exc: SherlockValidationError
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})

    @app.exception_handler(DuplicateEvidenceError)
    async def _duplicate_error(
        _request: Any, exc: DuplicateEvidenceError
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"ok": False, "error": str(exc)})

    @app.exception_handler(SherlockRepositoryError)
    async def _repository_error(
        _request: Any, exc: SherlockRepositoryError
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})

    @app.exception_handler(SherlockError)
    async def _sherlock_error(_request: Any, exc: SherlockError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})

    resolved_static = (
        _default_static_dir() if static_dir is _default_static_dir else static_dir
    )
    if isinstance(resolved_static, str):
        app.mount("/", StaticFiles(directory=resolved_static, html=True), name="static")

    return app


# Serve self-hosted woff2 fonts with the correct type (slim images otherwise
# mark them application/octet-stream and browsers refuse to decode them).
mimetypes.add_type("font/woff2", ".woff2")