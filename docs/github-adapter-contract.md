# GitHub adapter contract (OCME-009-hack)

A person attaches one of their own PUBLIC GitHub repos, then asks questions
about it. Same service, same answer shape as the Frankenstein search.

Base path: `/api/github`. Same auth and CORS as `/api/search`:
`X-API-Key` when `SHERLOCK_SEARCH_API_KEY` is set; the app's origin must be in
`SHERLOCK_SEARCH_CORS_ORIGINS`. Methods used: GET, POST (no DELETE, no new CORS method). `X-Sherlock-Session` is a request header, allowed by the
existing `allow_headers: *`.

## Scope: the session token

Every route except `POST /session` needs the header

    X-Sherlock-Session: <token>

The token is 32-128 characters of `[A-Za-z0-9_-]`. The app mints one per user
(from `POST /api/github/session`, or its own `crypto.randomUUID()`-style
random value with at least 128 bits) and stores it (for example localStorage).
Treat it like a password: it is the only key to that user's repo content.

The server never stores the token. The user's case id is
`gh-` + first 32 hex chars of `sha256(token)`. The id is not returned to
callers, is hidden from `GET /api/search/cases`, and `/api/search/...` routes
answer 404 for any `gh-` case. A different token reaches a different case.
Frankenstein content is never mixed in. To ask Frankenstein, use the existing
`/api/search/cases/frankenstein/ask`.

One repo per token. Attaching again replaces the previous repo.

## Routes

### `POST /api/github/session`  (no header)
200 `{"session": "<43-char token>"}`

### `POST /api/github/attach`
Request:

    {"repo": "owner/name" | "https://github.com/owner/name[/tree/<branch>[/<folder>]]",
     "branch": "main"?,    // default: the repo's default branch
     "folder": "src/lib"?} // default: whole repo

Strict parse: only `github.com` (or `www.github.com`), https or bare
`owner/name`; owner and name match `[A-Za-z0-9._-]{1,100}`; branch has no
`..`, no leading `-`, no whitespace or control characters; folder is a
relative path with no `..` and no backslash. Anything else is 400.
`branch`/`folder` in the body win over ones inside the URL.

202 (work runs in a background task; poll status):

    {"state": "queued", "repo": "owner/name", "branch": null, "folder": "", ...status fields}

Errors: 400 `invalid_repo`, 401 `missing_session` / `invalid_session`,
409 `ingest_in_progress` (this token is already ingesting; detach first or
wait), 429 `busy` (service ingests one repo at a time per process; retry
shortly; header `Retry-After: 15`).

### `GET /api/github/status`
200:

    {"state": "queued|fetching|indexing|ready|failed|detached",
     "repo": "owner/name", "branch": "main", "folder": "",
     "commit": null,
     "files_listed": 120,          // text-candidate files found under the folder
     "files_ingested": 40,
     "files_skipped": 80,
     "skipped": {"binary": 60, "too_large": 3, "ignored_dir": 10, "over_file_cap": 7},  // also: empty, over_total_cap, fetch_failed, rejected
     "bytes_ingested": 123456,
     "passages": 310,              // KID range 1..passages
     "files": [                    // every listed file, named with its fate, sorted by path
       {"path": "README.md", "fate": "read", "reason": null, "passages": 4},
       {"path": "logo.png", "fate": "skipped", "reason": "binary"}],
     "truncated": false,           // true when a cap or a truncated GitHub tree cut the list
     "error": null,                // or {"code": "...", "message": "...", "reset_at": 1790000000?}
     "caps": {"max_file_bytes": 200000, "max_files": 300, "max_total_bytes": 3000000},
     "started_ms": 0, "finished_ms": 0}

404 `no_repo_attached` when nothing was attached for this token.
`error.code` values: `repo_not_found` (private or missing), `branch_not_found`,
`github_rate_limited` (403/429 with remaining 0; `reset_at` is the epoch second
from `X-RateLimit-Reset`), `github_error`, `no_text_files`, `intake_failed`,
`internal_error`.

### `POST /api/github/ask`
Request `{"question": "..."}`. 409 `not_ready` (body carries `state`) until
`state` is `ready`; 404 `no_repo_attached`; 422 empty question.
200 is the same JSON as `POST /api/search/cases/{id}/ask`
(`state`, `text`, `status` SUPPORTED|WEAK_SUPPORT|NO_SUPPORT, `confidence`,
`low_confidence`, `ranked_by`, `rerank`, `provenance[]`). Each provenance item
has `kid`, `kid_label`, `excerpt`, `evidence_id`, `score`, and for repo
content `source` = `owner/name@branch:path/to/file`, `section` = the file path,
plus `repo`, `branch`, `path`. The app shows `path` and `kid`.

### `POST /api/github/detach`
200 `{"state": "detached"}`. Removes the user's case and files. Safe to repeat.
An ingest that is running is cancelled at the next file.

## Error shape

    {"detail": {"error": "<code>", "message": "<text>"}}

(FastAPI `detail`; same as the existing 409 `stage_incomplete`.)

## Limits (also in `status.caps`)

Max file 200 KB, max 300 files, max 3 MB in total, one ingest at a time per
process. Text and code only (binary files, images, archives, lockfiles and
vendored dirs such as `node_modules`, `.git`, `dist`, `vendor` are skipped and
counted). No GitHub credentials from users. Optional env `GITHUB_TOKEN` on the
service raises GitHub's rate limit (60/h anonymous); it is never required and
never logged or returned.

## Status of this document

Contract written before the code. Any change after the app worker starts is
noted in the REPORT.
Note (added at build): a `409 not_ready` body is `{"detail": {"error": "not_ready", "message", "state", "last_error"}}`. Connection resets to GitHub are retried twice.
