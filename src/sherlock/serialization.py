"""Deterministic serialization for Sherlock-owned application state.

Serializes only Sherlock-owned state. ERIE-owned objects (``Evidence``,
``Investigation``, ``Session``, Platform/Host/Runtime) are never serialized
here. The representation is deterministic, versioned, inspectable JSON with no
pickle and no opaque runtime state. Enums serialize as their string values.
"""

from __future__ import annotations

from typing import Any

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
    SherlockProfile,
    SherlockRelationship,
    SherlockSource,
    SherlockSummary,
    SherlockWorkspace,
    TimelineEvent,
    TimelineEventType,
)

__all__ = [
    "application_from_dict",
    "application_to_dict",
]


def application_to_dict(application: SherlockApplication) -> dict[str, Any]:
    """Serialize a :class:`SherlockApplication` into a JSON-ready dict."""
    return {
        "application_id": application.application_id,
        "application_name": application.application_name,
        "platform_id": application.platform_id,
        "host_id": application.host_id,
        "runtime_id": application.runtime_id,
        "configuration": _configuration_to_dict(application.configuration),
        "workspaces": [_workspace_to_dict(workspace) for workspace in application.workspaces],
        "profile": (
            _profile_to_dict(application.profile)
            if application.profile is not None
            else None
        ),
        "summary": _summary_to_dict(application.summary),
        "metadata": dict(application.metadata),
    }


def application_from_dict(data: Any) -> SherlockApplication:
    """Reconstruct a :class:`SherlockApplication` from a serialized dict.

    Reconstructs immutable models and validates enum/lifecycle values. Raises
    :class:`ValueError` for invalid values.
    """
    if not isinstance(data, dict):
        raise ValueError("persisted Sherlock application must be an object.")
    profile_data = data.get("profile")
    return SherlockApplication(
        application_id=data["application_id"],
        application_name=data["application_name"],
        platform_id=data["platform_id"],
        host_id=data["host_id"],
        runtime_id=data["runtime_id"],
        configuration=_configuration_from_dict(data["configuration"]),
        workspaces=tuple(_workspace_from_dict(item) for item in data["workspaces"]),
        profile=(
            _profile_from_dict(profile_data) if profile_data is not None else None
        ),
        summary=_summary_from_dict(data["summary"]),
        metadata=dict(data["metadata"]),
    )


def _configuration_to_dict(configuration: SherlockConfiguration) -> dict[str, Any]:
    return {
        "default_workspace": configuration.default_workspace,
        "enabled_modules": configuration.enabled_modules,
        "enabled_specialists": configuration.enabled_specialists,
        "default_strategy": configuration.default_strategy,
        "metadata": dict(configuration.metadata),
    }


def _configuration_from_dict(data: Any) -> SherlockConfiguration:
    if not isinstance(data, dict):
        raise ValueError("persisted configuration must be an object.")
    return SherlockConfiguration(
        default_workspace=data["default_workspace"],
        enabled_modules=tuple(data["enabled_modules"]),
        enabled_specialists=tuple(data["enabled_specialists"]),
        default_strategy=data["default_strategy"],
        metadata=dict(data["metadata"]),
    )


def _profile_to_dict(profile: SherlockProfile) -> dict[str, Any]:
    return {
        "profile_id": profile.profile_id,
        "supported_capabilities": profile.supported_capabilities,
        "supported_objectives": profile.supported_objectives,
        "supported_workflows": profile.supported_workflows,
    }


def _profile_from_dict(data: Any) -> SherlockProfile:
    if not isinstance(data, dict):
        raise ValueError("persisted profile must be an object.")
    return SherlockProfile(
        profile_id=data["profile_id"],
        supported_capabilities=tuple(data["supported_capabilities"]),
        supported_objectives=tuple(data["supported_objectives"]),
        supported_workflows=tuple(data["supported_workflows"]),
    )


def _summary_to_dict(summary: SherlockSummary) -> dict[str, Any]:
    return {
        "application_id": summary.application_id,
        "workspace_count": summary.workspace_count,
        "investigation_count": summary.investigation_count,
        "active_session_count": summary.active_session_count,
        "enabled_module_count": summary.enabled_module_count,
        "metadata": dict(summary.metadata),
    }


