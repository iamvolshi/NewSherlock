# Rollback — NewSherlock v1.0.0 @ e215855 / v1.0.0-rc1 @ 5ebfe3b / fd369c9

## Current
- origin/main @ e215855bb4ec3a2e97b468626668f5ddcd0c8bf0 (tag: v1.0.0 `1b25bddfc0a7fae1d2ebd7ccc8e7831cc319dc25` → e215855) docs lock, code base fd369c99ad9b7ae601c5ea5e2084aae6706a2be5 (fd369c9), ERIE 54974468a4bad8f8d228222f3f36c3f279edc85a (5497446)
- Tags: v1.0.0-rc1 `2168ab05af73edcfd27e28897242be01a90fcc5b` → `5ebfe3be5e8fbbe476b69527b452cb32b2efbe44` (5ebfe3b), v1.0.0 `1b25bddfc0a7fae1d2ebd7ccc8e7831cc319dc25` → `e215855bb4ec3a2e97b468626668f5ddcd0c8bf0` (e215855)

## Rollback Commands (Exact)

### To v1.0.0 (current docs lock)
```powershell
cd D:\NewSherlock
git fetch origin
git checkout v1.0.0
# or
git checkout e215855bb4ec3a2e97b468626668f5ddcd0c8bf0
git status --porcelain # must be 0
python -m ruff check . # All checks passed!
python -m mypy --strict src/sherlock # Success: no issues found in 29 source files
node --check src/app.js # OK
python -m pytest tests/ -q # 636 passed, 1 warning
python -m sherlock serve # 127.0.0.1:8000
```

### To code base fd369c9 (OCME-037, before docs lock, no v1.0.0.md)
```powershell
cd D:\NewSherlock
git checkout fd369c9
# or
git checkout fd369c99ad9b7ae601c5ea5e2084aae6706a2be5
git status --porcelain
python -m pytest tests/ -q # 636 passed, 1 warning
python -m sherlock serve
```

### To v1.0.0-rc1 (5ebfe3b, before seed/e2e)
```powershell
cd D:\NewSherlock
git checkout v1.0.0-rc1
# or
git checkout 5ebfe3be5e8fbbe476b69527b452cb32b2efbe44
python -m pytest tests/ -q -k "not e2e" # 635 passed, 1 warning
python -m sherlock serve
```

### Back to main (e215855)
```powershell
git checkout main
git pull origin main # fast-forward to e215855bb4ec3a2e97b468626668f5ddcd0c8bf0
```

## When to Use Which
- Demo fails due to docs typo: stay on e215855, fix runbook only (docs-only commit)
- Demo fails due to seed/e2e bug: rollback to fd369c9 (`fd369c99ad9b7ae601c5ea5e2084aae6706a2be5`), prove `636 passed` still works, then re-apply docs lock at e215855
- Demo fails due to Docket index regression: rollback to v1.0.0-rc1 (5ebfe3b `5ebfe3be...`), `635 passed` (index drawer added at d4ee172, no seed)
- ERIE dirty: `git -C D:\ERIE status --porcelain` must be `0`, abort event if not `0` at `5497446`

## Verification After Rollback
- `git log --oneline -5` shows expected HEAD (`e215855`, `fd369c9`, or `5ebfe3b`)
- `git tag --list` shows `v1.0.0` and `v1.0.0-rc1`
- `git -C D:\ERIE status --porcelain` `0` at `5497446`
- `python -m pytest tests/ -q` → `636` or `635` depending on target (`fd369c9` and `e215855` → `636`, `5ebfe3b` → `635`)
- `ls docs/demo/` → at `e215855`: `EVENT-DEMO-DRY-RUN.md`, `EVENT-LIVE-RUNBOOK.md`, `ROLLBACK.md`; at `fd369c9`: only `EVENT-DEMO-DRY-RUN.md`; at `5ebfe3b`: only `EVENT-DEMO-DRY-RUN.md` (pre-ROLLBACK)
