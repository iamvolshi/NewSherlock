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
- Retrieval (OCME-016) — Complete
  - `retrieve(context, query, limit)` coordinates an investigator query through
    ERIE's concrete `Retriever` (resolved at startup against the same evidence
    store) and returns a `RetrievalResultView` of canonical references
  - Results are reconciled against the active investigation's Evidence Manifest:
    evidence that exists in the shared ERIE store but belongs to another
    investigation is excluded
  - Retrieval is read-only (no mutation of evidence, sources, manifest, claims,
    findings, relationships, collections, or timeline) and manufactures no
    scores, ranking, or explanations
  - Works with memory and durable file stores, including after OCME-015 restart
- Evidence Reasoning (OCME-017) — Complete
  - `reason(context, question, limit)` runs Sherlock's first executable EpiRAG
    path: retrieve through ERIE → scope to the investigation → resolve the
    corresponding ERIE Evidence → build an `EvidenceSet` → submit an
    `InferenceRequest` through ERIE's concrete `ReasoningEngine` → return an
    evidence-grounded `ReasoningResultView`
  - Results expose the question, ERIE's output, ordered canonical supporting
    references, and ERIE-produced claims; nothing is manufactured (no
    confidence, citations, or explanations)
  - A question with zero investigation-scoped evidence returns an explicit
    `NO_SUPPORT` result without invoking the engine
  - Reasoning is read-only: no automatic Claims/Findings, no case mutation, no
    timeline event; result evidence integrity is validated
  - Works after durable restart (evidence recovered from ERIE, never from
    Sherlock persistence)
- Case Report (OCME-018) — Complete
  - `build_report(context)` constructs a deterministic, read-only Case Report
    from validated investigation state: Investigation, Evidence Summary
    (manifest projection), Sources, Claims, Findings, Relationships,
    Collections, and Timeline in canonical sequence
  - The report references existing Sherlock models only (no duplicated
    semantics, no ERIE Evidence embedded), and never injects OCME-017 reasoning
    output
  - Construction validates the context, manifest, timeline, and every ERIE
    evidence reference; missing evidence is a hard integrity failure
  - `render_report(report)` produces a plain deterministic Markdown rendering
    for backend verification; no visual design
  - Deterministic across OCME-015 durable restart
- Application API Boundary (OCME-019) — Complete
  - A minimal HTTP layer (`sherlock serve`) exposes the existing Sherlock
    services as a stable application API; the frontend calls it instead of
    simulating data
  - Surface: `GET /api/health`, `POST /api/cases`, `GET /api/cases`,
    `GET /api/cases/{id}`, `POST /api/cases/{id}/evidence`,
    `GET /api/cases/{id}/manifest`, `POST /api/cases/{id}/retrieve`,
    `POST /api/cases/{id}/ask`, `POST /api/cases/{id}/report`, plus the OCME-020
    case-library commands `POST /api/cases/{id}/open`,
    `POST /api/cases/{id}/save`, `POST /api/cases/{id}/close`
  - The API owns no investigative state: it holds an in-process registry of open
    investigation contexts and forwards to the existing services (open,
    register file, manifest, retrieve, reason, build report)
  - All `POST /api/cases/{id}/evidence` uploads auto-save, so newly registered
    evidence survives process restart through the case library
  - Explicit failures: invalid input / missing case return 4xx; duplicate
    evidence returns 409; the report hard-fails on missing ERIE evidence
  - The frontend is served from the same origin; the browser talks only to the
    API and renders backend-owned case snapshot, manifest, retrieval, reasoning,
    and report
  - No new Sherlock semantics, no duplicated ERIE Evidence, no manufactured
    reasoning, confidence, citations, ranking, or summaries
- Durable Case Library (OCME-020) — Complete
  - `CaseLibrary` persists cases durably via the existing OCME-015
    `FileSherlockRepository`, keyed by the stable Sherlock application id
  - Surface: `GET /api/cases` lists saved cases; `GET /api/cases/{id}` reads a
    case snapshot; `POST /api/cases/{id}/save` persists to disk;
    `POST /api/cases/{id}/close` finalizes state (COMPLETED) and persists;
    `POST /api/cases/{id}/open` reloads a persisted case into the open registry
  - ERIE evidence is recovered from its own durable `FileEvidenceStore`
    (`erie-store.json`), never duplicated by Sherlock; a case whose evidence is
    not in the reconnected store fails explicitly (4xx) on open rather than
    silently repairing state
  - Cases and their ERIE evidence survive process restart: `sherlock serve
    --case-store ./<root>` reopens the same cases and evidence
- Docket Provenance Surfaces (OCME-021 through OCME-028) — Complete
  - `/ask` returns answer + additive Docket provenance when available
  - `/dockets` lists case-local Dockets as reference-only records
  - `/dockets/{docket_id}/provenance` inspects one Docket through ERIE custody boundaries
  - `/dockets` supports deterministic metadata/reference filters over stored Docket fields
  - Sherlock transports ERIE Docket provenance; ERIE remains the authority
