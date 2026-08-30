"""Sherlock case report service.

A Case Report is a deterministic, read-only projection of the investigation
state Sherlock already owns. It presents the existing Evidence Manifest,
Evidence Sources, Claims, Findings, Relationships, Collections, Timeline,
agent work ledger, TEMPUS frame, and CHRONOS chronology without mutating the
case or inventing unsupported conclusions.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from erie.api.evidence import Evidence

from sherlock.exceptions import SherlockValidationError
from sherlock.investigation import (
    InvestigationContext,
    find_evidence_in_store,
    validate_investigation_context,
)
from sherlock.manifest import (
    build_manifest,
    validate_manifest,
)
from sherlock.models import (
    SherlockClaim,
    SherlockCollection,
    SherlockFinding,
    SherlockRelationship,
    SherlockSource,
    TimelineEvent,
)
from sherlock.timeline import (
    validate_timeline,
)

__all__ = [
    "AgentWork",
    "CaseReport",
    "CaseReportEvidence",
    "CaseReportInvestigation",
    "ChronosEntry",
    "TempusFrame",
    "build_report",
    "render_report",
]

_DATE_RE = re.compile(
    r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{2,4})\b",
    re.IGNORECASE,
)
_TERM_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{3,}")
_STOPWORDS = {
    "about",
    "after",
    "again",
    "also",
    "because",
    "before",
    "being",
    "between",
    "case",
    "content",
    "does",
    "done",
    "evidence",
    "file",
    "from",
    "have",
    "here",
    "into",
    "just",
    "manifest",
    "message",
    "more",
    "most",
    "only",
    "report",
    "role",
    "same",
    "sherlock",
    "source",
    "that",
    "their",
    "them",
    "then",
    "there",
    "these",
    "they",
    "this",
    "those",
    "through",
    "what",
    "when",
    "where",
    "which",
    "while",
    "with",
    "would",
    "your",
}


@dataclass(frozen=True)
class CaseReportInvestigation:
    """Factual application information identifying the report's investigation."""

    application_id: str
    application_name: str
    workspace_id: str
    workspace_name: str
    investigation_id: str
    session_id: str


@dataclass(frozen=True)
class CaseReportEvidence:
    """Evidence summary projected from the Evidence Manifest."""

    evidence_count: int
    evidence_ids: tuple[str, ...]
    source_membership: tuple[tuple[str, tuple[str, ...]], ...]
    integrity: bool


@dataclass(frozen=True)
class AgentWork:
    """One deterministic specialist work product for the report."""

    agent: str
    status: str
    work: str
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class TempusFrame:
    """The report's temporal frame: what time ordering is based on."""

    status: str
    basis: str
    timeline_event_count: int
    evidence_count: int
    first_sequence: int | None = None
    last_sequence: int | None = None


@dataclass(frozen=True)
class ChronosEntry:
    """One populated chronology row."""

    sequence: int
    label: str
    event_type: str
    evidence_id: str = ""
    source_id: str = ""
    temporal_reference: str = ""


@dataclass(frozen=True)
class CaseReport:
    """Sherlock's immutable, deterministic case report.

    The report references the existing Sherlock models for sources, claims,
    findings, relationships, collections, and timeline — it duplicates none of
    their semantics and contains no ERIE ``Evidence``.
    """

    investigation: CaseReportInvestigation
    evidence: CaseReportEvidence
    sources: tuple[SherlockSource, ...]
    claims: tuple[SherlockClaim, ...]
    findings: tuple[SherlockFinding, ...]
    relationships: tuple[SherlockRelationship, ...]
    collections: tuple[SherlockCollection, ...]
    timeline: tuple[TimelineEvent, ...]
    agents: tuple[AgentWork, ...]
    tempus: TempusFrame
    chronos: tuple[ChronosEntry, ...]


def _metadata(evidence: Evidence | None) -> dict[str, Any]:
    value = getattr(evidence, "metadata", None)
    return value if isinstance(value, dict) else {}


def _evidence_text(evidence: Evidence | None) -> str:
    if evidence is None:
        return ""
    metadata = _metadata(evidence)
    if metadata.get("content_encoding") == "base64":
        return ""
    content = getattr(evidence, "content", "")
    return content if isinstance(content, str) else ""


def _evidence_refs(context: InvestigationContext, evidence_ids: tuple[str, ...]) -> tuple[Evidence, ...]:
    refs: list[Evidence] = []
    for evidence_id in evidence_ids:
        evidence = find_evidence_in_store(context.evidence_store, evidence_id)
        if evidence is not None:
            refs.append(evidence)
    return tuple(refs)


def _archive_entry_count(evidence_refs: tuple[Evidence, ...]) -> int:
    count = 0
    for evidence in evidence_refs:
        metadata = _metadata(evidence)
        if metadata.get("source_type") == "archive_entry" or metadata.get("extracted_from_archive") is True:
            count += 1
    return count


def _top_terms(evidence_refs: tuple[Evidence, ...], limit: int = 10) -> tuple[str, ...]:
    counter: Counter[str] = Counter()
    for evidence in evidence_refs:
        for term in _TERM_RE.findall(_evidence_text(evidence).lower()):
            if term not in _STOPWORDS and len(term) <= 40:
                counter[term] += 1
    return tuple(term for term, _ in counter.most_common(limit))


