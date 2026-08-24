# Two Containers Split — v1.0.0 @ 9d31722 — OCME-060

## Before (after OCME-058, 1189861)
`image_6d0d47.png` (2026-08-24 4:47 PM) of `newsherlock-v1-0-0.web.app`: a single 100vh `.board` mixed the animation layer (gold cards CONVERSATION The licensing call / IMAGE Whiteboard photo / DOCUMENT Spec v3 / RESEARCH Thread summary / Half-remembered "That thing from March." / Export.zip Everything, dumped + yellow SVG curves) and the terminal-log layer (00:01 ARTIFACT FOUND · 6 sources ingested / 00:03 SOURCE VERIFIED · origin traced / 00:07 CHRONOLOGY RECONSTRUCTED · 11 days · 3 sessions / 00:09 CONTEXT RECOVERED · decision thread / 00:11 RELATED EVIDENCE · 6 links across 4 sources) into the same 100vh box. Result — z-fighting and clipping: `00:01-00:03` behind the cards, `00:07 CHRONOLOGY RECONSTRUCTED` behind `Thread summary`, curves crossing over log text, bottom rows clipped at the Windows 11 taskbar, and an empty grid below (`.board` was `height:100vh` — it could not grow past the viewport, so content piled up).

**Root cause:** `.board` was a single container (`height:100vh; min-height:100vh`) holding `.board__links-wrap` (SVG) + `.board__cards` + `.board__log` (absolute `bottom:16px`). Forcing everything into 100vh meant the log overlapped the cards, the SVG viewBox was the full 100vh board while curves were meant for the card area, and the terminal rows had no room to stack — they were pinned to the bottom inside the same layer.

## After (OCME-060 — Two Containers, Same Styling)
**No color / font / border / shadow / token changed.** Only container split + height/padding/margin/z-index. Same `#0a0a0d` / `#0e0e12` / `#131318` / `#ece6dc` / `#a9a49b` / `#74706a` / `#d9a441` / `rgba(217,164,65,0.38)` / `rgba(233,226,214,0.09)` / `--surface` / `--surface-2` / `--line` / `--amber` / `--amber-line` / Newsreader / Inter / JetBrains Mono / grid grain / dashed drop border / footer.

### A. `src/assets/style.css` — two-container stack (keep colors/fonts)
- `.hero` `height:100vh` → **`height:auto`** (`min-height:100vh` kept) so it never clips; the board now controls height.
- `.board` `height:100vh` → **`height:auto; min-height:100vh; padding-bottom:32px`** (container grows past the viewport — no empty grid below, no clip at the taskbar).
- **New** `.board__animation-container{position:relative;height:70vh;min-height:600px;width:100%;z-index:10;margin-bottom:48px;pointer-events:none}` — holds the yellow curves + cards. `.board__links-wrap` / `.board__links` now `z-index:9; pointer-events:none; inset:0`. `.board__cards` `z-index:10`; **`.card` `z-index:11; pointer-events:auto`** so cards float above the curves but the SVG stays non-interactive.
- **New** `.board__terminal-container{position:relative;z-index:1;margin-top:24px;padding-top:24px;clear:both;height:auto}` — holds the spine + terminal log, pushed cleanly below the animation.
- `.board__timeline{position:absolute;left:16px;top:0;bottom:0;width:2px;background:var(--line)}` — amber/spine line, full height of the terminal container.
- `.board__log` `position:absolute; bottom:16px` → **`position:relative; padding:12px 16px 16px 32px; left:48px`** (flows in normal flow, fully visible, never pinned to the board bottom / never behind cards).
- `.log__row{min-height:28px; padding:4px 0}` so every phase (`00:01…00:11`) has its own line.

### B. `src/assets/app.js` — split the markup (keep wire/animation logic)
- Moved `.board__links-wrap` (SVG + axis/scrubber) + `.board__cards` (6 cards) into `<div class="board__animation-container" id="animation">…</div>`.
- Added `<div class="board__terminal-container"><div class="board__timeline" id="timeline-spine"></div><div class="board__log" id="log"></div></div>` below it. Card `--x/--y` positions kept exactly (5%/5%, 65%/8%, 5%/40%, 60%/45%, 5%/75%, 60%/80%) — 32px+ column gutter, non-overlapping.
- `drawLinks`: coordinate frame changed from the whole `.board` rect to the **animation container** rect (`svg.parentNode.getBoundingClientRect()`, id `animation`) and viewBox set to the animation container's w×h. This is the key correctness fix — the SVG fills its 70vh container, curves map 1:1 to that canvas, and stay within the card layer (no viewBox/board-height mismatch that would squish curves). Curve `stroke #d9a441` / `opacity 0.6` / `stroke-width 1.4` / `pointer-events:none` / `stroke-dashoffset` draw animation all unchanged.
- `wire()`, `POST /api/cases`, evidence load, `POST /api/access-request`, scrubber, `fadeIn`, and hardening (28/42/56 threshold/cooldown/deadlineMs) untouched; `logLine()` still appends rows to `#log`.

### Sync + deploy
`src/assets/{app.js,style.css}` → `src/{app.js,styles.css}` + `public/assets/*` + `public-light/assets/*`; index.html flat unchanged. **`firebase deploy --only hosting` both sites.** Cloud Run left at rev `00005-47b` (CSS+markup-only; `/api/access-request` still live, no backend edit).

## Validation
- `ruff` All checks passed; `mypy --strict src/sherlock` Success 29 files; **`node --check src/assets/app.js`** OK; **`pytest -q` 636 passed, 1 warning**; `git -C D:\ERIE status --porcelain` → `0` at `5497446`.
- `diff src/assets/style.css` vs `public/assets/style.css` / `public-light/assets/style.css` → identical; `diff src/assets/app.js` vs `public/assets/app.js` / `public-light/assets/app.js` → identical; `public/` vs `public-light/` identical; `cat firebase.json` multi-site both `/api/**` → `newsherlock-api-v1-0-0`.
- Served `style.css`: `#0a0a0d`/`#d9a441`/`#ece6dc`/`Newsreader`/`JetBrains` present; `.board__animation-container` + `.board__terminal-container` present; no `height:100vh` board, no `calc(100vh - *)` board.
- `curl -s …/ | grep` → `ARTIFACT FOUND`/0; no stray `/>`; `ARCHEPERSONA`+`Find Your Work` present.
- `/api/health` → `200 {"ok":true,"service":"sherlock","erie_bound":true}` both; `POST /api/access-request` → `200 SHK-…`.

## Manual (expected after)
`.board` is now **taller than the screen** (`height:auto; min-height:100vh`) containing two stacked, non-overlapping containers: the `.board__animation-container` (70vh, 600px min) with the six gold cards spaced on three rows (32px+ column gap), the yellow SVG curves **within that card canvas only** (viewBox = animation container, so no vertical squish, no crossing log text), then `.board__terminal-container` (`margin-top:24px`) with the amber spine and the terminal rows `00:01 … 00:11` **fully visible below Half-remembered / Export.zip / Thread summary / Spec v3 / Whiteboard photo** — bottom row `00:11 RELATED EVIDENCE` no longer clipped at the taskbar, no empty grid below. Near-black ground / amber / Newsreader look unchanged.

## Deviation
Cloud Run was **not** redeployed (frontend+markup-only change). No see.io paywall involved.
