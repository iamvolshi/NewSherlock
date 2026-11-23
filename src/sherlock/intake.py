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
import json
import mimetypes
import re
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
    rebuild_context,
    require_context,
)
from sherlock.katie_writer import write_intake_record
from sherlock.lifecycle import (
    add_evidence_reference as _add_evidence_reference,
)
from sherlock.lifecycle import (
    append_timeline_event as _append_timeline_event,
)
from sherlock.lifecycle import (
    attach_source_evidence as _attach_source_evidence,
)
from sherlock.models import TimelineEventType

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
_MAX_ARCHIVE_TRANSCRIPTS = 1000
_MAX_ARCHIVE_TRANSCRIPT_CHARS = 512 * 1024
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
_CONVERSATION_EXPORT_HINTS = (
    "conversation",
    "conversations",
    "chat",
    "chats",
    "transcript",
    "transcripts",
    "messages",
)
_CONVERSATION_LIST_KEYS = (
    "conversations",
    "chats",
    "threads",
    "items",
    "data",
    "records",
    "results",
)
_MESSAGE_LIST_KEYS = (
    "messages",
    "chat_messages",
    "conversation",
    "turns",
    "history",
    "entries",
)
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")

# Candidate bound and transcript size guard: _MAX_TRANSCRIPT_CHARS is the
# effective truncation limit (sitecustomize previously tightened it to 256KB,
# and export_api's archive-header stripping assumes the same contract).
_MAX_CANDIDATES = min(_MAX_ARCHIVE_TRANSCRIPTS, 240)
_MAX_ROWS_PER_TRANSCRIPT = 500
_MAX_TRANSCRIPT_CHARS = min(256 * 1024, _MAX_ARCHIVE_TRANSCRIPT_CHARS)
_CONTENT_KEYS = (
    "text",
    "content",
    "message",
    "body",
    "value",
    "prompt",
    "response",
    "answer",
    "output",
    "markdown",
)
_FRAGMENT_KEYS = ("fragments", "fragment", "parts", "segments")
_CONTAINER_KEYS = (
    "mapping",
    "messages",
    "chat_messages",
    "conversation",
    "turns",
    "history",
    "entries",
    "children",
    "items",
    "data",
    "records",
    "results",
)
_METADATA_KEYS = {
    "id",
    "conversation_id",
    "uuid",
    "thread_id",
    "title",
    "conversation_title",
    "name",
    "subject",
    "summary",
    "role",
    "sender",
    "from",
    "speaker",
    "author",
    "type",
    "model",
    "system",
    "parent",
    "children",
    "inserted_at",
    "created_at",
    "updated_at",
    "create_time",
    "timestamp",
}
_MESSAGE_HINT_KEYS = {
    "role",
    "sender",
    "from",
    "speaker",
    "author",
    "type",
    "model",
    "text",
    "content",
    "message",
    "body",
    "value",
    "fragments",
    "fragment",
    "parts",
    "segments",
    "inserted_at",
    "created_at",
    "create_time",
    "timestamp",
}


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


def _load_json_payload(text: str) -> Any | None:
    stripped = str(text or "").strip()
    if not stripped:
        return None
    try:
        return json.loads(stripped)
    except (TypeError, ValueError):
        pass

    # Some exports are JSONL rather than a single JSON array/object.
    rows: list[Any] = []
    for line in stripped.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except (TypeError, ValueError):
            return None
    return rows or None


def _looks_like_conversation_export(member_name: str, parsed: Any) -> bool:
    name = PurePosixPath(member_name.replace("\\", "/")).name.lower()
    if any(hint in name for hint in _CONVERSATION_EXPORT_HINTS):
        return True
    if isinstance(parsed, dict):
        lowered_keys = {str(key).lower() for key in parsed.keys()}
        if lowered_keys.intersection(_CONVERSATION_LIST_KEYS):
            return True
        if lowered_keys.intersection(_MESSAGE_LIST_KEYS):
            return True
    return False


