# Event Demo Dry Run — NewSherlock v1.0.0-rc1 — 5 Minutes

**Tag:** `v1.0.0-rc1` on `5ebfe3b` · **ERIE:** `5497446` v1.0.2 (Epistemic Reasoning & Investigation Engine, frozen) · **Goal:** prove `evidence → ask → Docket → index → filter → inspect → report` is visible in UI **plus deterministic degraded behavior**.

```
TEMPUS → CHRONOS → ERIE → SHERLOCK — Chronos remembers / ERIE investigates / Scratch thinks — ERIE answers. Better.
```

Terminal aesthetic is locked (`src/styles.css`). No autonomous loops.

## Prerequisites

**Exact run command (from `src/sherlock/cli.py:449` and `pyproject.toml:17`):**

```powershell
cd D:\NewSherlock
python -m sherlock serve
# or: sherlock serve
# defaults: http://127.0.0.1:8000, frontend served same-origin
# options:
#   --host 127.0.0.1  --port 8000
#   --case-store ./.sherlock          (durable case library, default)
#   --evidence-store <case-store>/evidence  (ERIE FileEvidenceStore, shared across cases)
```

Alternatives documented in `README.md:266`:
```powershell
python -m sherlock serve --port 8080 --case-store ./sherlock-data --evidence-store ./erie-store.json
```

**Dependencies:** `erie==0.1.0`, `fastapi`, `uvicorn` (`pip install -e .` or `pip install -e D:\ERIE/src` for ERIE).

**Browser:** `http://127.0.0.1:8000` (or `http://127.0.0.1:<port>` if overridden). Same-origin API at `/api`.

**Verification before demo:**
```powershell
python -m ruff check .          # All checks passed!
python -m mypy --strict src/sherlock  # Success: no issues found in 29 source files
node --check src/app.js         # OK
python -m pytest tests/ -q      # 635 passed, 1 warning (StarletteDeprecationWarning)
```

**Seed data:** Use the landing → create case → upload files path (no seeding script shipped). Keep 2–3 short text files ready (e.g., `contract.txt`: `The contract was signed on June 4.`, `payment.txt`: `The payment was issued on June 12.`).

## 5-Minute Script

### 0:00–0:30 — Start API, open UI

1. `python -m sherlock serve` → expect `sherlock: serving Sherlock API on http://127.0.0.1:8000`.
2. Open `http://127.0.0.1:8000` → landing → **Create case** (e.g., `Demo Case`) → `caseId` assigned, `evidenceFooter` shows `EVIDENCE` + `DOCKETS`.

*Expected log:* `POST /api/cases 201 {case_id: case_..., name: ...}`

### 0:30–1:30 — Ingest evidence

1. Click **EVIDENCE** → evidence drawer → upload 2 files (or paste via CLI alternative: `python -m sherlock investigate --evidence "The contract was signed..."` for headless check).
2. Drawer shows `selectionCount`, then after upload `manifestCache` refreshed via `GET /api/cases/{id}/manifest`.

*Expected:* `POST /api/cases/{id}/evidence 200` per file, auto-saved to `--case-store`. No `scanResults` path — artifact-native ingestion only.

### 1:30–2:30 — Ask → Docket provenance badge

1. In **SHERLOCK TERMINAL** → `Ask: June` → `POST /api/cases/{id}/ask {question:"June"}`.
2. Observe chat line: `SHERLOCK [SUCCESS]` (or `NO_SUPPORT` if no scoped evidence) + `Supporting: ...` + `PROVENANCE docket:… · Nn / Me` badge (`src/app.js:393` `renderProvenance()`).
3. Badge is clickable (`data-docket`).

*Expected JSON:*
```json
{"question":"June","status":"SUCCESS","answer":"...","supporting_refs":["canonical_..."],"provenance":{"available":true,"docket_id":"docket_...","custody":{"nodes":[...],"edges":[...],"missing_docket_ids":[]}}}
```

### 2:30–3:15 — DOCKETS index + filter

1. Click **DOCKETS** (footer, `src/app.js:127`) → `openDocketIndexDrawer()` → `GET /api/cases/{id}/dockets` → table `ID | TARGET | EVIDENCE | Inspect`.
2. Show 12-filter contract: mention `target`, `unresolved`, `status`, `source_id`, `evidence_id`, `parent_docket_id`, `has_parent`, `revision`, `retrieval_context_id`, `has_retrieval_context`, `derived_output_id`, `has_derived_outputs` (`src/sherlock/provenance.py:431` `_DocketIndexFilters`, `docs/api/DOCKET-INDEX-FILTERS.md`).
3. Live filter demo (happy): call `GET /api/cases/{id}/dockets?target=June` (or via devtools) → table filters to matching dockets. Or show `GET /api/cases/{id}/dockets?status=resolved` etc.

