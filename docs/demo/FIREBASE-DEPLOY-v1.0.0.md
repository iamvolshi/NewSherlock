# Firebase Deploy — NewSherlock v1.0.0 @ e215855 (code base fd369c9, ERIE 5497446)

## Overview
New Firebase Hosting site `newsherlock-v1-0-0` for `v1.0.0` at `e215855bb4ec3a2e97b468626668f5ddcd0c8bf0` (code base `fd369c99ad9b7ae601c5ea5e2084aae6706a2be5` `fd369c9`, `v1.0.0-rc1` at `5ebfe3be5e8fbbe476b69527b452cb32b2efbe44` `2168ab05af73edcfd27e28897242be01a90fcc5b`), ERIE `54974468a4bad8f8d228222f3f36c3f279edc85a` (`5497446`) v1.0.2. New site does not overwrite existing live site `sherlock-xprize` (`https://sherlock-xprize.web.app` stays `200`). Frontend `src/app.js` + `src/styles.css` on Hosting, backend FastAPI `python -m sherlock serve` on Cloud Run, wired via Hosting rewrites. Same chain as local e2e proven against deployed URL: `seed/event-2026` → `ask` → `Docket custody` → `index 12 filters` → `provenance` → `report` → `degraded`.

## Prerequisites
- `firebase --version` → `15.26.0`, `gcloud --version` → `Google Cloud SDK 576.0.0` (core, beta, bq, etc.)
- Project: `sherlock-xprize` (`621733676533`, `sherlock-xprize.web.app` preserved, `archemada`, `archemada-8bfeb`, `archestrator` also exist, `ctrl-tower-501523`, `r-kiver`)
- Existing live site: `sherlock-xprize` `https://sherlock-xprize.web.app` (`firebase hosting:sites:list --project sherlock-xprize` shows `sherlock-xprize` + new `newsherlock-v1-0-0`)
- Python: `3.14.6` (pyproject `>=3.11`), deps `pyproject.toml:23` `sherlock.cli:main`, `fastapi`, `uvicorn`, `erie==0.1.0` (vendored at `vendor/erie` `1.0.2`), markers `e2e` at `pyproject.toml:55`
- Run: `python -m sherlock serve` via `src/sherlock/cli.py:449` defaults `127.0.0.1:8000` `_serve 852` `create_app(case_store, evidence_store_path) + uvicorn.run`, Cloud Run overrides to `0.0.0.0:8080` via `CMD`
- Seed: `seed/event-2026/` 5 files `manifest.json` `event-2026-rc1` `2026-08-23T00:00:00Z` `docket_count_min 3`
- Validation before deploy: `python -m pytest tests/ -q` → `636 passed, 1 warning` (Starlette only)

## Site Creation
```powershell
# Existing project, new site (distinct, not overwrite)
firebase hosting:sites:create newsherlock-v1-0-0 --project sherlock-xprize
# Output: Site newsherlock-v1-0-0 has been created in project sherlock-xprize. Site URL: https://newsherlock-v1-0-0.web.app

# Verify
firebase hosting:sites:list --project sherlock-xprize
# Shows:
# Site ID              Default URL
# newsherlock-v1-0-0   https://newsherlock-v1-0-0.web.app
# sherlock-xprize      https://sherlock-xprize.web.app
```

Actual site ID used: `newsherlock-v1-0-0` (suggested `newsherlock-v1-0-0`, not taken, used verbatim).

## Frontend
- Entry: `D:\NewSherlock\index.html` (`<!doctype html>` `src/styles.css` `./src/app.js` `#app`)
- Hosting public dir: `public/` (created for Hosting, not `dist/` or `static/`)
  ```
  public/index.html          # copy of root index.html
  public/src/app.js          # copy of src/app.js (vanilla, app.js:28/42/56 intact)
  public/src/styles.css      # copy of src/styles.css (terminal aesthetic)
  ```
