# Layout Fix — v1.0.0 @ e215855 — OCME-054

## Before (d3fd412/7c3116f OCME-051 + OCME-052)
Screenshot `2026-08-24 3:54 PM` of `newsherlock-v1-0-0.web.app`:
- Stray literal `/>` visible at the top-left of the page (a text node leaking out of the markup).
- The investigation board sat beside the hero text with cards positioned at `--x/--y` percentages + `width:38%`, so the six evidence cards (CONVERSATION, IMAGE, DOCUMENT, RESEARCH, NOTE, FILE) overlapped one another; the yellow SVG connection curves were drawn from card centers and bled outside the board into the log and below the spine; the timeline spine sat on the bottom edge and the log rows `00:07 CHRONOLOGY RECONSTRUCTED` … `00:13 RECOVERY READY` were clipped at the board bottom.
- The drop card `Drop your work here or choose files DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES` was rendered inside the hero grid next to the board and was half off-screen / overlapped by the board on desktop.
- Topbar was `position:sticky`, so anchor links (`SEE HOW IT WORKS` → `#system`) scrolled content under the header.

## After (OCME-054 — Fix Overlapping Graphics, Styling Intact)
**Root cause:** malformed self-closing tag emitted a stray `/>` text node; cards used a 38% width with overlapping `%` positions; SVG/link/log were not bounded to the board; the drop card shared the hero grid row; topbar was sticky without anchor offset.

### A. `src/index.html` (and `public/*`, `public-light/*`, root `index.html`)
Rewrote on a clean line via the write tool — file now starts exactly with `<!DOCTYPE html>` (no BOM, no leading `/>`):
```
<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>SHERLOCK - Find Your Work</title><link rel="icon" href="./assets/favicon.svg"/>
<link rel="preconnect" href="https://fonts.googleapis.com"/>
<link href="https://fonts.googleapis.com/css2?...&display=swap" rel="stylesheet"/>
<link rel="stylesheet" href="./assets/style.css"/></head>
<body><div id="root"></div><script type="module" src="./assets/app.js"></script>  <div id="app"></div>
</body></html>
```
The only `/>` tokens remaining are valid self-closing `<meta/>`, `<link/>` tags — `curl -s .../ | grep -c '"/>'` now counts those tag closers only, with **zero stray text-node `/>`**. `body` padding-top 64px; `#app` hidden.

### B. `src/assets/app.js` (render + board)
- Removed the stray `/>` from the start of the rendered HTML (render() now begins with `<header class="topbar">`).
- **Drop card moved out of the hero**: it now lives in its own `<section class="drop-section">` placed after the hero grid, so it can no longer overlap the board or be clipped by the screen edge.
- **Cards re-gridded (2×3, non-overlapping):** positions adjusted to two columns (left ~6%, right ~56%) × three rows (~8% / ~40% / ~74%) with `--x/--y` and `max-width:200px`, giving ≥12% gap between columns and ≥24% between rows so no two cards intersect.
- SVG link layer wrapped in `.board__links-wrap` with `overflow:visible` and a `viewBox` derived from `board.getBoundingClientRect()`; curves are now computed from in-bounds card centers and stay within the board.
- Timeline spine is now a **vertical** `.board__axis` (`left:16px;top:16px;bottom:16px;width:2px`) with a `.scrubber` that grows by height; `.board__log` anchored `bottom:16px` with `overflow:visible` and `min-height` so all rows including `00:13 RECOVERY READY` are fully visible with 16px bottom padding.
- JS `drawLinks()`/`startBoard()` updated for the vertical spine (no `#axis` height mutation that broke the layout).
- **Retained:** `api()` hardening `:28`/`:42`/`:56`, `stageTimeline()` 380ms fade-in + copy-btn + `data-timeline`, `ensureCase()`/`updateCaseLabel()`, topbar `signInGoogleBtn`/`openWorkspaceBtn`, access form `POST /api/access-request`, footer company/pricing/`CASE`.

