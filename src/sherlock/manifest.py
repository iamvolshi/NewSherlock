"""Sherlock evidence manifest service.

The Evidence Manifest is Sherlock's authoritative application view of the
investigation's evidence inventory. It answers one question: "What evidence
currently belongs to this investigation?" It does not answer what the evidence
means, and it is not another evidence store or index.

The manifest is read-only and derived entirely from Sherlock application state
(workspace + evidence sources), verified against the ERIE EvidenceStore. ERIE
remains the owner of every evidence object.
"""

from __future__ import annotations

from sherlock.investigation import (
    InvestigationContext,
    evidence_canonical_id,
    require_context,
)
from sherlock.models import EvidenceManifest, ManifestEntry
from sherlock.validation import (
    ValidationIssue,
    ValidationResult,
)

__all__ = [
    "build_manifest",
    "list_manifest_entries",
    "inspect_manifest",
    "validate_manifest",
]


def _store_ids(context: InvestigationContext) -> set[str]:
    """Return the canonical identities of everything in the ERIE store.

    A single pass over the store. Callers resolve every membership check
    against this set instead of re-scanning the store once per evidence id
    (which made manifest builds quadratic in the size of the case).
    """
    return {
        evidence_canonical_id(evidence)
        for evidence in context.evidence_store.find("")
    }


def _is_in_store(store_ids: set[str], evidence_id: str) -> bool:
    return evidence_id in store_ids


def build_manifest(context: InvestigationContext | None) -> EvidenceManifest:
    """Build the complete evidence manifest for an investigation context."""
    context = require_context(context, "build a manifest for")

    workspace_ids = set(context.workspace.evidence_ids)
    source_ids_by_evidence: dict[str, set[str]] = {}
    all_ids: set[str] = set(workspace_ids)
    for source in context.workspace.sources:
        for evidence_id in source.evidence_ids:
            source_ids_by_evidence.setdefault(evidence_id, set()).add(source.source_id)
            all_ids.add(evidence_id)

    store_ids = _store_ids(context)
    entries: list[ManifestEntry] = []
    for evidence_id in sorted(all_ids):
        entries.append(
            ManifestEntry(
                evidence_id=evidence_id,
                source_ids=tuple(sorted(source_ids_by_evidence.get(evidence_id, ()))),
                available=_is_in_store(store_ids, evidence_id),
                registered=evidence_id in workspace_ids,
            )
        )

    return EvidenceManifest(
        entries=tuple(entries),
        evidence_count=len(entries),
        source_count=len(context.workspace.sources),
        integrity=all(entry.available and entry.registered for entry in entries),
    )


def list_manifest_entries(
    context: InvestigationContext | None,
) -> tuple[ManifestEntry, ...]:
    """Return the ordered manifest entries for an investigation context."""
    return build_manifest(context).entries


def validate_manifest(context: InvestigationContext | None) -> ValidationResult:
    """Validate the evidence manifest without raising.

    Detects and explicitly reports workspace references missing from the store,
    source references missing from the workspace or store, duplicate entries, and
    inconsistent inventory. Nothing is silently repaired.
    """
    if context is None:
        return ValidationResult.fail(
            ValidationIssue("missing_context", "InvestigationContext must not be null.")
        )

    issues: list[ValidationIssue] = []
    workspace_ids = set(context.workspace.evidence_ids)

    manifest = build_manifest(context)
    if len({entry.evidence_id for entry in manifest.entries}) != len(manifest.entries):
        issues.append(
            ValidationIssue(
                "duplicate_manifest_entry",
                "The manifest must contain each evidence identity at most once.",
            )
        )

    available_by_id = {entry.evidence_id: entry.available for entry in manifest.entries}
    for evidence_id in workspace_ids:
        if not available_by_id.get(evidence_id, False):
            issues.append(
                ValidationIssue(
                    "workspace_reference_missing_from_store",
                    f"Workspace references evidence {evidence_id!r} that is not "
                    "in the ERIE Evidence Store.",
                )
            )

    for source in context.workspace.sources:
        for evidence_id in source.evidence_ids:
            if evidence_id not in workspace_ids:
                issues.append(
                    ValidationIssue(
                        "source_reference_missing_from_workspace",
                        f"Source {source.source_name!r} references evidence "
                        f"{evidence_id!r} that is not registered in the workspace.",
                    )
                )
            if not available_by_id.get(evidence_id, False):
                issues.append(
                    ValidationIssue(
                        "source_reference_missing_from_store",
                        f"Source {source.source_name!r} references evidence "
                        f"{evidence_id!r} that is not in the ERIE Evidence Store.",
                    )
                )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))


def inspect_manifest(context: InvestigationContext | None) -> str:
    """Return a concise one-line status summary of the evidence manifest."""
    manifest = build_manifest(context)
    status_text = "valid" if manifest.integrity else "inconsistent"
    return (
        f"evidence manifest holds {manifest.evidence_count} evidence "
        f"reference(s) across {manifest.source_count} source(s); integrity "
        f"{status_text}."
    )