- `firebase.json` at `D:\NewSherlock\firebase.json`:
  ```json
  {
    "hosting": {
      "site": "newsherlock-v1-0-0",
      "public": "public",
      "ignore": ["firebase.json", "**/.*", "**/node_modules/**"],
      "rewrites": [
        {"source": "/api/**", "run": {"serviceId": "newsherlock-api-v1-0-0", "region": "us-central1"}},
        {"source": "**", "destination": "/index.html"}
      ]
    }
  }
  ```
  Rewrites: `/api/**` → Cloud Run `newsherlock-api-v1-0-0` `us-central1`, SPA fallback `**` → `/index.html`. If using Functions, would be `{"source":"/api/**","function":"newsherlockApi"}` — actual is `run`.

## Backend
- `Dockerfile` at `D:\NewSherlock\Dockerfile`:
  ```dockerfile
  FROM python:3.11-slim
  WORKDIR /app
  COPY vendor/erie ./vendor/erie
  RUN pip install --no-cache-dir ./vendor/erie
  COPY pyproject.toml README.md ./
  COPY src/ ./src/
  RUN pip install --no-cache-dir --no-deps -e . && pip install --no-cache-dir fastapi uvicorn python-multipart
  COPY public/ ./public/
  COPY index.html ./index.html
  EXPOSE 8080
  ENV PORT=8080
  CMD ["python", "-m", "sherlock", "serve", "--host", "0.0.0.0", "--port", "8080"]
  ```
  Note: `vendor/erie` vendored from `D:\ERIE/src/erie` + `pyproject.toml`/`README`/`LICENSE` (frozen `5497446`, `1.0.2`), cleaned `__pycache__`. `python-multipart` added for `POST /evidence` multipart (`api.py:284` requires it; first deploy failed without it, fixed). `0.0.0.0` override for Cloud Run (cli.py defaults `127.0.0.1`).
- `.dockerignore`:
  ```
  .git
  .gitignore
  .mypy_cache
  .pytest_cache
  .ruff_cache
  __pycache__
  *.pyc
  .sherlock
  seed/
  tests/
  docs/
  vendor/erie/src/erie/__pycache__
  ```
  Seed kept out of image, uploaded via API after deploy.

## Deploy

### Backend to Cloud Run
```powershell
cd D:\NewSherlock
gcloud config set project sherlock-xprize
# Build & deploy from source (Dockerfile) — creates Artifact Registry repo cloud-run-source-deploy in us-central1
gcloud run deploy newsherlock-api-v1-0-0 --source . --project sherlock-xprize --region us-central1 --allow-unauthenticated --port 8080 --set-env-vars CASE_STORE=/tmp/cases,EVIDENCE_STORE=/tmp/evidence --quiet
# First build (4502c20e) failed push to gcr.io (no createOnPush permission); switched to --source deploy (Artifact Registry)
# Second deploy succeeded: revision newsherlock-api-v1-0-0-00002-kbm, Service URL: https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app
```

Actual Cloud Run URL: `https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app`, region `us-central1`, service `newsherlock-api-v1-0-0`, env `CASE_STORE=/tmp/cases`, `EVIDENCE_STORE=/tmp/evidence`, port `8080`.

### Frontend to Hosting (New Site)
```powershell
firebase deploy --only hosting:newsherlock-v1-0-0 --project sherlock-xprize
# Output: hosting[newsherlock-v1-0-0]: found 3 files in public, upload complete, version finalized, release complete
# Hosting URL: https://newsherlock-v1-0-0.web.app
```

Actual Hosting URLs: `https://newsherlock-v1-0-0.web.app` and `https://newsherlock-v1-0-0.firebaseapp.com`, project `sherlock-xprize`.

## URLs
- Hosting: `https://newsherlock-v1-0-0.web.app` (also `https://newsherlock-v1-0-0.firebaseapp.com`)
- Cloud Run: `https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app`
- Health via rewrite: `https://newsherlock-v1-0-0.web.app/api/health` → `{"ok":true,"service":"sherlock","erie_bound":true}` (200)
- Health direct: `https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app/api/health` → `{"ok":true,"service":"sherlock","erie_bound":true}` (200)
- Existing live site preserved: `https://sherlock-xprize.web.app` → `200`

