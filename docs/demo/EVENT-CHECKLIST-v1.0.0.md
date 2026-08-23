# Event Checklist — v1.0.0 @ e215855 — newsherlock-v1-0-0.web.app — 2-min Pre-Flight

## Before Event (2 min)
- [ ] git status --porcelain 0 at 5ae545f (or later), git log -8 shows 5ae545f / 0e6b62d / e215855 tag v1.0.0 / fd369c9 / 5ebfe3b tag v1.0.0-rc1
- [ ] git -C D:\ERIE status 0 at 5497446
- [ ] curl https://newsherlock-v1-0-0.web.app/api/health → {"ok":true,"erie_bound":true} 200
- [ ] curl https://newsherlock-v1-0-0.web.app/ → 200 <!doctype html>
- [ ] curl https://sherlock-xprize.web.app/ → 200 preserved
- [ ] python -m pytest tests/ -q → 636 passed 1 warning (local)

## During Event (5-min Script ref EVENT-LIVE-RUNBOOK.md)
- [ ] Open https://newsherlock-v1-0-0.web.app — terminal aesthetic, DOCKETS button visible
- [ ] Seed already proven deployed e2e 3 dockets, but if live ingest: POST /api/cases {"name":"event-2026-rc1"} → case_id investigation_c2d4ae...
- [ ] Ask → docket 62acbf nodes 4 edges 3
- [ ] DOCKETS index 12 filters → evidence_id 2
- [ ] Provenance available True → Report markdown len 843
- [ ] Degraded path: stop API (if local) or show pre-recorded degradedEnvelope app.js:28/42/56 + 404 explicit

## After Event
- [ ] Keep https://newsherlock-v1-0-0.web.app live, Cloud Run rev 00002-kbm 100%
- [ ] If rollback needed: docs/demo/ROLLBACK.md
