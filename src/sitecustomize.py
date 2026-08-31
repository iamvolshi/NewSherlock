"""Runtime SHERLOCK intake/report patches.

This module is loaded by Python site initialization inside the Cloud Run image.
It keeps upload ingestion safe while making conversation export JSON usable:
archive JSON members named like conversations.json are split into Markdown
transcripts and registered as first-class case evidence.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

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
_TOP_LEVEL_CONVERSATION_KEYS = (
    "conversations",
    "chats",
    "threads",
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
_REPORT_JUNK_TERMS = {
    "archive",
    "canonical",
    "children",
    "content",
    "conversation",
    "conversations",
    "created_at",
    "deepseek",
    "entries",
    "entry",
    "evidence",
    "export",
    "extracted",
    "file",
    "fragment",
    "fragments",
    "inserted_at",
    "json",
    "manifest",
    "message",
    "messages",
    "metadata",
    "model",
    "parent",
    "registered",
    "sherlock",
    "source",
    "system",
    "transcript",
    "type",
    "uploaded",
    "user",
}
_TERM_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{3,}")
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
_MAX_CANDIDATES = 240
_MAX_ROWS_PER_TRANSCRIPT = 500
_MAX_TRANSCRIPT_CHARS = 256 * 1024


def _normalize_role(raw: Any) -> str:
    value = str(raw or "").strip().lower()
    if value in {"model", "assistant", "bot", "ai"}:
        return "assistant"
    if value in {"human", "user", "me"}:
        return "user"
    if value in {"system"}:
        return "system"
    return str(raw or "message").strip() or "message"


def _coerce_text(value: Any, depth: int = 0) -> str:
    if depth > 12 or value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, list):
        parts = [_coerce_text(item, depth + 1) for item in value[:2000]]
        return "\n".join(part for part in parts if part)
    if isinstance(value, dict):
        for key in _CONTENT_KEYS:
            if key in value:
                text = _coerce_text(value.get(key), depth + 1)
                if text:
                    return text
        for key in _FRAGMENT_KEYS:
            if key in value:
                text = _coerce_text(value.get(key), depth + 1)
                if text:
                    return text
        parts: list[str] = []
        for key, child in value.items():
            if str(key).lower() in _METADATA_KEYS:
                continue
            text = _coerce_text(child, depth + 1)
            if text:
                parts.append(text)
        return "\n".join(parts)
    return str(value).strip()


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
        return _coerce_text(value)
    nested = value.get("message")
    if isinstance(nested, dict):
        text = _message_content(nested)
        if text:
            return text
    for key in _CONTENT_KEYS:
        if key in value:
            text = _coerce_text(value.get(key))
            if text:
                return text
    for key in _FRAGMENT_KEYS:
        if key in value:
            text = _coerce_text(value.get(key))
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


def _collect_rows(
    node: Any,
    rows: list[tuple[tuple[int, str], str, str]],
    counter: list[int],
    depth: int = 0,
) -> None:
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
    text = _coerce_text(node)
    if not text:
        return []
    chunks = [chunk.strip() for chunk in re.split(r"\n{2,}", text) if chunk.strip()]
    if not chunks:
        chunks = [text]
    return [("message", chunk) for chunk in chunks[:_MAX_ROWS_PER_TRANSCRIPT]]


def _conversation_messages(value: Any) -> list[tuple[str, str]]:
    rows: list[tuple[tuple[int, str], str, str]] = []
    _collect_rows(value, rows, [0])
    deduped = _dedupe_rows(rows)
    if deduped:
        return deduped
    return _fallback_rows(value)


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


def _candidate_list_from_dict(value: dict[str, Any]) -> list[Any]:
    for key in _TOP_LEVEL_CONVERSATION_KEYS:
        child = value.get(key)
        if isinstance(child, list) and child:
            return child
        if isinstance(child, dict) and child:
            return list(child.values())
    return []


def _conversation_candidates(value: Any) -> list[Any]:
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

        # DeepSeek-style exports sometimes store one conversation tree directly
        # under children/fragments without a conventional messages array.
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


def _register_transcripts(context: Any, text: str, *, archive_name: str, member_name: str) -> Any:
    try:
        import sherlock.intake as intake
        from sherlock.exceptions import DuplicateEvidenceError, SherlockValidationError
    except Exception:
        return context

    try:
        parsed = intake._load_json_payload(text)
    except Exception:
        try:
            parsed = json.loads(str(text or ""))
        except Exception:
            parsed = None
    if parsed is None:
        return context

    conversations = _conversation_candidates(parsed)
    if not conversations:
        return context

    base = PurePosixPath(member_name.replace("\\", "/")).stem or "conversations"
    seen: set[str] = set()
    registered = 0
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
        temp = tempfile.NamedTemporaryFile(delete=False, suffix=".md", prefix="sherlock_archive_transcript_")
        try:
            temp.write(transcript.encode("utf-8"))
            temp.close()
            context = intake.register_file(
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
            registered += 1
        except (DuplicateEvidenceError, SherlockValidationError):
            continue
        except Exception:
            continue
        finally:
            Path(temp.name).unlink(missing_ok=True)
    return context


def _clean_report_term(term: str) -> bool:
    stripped = str(term or "").strip("-_ ").lower()
    if len(stripped) < 4 or stripped in _REPORT_JUNK_TERMS:
        return False
    if "---" in term or "___" in term:
        return False
    return sum(1 for char in stripped if char.isalpha()) >= 4


def _patch_intake() -> None:
    try:
        import sherlock.intake as intake
    except Exception:
        return

    intake._MAX_ARCHIVE_TRANSCRIPTS = min(getattr(intake, "_MAX_ARCHIVE_TRANSCRIPTS", _MAX_CANDIDATES), _MAX_CANDIDATES)
    intake._MAX_ARCHIVE_TRANSCRIPT_CHARS = min(getattr(intake, "_MAX_ARCHIVE_TRANSCRIPT_CHARS", _MAX_TRANSCRIPT_CHARS), _MAX_TRANSCRIPT_CHARS)
    intake._as_text = _coerce_text
    intake._message_content = _message_content
    intake._message_role = _message_role
    intake._conversation_messages = _conversation_messages
    intake._conversation_title = _conversation_title
    intake._conversation_candidates = _conversation_candidates
    intake._render_transcript = _render_transcript
    intake._register_archive_conversation_transcripts = _register_transcripts


def _patch_report() -> None:
    try:
        import sherlock.report as report
    except Exception:
        return

    try:
        report._STOPWORDS.update(_REPORT_JUNK_TERMS)
    except Exception:
        pass

    def _top_terms(evidence_refs: tuple[Any, ...], limit: int = 10) -> tuple[str, ...]:
        counter: Counter[str] = Counter()
        for evidence in evidence_refs:
            text = report._evidence_text(evidence).lower()
            for term in _TERM_RE.findall(text):
                clean = term.lower()
                if _clean_report_term(clean):
                    counter[clean] += 1
        return tuple(term for term, _ in counter.most_common(limit))

    report._top_terms = _top_terms


_patch_intake()
_patch_report()
