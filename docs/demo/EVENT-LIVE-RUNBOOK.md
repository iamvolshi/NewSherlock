# Event Live Runbook — NewSherlock v1.0.0 @ e215855 (code base fd369c9, ERIE 5497446) — 5-min Demo + Rollback

## Overview
Proves live: fragmented conversations/files/exports → ask → Docket custody nodes/edges/missing_docket_ids → DOCKETS index 12 filters → provenance → Watson markdown → degradedEnvelope + circuit breaker → recovery. Based on seed/event-2026/ + tests/e2e/test_event_smoke.py (636 passed).

## Prerequisites (Exact)
- Repo: D:\NewSherlock at e215855bb4ec3a2e97b468626668f5ddcd0c8bf0 (HEAD -> main, tag: v1.0.0, origin/main) + fd369c9 (fd369c99ad9b7ae601c5ea5e2084aae6706a2be5) code base + 5ebfe3b (5ebfe3be5e8fbbe476b69527b452cb32b2efbe44) tag v1.0.0-rc1 2168ab05af73edcfd27e28897242be01a90fcc5b → 5ebfe3be
- ERIE: D:\ERIE at 54974468a4bad8f8d228222f3f36c3f279edc85a (5497446) frozen, git status 0, LICENSE:1 old expansion intentionally left per frozen rule, src/erie/__init__.py:1 new Epistemic Reasoning & Investigation Engine
- Python: 3.14.6 (pyproject.toml requires >=3.11), deps from pyproject.toml:23 `sherlock = "sherlock.cli:main"`, `erie==0.1.0`, `fastapi`, `uvicorn`, markers `e2e` at pyproject.toml:55 `markers = ["e2e: event end-to-end smoke (real server)"]`
- Run: `python -m sherlock serve` via src/sherlock/cli.py:449 defaults host 127.0.0.1 port 8000 _serve 852 `create_app(case_store, evidence_store_path) + uvicorn.run`
- UI: http://127.0.0.1:8000 (actual from cli.py:449; if --port overridden, use http://127.0.0.1:<port>)
- Seed: seed/event-2026/ 5 files deterministic manifest.json event-2026-rc1 2026-08-23T00:00:00Z docket_count_min 3, conversations/conv-001.json, files/spec-v1.md, files/spec-v2.md, exports/chatgpt-export.json
- Validation before event: `python -m ruff check .` → `All checks passed!`, `python -m mypy --strict src/sherlock` → `Success: no issues found in 29 source files`, `node --check src/app.js` → `OK`, `python -m pytest tests/ -q` → `636 passed, 1 warning` (StarletteDeprecationWarning only)

## Pre-Flight Checklist (5 min before)
- [ ] `git status --porcelain` 0 at e215855 (HEAD -> main, tag: v1.0.0, origin/main)
- [ ] `git -C D:\ERIE status --porcelain` 0 at 5497446
- [ ] `ls -R seed/event-2026` 5 files
- [ ] `python -m pytest tests/e2e/test_event_smoke.py -v -s` → `1 passed` logs `health ok case_id investigation_c2d4ae... uploaded 4 docket 62acbf nodes 4 edges 3 count 3 evidence_id 2 provenance True report 843 degraded`
- [ ] `python -m sherlock serve` starts, `GET /api/health` 200 at `http://127.0.0.1:8000/api/health` (api.py:169)
- [ ] Browser cache cleared, terminal aesthetic src/styles.css intact, app.js:28 threshold 3 cooldown 30000, :42 degradedEnvelope, :56 deadlineMs 10000 visible in sources (`grep -n "circuitBreaker\|degradedEnvelope\|AbortController" src/app.js`)

## 5-min Demo Script (Exact Timings, Exact Commands, Exact Expected Outputs)

### 00:00-00:30 Start API + UI
- Command: `cd D:\NewSherlock && python -m sherlock serve`
- Expected: Uvicorn logs `Uvicorn running on http://127.0.0.1:8000`, `GET /api/health 200` JSON `{"ok": true, "service": "sherlock", "erie_bound": true}`
- UI: open http://127.0.0.1:8000, show terminal aesthetic (topbar SHERLOCK, EVIDENCE + DOCKETS footer, SHERLOCK TERMINAL)

