# Timeline Readability — v1.0.0 @ e215855 — Staged Reveal 380ms + Persistent Log

## Before
- **Screenshot:** `https://newsherlock-v1-0-0.web.app` dark `ASCZDVZX / INGESTION Creating case` block with 4 lines `CASE CREATED investigation_8c5cd892...`, `EVIDENCE RECEIVED 1 file(s)`, `EVIDENCE REGISTERED deepseek_data-2026-08-18.zip`, `MANIFEST BUILT 1 item(s)` — all 4 lines appeared instantly (<100ms) as backend `POST /api/cases` + `POST /evidence` multipart + `GET /manifest` all <500ms, user reported "this area happens very fast.." — stages flashed and were replaced, no time to read, no copy for `case_id`, no persistent log.
- **Code before:** `src/app.js:384` `stage(label, result)` immediately `terminal.append(row)` with no animation, `startCase()` at `393` called `stage('CASE CREATED')`, `stage('EVIDENCE RECEIVED')`, `stage('EVIDENCE REGISTERED')`, `stage('MANIFEST BUILT')` synchronously after each `api()` — backend fast by design, UI instant.
- **CSS before:** `.stage-row` grid `190px 1fr 110px` with `.bar i {width:0; transition:width 1.25s}` but no `fade-in`, no `copy-btn`.

## After
- **Staged reveal:** `src/app.js:384` `stage()` now `class="stage-row fade-in"` with `data-timeline` marker, `escapeHtml`, `copy-btn` for `CASE CREATED`/`CASE REUSED` (`navigator.clipboard.writeText`), `requestAnimationFrame` bar fill `width 100%`.
- **Helper:** `stageSleep = (ms) => new Promise(r => setTimeout(r, ms))` (reuses existing `sleep`); `reveal` async helper `await stageSleep(380)` then `stage()` — `380ms` stagger per spec `350-450ms`.
- **Flow:** `startCase()` now:
  ```js
  const reveal = async (label, value) => { await stageSleep(380); stage(label, value); };
  // 1. CASE CREATED/REUSED (after POST /api/cases)
  await reveal('CASE CREATED', caseId);
  // 2. EVIDENCE RECEIVED (after local count)
  await reveal('EVIDENCE RECEIVED', `${selectedFiles.length} file(s)`);
  // 3. EVIDENCE REGISTERED per file (after POST /evidence)
  for (const r of uploaded.registered) await reveal('EVIDENCE REGISTERED', r.filename || r.canonical_id);
  // 4. MANIFEST BUILT (after GET /manifest)
  await reveal('MANIFEST BUILT', `${manifestCache.evidence_count} item(s)`);
  await stageSleep(3000); // keep all 4+ lines visible 3s before auto-advancing to EVIDENCE/DOCKETS
  // then: caseLabel update, evidenceFooter/talk reveal, renderManifest()
  ```
  Backend still immediate (no delay), only UI reveal delayed — order preserved `CASE CREATED → EVIDENCE RECEIVED → EVIDENCE REGISTERED → MANIFEST BUILT`, all persist visible, not replacing.
- **Container:** `main().innerHTML` now `<div class="terminal" id="terminal" data-timeline></div>` — persistent log, `querySelector('[data-timeline]')` marker, `stage()` sets `data-timeline` on each row.
- **Copy:** `CASE CREATED` row has `⎘` button `title="Copy case_id"` `onclick="navigator.clipboard.writeText('investigation_...')"`.
- **CSS:** `src/styles.css` appended `.stage-row.fade-in{opacity:0;transform:translateY(4px);animation:stageFadeIn 0.35s ease forwards}@keyframes stageFadeIn{to{opacity:1;transform:translateY(0)}}.copy-btn{margin-left:8px;background:transparent;border:1px solid var(--sherlock-border);color:var(--sherlock-muted);padding:2px 6px;font-size:10px;cursor:pointer;border-radius:3px}.copy-btn:hover{border-color:var(--info);color:var(--info)}` + existing `.bar i {transition:width 1.25s}` retained.
- **Both sites:** `public/src/app.js` copied from `src/app.js` (dark staging `newsherlock-v1-0-0`), `public-light/app.js` unchanged (light primary has no ingestion stage, but if OCME-044 light landing is applied later, dark's `stage()` will be copied to light via `cp src/app.js public-light/app.js` — currently light has simple `uploadFiles` without stage, so no regression).

## Validation
- `python -m ruff check .` → `All checks passed!`
- `python -m mypy --strict src/sherlock` → `Success: no issues found in 29 source files`
- `node --check src/app.js` → `OK`, `public/src/app.js` → `OK`, `public-light/app.js` → `OK`
- `python -m pytest tests/ -q` → `636 passed, 1 warning` (Starlette)
- Manual: drop `deepseek_data-2026-08-18.zip` → `CASE CREATED investigation_8c5c...` (400ms fade) → `EVIDENCE RECEIVED 1 file(s)` (400ms) → `EVIDENCE REGISTERED deepseek_data-2026-08-18.zip` (400ms) → `MANIFEST BUILT 1 item(s)` (400ms), all 4 lines persist 3s+, `⎘` copies `investigation_...`, bar fills `1.25s`, `DOCKETS`/`EVIDENCE` still after.
- `curl -s https://newsherlock-v1-0-0.web.app/api/health` → `200`, `curl -s https://sherlock-xprize.web.app/api/health` → `200`
- `git -C D:\ERIE status --porcelain` → `0` at `5497446`, `firebase.json` multi-site `newsherlock-v1-0-0` + `sherlock-xprize` both `run newsherlock-api-v1-0-0 us-central1` preserved

## Rollback
- Revert `src/app.js` `stage()` to instant `terminal.append` and remove `stageSleep`/`reveal` + `await 3000`, remove `data-timeline`, revert `src/styles.css` `fade-in`/`copy-btn` append, `cp src/app.js public/src/app.js`.
