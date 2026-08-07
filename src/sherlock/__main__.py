"""Enable ``python -m sherlock`` as the application entry point."""

from __future__ import annotations

from sherlock.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
