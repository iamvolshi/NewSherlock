# Rosie contract (OCME-013-hack, Sherlock side)

Rosie is a small agent that runs on a person's own computer. The person pairs
her to their app session, picks a folder on her side, and Sherlock reads that
folder (read only) into the person's own private case. Then they ask questions
about it, same answer shape as the GitHub adapter and the Frankenstein search.

Base path: `/api/rosie`. Methods: GET and POST only (no new CORS method).

## Why Rosie reaches out

The app is on GitHub Pages and Sherlock is on Render. Neither can open a
connection to the person's computer. So Rosie makes every connection herself,
outbound HTTPS to Sherlock:

    app (browser) --HTTPS--> Sherlock <--HTTPS (long poll + uploads)-- Rosie (on the person's PC)

Sherlock never calls Rosie. It keeps a small command queue per person. Rosie
asks "anything for me?" (long poll) and does what the closed command list says.

## Two kinds of caller, two kinds of auth

| Caller | Auth header | Routes |
| --- | --- | --- |
| App (browser) | `X-Sherlock-Session: <token>` (+ `X-API-Key` when the service sets one) | `/pair`, `/status`, `/choose-folder`, `/ask`, `/detach`, `/unpair` |
| Rosie (agent) | `Authorization: Bearer <machine_token>` | everything under `/agent/` except `/agent/redeem` |
| Rosie, first time only | none (the pairing code is the credential) | `/agent/redeem` |

`X-API-Key` is NOT required on `/agent/*`. Rosie does not hold it. Her bearer
token is the key. CORS applies to the app only: Rosie is not a browser.
Browser origin allowed: set `SHERLOCK_SEARCH_CORS_ORIGINS` on the service to
include `https://iamvolshi.github.io`. `Authorization` and `X-Sherlock-Session`
pass the existing `allow_headers: *`.

## Scope: per person

The session token is the same kind as the GitHub adapter's: 32-128 chars of
`[A-Za-z0-9_-]`; mint one with `POST /api/github/session` or locally with 128+
bits of randomness. The person's Rosie case id is `ro-` + first 32 hex chars of
`sha256(token)`. It is never returned, never listed, and `/api/search/...`
answers 404 for it. The same token also owns a separate `gh-` case (GitHub);
the two never mix. Rosie's machine token reaches only the case it was paired
to. One machine and one folder per session. Pairing again replaces the old
machine (the old token stops working). Attaching a new folder replaces the
old content.

Tokens are never stored in the clear. The session token is not stored at all.
The machine token is stored only as `sha256`.

## Pairing

1. App: `POST /api/rosie/pair` (session header). Answer 201:

        {"code": "K7QM-X2RD", "expires_in": 600, "expires_ms": 1790000600000}

   Code: 8 characters from `23456789ABCDEFGHJKMNPQRSTUVWXYZ`, shown as
   `XXXX-XXXX`. Case and the hyphen are ignored when redeeming. Valid 10
   minutes, one use. A new `/pair` replaces any open code for that session.
   The app can put the code in Rosie's download link (for example
   `...scribe-setup?code=K7QMX2RD`), so nobody types it.
2. Rosie: `POST /api/rosie/agent/redeem` (no auth):

        {"code": "K7QM-X2RD", "machine_name": "Sam-Laptop", "rosie_version": "0.1.0"}

   `machine_name`: 1-60 chars, letters, digits, space, `. _ -`. Answer 200:

        {"machine_token": "<43 chars>", "machine_id": "m-1a2b3c4d5e6f",
         "poll_wait_s": 25, "caps": {...}}

   Rosie saves `machine_token` on disk and uses it from then on. She never
   pairs again unless the person unpairs. Errors: 400 `invalid_code` (wrong,
   used or expired; same message for all three), 429 `too_many_attempts`
   (20 wrong codes per minute for the whole service; `Retry-After: 30`).

## Rosie's loop

    poll -> (command) -> act -> poll ...

`GET /api/rosie/agent/poll?wait=25` (bearer). Holds the request open up to
`wait` seconds (1-25, default 25) and returns at once when a command is
queued. Answer 200:

    {"commands": [{"id": "c1", "type": "choose_folder"}], "server_ms": 1790000000000}