def _as_text(value: Any, depth: int = 0) -> str:
    if depth > 12 or value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, list):
        list_parts = [_as_text(item, depth + 1) for item in value[:2000]]
        return "\n".join(part for part in list_parts if part)
    if isinstance(value, dict):
        for key in _CONTENT_KEYS:
            if key in value:
                text = _as_text(value.get(key), depth + 1)
                if text:
                    return text
        for key in _FRAGMENT_KEYS:
            if key in value:
                text = _as_text(value.get(key), depth + 1)
                if text:
                    return text
        parts: list[str] = []
        for key, child in value.items():
            if str(key).lower() in _METADATA_KEYS:
                continue
            text = _as_text(child, depth + 1)
            if text:
                parts.append(text)
        return "\n".join(parts)
    return str(value).strip()


def _normalize_role(raw: Any) -> str:
    value = str(raw or "").strip().lower()
    if value in {"model", "assistant", "bot", "ai"}:
        return "assistant"
    if value in {"human", "user", "me"}:
        return "user"
    if value in {"system"}:
        return "system"
    return str(raw or "message").strip() or "message"


def _message_role(value: Any) -> str:
    if not isinstance(value, dict):
        return "message"
    author = value.get("author")
    if isinstance(author, dict):
        for key in ("role", "name", "type"):
            role = author.get(key)
            if isinstance(role, str) and role.strip():
                return _normalize_role(role)
    for key in ("role", "sender", "from", "speaker", "author", "type", "model"):
        role = value.get(key)
        if isinstance(role, str) and role.strip():
            return _normalize_role(role)
    return "message"


def _message_content(value: Any) -> str:
    if not isinstance(value, dict):
        return _as_text(value)
    nested = value.get("message")
    if isinstance(nested, dict):
        text = _message_content(nested)
        if text:
            return text
    for key in _CONTENT_KEYS:
        if key in value:
            text = _as_text(value.get(key))
            if text:
                return text
    for key in _FRAGMENT_KEYS:
        if key in value:
            text = _as_text(value.get(key))
            if text:
                return text
    return ""


def _sort_key(value: dict[str, Any], fallback: int) -> tuple[int, str]:
    for key in ("inserted_at", "created_at", "create_time", "timestamp", "updated_at"):
        raw = value.get(key)
        if raw is not None and str(raw).strip():
            return (0, str(raw))
    return (1, f"{fallback:08d}")


def _looks_like_message(value: dict[str, Any]) -> bool:
    keys = {str(key).lower() for key in value.keys()}
    if not keys.intersection(_MESSAGE_HINT_KEYS):
        return False
    return bool(_message_content(value))


def _conversation_title(value: Any, fallback: str) -> str:
    if isinstance(value, dict):
        for key in ("title", "conversation_title", "name", "subject", "summary"):
            title = value.get(key)
            if isinstance(title, str) and title.strip():
                return title.strip()[:160]
        ident = value.get("id") or value.get("conversation_id") or value.get("uuid") or value.get("thread_id")
        if isinstance(ident, str) and ident.strip():
            return ident.strip()[:160]
    return fallback


def _conversation_id(value: Any) -> str:
    if isinstance(value, dict):
        for key in ("id", "conversation_id", "uuid", "thread_id"):
            ident = value.get(key)
            if isinstance(ident, str) and ident.strip():
                return ident.strip()[:160]
    return ""


def _messages_from_mapping(mapping: dict[str, Any]) -> list[tuple[str, str]]:
    """Flatten a ChatGPT-style ``mapping`` tree of message nodes."""
    rows: list[tuple[float, str, str]] = []
    for index, node in enumerate(mapping.values()):
        if not isinstance(node, dict):
            continue
        message = node.get("message") if isinstance(node.get("message"), dict) else node
        if not isinstance(message, dict):
            continue
        content = _message_content(message)
        if not content:
            continue
        created = message.get("create_time") or node.get("create_time") or index
        try:
            sort_key = float(created)
        except (TypeError, ValueError):
            sort_key = float(index)
        rows.append((sort_key, _message_role(message), content))
    rows.sort(key=lambda row: row[0])
    return [(role, content) for _sort, role, content in rows]


