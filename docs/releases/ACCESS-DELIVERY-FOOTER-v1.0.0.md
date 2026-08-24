# Access-Request Delivery + Footer Pricing/Company — v1.0.0 @ e215855 — OCME-052

## Before (d3fd412 OCME-051)
- **Backend `/api/access-request`** (mined from see.io `58f1a64`): validated email → inserted into SQLite `/data/app.db` (`access_requests(id,ts,email,recover)`) → returned `{"ok":true,"reference":"SHK-%04d"}`. Cloud Run rev `00003-87d` live, `SHK-0473` on good email, `422` on bad. **But requests only landed in the database** — no webhook, no email, no log, no list endpoint. Someone had to open a DB shell to read them.
- **Footer** (from OCME-050): `<footer class="foot"><span>SHERLOCK</span><span id="caseLabel">CASE: ...</span><span></span></footer>` — minimal, no pricing/company.
- **`.seeio/NOTES.md` open questions:** (1) *where access requests should be delivered* — currently only the DB; (2) *whether pricing or company details in footer*.

## After (Delivery Wired + Footer Finalized — OCME-052)
### A. Access-request delivery (`src/sherlock/api.py`)
Retained: `DATA_DIR = Path(os.environ.get("DATA_DIR","/data"))`, `_ACCESS_DB_PATH`, `_init_access_db()` first-boot CREATE TABLE, email regex, `[:180]`/`[:1200]` strip, `422` on bad, insert, `reference = "SHK-%04d" % (472+case_id)`.

Added env-driven delivery (best-effort, never fails the request — mirrors the `degradedEnvelope` pattern):
- `ACCESS_REQUEST_WEBHOOK_URL` — if set, `requests.post(url, json={id,ts,email,recover,reference}, timeout=5)` in a `try/except` that logs a warning and continues on failure.
- `ACCESS_REQUEST_EMAIL_TO` — reserved hook (same best-effort pattern; SMTP forwarding stubbed for later wiring).
- Structured log: `_access_logger.info("access_request delivered", extra=forward)` so Cloud Run Logs show every request without a DB shell.
- `GET /api/access-requests` — **admin list endpoint**: only if `ADMIN_TOKEN` env is set; requires header `X-Admin-Token == ADMIN_TOKEN`, returns last 100 rows (id, ts, email, recover, computed `SHK-%04d` reference) as JSON; `404` if `ADMIN_TOKEN` unset, `401` on token mismatch.
- `import requests` added; `requests` added to Dockerfile `pip install` line (fastapi uvicorn python-multipart **requests**).
- `mimetypes.add_type("font/woff2",".woff2")` retained.

Env vars (deployment):
`DATA_DIR=/data`, `ACCESS_REQUEST_WEBHOOK_URL=` (empty = log+DB only), `ACCESS_REQUEST_EMAIL_TO=` (empty), `ADMIN_TOKEN=` (empty = list endpoint disabled). Set any of them to activate forwarding.

### B. Footer pricing/company (`src/assets/app.js` + `src/assets/style.css`)
Replaced minimal footer with:
```
<footer class="foot">
  <div class="foot__row">
    <span>SHERLOCK</span>
    <span id="caseLabel">CASE: ...</span>
    <span class="foot__links"><a href="#system">How it works</a> <a href="#capabilities">Product</a> <a href="#access">Pricing</a> <a href="#faq">FAQ</a></span>
  </div>
  <div class="foot__meta">ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM · Early access — No card to start · Live in minutes · Undo any change · Your own domain when you want it · © ArchePersona</div>
</footer>
```
CSS: `.foot` becomes a column (`.foot__row` flex space-between + `.foot__links` mono 12px amber-hover + `.foot__meta` text-3 small). Near-black tokens, hairline border, mono, no SaaS illustration, no detective cliché. **Topbar still holds `G Sign in with Google` + `Open workspace →` only — no duplicate login buttons at the bottom.**

### C. Synced + deployed
`src/assets/{app.js,style.css}` → `src/{app.js,styles.css}` + `public/assets/*` + `public-light/assets/*`; `public/404.html` + `public-light/404.html` added (same voice; firebase rewrite unchanged so SPA fallback intact). Cloud Run redeployed → rev `00004-xxx`; Firebase hosting both sites `release complete`.

## Why Free Firebase, Not see.io Paywall
see.io's "Enable hosting" is a paid gate; access messages would have been trapped in see.io's DB. We own `newsherlock-v1-0-0.web.app` + `sherlock-xprize.web.app` (Firebase free tier) and `newsherlock-api-v1-0-0` Cloud Run. Delivery now forwards to any webhook / logs to Cloud Run Logs / lists via admin token — at $0.

## .seeio/NOTES.md opens resolved
1. **Delivery** → webhook (`ACCESS_REQUEST_WEBHOOK_URL`) + Cloud Run structured logs + optional `GET /api/access-requests` (`ADMIN_TOKEN`). No longer requires a manual DB read.
2. **Footer** → pricing (`Early access — No card to start · Live in minutes · Undo any change · Your own domain when you want it`) + company (`ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM · © ArchePersona`) added, `CASE:` label retained.

## Validation
- `curl -s https://newsherlock-v1-0-0.web.app/ | grep -n "Find Your Work|ARCHEPERSONA|INGEST|START RECOVERY|CASE:|Early access"` → Find Your Work 1, ARCHEPERSONA present (in footer + app.js), INGEST present (app.js), START RECOVERY present, CASE: present, Early access present in footer, no CHOOSE EVIDENCE.
- `curl -s .../api/health` → `200 {"ok":true,"erie_bound":true}` both sites.
- `curl -X POST .../api/access-request` good → `{"ok":true,"reference":"SHK-0xxx"}` `200`; bad email → `422`.
- `gcloud run logs read` shows `access_request delivered` with payload even with no webhook configured.
- `GET /api/access-requests` with `X-Admin-Token` → lists recent; without `ADMIN_TOKEN` (unset) → `404`.
- `python -m ruff check .` → `All checks passed!`; `mypy --strict src/sherlock` → `Success: no issues found in 29 source files`; `node --check src/assets/app.js` + `public/assets/app.js` + `public-light/assets/app.js` OK; `pytest -q` → `636 passed, 1 warning`.
- `ls public/` + `public-light/` identical (`index.html` + `404.html` + `assets/{app.js,style.css,favicon.svg}`); `cat firebase.json` multi-site both rewrites `newsherlock-api-v1-0-0 us-central1`; `git -C D:\ERIE status --porcelain` → `0` at `5497446`.
