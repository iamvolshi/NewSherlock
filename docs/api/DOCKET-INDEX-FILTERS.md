# Docket Index Filter Contract

## 1. Purpose

The Docket index endpoint lets a caller discover case-local ERIE Docket
records before inspecting one specific Docket.

The endpoint returns references and metadata only.
It does not return evidence content, source content, answer content,
retrieval context content, or derived output content.

## 2. Endpoint

```http
GET /api/cases/{case_id}/dockets
```

```http
GET /api/cases/{case_id}/dockets/{docket_id}/provenance
```

`/dockets` lists and filters Dockets.
`/dockets/{docket_id}/provenance` inspects one Docket.

Listing and inspection are separate surfaces. This document covers the index
(listing/filtering) surface; the provenance surface is described only in
terms of its relationship to it (section 13).

## 3. Authority Boundary

ERIE owns Docket identity, Docket models, Docket repository behavior,
Docket custody traversal, and Docket provenance inspection.

Sherlock owns only the application API surface and serialization of
reference-only payloads.

Sherlock does not invent Docket ids, evidence refs, source refs, retrieval
context refs, derived output refs, parent refs, custody nodes, or custody
edges. Every id and ref in a response is stored data produced by ERIE.

## 4. Response Shape

Unfiltered:

```json
{
  "case_id": "case_...",
  "count": 2,
  "dockets": []
}
```

Filtered:

```json
{
  "case_id": "case_...",
  "count": 1,
  "dockets": [],
  "filter": {
    "target": "where did sam travel?"
  }
}
```

The `filter` block appears only when one or more filters are supplied.
It echoes each supplied filter in normalized form (booleans as JSON
booleans, revision as a JSON number, references stripped, `target`
lowercased).

## 5. Docket Index Entry

Each entry in `dockets` is one serialized case-local Docket record:

```json
{
  "docket_id": "docket_...",
  "target": "where did sam travel?",
  "member_evidence_ids": ["evidence_..."],
  "source_ids": ["source_..."],
  "retrieval_context_id": "retrieval_...",
  "parent_docket_id": null,
  "unresolved": [],
  "derived_output_ids": ["output_..."],
  "revision": 1
}
```

These are Docket model fields only.
Tuples are serialized as JSON arrays.
No custody chain is included in index entries.

## 6. Supported Filters

```text
target=<target>
unresolved=true|false
status=resolved|unresolved
source_id=<ref>
evidence_id=<ref>
parent_docket_id=<docket_id>
has_parent=true|false
revision=<integer>
retrieval_context_id=<ref>
has_retrieval_context=true|false
derived_output_id=<ref>
has_derived_outputs=true|false
```

All filters are optional.
All supplied filters compose as AND.

## 7. Filter Semantics

| Filter                        | Meaning                                                            |
| ----------------------------- | ------------------------------------------------------------------ |
| `target`                      | Exact match against stored `Docket.target` after `strip().lower()` |
| `unresolved=true`             | Dockets where `Docket.unresolved` is non-empty                     |
| `unresolved=false`            | Dockets where `Docket.unresolved` is empty                         |
| `status=unresolved`           | Derived alias for `unresolved=true`                                |
| `status=resolved`             | Derived alias for `unresolved=false`                               |
| `source_id`                   | Exact membership in stored `Docket.source_ids`                     |
| `evidence_id`                 | Exact membership in stored `Docket.member_evidence_ids`            |
| `parent_docket_id`            | Exact equality with stored `Docket.parent_docket_id`               |
| `has_parent=true`             | Dockets where `parent_docket_id` is not `null`                     |
| `has_parent=false`            | Dockets where `parent_docket_id` is `null`                         |
| `revision`                    | Exact equality with stored `Docket.revision`                       |
| `retrieval_context_id`        | Exact equality with stored `Docket.retrieval_context_id`           |
| `has_retrieval_context=true`  | Dockets where `retrieval_context_id` is not `null`                 |
| `has_retrieval_context=false` | Dockets where `retrieval_context_id` is `null`                     |
| `derived_output_id`           | Exact membership in stored `Docket.derived_output_ids`             |
| `has_derived_outputs=true`    | Dockets where `derived_output_ids` is non-empty                    |
| `has_derived_outputs=false`   | Dockets where `derived_output_ids` is empty                        |

There is no stored Docket status field; `status` is a derived alias over the
same state as `unresolved`. No filter loads referenced objects — equality and
membership are evaluated against stored fields only.

## 8. Validation Rules

`target`:

- stripped and lowercased
- empty target is rejected

Reference ids:

- stripped only
- never lowercased
- empty or whitespace-only values are rejected

Reference-id filters:

```text
source_id
evidence_id
parent_docket_id
retrieval_context_id
derived_output_id
```

