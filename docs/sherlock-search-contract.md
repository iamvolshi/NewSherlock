# Sherlock search service: HTTP contract

## Changes in the search fix (feat/sherlock-search-fix)

- `load` takes optional `k_record` (the K-record JSON, or its `entries` list) or
  `k_record_path` (inside `SHERLOCK_SEARCH_CORPUS_DIR`). `CaseStatus` gains `k_entry_count`.
- `ask` / `batch` / `curator/ask` / `chat` search passages and K entries together.
  A provenance row from a K entry has `kind: "k_entry"`, `kid_label: "K-0117"`,
  `kid: 117` (the number), `authority` from the K-record (6-8).
- `ask` never answers `not_found` when a passage shares a term with the question.
  It returns the best hits with `low_confidence: true` and `status: "WEAK_SUPPORT"`.
  `not_found` now means no passage and no K entry shares any term with the question.
- New `ask` fields: `low_confidence`, `ranked_by` (`erie` | `rerank` | `none`), `rerank`
  `{used, model, error}`. New provenance fields: `kind`, `kid_label`, `rerank_score`
  (only when reranked).
- Provenance `content` is `kid:<kid_label>` (was `kid:<int>`; passages are unchanged: `kid:17`).
- Project Gutenberg licence header and footer are cut before indexing. `entry_count`,
  KIDs and `offset` change for a Gutenberg file. `offset` still points into the original file.
- `chat` links for a K entry use `entry_id: "k-<n>"` (K entries are not seam entries).
- `retrieve` is unchanged: passages only, first-stage order, no rerank.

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
  "k_entry_count": int,       // K-record entries loaded with the case (0 if none)
  "erie_evidence_ids": [str]  // canonical ERIE evidence ids from intake
}
```

### POST /api/search/cases/{case_id}/load
One of:
- `{"text": "...", "filename": "frankenstein.txt"}`
- `{"path": "frankenstein.txt"}` (resolved inside env `SHERLOCK_SEARCH_CORPUS_DIR`
  only; anything outside is 403, missing is 404)

Either form may add `"k_record": {...}` (the K-record file as JSON: `{"entries": [{"kid":
"K-0001", "authority": 8, "what", "why", "quote", "when", "source"}]}` or a bare list) or
`"k_record_path": "k_record.json"` (same directory rule). A bad K-record is 422.
The Project Gutenberg licence header and footer, if present, are stripped from the index
(the raw file stays the ERIE evidence).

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
  "status": "SUPPORTED" | "WEAK_SUPPORT" | "NO_SUPPORT",
  "confidence": float,            // 0..1, share of question terms matched by the top hit
  "low_confidence": bool,         // true when the best hit is weak (status WEAK_SUPPORT)
  "ranked_by": "erie" | "rerank" | "none",
  "rerank": {"used": bool, "model": str | null, "error": str | null},
  "provenance": [{
      "source": "frankenstein.txt",   // "k_record" for a K entry
      "content": "kid:17",            // "kid:K-0117" for a K entry
      "excerpt": str,
      "kind": "passage" | "k_entry",
      "kid": int,                     // passage KID, or the number inside a K id
      "kid_label": str,               // "17" for a passage, "K-0117" for a K entry
      "authority": int,               // passages 2; K entries as written in the K-record (6-8)
      "section": str,
      "evidence_id": str,             // canonical ERIE evidence id; "" for a K entry
      "score": float,                 // first-stage score
      "rerank_score": float           // only when ranked_by == "rerank" (model logit)
  }]
}
```
How an answer is made:

1. First stage (model-free BM25): passages and K entries are searched together; the top 30 are candidates.
2. Rerank: if `NIM_API_KEY` is set, the candidates are scored by NVIDIA `nemotron-3.5-rerank-8b`
   (retrieval only). The best 3 are kept, plus up to 2 more within 1.0 logit of the best.
   Best logit under 0 sets `low_confidence`.
3. No key, or the call fails: first-stage order, top 3, `ranked_by: "erie"`, and `rerank.error`
   says why. `low_confidence` is then `confidence < 0.5`. The answer is never refused for this.

`state` is `not_found` (empty `provenance`, `status: "NO_SUPPORT"`) only when no passage and no K
entry shares a term with the question.

