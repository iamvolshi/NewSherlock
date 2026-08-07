"""Deterministic Sherlock application identity.

ERIE-authoritative identity strategy — Sherlock identities are derived from
names and application ids + schema version, never from execution state:

  - ``sherlock_id = "sherlock_" + sha256(application_name + "|" + schema_version)[:16]``
  - ``workspace_id = "workspace_" + sha256(workspace_name + "|" + application_id)[:16]``
  - ``profile_id = "profile_" + sha256(application_id + "|" + schema_version)[:16]``

No UUIDs, no execution timestamps, no runtime state, no randomness participate
in identity. Results are reproducible from identical inputs.
"""

from __future__ import annotations

import hashlib

from sherlock.exceptions import SherlockValidationError
from sherlock.models import SherlockIdentity

__all__ = [
    "IDENTITY_HASH_LENGTH",
    "SHERLOCK_PREFIX",
    "WORKSPACE_PREFIX",
    "PROFILE_PREFIX",
    "SOURCE_PREFIX",
    "FINDING_PREFIX",
    "CLAIM_PREFIX",
    "RELATIONSHIP_PREFIX",
    "COLLECTION_PREFIX",
    "TIMELINE_EVENT_PREFIX",
    "SEPARATOR",
    "SCHEMA_VERSION",
    "canonical_sherlock_id",
    "canonical_workspace_id",
    "canonical_profile_id",
    "canonical_source_id",
    "canonical_finding_id",
    "canonical_claim_id",
    "canonical_relationship_id",
    "canonical_collection_id",
    "canonical_event_id",
    "sherlock_identity",
    "is_sherlock_id",
    "is_workspace_id",
    "is_profile_id",
    "is_source_id",
    "is_finding_id",
    "is_claim_id",
    "is_relationship_id",
    "is_collection_id",
    "is_timeline_event_id",
    "normalize_application_name",
    "SherlockIdentity",
]

IDENTITY_HASH_LENGTH = 16
SHERLOCK_PREFIX = "sherlock_"
WORKSPACE_PREFIX = "workspace_"
PROFILE_PREFIX = "profile_"
SOURCE_PREFIX = "evidence_source_"
FINDING_PREFIX = "finding_"
CLAIM_PREFIX = "claim_"
RELATIONSHIP_PREFIX = "relationship_"
COLLECTION_PREFIX = "collection_"
TIMELINE_EVENT_PREFIX = "timeline_event_"
SCHEMA_VERSION = 1
SEPARATOR = "|"


