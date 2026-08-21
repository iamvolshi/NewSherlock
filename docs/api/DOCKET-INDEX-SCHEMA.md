# Docket Index OpenAPI-Style Schema

This document is OpenAPI-style documentation. It is not generated from
FastAPI and is not a runtime OpenAPI file.

The prose contract lives in `docs/api/DOCKET-INDEX-FILTERS.md`.

## 1. Scope

This document describes the request and response shapes for:

```text
GET /api/cases/{case_id}/dockets
GET /api/cases/{case_id}/dockets/{docket_id}/provenance
```

The Docket index is a reference-only discovery surface.
The Docket provenance endpoint is an inspection surface for one Docket.

## 2. Paths

```yaml
paths:
  /api/cases/{case_id}/dockets:
    get:
      summary: List case-local Dockets
      description: >
        Returns reference-only Docket index records for one case.
        Optional query parameters narrow results by stored Docket fields.
      parameters:
        - $ref: "#/components/parameters/CaseIdPath"
        - $ref: "#/components/parameters/TargetQuery"
        - $ref: "#/components/parameters/UnresolvedQuery"
        - $ref: "#/components/parameters/StatusQuery"
        - $ref: "#/components/parameters/SourceIdQuery"
        - $ref: "#/components/parameters/EvidenceIdQuery"
        - $ref: "#/components/parameters/ParentDocketIdQuery"
        - $ref: "#/components/parameters/HasParentQuery"
        - $ref: "#/components/parameters/RevisionQuery"
        - $ref: "#/components/parameters/RetrievalContextIdQuery"
        - $ref: "#/components/parameters/HasRetrievalContextQuery"
        - $ref: "#/components/parameters/DerivedOutputIdQuery"
        - $ref: "#/components/parameters/HasDerivedOutputsQuery"
      responses:
        "200":
          $ref: "#/components/responses/DocketIndexOk"
        "400":
          $ref: "#/components/responses/BadRequest"
        "404":
          $ref: "#/components/responses/NotFound"

  /api/cases/{case_id}/dockets/{docket_id}/provenance:
    get:
      summary: Inspect one Docket provenance chain
      description: >
        Returns reference-only provenance inspection for one stored case-local Docket.
        This is separate from the Docket index listing surface.
      parameters:
        - $ref: "#/components/parameters/CaseIdPath"
        - $ref: "#/components/parameters/DocketIdPath"
      responses:
        "200":
          $ref: "#/components/responses/DocketProvenanceOk"
        "400":
          $ref: "#/components/responses/BadRequest"
        "404":
          $ref: "#/components/responses/NotFound"
```

Only `GET` exists on both paths. No POST/PUT/DELETE surface is defined here.

## 3. Parameters

Path parameters:

```yaml
CaseIdPath:
  name: case_id
  in: path
  required: true
  schema:
    type: string
  description: Stable Sherlock case identifier.

DocketIdPath:
  name: docket_id
  in: path
  required: true
  schema:
    type: string
    pattern: "^docket_"
  description: ERIE Docket identifier to inspect.
```

Query parameters (all optional; all supplied filters compose as AND):

