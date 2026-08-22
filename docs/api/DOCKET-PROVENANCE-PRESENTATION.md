# Docket Provenance Frontend Presentation Contract

This document is a **frontend presentation contract**. It describes what
frontend code receives from the backend Docket provenance surfaces and the
minimum consistent presentation the frontend should guarantee. It is **not**
a backend behavior spec (see `docs/api/DOCKET-INDEX-FILTERS.md` and
`docs/api/DOCKET-INDEX-SCHEMA.md` for behavior and shape) and it is
**not** a frontend implementation spec.

The backend owns Docket identity and provenance. The frontend owns how
provenance references are presented. No Docket id, evidence ref, source ref,
retrieval context ref, derived output ref, custody node, or custody edge is
invented in the frontend: every id and ref is reference data returned by the
backend.

## 1. Scope

This contract covers the three backend surfaces that together let the
frontend present an answer's provenance:

```text
POST /api/cases/{case_id}/ask
GET /api/cases/{case_id}/dockets
GET /api/cases/{case_id}/dockets/{docket_id}/provenance
```

It also covers the presentation of the best-effort provenance envelope,
including the explicit `available=false` case.

## 2. Ask Provenance Payload

`POST /api/cases/{case_id}/ask` returns:

```json
{
  "question": "...",
  "status": "SUPPORTED" | "NO_SUPPORT",
  "answer": "...",
  "supporting_refs": ["evidence_..."],
  "claims": ["..."],
  "provenance": { ... }
}
```

The `provenance` field is best-effort but always present. Two shapes:

When Docket attachment succeeded:

```json
{
  "available": true,
  "docket_id": "docket_...",
  "custody": {
    "nodes": [{ "kind": "...", "ref_id": "..." }],
    "edges": [{ "kind": "...", "from": { ... }, "to": { ... } }],
    "missing_docket_ids": ["docket_..."]
  }
}
```

When Docket attachment failed or was unavailable:

```json
{
  "available": false,
  "reason": "not_created" | "docket_store_error" | "docket_not_found" | "docket_error"
}
```

The frontend must never assume `docket_id` or `custody` exists when
`available` is `false`. The frontend must never assume content lives in
`custody.nodes` or `custody.edges`: nodes and edges are reference-only
records (`kind` + `ref_id` only, no answer/source/evidence text).

## 3. Presentation Invariants

1. An `available=true` answer always exposes a `docket_id` carrying the
   `docket_` prefix.
2. An `available=false` answer never exposes `docket_id` or `custody`. It
   exposes an explicit `reason` token. The frontend must render the reason,
   not an empty chain.
3. `available=true` is not a guarantee of a populated custody chain. A root
   Docket with no parents serializes to an empty `nodes`/`edges` list and an
   empty `missing_docket_ids` list; the frontend must render that as a
   present-but-rooted provenance, not as a failure.
4. The answer text, status, supporting refs, and claims are independent of
   provenance. Provenance failure never changes the answer. The frontend must
   show the answer regardless of the provenance state.

## 4. Frontend Consumption Model

When the user asks a question and the answer returns:

- If `provenance.available` is `true`:
  - Present the answer.
  - Surface the Docket as a selectable provenance reference, carrying the
    `docket_id`.
  - Offer a drill-in to the Docket's detail view using the
    `docket_id` against
    `GET /api/cases/{case_id}/dockets/{docket_id}/provenance`.
- If `provenance.available` is `false`:
  - Present the answer.
  - Surface the `reason` token as the provenance state. Do not offer a
    Docket drill-in. Do not fabricate a missing chain.

The frontend should treat `docket_id` as opaque; it must not parse, prefix,
or reconstruct it. The only frontend-side operation on a `docket_id` is to
embed it verbatim in the Docket inspection URL.

## 5. Index and Inspection Presentation

`GET /api/cases/{case_id}/dockets` lists case-local Dockets as
reference-only records. Each entry carries `docket_id`, `target`,
`member_evidence_ids`, `source_ids`, `retrieval_context_id`,
`parent_docket_id`, `unresolved`, `derived_output_ids`, and `revision`.
The frontend may use these fields to render a Docket list, but it must not
treat any field in the entry as content. Reference fields are identifiers
only.

`GET /api/cases/{case_id}/dockets/{docket_id}/provenance` returns the same
`{ available, docket_id, custody }` shape as the ask path's provenance. The
list and the inspection are independent surfaces: an ask provenance and a
direct inspection of the same `docket_id` must report the same custody chain.

## 6. What the Frontend Presents (And Does Not Load)

The frontend may render:

- `docket_id` as a linkable, selectable reference.
- `custody.nodes` and `custody.edges` as a reference graph (kind + ref_id
  only).
- `custody.missing_docket_ids` as a warning list.
- The `target` field from a Docket index entry as a human-readable label for
  the Docket (it is the question that produced it, normalized by ERIE).

The frontend must never request, render, or reconstruct:

- Evidence content from a `member_evidence_ids` entry.
- Source content from a `source_ids` entry.
- Retrieval context content from a `retrieval_context_id` entry.
- Derived output content from a `derived_output_ids` entry.
- The answer object, the Docket object, or any ERIE Evidence object from a
  custody node or edge.

## 7. Presentation Boundary

Backend invariants:

```text
ERIE owns Docket identity, Docket models, Docket custody traversal, and
Docket provenance inspection.
Sherlock owns the provenance API surface and reference-only serialization.
```

Frontend obligation:

```text
The frontend renders references, never borrowed content. It links a
Docket id to the inspection endpoint. It never invents references or
reconstructs the custody chain locally.
```

## 8. Error and Unavailable Presentation

The `reason` tokens are stable and the frontend may branch on them in
presentation only:

```text
not_created       -> no Docket was attempted (e.g., no evidence)
docket_store_error -> the case-local Docket store is unavailable
docket_not_found  -> the Docket id was not present at inspection time
docket_error      -> an unspecified Docket error occurred
```

The frontend must present `reason` verbatim as a status label. It must not
translate an unavailable provenance into an empty chain, and it must not
retry the inspection inline (inspection is a single, explicit call driven by
the user selecting a Docket).

## 9. Non-Goals

This document does not:

- define backend route behavior (see OCME-021/022/023)
- define filter behavior (see OCME-024-028 and DOCKET-INDEX-FILTERS.md)
- define OpenAPI schema (see OCME-030 and DOCKET-INDEX-SCHEMA.md)
- prescribe UI layout, styling, or component structure
- change frontend implementation today

## 10. Stability Notes

The presentation contract is additive. The backend will not remove
`provenance`, `docket_id`, or `custody` from the ask response without a
companion brief. New `reason` tokens may be added without notice; the
frontend must treat an unknown token as a generic unavailable state.
