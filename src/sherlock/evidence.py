"""Sherlock evidence workspace service.

The application-layer boundary between Sherlock and ERIE for evidence
management. Sherlock maintains a validated collection of canonical ERIE
evidence references inside an investigation context. It never copies or
redefines ERIE's Evidence model — it stores references only.

ERIE owns evidence semantics. Sherlock owns how investigators organize and
interact with that evidence.

All operations are pure and immutable; each returns a new
:class:`InvestigationContext`.
"""

from __future__ import annotations

from sherlock.exceptions import SherlockValidationError
from sherlock.investigation import (
    InvestigationContext,
    _workspace_by_id,
)
from sherlock.lifecycle import (
    add_evidence_reference as _add_evidence_reference,
)
from sherlock.lifecycle import (
    remove_evidence_reference as _remove_evidence_reference,
)
from sherlock.models import SherlockApplication
from sherlock.validation import is_evidence_id

__all__ = [
    "attach_evidence",
    "detach_evidence",
    "list_evidence",
    "inspect_evidence",
    "evidence_count",
]


def _rebuilt_context(
    context: InvestigationContext, application: SherlockApplication
) -> InvestigationContext:
    """Return ``context`` with its application and workspace rebuilt."""
    workspace = _workspace_by_id(application, context.workspace.workspace_id)
    return InvestigationContext(
        application=application,
        workspace=workspace,
        investigation=context.investigation,
        session=context.session,
    )


def attach_evidence(
    context: InvestigationContext | None,
    evidence_id: str,
) -> InvestigationContext:
    """Attach a canonical ERIE evidence reference to the context's workspace.

    Returns a new :class:`InvestigationContext`. Rejects invalid evidence
    identities and is idempotent for an already-attached reference.

    Raises :class:`SherlockValidationError` for an invalid evidence identity.
    """
    if context is None:
        raise SherlockValidationError("Cannot attach evidence to a None context.")
    if not is_evidence_id(evidence_id):
        raise SherlockValidationError(
            "evidence_id must be a canonical ERIE evidence identity "
            "(an 'artifact_' or 'canonical_' id)."
        )

    application = _add_evidence_reference(
        context.application,
        workspace_id=context.workspace.workspace_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def detach_evidence(
    context: InvestigationContext | None,
    evidence_id: str,
) -> InvestigationContext:
    """Detach an evidence reference from the context's workspace.

    Returns a new :class:`InvestigationContext`. Idempotent for an absent
    reference.
    """
    if context is None:
        raise SherlockValidationError("Cannot detach evidence from a None context.")

    application = _remove_evidence_reference(
        context.application,
        workspace_id=context.workspace.workspace_id,
        evidence_id=evidence_id,
    )
    return _rebuilt_context(context, application)


def list_evidence(context: InvestigationContext | None) -> tuple[str, ...]:
    """Return the canonical ERIE evidence references in the context's workspace."""
    if context is None:
        raise SherlockValidationError("Cannot list evidence of a None context.")
    return context.workspace.evidence_ids


def evidence_count(context: InvestigationContext | None) -> int:
    """Return the number of evidence references in the context's workspace."""
    if context is None:
        raise SherlockValidationError("Cannot count evidence of a None context.")
    return len(context.workspace.evidence_ids)


def inspect_evidence(context: InvestigationContext | None) -> str:
    """Return a concise one-line status summary of the evidence workspace."""
    if context is None:
        raise SherlockValidationError("Cannot inspect evidence of a None context.")
    references = context.workspace.evidence_ids
    if not references:
        return (
            f"workspace {context.workspace.workspace_name!r} holds no evidence "
            "references."
        )
    listing = ", ".join(repr(reference) for reference in references)
    return (
        f"workspace {context.workspace.workspace_name!r} holds "
        f"{len(references)} evidence reference(s): {listing}."
    )