### 00:30-01:00 Ingest Seed
- Command/UI: Use UI evidence upload or `POST /api/cases` `{"name":"event-2026-rc1"}` → `case_id` `investigation_c2d4ae...` pattern (`investigation_*`), then `POST /api/cases/{id}/evidence` multipart 4 files from seed/event-2026/ (`spec-v1.md` 62B, `spec-v2.md` 168B, `conv-001.json` 277B, `chatgpt-export.json` 149B)
- Expected: `{"registered":[{"canonical_id":"canonical_0bf..."}], "manifest":{"evidence_count":1}}` per file, final `GET /api/cases/{id}/manifest` → `evidence_count 4` `integrity True`, e2e logs `uploaded 4`

### 01:00-02:00 Ask + Docket Custody
- Command: `POST /api/cases/{case_id}/ask` `{"question":"reconstruct chronology for spec change v1 to v2, what evidence supports it, what contradicts, what is unknown?"}` and `{"question":"custody"}` and `{"question":"spec v1"}`
- Expected JSON (SUPPORTED example from smoke):
  ```json
  {"question":"custody","status":"SUPPORTED","answer":"...","supporting_refs":["canonical_0bf...","canonical_164...","canonical_7a76..."],"provenance":{"available":true,"docket_id":"docket_62acbf667a909f8b","custody":{"nodes":[{"kind":"evidence","ref_id":"canonical_0bf..."},...{"kind":"docket","ref_id":"docket_62acbf..."}],"edges":[{"kind":"evidence_member_of_docket","from":{"kind":"evidence","ref_id":"canonical_0bf..."},"to":{"kind":"docket","ref_id":"docket_62acbf..."}}],"missing_docket_ids":[]}}}
  ```
  For no_support: `{"available":true,"docket_id":"docket_ed76...","custody":{"nodes":[{"kind":"docket","ref_id":"docket_ed76..."},{"kind":"unresolved","ref_id":"no_support:..."}],"edges":[{"kind":"docket_unresolved",...}],"missing_docket_ids":[]}}`
- UI: Docket drawer `openDocketDrawer()` shows nodes/edges, custody visual `[MISSING]`/`[kind]` (`src/app.js:408`)
- Logs from smoke: `ask docket 62acbf nodes 4 edges 3` (SUPPORTED 3 refs), `docket 8c54 nodes 2 edges 1`

### 02:00-03:00 DOCKETS Index 12 Filters
- UI: Click **DOCKETS** button (`src/app.js:127`) → `openDocketIndexDrawer()` → `GET /api/cases/{id}/dockets` 200
- Actions: Show 12 filters list from `provenance.py:431` `_DocketIndexFilters`: `target`, `unresolved`, `status`, `source_id`, `evidence_id`, `parent_docket_id`, `has_parent`, `revision`, `retrieval_context_id`, `has_retrieval_context`, `derived_output_id`, `has_derived_outputs`
- Filter demos (from smoke, all `200`):
  - `GET /api/cases/{id}/dockets?target=custody` → `count 1`
  - `?unresolved=true` → `1`, `?unresolved=false` → `2`
  - `?evidence_id=canonical_0bf0fa8488e63628` → `2` (spec-v1 appears in 2 dockets)
  - `?has_parent=true` → `0`, `?has_parent=false` → `3`
  - `?revision=0` → `0`, `?has_retrieval_context=false` → `3`, `?has_derived_outputs=false` → `3` — `has_hit True`
  - `source_id=conv-001` → `0` or `>=1` depending on Docket source (filter does not error, `200` is success)
- Expected: `{"case_id":"...","count":3,"dockets":[{"docket_id":"docket_62acbf...","target":"custody","member_evidence_ids":["canonical_0bf..."]}, ...]}` sorted `docket_id` asc

