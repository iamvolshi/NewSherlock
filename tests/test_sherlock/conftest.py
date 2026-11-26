"""Keep the search service tests off the live reranker, whatever the machine env holds."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_live_rerank_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("NIM_API_KEY", "NIM_BASE_URL", "SHERLOCK_RERANK_URL", "SHERLOCK_RERANK_MODEL"):
        monkeypatch.delenv(name, raising=False)
