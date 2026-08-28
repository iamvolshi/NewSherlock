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
