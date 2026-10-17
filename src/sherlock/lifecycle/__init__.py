"""Sherlock-domain lifecycle operations.

Pure functions: they never mutate. Each operation returns a new immutable
object and validates its result. No I/O, no storage, no LLMs, no dependency
injection, no service locators, no provider invocation.

This is a package: operations live in per-entity submodules and are
re-exported here, so ``from sherlock.lifecycle import add_claim`` keeps
working exactly as before.
"""

from __future__ import annotations

from ._core import (
    add_evidence_reference,
    add_workspace,
    attach_investigation,
    clear_active_session,
    create_application,
    create_identity,
    remove_evidence_reference,
    remove_workspace,
)
from .claims import (
    add_claim,
    attach_claim_evidence,
    attach_claim_source,
    attach_claim_to_finding,
    change_claim_status,
    detach_claim_evidence,
    detach_claim_from_finding,
    detach_claim_source,
    update_claim_statement,
)
from .collections import (
    add_collection,
    add_collection_member,
    change_collection_status,
    remove_collection_member,
    rename_collection,
    update_collection_description,
)
from .configuration import (
    change_configuration,
    derive_summary,
    update_profile,
    validate,
)
from .findings import (
    add_finding,
    attach_finding_evidence,
    attach_finding_source,
    change_finding_status,
    detach_finding_evidence,
    detach_finding_source,
    update_finding_statement,
)
from .relationships import (
    add_relationship,
    change_relationship_status,
    update_relationship_notes,
)
from .sources import (
    add_source,
    attach_source_evidence,
    detach_source_evidence,
    rename_source,
)
from .timeline import (
    append_timeline_event,
)

__all__ = [
    "create_application",
    "create_identity",
    "add_workspace",
    "remove_workspace",
    "attach_investigation",
    "clear_active_session",
    "add_evidence_reference",
    "remove_evidence_reference",
    "add_source",
    "rename_source",
    "attach_source_evidence",
    "detach_source_evidence",
    "append_timeline_event",
    "add_finding",
    "update_finding_statement",
    "attach_finding_evidence",
    "detach_finding_evidence",
    "attach_finding_source",
    "detach_finding_source",
    "change_finding_status",
    "attach_claim_to_finding",
    "detach_claim_from_finding",
    "add_claim",
    "update_claim_statement",
    "attach_claim_evidence",
    "detach_claim_evidence",
    "attach_claim_source",
    "detach_claim_source",
    "change_claim_status",
    "add_relationship",
    "update_relationship_notes",
    "change_relationship_status",
    "add_collection",
    "rename_collection",
    "update_collection_description",
    "add_collection_member",
    "remove_collection_member",
    "change_collection_status",
    "change_configuration",
    "update_profile",
    "derive_summary",
    "validate",
]
