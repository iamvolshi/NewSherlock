# NewSherlock v1.0.0 — Live on Firebase — newsherlock-v1-0-0.web.app

**Live:** https://newsherlock-v1-0-0.web.app (Hosting) + https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app (Cloud Run API)

**What it proves (code base fd369c99ad9b7ae601c5ea5e2084aae6706a2be5 `fd369c9`, ERIE 54974468a4bad8f8d228222f3f36c3f279edc85a `5497446`, 636 passed, seed event-2026):**
- Fragmented conversations/files/exports → ask → Docket custody nodes/edges/missing_docket_ids
- DOCKETS index 12 filters: target, unresolved, status, source_id, evidence_id, parent_docket_id, has_parent, revision, retrieval_context_id, has_retrieval_context, derived_output_id, has_derived_outputs (provenance.py:431)
- Provenance drawer + Watson markdown report POST /report no body → {format:markdown, content} len 843
- DegradedEnvelope service_status:degraded status:NO_SUPPORT provenance:{available:false,reason:not_created} + circuitBreaker threshold 3 cooldown 30000 + AbortController deadlineMs 10000 (app.js:28/42/56) + recovery 30s
- Terminal aesthetic src/styles.css

**Seed:** seed/event-2026/ 5 files deterministic manifest.json event-2026-rc1 2026-08-23T00:00:00Z docket_count_min 3, conversations/conv-001.json, files/spec-v1.md (custody nodes/edges), files/spec-v2.md (missing_docket_ids contradiction), exports/chatgpt-export.json
**Proof:** health ok case_id investigation_c2d4ae0a7a9d6511 uploaded 4 docket 62acbf nodes 4 edges 3 count 3 evidence_id 2 provenance True report 843 DONE

**Tags:** v1.0.0-rc1 2168ab05af73edcfd27e28897242be01a90fcc5b → 5ebfe3be5e8fbbe476b69527b452cb32b2efbe44 `5ebfe3b`, v1.0.0 1b25bddfc0a7fae1d2ebd7ccc8e7831cc319dc25 → e215855bb4ec3a2e97b468626668f5ddcd0c8bf0 `e215855` (code base fd369c9 + docs lock e215855), origin/main @5ae545f Firebase infra
**ERIE:** 5497446 frozen 54974468a4bad8f8d228222f3f36c3f279edc85a v1.0.2, Epistemic Reasoning & Investigation Engine, ERIE answers. Better.

**Run:** Open https://newsherlock-v1-0-0.web.app → DOCKETS → filter source_id conv-001 → provenance → Watson report → stop API → degraded → restart recovery
**Rollback:** see docs/demo/ROLLBACK.md — git checkout v1.0.0 / e215855bb4ec3a2e97b468626668f5ddcd0c8bf0 / fd369c99ad9b7ae601c5ea5e2084aae6706a2be5 / v1.0.0-rc1 5ebfe3be, firebase hosting:sites:list, gcloud run services update-traffic

**Existing site preserved:** https://sherlock-xprize.web.app still live
