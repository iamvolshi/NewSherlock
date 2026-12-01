"""OCME-017-hack: the rerank low-confidence flag also looks at term coverage.

Synthetic corpus, stub transport; no network, no real key.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sherlock import search_rerank as rr

from .test_search_fix import Stub, _ask, _load, client  # noqa: F401  (client is a fixture)

FULL = "Where did Pell keep the brass compass?"  # every term sits in one passage
PARTIAL = "What colour was the compass cabin wallpaper on Sundays in winter?"  # one term in ten


def _rerank(monkeypatch: pytest.MonkeyPatch, logit: float) -> None:
    monkeypatch.setattr(rr, "post_json", Stub(lambda t: logit))
    monkeypatch.setenv("NIM_API_KEY", "dummy-key")


def test_mild_negative_logit_with_full_coverage_is_supported(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _load(client)
    _rerank(monkeypatch, -1.5)
    a = _ask(client, FULL)
    assert a["ranked_by"] == "rerank" and a["confidence"] >= 0.5
    assert a["status"] == "SUPPORTED" and a["low_confidence"] is False


def test_mild_negative_logit_with_low_coverage_is_weak(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _load(client)
    _rerank(monkeypatch, -1.5)
    a = _ask(client, PARTIAL)
    assert a["ranked_by"] == "rerank" and a["confidence"] < 0.5
    assert a["status"] == "WEAK_SUPPORT" and a["low_confidence"] is True


MIDDLE = "Where did Pell keep the brass compass tomorrow evening?"  # about two thirds of the terms


def test_mild_negative_logit_with_two_thirds_coverage_is_weak(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _load(client)
    _rerank(monkeypatch, -1.5)
    a = _ask(client, MIDDLE)
    assert 0.5 <= a["confidence"] < 0.75
    assert a["status"] == "WEAK_SUPPORT" and a["low_confidence"] is True


def test_logit_below_floor_is_weak_even_with_full_coverage(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _load(client)
    _rerank(monkeypatch, -3.5)
    a = _ask(client, FULL)
    assert a["confidence"] >= 0.5
    assert a["status"] == "WEAK_SUPPORT" and a["low_confidence"] is True


def test_positive_logit_is_supported_whatever_the_coverage(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _load(client)
    _rerank(monkeypatch, 2.0)
    a = _ask(client, PARTIAL)
    assert a["status"] == "SUPPORTED" and a["low_confidence"] is False


def test_non_rerank_path_still_uses_coverage_only(client: TestClient) -> None:
    _load(client)
    full, partial = _ask(client, FULL), _ask(client, PARTIAL)
    assert full["ranked_by"] == partial["ranked_by"] == "erie"
    assert full["status"] == "SUPPORTED" and partial["status"] == "WEAK_SUPPORT"


def test_no_shared_terms_is_no_support_with_empty_provenance(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _load(client)
    _rerank(monkeypatch, 5.0)
    a = _ask(client, "Zyxwv qplm?")
    assert a["status"] == "NO_SUPPORT" and a["provenance"] == [] and a["low_confidence"] is False