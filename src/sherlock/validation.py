"""Sherlock-domain validation.

Application invariants only. No infrastructure validation. Validation
recomputes deterministic identity and checks structural invariants: valid
platform/host/runtime references, unique workspaces, workspace integrity,
profile consistency, and summary consistency.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sherlock.identity import (
    canonical_profile_id as _canonical_profile_id,
)
from sherlock.identity import (
    canonical_sherlock_id as _canonical_sherlock_id,
)
from sherlock.identity import (
    canonical_workspace_id as _canonical_workspace_id,
)
from sherlock.identity import (
    is_claim_id,
    is_collection_id,
    is_finding_id,
    is_relationship_id,
    is_timeline_event_id,
)
from sherlock.models import (
    ClaimStatus,
    CollectionMember,
    CollectionMemberKind,
    CollectionStatus,
    FindingStatus,
    RelationshipEndpoint,
    RelationshipEndpointKind,
    RelationshipStatus,
    RelationshipType,
    SherlockApplication,
    SherlockClaim,
    SherlockCollection,
    SherlockConfiguration,
    SherlockFinding,
    SherlockIdentity,
    SherlockProfile,
    SherlockRelationship,
    SherlockSource,
    SherlockSummary,
    SherlockWorkspace,
    TimelineEvent,
    TimelineEventType,
)

__all__ = [
    "ValidationIssue",
    "ValidationResult",
    "is_evidence_id",
    "compute_summary",
    "validate_sherlock_application",
    "validate_sherlock_identity",
    "validate_sherlock_configuration",
    "validate_sherlock_workspace",
    "validate_sherlock_source",
    "validate_sherlock_finding",
    "validate_sherlock_claim",
    "validate_sherlock_relationship",
    "validate_sherlock_collection",
    "validate_timeline_event",
    "validate_timeline_events",
    "validate_sherlock_profile",
    "validate_sherlock_summary",
]


@dataclass(frozen=True)
class ValidationIssue:
    """A single validation finding."""

    code: str
    message: str


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of validating a Sherlock object."""

    valid: bool
    issues: tuple[ValidationIssue, ...] = field(default_factory=tuple)

    def __bool__(self) -> bool:
        return self.valid

    @classmethod
    def ok(cls) -> ValidationResult:
        return cls(valid=True)

    @classmethod
    def fail(cls, *issues: ValidationIssue) -> ValidationResult:
        return cls(valid=False, issues=tuple(issues))


def _issue(code: str, message: str) -> ValidationIssue:
    return ValidationIssue(code=code, message=message)


def _is_platform_id(pid: str | None) -> bool:
    return bool(pid) and isinstance(pid, str) and pid.startswith("platform_")


def _is_host_id(hid: str | None) -> bool:
    return bool(hid) and isinstance(hid, str) and hid.startswith("host_")


def _is_runtime_id(rid: str | None) -> bool:
    return bool(rid) and isinstance(rid, str) and rid.startswith("application_runtime_")


def _is_investigation_id(iid: str | None) -> bool:
    return bool(iid) and isinstance(iid, str) and iid.startswith("investigation_")


def _is_session_id(sid: str | None) -> bool:
    return bool(sid) and isinstance(sid, str) and sid.startswith("session_")


def _is_capability_id(cid: str | None) -> bool:
    return bool(cid) and isinstance(cid, str) and cid.startswith("capability_")


def _is_objective_id(oid: str | None) -> bool:
    return bool(oid) and isinstance(oid, str) and oid.startswith("objective_")


def _is_workflow_id(wid: str | None) -> bool:
    return bool(wid) and isinstance(wid, str) and wid.startswith("workflow_")


def _is_strategy_id(sid: str | None) -> bool:
    return bool(sid) and isinstance(sid, str) and sid.startswith("strategy_")


def _is_specialist_id(sid: str | None) -> bool:
    return bool(sid) and isinstance(sid, str) and sid.startswith("specialist_")


def _is_source_id(sid: str | None) -> bool:
    return bool(sid) and isinstance(sid, str) and sid.startswith("evidence_source_")


def is_evidence_id(eid: str | None) -> bool:
    """True if ``eid`` is a canonical ERIE evidence identity.

    Accepts the deterministic evidence entity identities ERIE produces
    (``artifact_`` for a raw artifact and ``canonical_`` for a deduplicated
    canonical artifact). A ``source_`` id identifies a source, not evidence, so
    it is not accepted.
    """
    return bool(eid) and isinstance(eid, str) and (
        eid.startswith("artifact_") or eid.startswith("canonical_")
    )