*Expected:* `{"case_id":"case_...","count":1,"dockets":[{"docket_id":"docket_...","target":"June","member_evidence_ids":[...],...}]}` — sorted `docket_id` asc.

### 3:15–4:00 — Inspect provenance + Watson report

1. In DOCKETS table click **Inspect** → backdrop closes index → `openDocketDrawer(caseId, docket_id)` → `GET /api/cases/{id}/dockets/{docket_id}/provenance` → detail: `available` + custody summary `N nodes / M edges` + `[MISSING] <code>` if any + `[kind]` nodes/edges (`src/app.js:393` visuals).
2. Click **INVESTIGATE WITH WATSON** (`#watsonBtn` → `generateWatsonReport()` at `src/app.js:437`) → `POST /api/cases/{id}/report` → `{format:"markdown", content:"..."}` → `renderMarkdown()` renders headings/lists/bold/code, not raw `<pre>`.

*Expected provenance JSON:*
```json
{"case_id":"case_...","docket_id":"docket_...","provenance":{"available":true,"docket_id":"docket_...","custody":{"nodes":[{"kind":"...","ref_id":"..."}],"edges":[{"kind":"...","from":{"ref_id":"..."},"to":{"ref_id":"..."}}],"missing_docket_ids":[]}}}
```

### 4:00–4:45 — Degraded path (deterministic)

**Option A — stop API (simplest for event):**
1. `Ctrl-C` the `sherlock serve` process (keep browser open).
2. In terminal click **Ask: June** again → `fetch /ask` → `AbortError` after 10s **or** immediate network error → `src/app.js:56` `api()` returns `degradedEnvelope` (not a thrown error):
   ```json
   {"service_status":"degraded","status":"NO_SUPPORT","answer":"Service temporarily unavailable. The backend is not responding.","provenance":{"available":false,"reason":"not_created"},"error":"request timed out"}
   ```
3. Chat shows `SHERLOCK [DEGRADED]` + `provenance: unavailable: not_created` (not a raw stack trace). This is the `available:false + reason` best-effort contract (never fake-empty).

**Option B — circuit breaker (repeatable without killing server):**
1. With API stopped, ask 3 times quickly → after 3 consecutive `/ask` failures `circuitBreaker.trip()` at `src/app.js:28` (threshold 3, cooldown 30s) → subsequent asks instantly return `degradedEnvelope: "circuit breaker open"` without hitting network (observe in devtools Network: no request).
2. State: `circuitBreaker.isTripped()` true for 30s, then auto-recovers. No autonomous retry loop.

*Expected UI:* stable degraded line every time, `prov-unavailable` badge, no `SHERLOCK [ERROR]` raw text.

### 4:45–5:00 — Recovery

1. Restart `python -m sherlock serve` (same `--case-store` to preserve evidence).
2. Wait ≥30s from breaker trip **or** wait for next successful call → `circuitBreaker.failures` resets on 2xx (`src/app.js:84`).
3. Ask again → `SHERLOCK [SUCCESS]` + provenance badge restored → DOCKETS table still lists prior dockets (durable).

## Validation Checklist (tick live)

- [ ] Landing → create case → `EVIDENCE` + `DOCKETS` visible
- [ ] Upload → manifest shows evidence ids
- [ ] Ask → `SHERLOCK [SUCCESS|NO_SUPPORT]` + `docket:` badge + custody hint `· Nn / Me`
- [ ] DOCKETS → table lists docket(s) with `target`, `member_evidence_ids`, Inspect button
- [ ] Filter mention: 12 filters enumerated, one live `?target=` filter shown
- [ ] Inspect → provenance detail shows `[kind]` + `[MISSING]` handling
- [ ] Watson → markdown rendered (headings/lists), not raw `<pre>`
- [ ] Degraded: API stopped → `SHERLOCK [DEGRADED]` + `available:false` + `reason` shown, no raw error
- [ ] Circuit breaker: 3 fails → 4th ask is instant `circuit breaker open`, no network request; recovers after ~30s
- [ ] Recovery: restart → ask succeeds, Docket index still durable
- [ ] Branding: `Epistemic Reasoning & Investigation Engine` visible if README/docs shown; `ERIE answers. Better.` intact

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `404 case not found` | Case id from different `--case-store` | Restart with same `--case-store` path; `GET /api/cases` to list |
| `409 duplicate evidence` | Same canonical content re-uploaded | Expected — ERIE deduplicates by canonical id, not filename |
| DOCKETS empty | No Docket created (ask returned `NO_SUPPORT`) | Ask a question matching ingested evidence (e.g., `June`) to produce a Docket; `NO_SUPPORT` correctly produces no Docket |
| Degraded never shows | `src/app.js:25` hardening missing | Verify file contains `AbortController`, `circuitBreaker`, `degradedEnvelope`; `node --check src/app.js` must be OK — RC1 ships it at `5ebfe3b` |
| Port in use | Another serve on 8000 | `python -m sherlock serve --port 8001` and open `http://127.0.0.1:8001` |
| Starlette warning | `fastapi.testclient` on Python 3.14 | Expected 1 warning only; no failure |

