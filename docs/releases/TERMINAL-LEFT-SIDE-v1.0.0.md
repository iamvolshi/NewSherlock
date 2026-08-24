# Terminal Left Side — v1.0.0 @ c7a9f3e — OCME-062

## Before (after OCME-061, 7d7dac0)
`image_38db1d.png` + `image_7cc2cd.png` (2026-08-24 4:47 PM) of `newsherlock-v1-0-0.web.app`: OCME-061 put the terminal log inside the right `.board` (in `.board__terminal-container` under the animation), so the right side still mixed the animation layer (cards Spec v3 / Thread summary / Half-remembered / Export.zip + yellow curves) with the terminal layer (00:01 ARTIFACT FOUND · 6 sources ingested / 00:03 SOURCE VERIFIED · origin traced / 00:07 CHRONOLOGY RECONSTRUCTED · 11 days · 3 sessions / 00:09 CONTEXT RECOVERED · decision thread / 00:11 RELATED EVIDENCE · 6 links across 4 sources / 00:13 RECOVERY READY · case file assembled). The two layers vied for the same column — z-fighting, `00:01-00:03` behind cards, bottom clipped at the Windows taskbar — and the left `.hero__left` column showed an empty grid below the CTA/drop box (`image_7cc2cd`).

**Root cause:** the terminal (`#log` / `.board__timeline` spine) was a child of `.board` (right column) instead of `.hero__left`, so it competed with the animation for the board's height instead of filling the otherwise-empty left column.

## After (OCME-062 — Terminal to Left Side, Two Columns, Same Styling)
**No color / font / border / shadow / token changed.** Only parent/position/margin. Same `#0a0a0d` / `#0e0e12` / `#131318` / `#ece6dc` / `#a9a49b` / `#74706a` / `#d9a441` / `rgba(217,164,65,0.38)` / `rgba(233,226,214,0.09)` / `--surface` / `--surface-2` / `--line` / `--amber` / `--amber-line` / Newsreader / Inter / JetBrains Mono / grid grain / dashed drop border / footer.

### A. `src/assets/app.js` — relocate the terminal to `.hero__left`
- Moved `<div class="board__terminal-container" id="terminal">…</div>` (= `.board__timeline` spine + `#log`) **out of `.board`** and into `.hero__left`, directly after the `drop-section` (so left column reads: eyebrow → `Find Your Work.` → lede → `START RECOVERY` + `SEE HOW IT WORKS` → drop box → terminal log).
- `.board` now contains **only** `.board__animation-container` (pure animation: SVG yellow curves + six cards).
- `id="terminal"`, `id="animation"`, `id="drop-zone"`, `id="log"`, `id="timeline-spine"` all retained; card `--x/--y` positions unchanged (5%/5%, 65%/8%, 5%/40%, 60%/45%, 5%/75%, 60%/80%); `wire()` drag/drop + `POST /api/cases` + `POST /api/access-request`, `drawLinks` (now frame-locked to the animation container), scrubber, `fadeIn`, hardening (28/42/56 / cooldown 30000 / deadlineMs 10000) untouched. The `#timeline` (data-timeline) summary in the drop-section is unaffected.

### B. `src/assets/style.css` — two columns (keep colors/fonts)
- `.board{height:auto;min-height:70vh;...}` (animation-only now; was 100vh/full-height since the terminal left). Removed `padding-bottom:32px`; `overflow:visible` (curves stay in bounds).
- `.board__animation-container{height:70vh;min-height:600px;}` (pure animation canvas). `.board__links-wrap`/`.board__links` pinned `z-index:9`; `.board__cards` `z-index:10`; `.card` `z-index:11; pointer-events:auto`.
- `.board__terminal-container{margin-top:32px;position:relative;z-index:1;clear:both;height:auto}` (lives in `.hero__left`, under the drop box).
- `.board__timeline{position:absolute;left:16px;top:0;bottom:0;width:2px;background:var(--line)}` — spine spans the terminal container's full height.
- `.board__log{position:relative;left:0;right:0;...padding:12px 16px 16px 32px;...}` — flows in normal flow (no longer `absolute bottom:16px`), so all six rows render stacked and the bottom row `00:13 RECOVERY READY` is never clipped; spine at 16px, log content offset 32px (no overlap). `background:linear-gradient(to top,var(--surface) 82%,transparent)` retained for readability over grid grain.
- `.log__row{min-height:28px;padding:4px 0}`; log text stays mono/12px (amber stamps `#d9a441`, white labels `#ece6dc`, gray details `#a9a49b`, spine `#line`).

### Sync + deploy
`src/assets/{app.js,style.css}` → `src/{app.js,styles.css}` + `public/assets/*` + `public-light/assets/*` (both); `index.html` flat unchanged. **`firebase deploy --only hosting` both sites.** Cloud Run left at rev `00005-47b` (CSS+markup-only; `/api/access-request` still live, no backend edit).

## Validation
- `ruff` All checks passed; `mypy --strict src/sherlock` Success 29 files; `node --check src/assets/app.js` OK; **`pytest -q` 636 passed, 1 warning**; `git -C D:\ERIE status --porcelain` → `0` at `5497446`.
- `diff src/assets/app.js` vs `public/assets/app.js` / `public-light/assets/app.js` → identical; `diff src/assets/style.css` vs `public/assets/style.css` / `public-light/assets/style.css` → identical; `public/` vs `public-light/` identical; `cat firebase.json` multi-site both `/api/**` → `newsherlock-api-v1-0-0`.
- Served `app.js`: exactly **one** `board__terminal-container`, now inside `.hero__left` (before `.board`), **zero** terminal containers inside `.board`; `board__animation-container` retained; card `--x/--y` unchanged; `id="terminal"` present.
- Served `style.css`: `#0a0a0d`/`#d9a441`/`#ece6dc` present; `min-height:70vh` board present; no `padding-bottom:32px` board; `.board__terminal-container{margin-top:32px}` present; `.board__log{position:relative...padding:12px 16px 16px 32px}` present.
- SPA shell (`index.html` = `#root` + `app.js` module), so `ARTIFACT FOUND`/`board__terminal` are client-rendered — verified present in served `app.js`. No stray `/>` text node in static HTML.
- `/api/health` → `200 {"ok":true,"service":"sherlock","erie_bound":true}` both; `POST /api/access-request` → `200 SHK-…`.

## Manual (expected after)
Two-column layout: **left** column (`.hero__left`) reads eyebrow `ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM` (8px below topbar) → `Find Your Work.` → lede → `START RECOVERY` + `SEE HOW IT WORKS` → drop box (`Drop your work here / or choose files / DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES`, `max-width:480px`, 24px gap) → terminal log (`00:01 ARTIFACT FOUND … 00:13 RECOVERY READY recovery ready · assembled`, `max-width:520px`, 32px above) with the amber spine at left:16px — **the previously-empty left grid (`image_7cc2cd`) is now filled with the terminal**. **Right** column (`.board`) is pure animation: seven... six cards (Spec v3 / Thread summary / Half-remembered / Export.zip + CONVERSATION / IMAGE) at the spaced positions, yellow SVG curves drawn within the 70vh canvas only, spine-free — no terminal, no z-fighting, no clipping at the taskbar. Same near-black `#0a0a0d` / amber `#d9a441` look.

## Deviation
Cloud Run was **not** redeployed (CSS+markup-only change). No see.io paywall involved. The terminal's `#timeline` data-timeline summary element (in the drop-section) is unchanged and still toggles `.show` after upload.
