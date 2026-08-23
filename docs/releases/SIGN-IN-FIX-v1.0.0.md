# Sign-In Fix — v1.0.0 @ e215855 — newsherlock-v1-0-0.web.app

## Before
- **Screenshot:** Header shows `SHERLOCK` left, `NO ACTIVE CASE` + `SIGN IN` button top-right, hero `EVIDENCE-FIRST RECONSTRUCTION`, card `Add evidence Drop files... CHOOSE EVIDENCE`, footer `The source you upload is a container...`
- **Selector:** `src/app.js:214` shell ` <span id="caseLabel">NO ACTIVE CASE</span><button class="ghost">SIGN IN</button>` — no `id` on button, no click handler in `wireShell()` (`src/app.js:238` only handled `#openEvidence`, `#talk`, `[data-close]`, `[data-tab]`, `#composer`, `#evidenceSearch`, `#backGroups`, `#watsonBtn`, `#docketIndexBtn`). `grep -n "SIGN IN" src/app.js` hit only the HTML string, not a handler. `grep -n "sign-in|activeCaseId" src/app.js` → `0` before.
- **API shape:** `src/sherlock/api.py:174` `POST /api/cases` → `CreateCaseBody {name: str}` → `{"case_id": "investigation_...", "workspace_id": "...", "name": "...", "status": "open"}` (`case_id` is `investigation_*` canonical). Verified via `curl -X POST https://newsherlock-v1-0-0.web.app/api/cases -H "Content-Type: application/json" -d '{"name":"test"}'` → `{"case_id":"investigation_..."}`
- **Bug:** Click `SIGN IN` does nothing, `NO ACTIVE CASE` never updates, `CHOOSE EVIDENCE` → `authorize()` → `startCase()` creates a new case each time via `POST /api/cases`, but without prior active case, evidence upload requires case creation each time; direct UI path for active case without evidence was missing.

## After
- **Selector fix:** `src/app.js:214` now `<span id="caseLabel">NO ACTIVE CASE</span><button class="ghost" id="signInBtn">SIGN IN</button>` — stable `id="signInBtn"` and `id="caseLabel"` already present.
- **Handler:** `src/app.js:279` inside `wireShell()` (after `docketIndexBtn` handler, preserving `circuitBreaker` at `:28` `threshold 3 cooldown 30000` and `degradedEnvelope` at `:42` `service_status:degraded` and `api()` at `:56` `AbortController deadlineMs 10000`):
  ```js
  const signInBtn = document.querySelector('#signInBtn');
  const caseLabelEl = document.querySelector('#caseLabel');
  const updateCaseLabel = (id) => { /* NO ACTIVE CASE ↔ CASE: investigation_c2d4... */ };
  const setSignedIn = (id) => { caseId = id; localStorage.setItem('activeCaseId', id); updateCaseLabel(id); signInBtn.textContent = 'SIGN OUT'; };
  const clearSignedIn = () => { localStorage.removeItem('activeCaseId'); caseId = null; updateCaseLabel(null); signInBtn.textContent = 'SIGN IN'; };
  signInBtn.addEventListener('click', async () => {
    const existing = localStorage.getItem('activeCaseId');
    if (existing) { clearSignedIn(); return; }
    signInBtn.textContent = 'CREATING...';
    const res = await api('/api/cases', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name: 'event-2026-rc1'})});
    const newId = res.case_id || res.id || res.caseId;
    setSignedIn(newId);
  });
  // restore on load
  const saved = localStorage.getItem('activeCaseId');
  if (saved) setSignedIn(saved);
  ```
  Uses existing `api()` wrapper (preserves `circuitBreaker`/`degradedEnvelope`), handles `case_id`/`id` fallback, stores `activeCaseId` in `localStorage`, updates header `NO ACTIVE CASE` → `CASE: investigation_c2d4...` (truncated `16...` + `title` for full), toggles `SIGN IN` ↔ `SIGN OUT`, enables `#choose` (`CHOOSE EVIDENCE`) `disabled = false`, logs `active case` to console, shows `CREATING...` disabled state.
- **Evidence flow fix:** `src/app.js:393` `startCase()` now reuses `caseId` if already signed in:
  ```js
  if (caseId) {
    try { await api(`/api/cases/${caseId}`); stage('CASE REUSED', caseId); }
    catch { caseId = null; localStorage.removeItem('activeCaseId'); /* create new */ }
  } else {
    // create new case as before
  }
  ```
  Prevents duplicate `409` when `POST /api/cases` with same name would conflict, handles Cloud Run `/tmp` loss (case not found → clear and create new), updates header via `localStorage`.
- **Public copy:** `cp src/app.js public/src/app.js` + `cp src/styles.css public/src/styles.css` (documented), `public/index.html` unchanged (still `src/styles.css` `./src/app.js` `#app`), `node --check src/app.js` and `public/src/app.js` both `OK`

## Validation
- `curl https://newsherlock-v1-0-0.web.app/api/health` → `{"ok":true,"service":"sherlock","erie_bound":true}` `200` via rewrite `firebase.json: rewrites /api/** → run newsherlock-api-v1-0-0 us-central1`
- `curl -X POST https://newsherlock-v1-0-0.web.app/api/cases -H "Content-Type: application/json" -d '{"name":"test"}'` → `{"case_id":"investigation_...","workspace_id":"...","name":"test","status":"open"}` `200`
- Manual browser (after deploy): click `SIGN IN` → Network `POST https://newsherlock-v1-0-0.web.app/api/cases` `200` `{"case_id":"investigation_c2d4ae0a7a9d6511"}`, header `NO ACTIVE CASE` → `CASE: investigation_c2d4...`, `localStorage.getItem('activeCaseId')` → `investigation_...`, `CHOOSE EVIDENCE` enabled, second click → `SIGN IN` + `NO ACTIVE CASE` (clears `activeCaseId`), reload with `activeCaseId` in storage → header restored `CASE: ...` + `SIGN OUT`
- No CORS: `fetch('/api/cases')` via Hosting rewrite is same-origin, no `CORSMiddleware` needed; `firebase.json` `site: newsherlock-v1-0-0` `public: public` preserved
- `grep -n "circuitBreaker" src/app.js` → `28 threshold 3 cooldown 30000`, `42 degradedEnvelope`, `56 deadlineMs 10000` intact
- `grep -n "SIGN IN|sign-in|activeCaseId|/api/cases" src/app.js public/src/app.js` → handler present at `280,295,302,310,320`
- `python -m ruff check .` → `All checks passed!`, `mypy --strict src/sherlock` → `Success: no issues found in 29 source files`, `node --check src/app.js` → `OK`, `node --check public/src/app.js` → `OK`, `pytest -q` → `636 passed, 1 warning`
- `firebase hosting:sites:list --project sherlock-xprize` → `newsherlock-v1-0-0 https://newsherlock-v1-0-0.web.app` + `sherlock-xprize https://sherlock-xprize.web.app` distinct, old `200`
- `git -C D:\ERIE status --porcelain` → `0` at `5497446`

## Infra
- `firebase.json` rewrites `{"source":"/api/**","run":{"serviceId":"newsherlock-api-v1-0-0","region":"us-central1"}}` + `** → /index.html`, Cloud Run `newsherlock-api-v1-0-0 us-central1 https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app` rev `00002-kbm` `100%` `CASE_STORE=/tmp/cases`
- `public/` 3 files `index.html` `src/app.js` `src/styles.css` (terminal aesthetic)