def _collect_rows(
    node: Any,
    rows: list[tuple[tuple[int, str], str, str]],
    counter: list[int],
    depth: int = 0,
) -> None:
    """Depth-first collection of message-shaped nodes with bounded work."""
    if depth > 14 or len(rows) >= _MAX_ROWS_PER_TRANSCRIPT:
        return
    if isinstance(node, list):
        for item in node:
            _collect_rows(item, rows, counter, depth + 1)
            if len(rows) >= _MAX_ROWS_PER_TRANSCRIPT:
                return
        return
    if not isinstance(node, dict):
        return

    if _looks_like_message(node):
        rows.append((_sort_key(node, counter[0]), _message_role(node), _message_content(node)))
        counter[0] += 1
        if len(rows) >= _MAX_ROWS_PER_TRANSCRIPT:
            return

    mapping = node.get("mapping")
    if isinstance(mapping, dict):
        for child in mapping.values():
            _collect_rows(child, rows, counter, depth + 1)
            if len(rows) >= _MAX_ROWS_PER_TRANSCRIPT:
                return

    for key in _CONTAINER_KEYS:
        if key == "mapping":
            continue
        child = node.get(key)
        if isinstance(child, (dict, list)):
            _collect_rows(child, rows, counter, depth + 1)
            if len(rows) >= _MAX_ROWS_PER_TRANSCRIPT:
                return


def _dedupe_rows(rows: list[tuple[tuple[int, str], str, str]]) -> list[tuple[str, str]]:
    rows.sort(key=lambda row: row[0])
    seen: set[tuple[str, str]] = set()
    output: list[tuple[str, str]] = []
    for _key, role, content in rows:
        clean = str(content or "").strip()
        if not clean:
            continue
        fingerprint = (str(role or "message").lower(), clean[:1000])
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        output.append((_normalize_role(role), clean))
    return output


def _fallback_rows(node: Any) -> list[tuple[str, str]]:
    """Split plain prose into paragraphs when no message structure exists."""
    text = _as_text(node)
    if not text:
        return []
    chunks = [chunk.strip() for chunk in re.split(r"\n{2,}", text) if chunk.strip()]
    if not chunks:
        chunks = [text]
    return [("message", chunk) for chunk in chunks[:_MAX_ROWS_PER_TRANSCRIPT]]


def _conversation_messages(value: Any) -> list[tuple[str, str]]:
    """Extract ``(role, content)`` rows from one conversation-shaped value."""
    if not isinstance(value, dict):
        return []
    mapping = value.get("mapping")
    if isinstance(mapping, dict):
        rows = _messages_from_mapping(mapping)
        if rows:
            return rows
    collected: list[tuple[tuple[int, str], str, str]] = []
    _collect_rows(value, collected, [0])
    deduped = _dedupe_rows(collected)
    if deduped:
        return deduped
    for key in _MESSAGE_LIST_KEYS:
        messages = value.get(key)
        if not isinstance(messages, list):
            continue
        list_rows: list[tuple[str, str]] = []
        for item in messages:
            content = _message_content(item)
            if content:
                list_rows.append((_message_role(item), content))
        if list_rows:
            return list_rows
    prompt = _as_text(value.get("prompt"))
    response = _as_text(value.get("response"))
    prompt_response: list[tuple[str, str]] = []
    if prompt:
        prompt_response.append(("user", prompt))
    if response:
        prompt_response.append(("assistant", response))
    if prompt_response:
        return prompt_response
    return _fallback_rows(value)


