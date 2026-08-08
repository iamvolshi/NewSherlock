# Sherlock

> **Sherlock — Epistemic investigation application.**
>
> **Powered by ERIE.**

Sherlock is the flagship application built on ERIE, the Epistemic Reasoning &
Investigation Engine. It is an application, not the platform. It consumes
ERIE through stable interfaces — it never modifies ERIE.

## Relationship to ERIE

```
Sherlock
        │
────────────────────────────────────
ERIE Platform
────────────────────────────────────
ERIE Runtime
────────────────────────────────────
ERIE Engine
```

Sherlock owns application semantics only. A Sherlock application references a
Platform, an Application Host, and an Application Runtime by id — it never
owns them. No application code lives inside the ERIE repository.

## Status

- Sherlock Application Foundation — Complete
  - Deterministic identity (`sherlock_`/`workspace_`/`profile_` ids)
  - Immutable application models
  - Pure lifecycle operations
  - Non-raising validation
- ERIE Platform Binding (OCME-002) — Complete
  - Executable application entry point (`python -m sherlock run` / `sherlock run`)
  - Binds to ERIE Platform, Application Host, and Application Runtime through
    public interfaces only
  - Application startup, ERIE runtime context, validation, and clean shutdown
- Investigation Context (OCME-003) — Complete
  - Open/inspect/close an investigation context backed by real ERIE
    investigation and session objects (`sherlock investigate`)
  - Sherlock workspace references ERIE `investigation_`/`session_` ids only
  - Complete-boundary validation; deterministic and immutable
- Evidence Workspace (OCME-004) — Complete
  - Attach/detach/inspect/list canonical ERIE evidence references in a workspace
  - Sherlock stores references only (canonical `artifact_`/`canonical_` ids);
    ERIE remains the source of truth for evidence
  - Duplicate rejection, deterministic ordering, explicit validation
- Evidence Store (OCME-005) — Complete
  - Binds Sherlock to a real ERIE `EvidenceStore` resolved through the
    container (`erie.adapters.memory` / `register_memory_storage`)
  - `register`/`retrieve`/`list`/`remove` coordinate a working store while the
    workspace stays a synchronized validated view of canonical evidence ids
  - Existence-before-reference and workspace/store consistency are enforced
- Evidence Registration (OCME-006) — Complete
  - `register_investigator_evidence` transforms investigator-supplied content
    into a valid ERIE `Evidence` via ERIE's lifecycle (`create_source`,
    `create_artifact`, `canonicalize`) and registers it through the store
  - Canonical identity comes from ERIE's construction; Sherlock never derives
    or rewrites canonical ids
  - Duplicate registration surfaced explicitly
- Evidence Sources (OCME-007) — Complete
  - Investigator-facing `SherlockSource` organization (create/rename/attach/
    detach/list/inspect) grouping canonical ERIE evidence identities
  - Workspace maintains ordered sources and an active source; evidence
    membership is organized through sources
  - ERIE remains the authoritative owner of evidence and evidence semantics
- File Evidence Intake (OCME-008) — Complete
  - `register_file` accepts an investigator-supplied file, validates acquisition,
    reads it deterministically, preserves it as canonical ERIE evidence, and
    registers it in the ERIE EvidenceStore
  - Binary-safe: UTF-8 text is preserved as text; arbitrary binary is preserved
    losslessly as base64 within ERIE's str Evidence contract
  - Canonical identity is ERIE-produced; filename/location never determine identity
  - Optional Evidence Source attachment; atomic, explicit failure behavior
- Evidence Manifest (OCME-009) — Complete
  - `build_manifest`/`inspect_manifest`/`list_manifest_entries`/
    `validate_manifest` produce Sherlock's authoritative, read-only view of the
    investigation's evidence inventory
  - Derived from workspace + sources and verified against the ERIE EvidenceStore;
    detects orphaned/duplicate/inconsistent references explicitly
  - Integrity surfaced in investigation inspection
- Investigation Timeline (OCME-010) — Complete
  - Immutable, deterministic record of investigator-visible application events
    (opened/closed, source created/renamed, evidence registered/attached/
    detached, file registered)
  - Ordering derives from monotonic sequence numbers, not timestamps; each event
    carries a deterministic identity
  - Validation enforces unique event ids, gapless monotonic ordering, valid
    references, and investigation consistency
  - Timeline event count surfaced in investigation inspection
