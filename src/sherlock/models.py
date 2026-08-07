"""Sherlock-domain models.

Sherlock is the first ERIE application: a canonical investigative application
built on the frozen ERIE Engine v1.0, Runtime v1.0, and Platform v1.0. Sherlock
consumes them — it never modifies them.

Sherlock owns application semantics only. A :class:`SherlockApplication`
references a Platform, an Application Host, and an Application Runtime by id,
and owns descriptive configuration, workspaces, and a capability profile.
Sherlock never owns Engine objects, never owns Runtime objects, and never
executes anything.

All models are frozen dataclasses with ``__post_init__`` bounds checking.
Identity never depends on UUIDs, timestamps, runtime state, or randomness.
Configuration, workspaces, and profiles are descriptive only — they never
perform configuration, never instantiate services, and never invoke the
Platform or the Runtime.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


@dataclass(frozen=True)
class SherlockConfiguration:
    """Descriptive application configuration.

    Configuration is descriptive only — it never configures services.
    """

    default_workspace: str = ""
    enabled_modules: tuple[str, ...] = ()
    enabled_specialists: tuple[str, ...] = ()
    default_strategy: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SherlockSource:
    """One investigator-facing evidence source.

    A source is an application organization mechanism only — it is neither
    storage nor evidence. It groups canonical ERIE evidence identities into a
    logical origin for the investigator. ERIE remains the authoritative owner
    of evidence and evidence semantics.

    ``source_id`` is deterministic and immutable; renaming a source changes its
    ``source_name`` but never its identity.
    """

    source_id: str
    source_name: str
    source_type: str = ""
    evidence_ids: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.source_id or not str(self.source_id).strip():
            raise ValueError("SherlockSource.source_id is required.")
        if not self.source_name or not str(self.source_name).strip():
            raise ValueError("SherlockSource.source_name is required.")


@dataclass(frozen=True)
class SherlockWorkspace:
    """One investigative workspace.

    Workspaces own references only — no investigation copies.
    """

    workspace_id: str
    workspace_name: str
    investigation_ids: tuple[str, ...] = ()
    active_session_id: str = ""
    evidence_ids: tuple[str, ...] = ()
    sources: tuple[SherlockSource, ...] = ()
    active_source_id: str = ""
    findings: tuple[SherlockFinding, ...] = ()
    claims: tuple[SherlockClaim, ...] = ()
    relationships: tuple[SherlockRelationship, ...] = ()
    collections: tuple[SherlockCollection, ...] = ()
    timeline_events: tuple[TimelineEvent, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.workspace_id or not str(self.workspace_id).strip():
            raise ValueError("SherlockWorkspace.workspace_id is required.")
        if not self.workspace_name or not str(self.workspace_name).strip():
            raise ValueError("SherlockWorkspace.workspace_name is required.")


@dataclass(frozen=True)
class SherlockProfile:
    """Sherlock capabilities: references Capability and Objective ids only."""

    profile_id: str
    supported_capabilities: tuple[str, ...] = ()
    supported_objectives: tuple[str, ...] = ()
    supported_workflows: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.profile_id or not str(self.profile_id).strip():
            raise ValueError("SherlockProfile.profile_id is required.")


@dataclass(frozen=True)
class SherlockSummary:
    """Immutable, derived summary of a Sherlock application."""

    application_id: str = ""
    workspace_count: int = 0
    investigation_count: int = 0
    active_session_count: int = 0
    enabled_module_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in (
            "workspace_count",
            "investigation_count",
            "active_session_count",
            "enabled_module_count",
        ):
            val = getattr(self, name)
            if val < 0:
                raise ValueError(
                    f"SherlockSummary.{name} must be non-negative, got {val}."
                )


class TimelineEventType(StrEnum):
    """Investigator-visible application events recorded on the timeline.

    The timeline records actions Sherlock performs; it never infers events.
    """

    INVESTIGATION_OPENED = "investigation_opened"
    INVESTIGATION_CLOSED = "investigation_closed"
    SOURCE_CREATED = "source_created"
    SOURCE_RENAMED = "source_renamed"
    EVIDENCE_REGISTERED = "evidence_registered"
    EVIDENCE_ATTACHED = "evidence_attached"
    EVIDENCE_DETACHED = "evidence_detached"
    FILE_REGISTERED = "file_registered"
    FINDING_CREATED = "finding_created"
    FINDING_UPDATED = "finding_updated"
    FINDING_EVIDENCE_ATTACHED = "finding_evidence_attached"
    FINDING_EVIDENCE_DETACHED = "finding_evidence_detached"
    FINDING_SOURCE_ATTACHED = "finding_source_attached"
    FINDING_SOURCE_DETACHED = "finding_source_detached"
    FINDING_CLOSED = "finding_closed"
    CLAIM_CREATED = "claim_created"
    CLAIM_UPDATED = "claim_updated"
    CLAIM_EVIDENCE_ATTACHED = "claim_evidence_attached"
    CLAIM_EVIDENCE_DETACHED = "claim_evidence_detached"
    CLAIM_SOURCE_ATTACHED = "claim_source_attached"
    CLAIM_SOURCE_DETACHED = "claim_source_detached"
    CLAIM_ATTACHED_TO_FINDING = "claim_attached_to_finding"
    CLAIM_DETACHED_FROM_FINDING = "claim_detached_from_finding"
    CLAIM_CLOSED = "claim_closed"
    RELATIONSHIP_CREATED = "relationship_created"
    RELATIONSHIP_UPDATED = "relationship_updated"
    RELATIONSHIP_CLOSED = "relationship_closed"
    COLLECTION_CREATED = "collection_created"
    COLLECTION_RENAMED = "collection_renamed"
    COLLECTION_DESCRIPTION_UPDATED = "collection_description_updated"
    COLLECTION_MEMBER_ADDED = "collection_member_added"
    COLLECTION_MEMBER_REMOVED = "collection_member_removed"
    COLLECTION_CLOSED = "collection_closed"


class FindingStatus(StrEnum):
    """Investigator lifecycle states for a Finding."""

    DRAFT = "draft"
    ACTIVE = "active"
    CLOSED = "closed"


class CollectionMemberKind(StrEnum):
    """Kinds of objects a collection may organize."""

    CLAIM = "claim"
    FINDING = "finding"
    RELATIONSHIP = "relationship"
    EVIDENCE = "evidence"
    SOURCE = "source"


@dataclass(frozen=True)
class CollectionMember:
    """One collection member: an object kind and a referenced identity.

    Evidence members reference canonical ERIE evidence identities only; other
    members reference Sherlock object identities. Nothing more is stored.
    """

    kind: CollectionMemberKind
    reference: str

    def __post_init__(self) -> None:
        if self.kind not in CollectionMemberKind:
            raise ValueError(f"CollectionMember.kind is invalid: {self.kind!r}.")
        if not self.reference or not str(self.reference).strip():
            raise ValueError("CollectionMember.reference is required.")


class CollectionStatus(StrEnum):
    """Lifecycle states for a Collection."""

    ACTIVE = "active"
    CLOSED = "closed"


@dataclass(frozen=True)
class SherlockCollection:
    """An investigator-owned grouping of investigation objects.

    A Collection is created for organization and workflow; it does not imply
    semantic meaning. It contains references only — never embedded ERIE
    Evidence. The ``collection_id`` is deterministic and immutable.
    """

    collection_id: str
    name: str
    description: str = ""
    members: tuple[CollectionMember, ...] = ()
    status: CollectionStatus = CollectionStatus.ACTIVE
    notes: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.collection_id or not str(self.collection_id).strip():
            raise ValueError("SherlockCollection.collection_id is required.")
        if not self.name or not str(self.name).strip():
            raise ValueError("SherlockCollection.name is required.")


@dataclass(frozen=True)
class RelationshipType(StrEnum):
    """Investigator-defined relationship kinds.

    Extensible by convention: new relationship kinds are added as new members.
    """

    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    RELATED_TO = "related_to"
    DERIVED_FROM = "derived_from"
    REFERENCES = "references"
    SUPERSEDES = "supersedes"


class RelationshipStatus(StrEnum):
    """Lifecycle states for a Relationship."""

    ACTIVE = "active"
    CLOSED = "closed"


class RelationshipEndpointKind(StrEnum):
    """Kinds of objects a relationship endpoint may reference."""

    CLAIM = "claim"
    FINDING = "finding"
    EVIDENCE = "evidence"
    SOURCE = "source"


@dataclass(frozen=True)
class RelationshipEndpoint:
    """One endpoint of a relationship: a kind and an object reference.

    Evidence endpoints reference canonical ERIE evidence identities only; other
    endpoints reference Sherlock object identities. No ERIE objects are embedded.
    """

    kind: RelationshipEndpointKind
    reference: str

    def __post_init__(self) -> None:
        if self.kind not in RelationshipEndpointKind:
            raise ValueError(f"RelationshipEndpoint.kind is invalid: {self.kind!r}.")
        if not self.reference or not str(self.reference).strip():
            raise ValueError("RelationshipEndpoint.reference is required.")


@dataclass(frozen=True)
class SherlockRelationship:
    """An explicit investigator-defined relationship between two objects.

    Sherlock records how things relate; it never infers relationships. Endpoints
    may reference a Claim, Finding, Evidence (canonical identity only), or
    Evidence Source. The ``relationship_id`` is deterministic and immutable.
    """

    relationship_id: str
    relationship_type: RelationshipType
    source: RelationshipEndpoint
    target: RelationshipEndpoint
    status: RelationshipStatus = RelationshipStatus.ACTIVE
    notes: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.relationship_id or not str(self.relationship_id).strip():
            raise ValueError("SherlockRelationship.relationship_id is required.")


class ClaimStatus(StrEnum):
    """Investigator lifecycle states for a Claim."""

    DRAFT = "draft"
    ACTIVE = "active"
    CLOSED = "closed"


@dataclass(frozen=True)
class SherlockClaim:
    """An investigator-owned factual assertion supported by evidence.

    A Claim is a specific factual assertion. Findings reference Claims; Claims
    reference evidence. Claims never embed ERIE ``Evidence`` — they reference
    canonical ERIE evidence identities and Sherlock Evidence Source references
    only.

    ``claim_id`` is deterministic and immutable; updating the statement changes
    the statement, never the identity.
    """

    claim_id: str
    statement: str
    status: ClaimStatus = ClaimStatus.DRAFT
    evidence_ids: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()
    notes: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.claim_id or not str(self.claim_id).strip():
            raise ValueError("SherlockClaim.claim_id is required.")
        if not self.statement or not str(self.statement).strip():
            raise ValueError("SherlockClaim.statement is required.")


@dataclass(frozen=True)
class SherlockFinding:
    """An investigator-owned conclusion supported by evidence.

    A Finding is a structured statement made by the investigator, explicitly
    supported by canonical ERIE evidence references and Sherlock Evidence Source
    references. It never embeds ERIE ``Evidence`` and never owns sources.

    ``finding_id`` is deterministic and immutable; updating the statement
    changes the statement, never the identity.
    """

    finding_id: str
    statement: str
    status: FindingStatus = FindingStatus.DRAFT
    evidence_ids: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()
    claim_ids: tuple[str, ...] = ()
    notes: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.finding_id or not str(self.finding_id).strip():
            raise ValueError("SherlockFinding.finding_id is required.")
        if not self.statement or not str(self.statement).strip():
            raise ValueError("SherlockFinding.statement is required.")


@dataclass(frozen=True)
class TimelineEvent:
    """One immutable event in the investigation timeline.

    Carries only application-owned information: a deterministic event identity,
    an ordered sequence number, the event type, the investigation reference, and
    optional source/evidence references. It never embeds ERIE objects.
    """

    event_id: str
    sequence: int
    event_type: TimelineEventType
    investigation_id: str
    source_id: str = ""
    evidence_id: str = ""
    finding_id: str = ""
    claim_id: str = ""
    relationship_id: str = ""
    collection_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.event_id or not str(self.event_id).strip():
            raise ValueError("TimelineEvent.event_id is required.")
        if self.sequence < 1:
            raise ValueError("TimelineEvent.sequence must be >= 1.")
        if not self.investigation_id or not str(self.investigation_id).strip():
            raise ValueError("TimelineEvent.investigation_id is required.")


@dataclass(frozen=True)
class ManifestEntry:
    """One investigator-facing row of the evidence inventory.

    Contains only inventory facts: the canonical evidence identity, the Sherlock
    Evidence Sources that reference it, whether the evidence is available in the
    ERIE EvidenceStore, and whether it is registered in the workspace. It never
    embeds ERIE ``Evidence`` and never duplicates ERIE metadata.
    """

    evidence_id: str
    source_ids: tuple[str, ...] = ()
    available: bool = False
    registered: bool = False


@dataclass(frozen=True)
class EvidenceManifest:
    """Sherlock's authoritative, read-only view of the evidence inventory.

    Derived entirely from Sherlock application state and verified against the
    ERIE EvidenceStore. It is an inventory, not a cache and not a store.
    """

    entries: tuple[ManifestEntry, ...] = ()
    evidence_count: int = 0
    source_count: int = 0
    integrity: bool = False


@dataclass(frozen=True)
class SherlockIdentity:
    """The deterministic identity bundle for a Sherlock application.

    ``application_id`` is derived from the application name + schema version.
    Never a UUID, timestamp, runtime state, or randomness.
    """

    application_id: str
    application_name: str


@dataclass(frozen=True)
class SherlockApplication:
    """A complete, immutable representation of one Sherlock application.

    References a Platform, an Application Host, and an Application Runtime by
    id. Sherlock owns application semantics only — it never modifies the
    Platform, the Runtime, or the Engine.
    """

    application_id: str
    application_name: str
    platform_id: str
    host_id: str
    runtime_id: str
    configuration: SherlockConfiguration = field(default_factory=SherlockConfiguration)
    workspaces: tuple[SherlockWorkspace, ...] = ()
    profile: SherlockProfile | None = None
    summary: SherlockSummary = field(default_factory=SherlockSummary)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return self.application_id


__all__ = [
    "ClaimStatus",
    "CollectionMember",
    "CollectionMemberKind",
    "CollectionStatus",
    "EvidenceManifest",
    "FindingStatus",
    "ManifestEntry",
    "RelationshipEndpoint",
    "RelationshipEndpointKind",
    "RelationshipStatus",
    "RelationshipType",
    "SherlockApplication",
    "SherlockClaim",
    "SherlockCollection",
    "SherlockConfiguration",
    "SherlockFinding",
    "SherlockIdentity",
    "SherlockProfile",
    "SherlockRelationship",
    "SherlockSource",
    "SherlockSummary",
    "SherlockWorkspace",
    "TimelineEvent",
    "TimelineEventType",
]