def _summary_from_dict(data: Any) -> SherlockSummary:
    if not isinstance(data, dict):
        raise ValueError("persisted summary must be an object.")
    return SherlockSummary(
        application_id=data["application_id"],
        workspace_count=data["workspace_count"],
        investigation_count=data["investigation_count"],
        active_session_count=data["active_session_count"],
        enabled_module_count=data["enabled_module_count"],
        metadata=dict(data["metadata"]),
    )


def _source_to_dict(source: SherlockSource) -> dict[str, Any]:
    return {
        "source_id": source.source_id,
        "source_name": source.source_name,
        "source_type": source.source_type,
        "evidence_ids": source.evidence_ids,
        "metadata": dict(source.metadata),
    }


def _source_from_dict(data: Any) -> SherlockSource:
    if not isinstance(data, dict):
        raise ValueError("persisted source must be an object.")
    return SherlockSource(
        source_id=data["source_id"],
        source_name=data["source_name"],
        source_type=data["source_type"],
        evidence_ids=tuple(data["evidence_ids"]),
        metadata=dict(data["metadata"]),
    )


def _timeline_event_to_dict(event: TimelineEvent) -> dict[str, Any]:
    return {
        "event_id": event.event_id,
        "sequence": event.sequence,
        "event_type": event.event_type.value,
        "investigation_id": event.investigation_id,
        "source_id": event.source_id,
        "evidence_id": event.evidence_id,
        "finding_id": event.finding_id,
        "claim_id": event.claim_id,
        "relationship_id": event.relationship_id,
        "collection_id": event.collection_id,
        "metadata": dict(event.metadata),
    }


def _timeline_event_from_dict(data: Any) -> TimelineEvent:
    if not isinstance(data, dict):
        raise ValueError("persisted timeline event must be an object.")
    return TimelineEvent(
        event_id=data["event_id"],
        sequence=data["sequence"],
        event_type=TimelineEventType(data["event_type"]),
        investigation_id=data["investigation_id"],
        source_id=data["source_id"],
        evidence_id=data["evidence_id"],
        finding_id=data["finding_id"],
        claim_id=data["claim_id"],
        relationship_id=data["relationship_id"],
        collection_id=data["collection_id"],
        metadata=dict(data["metadata"]),
    )


def _finding_to_dict(finding: SherlockFinding) -> dict[str, Any]:
    return {
        "finding_id": finding.finding_id,
        "statement": finding.statement,
        "status": finding.status.value,
        "evidence_ids": finding.evidence_ids,
        "source_ids": finding.source_ids,
        "claim_ids": finding.claim_ids,
        "notes": finding.notes,
        "metadata": dict(finding.metadata),
    }


def _finding_from_dict(data: Any) -> SherlockFinding:
    if not isinstance(data, dict):
        raise ValueError("persisted finding must be an object.")
    return SherlockFinding(
        finding_id=data["finding_id"],
        statement=data["statement"],
        status=FindingStatus(data["status"]),
        evidence_ids=tuple(data["evidence_ids"]),
        source_ids=tuple(data["source_ids"]),
        claim_ids=tuple(data["claim_ids"]),
        notes=data["notes"],
        metadata=dict(data["metadata"]),
    )


def _claim_to_dict(claim: SherlockClaim) -> dict[str, Any]:
    return {
        "claim_id": claim.claim_id,
        "statement": claim.statement,
        "status": claim.status.value,
        "evidence_ids": claim.evidence_ids,
        "source_ids": claim.source_ids,
        "notes": claim.notes,
        "metadata": dict(claim.metadata),
    }


def _claim_from_dict(data: Any) -> SherlockClaim:
    if not isinstance(data, dict):
        raise ValueError("persisted claim must be an object.")
    return SherlockClaim(
        claim_id=data["claim_id"],
        statement=data["statement"],
        status=ClaimStatus(data["status"]),
        evidence_ids=tuple(data["evidence_ids"]),
        source_ids=tuple(data["source_ids"]),
        notes=data["notes"],
        metadata=dict(data["metadata"]),
    )


def _endpoint_to_dict(endpoint: RelationshipEndpoint) -> dict[str, Any]:
    return {"kind": endpoint.kind.value, "reference": endpoint.reference}


def _endpoint_from_dict(data: Any) -> RelationshipEndpoint:
    if not isinstance(data, dict):
        raise ValueError("persisted relationship endpoint must be an object.")
    return RelationshipEndpoint(
        kind=RelationshipEndpointKind(data["kind"]),
        reference=data["reference"],
    )


