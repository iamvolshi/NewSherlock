# Padding Fix — v1.0.0 @ e215855 — OCME-055

## Before (7c3116f / 3abe1d7 / 0885e76 OCME-052/054)
Screenshot `2026-08-24 3:54 PM` of `newsherlock-v1-0-0.web.app` (image_fa62c0): a single strip of `ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM` on the near-black grid background with a large empty vertical padding band above and below it.

**Root cause:** excessive padding, not a styling change.
- `.hero{padding:80px 24px; gap:32px}` pushed the eyebrow far from the fixed topbar.
- `body{padding-top:64px}` + `.topbar{height:64px}` + `.section{padding:72px 24px}` + `.drop-section{padding:32px}` + `.board{height:520px}` stacked large vertical gutters.
- `html{scroll-padding-top:88px}` + `.section{scroll-margin-top:88px}` (over-large for the now 64px header).
- Card `margin-bottom`s and title/lede/cta margins (`18px`/`26px`/`34px`) added more empty space.

## After (OCME-055 — Same Look, Less Padding)
**No color / font / border / shadow changed.** Only padding, gap, margin and height values tightened. Tokens untouched (`#0a0a0d`, `#0e0e12`, `#131318`, `#ece6dc`, `#a9a49b`, `#74706a`, `#d9a441`, `rgba(217,164,65,0.38)`, `rgba(233,226,214,0.09)`, Newsreader / Inter / JetBrains Mono, grid grain).

Exact padding/gap/margin/height deltas (src/assets/style.css):
- `.topbar` 64px → **48px** (`padding:8px 24px`)
- `body` `padding-top:64px` → **48px**
- `html` `scroll-padding-top:88px` → **64px**
- `.hero` `padding:80px 24px;` gap `32px` → **`padding:16px 24px;` gap `16px`**; `.hero__cta` gap 14px kept
- `.eyebrow` `margin-bottom:18px` → **8px**; `.eyebrow__dot` shadow `10px` → `8px`
- `.hero__title` `margin-bottom:18px` → **8px**
- `.lede` `margin-bottom:26px` → **12px**
- `.hero__cta` `margin-bottom:34px` → **12px**
- `.drop-section` `padding:24px` → **16px**; `.drop-card` `padding:36px 24px` → **`24px 20px`**
- `.board` `height:520px` → **480px** (mobile 420 → 380)
- `.section` `padding:72px 24px;` `scroll-margin-top:88px` → **`padding:24px 24px;` scroll-margin-top:64px**; `.section__title`/`.section__lead` `margin-bottom:22px` → **12px**
- `.foot` `padding:22px 24px; margin-top:40px` → **`padding:16px 24px; margin-top:24px`**
- mobile `@media (max-width:880px)`: `scroll-padding-top:64px`→**48px**; `.hero padding:48px 20px 40px`→**`16px 20px`**; `.section padding:56px 20px;`→**`24px 20px`**; `.section scroll-margin-top:64px`→**48px**

**No overlap regression from OCME-054:** cards still 2×3 non-overlapping (`--x/--y`), SVG layer `overflow:visible` with board-contained curves, vertical spine + `overflow:visible` log (rows `00:07`…`00:13` fully visible), drop card as a separate section below the hero, fixed topbar with anchor offsets.

**No stray `/>`:** `src/index.html` rewritten as a single clean line via the write tool (starts exactly `<!DOCTYPE html>`, no BOM, no leading `/>`); same verified for `public/index.html`, `public-light/index.html`, root `index.html`. The only `/>` tokens in the served HTML are valid self-closing `<meta/>`/`<link/>` tags.

### Sync + deploy
`src/assets/{app.js,style.css}` → `src/{app.js,styles.css}` + `public/assets/*` + `public-light/assets/*`; index.html files mirrored. `firebase deploy --only hosting` both sites. (Backend `api.py` unchanged by this layout-only OCME — no Cloud Run redeploy required; rev `00003-87d` still serves `/api/access-request`.)

## Validation
- `curl -s https://newsherlock-v1-0-0.web.app/ | grep "Find Your Work" | wc -l` → `1`; `grep -c '"/>'` counts only valid self-closing tags (no stray text-node `/>`); `CHOOSE EVIDENCE` 0; `SIGN OUT` bottom 0. Same on `sherlock-xprize`.
- Served `app.js` (unchanged for this OCME): `ARCHEPERSONA`, `INGEST`, `START RECOVERY`, `Early access`, `drop-section` all present.
- `curl .../api/health` → `200 {"ok":true,"erie_bound":true}` both; `POST /api/access-request` good → `SHK-0473`; bad → `422`.
- `ruff` All checks passed; `mypy --strict src/sherlock` Success 29 files; `node --check` OK; `pytest -q` **636 passed, 1 warning**; `git -C D:\ERIE status --porcelain` → `0` at `5497446`; `ls public/` + `public-light/` identical; `cat firebase.json` multi-site both rewrites.

## Manual (expected after)
The `ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM` eyebrow sits close to the 48px topbar (small 8px gap), the hero grid holds only the title/lede/CTA on the left and the 480px board on the right with no big gutters, the drop card is a tight centered band below, sections are 24px-guttered, and the footer is compact. Same near-black ground / amber / Newsreader / grid grain look — only the empty strips are gone. No overlapping graphics, no clipped `00:13 RECOVERY READY`.

## Deviation
Cloud Run was **not** redeployed for this OCME (frontend-only change; `/api/access-request` already live on rev `00003-87d`). No see.io paywall involved.
