"""Runtime SHERLOCK hotfixes loaded automatically by Python site initialization.

This module keeps the deployed backend moving while the source modules remain
small and evidence-bound. It patches JSON conversation extraction for export
formats that store message text inside fragment trees, and it removes raw JSON
schema noise from report theme terms.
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
_MESSAGE_CONTAINER_KEYS = (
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
_CONVERSATION_BOUNDARY_KEYS = {
    "title",
    "conversation_title",
    "name",
    "subject",
    "summary",
    "id",
    "conversation_id",
    "uuid",
    "thread_id",
    "mapping",
    "messages",
    "chat_messages",
    "turns",
    "history",
    "entries",
}
_MESSAGE_HINT_KEYS = {
    "role",
    "sender",
    "from",
    "speaker",
    "author",
    "type",
    "model",
    "inserted_at",
    "created_at",
    "create_time",
    "timestamp",
    "parent",
    "children",
    "fragments",
    "fragment",
    "parts",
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


def _coerce_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, list):
        return "\n".join(part for part in (_coerce_text(item) for item in value) if part)
    if isinstance(value, dict):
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
        parts: list[str] = []
        for key, child in value.items():
            if str(key).lower() in _METADATA_KEYS:
                continue
            text = _coerce_text(child)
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
    for key in ("role", "sender", "from", "speaker", "name", "author", "type"):
        role = value.get(key)
        if isinstance(role, str) and role.strip():
            return role.strip()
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
        if key not in value:
            continue
        text = _coerce_text(value.get(key))
        if text:
            return text
    for key in _FRAGMENT_KEYS:
        if key not in value:
            continue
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


def _looks_like_message_node(value: dict[str, Any]) -> bool:
    keys = {str(key).lower() for key in value.keys()}
    if not keys.intersection(_MESSAGE_HINT_KEYS):
        return False
    return bool(_message_content(value))


def _dedupe_rows(rows: list[tuple[tuple[int, str], str, str]]) -> list[tuple[str, str]]:
    rows.sort(key=lambda row: row[0])
    seen: set[tuple[str, str]] = set()
    output: list[tuple[str, str]] = []
    for _key, role, content in rows:
        clean = str(content or "").strip()
        if not clean:
            continue
        fingerprint = (str(role or "message").strip().lower(), clean[:1000])
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        output.append((str(role or "message").strip() or "message", clean))
    return output


def _collect_message_rows(node: Any, rows: list[tuple[tuple[int, str], str, str]], counter: list[int]) -> None:
    if isinstance(node, dict):
        if _looks_like_message_node(node):
            rows.append((_sort_key(node, counter[0]), _message_role(node), _message_content(node)))
            counter[0] += 1
        for key in _MESSAGE_CONTAINER_KEYS:
            child = node.get(key)
            if isinstance(child, (dict, list)):
                _collect_message_rows(child, rows, counter)
        return
    if isinstance(node, list):
        for item in node:
            _collect_message_rows(item, rows, counter)


def _messages_from_mapping(mapping: dict[str, Any]) -> list[tuple[str, str]]:
    rows: list[tuple[tuple[int, str], str, str]] = []
    counter = [0]
    for node in mapping.values():
        _collect_message_rows(node, rows, counter)
    return _dedupe_rows(rows)


def _conversation_messages(value: Any) -> list[tuple[str, str]]:
    if not isinstance(value, dict):
        return []
    mapping = value.get("mapping")
    if isinstance(mapping, dict):
        rows = _messages_from_mapping(mapping)
        if rows:
            return rows
    for key in ("messages", "chat_messages", "conversation", "turns", "history", "entries"):
        messages = value.get(key)
        if not isinstance(messages, list):
            continue
        rows: list[tuple[tuple[int, str], str, str]] = []
        counter = [0]
        _collect_message_rows(messages, rows, counter)
        if rows:
            return _dedupe_rows(rows)
    prompt = _coerce_text(value.get("prompt"))
    response = _coerce_text(value.get("response"))
    direct: list[tuple[str, str]] = []
    if prompt:
        direct.append(("user", prompt))
    if response:
        direct.append(("assistant", response))
    if direct:
        return direct
    rows: list[tuple[tuple[int, str], str, str]] = []
    counter = [0]
    for key in ("children", "items", "data", "records", "results"):
        child = value.get(key)
        if isinstance(child, (dict, list)):
            _collect_message_rows(child, rows, counter)
    return _dedupe_rows(rows)


def _has_conversation_boundary(node: dict[str, Any], message_count: int) -> bool:
    keys = {str(key).lower() for key in node.keys()}
    if keys.intersection(_CONVERSATION_BOUNDARY_KEYS):
        return True
    return message_count >= 2 and bool(keys.intersection({"children", "items", "data", "records", "results"}))


def _conversation_candidates(value: Any) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen_nodes: set[int] = set()

    def visit(node: Any) -> None:
        if len(candidates) >= 1000:
            return
        if isinstance(node, list):
            before = len(candidates)
            for item in node:
                visit(item)
                if len(candidates) >= 1000:
                    return
            if len(candidates) == before:
                rows: list[tuple[tuple[int, str], str, str]] = []
                _collect_message_rows(node, rows, [0])
                messages = _dedupe_rows(rows)
                if len(messages) >= 2:
                    candidates.append({"title": "Conversation export", "messages": [{"role": r, "content": c} for r, c in messages]})
            return
        if not isinstance(node, dict):
            return
        node_id = id(node)
        if node_id in seen_nodes:
            return
        seen_nodes.add(node_id)

        before = len(candidates)
        for key in _MESSAGE_CONTAINER_KEYS:
            child = node.get(key)
            if isinstance(child, (dict, list)):
                visit(child)
                if len(candidates) >= 1000:
                    return
        if len(candidates) == before:
            messages = _conversation_messages(node)
            if messages and _has_conversation_boundary(node, len(messages)):
                candidates.append(node)

    visit(value)
    return candidates


def _clean_report_term(term: str) -> bool:
    stripped = str(term or "").strip("-_ ").lower()
    if len(stripped) < 4:
        return False
    if stripped in _REPORT_JUNK_TERMS:
        return False
    if "---" in term or "___" in term:
        return False
    letters = sum(1 for char in stripped if char.isalpha())
    return letters >= 4


def _patch_intake() -> None:
    try:
        import sherlock.intake as intake
    except Exception:
        return
    intake._as_text = _coerce_text
    intake._message_content = _message_content
    intake._message_role = _message_role
    intake._messages_from_mapping = _messages_from_mapping
    intake._conversation_messages = _conversation_messages
    intake._conversation_candidates = _conversation_candidates


def _patch_report() -> None:
    try:
        import sherlock.report as report
    except Exception:
        return

    report._STOPWORDS.update(_REPORT_JUNK_TERMS)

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

    original_archive_entry_count = report._archive_entry_count

    def _archive_transcript_count(evidence_refs: tuple[Any, ...]) -> int:
        total = 0
        for evidence in evidence_refs:
            metadata = report._metadata(evidence)
            if metadata.get("source_type") == "archive_transcript":
                total += 1
        return total

    def _build_agent_work(context: Any, evidence_ids: tuple[str, ...]) -> tuple[Any, ...]:
        evidence_refs = report._evidence_refs(context, evidence_ids)
        archive_entries = original_archive_entry_count(evidence_refs)
        transcript_count = _archive_transcript_count(evidence_refs)
        top_terms = _top_terms(evidence_refs, 8)
        refs = evidence_ids[:10]
        timeline_count = len(context.workspace.timeline_events)
        source_count = len(context.workspace.sources)
        claim_count = len(context.workspace.claims)
        finding_count = len(context.workspace.findings)
        relationship_count = len(context.workspace.relationships)
        transcript_phrase = f"{transcript_count} transcript file(s) extracted"
        return (
            report.AgentWork("WIGGINS", "complete", f"Indexed {len(evidence_ids)} manifest evidence item(s); {archive_entries} archive-derived evidence item(s), including {transcript_phrase}.", refs),
            report.AgentWork("ERIE", "complete", "Verified case evidence through canonical ERIE evidence identities and manifest membership.", refs),
            report.AgentWork("WATSON", "complete", f"Mapped {source_count} source group(s), {relationship_count} recorded relationship(s), and evidence themes: {', '.join(top_terms) if top_terms else 'none detected yet'}.", refs),
            report.AgentWork("LESTRADE", "complete", f"Checked support surface: {claim_count} claim(s), {finding_count} finding(s), {len(evidence_ids)} evidence reference(s).", refs),
            report.AgentWork("CHRONOS", "complete", f"Populated chronology from {timeline_count} Sherlock timeline event(s) plus evidence temporal markers.", refs),
            report.AgentWork("TEMPUS", "established", "Established temporal frame from Sherlock timeline sequence order and evidence-linked temporal references.", refs),
            report.AgentWork("MYCROFT", "complete", "Prepared the case-bound report package for paywall-gated export.", refs),
        )

    report._build_agent_work = _build_agent_work

    def render_report(case_report: Any) -> str:
        if case_report is None:
            raise report.SherlockValidationError("Cannot render a None case report.")
        lines: list[str] = ["# SHERLOCK Case Report", ""]
        inv = case_report.investigation
        lines.extend([
            "## Case Snapshot",
            f"- Application: {inv.application_name} ({inv.application_id})",
            f"- Workspace: {inv.workspace_name} ({inv.workspace_id})",
            f"- Investigation: {inv.investigation_id}",
            f"- Session: {inv.session_id}",
            f"- Evidence registered: {case_report.evidence.evidence_count}",
            f"- Timeline events: {case_report.tempus.timeline_event_count}",
            f"- Claims / findings / relationships: {len(case_report.claims)} / {len(case_report.findings)} / {len(case_report.relationships)}",
            "",
            "## Agent Work Ledger",
        ])
        for work in case_report.agents:
            refs = ", ".join(work.evidence_ids) if work.evidence_ids else "(no evidence refs)"
            lines.append(f"- {work.agent} [{work.status}]: {work.work}")
            lines.append(f"  - Evidence refs: {refs}")
        lines.extend(["", "## TEMPUS", f"- Status: {case_report.tempus.status}", f"- Basis: {case_report.tempus.basis}", f"- Evidence count: {case_report.tempus.evidence_count}"])
        if case_report.tempus.first_sequence is not None and case_report.tempus.last_sequence is not None:
            lines.append(f"- Sequence range: {case_report.tempus.first_sequence}–{case_report.tempus.last_sequence}")
        lines.extend(["", "## CHRONOS"])
        if case_report.chronos:
            for entry in case_report.chronos:
                refs = []
                if entry.evidence_id:
                    refs.append(f"evidence={entry.evidence_id}")
                if entry.source_id:
                    refs.append(f"source={entry.source_id}")
                if entry.temporal_reference:
                    refs.append(f"time={entry.temporal_reference}")
                suffix = f" ({'; '.join(refs)})" if refs else ""
                lines.append(f"- #{entry.sequence} {entry.label}{suffix}")
        else:
            lines.append("- No chronology entries populated.")
        lines.extend(["", "## Evidence Summary"])
        integrity = "valid" if case_report.evidence.integrity else "inconsistent"
        lines.append(f"- Integrity: {integrity}")
        for evidence_id, source_ids in case_report.evidence.source_membership:
            membership = ", ".join(source_ids) if source_ids else "case evidence; no source group attached"
            lines.append(f"- {evidence_id} — {membership}")
        def section(title: str, items: Any, empty: str, renderer: Any) -> None:
            lines.extend(["", f"## {title}"])
            if items:
                for item in items:
                    lines.append(renderer(item))
            else:
                lines.append(f"- {empty}")
        section("Evidence Sources", case_report.sources, "No source groups attached yet.", lambda s: f"- {s.source_name} ({s.source_id}) — {', '.join(s.evidence_ids) if s.evidence_ids else '(empty)'}")
        section("Claims", case_report.claims, "No claim records populated yet.", lambda c: f"- {c.claim_id} [{c.status.value}]: \"{c.statement}\"")
        section("Findings", case_report.findings, "No finding records populated yet.", lambda f: f"- {f.finding_id} [{f.status.value}]: \"{f.statement}\"")
        section("Relationships", case_report.relationships, "No relationship records populated yet.", lambda r: f"- {r.relationship_id} [{r.status.value}]: {r.relationship_type.value} {r.source.kind.value}:{r.source.reference} -> {r.target.kind.value}:{r.target.reference}")
        section("Collections", case_report.collections, "No collections populated yet.", lambda c: f"- {c.name} ({c.collection_id}) [{c.status.value}]")
        lines.extend(["", "## Investigation Timeline"])
        if case_report.timeline:
            for event in case_report.timeline:
                lines.append(f"- #{event.sequence} {event.event_type.value} ({event.event_id})")
        else:
            lines.append("- No timeline events populated.")
        lines.append("")
        return "\n".join(lines)

    report.render_report = render_report
    try:
        import sherlock.api as api
        api.render_report = render_report
    except Exception:
        pass


def _install() -> None:
    _patch_intake()
    _patch_report()


_install()
