"""Second-stage rerank for the Sherlock search service. Retrieval only.

The first stage (``search_index.search``, model-free) pulls candidates. This
module asks NVIDIA's hosted ``nemotron-3.5-rerank-8b`` to score each candidate
against the question, then keeps the real hits and cuts near misses.

Never breaks an answer: with no key, or on any transport / response error,
``rerank`` returns the first-stage order and says why in ``info``.

Env (no key is ever stored in code or files):
  NIM_API_KEY          bearer key (same variable the Curator judge uses)
  SHERLOCK_RERANK_MODEL  model id, default ``nvidia/nemotron-3.5-rerank-8b``
  SHERLOCK_RERANK_URL  full endpoint override
  NIM_BASE_URL         if set to a self-hosted NIM (not the hosted chat host),
                       the endpoint is ``<NIM_BASE_URL>/ranking``

Hosted endpoint (NVIDIA model page): each model has its own URL,
``https://ai.api.nvidia.com/v1/retrieval/<publisher>/<model>/reranking``;
the request body is ``{"model", "query": {"text"}, "passages": [{"text"}]}``
and the reply is ``{"rankings": [{"index", "logit"}]}``.

shortcut: logits are not calibrated. KEEP_MARGIN and LOW_LOGIT are set by eye;
tune them on a labelled set when one exists.
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any

__all__ = ["DEFAULT_MODEL", "KEEP_MARGIN", "FLOOR_LOGIT", "LOW_LOGIT", "post_json", "rerank"]

DEFAULT_MODEL = "nvidia/nemotron-3.5-rerank-8b"
HOSTED = "https://ai.api.nvidia.com/v1/retrieval/{model}/reranking"
HOSTED_CHAT_HOST = "integrate.api.nvidia.com"
KEEP_MARGIN = 1.0  # keep extra hits within this many logits of the best
LOW_LOGIT = 0.0  # best logit under this AND low term coverage: flagged low confidence
FLOOR_LOGIT = -3.0  # best logit under this: flagged low confidence whatever the coverage
TIMEOUT = 20


def post_json(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    """Default transport. Tests replace this module attribute with a stub."""
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (https URL from env/default)
        return json.loads(r.read().decode("utf-8"))


def _endpoint(model: str) -> str:
    url = os.environ.get("SHERLOCK_RERANK_URL", "").strip()
    if url:
        return url
    base = os.environ.get("NIM_BASE_URL", "").strip().rstrip("/")
    if base and HOSTED_CHAT_HOST not in base:
        return f"{base}/ranking"
    return HOSTED.format(model=model)


def rerank(query: str, candidates: list[dict[str, Any]]) -> tuple[list[tuple[float | None, dict[str, Any]]], dict[str, Any]]:
    """Return ``[(logit, candidate)]`` best first, plus an ``info`` dict.

    ``info`` = {"used": bool, "model": str, "error": str | None}. When not used,
    the order is the input order and every logit is None.
    """
    model = os.environ.get("SHERLOCK_RERANK_MODEL", "").strip() or DEFAULT_MODEL
    info: dict[str, Any] = {"used": False, "model": model, "error": None}
    fallback = [(None, c) for c in candidates]
    key = os.environ.get("NIM_API_KEY", "").strip()
    if not key:
        info["error"] = "no NIM_API_KEY: kept first-stage order"
        return fallback, info
    if not candidates:
        return fallback, info
    try:
        body = post_json(
            _endpoint(model),
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept": "application/json"},
            {
                "model": model,
                "query": {"text": query},
                "passages": [{"text": c["_full"][:2000]} for c in candidates],
                "truncate": "END",
            },
            TIMEOUT,
        )
        ranks = body["rankings"]
        scored = {int(r["index"]): float(r["logit"]) for r in ranks}
        if not scored or any(not 0 <= i < len(candidates) for i in scored):
            raise ValueError("rankings do not match the candidates")
    except Exception as exc:  # any failure falls back; never break the answer
        info["error"] = f"rerank failed ({type(exc).__name__}): kept first-stage order"
        return fallback, info
    info["used"] = True
    order = sorted(scored, key=lambda i: (-scored[i], i))
    return [(scored[i], candidates[i]) for i in order], info
