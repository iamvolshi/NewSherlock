"""Sherlock Application.

Sherlock is the first ERIE application: the canonical investigative
application built on the frozen ERIE Engine v1.0, Runtime v1.0, and Platform
v1.0. Sherlock consumes them — it never modifies them.

  Sherlock
        |
  Platform v1.0
        |
  Runtime v1.0
        |
  ERIE Engine v1.0

Sherlock owns application semantics only. A Sherlock application references a
Platform, an Application Host, and an Application Runtime by id. Sherlock
never owns Engine objects and never owns Runtime objects.

Identity is deterministic: application_id = "sherlock_" + sha256(
application_name + "|" + schema_version)[:16]. No UUIDs, no timestamps, no
runtime state, no randomness.

This milestone establishes the application only: no investigation execution,
no evidence ingestion, no reasoning, no specialists, no orchestration, no UI,
no HTTP, no databases, no storage, and no provider invocation.

Architecture:
  - ``sherlock`` (this package) — Sherlock Application Foundation:
    immutable application models, deterministic identity, validation,
    lifecycle operations, and abstract ports.
"""

from __future__ import annotations

from sherlock.api import create_app
from sherlock.binding import (
    SherlockBinding,
    SherlockRuntimeState,
    is_running,
    is_stopped,
    shutdown,
    start,
    status,
)
from sherlock.case_library import CaseLibrary, CaseMeta
from sherlock.claims import (
    attach_evidence_to_claim,
    attach_source_to_claim,
    close_claim,
    create_claim,
    detach_evidence_from_claim,
    detach_source_from_claim,
    get_claim,
    inspect_claim,
    list_claims,
    update_claim,
)
from sherlock.collections import (
    add_member,
    close_collection,
    create_collection,
    get_collection,
    inspect_collection,
    list_collections,
    remove_member,
    rename_collection,
    update_collection_description,
)
from sherlock.contracts import (
    SherlockIdentityProvider,
    SherlockRepository,
    SherlockValidator,
    create_application_for_name,
    get_application,
    upsert_application,
)
from sherlock.evidence import (
    evidence_count,
    inspect_evidence,
    list_evidence,
    register_evidence,
    register_investigator_evidence,
    remove_evidence,
    retrieve_evidence,
)
from sherlock.exceptions import (
    DuplicateEvidenceError,
    DuplicateWorkspaceError,
    ReasoningUnavailableError,
    SherlockError,
    SherlockValidationError,
    UnknownEvidenceError,
    UnknownWorkspaceError,
)
from sherlock.findings import (
    attach_claim_to_finding,
    attach_evidence_to_finding,
    attach_source_to_finding,
    close_finding,
    create_finding,
    detach_claim_from_finding,
    detach_evidence_from_finding,
    detach_source_from_finding,
    get_finding,
    inspect_finding,
    list_findings,
    update_finding_statement,
)
from sherlock.identity import (
    IDENTITY_HASH_LENGTH,
    PROFILE_PREFIX,
    SCHEMA_VERSION,
    SEPARATOR,
    SHERLOCK_PREFIX,
    WORKSPACE_PREFIX,
    SherlockIdentity,
    canonical_profile_id,
    canonical_sherlock_id,
    canonical_workspace_id,
    is_profile_id,
    is_sherlock_id,
    is_workspace_id,
    normalize_application_name,
    sherlock_identity,
)
from sherlock.intake import register_file
from sherlock.investigation import (
    InvestigationContext,
    close_investigation,
    inspect_investigation,
    open_investigation,
    validate_investigation_context,
)
from sherlock.lifecycle import (
    add_workspace,
    change_configuration,
    create_application,
    create_identity,
    derive_summary,
    remove_workspace,
    update_profile,
    validate,
)
from sherlock.manifest import (
    build_manifest,
    inspect_manifest,
    list_manifest_entries,
    validate_manifest,
)
from sherlock.models import (
    ClaimStatus,
    CollectionMember,
    CollectionMemberKind,
    CollectionStatus,
    EvidenceManifest,
    FindingStatus,
    ManifestEntry,
    RelationshipEndpoint,
    RelationshipEndpointKind,
    RelationshipStatus,
    RelationshipType,
    SherlockApplication,
    SherlockClaim,
    SherlockCollection,
    SherlockConfiguration,
    SherlockFinding,
    SherlockProfile,
    SherlockRelationship,
    SherlockSource,
    SherlockSummary,
    SherlockWorkspace,
    TimelineEvent,
    TimelineEventType,
)
from sherlock.persistence import load, save
from sherlock.reasoning import ReasoningResultView, ReasoningStatus, reason
from sherlock.relationships import (
    close_relationship,
    create_relationship,
    get_relationship,
    inspect_relationship,
    list_relationships,
    update_relationship_notes,
)
from sherlock.report import (
    CaseReport,
    CaseReportEvidence,
    CaseReportInvestigation,
    build_report,
    render_report,
)
from sherlock.repository import (
    FileSherlockRepository,
    SherlockRepositoryError,
)
from sherlock.retrieval import RetrievalResultView, retrieve
from sherlock.sources import (
    attach_evidence_to_source,
    create_source,
    detach_evidence_from_source,
    get_source,
    inspect_source,
    list_sources,
    rename_source,
)
from sherlock.timeline import (
    inspect_timeline,
    list_events,
    validate_timeline,
)
from sherlock.validation import (
    ValidationIssue,
    ValidationResult,
    compute_summary,
    validate_sherlock_application,
    validate_sherlock_configuration,
    validate_sherlock_identity,
    validate_sherlock_profile,
    validate_sherlock_summary,
    validate_sherlock_workspace,
)

