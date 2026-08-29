# Builder Context — NewSherlock Clean Migration Record

NewSherlock migration is complete. This is context only, not an execution task.

## Authoritative NewSherlock Surface

```txt
Account: grvmkr@gmail.com
Project ID: sherlock-fire
Hosting site: sherlock-fire
Frontend URL: https://sherlock-fire.web.app
Backend service: newsherlock-api-v1-0-0
Region: us-central1
Repo: D:\NewSherlock
Branch: main
Commit: 52335ff
origin/main parity: clean
```

## Do Not Use For NewSherlock Production

```txt
sherlock-xprize
sherlock-afire
numbered projects
archepersona account
```

## Migration Completed

```txt
OCME-103: frontend hosting migration passed.
OCME-104: backend/API migration passed.
ERIE bound successfully.
Firebase /api/** rewrite works.
Old sherlock-xprize archive remained untouched.
ROSIE remained untouched.
```

## Operational Lesson

For Cloud Build backend deployment, roles were needed on both:

```txt
service-17366315610@gcp-sa-cloudbuild.iam.gserviceaccount.com
17366315610-compute@developer.gserviceaccount.com
```

Granting only the Cloud Build service agent was insufficient because build steps executed as the builder/Compute service account.

## Next Work

Move WATSON next using the same controlled pattern.

Target:

```txt
Account: grvmkr@gmail.com
Project ID: watson-fire
```

Before any WATSON repo changes or deployment, verify:

```txt
billing attached
Firebase enabled
Hosting site exists or is created intentionally
current repo state clean
old surfaces not touched
```

## ERIE Artifact Registry Migration — Completed

### Status

Complete.

### Product / Deployment Naming

- **SHERLOCK** is the GRVMKR live product/site/deployment.
- `D:\NewSherlock` is the local source repo path for SHERLOCK.
- `sherlock-fire` is the GCP/Firebase project for SHERLOCK.
- `newsherlock-api-v1-0-0` is the Cloud Run service name behind SHERLOCK.
- **ERIE** is the engine/package consumed by SHERLOCK.
- `erie-fire` is the GCP project hosting the ERIE package feed.

Do not use "NewSherlock" as the product/deployment name. It is only the local source path label.

### Completed Migration Chain

- **OCME-ERIE-010** published `erie==1.0.2` to the private `erie-fire` Artifact Registry Python repository:
  - Project: `erie-fire`
  - Repository: `erie-packages`
  - Location: `us-central1`
  - Format: `PYTHON`
  - Package: `erie`
  - Version: `1.0.2`

- **OCME-ERIE-011** switched SHERLOCK source at `D:\NewSherlock` from the GitHub SSH ERIE dependency to `erie==1.0.2` from Artifact Registry:
  - Dependency now: `erie==1.0.2`
  - Old dependency retired: `git+ssh://git@github.com/ArchePersona/ERIE.git@54974468a4bad8f8d228222f3f36c3f279edc85a`
  - Build strategy: Cloud Build wheel-prefetch from `erie-fire`, then Docker install from local wheel / `--find-links`
  - Commit: `493bf0da8ed4d26471db0e4ef5eb72dd9f203294`

- **OCME-ERIE-012** deleted the unused `ERIE_SSH_KEY` secret from `sherlock-fire`:
  - Secret deleted: `projects/17366315610/secrets/ERIE_SSH_KEY`
  - Secret now absent.
  - No source/build references remain.

### Current ERIE Consumption

SHERLOCK consumes ERIE as:

```txt
erie==1.0.2
```

ERIE package feed:

```txt
https://us-central1-python.pkg.dev/erie-fire/erie-packages/simple/
```

Active source/build files must not reference:

```txt
ERIE_SSH_KEY
git+ssh
ArchePersona/ERIE
github.com/ArchePersona/ERIE
```

### Current Live Health

Expected SHERLOCK health endpoint:

```txt
https://sherlock-fire.web.app/api/health
```

Expected response:

```json
{"ok":true,"service":"sherlock","erie_bound":true}
```

### Forward-Only Constraint

There is no GitHub SSH rollback path for SHERLOCK's ERIE consumption.

Do not recreate `ERIE_SSH_KEY`.

Do not restore the GitHub SSH ERIE dependency.

Future ERIE consumption should continue through the `erie-fire` Artifact Registry package feed unless Darren explicitly authorizes a different architecture.
