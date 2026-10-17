"""Collection validation.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.identity import (
    is_collection_id,
)
from sherlock.models import (
    CollectionMember,
    CollectionMemberKind,
    CollectionStatus,
    SherlockCollection,
    SherlockWorkspace,
)

from ._core import ValidationIssue, ValidationResult, _issue, is_evidence_id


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