Parent-specific rule:

`parent_docket_id` must be a valid `docket_` id shape.
The parent Docket is not loaded or verified.

Boolean flags:

```text
unresolved
has_parent
has_retrieval_context
has_derived_outputs
```

Accepted (matching is case-insensitive):

```text
true
false
```

Rejected:

```text
yes
no
1
0
maybe
empty
whitespace-only
```

Revision:

`revision` must be a base-10 integer.
0 and positive integers are accepted by the API.
negative numbers, floats, empty values, whitespace-only values, and
non-numeric values are rejected.

Current ERIE Docket model instances use revision >= 1, so revision=0 is
accepted by the API but normally returns an empty result unless older or
test data exists.

Invalid values are rejected with HTTP 400 before any listing occurs.

## 9. Conflict Rules

A specific reference combined with a contradicting presence flag, or two
filters that disagree about unresolved state, are conflicts:

```text
unresolved=true + status=resolved
→ 400

unresolved=false + status=unresolved
→ 400

parent_docket_id=<id> + has_parent=false
→ 400

retrieval_context_id=<ref> + has_retrieval_context=false
→ 400

derived_output_id=<ref> + has_derived_outputs=false
→ 400
```

Allowed pairs:

```text
parent_docket_id=<id> + has_parent=true
→ allowed

retrieval_context_id=<ref> + has_retrieval_context=true
→ allowed

derived_output_id=<ref> + has_derived_outputs=true
→ allowed
```

Conflicts are deterministic input errors: they never fall back to partial
filtering.

## 10. Composition Rules

All supplied filters compose as AND filters.
No filter triggers lineage traversal, retrieval replay, source expansion,
evidence expansion, or semantic search.

Example:

```http
GET /api/cases/case_123/dockets?target=zebra&status=unresolved&source_id=source_A&has_parent=false
```

Meaning:

Return case-local Dockets whose stored target is `zebra`, whose unresolved
refs are non-empty, whose source_ids contains `source_A`, and whose
parent_docket_id is null.

Results are always sorted deterministically by `docket_id` ascending after
filtering.

## 11. Empty Results

Known case + valid filters + no matching Dockets
→ 200 with count 0 and an empty dockets array

404 is not returned for:

```text
missing source ref
missing evidence ref
missing parent ref
missing retrieval context ref
missing derived output ref
revision with no matches
target with no matches
```

404 is only for missing/unknown cases.

## 12. What This Endpoint Does Not Do

The Docket index endpoint does not:

- run reasoning
- run retrieval
- replay retrieval
- call /ask
- call Docket provenance inspection
- compute custody chains
- load evidence content
- load source content
- load retrieval context content
- load derived output content
- load files
- look up parent Dockets
- verify parent existence
- validate refs against external stores
- reconstruct revision history
- infer latest revisions
- expand source/evidence relationships
- perform fuzzy search
- perform semantic search
- create Dockets
- save Dockets
- attach Dockets to answers
- create answer ids
- create answer history

## 13. Provenance Surface Relationship

```text
POST /api/cases/{case_id}/ask
→ creates/returns answer + additive Docket provenance when available

GET /api/cases/{case_id}/dockets
→ discovers case-local Dockets through reference-only index records

GET /api/cases/{case_id}/dockets?...filters...
→ narrows Docket candidates by stored metadata/reference fields

GET /api/cases/{case_id}/dockets/{docket_id}/provenance
→ inspects one Docket through ERIE custody traversal boundaries
```

Listing is discovery.
Inspection is explanation.

## 14. Examples

List all case-local Dockets:

```http
GET /api/cases/case_123/dockets
```

Filter by target (URL-encoded, matched after strip+lower):

```http
GET /api/cases/case_123/dockets?target=where%20did%20sam%20travel
```

Only Dockets with unresolved refs:

```http
GET /api/cases/case_123/dockets?status=unresolved
```

Narrow by source and evidence membership:

```http
GET /api/cases/case_123/dockets?source_id=source_A&evidence_id=evidence_B
```

Root-level first-revision Dockets:

```http
GET /api/cases/case_123/dockets?has_parent=false&revision=1
```

Context-bearing Dockets that produced at least one derived output:

```http
GET /api/cases/case_123/dockets?retrieval_context_id=retrieval_A&has_derived_outputs=true
```

Inspect one Docket (separate surface):

```http
GET /api/cases/case_123/dockets/docket_abc/provenance
```

## 15. Stability Notes

This contract is backend-only.
The frontend does not depend on these filters yet.
The endpoint is additive over the OCME-023 Docket index shape.
Unfiltered response shape remains stable.
Filtered responses add only a `filter` block.
Docket entries remain reference-only.

Future filters must remain deterministic stored-field filters unless a later
OCME explicitly introduces another surface.
