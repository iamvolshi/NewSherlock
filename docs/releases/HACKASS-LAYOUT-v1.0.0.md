# HACKASS Layout — v1.0.0 @ e215855 — Centered Card (Beige #f9f9f7)

## Before (012cdba + 4ac731b)
- **Screenshot 012cdba:** `https://newsherlock-v1-0-0.web.app` light `Find Your Work` but drop zone split bug: `Reconstruct years of work from doc...` `nts, email...` clipped by vertical dashed line, `Drop here` left/right split, `or ch files` clipped, `DOCUMENTS · EMAIL · I ES · AUDIO · ARCHIVES` split `I ES`, footer `CASE: INVESTIGATION_BC...` overlapping `G SIGN IN WITH GOOGLE` `SIGN OUT` `OPEN WORKSPACE →`
- **Cause:** OCME-044 unified light added duplicate `id="drop"` + `id="dropZone"` + `dropZoneLight` with `position:absolute`/`width:50%`/`float` from dark `src/styles.css` (single line minified) + `public-light` flat vs `public` src subdir mismatch, `landing()` still `EVIDENCE-FIRST` dark hero with `dropzone id="drop"` vs static `public-light/index.html` `dropZone` light, `wireShell` only `#signInBtn` not `#signInGoogleBtn` for light.
- **HACKASS ref:** `https://buildintelligence.web.app` — `BuildPrint` pill left + `Agent Terminal` pill right, bg `#faf6ef` off-white, center `HACKASS` gold gradient serif `~96px` + `hackathon assassin` pink, `What do you want to build?` bubble, centered card `Describe what you want to build...` `border-radius 16px` `max-width 720px` white shadow, `Skip interview` + `Ctrl+Enter` + `Send` black pill, note `ARCHEMADA will ask...`, footer `Connected` + `Credit 165:00` + `Build`

## After (HACKASS-inspired centered)
- **Background:** `#f9f9f7` / `#faf6ef` off-white beige (like HACKASS `#faf6ef`), not pure white, `body{background:var(--bg)}`
- **Top bar:** `SHERLOCK Find Your Work` mono `12px` tracking left (like `BuildPrint` pill but text), right `G SIGN IN WITH GOOGLE` dark pill `#0f172a` + `OPEN WORKSPACE →` cyan `#7dd3e0` (like `Agent Terminal`)
- **Hero centered:** `SHERLOCK` cyan `12px` eyebrow, `Find Your Work` `64px` `800` black centered, `Reconstruct years of work from documents, email, images, audio, and more.` `18px` gray `#8a8f98` `max-width 600px` centered, no clip (full sentence)
- **Centered card drop zone** like HACKASS input card: `max-width 640px` `margin 48px auto` `background #fff` `border 2px dashed #d0d0d0` `border-radius 16px` `box-shadow 0 4px 24px rgba(0,0,0,0.06)` `padding 36px 24px` `hover/dragover border-color #10b981 background #f0fdf4` — single `id="dropZone" class="drop-card"` with `drop-inner` `strong Drop your work here 18px` `span or choose files 14px gray` `pills DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES 11px uppercase gray` + hidden `input#fileInput`, no vertical split, no `I ES`, no `or ch` clip
- **Below card:** `Upload your files. SHERLOCK reconstructs what happened.` `14px` gray, `Upload your files.` bold black (like HACKASS note)
- **Footer:** `SHERLOCK` + `CASE: INVESTIGATION_BC...` + `G SIGN IN WITH GOOGLE` + `SIGN OUT` + `OPEN WORKSPACE →` `display:flex` `justify-content:space-between` `flex-wrap:wrap` `12px` `border-top #eee` `background #fff` `margin-top:auto`, not overlapping
- **Markup:** `src/index.html` `public/index.html` `public-light/index.html` all unified HACKASS:
  ```html
  <header class="topbar"><div class="brand">SHERLOCK Find Your Work</div><div class="actions"><button id="signInGoogleBtn" class="btn-dark">G SIGN IN WITH GOOGLE</button><button id="openWorkspaceBtn" class="btn-cyan">OPEN WORKSPACE →</button></div></header>
  <main class="page-center"><div class="hero-center"><span class="eyebrow">SHERLOCK</span><h1>Find Your Work</h1><p class="sub">Reconstruct...</p></div><div id="dropZone" class="drop-card"><div class="drop-inner"><strong>Drop your work here</strong><span>or choose files</span><div class="pills">DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES</div></div><input id="fileInput" type="file" multiple hidden /></div><p class="hint"><strong>Upload your files.</strong> SHERLOCK reconstructs...</p><div id="app"></div><div id="timeline" data-timeline class="timeline"></div></main>
  <footer class="foot"><span>SHERLOCK</span><span id="caseLabel">CASE: NO ACTIVE CASE</span>...</footer>
  ```
  Single `id="dropZone"` `drop-card`, no duplicate `id="drop"` wrapper, no `position:absolute` split, keep `#app` for test.
