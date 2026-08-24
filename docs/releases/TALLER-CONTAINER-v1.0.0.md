# Taller Container 100vh — v1.0.0 @ 6c8318b — OCME-058

## Before (after OCME-057, 8b4739f)
`image_580ee0.png` (2026-08-24): OCME-057 set `.board{height:480px→min-height:calc(100vh-80px); height:auto}` and `.hero{min-height:calc(100vh-40px)}`, but the user called it out — **still not tall enough**. `image_580ee0` shows the graphic/animation area (six cards CONVERSATION / IMAGE / DOCUMENT / RESEARCH / Half-remembered / Export.zip + yellow SVG curves + log 00:07 CHRONOLOGY RECONSTRUCTED / 00:09 CONTEXT RECOVERED / 00:11 RELATED EVIDENCE / 00:13 RECOVERY READY) clipped at the bottom (Windows 11 taskbar visible), with an empty grid strip below the board. Root cause: the container was sized `calc(100vh - 80px)` (effectively ~80vh) instead of truly `100vh`, and the log was capped at `max-height:152px`.

## After (OCME-058 — Make Container Taller, Keep Styling)
**No color / font / border / shadow / token changed.** Only heights/min-heights. Same `#0a0a0d` / `#0e0e12` / `#131318` / `#ece6dc` / `#a9a49b` / `#74706a` / `#d9a441` / `rgba(217,164,65,0.38)` / `rgba(233,226,214,0.09)` / `--surface` / `--surface-2` / `--line` / `--amber` / `--amber-line` / `--text-2` / Newsreader / Inter / JetBrains Mono / grid grain.

`src/assets/style.css` deltas (taller only):
- `body` added **`min-height:100vh`** (so the page can grow with the tall hero).
- `.hero` `min-height:calc(100vh-40px)` → **`min-height:100vh; height:100vh`** (the container all the graphic shit is in now fills the full viewport).
- `.board` `min-height:calc(100vh-80px); height:auto` → **`height:100vh; min-height:100vh`** (no longer 480px or "calc minus").
- `.board__log` `max-height:152px; padding:0 0 0 0` → **`max-height:none; padding:12px 0 16px 0`** so all four log rows (`00:07…00:13`) render at full height and the bottom row is never clipped at the board border.
- `@media (max-width:880px)` `.board{min-height:70vh}` → **`min-height:100vh`**; `.hero{min-height:auto` kept so mobile doesn't over-stretch.

`src/assets/app.js`: **unchanged** — card inline `--x/--y` positions from OCME-057 kept (`CONVERSATION 5% 5%`, `IMAGE 65% 8%`, `DOCUMENT 5% 40%`, `RESEARCH 60% 45%`, `Half-remembered 5% 75%`, `Export.zip 60% 80%`), 32px+ column gutter, yellow curves computed within the now-100vh board bounds, log rows fully visible. `wire()` + `POST /api/cases` + `POST /api/access-request` untouched.

### Sync + deploy
`src/assets/{app.js,style.css}` → `src/{app.js,styles.css}` + `public/assets/*` + `public-light/assets/*`; index.html flat unchanged. **`firebase deploy --only hosting` both sites.** Cloud Run `newsherlock-api-v1-0-0` left at rev `00005-47b` (CSS-only; `/api/access-request` still live, no backend edit).

## Validation
- `ruff` All checks passed; `mypy --strict src/sherlock` Success 29 files; `node --check src/assets/app.js` OK; **`pytest -q` 636 passed, 1 warning**; `git -C D:\ERIE status --porcelain` → `0` at `5497446`.
- `diff src/assets/style.css public/assets/style.css` / `public-light/assets/style.css` → identical; `public/` vs `public-light/` identical; `cat firebase.json` multi-site both `/api/**` → `newsherlock-api-v1-0-0`.
- Served `style.css`: `#0a0a0d`/`#d9a441`/`#ece6dc` present; `height:100vh` board present; `calc(100vh - 80px)` removed (0 occurrences).
- `curl -s …/ | grep -c "Find Your Work"` → `1` both sites; `CHOOSE EVIDENCE` 0; no stray `/>` text node; `ARCHEPERSONA` in `app.js`×2.
- `/api/health` → `200 {"ok":true,"service":"sherlock","erie_bound":true}` both; `POST /api/access-request` → `200 SHK-…`.

## Manual (expected after)
The container (`.hero` + `.board`) now stands at true `100vh` from the 40px topbar to the bottom of the viewport — filling the screen height — so the board graphic/animation area is no longer 480px or "calc-minus". The six cards sit on three rows with the 32px+ column gutter, yellow curves stay within the board bounds (never crossing card text), the timeline spine runs full height, and the log block renders all rows ending `00:13 RECOVERY READY recovery ready · assembled` with its bottom row no longer clipped at the board/taskbar edge. Same near-black ground / amber look.

## Deviation
Cloud Run was **not** redeployed (frontend/layout-only change). No see.io paywall involved.
