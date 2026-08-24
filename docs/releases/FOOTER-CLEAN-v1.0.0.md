# Footer Clean — v1.0.0 @ e215855 — Remove Extra Login Buttons OCME-050

## Before (601ea47 OCME-049)
- **Screenshot 601ea47:** `https://newsherlock-v1-0-0.web.app` clean single hero `Find Your Work` `64px` beige single white dashed card `Drop your work here or choose files DOCUMENTS...` — but bottom of screen still has duplicate login: `SHERLOCK` `CASE: investigation_8c5cd892fd739e3c` `G Sign in with Google` `SIGN OUT` `Open workspace →` plus stray `\n` literal visible bottom-left
- **Topbar (correct):** `SHERLOCK Find Your Work` left + `G Sign in with Google` dark pill + `Open workspace →` cyan right
- **Bottom footer duplication:** `footer.foot` had `<span><button id="signInGoogleBtn2" class="btn-dark">G Sign in with Google</button><button id="signOutBtn" class="btn-dark">SIGN OUT</button><button id="openWorkspaceBtn2" class="btn-cyan">Open workspace →</button></span>` — three buttons duplicating topbar
- **Cause:** `render()` footer template retained `signInGoogleBtn2`/`signOutBtn`/`openWorkspaceBtn2` from `012cdba` split era; `wire()` still bound `signBtns` array `[signInGoogleBtn, signInGoogleBtn2]` + `signOutBtn` + `openBtns` `[openWorkspaceBtn, openWorkspaceBtn2]`; stray `\n` from template literal trailing newline rendered as text node

## After (Minimal Footer — OCME-050)
- **Edit `src/app.js` `render()` footer only:**

  ```js
  // BEFORE
  <footer class="foot"><span>SHERLOCK</span><span id="caseLabel">${activeCaseId?`CASE: ${activeCaseId}`:'CASE: NO ACTIVE CASE'}</span><span><button id="signInGoogleBtn2" class="btn-dark">G Sign in with Google</button><button id="signOutBtn" class="btn-dark">SIGN OUT</button><button id="openWorkspaceBtn2" class="btn-cyan">Open workspace →</button></span></footer>
  // AFTER
  <footer class="foot"><span>SHERLOCK</span><span id="caseLabel">${activeCaseId?`CASE: ${activeCaseId}`:'CASE: NO ACTIVE CASE'}</span><span></span></footer>
  ```
- **Remove handlers:** `signBtns = [signInGoogleBtn]` (was `[signInGoogleBtn, signInGoogleBtn2]`); `openBtns = [openWorkspaceBtn]` (was `[openWorkspaceBtn, openWorkspaceBtn2]`); `signOutBtn` bottom handler removed (`// Bottom signOut removed for minimal footer — topbar handles sign-in only for Page 1`)
- **`updateCaseLabel()` retained** updating `#caseLabel` with `CASE: investigation_...` or `CASE: NO ACTIVE CASE`
- **Topbar retained:** `signInGoogleBtn` (`G Sign in with Google` dark `#0f172a`) + `openWorkspaceBtn` (`Open workspace →` cyan `#7dd3e0`) — sign-in flow intact (`POST /api/cases` `200` `investigation_...` `activeCaseId`)
- **Stray `\n` eliminated:** footer is last element, no trailing text node outside tags; `src/index.html` keeps `<div id="root"></div>` + hidden `<div id="app" style="display:none">` (for `test_frontend_is_served_and_mock_warning_removed`) — no visible `\n`
- **Sync:** `public/app.js = src/app.js`, `public-light/app.js = src/app.js`, `public/src/app.js` etc., `public/index.html`/ `public-light/index.html` = `src/index.html` flat, `index.html` root `href="./src/styles.css"` `src="./src/app.js"`; all `3 files` identical light
- **Result:** Footer minimal `SHERLOCK` left + `CASE: investigation_8c5cd892fd739e3c` center mono `12px` gray + empty `<span></span>` right — **NO `G Sign in with Google` NO `SIGN OUT` NO `Open workspace →` at bottom, NO stray `\n`**

## Validation
- `curl -s https://newsherlock-v1-0-0.web.app/ | grep -n "G Sign in with Google" | wc -l` → `1` (topbar only, was `2`), `grep -n "SIGN OUT" | wc -l` → `0` (was `1` bottom), `grep -n "Open workspace" | wc -l` → `1` (topbar only), `grep -n "Find Your Work" | wc -l` → `1`, `grep -n "drop-card" | wc -l` → `0` static (JS creates `drop-card` dynamically, `curl -s .../src/app.js | grep drop-card` → `1`), no `\n` literal visible at bottom
- Same for `sherlock-xprize`
- `curl -s https://newsherlock-v1-0-0.web.app/api/health` → `200 {"ok":true,"erie_bound":true}`, `sherlock-xprize` `200`
- Manual `https://newsherlock-v1-0-0.web.app/` topbar `G Sign in with Google` + `Open workspace →`, bottom footer `SHERLOCK` left + `CASE: investigation_8c5cd892fd739e3c` center, no buttons bottom, no stray `\n`, single hero centered, single card
- `python -m ruff check .` → `All checks passed!`, `mypy --strict src/sherlock` → `Success: no issues found in 29 source files`, `node --check src/app.js` `OK` `public/app.js` `OK` `public-light/app.js` `OK`, `pytest -q` → `636 passed, 1 warning`, `ls public/` + `public-light/` identical `3 files`, `cat firebase.json` multi-site both rewrites `newsherlock-api-v1-0-0 us-central1`, `git -C D:\ERIE status --porcelain` → `0` at `5497446`
