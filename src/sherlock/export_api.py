"""SHERLOCK case file explorer and export endpoints.

The Explorer surface needs selectable case files, and Exports must deliver the
actual selected evidence payloads rather than a JSON list of IDs. This module
keeps that transport/export work out of the reasoning path.
"""

from __future__ import annotations

import base64
import io
import mimetypes
import os
import re
import zipfile
from collections.abc import Callable
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from sherlock.auth import get_current_user
from sherlock.investigation import InvestigationContext, find_evidence_in_store
from sherlock.manifest import build_manifest, validate_manifest

if TYPE_CHECKING:
    from fastapi import FastAPI


class FileExportBody(BaseModel):
    selected_evidence_ids: list[str]


_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
_REPORT_PAYMENT_URL = (
    os.environ.get("STRIPE_EXPORT_CHECKOUT_URL")
    or os.environ.get("SHERLOCK_STRIPE_EXPORT_URL")
    or os.environ.get("REPORT_PAYMENT_URL")
    or os.environ.get("SHERLOCK_REPORT_PAYMENT_URL")
    or ""
)
_EXPORT_PAYMENT_REQUIRED = str(
    os.environ.get("SHERLOCK_EXPORT_PAYMENT_REQUIRED")
    or os.environ.get("REQUIRE_EXPORT_PAYMENT")
    or ""
).strip().lower() in {"1", "true", "yes", "on", "required"}
_ARCHIVE_EVIDENCE_HEADER = "SHERLOCK extracted archive evidence"
_CONVERSATION_CONTAINER_NAMES = {
    "conversation.json",
    "conversations.json",
    "chat.json",
    "chats.json",
    "messages.json",
    "transcript.json",
    "transcripts.json",
}


def _metadata(evidence: Any) -> dict[str, Any]:
    value = getattr(evidence, "metadata", None)
    return value if isinstance(value, dict) else {}


def _is_archive_entry(metadata: dict[str, Any]) -> bool:
    return (
        str(metadata.get("source_type") or "").lower() == "archive_entry"
        or metadata.get("extracted_from_archive") is True
        or bool(metadata.get("archive_entry"))
    )


def _display_name(evidence_id: str, metadata: dict[str, Any]) -> str:
    archive_entry = str(metadata.get("archive_entry") or "").strip()
    location = str(metadata.get("location") or "").strip()
    original = str(metadata.get("original_filename") or "").strip()

    # For extracted files, the archive member path is the real filename.
    # For the original uploaded file, ``location`` preserves the browser upload
    # name while ``original_filename`` may be a temporary server filename.
    candidate = archive_entry or location or original or evidence_id
    if "::" in candidate:
        candidate = candidate.split("::", 1)[1]
    candidate = candidate.replace("\\", "/").strip("/")
    name = PurePosixPath(candidate).name or evidence_id
    name = _SAFE_NAME_RE.sub("_", name).strip(" ._") or evidence_id
    if "." not in name:
        media_type = str(metadata.get("media_type") or "").strip()
        suffix = mimetypes.guess_extension(media_type) if media_type else None
        name = f"{name}{suffix or '.txt'}"
    return name


def _file_type(name: str, metadata: dict[str, Any]) -> str:
    media_type = str(metadata.get("media_type") or "").lower()
    suffix = PurePosixPath(name).suffix.lower().lstrip(".")
    if suffix:
        return suffix
    if media_type:
        return media_type.split("/", 1)[-1]
    return "file"


def _strip_archive_header(content: str, metadata: dict[str, Any]) -> str:
    """Return the actual archived file content for extracted archive entries."""
    if not _is_archive_entry(metadata):
        return content
    if content.startswith(_ARCHIVE_EVIDENCE_HEADER) and "\n\n" in content:
        return content.split("\n\n", 1)[1]
    return content


def _payload_bytes(evidence: Any, metadata: dict[str, Any]) -> bytes:
    content = getattr(evidence, "content", "")
    if not isinstance(content, str):
        content = str(content or "")
    if metadata.get("content_encoding") == "base64":
        try:
            return base64.b64decode(content.encode("ascii"), validate=True)
        except Exception as exc:  # noqa: BLE001 - surfaced as invalid evidence payload.
            raise HTTPException(status_code=400, detail=f"cannot decode evidence payload: {exc}") from None
    return _strip_archive_header(content, metadata).encode("utf-8")


def _file_record(context: InvestigationContext, evidence_id: str, source_ids: list[str]) -> dict[str, Any] | None:
    evidence = find_evidence_in_store(context.evidence_store, evidence_id)
    if evidence is None:
        return None
    metadata = _metadata(evidence)
    name = _display_name(evidence_id, metadata)
    size = len(_payload_bytes(evidence, metadata))
    source_type = str(metadata.get("source_type") or "file")
    return {
        "evidence_id": evidence_id,
        "name": name,
        "file_type": _file_type(name, metadata),
        "media_type": metadata.get("media_type") or "application/octet-stream",
        "size_bytes": size,
        "source_type": source_type,
        "source_ids": source_ids,
        "archive": metadata.get("archive_filename") or "",
        "archive_entry": metadata.get("archive_entry") or "",
        "archive_source_entry": metadata.get("archive_source_entry") or "",
        "exportable": True,
    }


