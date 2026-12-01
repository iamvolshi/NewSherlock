# OCME-017-hack: rerank low-confidence calibration

**Change.** `search_service.answer`, rerank path: `low = (best < LOW_LOGIT and conf < FOUND_AT) or best < FLOOR_LOGIT`. New constant `FLOOR_LOGIT = -3.0` in `search_rerank.py`. `conf` is now computed before `low`. Non-rerank path, NO_SUPPORT, first-stage search, KEEP_MARGIN, provenance and field shapes are untouched.

**Tests.** `tests/test_sherlock/test_rerank_calibration.py` (6): -1.5 and full coverage is SUPPORTED; -1.5 and low coverage is WEAK; -3.5 and full coverage is WEAK; positive logit is SUPPORTED; non-rerank path unchanged; no shared terms is NO_SUPPORT with empty provenance. Only the first fails without the fix (the rest pin behaviour that must not move). Full suite: 778 passed (test_boot_loads_corpus_from_path passed this run).

**Frankenstein, 24 questions, live reranker (key present), same session.**

| | SUPPORTED | of which correct |
|---|---|---|
| Before | 0 | 0 |
| After | 9 (q02 q03 q12 q15 q16 q17 q18 q20 q21) | 1 (q18) |

Correct = all 3 key facts, graded earlier by one reader (me; `_proof/sherlock-fix/results.json`). Raw runs: `before/` and `after/` here.
**The acceptance bar fails.** 8 answers that were not fully correct became SUPPORTED. Correct q09 and q10 stay WEAK (coverage 0.29). Coverage does not separate right from wrong here: wrong q03 (-1.88, 0.67) and q21 (-1.68, 0.57) sit beside right q18 (-1.69, 0.57). No logit or coverage cut-off separates them.

**Demo battery** (iamvolshi/hackenstein-demo attached locally, live reranker, questions written by me from the repo text): 6 answerable all SUPPORTED with the right file on top (a1-a6). Traps: voicemail content WEAK_SUPPORT (0.40), grant amount WEAK_SUPPORT (0.25), phone number NO_SUPPORT. Raw: `demo_after.json`. Before-fix demo run not done (expected all WEAK).

**Unproven.** Live Render result (waits for Darren's redeploy). Demo battery questions are mine, not Darren's. Frankenstein grading is one reader.