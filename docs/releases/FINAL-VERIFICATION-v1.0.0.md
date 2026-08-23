# Final Verification — NewSherlock v1.0.0 @ e215855 Live — newsherlock-v1-0-0.web.app

## Overview
Proves v1.0.0 @ e215855bb4ec3a2e97b468626668f5ddcd0c8bf0 (code base fd369c99ad9b7ae601c5ea5e2084aae6706a2be5 `fd369c9`, ERIE 54974468a4bad8f8d228222f3f36c3f279edc85a `5497446` `636 passed`) live on new Firebase site newsherlock-v1-0-0 with Cloud Run backend, old site preserved.

## Git State
- D:\NewSherlock HEAD: 5ae545f309671185190db209cd23f145591fe497 OCME-040 (origin/main @5ae545f) on top of 0e6b62ddf35abf10d9ed444331c3f51341840104 OCME-039, e215855bb4ec3a2e97b468626668f5ddcd0c8bf0 tag v1.0.0 docs lock, fd369c99ad9b7ae601c5ea5e2084aae6706a2be5 fd369c9 OCME-037 seed+e2e, 49a4e35f2e5b3b5b5b5b5b5b5b5b5b5b5b5b5b5 OCME-036, 5ebfe3be5e8fbbe476b69527b452cb32b2efbe44 tag v1.0.0-rc1 2168ab05af73edcfd27e28897242be01a90fcc5b → 5ebfe3be, 3daa162, d4ee172, e197136
- Tags: v1.0.0-rc1 at 5ebfe3be5e8fbbe476b69527b452cb32b2efbe44 (2168ab05af73edcfd27e28897242be01a90fcc5b), v1.0.0 at e215855bb4ec3a2e97b468626668f5ddcd0c8bf0 (1b25bddfc0a7fae1d2ebd7ccc8e7831cc319dc25 → e215855)
- origin/main: 5ae545f309671185190db209cd23f145591fe497, tags on origin confirmed via `git ls-remote --tags origin`

## ERIE State
- D:\ERIE at 54974468a4bad8f8d228222f3f36c3f279edc85a (5497446) v1.0.2, 4843 tests / 307 files, git status 0, LICENSE:1 old expansion frozen intentionally, src/erie/__init__.py:1 new Epistemic Reasoning & Investigation Engine

## Infra State
- Firebase project: sherlock-xprize (621733676533)
- Hosting sites: newsherlock-v1-0-0 https://newsherlock-v1-0-0.web.app (new) + sherlock-xprize https://sherlock-xprize.web.app (old preserved)
- firebase.json: {"site":"newsherlock-v1-0-0","public":"public","rewrites":[{"source":"/api/**","run":{"serviceId":"newsherlock-api-v1-0-0","region":"us-central1"}},{"source":"**","destination":"/index.html"}]}
- Cloud Run: newsherlock-api-v1-0-0 us-central1 https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app rev 00002-kbm 100% serving, env CASE_STORE=/tmp/cases EVIDENCE_STORE=/tmp/evidence, Dockerfile FROM python:3.11-slim vendor/erie 1.0.2 + python-multipart EXPOSE 8080 CMD ["python","-m","sherlock","serve","--host","0.0.0.0","--port","8080"]
- Frontend: public/ 3 files public/index.html <!doctype html> href="./src/styles.css" src="./src/app.js" #app terminal aesthetic DOCKETS button

## Validation Commands + Expected Outputs (Exact)

### Local
```powershell
cd D:\NewSherlock
git status --porcelain # 0 at 5ae545f
git log --oneline -8 # 5ae545f / 0e6b62d / e215855 tag v1.0.0 / fd369c9 / 49a4e35 / 5ebfe3b tag v1.0.0-rc1 / 3daa162 / d4ee172
python -m ruff check . # All checks passed!
python -m mypy --strict src/sherlock # Success: no issues found in 29 source files
node --check src/app.js # OK
python -m pytest tests/ -q # 636 passed, 1 warning (StarletteDeprecationWarning)
grep -n "circuitBreaker" src/app.js # 28 threshold 3 cooldown 30000, 42 degradedEnvelope, 56 deadlineMs 10000
grep -r "old-expansion" --include="*.md" D:\NewSherlock # 0 active (only D:\ERIE/LICENSE:1 frozen)
git -C D:\ERIE status --porcelain # 0 at 5497446
```

### Deployed (Public Internet)
```powershell
curl -s https://newsherlock-v1-0-0.web.app/api/health # {"ok":true,"service":"sherlock","erie_bound":true} 200
curl -s https://newsherlock-api-v1-0-0-621733676533.us-central1.run.app/api/health # 200 direct
curl -s https://newsherlock-v1-0-0.web.app/ | head -20 # 200 <!doctype html> href="./src/styles.css" src="./src/app.js" #app
curl -s https://sherlock-xprize.web.app/ | head -5 # 200 old site preserved
firebase hosting:sites:list --project sherlock-xprize # newsherlock-v1-0-0 + sherlock-xprize
gcloud run services list --project sherlock-xprize --region us-central1 # newsherlock-api-v1-0-0 us-central1
```

## Deployed E2E Proof (Actual Logs from OCME-040)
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
ask 'reconstruct chronology...' -> docket docket_efde179e42d1fe31 nodes=2 edges=1 available=True
dockets count=3 ids=['docket_62acbf...','docket_8c54...','docket_efde...']
evidence_id filter canonical_0bf... -> 2
provenance docket_62acbf... available=True nodes=4
report format=markdown len=843 preview='# Case Report...'
DONE deployed e2e
```
Matches local smoke `uploaded 4 docket 62acbf nodes 4 edges 3 count 3 evidence_id 2 provenance True report 843`

## Branding + Docket Contract
- Branding: Epistemic Reasoning & Investigation Engine, ERIE answers. Better., Chronos remembers / ERIE investigates / Scratch thinks
- Docket Contract: POST /ask → {available,docket_id,custody:{nodes,edges,missing_docket_ids}}, GET /dockets 12 filters target,unresolved,status,source_id,evidence_id,parent_docket_id,has_parent,revision,retrieval_context_id,has_retrieval_context,derived_output_id,has_derived_outputs (provenance.py:431), GET /provenance, POST /report no body → markdown
- Hardening: app.js:28 threshold 3 cooldown 30000, :42 degradedEnvelope service_status:degraded status:NO_SUPPORT provenance:{available:false,reason:not_created}, :56 AbortController deadlineMs 10000

## Checklist (Must All Be True)
- [ ] origin/main @5ae545f (or later after this OCME), tags v1.0.0-rc1 @5ebfe3b and v1.0.0 @e215855 on origin
- [ ] D:\ERIE 0 dirty at 5497446
- [ ] newsherlock-v1-0-0.web.app 200 + /api/health 200 via rewrite
- [ ] newsherlock-api-v1-0-0 us-central1 200 direct
- [ ] sherlock-xprize.web.app 200 preserved
- [ ] ruff All checks passed!, mypy 29 files Success, node OK, 636 passed
- [ ] deployed e2e 3 dockets 843 len