`commands` is empty when nothing came. Rosie polls again right away; if the
call fails she waits 2 s, then 5 s, then 15 s between tries and keeps trying.
Every poll counts as "Rosie is awake". Commands are delivered once.

The command list is closed. There are three, and none carries a path or code:

| `type` | Rosie does |
| --- | --- |
| `choose_folder` | open her folder picker (or a localhost page), let the person choose, then call `/agent/folder` |
| `detach` | forget the chosen folder and stop any upload in progress |
| `unpair` | delete her saved machine token and go back to "not paired" |

`401 invalid_machine_token` on any agent route means the person unpaired or
paired a new machine: Rosie deletes her token and shows "pair me again".

`POST /api/rosie/agent/bye` (bearer) marks her asleep at once (call it on a
clean quit). Answer 200 `{"ok": true}`.

## Folder and ingest (Rosie to Sherlock)

Rosie reads the files herself and sends text. Sherlock never reads the
person's disk and has no route that writes, deletes or runs anything on it.

1. `POST /api/rosie/agent/folder` (bearer) `{"folder": "C:\\Users\\sam\\notes"}`
   `folder` is a display label (1-300 chars, shown to the person). Answer
   202 `{"ingest_id": "i-9f8e7d6c", "caps": {...}}`. Starts a new ingest and
   drops the previous content. 409 `ingest_in_progress` if an ingest is still
   running for this person.
2. `POST /api/rosie/agent/files` (bearer), repeat in batches:

        {"ingest_id": "i-9f8e7d6c",
         "files": [{"path": "src/app.py", "text": "...utf-8 text..."}]}

   Request body at most 1.5 MB, at most 50 files per call. `path` is relative
   to the folder, uses `/`, no leading `/`, no `..`, no drive letter, no
   backslash, no control characters. Answer 200:

        {"accepted": 12, "rejected": [{"path": "logo.png", "reason": "binary"}],
         "files_read": 12, "bytes_ingested": 48210, "full": false}

   Sherlock re-checks every file and counts the skip reason. Reasons:
   `binary` (extension list, NUL byte, not valid UTF-8), `ignored_dir` (`.git`,
   `node_modules`, `vendor`, `dist`, `build`, `.venv`, ... same list as the
   GitHub adapter), `too_large`, `empty`, `over_file_cap`, `over_total_cap`,
   `bad_path`, `duplicate` (same path sent twice). When a cap is full, `full` is `true`: Rosie stops sending.
3. `POST /api/rosie/agent/finish` (bearer)
   `{"ingest_id": "i-9f8e7d6c", "skipped": {"binary": 40, "ignored_dir": 300}}`
   `skipped` is what Rosie herself skipped before sending (merged into the
   counts, each value 0-1,000,000). Answer 202: Sherlock indexes in the
   background through ERIE. Status moves `reading` to `indexing` to `ready`.
   400 `no_text_files` if nothing was accepted.
4. `GET /api/rosie/agent/status` (bearer): the same JSON as the app's
   `/status`, so Rosie can show progress.

Caps (also in `status.caps`): max file 200,000 bytes, max 300 files, max
3,000,000 bytes in total. Same as the GitHub adapter. Only text and code.

## App routes

### `GET /api/rosie/status` (session header)

Poll every 2 s while `state` is `reading`, `indexing` or `choosing_folder`,
every 5 s otherwise, and once more right after any action. Answer 200:

    {"state": "not_paired|asleep|connected|choosing_folder|reading|indexing|ready|failed",
     "connection": "not_paired|asleep|connected",
     "message": "Rosie is asleep. Start her again on your computer.",
     "machine": {"name": "Sam-Laptop", "version": "0.1.0", "paired_ms": 0} | null,
     "last_seen_ms": 0, "last_seen_age_s": 4,
     "folder": "C:\\Users\\sam\\notes" | null,
     "files_read": 12, "files_skipped": 3, "skipped": {"binary": 3},
     "bytes_ingested": 48210, "passages": 31,
     "truncated": false,
     "error": null,   // or {"code": "...", "message": "..."}
     "pairing": {"code_open": false},
     "caps": {...}, "started_ms": 0, "finished_ms": 0}

Always 200 (a person who never paired gets `not_paired`).

`connection`: it is `connected` when Rosie's last
poll was 45 seconds ago or less, `asleep` when she is paired but quieter than
that, `not_paired` otherwise. `state` is the story:

| `state` | Meaning | `message` |
| --- | --- | --- |
| `not_paired` | no machine | "Rosie is not paired yet. Download her and use your pairing code." |
| `asleep` | paired, quiet, no folder yet | "Rosie is asleep. Start her again on your computer." |
| `connected` | paired, awake, no folder | "Rosie is here. Choose a folder." |
| `choosing_folder` | `/choose-folder` sent, no folder yet (10 min) | "Rosie is waiting for you to pick a folder on your computer." |
| `reading` | folder attached, files arriving | "Rosie is reading your folder (12 files so far)." |
| `indexing` | upload done, Sherlock is indexing | "Sherlock is indexing 12 files." |
| `ready` | questions can be asked | "Ready. 12 files read, 3 skipped, 31 passages." |
| `failed` | see `error` | the error message |

`ready` stays `ready` when Rosie goes back to sleep: the files already live in
Sherlock and questions still work. Then `connection` is `asleep` and `message`
adds "Rosie is asleep, but your folder is still here." A `reading` ingest that
gets no upload for 120 s becomes `failed` with `error.code` `rosie_went_away`.
Error codes: `no_text_files`, `intake_failed`, `rosie_went_away`,
`internal_error`, `interrupted` (service restarted during ingest).

### `POST /api/rosie/choose-folder` (session header)
Queues `choose_folder`. 202 `{"requested": true}`. 409 `not_paired`, 409
`rosie_asleep` (she has not polled in 45 s; the app says "start her again").
409 `ingest_in_progress` while reading or indexing. Safe to repeat.

### `POST /api/rosie/ask` (session header) `{"question": "..."}`
409 `not_ready` (body carries `state`), 404 `no_folder_attached`, 422
`empty_question`. 200 is the same JSON as `POST /api/search/cases/{id}/ask`
(`state`, `text`, `status`, `confidence`, `low_confidence`, `ranked_by`,
`rerank`, `provenance[]`). For local files each provenance item has `kid`,
`kid_label`, `excerpt`, `evidence_id`, `score`, `section` = the file path, and:
`machine` (for example `Sam-Laptop`), `folder` (the label), `path` (relative,
`src/app.py`). `source` is `Sam-Laptop:src/app.py`. The app shows machine,
path and `kid`. Works while Rosie is asleep.

### `POST /api/rosie/detach` (session header)
Drops the person's files and index, queues `detach` for Rosie, keeps the
pairing. 200 `{"state": "detached"}`. Safe to repeat. A running ingest stops
at the next file.

### `POST /api/rosie/unpair` (session header)
Drops files and revokes the machine token; queues `unpair` if she is still
listening. 200 `{"state": "not_paired"}`. Safe to repeat.

## Errors

    {"detail": {"error": "<code>", "message": "<plain words>"}}

| HTTP | `error` | Plain words |
| --- | --- | --- |
| 401 | `missing_session` / `invalid_session` | send the X-Sherlock-Session header (32-128 safe chars) |
| 401 | `missing_machine_token` / `invalid_machine_token` | Rosie must pair again |
| 400 | `invalid_code` | that code is wrong or has run out; ask for a new one |
| 400 | `bad_request` | a field is missing or not valid (`message` names it) |
| 404 | `no_folder_attached` | choose a folder first |
| 404 | `unknown_ingest` | that `ingest_id` is not the current one |
| 409 | `not_paired`, `rosie_asleep`, `ingest_in_progress`, `not_ready` | see routes |
| 413 | `too_large` | one request is over 1.5 MB |
| 422 | `empty_question` | question is empty |
| 429 | `too_many_attempts` | wrong codes; retry after `Retry-After` |

## Limits and honesty

- Read only: Sherlock sends Rosie three commands and none writes, deletes or
  runs anything. Uploaded text is never executed.
- Local files go through the same ERIE intake and passage index as the GitHub
  adapter. KIDs run 1..`passages`.
- One ingest at a time per process (Render memory). A second person gets
  429 `busy` with `Retry-After: 15` on `/agent/folder`.
- Pairing codes and the command queue live in memory (a restart drops open
  codes and queued commands; pairings and content are on disk).
- Status of this document: written before the code. Changes after the
  other workers start are listed in `docs/rosie-sherlock-proof/REPORT.md`.