def _zip_name(name: str, used: set[str]) -> str:
    base = _SAFE_NAME_RE.sub("_", PurePosixPath(name.replace("\\", "/")).name or "evidence.txt").strip(" ._") or "evidence.txt"
    if base not in used:
        used.add(base)
        return base
    stem = PurePosixPath(base).stem or "evidence"
    suffix = PurePosixPath(base).suffix
    index = 2
    while True:
        candidate = f"{stem}-{index}{suffix}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        index += 1


def _is_container_record(row: dict[str, Any], *, has_transcripts: bool) -> bool:
    if not has_transcripts:
        return False
    source_type = str(row.get("source_type") or "").lower()
    name = str(row.get("name") or "").lower()
    file_type = str(row.get("file_type") or "").lower()
    if source_type == "file" and file_type == "zip":
        return True
    if source_type == "archive_entry" and name in _CONVERSATION_CONTAINER_NAMES:
        return True
    return False


def _case_files(context: InvestigationContext) -> list[dict[str, Any]]:
    manifest = build_manifest(context)
    rows: list[dict[str, Any]] = []
    for entry in manifest.entries:
        record = _file_record(context, entry.evidence_id, list(entry.source_ids))
        if record is not None:
            record["available"] = entry.available
            record["registered"] = entry.registered
            rows.append(record)
    has_transcripts = any(
        str(row.get("source_type") or "").lower() == "archive_transcript"
        for row in rows
    )
    if has_transcripts:
        rows = [row for row in rows if not _is_container_record(row, has_transcripts=True)]
    return rows


def _require_paid_export() -> None:
    """Gate folder export only when production payment enforcement is enabled.

    Hackathon/judging mode must be free and directly testable. When payment
    enforcement is enabled, this fails closed: there is no client-supplied
    header that can unlock a download (the previous ``"paid"`` header check
    was trivially bypassable by anyone who can set a header). Real
    enforcement requires server-side Stripe entitlement verification, which
    is not wired yet — so enabling the flag denies exports with 402 until
    that verification exists, rather than pretending a header is payment.
    """
    if not _EXPORT_PAYMENT_REQUIRED:
        return
    raise HTTPException(
        status_code=402,
        detail="File export requires payment verification, which is not configured.",
    )


def _config_payload() -> dict[str, Any]:
    configured = bool(_REPORT_PAYMENT_URL)
    return {
        "payment_provider": "stripe" if _EXPORT_PAYMENT_REQUIRED else "",
        "export_payment_required": _EXPORT_PAYMENT_REQUIRED,
        "export_payment_configured": configured,
        "payment_mode": "stripe" if _EXPORT_PAYMENT_REQUIRED else "judging_demo_free_export",
        "stripe_export_checkout_url": _REPORT_PAYMENT_URL if _EXPORT_PAYMENT_REQUIRED else "",
        "report_payment_url": _REPORT_PAYMENT_URL if _EXPORT_PAYMENT_REQUIRED else "",
    }


def add_export_routes(
    app: "FastAPI",
    require_owned_case: Callable[[str, dict[str, Any]], InvestigationContext],
) -> None:
    """Register file explorer/export routes on the SHERLOCK API app.

    ``require_owned_case`` is the API's centralized ownership gate: it takes a
    case id and the verified authenticated user, and resolves the case context
    only when that user owns the case.
    """

    @app.get("/api/config")
    def config() -> dict[str, Any]:
        return _config_payload()

    @app.get("/api/cases/{case_id}/files")
    def list_case_files(
        case_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        context = require_owned_case(case_id, user)
        validation = validate_manifest(context)
        files = _case_files(context)
        types = sorted({row["file_type"] for row in files if row.get("file_type")})
        return {
            "case_id": case_id,
            "count": len(files),
            "types": types,
            "issues": [issue.message for issue in validation.issues],
            "files": files,
        }

    @app.post("/api/cases/{case_id}/exports/files")
    def export_case_files(
        case_id: str,
        body: FileExportBody,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> Response:
        _require_paid_export()
        context = require_owned_case(case_id, user)
        selected = tuple(dict.fromkeys(body.selected_evidence_ids or ()))
        if not selected:
            raise HTTPException(status_code=400, detail="No files selected for export.")
        files_by_id = {row["evidence_id"]: row for row in _case_files(context)}
        unknown = [evidence_id for evidence_id in selected if evidence_id not in files_by_id]
        if unknown:
            raise HTTPException(status_code=400, detail=f"Unknown or non-exportable evidence id(s): {', '.join(unknown[:5])}")

        buffer = io.BytesIO()
        used_names: set[str] = set()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for evidence_id in selected:
                evidence = find_evidence_in_store(context.evidence_store, evidence_id)
                if evidence is None:
                    continue
                metadata = _metadata(evidence)
                record = files_by_id.get(evidence_id) or {}
                name = _zip_name(str(record.get("name") or _display_name(evidence_id, metadata)), used_names)
                zf.writestr(name, _payload_bytes(evidence, metadata))
        archive = buffer.getvalue()
        filename = f"{case_id}-export-folder.zip"
        headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
        return Response(content=archive, media_type="application/zip", headers=headers)
