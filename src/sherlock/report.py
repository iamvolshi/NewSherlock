"""Sherlock case report service.

A Case Report is a deterministic, read-only projection of the investigation
state Sherlock already owns. It presents the existing Evidence Manifest,
Evidence Sources, Claims, Findings, Relationships, Collections, the
investigation Timeline (application history only — operations Sherlock itself
recorded, never a chronology reconstructed from evidence), and a factual list
of date-like strings found in evidence text. A date-like string is reported
as exactly that: a mention. It is not an event, not an event date, and not
chronology.

The report contains no agent work ledger: Sherlock records no specialist
execution state, so none is reported. It contains no TEMPUS frame and no
CHRONOS chronology, because no supported temporal structure is constructed
from evidence. It never mutates the case and never invents unsupported
conclusions.
"""

from __future__ import annotations

import re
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
    "CaseReport",
    "CaseReportEvidence",
    "CaseReportInvestigation",
    "DateMention",
    "build_report",
    "render_report",
]

_DATE_RE = re.compile(
    r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{2,4})\b",
    re.IGNORECASE,
)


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
class DateMention:
    """A date-like string found in evidence text — reported as a mention only.

    A ``DateMention`` is not an event, not an event date, and not chronological
    ordering. Sherlock does not establish what (if anything) happened at that
    date; it only records that the string appears in the named evidence item.
    """

    evidence_id: str
    location: str
    token: str


@dataclass(frozen=True)
class CaseReport:
    """Sherlock's immutable, deterministic case report.

    The report references the existing Sherlock models for sources, claims,
    findings, relationships, collections, and timeline — it duplicates none of
    their semantics and contains no ERIE ``Evidence``. The ``timeline`` field
    is application history (operations Sherlock recorded); ``date_mentions``
    are date-like strings found in evidence text — neither is reconstructed
    evidence chronology, and the report never claims otherwise.
    """

    investigation: CaseReportInvestigation
    evidence: CaseReportEvidence
    sources: tuple[SherlockSource, ...]
    claims: tuple[SherlockClaim, ...]
    findings: tuple[SherlockFinding, ...]
    relationships: tuple[SherlockRelationship, ...]
    collections: tuple[SherlockCollection, ...]
    timeline: tuple[TimelineEvent, ...]
    date_mentions: tuple[DateMention, ...]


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


def _build_date_mentions(
    context: InvestigationContext, evidence_ids: tuple[str, ...]
) -> tuple[DateMention, ...]:
    """List date-like strings found in evidence text, as mentions only.

    Regex matches are scanned for reporting purposes and surfaced verbatim
    with the evidence item they appear in. No claim is made that the string
    refers to an event, that anything occurred on that date, or that the
    mentions have any ordering. When the mention set is empty, the report
    says so explicitly.
    """
    mentions: list[DateMention] = []
    for evidence_id in evidence_ids:
        evidence = find_evidence_in_store(context.evidence_store, evidence_id)
        if evidence is None:
            continue
        text = _evidence_text(evidence)
        metadata = _metadata(evidence)
        location = str(metadata.get("location") or metadata.get("original_filename") or evidence_id)
        tokens = tuple(dict.fromkeys(match.group(0) for match in _DATE_RE.finditer(text)))
        for token in tokens:
            mentions.append(
                DateMention(
                    evidence_id=evidence_id,
                    location=location,
                    token=token,
                )
            )
    return tuple(mentions)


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
        date_mentions=_build_date_mentions(context, evidence_ids),
    )


def render_report(report: CaseReport) -> str:
    """Render a plain, deterministic Markdown representation of a case report.

    This is a backend verification rendering, not a visual design.
    """
    if report is None:
        raise SherlockValidationError("Cannot render a None case report.")

    lines: list[str] = ["# Case Report", ""]
    investigation = report.investigation
    lines.append("## Investigation")
    lines.append(f"- Application: {investigation.application_name} ({investigation.application_id})")
    lines.append(f"- Workspace: {investigation.workspace_name} ({investigation.workspace_id})")
    lines.append(f"- Investigation: {investigation.investigation_id}")
    lines.append(f"- Session: {investigation.session_id}")
    lines.append("")

    lines.append("## Investigation Timeline")
    lines.append(
        "- Application history only: operations Sherlock recorded, ordered by "
        "application sequence. This is not a chronology reconstructed from "
        "evidence."
    )
    for event in report.timeline:
        lines.append(f"- #{event.sequence} {event.event_type.value} ({event.event_id})")
    lines.append("")

    lines.append("## Date Mentions in Evidence")
    lines.append(
        "- Date-like strings found in evidence text. A date mention is not an "
        "event, not an event date, and not chronological ordering — Sherlock "
        "does not establish what happened at these dates."
    )
    if report.date_mentions:
        for mention in report.date_mentions:
            lines.append(
                f"- {mention.token!r} appears in {mention.location} "
                f"({mention.evidence_id})"
            )
    else:
        lines.append("- No date-like strings were found in the case evidence.")
    lines.append("")

    lines.append("## Evidence Summary")
    integrity = "valid" if report.evidence.integrity else "inconsistent"
    lines.append(f"- Evidence count: {report.evidence.evidence_count}")
    lines.append(f"- Integrity: {integrity}")
    for evidence_id, source_ids in report.evidence.source_membership:
        membership = (
            ", ".join(source_ids)
            if source_ids
            else "(no Sherlock source grouping)"
        )
        lines.append(f"- {evidence_id} — {membership}")
    lines.append("")

    lines.append("## Evidence Sources")
    lines.append(
        "- Sherlock source groupings created for investigation organization. "
        "Membership is organizational only — it is not evidence provenance."
    )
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

    return "\n".join(lines)