```yaml
TargetQuery:
  name: target
  in: query
  required: false
  schema:
    type: string
    minLength: 1
  description: Exact match against stored Docket.target after strip().lower().

UnresolvedQuery:
  name: unresolved
  in: query
  required: false
  schema:
    type: string
    enum: ["true", "false"]
  description: Filters by whether Docket.unresolved is empty or non-empty.

StatusQuery:
  name: status
  in: query
  required: false
  schema:
    type: string
    enum: ["resolved", "unresolved"]
  description: Derived alias over unresolved state. No stored status field exists.

SourceIdQuery:
  name: source_id
  in: query
  required: false
  schema:
    type: string
    minLength: 1
  description: Exact membership in Docket.source_ids. Stripped but not lowercased.

EvidenceIdQuery:
  name: evidence_id
  in: query
  required: false
  schema:
    type: string
    minLength: 1
  description: Exact membership in Docket.member_evidence_ids. Stripped but not lowercased.

ParentDocketIdQuery:
  name: parent_docket_id
  in: query
  required: false
  schema:
    type: string
    pattern: "^docket_"
  description: Exact equality with Docket.parent_docket_id. Parent is not loaded or verified.

HasParentQuery:
  name: has_parent
  in: query
  required: false
  schema:
    type: string
    enum: ["true", "false"]
  description: Filters by whether Docket.parent_docket_id is null.

RevisionQuery:
  name: revision
  in: query
  required: false
  schema:
    type: integer
    minimum: 0
  description: Exact equality with Docket.revision.

RetrievalContextIdQuery:
  name: retrieval_context_id
  in: query
  required: false
  schema:
    type: string
    minLength: 1
  description: Exact equality with Docket.retrieval_context_id. Context is not loaded.

HasRetrievalContextQuery:
  name: has_retrieval_context
  in: query
  required: false
  schema:
    type: string
    enum: ["true", "false"]
  description: Filters by whether Docket.retrieval_context_id is null.

DerivedOutputIdQuery:
  name: derived_output_id
  in: query
  required: false
  schema:
    type: string
    minLength: 1
  description: Exact membership in Docket.derived_output_ids. Output is not loaded.

HasDerivedOutputsQuery:
  name: has_derived_outputs
  in: query
  required: false
  schema:
    type: string
    enum: ["true", "false"]
  description: Filters by whether Docket.derived_output_ids is empty or non-empty.
```

Note: although OpenAPI schema types may show booleans or integers, the HTTP
query parser receives strings. The route validates boolean flags as
`true|false` strings and `revision` as a strict base-10 integer.

## 4. Schemas

```yaml
components:
  schemas:

    DocketIndexResponse:
      type: object
      required:
        - case_id
        - count
        - dockets
      properties:
        case_id:
          type: string
        count:
          type: integer
          minimum: 0
        dockets:
          type: array
          items:
            $ref: "#/components/schemas/DocketIndexEntry"
        filter:
          $ref: "#/components/schemas/DocketIndexFilter"
      additionalProperties: false

    DocketIndexEntry:
      type: object
      required:
        - docket_id
        - target
        - member_evidence_ids
        - source_ids
        - retrieval_context_id
        - parent_docket_id
        - unresolved
        - derived_output_ids
        - revision
      properties:
        docket_id:
          type: string
          pattern: "^docket_"
        target:
          type: string
        member_evidence_ids:
          type: array
          items:
            type: string
        source_ids:
          type: array
          items:
            type: string
        retrieval_context_id:
          oneOf:
            - type: string
            - type: "null"
        parent_docket_id:
          oneOf:
            - type: string
              pattern: "^docket_"
            - type: "null"
        unresolved:
          type: array
          items:
            type: string
        derived_output_ids:
          type: array
          items:
            type: string
        revision:
          type: integer
          minimum: 0
      additionalProperties: false

    DocketIndexFilter:
      type: object
      properties:
        target:
          type: string
        unresolved:
          type: boolean
        status:
          type: string
          enum: ["resolved", "unresolved"]
        source_id:
          type: string
        evidence_id:
          type: string
        parent_docket_id:
          type: string
          pattern: "^docket_"
        has_parent:
          type: boolean
        revision:
          type: integer
          minimum: 0
        retrieval_context_id:
          type: string
        has_retrieval_context:
          type: boolean
        derived_output_id:
          type: string
        has_derived_outputs:
          type: boolean
      additionalProperties: false

    DocketProvenanceResponse:
      type: object
      required:
        - available
        - docket_id
        - custody
      properties:
        available:
          type: boolean
          const: true
        docket_id:
          type: string
          pattern: "^docket_"
        custody:
          $ref: "#/components/schemas/DocketCustody"
      additionalProperties: false

    DocketCustody:
      type: object
      required:
        - nodes
        - edges
        - missing_docket_ids
      properties:
        nodes:
          type: array
          items:
            $ref: "#/components/schemas/DocketCustodyNode"
        edges:
          type: array
          items:
            $ref: "#/components/schemas/DocketCustodyEdge"
        missing_docket_ids:
          type: array
          items:
            type: string
            pattern: "^docket_"
      additionalProperties: false

    DocketCustodyNode:
      type: object
      required:
        - kind
        - ref_id
      properties:
        kind:
          type: string
        ref_id:
          type: string
      additionalProperties: false

    DocketCustodyEdge:
      type: object
      required:
        - kind
        - from
        - to
      properties:
        kind:
          type: string
        from:
          $ref: "#/components/schemas/DocketCustodyNode"
        to:
          $ref: "#/components/schemas/DocketCustodyNode"
      additionalProperties: false

    ErrorResponse:
      type: object
      required:
        - detail
      properties:
        detail:
          type: string
      additionalProperties: true
```