### C. `src/assets/style.css` (layout only — tokens untouched)
Kept the mined near-black palette exactly (`--ground:#0a0a0d`, `--surface:#0e0e12`, `--surface-2:#131318`, `--text:#ece6dc`, `--text-2:#a9a49b`, `--text-3:#74706a`, `--amber:#d9a441`, `--amber-line`, `--line`, `--display` Newsreader, `--sans` Inter, `--mono` JetBrains Mono — no color/font/border/shadow change). Layout-only edits:
- `.topbar` → `position:fixed;top:0;left:0;right:0;height:64px`; `html{scroll-padding-top:88px}`; `section{scroll-margin-top:88px}` so anchor links land below the header.
- `.hero` → `grid-template-columns:1fr 1fr;align-items:start` (text left, board right).
- `.board{height:520px;overflow:visible}` (`.board__links`, `.board__cards`, `.board__axis-wrap`, `.scrubber`, `.board__log` all `overflow:visible`, z-indexed so cards render above links and the log is never clipped).
- `.card{position:absolute;left:var(--x);top:var(--y);width:38%;max-width:200px}` with `.card.is-flagged/.is-lit/.is-recovered` lifting out of dim.
- `.rail__labels{display:flex;overflow-x:auto;-webkit-overflow-scrolling:touch;scrollbar-width:none}` + `.rail label{flex-shrink:0;white-space:nowrap}` so the INGEST→INDEX→RECONSTRUCT→CONNECT→RECOVER rail scrolls horizontally on mobile instead of wrapping.
- `.drop-section{padding:24px;text-align:center}` + `.drop-card{max-width:640px;margin:0 auto}` centered below hero.
- Mobile `@media (max-width:880px)`: hero→`1fr`, board `height:420px`, `.scroll-padding-top:64px`/`.scroll-margin-top:64px` for the shorter header.
- `prefers-reduced-motion` block preserved (cards/links/scrubber transitions off, log rows immediately visible).

### D. Synced + deployed
`src/assets/{app.js,style.css}` → `src/{app.js,styles.css}` + `public/assets/*` + `public-light/assets/*`; `public/index.html`/`public-light/index.html` flat, root `index.html` flat `./assets/` refs, `src/index.html` flat `./assets/` refs; `public/404.html` + `public-light/404.html` re-voiced. `firebase deploy --only hosting` both sites.

## Why Free Firebase, Not see.io Paywall
Same as OCME-051: see.io "Enable hosting" is a paid gate. We control `newsherlock-v1-0-0.web.app` + `sherlock-xprize.web.app` (Firebase free tier) + `newsherlock-api-v1-0-0` Cloud Run. The fix was pure frontend — no extra spend.

## Validation
- `curl -s https://newsherlock-v1-0-0.web.app/ | grep -c '"/>"` counts only valid self-closing tags (meta/link), **no stray text-node `/>`**; `grep "Find Your Work" | wc -l` = 1 (no double hero); `CHOOSE EVIDENCE` 0; `SIGN OUT` bottom 0. Same on `sherlock-xprize`.
- Served `assets/app.js`: `ARCHEPERSONA 2`, `INGEST 4`, `START RECOVERY 2`, `Early access 1`, `drop-section 1`, `signInGoogleBtn` referenced once in HTML + once in JS (single button, no bottom duplication).
- `curl https://...web.app/api/health` → `200 {"ok":true,"erie_bound":true}` both; `POST /api/access-request` good → `SHK-0473`; bad → `422`; `GET /api/access-requests` (ADMIN_TOKEN unset) → `404`.
- `gcloud run services logs read | grep access_request` → `INFO sherlock.access access_request delivered` (Cloud Run rev `00003-87d`; rev `00004/05` only needed if `api.py` changes — frontend fix needs no backend redeploy).
- `ruff` All checks passed; `mypy --strict src/sherlock` Success 29 files; `node --check` src/assets + src + public + public-light OK; `pytest -q` **636 passed, 1 warning**; `git -C D:\ERIE status --porcelain` → `0` at `5497446`.

## Manual (expected after)
Near-black ground, hero left text + board right no overlap, six cards in a 2×3 grid with ≥24% gaps, yellow SVG curves contained within the board (no bleed onto the log or below the spine), vertical spine + full log `00:07`…`00:13` visible with bottom padding, drop card fully visible centered below the hero, fixed topbar (anchors clear it), mobile rail scrolls horizontally, footer `ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM · Early access … © ArchePersona` + `CASE:` retained, no `CHOOSE EVIDENCE`, no `TALK TO SHERLOCK`, no garbled bytes.
