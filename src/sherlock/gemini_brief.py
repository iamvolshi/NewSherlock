"""SHERLOCK grounded Gemini case-brief helper.

This module generates a short operator-facing case brief from an already-validated
SHERLOCK report and manifest. It exists to satisfy XPRIZE Gemini API compliance
without altering the evidence path.

Contract:

- Gemini is **never** the reasoning engine. ERIE remains responsible for
  evidence identity, retrieval, support validation, and provenance.
- The prompt is built from validated report + manifest inputs only.
- The helper returns a structured :class:`GeminiBriefResult`. It does not
  raise on a missing API key, a network failure, or an API error; the caller
  (the API endpoint) decides how to surface those states to the client.
- The helper never logs, prints, echoes, or persists the API key.

Env vars:

- ``GEMINI_API_KEY``: required for live calls. When unset, the helper returns
  a ``GEMINI_NOT_CONFIGURED`` result.
- ``GEMINI_MODEL``: model name. Defaults to ``gemini-3.7-flash`` to match the
  OCME-118 / OCME-118A contract.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

import requests

_LOGGER = logging.getLogger("sherlock.gemini_brief")

_DEFAULT_MODEL = "gemini-3.7-flash"
_GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)


@dataclass(frozen=True)
class GeminiBriefResult:
    """Structured result of a Gemini brief call.

    The API endpoint serializes this verbatim. ``ok`` is the only field the
    client uses to decide success.
    """

    ok: bool
    provider: str = "gemini"
    model: str = _DEFAULT_MODEL
    brief: str = ""
    grounding: dict[str, object] = field(default_factory=dict)
    error: str | None = None


def gemini_available() -> bool:
    """Return True iff a Gemini API key is present in the environment."""
    return bool((os.environ.get("GEMINI_API_KEY") or "").strip())


def get_gemini_model() -> str:
    """Return the configured Gemini model name."""
    return (os.environ.get("GEMINI_MODEL") or _DEFAULT_MODEL).strip() or _DEFAULT_MODEL


def build_grounded_brief_prompt(
    case_id: str,
    report_markdown: str,
    manifest_summary: str,
) -> str:
    """Build the grounded-brief prompt for Gemini.

    The prompt embeds the case id, the deterministic case-report Markdown, and
    a one-line manifest summary, and enforces hard rules: no new facts, no
    inference beyond the report, no invented evidence IDs, omit unsupported
    claims, return 3-5 bullets maximum.
    """
    return (
        "You are generating a concise operator brief from a validated SHERLOCK case report.\n"
        "\n"
        "Use ONLY the provided report and manifest summary.\n"
        "\n"
        "Hard rules:\n"
        "- Do not introduce new facts.\n"
        "- Do not infer beyond the report.\n"
        "- Do not add evidence IDs that are not present in the report.\n"
        "- If the report does not support a claim, omit it.\n"
        "- Return 3 to 5 bullets maximum.\n"
        "- Each bullet must be one sentence.\n"
        "- Do not include the case id, evidence count, or manifest summary in the bullets.\n"
        "- Do not hedge. State what the report supports.\n"
        "\n"
        f"case_id: {case_id}\n"
        "\n"
        "manifest_summary:\n"
        f"{manifest_summary}\n"
        "\n"
        "report_markdown:\n"
        f"{report_markdown}\n"
        "\n"
        "Return only the bullets, one per line, no headings.\n"
    )


def _parse_brief(payload: object) -> str:
    """Extract the brief text from a Gemini generateContent response payload.

    The response shape is::

        {
          "candidates": [
            {"content": {"parts": [{"text": "..."}]}}
          ]
        }
    """
    if not isinstance(payload, dict):
        return ""
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return ""
    first = candidates[0]
    if not isinstance(first, dict):
        return ""
    content = first.get("content")
    if not isinstance(content, dict):
        return ""
    parts = content.get("parts")
    if not isinstance(parts, list):
        return ""
    texts: list[str] = []
    for part in parts:
        if isinstance(part, dict):
            text = part.get("text")
            if isinstance(text, str) and text.strip():
                texts.append(text)
    return "\n".join(texts).strip()


def generate_gemini_brief(
    case_id: str,
    report_markdown: str,
    manifest_summary: str,
    *,
    api_key: str | None = None,
    model: str | None = None,
    session: requests.Session | None = None,
) -> GeminiBriefResult:
    """Call Gemini and return a structured :class:`GeminiBriefResult`.

    Never raises. Returns a structured error result on any failure path so the
    HTTP layer can surface the exact state to the client without crashing.
    """
    effective_model = (model or get_gemini_model()).strip() or _DEFAULT_MODEL
    grounding: dict[str, object] = {
        "case_id": case_id,
        "source": "validated_case_report",
        "manifest_bound": True,
    }

    key = (api_key if api_key is not None else os.environ.get("GEMINI_API_KEY")) or ""
    key = key.strip()
    if not key:
        return GeminiBriefResult(
            ok=False,
            provider="gemini",
            model=effective_model,
            grounding=grounding,
            error="GEMINI_NOT_CONFIGURED",
        )

    prompt = build_grounded_brief_prompt(case_id, report_markdown, manifest_summary)
    url = _GEMINI_ENDPOINT.format(model=effective_model)
    headers = {
        "x-goog-api-key": key,
        "Content-Type": "application/json",
    }
    body = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt}],
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 512,
        },
    }

    http = session or requests
    try:
        response = http.post(url, headers=headers, json=body, timeout=30)
    except requests.RequestException as exc:
        _LOGGER.info("gemini brief transport failure for case %s", case_id)
        return GeminiBriefResult(
            ok=False,
            provider="gemini",
            model=effective_model,
            grounding=grounding,
            error=f"GEMINI_TRANSPORT_ERROR: {type(exc).__name__}",
        )

    if response.status_code >= 400:
        _LOGGER.info(
            "gemini brief http %s for case %s",
            response.status_code,
            case_id,
        )
        detail = ""
        try:
            body = response.json()
            err = body.get("error") if isinstance(body, dict) else None
            if isinstance(err, dict):
                status = str(err.get("status") or "")
                message = str(err.get("message") or "")
                detail = f"{status}: {message}"[:200]
        except ValueError:
            detail = ""
        return GeminiBriefResult(
            ok=False,
            provider="gemini",
            model=effective_model,
            grounding=grounding,
            error=(
                f"GEMINI_HTTP_{response.status_code} ({detail})"
                if detail
                else f"GEMINI_HTTP_{response.status_code}"
            ),
        )

    try:
        payload = response.json()
    except ValueError:
        return GeminiBriefResult(
            ok=False,
            provider="gemini",
            model=effective_model,
            grounding=grounding,
            error="GEMINI_INVALID_JSON",
        )

    brief = _parse_brief(payload)
    if not brief:
        return GeminiBriefResult(
            ok=False,
            provider="gemini",
            model=effective_model,
            grounding=grounding,
            error="GEMINI_EMPTY_RESPONSE",
        )

    return GeminiBriefResult(
        ok=True,
        provider="gemini",
        model=effective_model,
        brief=brief,
        grounding=grounding,
    )


def build_manifest_summary(manifest) -> str:
    """Build a one-line manifest summary for the grounded prompt.

    Accepts any iterable of objects with ``evidence_id``, ``available``, and
    ``registered`` attributes (matches :class:`ManifestEntry`).
    """
    total = 0
    available = 0
    registered = 0
    for entry in manifest:
        total += 1
        if getattr(entry, "available", False):
            available += 1
        if getattr(entry, "registered", False):
            registered += 1
    return (
        f"evidence_count={total} available={available} registered={registered}"
    )