def _sha256_hex(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _truncate(digest: str, length: int = IDENTITY_HASH_LENGTH) -> str:
    return digest[:length]


def is_sherlock_id(sid: str | None) -> bool:
    """True if ``sid`` looks like a Sherlock application id (``sherlock_``)."""
    return bool(sid) and isinstance(sid, str) and sid.startswith(SHERLOCK_PREFIX)


def is_workspace_id(wid: str | None) -> bool:
    """True if ``wid`` looks like a workspace id (``workspace_``)."""
    return bool(wid) and isinstance(wid, str) and wid.startswith(WORKSPACE_PREFIX)


def is_profile_id(pid: str | None) -> bool:
    """True if ``pid`` looks like a profile id (``profile_``)."""
    return bool(pid) and isinstance(pid, str) and pid.startswith(PROFILE_PREFIX)


def is_source_id(sid: str | None) -> bool:
    """True if ``sid`` looks like a source id (``evidence_source_``)."""
    return bool(sid) and isinstance(sid, str) and sid.startswith(SOURCE_PREFIX)


def is_timeline_event_id(eid: str | None) -> bool:
    """True if ``eid`` looks like a timeline event id (``timeline_event_``)."""
    return bool(eid) and isinstance(eid, str) and eid.startswith(TIMELINE_EVENT_PREFIX)


def is_finding_id(fid: str | None) -> bool:
    """True if ``fid`` looks like a finding id (``finding_``)."""
    return bool(fid) and isinstance(fid, str) and fid.startswith(FINDING_PREFIX)


def is_claim_id(cid: str | None) -> bool:
    """True if ``cid`` looks like a claim id (``claim_``)."""
    return bool(cid) and isinstance(cid, str) and cid.startswith(CLAIM_PREFIX)


def is_relationship_id(rid: str | None) -> bool:
    """True if ``rid`` looks like a relationship id (``relationship_``)."""
    return bool(rid) and isinstance(rid, str) and rid.startswith(RELATIONSHIP_PREFIX)


def is_collection_id(cid: str | None) -> bool:
    """True if ``cid`` looks like a collection id (``collection_``)."""
    return bool(cid) and isinstance(cid, str) and cid.startswith(COLLECTION_PREFIX)


def normalize_application_name(application_name: str | None) -> str:
    """Normalize an application name for identity derivation."""
    if not application_name:
        return ""
    return str(application_name).strip()


def canonical_sherlock_id(
    application_name: str,
    *,
    schema_version: int = SCHEMA_VERSION,
) -> str:
    """Deterministic Sherlock application id from name + schema version."""
    normalized_name = normalize_application_name(application_name)

    if not normalized_name:
        raise SherlockValidationError(
            "Application name is required for sherlock_id derivation."
        )

    payload = f"{normalized_name}{SEPARATOR}{schema_version}"
    return f"{SHERLOCK_PREFIX}{_truncate(_sha256_hex(payload))}"


def canonical_workspace_id(workspace_name: str, application_id: str) -> str:
    """Deterministic workspace id from workspace name + application id."""
    normalized_name = normalize_application_name(workspace_name)

    if not normalized_name:
        raise SherlockValidationError(
            "Workspace name is required for workspace_id derivation."
        )
    if not is_sherlock_id(application_id):
        raise SherlockValidationError(
            "Workspace identity requires a 'sherlock_' application id."
        )

    payload = f"{normalized_name}{SEPARATOR}{application_id}"
    return f"{WORKSPACE_PREFIX}{_truncate(_sha256_hex(payload))}"


def canonical_profile_id(
    application_id: str,
    *,
    schema_version: int = SCHEMA_VERSION,
) -> str:
    """Deterministic profile id from application id + schema version."""
    if not is_sherlock_id(application_id):
        raise SherlockValidationError(
            "Profile identity requires a 'sherlock_' application id."
        )

    payload = f"{application_id}{SEPARATOR}{schema_version}"
    return f"{PROFILE_PREFIX}{_truncate(_sha256_hex(payload))}"


def canonical_source_id(source_name: str, workspace_id: str) -> str:
    """Deterministic source id from source name + workspace id.

    The id is immutable: renaming a source changes its ``source_name`` but
    never its identity.
    """
    normalized_name = normalize_application_name(source_name)

    if not normalized_name:
        raise SherlockValidationError(
            "Source name is required for source_id derivation."
        )
    if not is_workspace_id(workspace_id):
        raise SherlockValidationError(
            "Source identity requires a 'workspace_' workspace id."
        )

    payload = f"{normalized_name}{SEPARATOR}{workspace_id}"
    return f"{SOURCE_PREFIX}{_truncate(_sha256_hex(payload))}"


def canonical_event_id(
    sequence: int,
    event_type: str,
    investigation_id: str,
) -> str:
    """Deterministic timeline event id from sequence + type + investigation.

    Sequence numbers are assigned monotonically by Sherlock, so the identity is
    deterministic and unique within a workspace timeline.
    """
    payload = f"{sequence}{SEPARATOR}{event_type}{SEPARATOR}{investigation_id}"
    return f"{TIMELINE_EVENT_PREFIX}{_truncate(_sha256_hex(payload))}"


def canonical_finding_id(statement: str, workspace_id: str) -> str:
    """Deterministic finding id from statement + workspace id.

    The id is immutable: updating a finding's statement changes the statement,
    never its identity.
    """
    normalized = normalize_application_name(statement)

    if not normalized:
        raise SherlockValidationError(
            "A statement is required for finding_id derivation."
        )
    if not is_workspace_id(workspace_id):
        raise SherlockValidationError(
            "Finding identity requires a 'workspace_' workspace id."
        )

    payload = f"{normalized}{SEPARATOR}{workspace_id}"
    return f"{FINDING_PREFIX}{_truncate(_sha256_hex(payload))}"


def canonical_claim_id(statement: str, workspace_id: str) -> str:
    """Deterministic claim id from statement + workspace id.

    The id is immutable: updating a claim's statement changes the statement,
    never its identity.
    """
    normalized = normalize_application_name(statement)

    if not normalized:
        raise SherlockValidationError(
            "A statement is required for claim_id derivation."
        )
    if not is_workspace_id(workspace_id):
        raise SherlockValidationError(
            "Claim identity requires a 'workspace_' workspace id."
        )

    payload = f"{normalized}{SEPARATOR}{workspace_id}"
    return f"{CLAIM_PREFIX}{_truncate(_sha256_hex(payload))}"


def canonical_relationship_id(
    relationship_type: str,
    source_kind: str,
    source_reference: str,
    target_kind: str,
    target_reference: str,
    workspace_id: str,
) -> str:
    """Deterministic relationship id from type + endpoints + workspace.

    The id is a function of the relationship content (type and endpoints), so
    identical relationships resolve to one identity and are rejected as
    duplicates.
    """
    payload = (
        f"{relationship_type}{SEPARATOR}{source_kind}{SEPARATOR}{source_reference}"
        f"{SEPARATOR}{target_kind}{SEPARATOR}{target_reference}"
        f"{SEPARATOR}{workspace_id}"
    )
    return f"{RELATIONSHIP_PREFIX}{_truncate(_sha256_hex(payload))}"


def canonical_collection_id(name: str, workspace_id: str) -> str:
    """Deterministic collection id from name + workspace id.

    The id is immutable: renaming a collection changes its ``name``, never its
    identity.
    """
    normalized = normalize_application_name(name)

    if not normalized:
        raise SherlockValidationError(
            "A name is required for collection_id derivation."
        )
    if not is_workspace_id(workspace_id):
        raise SherlockValidationError(
            "Collection identity requires a 'workspace_' workspace id."
        )

    payload = f"{normalized}{SEPARATOR}{workspace_id}"
    return f"{COLLECTION_PREFIX}{_truncate(_sha256_hex(payload))}"


def sherlock_identity(
    application_name: str,
    *,
    schema_version: int = SCHEMA_VERSION,
) -> SherlockIdentity:
    """Compute the deterministic identity bundle for a Sherlock application."""
    return SherlockIdentity(
        application_id=canonical_sherlock_id(
            application_name,
            schema_version=schema_version,
        ),
        application_name=normalize_application_name(application_name),
    )
