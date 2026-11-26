"""Render entry: boot-time corpus load and default-deny CORS (hosting only)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sherlock import render_app

CORPUS = "CHAPTER 1\n\nVictor built a creature in Ingolstadt. The creature fled.\n\nCHAPTER 2\n\nHenry met Victor in Geneva.\n"


def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **env: str) -> TestClient:
    for k in ("SHERLOCK_CORPUS_PATH", "SHERLOCK_CORPUS_URL", "SHERLOCK_K_RECORD_PATH",
              "SHERLOCK_K_RECORD_URL", "SHERLOCK_SEARCH_CORS_ORIGINS", "SHERLOCK_SEARCH_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SHERLOCK_CASE_STORE", str(tmp_path / "cases"))
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    render_app.boot_status.update(state="idle", error=None)
    return TestClient(render_app.build_app())


def test_boot_loads_corpus_from_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "c.txt"
    f.write_text(CORPUS, encoding="utf-8")
    c = _client(tmp_path, monkeypatch, SHERLOCK_CORPUS_PATH=str(f))
    with c:  # the lifespan also starts a boot thread; call it directly for a deterministic check
        render_app.boot_load(c.app)
        assert render_app.boot_status["state"] == "ready", render_app.boot_status
        st = c.get("/api/search/cases/frankenstein").json()
        assert st["ready"] and st["entry_count"] > 0


def test_no_corpus_env_skips_and_health_answers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(tmp_path, monkeypatch)
    with c:
        render_app.boot_load(c.app)
        assert render_app.boot_status["state"] == "skipped"
        assert c.get("/api/search/health").json()["ok"] is True


def test_http_url_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(tmp_path, monkeypatch, SHERLOCK_CORPUS_URL="http://example.test/x.txt")
    with c:
        render_app.boot_load(c.app)
        assert render_app.boot_status["state"] == "failed"


def test_cors_default_denies_and_env_allows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(tmp_path, monkeypatch)
    assert "access-control-allow-origin" not in c.get("/api/search/health", headers={"Origin": "https://a.test"}).headers
    c2 = _client(tmp_path, monkeypatch, SHERLOCK_SEARCH_CORS_ORIGINS="https://a.test")
    assert c2.get("/api/search/health", headers={"Origin": "https://a.test"}).headers["access-control-allow-origin"] == "https://a.test"