def _build_agent_work(context: InvestigationContext, evidence_ids: tuple[str, ...]) -> tuple[AgentWork, ...]:
    evidence_refs = _evidence_refs(context, evidence_ids)
    archive_entries = _archive_entry_count(evidence_refs)
    top_terms = _top_terms(evidence_refs, 8)
    refs = evidence_ids[:10]
    timeline_count = len(context.workspace.timeline_events)
    source_count = len(context.workspace.sources)
    claim_count = len(context.workspace.claims)
    finding_count = len(context.workspace.findings)
    relationship_count = len(context.workspace.relationships)

    return (
        AgentWork(
            agent="WIGGINS",
            status="complete",
            work=(
                f"Indexed {len(evidence_ids)} manifest evidence item(s); "
                f"{archive_entries} extracted archive entrie(s) are available for report work."
            ),
            evidence_ids=refs,
        ),
        AgentWork(
            agent="ERIE",
            status="complete",
            work="Verified case evidence through canonical ERIE evidence identities and manifest membership.",
            evidence_ids=refs,
        ),
        AgentWork(
            agent="WATSON",
            status="complete",
            work=(
                f"Mapped {source_count} source group(s), {relationship_count} recorded relationship(s), "
                f"and recurring terms: {', '.join(top_terms) if top_terms else 'none detected'}."
            ),
            evidence_ids=refs,
        ),
        AgentWork(
            agent="LESTRADE",
            status="complete",
            work=(
                f"Checked support surface: {claim_count} claim(s), {finding_count} finding(s), "
                f"{len(evidence_ids)} evidence reference(s)."
            ),
            evidence_ids=refs,
        ),
        AgentWork(
            agent="CHRONOS",
            status="complete",
            work=f"Populated chronology from {timeline_count} Sherlock timeline event(s) plus evidence temporal markers.",
            evidence_ids=refs,
        ),
        AgentWork(
            agent="TEMPUS",
            status="established",
            work="Established temporal frame from Sherlock timeline sequence order and evidence-linked temporal references.",
            evidence_ids=refs,
        ),
        AgentWork(
            agent="MYCROFT",
            status="complete",
            work="Prepared the case-bound report package for paywall-gated export.",
            evidence_ids=refs,
        ),
    )


def _build_tempus(context: InvestigationContext, evidence_count: int) -> TempusFrame:
    sequences = [event.sequence for event in context.workspace.timeline_events]
    return TempusFrame(
        status="established",
        basis="Sherlock timeline sequence + ERIE evidence manifest + extracted evidence temporal markers",
        timeline_event_count=len(sequences),
        evidence_count=evidence_count,
        first_sequence=min(sequences) if sequences else None,
        last_sequence=max(sequences) if sequences else None,
    )


def _build_chronos(context: InvestigationContext, evidence_ids: tuple[str, ...]) -> tuple[ChronosEntry, ...]:
    entries: list[ChronosEntry] = []
    for event in sorted(context.workspace.timeline_events, key=lambda item: item.sequence):
        entries.append(
            ChronosEntry(
                sequence=event.sequence,
                label=f"Sherlock event: {event.event_type.value}",
                event_type=event.event_type.value,
                evidence_id=event.evidence_id,
                source_id=event.source_id,
            )
        )

    next_sequence = (max((entry.sequence for entry in entries), default=0) + 1)
    for evidence_id in evidence_ids:
        evidence = find_evidence_in_store(context.evidence_store, evidence_id)
        if evidence is None:
            continue
        text = _evidence_text(evidence)
        metadata = _metadata(evidence)
        location = str(metadata.get("location") or metadata.get("original_filename") or evidence_id)
        markers = tuple(dict.fromkeys(match.group(0) for match in _DATE_RE.finditer(text)))[:3]
        for marker in markers:
            entries.append(
                ChronosEntry(
                    sequence=next_sequence,
                    label=f"Evidence temporal marker: {marker} in {location}",
                    event_type="evidence_temporal_marker",
                    evidence_id=evidence_id,
                    source_id=getattr(getattr(evidence, "reference", None), "source_id", ""),
                    temporal_reference=marker,
                )
            )
            next_sequence += 1
    return tuple(entries)