`DocketIndexResponse.filter` is present only on filtered responses; it is
intentionally not listed under `required`. FastAPI may return validation
details as structured JSON in some cases. `ErrorResponse` records the
Sherlock-owned error contract at a useful level, not every
framework-generated detail shape.

## 5. Responses

```yaml
DocketIndexOk:
  description: Docket index response.
  content:
    application/json:
      schema:
        $ref: "#/components/schemas/DocketIndexResponse"

DocketProvenanceOk:
  description: Docket provenance inspection response.
  content:
    application/json:
      schema:
        $ref: "#/components/schemas/DocketProvenanceResponse"

BadRequest:
  description: Invalid filter value, malformed Docket id, broken Docket store, or conflicting filters.
  content:
    application/json:
      schema:
        $ref: "#/components/schemas/ErrorResponse"

NotFound:
  description: Unknown case or absent Docket.
  content:
    application/json:
      schema:
        $ref: "#/components/schemas/ErrorResponse"
```

## 6. Error Responses

400 Bad Request:

```text
- invalid boolean token
- invalid status token
- empty reference filter
- malformed parent_docket_id
- malformed docket_id for direct provenance inspection
- negative revision
- non-integer revision
- conflicting unresolved/status filters
- conflicting parent_docket_id/has_parent filters
- conflicting retrieval_context_id/has_retrieval_context filters
- conflicting derived_output_id/has_derived_outputs filters
- unreadable or invalid Docket store
```

404 Not Found:

```text
- unknown case
- direct provenance inspection requested a Docket id not present in that
  case-local Docket repository
```

Empty results:

A valid filter with no matching Dockets returns 200 with count 0.

## 7. Examples

Unfiltered index:

```http
GET /api/cases/case_123/dockets
```

```json
{
  "case_id": "case_123",
  "count": 1,
  "dockets": [
    {
      "docket_id": "docket_abc",
      "target": "where did sam travel?",
      "member_evidence_ids": ["evidence_1"],
      "source_ids": ["source_1"],
      "retrieval_context_id": "retrieval_1",
      "parent_docket_id": null,
      "unresolved": [],
      "derived_output_ids": ["output_1"],
      "revision": 1
    }
  ]
}
```

Filtered index:

```http
GET /api/cases/case_123/dockets?status=unresolved&has_parent=false
```

```json
{
  "case_id": "case_123",
  "count": 0,
  "dockets": [],
  "filter": {
    "status": "unresolved",
    "has_parent": false
  }
}
```

Direct provenance inspection:

```http
GET /api/cases/case_123/dockets/docket_abc/provenance
```

```json
{
  "available": true,
  "docket_id": "docket_abc",
  "custody": {
    "nodes": [
      {
        "kind": "docket",
        "ref_id": "docket_abc"
      }
    ],
    "edges": [],
    "missing_docket_ids": []
  }
}
```

Bad request example:

```http
GET /api/cases/case_123/dockets?unresolved=true&status=resolved
```

```json
{
  "detail": "conflicting filters: unresolved and status disagree."
}
```

Not found example:

```http
GET /api/cases/case_missing/dockets
```

```json
{
  "detail": "case not found"
}
```

Exact error wording is illustrative, not locked; tests do not pin every
message string.

## 8. Non-Goals

This document does not introduce:

- a generated OpenAPI file
- FastAPI schema generation
- route behavior changes
- response behavior changes
- new filters
- frontend integration
- SDK generation
- provenance semantics beyond the existing reference-only contract

## 9. Maintenance Rules

When a Docket index filter changes, update both:

```text
docs/api/DOCKET-INDEX-FILTERS.md
docs/api/DOCKET-INDEX-SCHEMA.md
```

The prose contract explains meaning.
The schema contract explains request/response shape.

Do not let schema documentation become more authoritative than ERIE's actual
Docket model.
