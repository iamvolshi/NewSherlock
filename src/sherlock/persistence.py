"""Sherlock durable persistence operations.

Sherlock persists Sherlock state; ERIE persists ERIE state. This module
provides the explicit ``save`` and ``load`` operations for a Sherlock
investigation across a genuine process boundary. Sherlock-owned state is
persisted through the :class:`SherlockRepository`; ERIE-owned evidence is
recovered through ERIE's durable ``FileEvidenceStore``; and the ERIE
investigation/session context is recovered through ERIE's public lifecycle,
preserving the exact identities Sherlock references.
"""

from __future__ import annotations

from typing import Any, Protocol

from erie.api.evidence import EvidenceStore
from erie.api.intelligence import ReasoningEngine
from erie.api.retrieval import Retriever
from erie.investigation import (
    create_investigation as _create_investigation,
)
from erie.investigation.models import Investigation
from erie.session import (
    change_state as _session_change_state,
)
from erie.session import (
    create_session as _create_session,
)
from erie.session.models import Session, SessionState

from sherlock.contracts import SherlockRepository
from sherlock.exceptions import SherlockValidationError
from sherlock.investigation import (
    InvestigationContext,
    require_context,
    validate_investigation_context,
)
from sherlock.manifest import (
    validate_manifest,
)
from sherlock.models import SherlockApplication, SherlockWorkspace
from sherlock.repository import SherlockRepositoryError
from sherlock.timeline import (
    validate_timeline,
)

__all__ = [
    "load",
    "save",
]


class PersistenceRepository(SherlockRepository, Protocol):
    """A Sherlock repository that also persists an ERIE recovery envelope.

    Extends the ``SherlockRepository`` port with the concrete recovery behavior
    required to reconnect ERIE investigation/session context across restart.
    """

    def store_recovery(
        self, application_id: str, recovery: dict[str, Any]
    ) -> None: ...

    def get_recovery(self, application_id: str) -> dict[str, Any] | None: ...


def save(
    context: InvestigationContext | None, repository: PersistenceRepository
) -> None:
    """Save a Sherlock investigation context through a Sherlock repository.

    Validates the complete investigation context (application, workspace,
    manifest, timeline, and every canonical evidence reference against the
    active ERIE EvidenceStore), then persists Sherlock-owned state plus a small
    ERIE recovery envelope. Never writes invalid state.

    Raises :class:`SherlockValidationError` when the context is invalid and
    :class:`SherlockRepositoryError` when persistence fails.
    """
    context = require_context(context, "save")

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

    application_id = context.application.application_id
    repository.upsert_application(context.application)
    repository.store_recovery(
        application_id,
        {
            "investigation_name": context.investigation.investigation_id,
            "investigation_canonical_id": context.investigation.canonical_id,
            "session_id": context.session.session_id,
        },
    )


def load(
    application_id: str,
    *,
    repository: PersistenceRepository,
    evidence_store: EvidenceStore,
    retriever: Retriever,
    reasoning_engine: ReasoningEngine,
    workspace_name: str | None = None,
) -> InvestigationContext:
    """Load and reconstruct a Sherlock investigation context.

    Reads the persisted Sherlock application, reconnects the durable ERIE
    EvidenceStore, recovers the ERIE investigation/session through ERIE's
    public lifecycle while verifying the exact persisted identities, and
    validates the complete reconstructed context.

    Raises :class:`SherlockValidationError` for unknown workspaces, invalid
    persisted state, unrecoverable ERIE state, or missing ERIE evidence.
    """
    application = repository.get_application(application_id)
    if application is None:
        raise SherlockValidationError(
            f"persisted workspace {application_id!r} is unknown."
        )
    recovery = repository.get_recovery(application_id)
    if not recovery or not isinstance(recovery, dict):
        raise SherlockRepositoryError(
            f"persisted workspace {application_id!r} is missing its ERIE "
            "recovery envelope."
        )

    workspace = _select_workspace(application, workspace_name)
    investigation = _recover_investigation(recovery)
    session = _recover_session(recovery, investigation, workspace)

    context = InvestigationContext(
        application=application,
        workspace=workspace,
        investigation=investigation,
        session=session,
        evidence_store=evidence_store,
        retriever=retriever,
        reasoning_engine=reasoning_engine,
    )

    result = validate_investigation_context(context)
    if not result.valid:
        message = (
            "; ".join(issue.message for issue in result.issues)
            if result.issues
            else "validation failed"
        )
        raise SherlockValidationError(
            f"reconstructed investigation context is invalid: {message}"
        )
    return context


def _select_workspace(
    application: SherlockApplication, workspace_name: str | None
) -> SherlockWorkspace:
    if workspace_name:
        for workspace in application.workspaces:
            if workspace.workspace_name == workspace_name:
                return workspace
        raise SherlockValidationError(
            f"workspace {workspace_name!r} is not in the persisted application."
        )
    for workspace in application.workspaces:
        if workspace.active_session_id:
            return workspace
    if application.workspaces:
        return application.workspaces[0]
    raise SherlockValidationError(
        "the persisted application has no workspace to recover."
    )


def _recover_investigation(recovery: dict[str, object]) -> Investigation:
    investigation_name = recovery.get("investigation_name")
    expected_canonical = recovery.get("investigation_canonical_id")
    if not isinstance(investigation_name, str) or not investigation_name:
        raise SherlockRepositoryError(
            "recovery envelope is missing a valid investigation_name."
        )
    if not isinstance(expected_canonical, str) or not expected_canonical:
        raise SherlockRepositoryError(
            "recovery envelope is missing a valid investigation_canonical_id."
        )

    investigation = _create_investigation(investigation_name)
    if investigation.canonical_id != expected_canonical:
        raise SherlockRepositoryError(
            "recovered ERIE investigation does not match the persisted identity "
            f"{expected_canonical!r}."
        )
    return investigation


def _recover_session(
    recovery: dict[str, object],
    investigation: Investigation,
    workspace: SherlockWorkspace,
) -> Session:
    expected_session_id = recovery.get("session_id")
    if not isinstance(expected_session_id, str) or not expected_session_id:
        raise SherlockRepositoryError(
            "recovery envelope is missing a valid session_id."
        )

    session = _create_session(investigation)
    if session.session_id != expected_session_id:
        raise SherlockRepositoryError(
            "recovered ERIE session does not match the persisted identity "
            f"{expected_session_id!r}."
        )

    if workspace.active_session_id:
        if workspace.active_session_id != session.session_id:
            raise SherlockRepositoryError(
                "recovered ERIE session does not match the workspace active "
                "session."
            )
        return _session_change_state(session, SessionState.ACTIVE)
    # A closed case carries no active session: the ERIE session is freshly
    # reconstructed in the CREATED state, which cannot leap directly to the
    # terminal COMPLETED state (only created -> active is valid), so replay
    # through ACTIVE to match ERIE's own recovery semantics.
    active = _session_change_state(session, SessionState.ACTIVE)
    return _session_change_state(active, SessionState.COMPLETED)