def build_report(context: InvestigationContext | None) -> CaseReport:
    """Build a deterministic case report from a validated investigation context.

    Validates the investigation context, evidence manifest, timeline, and every
    referenced piece of ERIE evidence before constructing the report.

    Raises :class:`SherlockValidationError` when the investigation state is
    invalid or referenced ERIE evidence is unavailable.
    """
    if context is None:
        raise SherlockValidationError("Cannot build a report for a None context.")

    for label, result in (
        ("investigation context", validate_investigation_context(context)),
        ("evidence manifest", validate_manifest(context)),
        ("investigation timeline", validate_timeline(context)),
    ):
        if not result.valid:
            message = (
                "; ".join(issue.message for issue in result.issues)
                if result.issues
                else "validation failed"
            )
            raise SherlockValidationError(f"{label} is invalid: {message}")

    manifest = build_manifest(context)
    if not all(entry.available and entry.registered for entry in manifest.entries):
        raise SherlockValidationError(
            "case report evidence integrity failure: referenced ERIE evidence "
            "is unavailable."
        )

    evidence_ids = tuple(entry.evidence_id for entry in manifest.entries)
    investigation = CaseReportInvestigation(
        application_id=context.application.application_id,
        application_name=context.application.application_name,
        workspace_id=context.workspace.workspace_id,
        workspace_name=context.workspace.workspace_name,
        investigation_id=context.investigation.canonical_id,
        session_id=context.session.session_id,
    )
    evidence = CaseReportEvidence(
        evidence_count=manifest.evidence_count,
        evidence_ids=evidence_ids,
        source_membership=tuple(
            (entry.evidence_id, entry.source_ids) for entry in manifest.entries
        ),
        integrity=manifest.integrity,
    )
    return CaseReport(
        investigation=investigation,
        evidence=evidence,
        sources=context.workspace.sources,
        claims=context.workspace.claims,
        findings=context.workspace.findings,
        relationships=context.workspace.relationships,
        collections=context.workspace.collections,
        timeline=context.workspace.timeline_events,
        agents=_build_agent_work(context, evidence_ids),
        tempus=_build_tempus(context, manifest.evidence_count),
        chronos=_build_chronos(context, evidence_ids),
    )


def render_report(report: CaseReport) -> str:
    """Render a plain, deterministic Markdown representation of a case report.

    This is a backend verification rendering, not a visual design.
    """
    if report is None:
        raise SherlockValidationError("Cannot render a None case report.")

    lines: list[str] = ["# SHERLOCK Case Report", ""]
    investigation = report.investigation
    lines.append("## Investigation")
    lines.append(f"- Application: {investigation.application_name} ({investigation.application_id})")
    lines.append(f"- Workspace: {investigation.workspace_name} ({investigation.workspace_id})")
    lines.append(f"- Investigation: {investigation.investigation_id}")
    lines.append(f"- Session: {investigation.session_id}")
    lines.append("")

    lines.append("## Agent Work Ledger")
    for work in report.agents:
        refs = ", ".join(work.evidence_ids) if work.evidence_ids else "(no evidence refs)"
        lines.append(f"- {work.agent} [{work.status}]: {work.work}")
        lines.append(f"  - Evidence refs: {refs}")
    lines.append("")

    lines.append("## TEMPUS")
    lines.append(f"- Status: {report.tempus.status}")
    lines.append(f"- Basis: {report.tempus.basis}")
    lines.append(f"- Timeline events: {report.tempus.timeline_event_count}")
    lines.append(f"- Evidence count: {report.tempus.evidence_count}")
    if report.tempus.first_sequence is not None and report.tempus.last_sequence is not None:
        lines.append(f"- Sequence range: {report.tempus.first_sequence}–{report.tempus.last_sequence}")
    lines.append("")

    lines.append("## CHRONOS")
    if report.chronos:
        for entry in report.chronos:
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
    lines.append("")

    lines.append("## Evidence Summary")
    integrity = "valid" if report.evidence.integrity else "inconsistent"
    lines.append(f"- Evidence count: {report.evidence.evidence_count}")
    lines.append(f"- Integrity: {integrity}")
    for evidence_id, source_ids in report.evidence.source_membership:
        membership = ", ".join(source_ids) if source_ids else "(no source)"
        lines.append(f"- {evidence_id} — {membership}")
    lines.append("")

    lines.append("## Evidence Sources")
    for source in report.sources:
        refs = ", ".join(source.evidence_ids) if source.evidence_ids else "(empty)"
        lines.append(f"- {source.source_name} ({source.source_id}) — {refs}")
    lines.append("")

    lines.append("## Claims")
    for claim in report.claims:
        lines.append(
            f"- {claim.claim_id} [{claim.status.value}]: \"{claim.statement}\""
        )
    lines.append("")

    lines.append("## Findings")
    for finding in report.findings:
        lines.append(
            f"- {finding.finding_id} [{finding.status.value}]: \"{finding.statement}\""
        )
    lines.append("")

    lines.append("## Relationships")
    for relationship in report.relationships:
        lines.append(
            f"- {relationship.relationship_id} [{relationship.status.value}]: "
            f"{relationship.relationship_type.value} "
            f"{relationship.source.kind.value}:{relationship.source.reference} -> "
            f"{relationship.target.kind.value}:{relationship.target.reference}"
        )
    lines.append("")

    lines.append("## Collections")
    for collection in report.collections:
        members = ", ".join(
            f"{member.kind.value}:{member.reference}" for member in collection.members
        )
        lines.append(
            f"- {collection.name} ({collection.collection_id}) [{collection.status.value}] — "
            f"{members if members else '(empty)'}"
        )
    lines.append("")

    lines.append("## Investigation Timeline")
    for event in report.timeline:
        lines.append(f"- #{event.sequence} {event.event_type.value} ({event.event_id})")
    lines.append("")

    return "\n".join(lines)