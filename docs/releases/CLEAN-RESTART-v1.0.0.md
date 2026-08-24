# Clean Restart — v1.0.0 @ e215855 — Single Source HACKASS Centered

## Before (b179474 double render)
- **Screenshot b179474:** `https://newsherlock-v1-0-0.web.app` double `Find Your Work` hero: top raw `↑ Drop your work here or choose files DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES` `Upload your files. SHERLOCK reconstructs...` + second centered `Find Your Work` with `Drop your work here or choose files DOCUMENTS... ARCHIVES CHOOSE EVIDENCE Choose Files No file chosen` raw input visible, bottom `TALK TO SHERLOCK SHERLOCK TERMINAL` leaking on landing.
- **Cause:** `012cdba` split bug added duplicate `id="drop"` + `id="dropZone"` + `dropZoneLight` with `position:absolute`/`width:50%` + `public-light` flat vs `public` src subdir mismatch, `b179474` HACKASS added `page-center` `hero-center` `drop-card` without removing old `drop` + `dropZoneLight` + `<div id="app">` + `<div id="timeline">` duplicate, `landing()` + `wireShell` + old `wireLanding` + `index.html` static hero all layered, causing double `Find Your Work` (static `index.html` hero + JS `landing()` hero) and raw file input text.
- `curl -s https://newsherlock-v1-0-0.web.app/ | grep -n "Find Your Work" | wc -l` → `3` (should be `1`), `grep drop-card` → `0` or `2`, `CHOOSE EVIDENCE` raw visible.

## After (Clean Single Source)
- **Wipe and recreate single-source files as per spec:**
  - `src/index.html` minimal: `<!DOCTYPE html><html><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/><title>SHERLOCK - Find Your Work</title><link rel="stylesheet" href="./styles.css"/></head><body><div id="root"></div><script type="module" src="./app.js"></script><div id="app"></div></body></html>` (flat for public, `href="./src/styles.css"` for root `index.html` local dev)
  - `src/styles.css` fresh HACKASS beige centered (no old `position:absolute`):
    ```css
    :root{--bg:#f9f9f7;--fg:#070d16;--muted:#8a8f98;--border:#d0d0d0;--accent:#10b981;--card:#fff}
    body{margin:0;background:var(--bg);color:var(--fg);font-family:Inter,system-ui,sans-serif;min-height:100vh;display:flex;flex-direction:column}
    .topbar{display:flex;justify-content:space-between;align-items:center;padding:12px 24px;background:rgba(249,247,247,0.9);border-bottom:1px solid #eee;position:sticky;top:0;z-index:10}
    .page-center{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:80px 24px 40px;max-width:960px;margin:0 auto;width:100%}
    .hero-center{text-align:center}.eyebrow{color:#7dd3e0;font-size:12px;letter-spacing:0.12em}
    .hero-center h1{font-size:64px;font-weight:800}
    .drop-card{width:100%;max-width:640px;margin:48px auto 0;background:var(--card);border:2px dashed var(--border);border-radius:16px;box-shadow:0 4px 24px rgba(0,0,0,0.06);padding:36px 24px;cursor:pointer;transition:all .2s;text-align:center}
    .drop-card:hover,.drop-card.dragover{border-color:var(--accent);background:#f0fdf4}
    .timeline{width:100%;max-width:640px;margin:24px auto 0}
    @keyframes fadeIn{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:translateY(0)}}.fade-in{animation:fadeIn .38s ease}
    .foot{display:flex;gap:12px;align-items:center;justify-content:space-between;padding:12px 24px;border-top:1px solid #eee;background:#fff;margin-top:auto;flex-wrap:wrap}
    ```
  - `src/app.js` single `renderLanding()` + `wire()` with `root.innerHTML=renderLanding()` (single hero `SHERLOCK Find Your Work` + `Reconstruct years...` + single `id="dropZone" class="drop-card"` + `input#fileInput` hidden + `p.hint` + `div#app` + `div#timeline[data-timeline]` + `footer.foot` `SHERLOCK` `CASE:` `G Sign in with Google` `SIGN OUT` `OPEN WORKSPACE →`), `dz`/`fi` single handler `click`/`dragover`/`drop` → `handleFiles()` → `authorizeIfNeeded()` → `POST /api/cases/{id}/evidence` → `stage()` `380ms` `fade-in` `copy-btn` `data-timeline` `3s` retained from `4ac731b`, `signInGoogleBtn`/`signInGoogleBtn2` + `signOutBtn` + `openWorkspaceBtn` → `POST /api/cases` `activeCaseId`, `api()` hardening `28/42/56` intact, `localStorage activeCaseId`.
  - Sync: `public/index.html = src/index.html` flat `href="./styles.css"` `src="./app.js"` + `public-light/index.html` same flat, `index.html` root `href="./src/styles.css"` `src="./src/app.js"` for `python -m sherlock serve`, `public/app.js = src/app.js` etc., `public/src/app.js` etc. for compatibility, all 3 files identical light.
- **Result:** Single `Find Your Work` hero `64px` `800` black centered, beige `single white card dashed rounded shadow` `Drop your work here` `or choose files` `DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES` full, `Upload your files.` below, `timeline` `data-timeline` single, `foot` single, no `TALK TO SHERLOCK` on landing, no `CHOOSE EVIDENCE Choose Files No file chosen` raw, no double hero.

## Validation
- `curl -s https://newsherlock-v1-0-0.web.app/ | grep -n "Find Your Work" | wc -l` → `1` (not `2`/`3`), `grep drop-card` → `1`, `not CHOOSE EVIDENCE` raw, `not TALK TO SHERLOCK` on landing
- `curl -s https://newsherlock-v1-0-0.web.app/api/health` → `200 {"ok":true,"erie_bound":true}`, `sherlock-xprize` `200`
- Manual `https://newsherlock-v1-0-0.web.app/` single hero `64px` beige single white card `hover green` `click opens picker` `drop spec-v1.md` → `CASE CREATED investigation_... 380ms staged 3s once` → `EVIDENCE` → `DOCKETS 12`, no double hero
- `python -m ruff check .` → `All checks passed!`, `mypy --strict src/sherlock` → `Success: no issues found in 29 source files`, `node --check src/app.js` `OK` `public/app.js` `OK` `public-light/app.js` `OK`, `pytest -q` → `636 passed, 1 warning`, `ls public/` + `public-light/` identical `3 files` + `src/` subdir, `cat firebase.json` multi-site both rewrites, `git -C D:\ERIE status --porcelain` → `0` at `5497446`