- Findings (OCME-011) — Complete
  - Investigator-owned conclusions supported by evidence: `create_finding`,
    `update_finding_statement`, `attach_evidence_to_finding`/`detach`,
    `attach_source_to_finding`/`detach`, `close_finding`, `inspect`/`list`
  - Findings reference canonical ERIE evidence and Sherlock Evidence Sources
    only; evidence stays owned by ERIE, and conclusions are never automatic
  - Draft/active/closed lifecycle; every operation records a timeline event
  - Validation enforces deterministic ids, valid status, canonical evidence,
    existing sources, duplicate rejection, and store consistency
- Claims (OCME-012) — Complete
  - Investigator-owned factual assertions: `create_claim`, `update_claim`,
    `attach_evidence_to_claim`/`detach`, `attach_source_to_claim`/`detach`,
    `close_claim`, `inspect`/`list`
  - Findings reference Claims (`attach_claim_to_finding`/`detach`); Claims
    reference evidence — evidence is observed, Claims are asserted, Findings
    conclude
  - Claims reference canonical ERIE evidence and Sherlock Sources only; never
    embed ERIE Evidence
  - Every operation records a timeline event; draft/active/closed lifecycle
- Relationships (OCME-013) — Complete
  - Explicit investigator-defined relationships between Claims, Findings,
    Evidence, and Evidence Sources (`create_relationship`,
    `update_relationship_notes`, `close_relationship`, `inspect`/`list`)
  - Relationship types: supports, contradicts, related_to, derived_from,
    references, supersedes (extensible)
  - Deterministic `relationship_` ids; endpoint existence, supported kinds,
    canonical evidence, no self-reference, and duplicate rejection enforced
  - Relationship count surfaced in investigation inspection; ERIE never infers
    relationships
- Collections (OCME-014) — Complete
  - Investigator-owned working sets organizing Claims, Findings, Relationships,
    Evidence, and Evidence Sources (`create_collection`, `rename_collection`,
    `update_collection_description`, `add_member`/`remove_member`,
    `close_collection`, `inspect`/`list`)
  - `CollectionMember` stores only a kind and a referenced identity; never
    embeds ERIE Evidence
  - Deterministic `collection_` ids, unique names, member existence, and
    duplicate rejection enforced; collections imply no semantic meaning
  - Collection count surfaced in investigation inspection
- Persistence (OCME-015) — Complete
  - Durable `FileSherlockRepository` implements the `SherlockRepository` port
    for Sherlock-owned state only (deterministic, versioned, inspectable JSON;
    never ERIE Evidence)
  - `save` validates the full investigation context and persists state plus a
    small ERIE recovery envelope; `load` reconstructs the immutable workspace,
    recovers the ERIE investigation/session through ERIE's public lifecycle,
    reconnects ERIE's durable `FileEvidenceStore`, and verifies every canonical
    evidence reference
  - `start(..., evidence_store_path=...)` explicitly selects ERIE's durable
    file-backed evidence store; memory remains for ephemeral/test use
  - Save/load never append timeline events; nothing is silently repaired
- Depends on ERIE Engine v1.0 (Locked), Runtime v1.0, Platform v1.0

## Running

Start Sherlock bound to ERIE, verify its binding, then shut down cleanly:

```
python -m sherlock run
```

Open an ERIE-backed investigation context (start, open, inspect, close, shut down):

```
python -m sherlock investigate --workspace default --investigation "case name"
```

Register an investigator-supplied file as canonical ERIE evidence and organize it
into a source:

```
python -m sherlock investigate \
  --create-source Documents \
  --register-file ./fixture.txt --source Documents \
  --build-manifest --validate-manifest \
  --list-events --inspect-timeline --validate-timeline
```

Save an investigation, then load it in a genuinely new process:

```
python -m sherlock investigate \
  --evidence-store ./erie-store.json --save ./sherlock-repo.json \
  --create-source Email --evidence "doc A" \
  --create-claim "The transfer occurred." --claim-evidence "canonical_..." \
  --create-finding "The account was altered." --finding-claim "claim_..." \
  --relationship derived_from claim "claim_..." evidence "canonical_..." \
  --create-collection "Financial" --collection-member "claim:claim_..."

python -m sherlock investigate \
  --evidence-store ./erie-store.json --load ./sherlock-repo.json \
  --inspect-source --build-manifest --validate-manifest --validate-timeline \
  --inspect-claim "claim_..." --inspect-finding "finding_..." \
  --inspect-relationship "relationship_..." --inspect-collection "collection_..."
```

See `sherlock --help` for options. ERIE is a dependency and is never modified.

## Repository Layout

```
README.md        entry point
LICENSE
.gitignore
pyproject.toml   package manifest
src/sherlock/    application source (package root)
tests/           all tests
```

## License

Closed-source proprietary. All rights reserved. Commercial licensing only.
See [LICENSE](LICENSE).