- **app.js:** `landing()` now returns `hero-center` + `drop-card` single, `wireShell()` + `wireLanding` handles `dropZone` + `fileInput` single handler `dz.addEventListener('click'|'dragover'|'drop')` + `fi.addEventListener('change')` → `authorizeIfNeeded()` → `uploadEvidence()` → `revealTimeline()` with `380ms` stagger `stageSleep` `fade-in` `copy-btn` `data-timeline` retained from `4ac731b`, `signInGoogleBtn || signInBtn` + `openWorkspaceBtn` → `POST /api/cases` `activeCaseId`, `api()` hardening `28/42/56` intact, `localStorage activeCaseId`
- **styles.css:** HACKASS beige centered `src/styles.css` `public/styles.css` `public-light/styles.css` `public/src/styles.css` all updated:
  ```css
  :root{--bg:#f9f9f7;--fg:#070d16;--muted:#8a8f98;--border:#d0d0d0;--accent:#10b981;--card:#ffffff}
  .page-center{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:80px 24px 40px;max-width:960px;margin:0 auto;width:100%}
  .hero-center{text-align:center}.eyebrow{color:#7dd3e0;font-size:12px;letter-spacing:0.12em}
  .hero-center h1{font-size:64px;font-weight:800}
  .drop-card{width:100%;max-width:640px;margin:48px auto 0;background:var(--card);border:2px dashed var(--border);border-radius:16px;box-shadow:0 4px 24px rgba(0,0,0,0.06);padding:36px 24px;cursor:pointer;transition:all 0.2s;text-align:center}
  .drop-card:hover,.drop-card.dragover{border-color:var(--accent);background:#f0fdf4}
  ```
  Removed `position:absolute`/`width:50%`/`float` that caused split.

## Validation
- `git status --porcelain` before `0` at `012cdba` + `4ac731b`, after new commit
- `curl -s https://newsherlock-v1-0-0.web.app/ | grep -n "drop-card\|Find Your Work\|DOCUMENTS" | head` → single `drop-card`, full `Reconstruct years of work from documents, email, images, audio, and more.` not clipped, `DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES` full not `I ES`, `curl -s https://sherlock-xprize.web.app/ | grep` same clean
- `curl -s https://newsherlock-v1-0-0.web.app/api/health` → `200 {"ok":true,"erie_bound":true}`, `sherlock-xprize` `200`
- Manual: `https://newsherlock-v1-0-0.web.app/` hero centered `64px` beige `single white card dashed rounded shadow` `hover green` `click opens picker` `drop spec-v1.md` → `CASE CREATED investigation_... 380ms staged 3s` → `EVIDENCE` → `DOCKETS 12`, no split, no `or ch` clip
- `python -m ruff check .` → `All checks passed!`, `mypy --strict src/sherlock` → `Success: no issues found in 29 source files`, `node --check src/app.js` `OK` `public/app.js` `OK` `public-light/app.js` `OK`, `pytest -q` → `636 passed, 1 warning`, `ls public/ + public-light/` identical `3 files` + `src/` subdir, `cat firebase.json` multi-site both rewrites, `git -C D:\ERIE status --porcelain` → `0` at `5497446`

Mapping BuildPrint → SHERLOCK, Describe what you want to build... → Drop your work here, Send → OPEN WORKSPACE
