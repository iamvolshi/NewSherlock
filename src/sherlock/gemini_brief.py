"""SHERLOCK grounded Vertex Gemini case-brief helper.

This module generates a short operator-facing case brief from an already-validated
SHERLOCK report and manifest. It exists to satisfy XPRIZE Gemini compliance
without altering the evidence path.

Contract:

- Gemini is **never** the reasoning engine. ERIE remains responsible for
  evidence identity, retrieval, support validation, and provenance.
- The prompt is built from validated report + manifest inputs only.
- The helper returns a structured :class:`GeminiBriefResult`. It does not
  raise on a missing SDK, a Vertex failure, or an IAM error; the caller
  (the API endpoint) decides how to surface those states to the client.
- The helper never logs, prints, echoes, or persists credentials.

Runtime auth:

- Vertex AI is called through Application Default Credentials (ADC).
- On Cloud Run, ADC resolves to the attached runtime service account.
- No API key is required or used for the live Vertex path.

Env vars:

- ``GEMINI_MODEL``: model name. Defaults to ``gemini-3.7-flash``.
- ``GOOGLE_CLOUD_PROJECT`` / ``GCLOUD_PROJECT``: GCP project. Defaults to
  ``sherlock-fire``.
- ``GOOGLE_CLOUD_LOCATION``: Vertex AI location. Defaults to ``global``.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

try:
    from google import genai
except ImportError:  # pragma: no cover - exercised by monkeypatch in tests.
    genai = None  # type: ignore[assignment]

_LOGGER = logging.getLogger("sherlock.gemini_brief")

_DEFAULT_MODEL = "gemini-3.7-flash"
_DEFAULT_PROJECT = "sherlock-fire"
_DEFAULT_LOCATION = "global"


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


def get_gemini_model() -> str:
    """Return the configured Gemini model name."""
    return (os.environ.get("GEMINI_MODEL") or _DEFAULT_MODEL).strip() or _DEFAULT_MODEL


def get_google_cloud_project() -> str:
    """Return the Vertex AI project for runtime-authenticated calls."""
    return (
        os.environ.get("GOOGLE_CLOUD_PROJECT")
        or os.environ.get("GCLOUD_PROJECT")
        or _DEFAULT_PROJECT
    ).strip() or _DEFAULT_PROJECT


def get_google_cloud_location() -> str:
    """Return the Vertex AI location for runtime-authenticated calls."""
    return (os.environ.get("GOOGLE_CLOUD_LOCATION") or _DEFAULT_LOCATION).strip() or _DEFAULT_LOCATION


def gemini_available() -> bool:
    """Return True iff the Vertex Gemini SDK is importable.

    Vertex uses ADC/runtime identity. A Gemini API key is neither required nor
    consulted, so readiness must not depend on ``GEMINI_API_KEY``.
    """
    return genai is not None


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


def _extract_vertex_text(response: object) -> str:
    """Extract text from a Google Gen AI Vertex response."""
    text = getattr(response, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()

    candidates = getattr(response, "candidates", None)
    if not isinstance(candidates, list) or not candidates:
        return ""
    first = candidates[0]
    content = getattr(first, "content", None)
    parts = getattr(content, "parts", None)
    if not isinstance(parts, list):
        return ""
    texts: list[str] = []
    for part in parts:
        part_text = getattr(part, "text", None)
        if isinstance(part_text, str) and part_text.strip():
            texts.append(part_text.strip())
    return "\n".join(texts).strip()


def _vertex_error(exc: Exception) -> str:
    """Return a compact, gate-visible Vertex error string."""
    kind = type(exc).__name__
    message = str(exc).strip().replace("\n", " ")[:200]
    if not message:
        return f"GEMINI_VERTEX_ERROR: {kind}"
    return f"GEMINI_VERTEX_ERROR: {kind}: {message}"


def generate_gemini_brief(
    case_id: str,
    report_markdown: str,
    manifest_summary: str,
    *,
    api_key: str | None = None,
    model: str | None = None,
    session: Any | None = None,
) -> GeminiBriefResult:
    """Call Vertex Gemini and return a structured :class:`GeminiBriefResult`.

    Never raises. Returns a structured error result on any failure path so the
    HTTP layer can surface the exact state to the client without crashing.

    ``api_key`` and ``session`` are accepted only for backward-compatible test
    call sites. The live implementation intentionally ignores both because
    Vertex is authenticated by ADC/runtime identity.
    """
    del api_key, session

    effective_model = (model or get_gemini_model()).strip() or _DEFAULT_MODEL
    project = get_google_cloud_project()
    location = get_google_cloud_location()
    grounding: dict[str, object] = {
        "case_id": case_id,
        "source": "validated_case_report",
        "manifest_bound": True,
        "api": "aiplatform.googleapis.com",
        "auth": "adc",
        "project": project,
        "location": location,
    }

    if genai is None:
        return GeminiBriefResult(
            ok=False,
            provider="gemini",
            model=effective_model,
            grounding=grounding,
            error="GEMINI_VERTEX_NOT_CONFIGURED",
        )

    prompt = build_grounded_brief_prompt(case_id, report_markdown, manifest_summary)

    try:
        client = genai.Client(vertexai=True, project=project, location=location)
        response = client.models.generate_content(
            model=effective_model,
            contents=prompt,
            config={
                "temperature": 0.2,
                "max_output_tokens": 512,
            },
        )
    except Exception as exc:  # noqa: BLE001 - boundary must never crash callers.
        _LOGGER.info("gemini brief vertex failure for case %s", case_id)
        return GeminiBriefResult(
            ok=False,
            provider="gemini",
            model=effective_model,
            grounding=grounding,
            error=_vertex_error(exc),
        )

    brief = _extract_vertex_text(response)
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


def build_manifest_summary(manifest: Iterable[Any]) -> str:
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