def _candidate_list_from_dict(value: dict[str, Any]) -> list[Any]:
    for key in _CONVERSATION_LIST_KEYS:
        child = value.get(key)
        if isinstance(child, list) and child:
            return child
        if isinstance(child, dict) and child:
            return list(child.values())
    return []


def _conversation_candidates(value: Any) -> list[Any]:
    """Find conversation-shaped values anywhere in an export payload.

    Handles top-level lists, known container keys, and DeepSeek-style exports
    that keep several conversation trees under one dict-valued container key.
    """
    candidates: list[Any] = []

    def add(node: Any, *, require_text: bool = True) -> None:
        if len(candidates) >= _MAX_CANDIDATES:
            return
        if require_text and not _conversation_messages(node):
            return
        candidates.append(node)

    if isinstance(value, list):
        for item in value[:_MAX_CANDIDATES]:
            add(item)
        if not candidates:
            add(value)
        return candidates

    if isinstance(value, dict):
        listed = _candidate_list_from_dict(value)
        if listed:
            for item in listed[:_MAX_CANDIDATES]:
                add(item)
            if candidates:
                return candidates

        for key in ("children", "items", "records", "data", "results"):
            child = value.get(key)
            if isinstance(child, dict):
                child_values = list(child.values())
                multi = [item for item in child_values if _conversation_messages(item)]
                if len(multi) > 1:
                    for item in multi[:_MAX_CANDIDATES]:
                        add(item, require_text=False)
                    return candidates
            if isinstance(child, list):
                multi = [item for item in child if _conversation_messages(item)]
                if len(multi) > 1:
                    for item in multi[:_MAX_CANDIDATES]:
                        add(item, require_text=False)
                    return candidates

        add(value)
    return candidates


def _safe_filename(value: str, fallback: str) -> str:
    name = _SAFE_FILENAME_RE.sub("_", str(value or "").strip()).strip(" ._")
    name = re.sub(r"_+", "_", name)
    return (name or fallback)[:96]


def _render_transcript(
    conversation: Any,
    *,
    title: str,
    archive_name: str,
    member_name: str,
    index: int,
) -> str:
    messages = _conversation_messages(conversation)
    if not messages:
        return ""
    ident = _conversation_id(conversation)
    lines = [
        f"# {title}",
        "",
        f"Source archive: {archive_name}",
        f"Source entry: {member_name}",
        f"Conversation index: {index}",
    ]
    if ident:
        lines.append(f"Conversation id: {ident}")
    lines.extend(["", "## Transcript", ""])
    for turn_index, (role, content) in enumerate(messages, start=1):
        clean_role = _safe_filename(role, "message").lower()
        lines.append(f"### {turn_index}. {clean_role}")
        lines.append(content.strip())
        lines.append("")
    rendered = "\n".join(lines).strip() + "\n"
    if len(rendered) > _MAX_TRANSCRIPT_CHARS:
        rendered = rendered[:_MAX_TRANSCRIPT_CHARS].rstrip() + "\n\n[Transcript truncated by SHERLOCK intake size guard.]\n"
    return rendered