### 03:00-03:45 Provenance + Watson Report
- Command: `GET /api/cases/{id}/dockets/{docket_id}/provenance` (e.g., `docket_62acbf667a909f8b`) → `{"case_id":"...","provenance":{"available":true,"docket_id":"docket_62acbf...","custody":{"nodes":[...],"edges":[...],"missing_docket_ids":[]}}}`
- Command: `POST /api/cases/{id}/report` **no body** (`api.py:496`) → `{"case_id":"...","format":"markdown","content":"# Case Report\n## Investigation\n... len 843"}`
- UI: `generateWatsonReport()` (`src/app.js:437`) + `renderMarkdown()` (`src/app.js:103`) shows markdown headings/lists/bold/code

### 03:45-04:30 Degraded Path (Deterministic)
- Action: Stop API (`Ctrl+C` in `sherlock serve` terminal) or force timeout (`api(..., {timeoutMs:1})` in console)
- Expected frontend: `api()` at `app.js:56` `AbortController` `deadlineMs 10000` trips → `AbortError: request timed out`, `circuitBreaker` at `app.js:28` increments `failures`, after 3 failures `threshold 3` `cooldownMs 30000` opens → `isTripped() true` → `degradedEnvelope` at `app.js:42` returns `{"service_status":"degraded","status":"NO_SUPPORT","answer":"Service temporarily unavailable. The backend is not responding.","supporting_refs":[],"provenance":{"available":false,"reason":"not_created"},"error":"circuit breaker open"}` + UI shows `SHERLOCK [DEGRADED]` + `available:false` + `reason:not_created` (never fake missing)
- Logs from smoke: `degraded app.js hardening intact` string asserts `AbortController`, `circuitBreaker`, `degradedEnvelope`, `threshold:3`, `cooldownMs:30000`, `deadlineMs 10000`, `available: false`
- Backend proof: `GET /api/cases/case_does_not_exist_123/dockets` → `404` explicit `{"detail":"case 'case_does_not_exist_123' not found"}`, `GET /dockets/docket_does_not_exist_999/provenance` → `404`/`400` explicit, no fake missing

### 04:30-05:00 Recovery
- Action: Restart `python -m sherlock serve` (same `--case-store ./.sherlock` to keep evidence)
- Expected: `GET /api/health` → `200` after restart, `circuitBreaker` closes after `30000`ms (`isTripped() false`), `GET /dockets` works again, `DONE: dockets 3 provenance_ok report_ok degraded_ok` (from `tests/e2e/test_event_smoke.py:248`)

## Rollback Triggers (When to Rollback)
- API fails to start: `GET /api/health` not `200` after 10 polls `0.5s` (smoke polls `GET /health` up to 10×0.5s)
- `python -m pytest tests/ -q` not `636 passed, 1 warning`
- `grep -n "circuitBreaker\|degradedEnvelope\|AbortController" src/app.js` missing lines `28,42,56` (hardening missing)
- `DOCKETS` drawer not opening or 12 filters not visible in UI
- `POST /report` not returning `format:markdown` `len 843`
- Any `git -C D:\ERIE status --porcelain` not `0` or `D:\ERIE` not at `5497446`
- `ls -R seed/event-2026` not `5 files`

## Rollback Steps (Exact Commands)
See `docs/demo/ROLLBACK.md` — summary:
- To `v1.0.0` (current docs lock, `e215855bb4ec3a2e97b468626668f5ddcd0c8bf0`, tag `v1.0.0` `1b25bddf...`): `git checkout v1.0.0` or `git checkout e215855bb4ec3a2e97b468626668f5ddcd0c8bf0`
- To code base `fd369c9` (OCME-037, `fd369c99ad9b7ae601c5ea5e2084aae6706a2be5`, before docs lock, no `v1.0.0.md`): `git checkout fd369c9` or `git checkout fd369c99ad9b7ae601c5ea5e2084aae6706a2be5`
- To `v1.0.0-rc1` (`5ebfe3b` `5ebfe3be5e8fbbe476b69527b452cb32b2efbe44`, tag `2168ab05...`): `git checkout v1.0.0-rc1` or `git checkout 5ebfe3be5e8fbbe476b69527b452cb32b2efbe44`
- Back to `main` (`e215855`): `git checkout main && git pull origin main`
- Full rollback file: `docs/demo/ROLLBACK.md` contains exact commands with SHAs and verification

