# Primary UX Alignment — v1.0.0 @ e215855 — sherlock-xprize Light + newsherlock-v1-0-0 Staging

## Before
- **Screenshot desired:** `https://sherlock-xprize.web.app/#workspace=ingestion` light theme: header `SHERLOCK Find Your Work` logo magnifier + green chart, right `Sign in with Google` + `Open workspace →`, hero `SHERLOCK Find Your Work Reconstruct years of work...`, dashed `Drop your work here or choose files` `DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES`, footer `Upload your files. SHERLOCK reconstructs what happened.`
- **Staging dark:** `https://newsherlock-v1-0-0.web.app` dark `Evidence-first reconstruction / Find out what the record actually says.` with terminal aesthetic, `SIGN IN` fix at `0dc224f` live, `src/app.js:28/42/56` hardening, `DOCKETS` drawer.
- **API gap:** `https://newsherlock-v1-0-0.web.app/api/health` → `200 {"ok":true,"erie_bound":true}` via `firebase.json: newsherlock-v1-0-0 → newsherlock-api-v1-0-0 us-central1`; `https://sherlock-xprize.web.app/api/health` → `200 <!doctype html>` `404` (no `run` rewrite, only `** → /app.html`), old `D:\Sherlock\firebase.json` had no `/api/**` `run`.
- **Infra before:** `firebase hosting:sites:list --project sherlock-xprize` → `newsherlock-v1-0-0` + `sherlock-xprize` distinct, `gcloud run services list --project sherlock-xprize --region us-central1` → `newsherlock-api-v1-0-0` `https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app` rev `00002-kbm` `100%`, `firebase.json` at `D:\NewSherlock` single site `newsherlock-v1-0-0`, `D:\Sherlock\firebase.json` no API rewrite.

## After
- **Both sites rewrites to same Cloud Run `newsherlock-api-v1-0-0` `us-central1`:**
  - `D:\Sherlock\firebase.json` updated (old repo, light primary) — added first rewrite `{"source":"/api/**","run":{"serviceId":"newsherlock-api-v1-0-0","region":"us-central1"}}` before `** → /app.html`, deployed via `firebase deploy --only hosting --project sherlock-xprize` from `D:\Sherlock` (125 files, `sherlock-xprize` release complete).
  - `D:\NewSherlock\firebase.json` converted to multi-site array:
    ```json
    {"hosting":[
      {"site":"newsherlock-v1-0-0","public":"public","rewrites":[{"source":"/api/**","run":{"serviceId":"newsherlock-api-v1-0-0","region":"us-central1"}},{"source":"**","destination":"/index.html"}]},
      {"site":"sherlock-xprize","public":"public-light","rewrites":[{"source":"/api/**","run":{"serviceId":"newsherlock-api-v1-0-0","region":"us-central1"}},{"source":"**","destination":"/index.html"}]}
    ]}
    ```
    Deployed via `firebase deploy --only hosting --project sherlock-xprize` from `D:\NewSherlock` (both sites: `newsherlock-v1-0-0` 3 files `public`, `sherlock-xprize` 3 files `public-light`).
- **Primary light UX:** `sherlock-xprize` now light `Find Your Work` `Drop your work here` preserved, plus new `public-light/` in `D:\NewSherlock` that matches screenshot and is wired to `v1.0.0` backend:
  - `public-light/index.html` — header `SHERLOCK Find Your Work` + `Sign in with Google` (`#signInGoogleBtn` `G` icon) + `Open workspace →`, hero, dashed `Drop your work here or choose files` `DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES`, footer `Upload your files. SHERLOCK reconstructs...`
  - `public-light/app.js` — reuses `api()` hardening copy from `src/app.js:28/42/56` (`threshold 3 cooldown 30000 deadlineMs 10000 degradedEnvelope`), `signInGoogleBtn` click → `POST /api/cases {"name":"event-2026-rc1"}` → `case_id investigation_...` → `localStorage activeCaseId`, header `CASE: ...`, drop zone `POST /api/cases/{id}/evidence` multipart
  - `public-light/styles.css` — light theme `#f9f9f7` bg, `#d0d0d0` dashed, green `#10b981` accent
- **Staging dark preserved:** `newsherlock-v1-0-0` still dark `Evidence-first` with `SIGN IN` fix `0dc224f` (`src/app.js:214 id="signInBtn"`, `wireShell` `signInBtn` handler, `startCase` reuse), `public/` 3 files `index.html` `src/app.js` `src/styles.css` (terminal aesthetic)
- **Both sites live:**
  - `https://newsherlock-v1-0-0.web.app/api/health` → `200 {"ok":true,"erie_bound":true}` via rewrite (dark staging)
  - `https://sherlock-xprize.web.app/api/health` → `200 {"ok":true,"erie_bound":true}` via rewrite (light primary, after fix)
  - `https://newsherlock-v1-0-0.web.app/` → `200 <!doctype html> Evidence-First` dark, `https://sherlock-xprize.web.app/` → `200 <!doctype html> Find Your Work` light (screenshot match)
  - `Sign in with Google` on light → `POST https://sherlock-xprize.web.app/api/cases` `200 {"case_id":"investigation_71cc..."}`, `localStorage activeCaseId`, drop `POST /evidence` `200 {"registered":[{"canonical_id":"canonical_0bf..."}]}` (tested via `httpx` and `curl -F`)

## Validation
- `firebase hosting:sites:list --project sherlock-xprize` → `newsherlock-v1-0-0 https://newsherlock-v1-0-0.web.app` + `sherlock-xprize https://sherlock-xprize.web.app` distinct
- `gcloud run services list --project sherlock-xprize --region us-central1` → `newsherlock-api-v1-0-0 us-central1 https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app rev 00002-kbm 100%`
- `curl -s https://newsherlock-v1-0-0.web.app/api/health` → `200`, `curl -s https://sherlock-xprize.web.app/api/health` → `200` after fix (before `200 <!doctype html>`)
- `curl -s https://newsherlock-v1-0-0.web.app/ | head` → `Evidence-First`, `curl -s https://sherlock-xprize.web.app/ | head` → `Find Your Work`
- Manual light: `https://sherlock-xprize.web.app/#workspace=ingestion` click `Sign in with Google` → Network `POST /api/cases 200 investigation_...`, `localStorage.getItem('activeCaseId')`, drop files → `POST /evidence 200`
- `python -m ruff check .` → `All checks passed!`, `mypy --strict src/sherlock` → `Success: no issues found in 29 source files`, `node --check src/app.js` → `OK`, `node --check public/src/app.js` + `public-light/app.js` → `OK`, `pytest -q` → `636 passed, 1 warning`, `grep -n "circuitBreaker" src/app.js` → `28,42,56` intact
- `git -C D:\ERIE status --porcelain` → `0` at `54974468a4bad8f8d228222f3f36c3f279edc85a` (`5497446`)

## Rollback
- `firebase.json` multi-site can be reverted to single site `newsherlock-v1-0-0` only; `D:\Sherlock\firebase.json` can remove `/api/**` run rewrite
- `git checkout c7f3828` (before `0dc224f` sign-in fix) or `e215855` (docs lock) or `5ebfe3b` (`v1.0.0-rc1`)
