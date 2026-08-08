"""Sherlock case report service.

A Case Report is a deterministic, read-only projection of the investigation
state Sherlock already owns. It presents the existing Evidence Manifest,
Evidence Sources, Claims, Findings, Relationships, Collections, and Timeline
without reinterpreting them, generating new conclusions, duplicating ERIE
Evidence, or mutating the case. It never injects OCME-017 reasoning output,
which remains an operational, non-persisted result.
"""

from __future__ import annotations

from dataclasses import dataclass

from sherlock.exceptions import SherlockValidationError
from sherlock.investigation import (
    InvestigationContext,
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
    "build_report",
    "render_report",
]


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
        evidence_ids=tuple(entry.evidence_id for entry in manifest.entries),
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