## Validation
```powershell
# Local
python -m ruff check . # All checks passed!
python -m mypy --strict src/sherlock # Success: no issues found in 29 source files
node --check src/app.js # OK (app.js:28 threshold 3 cooldown 30000, :42 degradedEnvelope, :56 deadlineMs 10000)
python -m pytest tests/ -q # 636 passed, 1 warning (Starlette)

# Deployed (via Hosting rewrite, same as Cloud Run)
curl https://newsherlock-v1-0-0.web.app/api/health # 200 {"ok":true,...}
curl https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app/api/health # 200
curl https://newsherlock-v1-0-0.web.app/ # 200 HTML <!doctype html> <link href="./src/styles.css"> <script src="./src/app.js"> #app terminal aesthetic, DOCKETS button via app.js
```

Deployed e2e logs (via `https://newsherlock-v1-0-0.web.app`, `httpx`, same as `tests/e2e/test_event_smoke.py`):
```
health ok: {'ok': True, 'service': 'sherlock', 'erie_bound': True}
case_id: investigation_c2d4ae0a7a9d6511
uploaded spec-v1.md: canonical_0bf0fa8488e63628
uploaded spec-v2.md: canonical_1649360c011f852e
uploaded conv-001.json: canonical_7a765064f2921e81
uploaded chatgpt-export.json: canonical_a60d682fddc152de
manifest evidence_count=4
ask 'custody' -> docket docket_62acbf667a909f8b nodes=4 edges=3 available=True
ask 'spec v1' -> docket docket_8c54f7fd7134cdc0 nodes=2 edges=1 available=True
ask 'reconstruct chronology for spec change v1 to v2' -> docket docket_efde179e42d1fe31 nodes=2 edges=1 available=True
dockets count=3 ids=['docket_62acbf667a909f8b', 'docket_8c54f7fd7134cdc0', 'docket_efde179e42d1fe31']
evidence_id filter canonical_0bf0fa8488e63628 -> 2
provenance docket_62acbf667a909f8b available=True nodes=4
report format=markdown len=843 preview='# Case Report\n\n## Investigation\n- Application: Sherlock...'
DONE deployed e2e
```
Matches local smoke: `health ok`, `uploaded 4`, `docket 62acbf nodes 4 edges 3`, `count 3`, `evidence_id 2`, `provenance True`, `report 843`.

No `src/sherlock` logic change: `git diff e215855..HEAD -- src/sherlock/` → `0`, `git diff -- docs/api/` → `0`. Infra only: `firebase.json`, `Dockerfile`, `.dockerignore`, `public/`, `vendor/erie`.

## Rollback
- `firebase hosting:sites:list --project sherlock-xprize` shows `newsherlock-v1-0-0` + `sherlock-xprize` (distinct)
- To rollback Hosting: `firebase hosting:clone sherlock-xprize:live newsherlock-v1-0-0:live --project sherlock-xprize` or redeploy previous `public/` from `e215855`; or `firebase deploy --only hosting:newsherlock-v1-0-0 --project sherlock-xprize` with previous public
- To rollback Cloud Run: `gcloud run services update-traffic newsherlock-api-v1-0-0 --to-revisions newsherlock-api-v1-0-0-00001-vdp=100 --project sherlock-xprize --region us-central1` (previous revision) or `gcloud run deploy` previous image
- Full rollback doc: `docs/demo/ROLLBACK.md`

## Known Issues
- Starlette warning `1 warning` (StarletteDeprecationWarning, `fastapi.testclient` on Python 3.14)
- `POST /report` no body (`api.py:496`) — `{"docket_ids":...}` not applicable, test handles fallback
- `gcr.io` push requires `artifactregistry.repositories.createOnPush` — used `us-central1-docker.pkg.dev/.../cloud-run-source-deploy` via `--source` deploy instead (Artifact Registry)
- First Cloud Run revision `00001-vdp` failed missing `python-multipart`; fixed in `Dockerfile` with `python-multipart`, revision `00002-kbm` succeeded
