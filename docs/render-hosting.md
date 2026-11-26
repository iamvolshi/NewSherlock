# Sherlock search service on Render

Service: `sherlock.render_app:app` (uvicorn, `0.0.0.0:$PORT`). Routes: `docs/sherlock-search-contract.md`.
Health: `GET /api/search/health`. Boot status: `GET /api/search/boot-status` (`loading` | `ready` | `failed` | `skipped`).

## What boot does
On start the service answers health at once. A background thread then fetches the corpus and
K-record, creates case `frankenstein`, and runs load (overview, nouns, graph). The free plan has
no disk, so this repeats on every restart (duration on Render not measured). If the fetch fails, the
service stays up and `boot-status` shows the error.

## Env vars
| Var | Set where | Meaning |
|---|---|---|
| `SHERLOCK_CORPUS_URL` / `SHERLOCK_CORPUS_PATH` | render.yaml (URL preset) | corpus text; path wins over URL; URL must be https |
| `SHERLOCK_K_RECORD_URL` / `SHERLOCK_K_RECORD_PATH` | render.yaml (URL preset) | K-record JSON, optional |
| `SHERLOCK_BOOT_CASE_ID` / `_NAME` | optional | default `frankenstein` / `Frankenstein (1818)` |
| `SHERLOCK_SEARCH_CORS_ORIGINS` | dashboard | the app's origin, e.g. `https://hackenstein.example`. Unset = no origin allowed |
| `SHERLOCK_SEARCH_API_KEY` | dashboard, optional | if set, callers must send `X-API-Key`. A browser app would expose it, so leave unset unless a server calls Sherlock |
| `NIM_API_KEY` | dashboard only | enables NVIDIA rerank. Never in code or reports |

## Owner steps
1. **ERIE wheel.** ERIE 1.0.2 is private (Google Artifact Registry), so Render cannot download it.
   On a machine with access:
   `python -m pip download erie==1.0.2 --no-deps --index-url https://us-central1-python.pkg.dev/erie-fire/erie-packages/simple/ -d .build/wheels`
   Commit `.build/wheels/erie-1.0.2-*.whl` on branch `feat/sherlock-render`. Only do this if the repo is private
   (`CenturionOversight/NewSherlock` is proprietary; I could not read its visibility).
2. Render dashboard: **New > Blueprint**, pick repo `CenturionOversight/NewSherlock`, branch `feat/sherlock-render`,
   file `render.yaml`. Render may need the GitHub app installed on that repo.
3. When asked for secrets: set `SHERLOCK_SEARCH_CORS_ORIGINS` to the app's origin. Add `NIM_API_KEY` if you want rerank.
4. Deploy. Watch for `GET /api/search/boot-status` to say `ready`.
5. Check: `curl https://<service>.onrender.com/api/search/health`, then
   `curl -X POST https://<service>.onrender.com/api/search/cases/frankenstein/ask -H "Content-Type: application/json" -d "{\"question\":\"Who is Victor Frankenstein?\"}"`.
6. The app: set its Sherlock base URL to `https://<service>.onrender.com`, no trailing slash. The app has no
   such variable today (no `VITE_` name mentions Sherlock). Suggested name: `VITE_SHERLOCK_URL`; the app owner adds it.

Free plan sleeps after idle: the first call after a sleep is slow (cold start plus reload, not measured).

## Where the corpus comes from
`iamvolshi/kiroween-trifecta`, branch `data/frankenstein-inputs`, already pushed, and that repo is **public**.
Both files are in it: `frankenstein.txt` (Project Gutenberg #84, public domain) and `k_record.json`
(a K-record of that public text, authored by the owner). Because it is already public, the preset URLs work with no
new publishing. If the K-record should not be public, remove `SHERLOCK_K_RECORD_URL`, move the file to a private
repo, and either commit it into the Docker image with `SHERLOCK_K_RECORD_PATH`, or use a signed URL.

## Local real-socket proof
`python scripts/prove_render_socket.py <frankenstein.txt> <k_record.json> [port]` (needs ERIE installed).
