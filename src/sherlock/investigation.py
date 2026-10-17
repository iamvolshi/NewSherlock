"""Sherlock investigation service.

This is the application-layer boundary between Sherlock and ERIE for
investigation contexts. It establishes, inspects, and closes an investigation
context backed by a real ERIE investigation and session.

Sherlock owns the investigator-facing lifecycle. ERIE owns investigation and
session semantics. Sherlock never duplicates ERIE's investigation model; it
references ERIE ``investigation_`` and ``session_`` identities from the
Sherlock workspace only.

All operations are pure and immutable. Nothing here manufactures identities
that ERIE provides, and ERIE is never modified.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from erie.api.evidence import Evidence, EvidenceStore
from erie.api.intelligence import ReasoningEngine
from erie.api.retrieval import Retriever
from erie.evidence import (
    canonical_id as _evidence_canonical_id,
)
from erie.investigation import (
    create_investigation as _create_investigation,
)
from erie.investigation.models import Investigation
from erie.investigation.validation import (
    validate_investigation as _validate_investigation,
)
from erie.session import (
    change_state as _session_change_state,
)
from erie.session import (
    create_session as _create_session,
)
from erie.session.identity import (
    canonical_session_id as _canonical_session_id,
)
from erie.session.models import Session, SessionState
from erie.session.validation import (
    validate_session as _validate_session,
)

from sherlock.binding import SherlockBinding, is_running
from sherlock.exceptions import SherlockValidationError
from sherlock.lifecycle import (
    add_workspace as _add_workspace,
)
from sherlock.lifecycle import (
    append_timeline_event as _append_timeline_event,
)
from sherlock.lifecycle import (
    attach_investigation as _attach_investigation,
)
from sherlock.lifecycle import (
    clear_active_session as _clear_active_session,
)
from sherlock.models import (
    SherlockApplication,
    SherlockWorkspace,
    TimelineEventType,
)
from sherlock.validation import (
    ValidationIssue,
    ValidationResult,
    validate_sherlock_application,
    validate_sherlock_workspace,
)

__all__ = [
    "InvestigationContext",
    "rebuild_context",
    "require_context",
    "open_investigation",
    "inspect_investigation",
    "close_investigation",
    "validate_investigation_context",
    "evidence_canonical_id",
    "find_evidence_in_store",
]


@dataclass(frozen=True)
class InvestigationContext:
    """The coordinated state of one open investigation.

    Holds references to the Sherlock workspace (and the application that owns
    it) plus the ERIE investigation and session, the ERIE Evidence Store that
    backs the investigation's evidence, and the ERIE Retriever and
    ReasoningEngine used to find and reason over evidence. It duplicates none
    of their semantics — it coordinates them.
    """

    application: SherlockApplication
    workspace: SherlockWorkspace
    investigation: Investigation
    session: Session
    evidence_store: EvidenceStore
    retriever: Retriever
    reasoning_engine: ReasoningEngine


def _ensure_valid(result: ValidationResult, label: str) -> None:
    if not result.valid:
        message = (
            "; ".join(issue.message for issue in result.issues)
            if result.issues
            else "validation failed"
        )
        raise SherlockValidationError(f"{label} validation failed: {message}")


def _ensure_workspace(
    application: SherlockApplication, workspace_name: str
) -> tuple[SherlockApplication, SherlockWorkspace]:
    """Return the named workspace, adding it to ``application`` if absent."""
    for workspace in application.workspaces:
        if workspace.workspace_name == workspace_name:
            return application, workspace
    application = _add_workspace(application, workspace_name)
    return application, application.workspaces[-1]


def _workspace_by_id(
    application: SherlockApplication, workspace_id: str
) -> SherlockWorkspace:
    for workspace in application.workspaces:
        if workspace.workspace_id == workspace_id:
            return workspace
    raise SherlockValidationError(
        f"workspace {workspace_id!r} is not in the application."
    )


def require_context(
    context: InvestigationContext | None, action: str
) -> InvestigationContext:
    """Return ``context``, raising when it is None.

    ``action`` is the verb phrase used in the error, e.g.
    ``"create a claim on"`` produces
    ``"Cannot create a claim on a None context."`` Every service module
    funnels its None-context guard through here so the messages stay
    uniform without being repeated in a dozen places.
    """
    if context is None:
        raise SherlockValidationError(f"Cannot {action} a None context.")
    return context


def rebuild_context(
    context: InvestigationContext, application: SherlockApplication
) -> InvestigationContext:
    """Return ``context`` with its application and workspace rebuilt.

    Used after a lifecycle mutation produces a new ``application``: the
    ERIE-backed handles (investigation, session, store, retriever,
    reasoning engine) are carried over untouched.
    """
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


def evidence_canonical_id(evidence: Evidence) -> str:
    """Return the canonical ERIE evidence identity for an :class:`Evidence`.

    The identity is content-derived (``canonical_`` id); it never depends on
    timestamps, storage, or the evidence's provenance reference.
    """
    return cast(str, _evidence_canonical_id(evidence.content))


def find_evidence_in_store(
    evidence_store: EvidenceStore, evidence_id: str
) -> Evidence | None:
    """Return the stored :class:`Evidence` whose canonical identity matches.

    The store is authoritative; the identity of each record is recomputed from
    its content and compared to ``evidence_id``. Returns None when absent.
    """
    for evidence in evidence_store.find(""):
        if evidence_canonical_id(evidence) == evidence_id:
            return evidence
    return None


def validate_investigation_context(
    context: InvestigationContext | None,
) -> ValidationResult:
    """Validate a complete investigation context without raising.

    Checks the Sherlock application and workspace, the ERIE investigation and
    session, and the relationships between them. Never silently repairs.
    """
    if context is None:
        return ValidationResult.fail(
            ValidationIssue(
                "missing_context", "InvestigationContext must not be null."
            )
        )

    issues: list[ValidationIssue] = []

    application_result = validate_sherlock_application(context.application)
    for issue in application_result.issues:
        issues.append(issue)

    workspace_result = validate_sherlock_workspace(context.workspace)
    for issue in workspace_result.issues:
        issues.append(issue)

    if not any(
        workspace.workspace_id == context.workspace.workspace_id
        for workspace in context.application.workspaces
    ):
        issues.append(
            ValidationIssue(
                "workspace_not_in_application",
                "The context workspace must belong to the context application.",
            )
        )

    investigation_result = _validate_investigation(context.investigation)
    for issue in investigation_result.issues:
        issues.append(issue)

    session_result = _validate_session(context.session)
    for issue in session_result.issues:
        issues.append(issue)

    if context.investigation.canonical_id not in context.workspace.investigation_ids:
        issues.append(
            ValidationIssue(
                "investigation_not_referenced",
                "The workspace must reference the context investigation id.",
            )
        )

    if context.session.state == SessionState.ACTIVE:
        if context.workspace.active_session_id != context.session.session_id:
            issues.append(
                ValidationIssue(
                    "active_session_not_referenced",
                    "The workspace active session must reference the context session.",
                )
            )
    else:
        if context.workspace.active_session_id:
            issues.append(
                ValidationIssue(
                    "active_session_not_cleared",
                    "A closed investigation must not reference an active session.",
                )
            )

    if context.session.investigation_canonical_id != context.investigation.canonical_id:
        issues.append(
            ValidationIssue(
                "session_investigation_mismatch",
                "The session must belong to the context investigation.",
            )
        )

    expected_session_id = _canonical_session_id(
        context.investigation.investigation_id,
        schema_version=context.session.schema_version,
    )
    if context.session.session_id != expected_session_id:
        issues.append(
            ValidationIssue(
                "session_id_mismatch",
                "The session id must match the deterministic identity for its investigation.",
            )
        )

    for evidence_id in context.workspace.evidence_ids:
        if find_evidence_in_store(context.evidence_store, evidence_id) is None:
            issues.append(
                ValidationIssue(
                    "evidence_missing_from_store",
                    f"Evidence reference {evidence_id!r} is not present in the "
                    "ERIE Evidence Store.",
                )
            )

    for source in context.workspace.sources:
        for evidence_id in source.evidence_ids:
            if find_evidence_in_store(context.evidence_store, evidence_id) is None:
                issues.append(
                    ValidationIssue(
                        "source_evidence_missing_from_store",
                        f"Source {source.source_name!r} references evidence "
                        f"{evidence_id!r} that is not present in the ERIE "
                        "Evidence Store.",
                    )
                )

    for finding in context.workspace.findings:
        for evidence_id in finding.evidence_ids:
            if find_evidence_in_store(context.evidence_store, evidence_id) is None:
                issues.append(
                    ValidationIssue(
                        "finding_evidence_missing_from_store",
                        f"Finding {finding.finding_id!r} references evidence "
                        f"{evidence_id!r} that is not present in the ERIE "
                        "Evidence Store.",
                    )
                )

    for claim in context.workspace.claims:
        for evidence_id in claim.evidence_ids:
            if find_evidence_in_store(context.evidence_store, evidence_id) is None:
                issues.append(
                    ValidationIssue(
                        "claim_evidence_missing_from_store",
                        f"Claim {claim.claim_id!r} references evidence "
                        f"{evidence_id!r} that is not present in the ERIE "
                        "Evidence Store.",
                    )
                )

    for relationship in context.workspace.relationships:
        if (
            relationship.source.kind.value == "evidence"
            and find_evidence_in_store(
                context.evidence_store, relationship.source.reference
            )
            is None
        ):
            issues.append(
                ValidationIssue(
                    "relationship_evidence_missing_from_store",
                    f"Relationship {relationship.relationship_id!r} source "
                    f"references evidence {relationship.source.reference!r} that "
                    "is not present in the ERIE Evidence Store.",
                )
            )
        if (
            relationship.target.kind.value == "evidence"
            and find_evidence_in_store(
                context.evidence_store, relationship.target.reference
            )
            is None
        ):
            issues.append(
                ValidationIssue(
                    "relationship_evidence_missing_from_store",
                    f"Relationship {relationship.relationship_id!r} target "
                    f"references evidence {relationship.target.reference!r} that "
                    "is not present in the ERIE Evidence Store.",
                )
            )

    for collection in context.workspace.collections:
        for member in collection.members:
            if (
                member.kind.value == "evidence"
                and find_evidence_in_store(
                    context.evidence_store, member.reference
                )
                is None
            ):
                issues.append(
                    ValidationIssue(
                        "collection_evidence_missing_from_store",
                        f"Collection {collection.collection_id!r} references "
                        f"evidence {member.reference!r} that is not present in "
                        "the ERIE Evidence Store.",
                    )
                )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def open_investigation(
    binding: SherlockBinding,
    workspace_name: str,
    investigation_name: str,
    *,
    schema_version: int = 1,
) -> InvestigationContext:
    """Open an investigation context in a running Sherlock binding.

    Creates a real ERIE investigation and an active ERIE session, associates
    them with the named Sherlock workspace, and validates the complete context.

    Raises :class:`SherlockValidationError` when the binding is not running or
    any part of the resulting context fails validation.
    """
    if binding is None:
        raise SherlockValidationError(
            "An investigation requires a running Sherlock binding."
        )
    if not is_running(binding):
        raise SherlockValidationError(
            "The binding must be started before opening an investigation."
        )
    if not investigation_name or not str(investigation_name).strip():
        raise SherlockValidationError(
            "An investigation requires an investigation name."
        )

    application, workspace = _ensure_workspace(binding.application, workspace_name)

    investigation = _create_investigation(
        investigation_name, schema_version=schema_version
    )
    _ensure_valid(_validate_investigation(investigation), "ERIE investigation")

    session = _create_session(investigation, schema_version=schema_version)
    session = _session_change_state(session, SessionState.ACTIVE)
    _ensure_valid(_validate_session(session), "ERIE session")

    application = _attach_investigation(
        application,
        workspace_id=workspace.workspace_id,
        investigation_id=investigation.canonical_id,
        session_id=session.session_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=workspace.workspace_id,
        event_type=TimelineEventType.INVESTIGATION_OPENED,
        investigation_id=investigation.canonical_id,
    )
    workspace = _workspace_by_id(application, workspace.workspace_id)

    context = InvestigationContext(
        application=application,
        workspace=workspace,
        investigation=investigation,
        session=session,
        evidence_store=binding.evidence_store,
        retriever=binding.retriever,
        reasoning_engine=binding.reasoning_engine,
    )

    result = validate_investigation_context(context)
    if not result.valid:
        _ensure_valid(result, "investigation context")
    return context


def close_investigation(
    context: InvestigationContext | None,
    *,
    schema_version: int = 1,
) -> InvestigationContext:
    """Close an investigation context, returning a new closed context.

    Completes the ERIE session through ERIE's own lifecycle and clears the
    workspace's active session through a Sherlock lifecycle operation. Historical
    investigation identities are preserved. Idempotent on an already-closed
    context.
    """
    context = require_context(context, "close")
    if context.session.state == SessionState.COMPLETED:
        return context

    session = _session_change_state(context.session, SessionState.COMPLETED)
    _ensure_valid(_validate_session(session), "ERIE session")

    application = _clear_active_session(
        context.application,
        workspace_id=context.workspace.workspace_id,
    )
    application = _append_timeline_event(
        application,
        workspace_id=context.workspace.workspace_id,
        event_type=TimelineEventType.INVESTIGATION_CLOSED,
        investigation_id=context.investigation.canonical_id,
    )
    workspace = _workspace_by_id(application, context.workspace.workspace_id)

    closed = InvestigationContext(
        application=application,
        workspace=workspace,
        investigation=context.investigation,
        session=session,
        evidence_store=context.evidence_store,
        retriever=context.retriever,
        reasoning_engine=context.reasoning_engine,
    )

    result = validate_investigation_context(closed)
    if not result.valid:
        _ensure_valid(result, "closed investigation context")
    return closed


def inspect_investigation(context: InvestigationContext | None) -> str:
    """Return a concise one-line status summary of an investigation context."""
    context = require_context(context, "inspect")

    from sherlock.manifest import build_manifest

    manifest = build_manifest(context)
    integrity = "valid" if manifest.integrity else "inconsistent"
    return (
        f"investigation {context.investigation.canonical_id!r} "
        f"session {context.session.session_id!r} "
        f"[{context.session.state.value}] "
        f"workspace {context.workspace.workspace_name!r} "
        f"with {len(context.workspace.sources)} source(s), "
        f"{manifest.evidence_count} manifest entry/ies (integrity {integrity}), "
        f"{len(context.workspace.timeline_events)} timeline event(s), "
        f"{len(context.workspace.findings)} finding(s), "
        f"{len(context.workspace.claims)} claim(s), "
        f"{len(context.workspace.relationships)} relationship(s), "
        f"{len(context.workspace.collections)} collection(s) "
        f"application {context.application.application_id!r}."
    )