Env: `NIM_API_KEY` (key), `SHERLOCK_RERANK_MODEL` (default `nvidia/nemotron-3.5-rerank-8b`),
`SHERLOCK_RERANK_URL` (full endpoint; default
`https://ai.api.nvidia.com/v1/retrieval/<model>/reranking`), `NIM_BASE_URL` (a self-hosted NIM
base, then `<base>/ranking`; the hosted chat host is ignored here).

### POST .../batch  `{"questions": [str, ...]}` or `{"questions":[{"id":"q1","question":"..."}]}`
Max 200. Returns `{"count": int, "answers": [{"id": str|null, ...AskResult}]}` in
input order.

## Record-read routes (seam shapes)

These serve the app's existing seam (`audit-ui/src/adapter/seam.ts`) from Sherlock's
own case record: the passages intake registered. All need the case to be `ready`
(same 409 rule). Times are Unix-ms strings. Nothing here is invented: where Sherlock
has no data the answer is an empty list.

### Entry (seam `Entry`, returned by entries / belief-pool / chain / record)
```
{
  "id": "e-17", "kid": 17, "subject": "Chapter 3",
  "state": "confirmed",          // always: a source passage is recorded, never revised here
  "authority": 2, "pool": "<case_id>",
  "k_start": "<load ms>", "t_time": "<load ms>", "e_time": "<load ms>",
  "k_time": "253402300799000",   // end of live interval; far future = still live
  "evidence": "<passage text>",
  "reason": "ingested from <source>, <section>",
  "prev_hash": "<sha256 hex of the previous entry's hash + kid + evidence>"  // "" for kid 1
}
```
`pool` is the case id. Times are the moment of the load, the only time Sherlock knows.

| Method | Path | Returns |
|---|---|---|
| GET | `/cases/{id}/entries` | `Entry[]` in KID order |
| GET | `/cases/{id}/belief-pool?at=<ms>` | `Entry[]` live at `at` (`k_start <= at < k_time`); `[]` before the load |
| GET | `/cases/{id}/chain?kid=<int>&subject=<str>` | `Entry[]` for that KID and subject (one entry; `[]` if none) |
| GET | `/cases/{id}/kidmap` | `{"17": "Chapter 3", ...}` (KID -> subject) |
| GET | `/cases/{id}/lessons` | `Lesson[]`. Always `[]`: Sherlock records no lessons |
| GET | `/cases/{id}/questions` | `[{"id": str, "question": str}]` supplied at load (`questions` field of `load`); `[]` if none |
| GET | `/cases/{id}/record/{account}` | `{"account_id": str, "fields": {subject: Entry[]}}`. `account` is the case id or `acct-sherlock-<slug of source file>`; 404 otherwise |
| POST | `/cases/{id}/curator/ask` | body `{"question": str}`; same reply as `ask` (`AskResult`) |
| POST | `/cases/{id}/chat` | body `{"message": str, "persona"?: str, "register"?: str}`; ask part only (below) |

`load` also accepts optional `"questions": [str | {"id": str, "question": str}]`.

### POST chat reply (seam `ChatTurn`)
Sherlock runs retrieval only. It makes no model call and ignores `persona` / `register`;
the app keeps the persona turn where it is.
```
{
  "message": "<the user's message>",
  "known": bool,                         // state == found (also true for a low-confidence answer)
  "step": null, "total_steps": 0,
  "engines": {
    "arche": {"reply": "[KID 17, Chapter 3] <excerpt> [KID 20, ...] <excerpt>"},
    "erie": AskResult | null,            // the ask result; null when not found
    "elle": null, "elle_promoted": null,
    "lessons_in_prompt": {"subjects": [], "injected": [], "held": []},
    "katie": []
  },
  "links": [{"start": int, "end": int, "kid": int, "subject": str, "entry_id": "e-17"}]
}
```
`links` spans cover each `[KID n, section]` tag inside `engines.arche.reply` (UTF-16
code units, end exclusive). `reply` is `""` and `links` is `[]` when not found.
## Errors
`{"detail": ...}` for 400/401/403/404/422; 409 as above.

## Run it
See `docs/sherlock-search-service/REPORT.md`.
