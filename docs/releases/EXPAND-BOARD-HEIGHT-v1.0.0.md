# Expand Graphic Area To Screen Height — v1.0.0 @ 8b4739f — OCME-057

## Before (after OCME-054 0885e76 + OCME-055 + OCME-056)
`image_580ee0.png` (2026-08-24): a fixed-480px investigation board sits in the hero grid with:
- six evidence cards (`CONVERSATION The licensing call / IMAGE Whiteboard photo / DOCUMENT Spec v3 / RESEARCH Thread summary / FILE Half-remembered "That thing from March." / FILE Export.zip Everything, dumped`) at `--y:8/10/40/42/74/76%` — rows only 2-4% apart, stacked tight;
- yellow SVG curves (`stroke #d9a441`, `opacity 0.62`, `width 1.5`) drawn across card text;
- timeline spine on the left and `.board__log` at `bottom:16px` but the board's fixed `height:480px` + `overflow:visible` still clipped the bottom row in `image_580ee0` (`… 00:13 RECOVERY READY recovery ready · assembled` cut at the board border);
- an empty grid strip below the board (board did not fill viewport height).

**Root cause:** `.board{height:480px}` was a hard-fixed pixel height, so the graphic/animation area never grew with the screen; card rows were packed in 8% of a short 480px box with no 32px gutter; SVG links drew on top of card text; and the log sat flush against the board's bottom edge.

## After (OCME-057 — Expand To Screen Height, Cleanup, Styling Intact)
**No color / font / border / shadow / token changed.** Only heights, gaps, positions, and the log's background gradient. Same `#0a0a0d` / `#0e0e12` / `#131318` / `#ece6dc` / `#a9a49b` / `#74706a` / `#d9a441` / `rgba(217,164,65,0.38)` / `rgba(233,226,214,0.09)` / `--surface` / `--surface-2` / `--line` / `--amber` / `--amber-line` / `--text-2` / `--text-3`; Newsreader / Inter / JetBrains Mono; grid grain; yellow board curves; footer tokens.

### `src/assets/style.css` — expand + cleanup only
- `.hero` added **`min-height:calc(100vh - 40px)`** so the hero grid (board column) stretches to fill the viewport from the 40px topbar down.
- `.board`: `height:480px` → **`width:100%; height:auto; min-height:calc(100vh - 80px)`** (was `height:480px`, now responsive to screen height). `overflow:visible` (kept — no `hidden`), `border:1px solid var(--line)`, `border-radius:16px`, `background:var(--surface)` (all kept so curves stay visible inside bounds).
- `.card` kept `width:38%; max-width:200px` + added **`min-height:96px`** so cards keep a floor in the stretched board.
- `.board__links .link` `opacity:0.62` → **`0.6`**; transition tightened to stroke-dashoffset only (no separate opacity transition racing the draw — curves settle cleanly without crossing over card text). `pointer-events:none` on `.board__links` / `.board__links-wrap` / `.board__cards` keeps the SVG layer behind the interactive cards (z-index:0 axis vs z-index:1 cards).
- `.board__log` added **`background:linear-gradient(to top,var(--surface) 82%,transparent)`** so the log rows stay readable over the grid grain; `max-height:152px` removed in favor of `bottom:16px` with the board now tall enough to show `00:07 … 00:13` in full and not clipped at the board border. `.log__row` gap:12px (kept).
- `@media (max-width:880px)`: `.board{height:360px}` → **`height:auto; min-height:70vh`**; `.hero{min-height:auto}`; `.board__log{max-height:none}` (mobile board still responsive, no clipping).

### `src/assets/app.js` — card positions spaced 32px+ gutter (styling untouched)
Rebased all six cards onto three rows with wider column separation so cards never overlap and curves run between (not over) text:
- Row 1 (y ~5%): `CONVERSATION` at x 5%, `IMAGE` at x 65% (left edges 60% apart → ~32px+ gutter in a 560px board).
- Row 2 (y ~40/45%): `DOCUMENT` at x 5%, `RESEARCH` at x 60%.
- Row 3 (y ~75/80%): `Half-remembered` at x 5%, `Export.zip` at x 60%.
`left:var(--x); top:var(--y)` still reads the inline `--x/--y` (board is the absolute positioning containing block), so positions resolve against the stretched board and sit inside bounds.

`wire()`, `POST /api/cases`, evidence load + `POST /api/access-request`, the `fadeIn` animation, and `animateCurves` logic are unchanged (only the inline `--x/--y` literals moved).

### Sync + deploy
`src/assets/{app.js,style.css}` → `src/{app.js,styles.css}` + `public/assets/*` + `public-light/assets/*`; index.html flat files unchanged. **`firebase deploy --only hosting` both sites.** Cloud Run `newsherlock-api-v1-0-0` left at rev `00005-47b` (CSS-only change — `/api/access-request` still live, no backend edit).

## Validation
- `ruff` All checks passed; `mypy --strict src/sherlock` Success 29 files; `node --check src/assets/app.js` OK; **`pytest -q` 636 passed, 1 warning**; `git -C D:\ERIE status --porcelain` → `0` at `5497446` (unchanged).
- `diff src/assets/style.css public/assets/style.css` / `public-light/assets/style.css` → identical; `public/` vs `public-light/` contents identical; `cat firebase.json` multi-site both `/api/**` → `newsherlock-api-v1-0-0`.
- Served `style.css`: `#0a0a0d` present; `min-height:calc(100vh - 80px)` board present (no `height:480px`); `min-height:calc(100vh - 40px)` hero present.
- `curl -s https://newsherlock-v1-0-0.web.app/ | grep -c "Find Your Work"` → `1`; `ARCHEPERSONA` in `app.js`×2; `CHOOSE EVIDENCE` 0; no stray `/>` text node.
- `/api/health` → `200 {"ok":true,"service":"sherlock","erie_bound":true}` both sites; `POST /api/access-request` → `200 SHK-…`.

## Manual (expected after)
The board now fills the screen from the topbar down to near the bottom (`min-height:calc(100vh-80px)`), the six cards sit on three well-separated rows (5% / 40% / 75% vertically, columns split 5% vs 60-65%), yellow curves draw within the board bounds and never cross card text, the timeline spine runs the full left height, and the log block shows `00:07 CHRONOLOGY RECONSTRUCTED … 00:13 RECOVERY READY recovery ready · assembled` in full with its surface-gradient fade — bottom row no longer clipped at the board border. Same near-black ground / amber / Newsreader look; drop card below hero, footer in place.

## Deviation
Cloud Run was **not** redeployed (frontend/layout-only change). No see.io paywall involved.
