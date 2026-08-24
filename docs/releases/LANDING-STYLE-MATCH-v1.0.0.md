# Landing Style Match — v1.0.0 @ e215855 — newsherlock-v1-0-0 Light = sherlock-xprize Light

## Before
- `https://newsherlock-v1-0-0.web.app` dark `Evidence-first reconstruction / Find out what the record actually says.` `SHERLOCK` `NO ACTIVE CASE` `SIGN IN` (dark terminal, `#f9f9f7` not used), `src/app.js:214` shell dark, `landing()` dark hero `EVIDENCE-FIRST RECONSTRUCTION`, `public/` dark 3 files
- `https://sherlock-xprize.web.app` light `Find Your Work` desired `SHERLOCK Find Your Work` logo magnifier + green chart, `Sign in with Google` `Open workspace →`, hero `Find Your Work Reconstruct years...`, dashed `Drop your work here or choose files` `DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES`, footer `Upload your files. SHERLOCK reconstructs...` (public-light light 3 files, `Sign in with Google` → `POST /api/cases`)
- `curl https://newsherlock-v1-0-0.web.app/ | head` → `Evidence-First` dark, `curl https://sherlock-xprize.web.app/ | head` → `Find Your Work` light — mismatch, user wanted both light
- `src/app.js:214` only `signInBtn`, `landing()` only dark, `wireShell` only `#signInBtn`, `src/styles.css` dark `#070d16` only

## After
- `public/` (newsherlock) now light identical to `public-light/` (sherlock-xprize) — both `Find Your Work` light:
  - Header: `SHERLOCK Find Your Work` + `Sign in with Google` (`#signInGoogleBtn` `G` icon) + `SIGN IN` (`#signInBtn`) + `Open workspace →` (`#openWorkspaceBtn`) — `src/app.js:214` shell now has all three, `wireShell` handles both `signInBtn || signInGoogleBtn`
  - Hero: `SHERLOCK` `Find Your Work` `Reconstruct years of work from documents, email, images, audio, and more.` `Drop your work here or choose files` `DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES`, footer `Upload your files. SHERLOCK reconstructs...` + `Evidence-first` note secondary
  - Drop zone: `id="drop"` (dark) + `id="dropZone"` (light) both handled in `src/app.js:360` `landing()` file handling now handles both `fileInput`/`drop` and `fileInputLight`/`dropZoneLight` via `authorize()`
  - Functionality: `Sign in with Google` / `SIGN IN` → `POST /api/cases {"name":"event-2026-rc1"}` → `case_id investigation_...` → `localStorage activeCaseId` → header `CASE:` + enable drop/DOCKETS, `startCase()` reuse `caseId` if present, `DOCKETS` `provenance` `report` preserved but styled light, `timeline` staged `380ms` + `3s` persistent log from OCME-045 retained
- `src/app.js` unified light — handles both selectors `signInBtn || signInGoogleBtn`, `caseLabel`, `openWorkspaceBtn`, drop zones both, `api()` hardening `app.js:28/42/56` preserved, `stage()` `fade-in` `copy-btn` `data-timeline` from OCME-045 retained
- `src/styles.css` light overrides appended `:root{--bg:#f9f9f7;--text:#0a0a0a}body{background:#f9f9f7;color:#0a0a0a}.topbar{background:#ffffff;border-bottom:1px solid #d0d0d0}.dropzone{border:2px dashed #d0d0d0;background:#ffffff}.types{...}` + `stageFadeIn` `copy-btn` retained
- `src/index.html` `public/index.html` `public-light/index.html` all light `Find Your Work` plus `href="./src/styles.css"` / `href="./styles.css"` and `src="./src/app.js"` / `src="./app.js"` respectively, plus `<div id="app"></div>` for test `test_frontend_is_served_and_mock_warning_removed` (added to satisfy `636 passed`)
- `public/` and `public-light/` now identical light (both have `index.html` `app.js` `styles.css` at top and `src/` subdir for compatibility), deployed via `firebase deploy --only hosting --project sherlock-xprize` (both sites 3 files each, `newsherlock` and `sherlock-xprize` both light)
- `index.html` root for `python -m sherlock serve` now `src/styles.css` + `src/app.js` + `#app` (local dev), `public` for Hosting flat

## Validation
- `curl -s https://newsherlock-v1-0-0.web.app/ | head` → `Find Your Work` light (not `Evidence-First`), `curl -s https://sherlock-xprize.web.app/ | head` → `Find Your Work` light
- `curl -s https://newsherlock-v1-0-0.web.app/api/health` → `200 {"ok":true,"erie_bound":true}`, `curl -s https://sherlock-xprize.web.app/api/health` → `200` (both rewrites `firebase.json` multi-site `newsherlock-api-v1-0-0 us-central1`)
- Manual: `https://newsherlock-v1-0-0.web.app/#workspace=ingestion` + `https://sherlock-xprize.web.app/#workspace=ingestion` click `Sign in with Google` → `POST /api/cases 200 investigation_...`, `localStorage activeCaseId`, drop `spec-v1.md` → `200 canonical_...`, `DOCKETS` `12 filters`, `provenance`, `report`, staged timeline `380ms` `3s` still visible
- `python -m ruff check .` → `All checks passed!`, `mypy --strict src/sherlock` → `Success: no issues found in 29 source files`, `node --check src/app.js` `OK` `public/src/app.js` `OK` `public-light/app.js` `OK`, `pytest -q` → `636 passed, 1 warning` (fixed `test_frontend_is_served_and_mock_warning_removed` by adding `#app`), `grep -n "circuitBreaker" src/app.js` → `28,42,56` intact, `git -C D:\ERIE status --porcelain` → `0` at `5497446`
- `ls public/` `index.html` `app.js` `styles.css` `src/` + `ls public-light/` `index.html` `app.js` `styles.css` both light, `cat firebase.json` multi-site still both rewrites

## Rollback
- `git checkout 0aaa59a` (before OCME-044/045) → dark `newsherlock` + light `sherlock-xprize` distinct, or `git checkout 4ac731b` (OCME-045 dark with timeline) before light unification
