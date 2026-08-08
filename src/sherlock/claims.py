"""Sherlock claims service.

A Claim is an investigator-owned factual assertion supported by evidence.
Findings reference Claims; Claims reference evidence. This keeps evidence,
facts, and conclusions as separate layers: Evidence is observed, Claims are
asserted, Findings conclude.

Claims never embed ERIE ``Evidence`` — they reference canonical ERIE evidence
identities and Sherlock Evidence Source references only. No AI reasoning is
introduced; investigators create claims manually.
"""

from __future__ import annotations

from typing import Any

from sherlock.exceptions import SherlockValidationError
from sherlock.identity import (
    canonical_claim_id as _canonical_claim_id,
)
from sherlock.investigation import (
    InvestigationContext,
    _workspace_by_id,
    find_evidence_in_store,
)
from sherlock.lifecycle import (
    add_claim as _add_claim,
)
from sherlock.lifecycle import (
    append_timeline_event as _append_timeline_event,
)
from sherlock.lifecycle import (
    attach_claim_evidence as _attach_claim_evidence,
)
from sherlock.lifecycle import (
    attach_claim_source as _attach_claim_source,
)
from sherlock.lifecycle import (
    change_claim_status as _change_claim_status,
)
from sherlock.lifecycle import (
    detach_claim_evidence as _detach_claim_evidence,
)
from sherlock.lifecycle import (
    detach_claim_source as _detach_claim_source,
)
from sherlock.lifecycle import (
    update_claim_statement as _update_claim_statement,
)
from sherlock.models import (
    ClaimStatus,
    SherlockApplication,
    SherlockClaim,
    TimelineEventType,
)

