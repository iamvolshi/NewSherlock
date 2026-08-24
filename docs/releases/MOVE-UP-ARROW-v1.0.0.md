# Move Up To Arrow — v1.0.0 @ e215855 — OCME-056

## Before (9a309bb / 0885e76 OCME-054 + OCME-055)
Screenshot `image_299937.png` (2026-08-24 4:18 PM) of `newsherlock-v1-0-0.web.app`: a red arrow drawn from the `ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM` eyebrow up into an empty grid strip just below the topbar — ~80–120px of unused space between the fixed topbar border and the eyebrow.

**Root cause:** vertical spacing math stacked too many gutters:
- `body{padding-top:48px}` + `.hero{padding:16px …}` + `.topbar{height:48px}` → the hero content started well below the topbar.
- `html{scroll-padding-top:64px}` and `.section{scroll-margin-top:88px}` were over-sized for the shorter header.
- `.hero__cta`/`.lede` margins and `gap:16px` added further breathing room.

## After (OCME-056 — Move Everything Up, Styling Intact)
**No color / font / border / shadow changed.** Only padding, gap, margin and height. Tokens untouched (`#0a0a0d`, `#0e0e12`, `#131318`, `#ece6dc`, `#a9a49b`, `#74706a`, `#d9a441`, `rgba(217,164,65,0.38)`, `rgba(233,226,214,0.09)`, Newsreader / Inter / JetBrains Mono, grid grain).

`src/assets/style.css` deltas (move-up only):
- `.topbar` `height:48px; padding:8px 24px` → **`height:40px; min-height:40px; padding:0 16px`** (tighter chrome; brand still fits).
- `body` `padding-top:48px` → **`40px`** (so page content clears the 40px topbar).
- `html` `scroll-padding-top:64px` → **`56px`**; `.section` `scroll-margin-top:64px`/`88px` → **`56px`** (anchors clear the shorter header).
- `.hero` `padding:16px 24px; gap:16px` → **`padding:8px 24px 16px; gap:12px`**; `.hero__copy` has no top margin.
- `.eyebrow` `margin:0 0 8px; padding:0; line-height:1` (was `margin-bottom:18px`) → eyebrow sits **~8px below the topbar border** where the red arrow points.
- `.hero__title` `margin:0 0 8px`; `.lede` `margin:0 0 12px`; `.hero__cta` `gap:10px; margin:0 0 12px`.
- `.eyebrow__dot` shadow kept (styling rule restored).
- Mobile `@media (max-width:880px)`: `scroll-padding-top:44px`, `.hero padding:8px 20px 12px`, `.section padding:22px 20px; scroll-margin-top:44px`.

`src/assets/app.js`: no spacer div before the eyebrow — `render()` still returns `header.topbar → section.hero > hero__copy > p.eyebrow` first. Board (right grid) `align-items:start` keeps its top flush with the eyebrow row. **Six cards keep OCME-054 non-overlapping positions**, SVG layer stays board-contained, log rows `00:07`…`00:13` fully visible, drop card stays in its own `.drop-section` below the hero.

Net: `body pad 40 + hero pad 8 − topbar 40 = 8px` gap between topbar bottom and eyebrow — exactly where the arrow points.

### Sync + deploy
`src/assets/{app.js,style.css}` → `src/{app.js,styles.css}` + `public/assets/*` + `public-light/assets/*`; index.html files unchanged. `firebase deploy --only hosting` both sites. (Backend `api.py`/Cloud Run unchanged — `/api/access-request` still live on rev `00003-87d`; this is a CSS-only change.)

## Validation
- `curl -s https://newsherlock-v1-0-0.web.app/ | grep "Find Your Work" | wc -l` → `1`; no stray text-node `/>` (only valid self-closing `meta`/`link` tags); `CHOOSE EVIDENCE` 0; `SIGN OUT` bottom 0. Same on `sherlock-xprize`.
- Served `assets/style.css`: `#0a0a0d` / `#d9a441` / `#ece6dc` / `#0e0e12` / Newsreader / JetBrains present (tokens intact); `height:480px` board; `padding:8px 24px` hero; `.topbar` `height:40px`.
- `curl .../api/health` → `200 {"ok":true,"erie_bound":true}` both; `POST /api/access-request` → `SHK-0473`; bad → `422`.
- `ruff` All checks passed; `mypy --strict src/sherlock` Success 29 files; `node --check` OK; `pytest -q` **636 passed, 1 warning**; `git -C D:\ERIE status --porcelain` → `0` at `5497446`; `ls public/` + `public-light/` identical; `cat firebase.json` multi-site both rewrites.

## Manual (expected after)
The eyebrow `ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM` sits ~8px below the topbar border (the red arrow's target), `Find Your Work.` immediately beneath it, CTA row just below the lede, drop card centered in its own band, and the board top-aligned with the eyebrow row — no empty grid strip. Same near-black ground / amber / Newsreader look; yellow board curves, 2×3 cards, log `00:07`…`00:13`, and footer all in place, no overlap/clipping.

## Deviation
Cloud Run was **not** redeployed (frontend/layout-only change; `/api/access-request` already live). No see.io paywall involved.
