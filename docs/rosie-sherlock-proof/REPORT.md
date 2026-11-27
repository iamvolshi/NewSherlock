# Rosie, Sherlock side (OCME-013-hack)

Branch `feat/sherlock-rosie` in iamvolshi/NewSherlock (remote `mirror`), off
`feat/sherlock-github-adapter` 805eb3c. Not merged, not deployed. Contract:
`docs/rosie-contract.md` (pushed first, at 5bfc7a6; the only later edit is the
`duplicate` skip reason added to its list).

## What it is

A relay inside Sherlock. Rosie (on the person's PC) reaches OUT over HTTPS, so
GitHub Pages and Render never need to reach a loopback.

    app --HTTPS--> Sherlock <--HTTPS (long poll + uploads)-- Rosie

- App makes a pairing code (`POST /pair`, 8 chars, 10 min, one use). The code can
  sit in Rosie's download link.
- Rosie redeems it once (`/agent/redeem`), gets a machine token (stored only as
  sha256), and long-polls (`/agent/poll`, up to 25 s). Awake = polled in the
  last 45 s.
- App asks `POST /choose-folder`. Sherlock queues one of three commands
  (`choose_folder`, `detach`, `unpair`). None carries a path and none writes.
- Folder choice happens on Rosie's side. She sends the label (`/agent/folder`),
  then batches of text files (`/agent/files`), then `/agent/finish`.
- Sherlock indexes through ERIE (same `load_files` as the GitHub adapter), one
  KID per passage, per-user case `ro-<sha256(session)[:32]>`.
- Provenance on each file: `machine` + `folder` + `path`, `source` =
  `Proof-PC:src/vault.py`, plus `kid` / `kid_label`.

## Routes (`/api/rosie`)

App (X-Sherlock-Session): `POST /pair`, `GET /status`, `POST /choose-folder`,
`POST /ask`, `POST /detach`, `POST /unpair`.
Rosie (Bearer machine token): `POST /agent/redeem` (no auth),
`GET /agent/poll`, `POST /agent/bye`, `GET /agent/status`, `POST /agent/folder`,
`POST /agent/files`, `POST /agent/finish`. GET and POST only.

Status states: `not_paired`, `asleep`, `connected`, `choosing_folder`,
`reading`, `indexing`, `ready`, `failed`, each with a plain `message`
("Rosie is asleep. Start her again on your computer.").

## Files changed

- `src/sherlock/rosie.py` (new, about 400 lines): routes and state.
- `src/sherlock/search_service.py` (small): `load_files(..., machine=)` for
  `machine:path` provenance; `ro-`/`rt-`/`rp-` cases hidden from `/api/search`;
  provenance carries `machine` and `folder`; Rosie routes mounted.
- `tests/test_sherlock/test_rosie.py` (new, 28 tests).
- `docs/rosie-contract.md`, this report, `e2e_stub_rosie.py`, `e2e-output.txt`.
- No change to `intake.py` (the uncommitted change in D:\NewSherlock is untouched).

## Tests

- New: 28 passed (pairing, single use, expiry, replace, rate limit, re-pair and
  unpair revoke, status words, long poll delivery, closed command list, GET/POST
  only, hostile paths, binary and ignored skip, file/total caps, request size,
  stalled reader, per-user isolation, tokens not stored, provenance with
  machine + path + KID, detach, replace, busy, CORS).
- Full suite, run once and alone: 799 passed, 1 failed. The failure is
  `test_render_app.py::test_boot_loads_corpus_from_path`. It passes alone, and
  the same file passes with my changes stashed. Base was 771 passed + 1 failed
  (same flaky kind, noted in the GitHub adapter work).
- Fail-without-fix: with each rule broken on purpose, its test fails:
  path check off, shared case id, file cap off, binary check off, code reuse,
  and `machine` dropped from provenance. One mutation did not fail (deleting the
  old machine's lookup folder on re-pair): the old token is already dead because
  its hash no longer matches. The delete is only tidying.
- `ruff check` clean on the new module.

## End-to-end proof (real socket, stub Rosie)

`python docs/rosie-sherlock-proof/e2e_stub_rosie.py` starts Sherlock on
127.0.0.1, pairs, polls, reads a small folder, asks. Output saved in
`docs/rosie-sherlock-proof/e2e-output.txt`. Key lines:

    app: pairing code MVRG-9ASP (valid 600s)
    Rosie got command: choose_folder
    Rosie uploaded 4 files: accepted=3 rejected=[node_modules/x/index.js ignored_dir]
    app: status -> state=ready files_read=3 skipped={'ignored_dir': 1, 'binary': 2} passages=4 :: Ready. 3 files read, 3 skipped, 4 passages.
    ask: 'Where is the passphrase kept?' -> machine=Proof-PC path=src/vault.py KID 4 source=Proof-PC:src/vault.py
    other person asks the same -> no_folder_attached
    Rosie says bye -> state=ready connection=asleep :: ... Rosie is asleep, but your folder is still here.
    choose-folder while asleep -> rosie_asleep
    old machine token after unpair -> invalid_machine_token
    folder unchanged on disk (sha256 before == after): True

## Unproven / limits

- Not deployed: Render has not been redeployed and its CORS list was not touched.
  `https://iamvolshi.github.io` is already in the service's origin list; a real
  browser preflight against Render was not run. A local preflight test passes.
- The real Rosie (iamvolshi/scribe) and the app UI do not exist yet; only a
  stub client was used. Rosie's own folder picker is her side.
- Long polls hold one worker thread each (about 40 in the default pool).
  Fine for a demo; a queue is the upgrade. Pairing codes, the command queue and
  uploaded text live in memory (a restart drops open codes, queued commands and
  an ingest in flight; pairings and indexed content are on disk).
- The ingest gate is one folder at a time per process; a second person gets 429
  `busy` and retries.
- Machine name and folder label are shown as sent (display text, not verified).
- Retrieval quality on code is the same as the GitHub adapter (weak support on
  short code answers is normal there).