__all__ = [
    # Binding
    "SherlockBinding",
    "SherlockRuntimeState",
    "start",
    "shutdown",
    "status",
    "is_running",
    "is_stopped",
    # Investigation
    "InvestigationContext",
    "open_investigation",
    "inspect_investigation",
    "close_investigation",
    "validate_investigation_context",
    # Evidence
    "register_investigator_evidence",
    "register_evidence",
    "register_file",
    "retrieve_evidence",
    "list_evidence",
    "remove_evidence",
    "inspect_evidence",
    "evidence_count",
    # Sources
    "create_source",
    "rename_source",
    "attach_evidence_to_source",
    "detach_evidence_from_source",
    "list_sources",
    "get_source",
    "inspect_source",
    # Manifest
    "build_manifest",
    "list_manifest_entries",
    "inspect_manifest",
    "validate_manifest",
    # Timeline
    "list_events",
    "inspect_timeline",
    "validate_timeline",
    # Findings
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
    # Claims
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
    # Relationships
    "create_relationship",
    "update_relationship_notes",
    "close_relationship",
    "get_relationship",
    "list_relationships",
    "inspect_relationship",
    # Collections
    "create_collection",
    "rename_collection",
    "update_collection_description",
    "add_member",
    "remove_member",
    "close_collection",
    "get_collection",
    "list_collections",
    "inspect_collection",
    # Persistence
    "save",
    "load",
    "FileSherlockRepository",
    "SherlockRepositoryError",
    # Case Library
    "CaseLibrary",
    "CaseMeta",
    # Retrieval
    "retrieve",
    "RetrievalResultView",
    # Reasoning
    "reason",
    "ReasoningResultView",
    "ReasoningStatus",
    # Case Report
    "CaseReport",
    "CaseReportInvestigation",
    "CaseReportEvidence",
    "build_report",
    "render_report",
    # API
    "create_app",
    # Identity
    "SHERLOCK_PREFIX",
    "WORKSPACE_PREFIX",
    "PROFILE_PREFIX",
    "IDENTITY_HASH_LENGTH",
    "SCHEMA_VERSION",
    "SEPARATOR",
    "SherlockIdentity",
    "canonical_sherlock_id",
    "canonical_workspace_id",
    "canonical_profile_id",
    "sherlock_identity",
    "normalize_application_name",
    "is_sherlock_id",
    "is_workspace_id",
    "is_profile_id",
    # Models
    "SherlockApplication",
    "SherlockConfiguration",
    "SherlockWorkspace",
    "SherlockProfile",
    "SherlockSource",
    "SherlockSummary",
    "ManifestEntry",
    "EvidenceManifest",
    "TimelineEvent",
    "TimelineEventType",
    "SherlockFinding",
    "FindingStatus",
    "SherlockClaim",
    "ClaimStatus",
    "SherlockRelationship",
    "RelationshipType",
    "RelationshipStatus",
    "RelationshipEndpoint",
    "RelationshipEndpointKind",
    "SherlockCollection",
    "CollectionStatus",
    "CollectionMember",
    "CollectionMemberKind",
    # Lifecycle
    "create_application",
    "create_identity",
    "add_workspace",
    "remove_workspace",
    "change_configuration",
    "update_profile",
    "derive_summary",
    "validate",
    # Validation
    "ValidationIssue",
    "ValidationResult",
    "validate_sherlock_application",
    "validate_sherlock_identity",
    "validate_sherlock_configuration",
    "validate_sherlock_workspace",
    "validate_sherlock_profile",
    "validate_sherlock_summary",
    "compute_summary",
    # Contracts
    "SherlockRepository",
    "SherlockValidator",
    "SherlockIdentityProvider",
    "create_application_for_name",
    "get_application",
    "upsert_application",
    # Exceptions
    "SherlockError",
    "SherlockValidationError",
    "ReasoningUnavailableError",
    "DuplicateWorkspaceError",
    "UnknownWorkspaceError",
    "DuplicateEvidenceError",
    "UnknownEvidenceError",
]
