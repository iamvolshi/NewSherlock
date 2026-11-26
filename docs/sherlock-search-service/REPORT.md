# Sherlock search service: report

Branch `feat/sherlock-search-service`, cut from `katie-writer` (f6f655f). Not merged, not pushed to main.

## What changed

| File | What |
|---|---|
| `src/sherlock/search_index.py` | Deterministic corpus view: passages, overview, nouns, graph, BM25 retrieval. No model calls. |
| `src/sherlock/search_service.py` | FastAPI routes under `/api/search`, stage ordering, CORS, API-key guard, per-case JSON store. |
| `src/sherlock/api.py` | 3 lines: import and `add_search_routes(app, ...)` in `create_app`. |
| `tests/test_sherlock/test_search_service.py` | 14 tests on a small synthetic corpus. |
| `scripts/run_search_corpus.py` | Loads a corpus into a running service (or `--base inprocess`), saves JSON, scores questions if given. |
| `Dockerfile.search`, `render.yaml` | Render blueprint (docker, disk at `/app/.sherlock`, health `/api/search/health`). |
| `docs/sherlock-search-contract.md` | The HTTP contract the app builds against. |

No model changes. No new engines. No new dependencies.

## Endpoints

All under `/api/search` (full shapes in `docs/sherlock-search-contract.md`).

| Route | Job |
|---|---|
| `GET health` | liveness |
| `POST cases`, `GET cases`, `GET cases/{id}` | create, list, status |
| `POST cases/{id}/load` | register file through intake (ERIE evidence), then overview, nouns, graph |
| `POST cases/{id}/stages/{stage}` | run one stage, ordered |
| `GET cases/{id}/overview`, `nouns`, `graph` | the three views |
| `POST cases/{id}/retrieve`, `ask`, `batch` | passages, answer + evidence, many questions |

`ask` returns the app's existing `AskResult` shape (`state`, `text`, `provenance[]`) plus `status`, `confidence`, and per-evidence `kid`, `authority` (2), `section`, `evidence_id`, `score`.

**Order is enforced.** Before overview, nouns and graph all exist, `ask`, `retrieve`, `batch` and the three GETs answer 409 `stage_incomplete` with the missing stages. A stage run refuses if its predecessor is missing. Re-running a stage deletes the later stages. Tested.

## Record-read routes (added for the app)

Under `/api/search/cases/{id}/`: `GET entries`, `belief-pool?at=ms`, `chain?kid&subject`, `kidmap`, `lessons`, `questions`, `record/{account}`; `POST curator/ask`, `chat`. Shapes in the contract. Entries are Sherlock's own passages (state confirmed, authority 2, times = load moment, hash-chained `prev_hash`). `lessons` is always `[]`; `questions` is `[]` unless supplied at load. `chat` is retrieval only (no model, persona ignored) and returns a ChatTurn with `links` over the `[KID n, section]` tags. Stand-in run: 1,119 entries; belief-pool 1,119 at load time and 0 one ms before; kidmap 1,119. Sample: `record-routes-sample.json`.

Unproven: the real app has not consumed these shapes (checked against `seam.ts` by reading only). `questions` and `curator/ask` are not in `seam.ts`, so they follow the contract's own choice (plain list; same reply as `ask`).

## Run it

Local: `python -m sherlock serve --host 127.0.0.1 --port 8090 --case-store .sherlock`. Base URL `http://127.0.0.1:8090`.

Env: `SHERLOCK_SEARCH_API_KEY` (callers send `X-API-Key`; unset = open), `SHERLOCK_SEARCH_CORS_ORIGINS` (comma list; unset = `*`), `SHERLOCK_SEARCH_CORPUS_DIR` (folder `load {"path"}` may read from).

Load a corpus: `python scripts/run_search_corpus.py --base http://127.0.0.1:8090 --corpus frankenstein.txt --out outputs [--questions questions.json]`.

Render: `render.yaml` + `Dockerfile.search`. ERIE is a private wheel, so `.build/wheels/` must hold it first (same as `cloudbuild.yaml`).

## Tests

| | Passed |
|---|---|
| `katie-writer` baseline (full `tests/`) | 693 |
| This branch | 712 (+19 new, 0 failures) |

Checked that new behaviour fails without the fix: the last-paragraph drop (found by the Chapter 1 section test failing before the fix) and the possessive merge (`Orrin's` counted as its own noun when the fix is removed).

## Frankenstein run

**The real files were not found on this machine.** `~/workspace/your_files/p-k-np-method-test/frankenstein-domain-test/` does not exist, so `frankenstein.txt` (1818), `questions.json` and `k_record.json` were not used.

**Stand-in corpus:** Project Gutenberg #84 text (downloaded from `gutenberg.pglaf.org`, boilerplate trimmed). It is not the 1818 text. Its size here is 74,986 words, against 77,990 for the 1818 file.

| Stage | Result |
|---|---|
| Passages | 1,119 (about 110 words each) |
| Overview | 29 sections (front matter, 4 letters, 24 chapters), top terms, opening and closing |
| Nouns | 115 proper nouns (Elizabeth 79, Clerval 45, Justine 42, Felix 37, Geneva 33 ...) |
| Graph | 33 nodes, 71 edges (top: Agatha-Felix 14, Felix-Safie 12, Clerval-Elizabeth 11) |
| Order check | `ask` before load returned 409 |

Outputs: `overview.json`, `nouns.json`, `graph.json`, `status.json`, `order-check.json`.

### 24 sealed questions: NOT RUN

`questions.json` is missing. No questions were invented and there is no score. `questions-run.json` says so. `scripts/run_search_corpus.py --questions` scores them (lexical key-fact check) once the file exists.

`sample-asks-NOT-SEALED.json` holds 4 questions I wrote to see the shape (3 found, 1 correctly not found). They are not the sealed set and are not scored. Quality was visibly weak: "Where did Victor study?" returned a passage about "studying such nonsense" first.

## Unproven

- The 24 sealed questions, and any score. Nothing measured against key facts.
- The 1818 text and `k_record.json`. Everything above is on a different edition.
- A real socket server. The tool guard here blocked starting `sherlock serve`, so the run used the same ASGI app in-process (`--base inprocess`). Port 8090 and the command are documented but not started by me.
- Render deploy (needs the ERIE wheel and a Render account). `render.yaml` is untested.
- Answer quality. Retrieval is lexical (BM25, light stemming); answer text is the top passages with KIDs. It does not reason. Real recall on hard questions is probably low.
- Noun `kind` is a heuristic and mislabels many places as `other`. Nouns are single capitalised words (no "Mont Blanc").
- ERIE's own retrieve/reason is not in the new path. ERIE holds the registered evidence; the passage index is Sherlock's own.
- `CORS` is app-wide (`*` by default), so it also applies to older routes. They use bearer tokens, not cookies.
- Case data persists as JSON under `<case-store>/search/<case>/`. Not multi-process safe.