## Troubleshooting
- Port `8000` in use: `netstat -ano | findstr 8000` then kill PID or `python -m sherlock serve --port 8001` (`cli.py:449`) and update UI URL to `http://127.0.0.1:8001`
- `404` on `/api/health`: try `/health` or `/` — actual from `api.py:169` is `/api/health`; `GET /` serves frontend via `StaticFiles` if `static_dir` present
- Evidence upload fails: check multipart endpoint `POST /api/cases/{id}/evidence` `284` (`files: list[UploadFile] = File(...)`), use `TestClient` pattern from `test_api_docket_end_to_end.py:28` `client.post(..., files={"files": (name, content, "text/plain")})`
- Starlette warning: `1 warning` acceptable (`fastapi.testclient` deprecation on Python 3.14), `e2e` marker registered `pyproject.toml:55`
- Old acronym grep: `grep -r "old-expansion" --include="*.md" D:\NewSherlock` must be `0` active (see OCME-035) (only `D:\ERIE/LICENSE:1` frozen)
- New acronym present: `grep -r "Reasoning & Investigation" --include="*.md" D:\NewSherlock` → `docs/releases/v1.0.0-rc1.md`, `v1.0.0.md`, `Sherlock/README.md:75`

## Validation After Runbook Creation
- `python -m ruff check .` → `All checks passed!`
- `python -m mypy --strict src/sherlock` → `Success: no issues found in 29 source files`
- `node --check src/app.js` → `OK`
- `python -m pytest tests/ -q` → `636 passed, 1 warning`

## Appendix
- Seed `ls -R`: `seed/event-2026/manifest.json`, `conversations/conv-001.json`, `files/spec-v1.md`, `files/spec-v2.md`, `exports/chatgpt-export.json`
- Manifest excerpt: `{"case_id":"event-2026-rc1","title":"SHERLOCK RC1 Event Demo - Fragmented AI Work Reconstruction","created_at":"2026-08-23T00:00:00Z","evidence":4,"docket_count_min":3,"targets":3}`
- Tags: `v1.0.0-rc1` `2168ab05af73edcfd27e28897242be01a90fcc5b` → `5ebfe3be5e8fbbe476b69527b452cb32b2efbe44` / `v1.0.0` `1b25bddfc0a7fae1d2ebd7ccc8e7831cc319dc25` → `e215855bb4ec3a2e97b468626668f5ddcd0c8bf0` / code base `fd369c9` `fd369c99ad9b7ae601c5ea5e2084aae6706a2be5` / ERIE `54974468a4bad8f8d228222f3f36c3f279edc85a`
- Actual smoke logs (`fd369c9`):
  ```
  seed manifest event-2026-rc1
  health /api/health ok
  case_id investigation_c2d4ae0a7a9d6511 (pattern)
  uploaded 4 manifest evidence_count 4
  ask docket 62acbf667a909f8b nodes 4 edges 3 (SUPPORTED 3 refs: canonical_0bf..., canonical_164..., canonical_7a76...)
  ask docket ed7696406b6c1ff8 nodes 2 edges 1 (no_support)
  ask docket 8c54f7fd7134cdc0 nodes 2 edges 1 (SUPPORTED 1 ref)
  GET /dockets count 3 ids [docket_62acbf..., docket_8c54..., docket_ed76...]
  12 filters: target custody->1, unresolved true->1 false->2, evidence_id canonical_0bf...->2, has_parent true->0 false->3, revision 0->0, has_retrieval_context false->3, has_derived_outputs false->3 has_hit True
  GET /dockets/{id}/provenance available True custody nodes 4 edges 3 missing_docket_ids []
  POST /report markdown len 843 # Case Report...
  degraded app.js hardening intact (AbortController, circuitBreaker, degradedEnvelope, threshold:3, cooldownMs:30000, deadlineMs 10000, available: false)
  degraded unknown case/docket 404 explicit
  DONE: dockets 3 provenance_ok report_ok degraded_ok
  ```
- Branding: `Epistemic Reasoning & Investigation Engine`, `ERIE answers. Better.`, `Chronos remembers / ERIE investigates / Scratch thinks`, `TEMPUS → CHRONOS → ERIE → SHERLOCK`
- Runbook built on `e215855` docs lock, `636 passed`
