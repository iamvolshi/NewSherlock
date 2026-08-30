"""Sherlock file evidence intake service.

Accepts an investigator-supplied file and preserves it as canonical ERIE
evidence. Archive uploads are still preserved as original evidence, and safe
text-like entries inside ZIP archives are additionally registered as extracted
case evidence so retrieval can answer from uploaded exports.

File-system access lives in this application/infrastructure boundary — it never
appears in Sherlock semantic models. ERIE owns evidence identity and evidence
semantics; Sherlock only coordinates intake, workspace, and source organization.
"""

from __future__ import annotations

import base64
import mimetypes
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from erie.api.evidence import Evidence, EvidenceReference
from erie.evidence import (
    canonicalize as _canonicalize,
)
from erie.evidence import (
    create_artifact as _create_artifact,
)
from erie.evidence import (
    create_source as _create_source,
)
from erie.evidence.exceptions import EvidenceError

from sherlock.exceptions import (
    DuplicateEvidenceError,
    SherlockValidationError,
)
from sherlock.investigation import (
    InvestigationContext,
    _workspace_by_id,
)
from sherlock.lifecycle import (
    add_evidence_reference as _add_evidence_reference,
)
from sherlock.lifecycle import (
    append_timeline_event as _append_timeline_event,
)
from sherlock.lifecycle import (
    attach_source_evidence as _attach_source_evidence,
)
from sherlock.models import SherlockApplication, TimelineEventType

__all__ = ["register_file"]

_EPOCH = datetime(1970, 1, 1)

# The legacy SHERLOCK path externalized large recovered text instead of
# discarding it. Current SHERLOCK has no Firebase Storage payload sidecar, so
# the upload boundary must keep large text exports inside ERIE evidence rather
# than skipping them. These limits remain below the API upload ceiling while
# allowing real chat/export JSON files to become queryable.
_MAX_ARCHIVE_TEXT_ENTRIES = 2000
_MAX_ARCHIVE_ENTRY_BYTES = 24 * 1024 * 1024
_MAX_ARCHIVE_TOTAL_TEXT_BYTES = 24 * 1024 * 1024
_TEXT_ARCHIVE_SUFFIXES = {
    ".txt",
    ".text",
    ".md",
    ".markdown",
    ".json",
    ".jsonl",
    ".csv",
    ".tsv",
    ".log",
    ".eml",
    ".mbox",
    ".html",
    ".htm",
    ".xml",
    ".yaml",
    ".yml",
    ".ini",
    ".cfg",
    ".conf",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".css",
    ".sql",
    ".rst",
}


def _rebuilt_context(
    context: InvestigationContext, application: SherlockApplication
) -> InvestigationContext:
    workspace = _workspace_by_id(application, context.workspace.workspace_id)
    return InvestigationContext(
        application=application,
        workspace=workspace,
        investigation=context.investigation,
        session=context.session,
        evidence_store=context.evidence_store,
        retriever=context.retriever,
        reasoning_engine=context.reasoning_engine,
    )


def _encode_content(raw: bytes) -> tuple[str, str]:
    """Return ``(content, content_encoding)`` preserving the raw bytes losslessly.

    Valid UTF-8 text is preserved as text. Arbitrary binary is encoded as
    base64 so that ERIE's str-based ``Evidence`` content remains lossless and
    deterministic (the original bytes are recoverable by decoding).
    """
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return base64.b64encode(raw).decode("ascii"), "base64"


def _looks_like_zip(file_path: Path, raw: bytes) -> bool:
    return file_path.suffix.lower() == ".zip" or raw.startswith(b"PK\x03\x04")


def _safe_archive_member(name: str) -> bool:
    if not name or len(name) > 512:
        return False
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        return False
    return True


def _is_text_archive_member(name: str) -> bool:
    return PurePosixPath(name.replace("\\", "/")).suffix.lower() in _TEXT_ARCHIVE_SUFFIXES


def _decode_archive_text(raw: bytes) -> str | None:
    if not raw or b"\x00" in raw[:4096]:
        return None
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            text = ""
    if not text.strip():
        return None
    return text