__all__ = [
    "create_claim",
    "update_claim",
    "attach_evidence_to_claim",
    "detach_evidence_from_claim",
    "attach_source_to_claim",
    "detach_source_from_claim",
    "close_claim",
    "get_claim",
    "list_claims",
    "inspect_claim",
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


def _find_claim(
    context: InvestigationContext | None, claim_id: str
) -> SherlockClaim:
    if context is None:
        raise SherlockValidationError("Cannot inspect a None context.")
    for claim in context.workspace.claims:
        if claim.claim_id == claim_id:
            return claim
    raise SherlockValidationError(f"claim {claim_id!r} is not in the workspace.")


def create_claim(
    context: InvestigationContext | None,
    statement: str,
    notes: str = "",
    *,
    metadata: dict[str, Any] | None = None,
) -> InvestigationContext:
    """Create a new investigator claim in the context's workspace."""
    if context is None:
        raise SherlockValidationError("Cannot create a claim on a None context.")
    if not statement or not str(statement).strip():
        raise SherlockValidationError("A claim requires a non-empty statement.")

    claim_id = _canonical_claim_id(statement, context.workspace.workspace_id)
    claim = SherlockClaim(
        claim_id=claim_id,
        statement=str(statement).strip(),
        status=ClaimStatus.DRAFT,
        notes=str(notes).strip(),
        metadata=dict(metadata or {}),
    )
    application = _add_claim(
        context.application,
        workspace_id=context.workspace.workspace_id,
        claim=claim,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.CLAIM_CREATED,
        investigation_id=context.investigation.canonical_id,
        claim_id=claim_id,
    )
    return _rebuilt_context(context, application)


def update_claim(
    context: InvestigationContext | None,
    claim_id: str,
    new_statement: str,
) -> InvestigationContext:
    """Update a claim's statement, keeping its immutable identity."""
    if context is None:
        raise SherlockValidationError("Cannot update a claim on a None context.")

    application = _update_claim_statement(
        context.application,
        workspace_id=context.workspace.workspace_id,
        claim_id=claim_id,
        new_statement=new_statement,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.CLAIM_UPDATED,
        investigation_id=context.investigation.canonical_id,
        claim_id=claim_id,
    )
    return _rebuilt_context(context, application)


def attach_evidence_to_claim(
    context: InvestigationContext | None,
    claim_id: str,
    evidence_id: str,
) -> InvestigationContext:
    """Attach canonical evidence to a claim.

    The evidence must exist in the workspace and in the ERIE EvidenceStore.
    Idempotent for an already-attached reference.
    """
    if context is None:
        raise SherlockValidationError("Cannot attach evidence on a None context.")

    if evidence_id not in context.workspace.evidence_ids:
        raise SherlockValidationError(
            f"Evidence {evidence_id!r} is not in the workspace and cannot be "
            "attached to a claim."
        )
    if find_evidence_in_store(context.evidence_store, evidence_id) is None:
        raise SherlockValidationError(
            f"Evidence {evidence_id!r} is not in the ERIE Evidence Store."
        )

    application = _attach_claim_evidence(
        context.application,
        workspace_id=context.workspace.workspace_id,
        claim_id=claim_id,
        evidence_id=evidence_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.CLAIM_EVIDENCE_ATTACHED,
        investigation_id=context.investigation.canonical_id,
        claim_id=claim_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def detach_evidence_from_claim(
    context: InvestigationContext | None,
    claim_id: str,
    evidence_id: str,
) -> InvestigationContext:
    """Detach evidence from a claim. Idempotent."""
    if context is None:
        raise SherlockValidationError("Cannot detach evidence on a None context.")

    application = _detach_claim_evidence(
        context.application,
        workspace_id=context.workspace.workspace_id,
        claim_id=claim_id,
        evidence_id=evidence_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.CLAIM_EVIDENCE_DETACHED,
        investigation_id=context.investigation.canonical_id,
        claim_id=claim_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def attach_source_to_claim(
    context: InvestigationContext | None,
    claim_id: str,
    source_id: str,
) -> InvestigationContext:
    """Attach an existing Sherlock Evidence Source to a claim. Idempotent."""
    if context is None:
        raise SherlockValidationError("Cannot attach a source on a None context.")

    application = _attach_claim_source(
        context.application,
        workspace_id=context.workspace.workspace_id,
        claim_id=claim_id,
        source_id=source_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.CLAIM_SOURCE_ATTACHED,
        investigation_id=context.investigation.canonical_id,
        claim_id=claim_id,
        source_id=source_id,
    )
    return _rebuilt_context(context, application)


def detach_source_from_claim(
    context: InvestigationContext | None,
    claim_id: str,
    source_id: str,
) -> InvestigationContext:
    """Detach a source from a claim. Idempotent."""
    if context is None:
        raise SherlockValidationError("Cannot detach a source on a None context.")

    application = _detach_claim_source(
        context.application,
        workspace_id=context.workspace.workspace_id,
        claim_id=claim_id,
        source_id=source_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.CLAIM_SOURCE_DETACHED,
        investigation_id=context.investigation.canonical_id,
        claim_id=claim_id,
        source_id=source_id,
    )
    return _rebuilt_context(context, application)


def close_claim(
    context: InvestigationContext | None,
    claim_id: str,
) -> InvestigationContext:
    """Close a claim (transition to the closed status)."""
    if context is None:
        raise SherlockValidationError("Cannot close a claim on a None context.")

    application = _change_claim_status(
        context.application,
        workspace_id=context.workspace.workspace_id,
        claim_id=claim_id,
        status=ClaimStatus.CLOSED,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.CLAIM_CLOSED,
        investigation_id=context.investigation.canonical_id,
        claim_id=claim_id,
    )
    return _rebuilt_context(context, application)


def get_claim(context: InvestigationContext | None, claim_id: str) -> SherlockClaim:
    """Return the :class:`SherlockClaim` for a claim identity."""
    return _find_claim(context, claim_id)


def list_claims(context: InvestigationContext | None) -> tuple[str, ...]:
    """Return the ordered claim identities in the context's workspace."""
    if context is None:
        raise SherlockValidationError("Cannot list claims of a None context.")
    return tuple(claim.claim_id for claim in context.workspace.claims)


def inspect_claim(context: InvestigationContext | None, claim_id: str) -> str:
    """Return a concise one-line status summary of a claim."""
    claim = _find_claim(context, claim_id)
    return (
        f"claim {claim.claim_id!r} [{claim.status.value}] "
        f"\"{claim.statement}\" with {len(claim.evidence_ids)} evidence "
        f"reference(s) and {len(claim.source_ids)} source reference(s)."
    )