## Notes

- **Terminal aesthetic** (`src/styles.css`) is locked — drawers use `drawer-backdrop`/`drawer` classes, custody uses `custody-*`, degraded uses `SHERLOCK [DEGRADED]`.
- **Do not** introduce `scanResults`, new Evidence Class values, or Docket schema changes during demo — RC1 is docs/tag only.
- **ERIE frozen** at `5497446` — no engine source change.

## OCME-037 E2E Proof (fd369c9) — Live Chain Verified

### Seed

- Path: `seed/event-2026/` (5 files deterministic)
- `ls -R`:
  ```
  seed/event-2026/manifest.json
  seed/event-2026/conversations/conv-001.json
  seed/event-2026/files/spec-v1.md
  seed/event-2026/files/spec-v2.md
  seed/event-2026/exports/chatgpt-export.json
  ```
- Manifest: `event-2026-rc1` `2026-08-23T00:00:00Z` 4 evidence `docket_count_min:3` `custody_nodes_min:2` `missing_allowed:true`
  ```json
  {"case_id":"event-2026-rc1","title":"SHERLOCK RC1 Event Demo - Fragmented AI Work Reconstruction","created_at":"2026-08-23T00:00:00Z","evidence":[{"source_id":"conv-001","kind":"conversation","path":"conversations/conv-001.json","timestamp":"2026-08-01T10:00:00Z"}, ...],"expected":{"docket_count_min":3,"custody_nodes_min":2,"missing_allowed":true}}
  ```
- Files: `conversations/conv-001.json` (`Initial spec: Docket must contain chain of custody`), `files/spec-v1.md` (`custody {nodes, edges}`), `files/spec-v2.md` (`missing_docket_ids` contradiction), `exports/chatgpt-export.json` (`Fragmented work across tools`)

### Run Commands

- API: `python -m sherlock serve` (`cli.py:449`, `127.0.0.1:8000`, `pyproject.toml:23` `sherlock = "sherlock.cli:main"`, deps `erie==0.1.0`, `fastapi`, `uvicorn`)
- Smoke: `python -m pytest tests/e2e/test_event_smoke.py -v -s`
- Full: `python -m pytest tests/ -q` → `636 passed, 1 warning`

### Actual Smoke Logs (from fd369c9)

```
seed manifest event-2026-rc1
health /api/health ok
case_id investigation_c2d4ae... (pattern investigation_*)
uploaded 4 manifest evidence_count 4
ask docket 62acbf nodes 4 edges 3 (SUPPORTED 3 refs: canonical_0bf..., canonical_164..., canonical_7a76...) + docket 8c54 nodes 2 edges 1 + docket ed76 nodes 2 edges 1 (no_support)
GET /dockets count 3 ids [docket_62acbf..., docket_8c54..., docket_ed76...]
12 filters: target custody->1, unresolved true->1 false->2, evidence_id canonical_0bf...->2, has_parent true->0 false->3, revision 0->0, has_retrieval_context true->0 false->3, has_derived_outputs true->0 false->3 all 200 has_hit True
GET /dockets/{id}/provenance available True custody nodes 4 edges 3 missing_docket_ids []
POST /report markdown len 843 # Case Report
Degraded: app.js string asserts AbortController circuitBreaker degradedEnvelope threshold:3 cooldownMs:30000 deadlineMs 10000 available: false + backend 404 explicit
DONE: dockets 3 provenance_ok report_ok degraded_ok
```

### Expected UI

- **DOCKETS** button → `openDocketIndexDrawer` (`src/app.js:105`) → 12 filters → filter (e.g., `evidence_id` canonical for spec-v1) → `GET /dockets/{id}/provenance` drawer → Watson `POST /report` markdown (`renderMarkdown` at `src/app.js:103`) → kill API → `degradedEnvelope` (`service_status:degraded`) → recovery after 30s (`circuitBreaker`)

### Validation

- `python -m ruff check .` → `All checks passed!`
- `python -m mypy --strict src/sherlock` → `Success: no issues found in 29 source files`
- `node --check src/app.js` → `OK`
- `python -m pytest tests/ -q` → `636 passed, 1 warning`
- `grep -r "Retrieval & Intelligence" --include="*.md" D:\NewSherlock` → `0` (only `D:\ERIE/LICENSE:1` frozen)
- `grep -r "Reasoning & Investigation" --include="*.md" D:\NewSherlock` → `docs/releases/v1.0.0-rc1.md`, `v1.0.0.md`
- `git diff fd369c9..HEAD -- src/ seed/ tests/ pyproject.toml` → `0` (docs only), `git diff -- docs/api/` → `0`
- `git -C D:\ERIE status --porcelain` → `0` at `5497446`
