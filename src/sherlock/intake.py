"""Sherlock file evidence intake service.

Accepts an investigator-supplied file and preserves it as canonical ERIE
evidence without parsing, extracting, OCR, indexing, or otherwise interpreting
the file. The original file is evidence; interpretation comes later.

File-system access lives in this application/infrastructure boundary — it never
appears in Sherlock semantic models. ERIE owns evidence identity and evidence
semantics; Sherlock only coordinates intake, workspace, and source organization.
"""

from __future__ import annotations

import base64
import mimetypes
from datetime import datetime
from pathlib import Path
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
    return _rebuilt_context(context, application)