def _register_archive_conversation_transcripts(
    context: InvestigationContext,
    text: str,
    *,
    archive_name: str,
    member_name: str,
) -> InvestigationContext:
    parsed = _load_json_payload(text)
    if parsed is None:
        return context
    conversations = _conversation_candidates(parsed)
    if not conversations:
        return context
    if not _looks_like_conversation_export(member_name, parsed) and len(conversations) < 2:
        return context

    base = PurePosixPath(member_name.replace("\\", "/")).stem or "conversation"
    seen: set[str] = set()
    for index, conversation in enumerate(conversations[:_MAX_CANDIDATES], start=1):
        title = _conversation_title(conversation, f"Conversation {index}")
        transcript = _render_transcript(
            conversation,
            title=title,
            archive_name=archive_name,
            member_name=member_name,
            index=index,
        )
        if not transcript:
            continue
        fingerprint = transcript[:2000]
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        safe_title = _safe_filename(title, f"conversation-{index:04d}")
        transcript_entry = f"{base}/{index:04d}-{safe_title}.md"
        temp = tempfile.NamedTemporaryFile(
            delete=False, suffix=".md", prefix="sherlock_archive_transcript_"
        )
        try:
            temp.write(transcript.encode("utf-8"))
            temp.close()
            context = register_file(
                context,
                temp.name,
                source_location=f"{archive_name}::{transcript_entry}",
                metadata={
                    "source_type": "archive_transcript",
                    "original_filename": f"{archive_name}::{transcript_entry}",
                    "location": f"{archive_name}::{transcript_entry}",
                    "archive_filename": archive_name,
                    "archive_entry": transcript_entry,
                    "archive_source_entry": member_name,
                    "archive_conversation_index": index,
                    "archive_conversation_title": title,
                    "extracted_from_archive": True,
                    "content_encoding": "utf-8",
                    "media_type": "text/markdown",
                },
            )
        except (DuplicateEvidenceError, SherlockValidationError):
            continue
        except Exception:
            # One malformed conversation must not abort the remaining
            # transcripts of the same export.
            continue
        finally:
            Path(temp.name).unlink(missing_ok=True)
    return context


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
    ignored rather than guessed. Conversation JSON exports are also normalized
    into one Markdown transcript evidence file per conversation, so file export
    gives users usable transcript files instead of one monolithic JSON blob.
    """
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
                original_text = _decode_archive_text(member_raw)
                if original_text is None:
                    continue
                total_text_bytes += len(member_raw)
                evidence_text = (
                    "SHERLOCK extracted archive evidence\n"
                    "Evidence type: conversation export / uploaded archive text\n"
                    f"Archive: {archive_name}\n"
                    f"Archive entry: {member_name}\n\n"
                    f"{original_text}"
                )
                suffix = PurePosixPath(member_name).suffix or ".txt"
                temp = tempfile.NamedTemporaryFile(
                    delete=False, suffix=suffix, prefix="sherlock_zip_entry_"
                )
                try:
                    temp.write(evidence_text.encode("utf-8"))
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
                    if suffix.lower() in {".json", ".jsonl"}:
                        context = _register_archive_conversation_transcripts(
                            context,
                            original_text,
                            archive_name=archive_name,
                            member_name=member_name,
                        )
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
    context = require_context(context, "register a file on")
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
    rebuilt = rebuild_context(context, application)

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
    _maybe_write_katie_record(
        file_path=file_path,
        evidence_id=evidence_id,
        content=content,
        content_encoding=content_encoding,
        content_length=len(raw),
        display_name=str(file_metadata.get("location") or file_path),
        media_type=file_metadata.get("media_type"),
        metadata=metadata,
    )
    return rebuilt


def _maybe_write_katie_record(
    *,
    file_path: Path,
    evidence_id: str,
    content: str,
    content_encoding: str,
    content_length: int,
    display_name: str,
    media_type: str | None,
    metadata: dict[str, Any] | None,
) -> None:
    """Best-effort KATIE mirror of this intake. Never raises.

    The bridge is gated by its own config (no-op when unconfigured), and any
    failure here must not disturb the ERIE registration that already landed.
    Archive entries and transcripts share the top-level archive's account so
    one ingested file becomes one KATIE account with one update per piece.
    """
    try:
        top_name = ""
        if metadata:
            archive_name = metadata.get("archive_filename")
            if isinstance(archive_name, str) and archive_name.strip():
                top_name = archive_name.strip()
        write_intake_record(
            filename=top_name or file_path.name,
            evidence_id=evidence_id,
            content=content,
            content_encoding=content_encoding,
            content_length=content_length,
            display_name=display_name,
            media_type=media_type if isinstance(media_type, str) else None,
        )
    except Exception:  # noqa: BLE001 - the mirror must never break intake
        return