- Docket Provenance Presentation (OCME-034) — Complete
  - `docs/api/DOCKET-PROVENANCE-PRESENTATION.md` defines the frontend presentation contract
  - `/ask` provenance rendered as a reference-only docket badge in the chat (available/unavailable)
  - Clickable `docket_id` badge drills into `/dockets/{docket_id}/provenance` (reference-only custody summary)
  - No borrowed evidence/source/answer/retrieval/derived-output content is rendered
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

Reason over investigation-scoped evidence through ERIE:

```
python -m sherlock investigate \
  --evidence "The contract was signed on June 4." \
  --evidence "The payment was issued on June 12." \
  --ask "June" --ask "aircraft"
```

Build a deterministic case report and save/load across processes:

```
python -m sherlock investigate --evidence-store ./erie-store.json --save ./repo.json \
  --evidence "The contract was signed on June 4." --create-claim "The transfer occurred."

python -m sherlock investigate --evidence-store ./erie-store.json --load ./repo.json \
  --build-report
```

See `sherlock --help` for options. ERIE is a dependency and is never modified.

## Running the application

Start Sherlock as a local application — the API server and the frontend are
served from the same origin:

```
python -m sherlock serve
```

Then open <http://127.0.0.1:8000> in a browser. The frontend creates a case,
uploads evidence through the API, renders the backend evidence manifest, sends
retrieval and reasoning queries, and renders the deterministic case report.

Pass `--host`/`--port` to change the bind, `--case-store PATH` to persist cases
durably across process restarts (default `./.sherlock`), and
`--evidence-store PATH` to use a durable ERIE EvidenceStore shared across cases
(default is in-memory for the session):

```
python -m sherlock serve --port 8080 --case-store ./sherlock-data --evidence-store ./erie-store.json
```

With `--case-store`, the case library at `<case-store>/cases/` holds one
recoverable case file per investigation; reopen `sherlock serve` with the same
`--case-store` to list the same cases, and open a saved case with
`POST /api/cases/{id}/open`. Cases whose ERIE evidence is not in the
reconnected evidence store fail explicitly on open rather than silently
repairing state.

ERIE is a dependency and is never modified.

Docket index filter contract:
[docs/api/DOCKET-INDEX-FILTERS.md](docs/api/DOCKET-INDEX-FILTERS.md)

Docket index OpenAPI-style schema:
[docs/api/DOCKET-INDEX-SCHEMA.md](docs/api/DOCKET-INDEX-SCHEMA.md)

Docket provenance presentation contract:
[docs/api/DOCKET-PROVENANCE-PRESENTATION.md](docs/api/DOCKET-PROVENANCE-PRESENTATION.md)

## Architecture

```
Frontend (index.html, src/app.js, src/styles.css)
        │  HTTP / JSON
        ▼
Sherlock API (sherlock/api.py — thin adapter, no investigative state)
        │
        ▼
Existing Sherlock services (open, register_file, manifest, retrieve,
reason, build_report)
        │
        ▼
ERIE interfaces → ERIE evidence / retrieval / reasoning
```

Sherlock remains authoritative: the frontend only displays, requests, and
submits actions; it owns no case truth, evidence identity, manifest state,
claims, findings, relationships, collections, reasoning output, or report
state. Its only state is temporary UI state (selected drawer, search text,
open/closed drawers).

## KATIE Write Bridge (TRIFACTA)

After `register_file` registers a file as canonical ERIE evidence, Sherlock
can also mirror it into the TRIFACTA K-record (`src/sherlock/katie_writer.py`):
one KATIE account per ingested source file (`acct-sherlock-<slug>`), with the
file's source name, ERIE evidence id, and content written as fields at
authority 2 (machine-ingested). The bridge is off unless configured:

```
TRIFACTA_API_URL=https://trifacta-api.onrender.com   # default when unset
TRIFACTA_API_KEY=<key>                               # sent as X-API-Key
GOOGLE_ID_TOKEN=<token>                              # optional, sent as Bearer
TRIFACTA_ACCOUNT_PREFIX=<prefix>                     # optional, prepended to account ids
```

The bridge runs only when the URL and (`TRIFACTA_API_KEY` or
`GOOGLE_ID_TOKEN`) are set. Unset them to disable it; Sherlock then behaves
exactly as before, with no API calls. A failed KATIE write is reported in the
result object and can never break or roll back the ERIE registration.

## Development Gates

No hosted CI (cost). Before pushing, run the gates locally:

```
python tools/gates.py
```

This runs `ruff check src tests`, strict `mypy src/sherlock tests`, and
the full test suite, stopping at the first failure.

## Repository Layout

```
README.md        entry point
LICENSE
.gitignore
pyproject.toml   package manifest
src/sherlock/    application source (package root)
tests/           all tests
docs/            backend/API contract documentation
```

## License

Closed-source proprietary. All rights reserved. Commercial licensing only.
See [LICENSE](LICENSE).