def _relationship_to_dict(relationship: SherlockRelationship) -> dict[str, Any]:
    return {
        "relationship_id": relationship.relationship_id,
        "relationship_type": relationship.relationship_type.value,
        "source": _endpoint_to_dict(relationship.source),
        "target": _endpoint_to_dict(relationship.target),
        "status": relationship.status.value,
        "notes": relationship.notes,
        "metadata": dict(relationship.metadata),
    }


def _relationship_from_dict(data: Any) -> SherlockRelationship:
    if not isinstance(data, dict):
        raise ValueError("persisted relationship must be an object.")
    return SherlockRelationship(
        relationship_id=data["relationship_id"],
        relationship_type=RelationshipType(data["relationship_type"]),
        source=_endpoint_from_dict(data["source"]),
        target=_endpoint_from_dict(data["target"]),
        status=RelationshipStatus(data["status"]),
        notes=data["notes"],
        metadata=dict(data["metadata"]),
    )


def _member_to_dict(member: CollectionMember) -> dict[str, Any]:
    return {"kind": member.kind.value, "reference": member.reference}


def _member_from_dict(data: Any) -> CollectionMember:
    if not isinstance(data, dict):
        raise ValueError("persisted collection member must be an object.")
    return CollectionMember(
        kind=CollectionMemberKind(data["kind"]),
        reference=data["reference"],
    )


def _collection_to_dict(collection: SherlockCollection) -> dict[str, Any]:
    return {
        "collection_id": collection.collection_id,
        "name": collection.name,
        "description": collection.description,
        "members": [_member_to_dict(member) for member in collection.members],
        "status": collection.status.value,
        "notes": collection.notes,
        "metadata": dict(collection.metadata),
    }


def _collection_from_dict(data: Any) -> SherlockCollection:
    if not isinstance(data, dict):
        raise ValueError("persisted collection must be an object.")
    return SherlockCollection(
        collection_id=data["collection_id"],
        name=data["name"],
        description=data["description"],
        members=tuple(_member_from_dict(item) for item in data["members"]),
        status=CollectionStatus(data["status"]),
        notes=data["notes"],
        metadata=dict(data["metadata"]),
    )


def _workspace_to_dict(workspace: SherlockWorkspace) -> dict[str, Any]:
    return {
        "workspace_id": workspace.workspace_id,
        "workspace_name": workspace.workspace_name,
        "investigation_ids": workspace.investigation_ids,
        "active_session_id": workspace.active_session_id,
        "evidence_ids": workspace.evidence_ids,
        "sources": [_source_to_dict(source) for source in workspace.sources],
        "active_source_id": workspace.active_source_id,
        "findings": [_finding_to_dict(finding) for finding in workspace.findings],
        "claims": [_claim_to_dict(claim) for claim in workspace.claims],
        "relationships": [
            _relationship_to_dict(relationship)
            for relationship in workspace.relationships
        ],
        "collections": [
            _collection_to_dict(collection) for collection in workspace.collections
        ],
        "timeline_events": [
            _timeline_event_to_dict(event) for event in workspace.timeline_events
        ],
        "metadata": dict(workspace.metadata),
    }


def _workspace_from_dict(data: Any) -> SherlockWorkspace:
    if not isinstance(data, dict):
        raise ValueError("persisted workspace must be an object.")
    return SherlockWorkspace(
        workspace_id=data["workspace_id"],
        workspace_name=data["workspace_name"],
        investigation_ids=tuple(data["investigation_ids"]),
        active_session_id=data["active_session_id"],
        evidence_ids=tuple(data["evidence_ids"]),
        sources=tuple(_source_from_dict(item) for item in data["sources"]),
        active_source_id=data["active_source_id"],
        findings=tuple(_finding_from_dict(item) for item in data["findings"]),
        claims=tuple(_claim_from_dict(item) for item in data["claims"]),
        relationships=tuple(
            _relationship_from_dict(item) for item in data["relationships"]
        ),
        collections=tuple(_collection_from_dict(item) for item in data["collections"]),
        timeline_events=tuple(
            _timeline_event_from_dict(item) for item in data["timeline_events"]
        ),
        metadata=dict(data["metadata"]),
    )
