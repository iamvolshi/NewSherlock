"""Render entry point for the Sherlock search service.

Hosting only: builds the API app without the frontend and loads the corpus
and K-record on boot (Render's disk is ephemeral). Search code is not touched.

Env:
  SHERLOCK_CORPUS_PATH | SHERLOCK_CORPUS_URL        corpus text (path wins)
  SHERLOCK_K_RECORD_PATH | SHERLOCK_K_RECORD_URL    K-record JSON (optional)
  SHERLOCK_BOOT_CASE_ID (default "frankenstein"), SHERLOCK_BOOT_CASE_NAME
  SHERLOCK_SEARCH_CORS_ORIGINS  unset here means NO origin is allowed.
Start: uvicorn sherlock.render_app:app --host 0.0.0.0 --port $PORT
"""

from __future__ import annotations

import json
import logging
import os
import threading
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from sherlock.api import create_app
from sherlock.search_service import CreateBody, LoadBody

log = logging.getLogger("sherlock.render")
BASE = "/api/search"
MAX_BYTES = 20 * 1024 * 1024
# shortcut: one corpus + one K-record per boot; add more cases through the API.

boot_status: dict[str, Any] = {"state": "idle", "case_id": None, "error": None}


def _read(path_env: str, url_env: str) -> str | None:
    path, url = os.environ.get(path_env, "").strip(), os.environ.get(url_env, "").strip()
    if path:
        return Path(path).read_text(encoding="utf-8-sig", errors="replace")
    if url:
        if not url.startswith("https://"):
            raise ValueError(f"{url_env} must be https")
        with urllib.request.urlopen(url, timeout=60) as r:  # noqa: S310 (https only, owner-set)
            data = r.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError(f"{url_env} is too large")
        return data.decode("utf-8-sig", errors="replace")
    return None


def _endpoint(app: Any, path: str, method: str) -> Any:
    for r in app.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise RuntimeError(f"route missing: {method} {path}")


def boot_load(app: Any) -> None:
    """Create the case and load corpus + K-record. Never raises."""
    try:
        text = _read("SHERLOCK_CORPUS_PATH", "SHERLOCK_CORPUS_URL")
        if text is None:
            boot_status.update(state="skipped", error="no corpus env set")
            return
        k_text = _read("SHERLOCK_K_RECORD_PATH", "SHERLOCK_K_RECORD_URL")
        k_record = json.loads(k_text) if k_text else None
        case_id = os.environ.get("SHERLOCK_BOOT_CASE_ID", "frankenstein").strip() or "frankenstein"
        name = os.environ.get("SHERLOCK_BOOT_CASE_NAME", "Frankenstein (1818)")
        boot_status.update(state="loading", case_id=case_id, error=None)
        try:
            _endpoint(app, f"{BASE}/cases", "POST")(CreateBody(case_id=case_id, name=name))
        except Exception as exc:  # case already on disk (persistent disk): reload it
            if getattr(exc, "status_code", None) != 409:
                raise
        _endpoint(app, f"{BASE}/cases/{{case_id}}/load", "POST")(
            case_id, LoadBody(text=text, filename="frankenstein.txt", k_record=k_record)
        )
        boot_status.update(state="ready")
    except Exception as exc:  # keep the service up; status shows why
        log.exception("boot load failed")
        boot_status.update(state="failed", error=f"{type(exc).__name__}: {exc}"[:300])


def build_app() -> Any:
    # Default-deny CORS: the app's origin must be set on purpose.
    added = "SHERLOCK_SEARCH_CORS_ORIGINS" not in os.environ
    if added:
        os.environ["SHERLOCK_SEARCH_CORS_ORIGINS"] = ""  # read once by add_search_routes
    try:
        app = create_app(case_store=os.environ.get("SHERLOCK_CASE_STORE") or None, static_dir=None)
    finally:
        if added:
            os.environ.pop("SHERLOCK_SEARCH_CORS_ORIGINS", None)
    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a: Any) -> Any:
        async with inner(a):
            # background: the port opens and /health answers while overview/nouns/graph run
            threading.Thread(target=boot_load, args=(app,), daemon=True).start()
            yield

    app.router.lifespan_context = lifespan

    @app.get(f"{BASE}/boot-status")
    def boot() -> dict[str, Any]:
        return dict(boot_status)

    return app


app = build_app()
