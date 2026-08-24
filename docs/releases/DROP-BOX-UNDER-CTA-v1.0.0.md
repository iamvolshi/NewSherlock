# Drop Box Under CTA — v1.0.0 @ 4e0c5a2 — OCME-061

## Before (after OCME-060, eaa7413)
`image_487663.png` + `image_1f1f4c.png` (2026-08-24 5:22 PM) of `newsherlock-v1-0-0.web.app`: after the two-container split, the drop box (`Drop your work here` / `or choose files` / `DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES` + `Upload your files. SHERLOCK reconstructs what happened.`) was still the standalone `<section class="drop-section">` sitting **centered below the board + terminal log** (00:01 ARTIFACT FOUND … 00:13 RECOVERY READY). The left hero column held only the eyebrow / `Find Your Work.` / lede / `START RECOVERY` + `SEE HOW IT WORKS` buttons — the area directly under those CTAs was an empty grid (`image_1f1f4c.png` left column), and the drop box dangled below the animation+terminal stack instead of living under the CTA.

**Root cause:** the drop box (`#dropZone` / `.drop-card` + `.hint` + the `data-timeline` `#timeline` element) was never inside `.hero__left` — it was a sibling `<section class="drop-section">` placed after `</section>` (hero close), so it floated below the entire 100vh board instead of under the start-CTA in the left column.

## After (OCME-061 — Drop Box Under CTA, Same Styling)
**No color / font / border / shadow / token changed.** Only parent/position. Same `#0a0a0d` / `#0e0e12` / `#131318` / `#ece6dc` / `#a9a49b` / `#74706a` / `#d9a441` / `rgba(217,164,65,0.38)` / `rgba(233,226,214,0.09)` / Newsreader / Inter / JetBrains Mono / grid grain / dashed drop border / footer.

### A. `src/assets/app.js` — relocate the drop box DOM (keep wire/logic)
- Wrapped the left hero content in `<div class="hero__left">…</div>` (was `.hero__copy`, renamed to match the implementation brief) and moved the **entire** drop block — `#dropZone` (`.drop-card` with the pills `DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES` + hidden `fileInput`) + `.hint` + `<div id="timeline" data-timeline class="timeline">` — **into `.hero__left`, directly after `.hero__cta`** (`START RECOVERY` / `SEE HOW IT WORKS`). Removed the old trailing `<section class="drop-section">…</section>` (which had duplicated the drop box and held `#timeline`).
- Card positions untouched (OCME-060: 5%/5%, 65%/8%, 5%/40%, 60%/45%, 5%/75%, 60%/80%, 32px+ gutter).
- `wire()` drag/drop on `#dropZone` + `#fileInput`, `POST /api/cases` + evidence upload, `stageTimeline()` (still appends `.timeline-row`s to `#timeline` and toggles `.show`), `drawLinks` (animation container frame), scrubber, `fadeIn`, hardening (28/42/56 / cooldown 30000 / deadlineMs 10000) — all unchanged. `ensureCase()` still runs before evidence upload so the case_id used by `stageTimeline`/`access-request` is consistent.

### B. `src/assets/style.css` — drop box under CTA (keep colors/fonts)
- New `.hero__left{display:flex;flex-direction:column;gap:8px;max-width:520px}` (replaces the old `.hero__copy` rule — the markup no longer uses that class).
- `.hero__cta{margin:0 0 24px 0}` (was `0 0 12px`) so the drop box sits 24px under the buttons.
- New `.drop-section{width:100%;max-width:480px;margin:0 auto}` (the drop box is now constrained inside `.hero__left`, no longer a centered full-width section below the board).
- No color/border/radius change to `.drop-card` (`.drop-card{…border:2px dashed var(--line);border-radius:16px;background:var(--surface);padding:24px 20px}` untouched).
- Mobile `@media (max-width:880px)`: `.hero__copy` rule renamed to `.hero__left{max-width:100%}`; added `.drop-section{max-width:100%}`; `.brand__sub{display:none}` retained; `.hero{min-height:auto}`/`.board{height:auto;min-height:100vh}` retained from OCME-057/058/060.
- `.hero` stays `height:auto; min-height:100vh` (container taller, retained).

### Sync + deploy
`src/assets/{app.js,style.css}` → `src/{app.js,styles.css}` + `public/assets/*` + `public-light/assets/*` (both `app.js` and `style.css`); `index.html` flat unchanged. **`firebase deploy --only hosting` both sites.** Cloud Run left at rev `00005-47b` (CSS+markup-only; `/api/access-request` still live, no backend edit).

## Validation
- `ruff` All checks passed; `mypy --strict src/sherlock` Success 29 files; `node --check src/assets/app.js` OK; **`pytest -q` 636 passed, 1 warning**; `git -C D:\ERIE status --porcelain` → `0`.
- `diff src/assets/app.js` vs `public/assets/app.js` / `public-light/assets/app.js` → identical; `diff src/assets/style.css` vs `public/assets/style.css` / `public-light/assets/style.css` → identical; `public/` vs `public-light/` identical; `cat firebase.json` multi-site both `/api/**` → `newsherlock-api-v1-0-0`.
- No `hero__copy` left in served `app.js`/`style.css` (renamed to `hero__left`); only one `board__animation-container` + `board__terminal-container` (no duplicate drop section).
- `curl -s …/ | grep` → `Find Your Work`×1, `Drop your work here`×1 (single, under the CTA not below the board), `ARCHEPERSONA`×2 in JS, no stray `/>` text node.
- `/api/health` → `200 {"ok":true,"service":"sherlock","erie_bound":true}` both; `POST /api/access-request` → `200 SHK-…`.

## Manual (expected after)
The drop box (`Drop your work here / or choose files / DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES` + `Upload your files. SHERLOCK reconstructs what happened.`) is now the last element of the **left** hero column, directly beneath the `START RECOVERY` + `SEE HOW IT WORKS` buttons (24px gap), `max-width:480px`, no longer a centered section below the board. The right column keeps the OCME-060 two-container stack (animation 70vh/600px with six non-overlapping cards + contained yellow curves, then terminal-container with `00:01 … 00:13` fully visible) — no empty grid under the CTA, drop box no longer below the board like `image_487663.png`/`image_1f1f4c.png`, same near-black `#0a0a0d` / amber `#d9a441` / Newsreader look.

## Deviation
Cloud Run was **not** redeployed (frontend+markup-only change). No see.io paywall involved.
