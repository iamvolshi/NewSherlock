"""Runtime SHERLOCK stability patches.

These patches are deliberately conservative. The previous runtime extraction walked
fragment trees too aggressively and could turn one archive upload into a long,
request-blocking expansion. Upload must not die just because transcript splitting
finds a shape it does not understand.
"""

from __future__ import annotations

import re
from collections import Counter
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
_CANDIDATE_LIST_KEYS = (
    "conversations",
    "chats",
    "threads",
    "items",
    "data",
    "records",
    "results",
)
_MESSAGE_HINT_KEYS = {
    "role",
    "sender",
    "from",
    "speaker",
    "author",
    "text",
    "content",
    "message",
    "body",
    "fragments",
    "fragment",
    "parts",
    "inserted_at",
    "created_at",
    "create_time",
    "timestamp",
}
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
_MAX_ROWS_PER_TRANSCRIPT = 220
_MAX_CANDIDATES = 120


def _coerce_text(value: Any, depth: int = 0) -> str:
    if depth > 8 or value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, list):
        parts = [_coerce_text(item, depth + 1) for item in value[:1200]]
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
        role = author.get("role") or author.get("name")
        if isinstance(role, str) and role.strip():
            return role.strip()
    for key in ("role", "sender", "from", "speaker", "author", "type", "model"):
        role = value.get(key)
        if isinstance(role, str) and role.strip():
            normalized = role.strip()
            return "assistant" if normalized.lower() == "model" else normalized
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
    return bool(keys.intersection(_MESSAGE_HINT_KEYS)) and bool(_message_content(value))


def _collect_rows(node: Any, rows: list[tuple[tuple[int, str], str, str]], counter: list[int], depth: int = 0) -> None:
    if depth > 10 or len(rows) >= _MAX_ROWS_PER_TRANSCRIPT:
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
    for key in _CONTAINER_KEYS:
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
        fingerprint = (str(role or "message").lower(), clean[:800])
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        output.append((str(role or "message").strip() or "message", clean))
    return output


def _conversation_messages(value: Any) -> list[tuple[str, str]]:
    rows: list[tuple[tuple[int, str], str, str]] = []
    _collect_rows(value, rows, [0])
    return _dedupe_rows(rows)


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


def _conversation_candidates(value: Any) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []

    def add_candidate(node: Any, fallback: str) -> None:
        if len(candidates) >= _MAX_CANDIDATES:
            return
        rows = _conversation_messages(node)
        if len(rows) < 1:
            return
        if isinstance(node, dict):
            candidates.append(node)
        else:
            candidates.append({"title": fallback, "messages": [{"role": role, "content": content} for role, content in rows]})

    if isinstance(value, list):
        for index, item in enumerate(value[:_MAX_CANDIDATES], start=1):
            add_candidate(item, f"Conversation {index}")
        if not candidates:
            add_candidate(value, "Conversation export")
        return candidates

    if isinstance(value, dict):
        for key in _CANDIDATE_LIST_KEYS:
            child = value.get(key)
            if isinstance(child, list):
                for index, item in enumerate(child[:_MAX_CANDIDATES], start=1):
                    add_candidate(item, f"Conversation {index}")
                if candidates:
                    return candidates
            elif isinstance(child, dict):
                for index, item in enumerate(list(child.values())[:_MAX_CANDIDATES], start=1):
                    add_candidate(item, f"Conversation {index}")
                if candidates:
                    return candidates
        add_candidate(value, _conversation_title(value, "Conversation export"))
    return candidates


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
    intake._MAX_ARCHIVE_TRANSCRIPT_CHARS = min(getattr(intake, "_MAX_ARCHIVE_TRANSCRIPT_CHARS", 96 * 1024), 96 * 1024)
    intake._as_text = _coerce_text
    intake._message_content = _message_content
    intake._message_role = _message_role
    intake._conversation_messages = _conversation_messages
    intake._conversation_title = _conversation_title
    intake._conversation_candidates = _conversation_candidates

    original_register_transcripts = getattr(intake, "_register_archive_conversation_transcripts", None)
    if callable(original_register_transcripts):
        def _safe_register_archive_conversation_transcripts(context: Any, text: str, *, archive_name: str, member_name: str) -> Any:
            try:
                return original_register_transcripts(context, text, archive_name=archive_name, member_name=member_name)
            except Exception:
                return context

        intake._register_archive_conversation_transcripts = _safe_register_archive_conversation_transcripts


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
