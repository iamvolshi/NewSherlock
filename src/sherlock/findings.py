"""Sherlock findings service.

A Finding is an investigator-owned conclusion explicitly supported by evidence.
Sherlock owns findings and the finding lifecycle; ERIE owns evidence. Findings
reference canonical ERIE evidence identities and Sherlock Evidence Source
references only — they never embed ERIE ``Evidence`` and never own sources.

This milestone performs no AI reasoning; investigators create findings manually.
"""

from __future__ import annotations

from typing import Any

from sherlock.exceptions import SherlockValidationError
from sherlock.identity import (
    canonical_finding_id as _canonical_finding_id,
)
from sherlock.investigation import (
    InvestigationContext,
    _workspace_by_id,
    find_evidence_in_store,
)
from sherlock.lifecycle import (
    add_finding as _add_finding,
)
from sherlock.lifecycle import (
    append_timeline_event as _append_timeline_event,
)
from sherlock.lifecycle import (
    attach_claim_to_finding as _attach_claim_to_finding,
)
from sherlock.lifecycle import (
    attach_finding_evidence as _attach_finding_evidence,
)
from sherlock.lifecycle import (
    attach_finding_source as _attach_finding_source,
)
from sherlock.lifecycle import (
    change_finding_status as _change_finding_status,
)
from sherlock.lifecycle import (
    detach_claim_from_finding as _detach_claim_from_finding,
)
from sherlock.lifecycle import (
    detach_finding_evidence as _detach_finding_evidence,
)
from sherlock.lifecycle import (
    detach_finding_source as _detach_finding_source,
)
from sherlock.lifecycle import (
    update_finding_statement as _update_finding_statement,
)
from sherlock.models import (
    FindingStatus,
    SherlockApplication,
    SherlockFinding,
    TimelineEventType,
)

__all__ = [
    "create_finding",
    "update_finding_statement",
    "attach_evidence_to_finding",
    "detach_evidence_from_finding",
    "attach_source_to_finding",
    "detach_source_from_finding",
    "attach_claim_to_finding",
    "detach_claim_from_finding",
    "close_finding",
    "get_finding",
    "list_findings",
    "inspect_finding",
]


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


def _find_finding(
    context: InvestigationContext | None, finding_id: str
) -> SherlockFinding:
    if context is None:
        raise SherlockValidationError("Cannot inspect a None context.")
    for finding in context.workspace.findings:
        if finding.finding_id == finding_id:
            return finding
    raise SherlockValidationError(f"finding {finding_id!r} is not in the workspace.")


def create_finding(
    context: InvestigationContext | None,
    statement: str,
    notes: str = "",
    *,
    metadata: dict[str, Any] | None = None,
) -> InvestigationContext:
    """Create a new investigator finding in the context's workspace."""
    if context is None:
        raise SherlockValidationError("Cannot create a finding on a None context.")
    if not statement or not str(statement).strip():
        raise SherlockValidationError("A finding requires a non-empty statement.")

    finding_id = _canonical_finding_id(statement, context.workspace.workspace_id)
    finding = SherlockFinding(
        finding_id=finding_id,
        statement=str(statement).strip(),
        status=FindingStatus.DRAFT,
        notes=str(notes).strip(),
        metadata=dict(metadata or {}),
    )
    application = _add_finding(
        context.application,
        workspace_id=context.workspace.workspace_id,
        finding=finding,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.FINDING_CREATED,
        investigation_id=context.investigation.canonical_id,
        finding_id=finding_id,
    )
    return _rebuilt_context(context, application)


def update_finding_statement(
    context: InvestigationContext | None,
    finding_id: str,
    new_statement: str,
) -> InvestigationContext:
    """Update a finding's statement, keeping its immutable identity."""
    if context is None:
        raise SherlockValidationError("Cannot update a finding on a None context.")

    application = _update_finding_statement(
        context.application,
        workspace_id=context.workspace.workspace_id,
        finding_id=finding_id,
        new_statement=new_statement,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.FINDING_UPDATED,
        investigation_id=context.investigation.canonical_id,
        finding_id=finding_id,
    )
    return _rebuilt_context(context, application)