def compute_summary(application: SherlockApplication) -> SherlockSummary:
    """Derive the application summary deterministically."""
    investigation_count = sum(
        len(workspace.investigation_ids) for workspace in application.workspaces
    )
    active_session_count = sum(
        1 for workspace in application.workspaces if workspace.active_session_id
    )
    return SherlockSummary(
        application_id=application.application_id,
        workspace_count=len(application.workspaces),
        investigation_count=investigation_count,
        active_session_count=active_session_count,
        enabled_module_count=len(application.configuration.enabled_modules),
    )


def validate_sherlock_identity(
    identity: SherlockIdentity | None,
) -> ValidationResult:
    """Validate a :class:`SherlockIdentity`."""
    if identity is None:
        return ValidationResult.fail(
            _issue("missing_identity", "SherlockIdentity must not be null.")
        )

    issues: list[ValidationIssue] = []

    from sherlock.identity import is_sherlock_id

    if not is_sherlock_id(identity.application_id):
        issues.append(
            _issue(
                "invalid_application_id",
                "application_id must be a 'sherlock_' id.",
            )
        )

    if not identity.application_name or not str(identity.application_name).strip():
        issues.append(
            _issue(
                "missing_application_name",
                "application_name must be non-empty.",
            )
        )

    if identity.application_name and str(identity.application_name).strip():
        expected = _canonical_sherlock_id(identity.application_name)
        if identity.application_id != expected:
            issues.append(
                _issue(
                    "application_id_mismatch",
                    f"application_id {identity.application_id!r} does not match "
                    f"deterministic id {expected!r}.",
                )
            )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_sherlock_configuration(
    configuration: SherlockConfiguration | None,
) -> ValidationResult:
    """Validate a :class:`SherlockConfiguration`: refs and uniqueness."""
    if configuration is None:
        return ValidationResult.fail(
            _issue("missing_configuration", "SherlockConfiguration must not be null.")
        )

    issues: list[ValidationIssue] = []

    if (
        configuration.default_workspace
        and not configuration.default_workspace.startswith("workspace_")
    ):
        issues.append(
            _issue(
                "invalid_default_workspace",
                "default_workspace must be a 'workspace_' id.",
            )
        )

    seen_modules: set[str] = set()
    for i, module in enumerate(configuration.enabled_modules):
        if not module or not str(module).strip():
            issues.append(
                _issue(
                    "invalid_enabled_module",
                    f"enabled_modules[{i}] must be non-empty.",
                )
            )
        if module in seen_modules:
            issues.append(
                _issue(
                    "duplicate_enabled_module",
                    f"enabled_modules contains duplicate {module!r}.",
                )
            )
        seen_modules.add(module)

    seen_specialists: set[str] = set()
    for i, specialist in enumerate(configuration.enabled_specialists):
        if not _is_specialist_id(specialist):
            issues.append(
                _issue(
                    "invalid_enabled_specialist",
                    f"enabled_specialists[{i}] must be a 'specialist_' id.",
                )
            )
        if specialist in seen_specialists:
            issues.append(
                _issue(
                    "duplicate_enabled_specialist",
                    f"enabled_specialists contains duplicate {specialist!r}.",
                )
            )
        seen_specialists.add(specialist)

    if configuration.default_strategy and not _is_strategy_id(
        configuration.default_strategy
    ):
        issues.append(
            _issue(
                "invalid_default_strategy",
                "default_strategy must be a 'strategy_' id.",
            )
        )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_sherlock_workspace(
    workspace: SherlockWorkspace | None,
) -> ValidationResult:
    """Validate a :class:`SherlockWorkspace`: identity and references."""
    if workspace is None:
        return ValidationResult.fail(
            _issue("missing_workspace", "SherlockWorkspace must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not workspace.workspace_id or not str(workspace.workspace_id).strip():
        issues.append(
            _issue(
                "missing_workspace_id",
                "workspace_id must be non-empty.",
            )
        )

    if not workspace.workspace_name or not str(workspace.workspace_name).strip():
        issues.append(
            _issue(
                "missing_workspace_name",
                "workspace_name must be non-empty.",
            )
        )

    for i, investigation_id in enumerate(workspace.investigation_ids):
        if not _is_investigation_id(investigation_id):
            issues.append(
                _issue(
                    "invalid_investigation_reference",
                    f"investigation_ids[{i}] has an invalid reference "
                    f"{investigation_id!r}.",
                )
            )

    if workspace.active_session_id and not _is_session_id(workspace.active_session_id):
        issues.append(
            _issue(
                "invalid_session_reference",
                "active_session_id must be a 'session_' id.",
            )
        )

    seen_evidence: set[str] = set()
    for i, evidence_id in enumerate(workspace.evidence_ids):
        if not is_evidence_id(evidence_id):
            issues.append(
                _issue(
                    "invalid_evidence_reference",
                    f"evidence_ids[{i}] must be a canonical ERIE evidence "
                    f"identity, got {evidence_id!r}.",
                )
            )
        if evidence_id in seen_evidence:
            issues.append(
                _issue(
                    "duplicate_evidence_reference",
                    f"evidence_ids contains duplicate {evidence_id!r}.",
                )
            )
        seen_evidence.add(evidence_id)

    if tuple(sorted(workspace.evidence_ids)) != workspace.evidence_ids:
        issues.append(
            _issue(
                "evidence_ids_not_ordered",
                "evidence_ids must be in deterministic sorted order.",
            )
        )

    if workspace.active_source_id and not _is_source_id(workspace.active_source_id):
        issues.append(
            _issue(
                "invalid_active_source",
                "active_source_id must be an 'evidence_source_' id.",
            )
        )

    for source in workspace.sources:
        source_result = validate_sherlock_source(source)
        for issue in source_result.issues:
            issues.append(issue)

    timeline_result = validate_timeline_events(workspace.timeline_events)
    for issue in timeline_result.issues:
        issues.append(issue)

    source_ids = {source.source_id for source in workspace.sources}
    claim_ids = {claim.claim_id for claim in workspace.claims}
    finding_statements: set[str] = set()
    for finding in workspace.findings:
        finding_result = validate_sherlock_finding(finding)
        for issue in finding_result.issues:
            issues.append(issue)

        if finding.statement in finding_statements:
            issues.append(
                _issue(
                    "duplicate_finding_statement",
                    f"finding statement {finding.statement!r} is used more than "
                    "once in the workspace.",
                )
            )
        finding_statements.add(finding.statement)

        for evidence_id in finding.evidence_ids:
            if evidence_id not in workspace.evidence_ids:
                issues.append(
                    _issue(
                        "finding_evidence_not_in_workspace",
                        f"finding {finding.finding_id!r} references evidence "
                        f"{evidence_id!r} that is not in the workspace.",
                    )
                )

        for source_id in finding.source_ids:
            if source_id not in source_ids:
                issues.append(
                    _issue(
                        "finding_source_not_in_workspace",
                        f"finding {finding.finding_id!r} references source "
                        f"{source_id!r} that is not in the workspace.",
                    )
                )

        seen_claims: set[str] = set()
        for claim_id in finding.claim_ids:
            if not is_claim_id(claim_id):
                issues.append(
                    _issue(
                        "invalid_claim_reference",
                        f"finding {finding.finding_id!r} references an invalid "
                        f"claim id {claim_id!r}.",
                    )
                )
            if claim_id not in claim_ids:
                issues.append(
                    _issue(
                        "finding_claim_not_in_workspace",
                        f"finding {finding.finding_id!r} references claim "
                        f"{claim_id!r} that is not in the workspace.",
                    )
                )
            if claim_id in seen_claims:
                issues.append(
                    _issue(
                        "duplicate_claim_reference",
                        f"finding {finding.finding_id!r} references claim "
                        f"{claim_id!r} more than once.",
                    )
                )
            seen_claims.add(claim_id)

        if tuple(sorted(finding.claim_ids)) != finding.claim_ids:
            issues.append(
                _issue(
                    "claim_ids_not_ordered",
                    f"finding {finding.finding_id!r} claim_ids must be in "
                    "deterministic sorted order.",
                )
            )

    claim_statements: set[str] = set()
    for claim in workspace.claims:
        claim_result = validate_sherlock_claim(claim)
        for issue in claim_result.issues:
            issues.append(issue)

        if claim.statement in claim_statements:
            issues.append(
                _issue(
                    "duplicate_claim_statement",
                    f"claim statement {claim.statement!r} is used more than "
                    "once in the workspace.",
                )
            )
        claim_statements.add(claim.statement)

        for evidence_id in claim.evidence_ids:
            if evidence_id not in workspace.evidence_ids:
                issues.append(
                    _issue(
                        "claim_evidence_not_in_workspace",
                        f"claim {claim.claim_id!r} references evidence "
                        f"{evidence_id!r} that is not in the workspace.",
                    )
                )

        for source_id in claim.source_ids:
            if source_id not in source_ids:
                issues.append(
                    _issue(
                        "claim_source_not_in_workspace",
                        f"claim {claim.claim_id!r} references source "
                        f"{source_id!r} that is not in the workspace.",
                    )
                )

    relationship_ids: set[str] = set()
    for relationship in workspace.relationships:
        relationship_result = validate_sherlock_relationship(relationship)
        for issue in relationship_result.issues:
            issues.append(issue)

        if relationship.relationship_id in relationship_ids:
            issues.append(
                _issue(
                    "duplicate_relationship",
                    f"duplicate relationship {relationship.relationship_id!r}.",
                )
            )
        relationship_ids.add(relationship.relationship_id)

        if not _endpoint_resolves(relationship.source, workspace):
            issues.append(
                _issue(
                    "unresolved_relationship_endpoint",
                    f"relationship {relationship.relationship_id!r} source "
                    f"endpoint {relationship.source.reference!r} does not "
                    "resolve in the workspace.",
                )
            )
        if not _endpoint_resolves(relationship.target, workspace):
            issues.append(
                _issue(
                    "unresolved_relationship_endpoint",
                    f"relationship {relationship.relationship_id!r} target "
                    f"endpoint {relationship.target.reference!r} does not "
                    "resolve in the workspace.",
                )
            )

        if (
            relationship.source.kind == relationship.target.kind
            and relationship.source.reference == relationship.target.reference
        ):
            issues.append(
                _issue(
                    "self_referential_relationship",
                    f"relationship {relationship.relationship_id!r} is "
                    "self-referential and not allowed.",
                )
            )

    collection_names: set[str] = set()
    for collection in workspace.collections:
        collection_result = validate_sherlock_collection(collection)
        for issue in collection_result.issues:
            issues.append(issue)

        if collection.name in collection_names:
            issues.append(
                _issue(
                    "duplicate_collection_name",
                    f"collection name {collection.name!r} is used more than "
                    "once in the workspace.",
                )
            )
        collection_names.add(collection.name)

        for member in collection.members:
            if not _collection_member_exists(member, workspace):
                issues.append(
                    _issue(
                        "unresolved_collection_member",
                        f"collection {collection.collection_id!r} member "
                        f"{member.kind.value}:{member.reference} does not "
                        "resolve in the workspace.",
                    )
                )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_sherlock_source(
    source: SherlockSource | None,
) -> ValidationResult:
    """Validate a :class:`SherlockSource`: identity and evidence references."""
    if source is None:
        return ValidationResult.fail(
            _issue("missing_source", "SherlockSource must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not source.source_id or not _is_source_id(source.source_id):
        issues.append(
            _issue(
                "invalid_source_id",
                "source_id must be an 'evidence_source_' id.",
            )
        )

    if not source.source_name or not str(source.source_name).strip():
        issues.append(
            _issue(
                "missing_source_name",
                "source_name must be non-empty.",
            )
        )

    seen_evidence: set[str] = set()
    for i, evidence_id in enumerate(source.evidence_ids):
        if not is_evidence_id(evidence_id):
            issues.append(
                _issue(
                    "invalid_evidence_reference",
                    f"source.evidence_ids[{i}] must be a canonical ERIE "
                    f"evidence identity, got {evidence_id!r}.",
                )
            )
        if evidence_id in seen_evidence:
            issues.append(
                _issue(
                    "duplicate_evidence_reference",
                    f"source.evidence_ids contains duplicate {evidence_id!r}.",
                )
            )
        seen_evidence.add(evidence_id)

    if tuple(sorted(source.evidence_ids)) != source.evidence_ids:
        issues.append(
            _issue(
                "evidence_ids_not_ordered",
                "source.evidence_ids must be in deterministic sorted order.",
            )
        )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_sherlock_finding(
    finding: SherlockFinding | None,
) -> ValidationResult:
    """Validate a :class:`SherlockFinding`: identity, status, and references."""
    if finding is None:
        return ValidationResult.fail(
            _issue("missing_finding", "SherlockFinding must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not finding.finding_id or not is_finding_id(finding.finding_id):
        issues.append(
            _issue(
                "invalid_finding_id",
                "finding_id must be a 'finding_' id.",
            )
        )

    if not finding.statement or not str(finding.statement).strip():
        issues.append(
            _issue(
                "missing_statement",
                "finding statement must be non-empty.",
            )
        )

    if finding.status not in FindingStatus:
        issues.append(
            _issue(
                "invalid_finding_status",
                f"Unknown finding status {finding.status!r}.",
            )
        )

    seen_evidence: set[str] = set()
    for i, evidence_id in enumerate(finding.evidence_ids):
        if not is_evidence_id(evidence_id):
            issues.append(
                _issue(
                    "invalid_evidence_reference",
                    f"finding.evidence_ids[{i}] must be a canonical ERIE "
                    f"evidence identity, got {evidence_id!r}.",
                )
            )
        if evidence_id in seen_evidence:
            issues.append(
                _issue(
                    "duplicate_evidence_reference",
                    f"finding.evidence_ids contains duplicate {evidence_id!r}.",
                )
            )
        seen_evidence.add(evidence_id)

    if tuple(sorted(finding.evidence_ids)) != finding.evidence_ids:
        issues.append(
            _issue(
                "evidence_ids_not_ordered",
                "finding.evidence_ids must be in deterministic sorted order.",
            )
        )

    seen_sources: set[str] = set()
    for i, source_id in enumerate(finding.source_ids):
        if not _is_source_id(source_id):
            issues.append(
                _issue(
                    "invalid_source_reference",
                    f"finding.source_ids[{i}] must be an 'evidence_source_' id.",
                )
            )
        if source_id in seen_sources:
            issues.append(
                _issue(
                    "duplicate_source_reference",
                    f"finding.source_ids contains duplicate {source_id!r}.",
                )
            )
        seen_sources.add(source_id)

    if tuple(sorted(finding.source_ids)) != finding.source_ids:
        issues.append(
            _issue(
                "source_ids_not_ordered",
                "finding.source_ids must be in deterministic sorted order.",
            )
        )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_sherlock_claim(
    claim: SherlockClaim | None,
) -> ValidationResult:
    """Validate a :class:`SherlockClaim`: identity, status, and references."""
    if claim is None:
        return ValidationResult.fail(
            _issue("missing_claim", "SherlockClaim must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not claim.claim_id or not is_claim_id(claim.claim_id):
        issues.append(
            _issue(
                "invalid_claim_id",
                "claim_id must be a 'claim_' id.",
            )
        )

    if not claim.statement or not str(claim.statement).strip():
        issues.append(
            _issue(
                "missing_statement",
                "claim statement must be non-empty.",
            )
        )

    if claim.status not in ClaimStatus:
        issues.append(
            _issue(
                "invalid_claim_status",
                f"Unknown claim status {claim.status!r}.",
            )
        )

    seen_evidence: set[str] = set()
    for i, evidence_id in enumerate(claim.evidence_ids):
        if not is_evidence_id(evidence_id):
            issues.append(
                _issue(
                    "invalid_evidence_reference",
                    f"claim.evidence_ids[{i}] must be a canonical ERIE "
                    f"evidence identity, got {evidence_id!r}.",
                )
            )
        if evidence_id in seen_evidence:
            issues.append(
                _issue(
                    "duplicate_evidence_reference",
                    f"claim.evidence_ids contains duplicate {evidence_id!r}.",
                )
            )
        seen_evidence.add(evidence_id)

    if tuple(sorted(claim.evidence_ids)) != claim.evidence_ids:
        issues.append(
            _issue(
                "evidence_ids_not_ordered",
                "claim.evidence_ids must be in deterministic sorted order.",
            )
        )

    seen_sources: set[str] = set()
    for i, source_id in enumerate(claim.source_ids):
        if not _is_source_id(source_id):
            issues.append(
                _issue(
                    "invalid_source_reference",
                    f"claim.source_ids[{i}] must be an 'evidence_source_' id.",
                )
            )
        if source_id in seen_sources:
            issues.append(
                _issue(
                    "duplicate_source_reference",
                    f"claim.source_ids contains duplicate {source_id!r}.",
                )
            )
        seen_sources.add(source_id)

    if tuple(sorted(claim.source_ids)) != claim.source_ids:
        issues.append(
            _issue(
                "source_ids_not_ordered",
                "claim.source_ids must be in deterministic sorted order.",
            )
        )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def _endpoint_resolves(
    endpoint: RelationshipEndpoint, workspace: SherlockWorkspace
) -> bool:
    """Return whether a relationship endpoint references an existing workspace object."""
    reference = endpoint.reference
    if endpoint.kind == RelationshipEndpointKind.CLAIM:
        return any(claim.claim_id == reference for claim in workspace.claims)
    if endpoint.kind == RelationshipEndpointKind.FINDING:
        return any(finding.finding_id == reference for finding in workspace.findings)
    if endpoint.kind == RelationshipEndpointKind.EVIDENCE:
        return reference in workspace.evidence_ids
    if endpoint.kind == RelationshipEndpointKind.SOURCE:
        return any(source.source_id == reference for source in workspace.sources)
    return False


def validate_sherlock_relationship(
    relationship: SherlockRelationship | None,
) -> ValidationResult:
    """Validate a :class:`SherlockRelationship`: identity, type, endpoints, status."""
    if relationship is None:
        return ValidationResult.fail(
            _issue("missing_relationship", "SherlockRelationship must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not relationship.relationship_id or not is_relationship_id(
        relationship.relationship_id
    ):
        issues.append(
            _issue(
                "invalid_relationship_id",
                "relationship_id must be a 'relationship_' id.",
            )
        )

    if relationship.relationship_type not in RelationshipType:
        issues.append(
            _issue(
                "invalid_relationship_type",
                f"Unknown relationship type {relationship.relationship_type!r}.",
            )
        )

    if relationship.status not in RelationshipStatus:
        issues.append(
            _issue(
                "invalid_relationship_status",
                f"Unknown relationship status {relationship.status!r}.",
            )
        )

    _validate_endpoint(issues, "source", relationship.source)
    _validate_endpoint(issues, "target", relationship.target)

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def _validate_endpoint(
    issues: list[ValidationIssue], label: str, endpoint: RelationshipEndpoint
) -> None:
    if endpoint.kind not in RelationshipEndpointKind:
        issues.append(
            _issue(
                "invalid_endpoint_kind",
                f"relationship {label} endpoint kind is unsupported: "
                f"{endpoint.kind!r}.",
            )
        )
    if not endpoint.reference or not str(endpoint.reference).strip():
        issues.append(
            _issue(
                "missing_endpoint_reference",
                f"relationship {label} endpoint reference is required.",
            )
        )
    if endpoint.kind == RelationshipEndpointKind.EVIDENCE and not is_evidence_id(
        endpoint.reference
    ):
        issues.append(
            _issue(
                "invalid_evidence_reference",
                f"relationship {label} endpoint must reference a canonical ERIE "
                f"evidence identity, got {endpoint.reference!r}.",
            )
        )


def _collection_member_exists(
    member: CollectionMember, workspace: SherlockWorkspace
) -> bool:
    """Return whether a collection member references an existing workspace object."""
    reference = member.reference
    if member.kind == CollectionMemberKind.CLAIM:
        return any(claim.claim_id == reference for claim in workspace.claims)
    if member.kind == CollectionMemberKind.FINDING:
        return any(finding.finding_id == reference for finding in workspace.findings)
    if member.kind == CollectionMemberKind.RELATIONSHIP:
        return any(
            relationship.relationship_id == reference
            for relationship in workspace.relationships
        )
    if member.kind == CollectionMemberKind.EVIDENCE:
        return reference in workspace.evidence_ids
    if member.kind == CollectionMemberKind.SOURCE:
        return any(source.source_id == reference for source in workspace.sources)
    return False


def validate_sherlock_collection(
    collection: SherlockCollection | None,
) -> ValidationResult:
    """Validate a :class:`SherlockCollection`: identity, status, and members."""
    if collection is None:
        return ValidationResult.fail(
            _issue("missing_collection", "SherlockCollection must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not collection.collection_id or not is_collection_id(collection.collection_id):
        issues.append(
            _issue(
                "invalid_collection_id",
                "collection_id must be a 'collection_' id.",
            )
        )

    if not collection.name or not str(collection.name).strip():
        issues.append(
            _issue(
                "missing_collection_name",
                "collection name must be non-empty.",
            )
        )

    if collection.status not in CollectionStatus:
        issues.append(
            _issue(
                "invalid_collection_status",
                f"Unknown collection status {collection.status!r}.",
            )
        )

    seen_members: set[tuple[str, str]] = set()
    for i, member in enumerate(collection.members):
        if member.kind not in CollectionMemberKind:
            issues.append(
                _issue(
                    "invalid_member_kind",
                    f"collection.members[{i}] has an unsupported kind "
                    f"{member.kind!r}.",
                )
            )
        if member.kind == CollectionMemberKind.EVIDENCE and not is_evidence_id(
            member.reference
        ):
            issues.append(
                _issue(
                    "invalid_evidence_reference",
                    f"collection.members[{i}] must reference a canonical ERIE "
                    f"evidence identity, got {member.reference!r}.",
                )
            )
        key = (member.kind.value, member.reference)
        if key in seen_members:
            issues.append(
                _issue(
                    "duplicate_member",
                    f"collection contains duplicate member {member.kind.value}:"
                    f"{member.reference}.",
                )
            )
        seen_members.add(key)

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_timeline_event(
    event: TimelineEvent | None,
) -> ValidationResult:
    """Validate a single :class:`TimelineEvent`: identity and references."""
    if event is None:
        return ValidationResult.fail(
            _issue("missing_timeline_event", "TimelineEvent must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not event.event_id or not is_timeline_event_id(event.event_id):
        issues.append(
            _issue(
                "invalid_event_id",
                "event_id must be a 'timeline_event_' id.",
            )
        )

    if event.sequence < 1:
        issues.append(
            _issue(
                "invalid_sequence",
                "TimelineEvent.sequence must be >= 1.",
            )
        )

    if event.event_type not in TimelineEventType:
        issues.append(
            _issue(
                "invalid_event_type",
                f"Unknown timeline event type {event.event_type!r}.",
            )
        )

    if not event.investigation_id or not str(event.investigation_id).strip():
        issues.append(
            _issue(
                "missing_investigation_reference",
                "investigation_id must be non-empty.",
            )
        )

    if event.source_id and not _is_source_id(event.source_id):
        issues.append(
            _issue(
                "invalid_source_reference",
                "source_id must be an 'evidence_source_' id when set.",
            )
        )

    if event.evidence_id and not is_evidence_id(event.evidence_id):
        issues.append(
            _issue(
                "invalid_evidence_reference",
                "evidence_id must be a canonical ERIE evidence identity when set.",
            )
        )

    if event.finding_id and not is_finding_id(event.finding_id):
        issues.append(
            _issue(
                "invalid_finding_reference",
                "finding_id must be a 'finding_' id when set.",
            )
        )

    if event.claim_id and not is_claim_id(event.claim_id):
        issues.append(
            _issue(
                "invalid_claim_reference",
                "claim_id must be a 'claim_' id when set.",
            )
        )

    if event.relationship_id and not is_relationship_id(event.relationship_id):
        issues.append(
            _issue(
                "invalid_relationship_reference",
                "relationship_id must be a 'relationship_' id when set.",
            )
        )

    if event.collection_id and not is_collection_id(event.collection_id):
        issues.append(
            _issue(
                "invalid_collection_reference",
                "collection_id must be a 'collection_' id when set.",
            )
        )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_timeline_events(
    events: tuple[TimelineEvent, ...],
) -> ValidationResult:
    """Validate a timeline: unique events and monotonic, gapless ordering."""
    issues: list[ValidationIssue] = []

    event_ids: set[str] = set()
    sequences: set[int] = set()
    expected_sequence = 1
    for index, event in enumerate(events):
        event_result = validate_timeline_event(event)
        for issue in event_result.issues:
            issues.append(_issue(issue.code, f"TimelineEvent[{index}]: {issue.message}"))

        if event.event_id in event_ids:
            issues.append(
                _issue(
                    "duplicate_event_id",
                    f"duplicate timeline event id {event.event_id!r}.",
                )
            )
        event_ids.add(event.event_id)

        if event.sequence in sequences:
            issues.append(
                _issue(
                    "duplicate_sequence",
                    f"duplicate timeline sequence number {event.sequence}.",
                )
            )
        sequences.add(event.sequence)

        if event.sequence != expected_sequence:
            issues.append(
                _issue(
                    "non_monotonic_sequence",
                    f"timeline sequence {event.sequence} at position {index} "
                    f"must be {expected_sequence} (monotonic and gapless).",
                )
            )
        expected_sequence += 1

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_sherlock_profile(
    profile: SherlockProfile | None,
) -> ValidationResult:
    """Validate a :class:`SherlockProfile`: identity and references."""
    if profile is None:
        return ValidationResult.ok()

    issues: list[ValidationIssue] = []

    if not profile.profile_id or not str(profile.profile_id).strip():
        issues.append(
            _issue(
                "missing_profile_id",
                "profile_id must be non-empty.",
            )
        )

    for i, capability in enumerate(profile.supported_capabilities):
        if not _is_capability_id(capability):
            issues.append(
                _issue(
                    "invalid_capability_reference",
                    f"supported_capabilities[{i}] has an invalid reference "
                    f"{capability!r}.",
                )
            )

    for i, objective in enumerate(profile.supported_objectives):
        if not _is_objective_id(objective):
            issues.append(
                _issue(
                    "invalid_objective_reference",
                    f"supported_objectives[{i}] has an invalid reference "
                    f"{objective!r}.",
                )
            )

    for i, workflow in enumerate(profile.supported_workflows):
        if not _is_workflow_id(workflow):
            issues.append(
                _issue(
                    "invalid_workflow_reference",
                    f"supported_workflows[{i}] has an invalid reference {workflow!r}.",
                )
            )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_sherlock_summary(
    summary: SherlockSummary | None,
) -> ValidationResult:
    """Validate a :class:`SherlockSummary`: derived counts."""
    if summary is None:
        return ValidationResult.ok()

    issues: list[ValidationIssue] = []

    for name in (
        "workspace_count",
        "investigation_count",
        "active_session_count",
        "enabled_module_count",
    ):
        val = getattr(summary, name)
        if val < 0:
            issues.append(
                _issue(
                    "negative_count",
                    f"SherlockSummary.{name} must be non-negative.",
                )
            )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def validate_sherlock_application(
    application: SherlockApplication | None,
) -> ValidationResult:
    """Validate a :class:`SherlockApplication`.

    Checks deterministic identity, unique workspaces, valid platform/host/
    runtime references, workspace integrity, profile consistency, and summary
    consistency.
    """
    if application is None:
        return ValidationResult.fail(
            _issue("missing_application", "SherlockApplication must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not application.application_id or not application.application_id.startswith(
        "sherlock_"
    ):
        issues.append(
            _issue(
                "invalid_application_id",
                "application_id must be a 'sherlock_' id.",
            )
        )

    if (
        not application.application_name
        or not str(application.application_name).strip()
    ):
        issues.append(
            _issue(
                "missing_application_name",
                "application_name must be non-empty.",
            )
        )

    if application.application_name and str(application.application_name).strip():
        expected = _canonical_sherlock_id(application.application_name)
        if application.application_id != expected:
            issues.append(
                _issue(
                    "application_id_mismatch",
                    f"application_id {application.application_id!r} does not "
                    f"match deterministic id {expected!r}.",
                )
            )

    if not _is_platform_id(application.platform_id):
        issues.append(
            _issue(
                "invalid_platform_reference",
                "platform_id must be a 'platform_' id.",
            )
        )

    if not _is_host_id(application.host_id):
        issues.append(
            _issue(
                "invalid_host_reference",
                "host_id must be a 'host_' id.",
            )
        )

    if not _is_runtime_id(application.runtime_id):
        issues.append(
            _issue(
                "invalid_runtime_reference",
                "runtime_id must be an 'application_runtime_' id.",
            )
        )

    config_result = validate_sherlock_configuration(application.configuration)
    for issue in config_result.issues:
        issues.append(issue)

    workspace_ids: set[str] = set()
    workspace_names: set[str] = set()
    for workspace in application.workspaces:
        workspace_result = validate_sherlock_workspace(workspace)
        for issue in workspace_result.issues:
            issues.append(issue)

        expected_workspace_id = _canonical_workspace_id(
            workspace.workspace_name, application.application_id
        )
        if workspace.workspace_id != expected_workspace_id:
            issues.append(
                _issue(
                    "workspace_id_mismatch",
                    f"workspace {workspace.workspace_name!r} has an incorrect "
                    f"workspace_id {workspace.workspace_id!r}.",
                )
            )

        if workspace.workspace_id in workspace_ids:
            issues.append(
                _issue(
                    "duplicate_workspace",
                    f"duplicate workspace {workspace.workspace_id!r}.",
                )
            )
        workspace_ids.add(workspace.workspace_id)

        if workspace.workspace_name in workspace_names:
            issues.append(
                _issue(
                    "duplicate_workspace_name",
                    f"workspace name {workspace.workspace_name!r} is used more "
                    "than once.",
                )
            )
        workspace_names.add(workspace.workspace_name)

        source_ids: set[str] = set()
        source_names: set[str] = set()
        for source in workspace.sources:
            if source.source_id in source_ids:
                issues.append(
                    _issue(
                        "duplicate_source",
                        f"duplicate source {source.source_id!r} in workspace "
                        f"{workspace.workspace_id!r}.",
                    )
                )
            source_ids.add(source.source_id)

            if source.source_name in source_names:
                issues.append(
                    _issue(
                        "duplicate_source_name",
                        f"source name {source.source_name!r} is used more than "
                        f"once in workspace {workspace.workspace_id!r}.",
                    )
                )
            source_names.add(source.source_name)

        if workspace.active_source_id and workspace.active_source_id not in source_ids:
            issues.append(
                _issue(
                    "unresolved_active_source",
                    "active_source_id must reference an existing source.",
                )
            )

    if (
        application.configuration.default_workspace
        and application.configuration.default_workspace not in workspace_ids
    ):
        issues.append(
            _issue(
                "unresolved_default_workspace",
                "default_workspace must reference an existing workspace.",
            )
        )

    profile_result = validate_sherlock_profile(application.profile)
    for issue in profile_result.issues:
        issues.append(issue)

    if application.profile is not None:
        expected_profile_id = _canonical_profile_id(application.application_id)
        if application.profile.profile_id != expected_profile_id:
            issues.append(
                _issue(
                    "profile_id_mismatch",
                    f"profile_id {application.profile.profile_id!r} does not "
                    f"match deterministic id {expected_profile_id!r}.",
                )
            )

    computed_summary = compute_summary(application)
    if application.summary != computed_summary:
        issues.append(
            _issue(
                "summary_consistency",
                "SherlockApplication.summary must match the derived summary.",
            )
        )
    summary_result = validate_sherlock_summary(application.summary)
    for issue in summary_result.issues:
        issues.append(issue)

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
