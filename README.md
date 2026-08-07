# Sherlock

> **Sherlock — Epistemic investigation application.**
>
> **Powered by ERIE.**

Sherlock is the flagship application built on ERIE, the Epistemic Reasoning &
Investigation Engine. It is an application, not the platform. It consumes
ERIE through stable interfaces — it never modifies ERIE.

## Relationship to ERIE

```
Sherlock
        │
────────────────────────────────────
ERIE Platform
────────────────────────────────────
ERIE Runtime
────────────────────────────────────
ERIE Engine
```

Sherlock owns application semantics only. A Sherlock application references a
Platform, an Application Host, and an Application Runtime by id — it never
owns them. No application code lives inside the ERIE repository.

## Status

- Sherlock Application Foundation — Complete
  - Deterministic identity (`sherlock_`/`workspace_`/`profile_` ids)
  - Immutable application models
  - Pure lifecycle operations
  - Non-raising validation
- ERIE Platform Binding (OCME-002) — Complete
  - Executable application entry point (`python -m sherlock run` / `sherlock run`)
  - Binds to ERIE Platform, Application Host, and Application Runtime through
    public interfaces only
  - Application startup, ERIE runtime context, validation, and clean shutdown
- Investigation Context (OCME-003) — Complete
  - Open/inspect/close an investigation context backed by real ERIE
    investigation and session objects (`sherlock investigate`)
  - Sherlock workspace references ERIE `investigation_`/`session_` ids only
  - Complete-boundary validation; deterministic and immutable
- Depends on ERIE Engine v1.0 (Locked), Runtime v1.0, Platform v1.0

## Running

Start Sherlock bound to ERIE, verify its binding, then shut down cleanly:

```
python -m sherlock run
```

Open an ERIE-backed investigation context (start, open, inspect, close, shut down):

```
python -m sherlock investigate --workspace default --investigation "case name"
```

See `sherlock --help` for options. ERIE is a dependency and is never modified.

## Repository Layout

```
README.md        entry point
LICENSE
.gitignore
pyproject.toml   package manifest
src/sherlock/    application source (package root)
tests/           all tests
```

## License

Closed-source proprietary. All rights reserved. Commercial licensing only.
See [LICENSE](LICENSE).