def attach_evidence_to_finding(
    context: InvestigationContext | None,
    finding_id: str,
    evidence_id: str,
) -> InvestigationContext:
    """Attach canonical evidence to a finding.

    The evidence must exist in the workspace and in the ERIE EvidenceStore.
    Idempotent for an already-attached reference.
    """
    if context is None:
        raise SherlockValidationError("Cannot attach evidence on a None context.")

    if evidence_id not in context.workspace.evidence_ids:
        raise SherlockValidationError(
            f"Evidence {evidence_id!r} is not in the workspace and cannot be "
            "attached to a finding."
        )
    if find_evidence_in_store(context.evidence_store, evidence_id) is None:
        raise SherlockValidationError(
            f"Evidence {evidence_id!r} is not in the ERIE Evidence Store."
        )

    application = _attach_finding_evidence(
        context.application,
        workspace_id=context.workspace.workspace_id,
        finding_id=finding_id,
        evidence_id=evidence_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.FINDING_EVIDENCE_ATTACHED,
        investigation_id=context.investigation.canonical_id,
        finding_id=finding_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def detach_evidence_from_finding(
    context: InvestigationContext | None,
    finding_id: str,
    evidence_id: str,
) -> InvestigationContext:
    """Detach evidence from a finding. Idempotent."""
    if context is None:
        raise SherlockValidationError("Cannot detach evidence on a None context.")

    application = _detach_finding_evidence(
        context.application,
        workspace_id=context.workspace.workspace_id,
        finding_id=finding_id,
        evidence_id=evidence_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.FINDING_EVIDENCE_DETACHED,
        investigation_id=context.investigation.canonical_id,
        finding_id=finding_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def attach_source_to_finding(
    context: InvestigationContext | None,
    finding_id: str,
    source_id: str,
) -> InvestigationContext:
    """Attach an existing Sherlock Evidence Source to a finding. Idempotent."""
    if context is None:
        raise SherlockValidationError("Cannot attach a source on a None context.")

    application = _attach_finding_source(
        context.application,
        workspace_id=context.workspace.workspace_id,
        finding_id=finding_id,
        source_id=source_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.FINDING_SOURCE_ATTACHED,
        investigation_id=context.investigation.canonical_id,
        finding_id=finding_id,
        source_id=source_id,
    )
    return _rebuilt_context(context, application)


def detach_source_from_finding(
    context: InvestigationContext | None,
    finding_id: str,
    source_id: str,
) -> InvestigationContext:
    """Detach a source from a finding. Idempotent."""
    if context is None:
        raise SherlockValidationError("Cannot detach a source on a None context.")

    application = _detach_finding_source(
        context.application,
        workspace_id=context.workspace.workspace_id,
        finding_id=finding_id,
        source_id=source_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.FINDING_SOURCE_DETACHED,
        investigation_id=context.investigation.canonical_id,
        finding_id=finding_id,
        source_id=source_id,
    )
    return _rebuilt_context(context, application)


def attach_claim_to_finding(
    context: InvestigationContext | None,
    finding_id: str,
    claim_id: str,
) -> InvestigationContext:
    """Attach an existing claim to a finding (evidence flows through claims).

    Idempotent for an already-attached claim.
    """
    if context is None:
        raise SherlockValidationError("Cannot attach a claim on a None context.")

    application = _attach_claim_to_finding(
        context.application,
        workspace_id=context.workspace.workspace_id,
        finding_id=finding_id,
        claim_id=claim_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.CLAIM_ATTACHED_TO_FINDING,
        investigation_id=context.investigation.canonical_id,
        finding_id=finding_id,
        claim_id=claim_id,
    )
    return _rebuilt_context(context, application)


def detach_claim_from_finding(
    context: InvestigationContext | None,
    finding_id: str,
    claim_id: str,
) -> InvestigationContext:
    """Detach a claim from a finding. Idempotent."""
    if context is None:
        raise SherlockValidationError("Cannot detach a claim on a None context.")

    application = _detach_claim_from_finding(
        context.application,
        workspace_id=context.workspace.workspace_id,
        finding_id=finding_id,
        claim_id=claim_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.CLAIM_DETACHED_FROM_FINDING,
        investigation_id=context.investigation.canonical_id,
        finding_id=finding_id,
        claim_id=claim_id,
    )
    return _rebuilt_context(context, application)


def close_finding(
    context: InvestigationContext | None,
    finding_id: str,
) -> InvestigationContext:
    """Close a finding (transition to the closed status)."""
    if context is None:
        raise SherlockValidationError("Cannot close a finding on a None context.")

    application = _change_finding_status(
        context.application,
        workspace_id=context.workspace.workspace_id,
        finding_id=finding_id,
        status=FindingStatus.CLOSED,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.FINDING_CLOSED,
        investigation_id=context.investigation.canonical_id,
        finding_id=finding_id,
    )
    return _rebuilt_context(context, application)


def get_finding(context: InvestigationContext | None, finding_id: str) -> SherlockFinding:
    """Return the :class:`SherlockFinding` for a finding identity."""
    return _find_finding(context, finding_id)


def list_findings(context: InvestigationContext | None) -> tuple[str, ...]:
    """Return the ordered finding identities in the context's workspace."""
    if context is None:
        raise SherlockValidationError("Cannot list findings of a None context.")
    return tuple(finding.finding_id for finding in context.workspace.findings)


def inspect_finding(context: InvestigationContext | None, finding_id: str) -> str:
    """Return a concise one-line status summary of a finding."""
    finding = _find_finding(context, finding_id)
    return (
        f"finding {finding.finding_id!r} [{finding.status.value}] "
        f"\"{finding.statement}\" with {len(finding.evidence_ids)} evidence "
        f"reference(s) and {len(finding.source_ids)} source reference(s)."
    )
