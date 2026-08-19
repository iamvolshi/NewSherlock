"""Sherlock application API boundary.

This module is a thin adapter over the existing Sherlock services. It exposes a
minimal HTTP surface that the NewSherlock frontend consumes. It creates no
Sherlock semantics, duplicates no ERIE Evidence, and manufactures no reasoning,
confidence, citations, ranking, or summaries. It returns explicit failures
rather than silently repairing state.

Sherlock remains authoritative: the API holds an in-process registry of open
investigation contexts and forwards commands to the existing application
services. Nothing investigative is owned by the transport layer.
"""

from __future__ import annotations

import tempfile
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from erie.session.models import SessionState
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from sherlock.binding import SherlockBinding, is_running, shutdown, start
from sherlock.exceptions import (
    DuplicateEvidenceError,
    SherlockError,
    SherlockValidationError,
)
from sherlock.intake import register_file
from sherlock.investigation import InvestigationContext, open_investigation
from sherlock.manifest import build_manifest, validate_manifest
from sherlock.reasoning import reason
from sherlock.report import build_report, render_report
from sherlock.retrieval import retrieve


class CreateCaseBody(BaseModel):
    """Request body for opening a new case."""

    name: str = "Untitled Case"


class RetrieveBody(BaseModel):
    """Request body for investigation-scoped retrieval."""

    query: str
    limit: int = 10


class AskBody(BaseModel):
    """Request body for evidence-grounded reasoning."""

    question: str


@dataclass
class ServerState:
    """In-process API state: one Sherlock binding and the open case registry.

    The registry maps a case id (the ERIE investigation canonical id) to its
    live :class:`InvestigationContext`. Each mutation returns a new context, so
    the registry always holds the latest one. This is transport-only state; all
    investigative truth stays in Sherlock and ERIE.
    """

    binding: SherlockBinding | None = None
    cases: dict[str, InvestigationContext] = field(default_factory=dict)


def _default_static_dir() -> str | None:
    """Return the repository root that holds the frontend, if present."""
    root = Path(__file__).resolve().parents[2]
    return str(root) if (root / "index.html").exists() else None


def create_app(
    *,
    evidence_store_path: str | None = None,
    static_dir: str | None = None,
) -> FastAPI:
    """Build the Sherlock HTTP application.

    Starts a single Sherlock binding for the process lifetime (shared ERIE
    Evidence Store, Retriever, and ReasoningEngine). When ``static_dir`` is not
    ``None`` the frontend is served from that directory at the root.
    """
    state = ServerState()

    @asynccontextmanager
    async def _lifespan(_app: FastAPI) -> Any:
        state.binding = start("Sherlock", evidence_store_path=evidence_store_path)
        try:
            yield
        finally:
            if state.binding is not None:
                binding = state.binding
                state.binding = None
                shutdown(binding)

    app = FastAPI(title="Sherlock API", version="0.1.0", lifespan=_lifespan)

    def _require_case(case_id: str) -> InvestigationContext:
        context = state.cases.get(case_id)
        if context is None:
            raise HTTPException(status_code=404, detail=f"case {case_id!r} not found")
        return context

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        bound = state.binding is not None and is_running(state.binding)
        return {"ok": True, "service": "sherlock", "erie_bound": bound}

    @app.post("/api/cases")
    def create_case(body: CreateCaseBody) -> dict[str, Any]:
        if state.binding is None:
            raise SherlockValidationError("Sherlock is not running.")
        name = (body.name or "").strip() or "Untitled Case"
        context = open_investigation(state.binding, name, name)
        state.cases[context.investigation.canonical_id] = context
        return {
            "case_id": context.investigation.canonical_id,
            "workspace_id": context.workspace.workspace_id,
            "name": name,
            "status": "open",
        }

    @app.get("/api/cases/{case_id}")
    def get_case(case_id: str) -> dict[str, Any]:
        context = _require_case(case_id)
        workspace = context.workspace
        status = "open" if context.session.state == SessionState.ACTIVE else "closed"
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

    @app.post("/api/cases/{case_id}/evidence")
    async def upload_evidence(
        case_id: str, files: list[UploadFile] = File(...)
    ) -> dict[str, Any]:
        context = _require_case(case_id)
        registered: list[dict[str, Any]] = []
        for upload in files:
            contents = await upload.read()
            suffix = Path(upload.filename or "file").suffix or ".bin"
            temp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
            try:
                temp.write(contents)
                temp.close()
                before = set(context.workspace.evidence_ids)
                context = register_file(context, temp.name)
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
        state.cases[case_id] = context
        manifest = build_manifest(context)
        return {
            "registered": registered,
            "manifest": {"evidence_count": manifest.evidence_count},
        }

    @app.get("/api/cases/{case_id}/manifest")
    def get_manifest(case_id: str) -> dict[str, Any]:
        context = _require_case(case_id)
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
    def retrieve_case(case_id: str, body: RetrieveBody) -> dict[str, Any]:
        context = _require_case(case_id)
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
    def ask_case(case_id: str, body: AskBody) -> dict[str, Any]:
        context = _require_case(case_id)
        view = reason(context, body.question, limit=10)
        status = "SUPPORTED" if view.status.value == "success" else "NO_SUPPORT"
        return {
            "question": view.question,
            "status": status,
            "answer": view.output,
            "supporting_refs": list(view.evidence_ids),
            "claims": list(view.claims),
        }

    @app.post("/api/cases/{case_id}/report")
    def report_case(case_id: str) -> dict[str, Any]:
        context = _require_case(case_id)
        report = build_report(context)
        return {
            "case_id": case_id,
            "format": "markdown",
            "content": render_report(report),
        }

    @app.exception_handler(SherlockValidationError)
    async def _validation_error(_request: Any, exc: SherlockValidationError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})

    @app.exception_handler(DuplicateEvidenceError)
    async def _duplicate_error(_request: Any, exc: DuplicateEvidenceError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"ok": False, "error": str(exc)})

    @app.exception_handler(SherlockError)
    async def _sherlock_error(_request: Any, exc: SherlockError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})

    resolved_static = static_dir if static_dir is not None else _default_static_dir()
    if isinstance(resolved_static, str):
        app.mount("/", StaticFiles(directory=resolved_static, html=True), name="static")

    return app
