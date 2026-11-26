# Sherlock search service: HTTP contract

Sherlock is a search service the Hackenstein app calls. The app never shows
Sherlock to the user as a separate tool. Everything is JSON over HTTP.

Local base URL: `http://127.0.0.1:8090` (port 8090, see "Run it").
Hosted base URL: set by Render (`https://<service>.onrender.com`). Routes
below are appended to the base URL. All routes live under `/api/search`.

## Auth and CORS

- If env `SHERLOCK_SEARCH_API_KEY` is set, every route except `GET /api/search/health`
  needs header `X-API-Key: <value>`. If unset, the service is open (local use).
- CORS: env `SHERLOCK_SEARCH_CORS_ORIGINS` is a comma list of allowed origins.
  Unset means `*` (no credentials). Preflight `OPTIONS` answers 200/204.

## Order of work (enforced)

For a case Sherlock works in this order. Later steps return **409** until earlier
ones are done.

1. `overview`: 50,000-foot view of the whole corpus.
2. `nouns`: the subject/noun list.
3. `graph`: relationships between subjects.
4. then `retrieve` / `ask` / `batch` work.

`POST .../load` runs all three in order. `POST .../stages/{stage}` runs one stage
(stage = `overview` | `nouns` | `graph`) and itself returns 409 if its
predecessor is missing.

409 body: `{"error":"stage_incomplete","missing":["nouns","graph"],"detail":"..."}`

## Routes

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/search/health` | liveness |
| POST | `/api/search/cases` | create a case |
| GET | `/api/search/cases` | list cases |
| GET | `/api/search/cases/{case_id}` | case status |
| POST | `/api/search/cases/{case_id}/load` | register corpus, run overview -> nouns -> graph |
| POST | `/api/search/cases/{case_id}/stages/{stage}` | run one stage (ordered) |
| GET | `/api/search/cases/{case_id}/overview` | overview |
| GET | `/api/search/cases/{case_id}/nouns` | noun list |
| GET | `/api/search/cases/{case_id}/graph` | relationship graph |
| POST | `/api/search/cases/{case_id}/retrieve` | ranked passages |
| POST | `/api/search/cases/{case_id}/ask` | answer + evidence |
| POST | `/api/search/cases/{case_id}/batch` | many questions |

`case_id` matches `[a-z0-9][a-z0-9-]{0,62}`.

### GET /api/search/health
`{"ok":true,"service":"sherlock-search","version":"1"}`

### POST /api/search/cases
Body `{"case_id":"frankenstein","name":"Frankenstein (1818)"}` (`case_id` optional,
derived from name). Returns 201 `CaseStatus`. 409 if it exists.

### CaseStatus
```
{
  "case_id": "frankenstein",
  "name": "Frankenstein (1818)",
  "stages": {"load": bool, "overview": bool, "nouns": bool, "graph": bool},
  "ready": bool,              // true when load+overview+nouns+graph are all done
  "entry_count": int,         // passages indexed
  "word_count": int,
  "erie_evidence_ids": [str]  // canonical ERIE evidence ids from intake
}
```

### POST /api/search/cases/{case_id}/load
One of:
- `{"text": "...", "filename": "frankenstein.txt"}`
- `{"path": "frankenstein.txt"}` (resolved inside env `SHERLOCK_SEARCH_CORPUS_DIR`
  only; anything outside is 403, missing is 404)

The text is registered through Sherlock intake as canonical ERIE evidence, split
into passages (entries), then overview, nouns and graph run in order. Returns
`CaseStatus` (ready=true). Loading again replaces the case index.

### Entry (a passage of the corpus)
```
{
  "kid": 17,               // int, stable within the case, 1-based, in text order
  "subject": "Chapter 3",  // section the passage sits in
  "authority": 2,          // int 0-9. Source text passages are 2 (as the KATIE writer does)
  "source": "frankenstein.txt",
  "section": "Chapter 3",
  "offset": 18234,         // char offset of the excerpt in the source text
  "excerpt": "..."         // the passage text (<= 1200 chars)
}
```

### GET .../overview
```
{
  "case_id": str, "source": str,
  "word_count": int, "char_count": int, "entry_count": int,
  "sections": [{"name": str, "kind": "letter"|"chapter"|"front"|"other",
                "start_kid": int, "end_kid": int, "word_count": int,
                "opening": str}],
  "top_terms": [{"term": str, "count": int}],   // top 25 non-stopword words
  "opening_excerpt": str, "closing_excerpt": str,
  "built_by": "deterministic"
}
```

### GET .../nouns
```
{
  "case_id": str, "count": int,
  "nouns": [{"noun": str, "kind": "person"|"place"|"thing"|"other",
             "count": int, "first_kid": int, "kids": [int]}]   // kids capped at 20
}
```
Sorted by `count` desc, then `noun`. `kind` is a heuristic label, not a claim.

### GET .../graph
```
{
  "case_id": str,
  "nodes": [{"id": str, "label": str, "kind": str, "count": int}],
  "edges": [{"source": str, "target": str, "weight": int,
             "kids": [int]}],     // passages where both nouns appear (cap 10)
  "built_by": "deterministic co-occurrence of nouns in one passage"
}
```
`source`/`target` are node ids (= the noun). Undirected; `source < target`.

### POST .../retrieve  `{"query": str, "limit": 10}`
```
{"query": str, "count": int, "results": [Entry + {"score": float}]}
```

### POST .../ask  `{"question": str}`
Same shape the app already renders for ERIE answers (`AskResult`), extended:
```
{
  "question": str,
  "state": "found" | "not_found",
  "text": str,                    // answer text; "" when not_found
  "status": "SUPPORTED" | "NO_SUPPORT",
  "confidence": float,            // 0..1, share of question terms matched by top passage
  "provenance": [{
      "source": "frankenstein.txt",
      "content": "kid:17",        // object pointed at
      "excerpt": str,
      "kid": int, "authority": int, "section": str,
      "evidence_id": str,         // canonical ERIE evidence id
      "score": float
  }]
}
```
`provenance` is empty when `not_found`.

### POST .../batch  `{"questions": [str, ...]}` or `{"questions":[{"id":"q1","question":"..."}]}`
Max 200. Returns `{"count": int, "answers": [{"id": str|null, ...AskResult}]}` in
input order.

## Errors
`{"detail": ...}` for 400/401/403/404/422; 409 as above.

## Run it
See `docs/sherlock-search-service/REPORT.md`.