def _register_zip_text_entries(
    context: InvestigationContext,
    raw: bytes,
    *,
    archive_name: str,
    archive_location: str,
) -> InvestigationContext:
    """Register safe text-like ZIP members as case evidence.

    The ZIP itself remains the original evidence. Extracted entries get explicit
    metadata tying them back to the archive and member path. Binary files,
    directories, unsafe paths, oversized entries, and invalid archives are
    ignored rather than guessed.
    """
    if not zipfile.is_zipfile(Path(archive_location)):
        # ``zipfile.is_zipfile`` accepts file paths, not raw bytes. Fall back to
        # opening bytes below; this branch intentionally does nothing when the
        # archive location is not a real local file.
        pass
    try:
        with zipfile.ZipFile(Path(archive_location)) as zf:
            members = zf.infolist()
            registered_count = 0
            total_text_bytes = 0
            for info in members:
                if registered_count >= _MAX_ARCHIVE_TEXT_ENTRIES:
                    break
                member_name = info.filename.replace("\\", "/")
                if info.is_dir() or not _safe_archive_member(member_name):
                    continue
                if not _is_text_archive_member(member_name):
                    continue
                if info.file_size <= 0 or info.file_size > _MAX_ARCHIVE_ENTRY_BYTES:
                    continue
                if total_text_bytes + info.file_size > _MAX_ARCHIVE_TOTAL_TEXT_BYTES:
                    break
                try:
                    member_raw = zf.read(info)
                except (OSError, RuntimeError, zipfile.BadZipFile):
                    continue
                text = _decode_archive_text(member_raw)
                if text is None:
                    continue
                total_text_bytes += len(member_raw)
                text = (
                    "SHERLOCK extracted archive evidence\n"
                    "Evidence type: conversation export / uploaded archive text\n"
                    f"Archive: {archive_name}\n"
                    f"Archive entry: {member_name}\n\n"
                    f"{text}"
                )
                suffix = PurePosixPath(member_name).suffix or ".txt"
                temp = tempfile.NamedTemporaryFile(
                    delete=False, suffix=suffix, prefix="sherlock_zip_entry_"
                )
                try:
                    temp.write(text.encode("utf-8"))
                    temp.close()
                    media_type, _ = mimetypes.guess_type(member_name)
                    context = register_file(
                        context,
                        temp.name,
                        source_location=f"{archive_name}::{member_name}",
                        metadata={
                            "source_type": "archive_entry",
                            "original_filename": f"{archive_name}::{member_name}",
                            "location": f"{archive_name}::{member_name}",
                            "archive_filename": archive_name,
                            "archive_entry": member_name,
                            "extracted_from_archive": True,
                            "content_encoding": "utf-8",
                            **({"media_type": media_type} if media_type else {}),
                        },
                    )
                    registered_count += 1
                except (DuplicateEvidenceError, SherlockValidationError):
                    continue
                finally:
                    Path(temp.name).unlink(missing_ok=True)
    except (OSError, RuntimeError, zipfile.BadZipFile):
        return context
    return context


def register_file(
    context: InvestigationContext | None,
    path: str,
    *,
    source_id: str | None = None,
    source_location: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> InvestigationContext:
    """Register an investigator-supplied file as canonical ERIE evidence.

    Validates the file can be acquired, reads it deterministically, constructs
    canonical ERIE evidence through ERIE's lifecycle, stores it in the ERIE
    ``EvidenceStore``, references it from the workspace, and optionally attaches
    it to an existing Sherlock Evidence Source.

    The canonical identity is produced by ERIE; Sherlock never creates its own
    file evidence identity scheme.

    Raises :class:`SherlockValidationError` for acquisition, construction, or
    unknown-source failures, and :class:`DuplicateEvidenceError` for a file
    already registered in the workspace.
    """
    if context is None:
        raise SherlockValidationError("Cannot register a file on a None context.")
    if not path or not str(path).strip():
        raise SherlockValidationError("A file path is required.")

    file_path = Path(path)
    if not file_path.exists():
        raise SherlockValidationError(f"path {path!r} does not exist.")
    if not file_path.is_file():
        raise SherlockValidationError(f"path {path!r} is not a file.")
    try:
        raw = file_path.read_bytes()
    except OSError as exc:
        raise SherlockValidationError(f"cannot read file {path!r}: {exc}") from None
    if not raw:
        raise SherlockValidationError(f"file {path!r} is empty.")

    content, content_encoding = _encode_content(raw)
    media_type, _ = mimetypes.guess_type(str(file_path))
    file_metadata: dict[str, Any] = {
        "original_filename": file_path.name,
        "location": source_location or str(file_path),
        "source_type": "file",
        "content_encoding": content_encoding,
    }
    if media_type:
        file_metadata["media_type"] = media_type
    file_metadata.update(dict(metadata or {}))

    try:
        source = _create_source("file", source_location or str(file_path))
        artifact = _create_artifact(source, content)
        canonical = _canonicalize(artifact)
    except EvidenceError as exc:
        raise SherlockValidationError(
            f"could not construct evidence: {exc}"
        ) from None

    evidence_id = canonical.canonical_id
    if evidence_id in context.workspace.evidence_ids:
        raise DuplicateEvidenceError(
            f"File evidence {evidence_id!r} is already registered in this "
            "workspace."
        )

    if source_id and not any(
        candidate.source_id == source_id
        for candidate in context.workspace.sources
    ):
        raise SherlockValidationError(
            f"source {source_id!r} is not in the workspace."
        )

    evidence = Evidence(
        content=content,
        reference=EvidenceReference(
            source_id=source.source_id,
            location=str(file_path),
            acquired_at=_EPOCH,
        ),
        metadata=file_metadata,
    )
    context.evidence_store.put(evidence)

    application = _add_evidence_reference(
        context.application,
        workspace_id=context.workspace.workspace_id,
        evidence_id=evidence_id,
    )
    if source_id:
        application = _attach_source_evidence(
            application,
            workspace_id=context.workspace.workspace_id,
            source_id=source_id,
            evidence_id=evidence_id,
        )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.FILE_REGISTERED,
        investigation_id=context.investigation.canonical_id,
        source_id=source_id or "",
        evidence_id=evidence_id,
    )
    rebuilt = _rebuilt_context(context, application)

    archive_metadata = metadata or {}
    if (
        source_id is None
        and not archive_metadata.get("archive_entry")
        and _looks_like_zip(file_path, raw)
    ):
        rebuilt = _register_zip_text_entries(
            rebuilt,
            raw,
            archive_name=source_location or file_path.name,
            archive_location=str(file_path),
        )
    return rebuilt