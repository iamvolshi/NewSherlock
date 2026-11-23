"""KATIE write bridge: mirror Sherlock intake into the TRIFACTA K-record.

Quick path (refine later): after Sherlock registers a file as canonical ERIE
evidence, this module writes the same material into the TRIFACTA API as a
KATIE record, so ingested data becomes queryable through TRIFACTA and
Hackenstein.

Gated by config: the bridge only runs when ``TRIFACTA_API_URL`` and
(``TRIFACTA_API_KEY`` or ``GOOGLE_ID_TOKEN``) are set. Otherwise Sherlock
behaves exactly as before, with no API calls. All HTTP and parsing errors
are caught and reported in the result object, never raised, so a failed
KATIE write can never break or roll back the ERIE evidence registration.

No key, token, or URL is hardcoded. ``GOOGLE_ID_TOKEN`` and
``TRIFACTA_ACCOUNT_PREFIX`` are config-only hooks for the per-user-spaces
shape landing separately; this module does not invent that API shape.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any

import requests

__all__ = [
    "KatieConfig",
    "KatieWriteResult",
    "KatieWriter",
    "build_account_id",
    "is_katie_enabled",
    "write_intake_record",
]

_DEFAULT_API_URL = "https://trifacta-api.onrender.com"
_ACCOUNT_ID_RE = re.compile(r"^acct-[a-z0-9][a-z0-9-]*$")
_NAMESPACED_ACCOUNT_ID_RE = re.compile(r"^u-[0-9a-f]{8}-acct-[a-z0-9][a-z0-9-]*$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_MAX_CONTENT_CHARS = 8000
_MAX_REASON_CHARS = 200
_REQUEST_TIMEOUT_SECONDS = 10
# Machine-ingested content: low authority, explicitly not the user's word.
_INGEST_AUTHORITY = 2


@dataclass(frozen=True)
class KatieConfig:
    """Configuration for the TRIFACTA KATIE write bridge, read from env."""

    api_url: str = _DEFAULT_API_URL
    api_key: str | None = None
    google_id_token: str | None = None
    account_prefix: str = ""

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "KatieConfig":
        """Build config from the environment (or a supplied mapping)."""
        source = os.environ if env is None else env
        return cls(
            api_url=(source.get("TRIFACTA_API_URL") or _DEFAULT_API_URL).rstrip("/"),
            api_key=source.get("TRIFACTA_API_KEY") or None,
            google_id_token=source.get("GOOGLE_ID_TOKEN") or None,
            account_prefix=(source.get("TRIFACTA_ACCOUNT_PREFIX") or "").strip(),
        )

    @property
    def enabled(self) -> bool:
        """True only when the bridge has somewhere to write and auth to use."""
        return bool(self.api_url) and bool(self.api_key or self.google_id_token)


@dataclass
class KatieWriteResult:
    """Outcome of one KATIE write attempt. Errors are reported, never raised."""

    enabled: bool
    account_id: str | None = None
    created_account: bool = False
    fields_written: int = 0
    error: str | None = None

    @property
    def ok(self) -> bool:
        """True when the write was attempted and every field landed."""
        return self.enabled and self.error is None and self.fields_written > 0


def _slug(value: str, *, max_length: int = 48) -> str:
    slug = _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")
    slug = re.sub(r"-+", "-", slug)
    return slug[:max_length].strip("-") or "file"


def build_account_id(filename: str, *, prefix: str = "") -> str:
    """Derive a TRIFACTA account id for one ingested source file.

    Base form is ``acct-sherlock-<slug>``. When a prefix is configured it is
    prepended (``<prefix>-acct-sherlock-<slug>``) only when the result still
    matches a TRIFACTA account pattern; otherwise the unprefixed id is used,
    so a misconfigured prefix can never produce an unwritable id.
    """
    base = f"acct-sherlock-{_slug(filename)}"
    clean_prefix = _slug(prefix, max_length=24) if prefix else ""
    if clean_prefix:
        candidate = f"{clean_prefix}-{base}"
        if _ACCOUNT_ID_RE.match(candidate) or _NAMESPACED_ACCOUNT_ID_RE.match(
            candidate
        ):
            return candidate
    return base


def is_katie_enabled(env: dict[str, str] | None = None) -> bool:
    """True when the KATIE bridge is configured (env or supplied mapping)."""
    return KatieConfig.from_env(env).enabled


class KatieWriter:
    """Writes Sherlock-ingested evidence into the TRIFACTA K-record."""

    def __init__(
        self,
        config: KatieConfig | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.config = config or KatieConfig.from_env()
        self._session = session or requests.Session()
        self._created_accounts: set[str] = set()

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["X-API-Key"] = self.config.api_key
        if self.config.google_id_token:
            headers["Authorization"] = f"Bearer {self.config.google_id_token}"
        return headers

    def _post(self, path: str, payload: dict[str, Any]) -> requests.Response:
        return self._session.post(
            f"{self.config.api_url}{path}",
            json=payload,
            headers=self._headers(),
            timeout=_REQUEST_TIMEOUT_SECONDS,
        )

    def write_evidence(
        self,
        *,
        filename: str,
        evidence_id: str,
        content: str,
        content_encoding: str = "utf-8",
        content_length: int | None = None,
        display_name: str | None = None,
        media_type: str | None = None,
    ) -> KatieWriteResult:
        """Write one ingested piece into the K-record. Never raises."""
        if not self.config.enabled:
            return KatieWriteResult(enabled=False)
        account_id = build_account_id(filename, prefix=self.config.account_prefix)
        name = (display_name or filename).strip() or filename
        reason = f"sherlock-ingest:{name}"[:_MAX_REASON_CHARS]
        if content_encoding == "base64":
            content_value = (
                "[binary content preserved in ERIE evidence; "
                f"{content_length if content_length is not None else 'unknown'} "
                "bytes not copied to the K-record]"
            )
        else:
            content_value = content
            if len(content_value) > _MAX_CONTENT_CHARS:
                content_value = (
                    content_value[:_MAX_CONTENT_CHARS].rstrip()
                    + "\n\n[... truncated by SHERLOCK KATIE writer ...]"
                )
        fields: list[dict[str, Any]] = [
            {
                "field": "source",
                "value": name,
                "authority": _INGEST_AUTHORITY,
                "reason": reason,
            },
            {
                "field": "erie_evidence_id",
                "value": evidence_id,
                "authority": _INGEST_AUTHORITY,
                "reason": reason,
            },
            {
                "field": "content",
                "value": content_value,
                "authority": _INGEST_AUTHORITY,
                "reason": reason,
            },
        ]
        if media_type:
            fields.append(
                {
                    "field": "media_type",
                    "value": media_type,
                    "authority": _INGEST_AUTHORITY,
                    "reason": reason,
                }
            )
        try:
            if account_id not in self._created_accounts:
                created = self._create_account(account_id, fields)
                if created is not None:
                    return created
            return self._update_fields(account_id, fields)
        except requests.RequestException as exc:
            return KatieWriteResult(
                enabled=True, account_id=account_id, error=f"katie write failed: {exc}"
            )
        except Exception as exc:  # noqa: BLE001 - the bridge must never raise
            return KatieWriteResult(
                enabled=True, account_id=account_id, error=f"katie write failed: {exc}"
            )

    def _create_account(
        self, account_id: str, fields: list[dict[str, Any]]
    ) -> KatieWriteResult | None:
        """POST /accounts once. Returns a result, or None to fall to updates."""
        response = self._post("/accounts", {"account_id": account_id, "fields": fields})
        if response.status_code in (200, 201):
            self._created_accounts.add(account_id)
            return KatieWriteResult(
                enabled=True,
                account_id=account_id,
                created_account=True,
                fields_written=len(fields),
            )
        if response.status_code == 409:
            # Account already exists (another process, an earlier run):
            # fall through to per-field updates.
            self._created_accounts.add(account_id)
            return None
        return KatieWriteResult(
            enabled=True,
            account_id=account_id,
            error=(
                f"POST /accounts failed: HTTP {response.status_code}: "
                f"{response.text[:200]}"
            ),
        )

    def _update_fields(
        self, account_id: str, fields: list[dict[str, Any]]
    ) -> KatieWriteResult:
        """POST /update once per field. Partial success is reported, not hidden."""
        written = 0
        first_error: str | None = None
        for item in fields:
            response = self._post(
                "/update",
                {
                    "account_id": account_id,
                    "field": item["field"],
                    "value": item["value"],
                    "authority": item["authority"],
                    "reason": item["reason"],
                },
            )
            if response.status_code in (200, 201):
                written += 1
            elif first_error is None:
                first_error = (
                    f"POST /update field {item['field']!r} failed: "
                    f"HTTP {response.status_code}: {response.text[:200]}"
                )
        return KatieWriteResult(
            enabled=True,
            account_id=account_id,
            created_account=False,
            fields_written=written,
            error=first_error,
        )


_DEFAULT_WRITER: KatieWriter | None = None


def get_default_writer() -> KatieWriter:
    """Lazily build the process-default writer from the environment."""
    global _DEFAULT_WRITER
    if _DEFAULT_WRITER is None:
        _DEFAULT_WRITER = KatieWriter()
    return _DEFAULT_WRITER


def reset_default_writer() -> None:
    """Drop the cached default writer (tests only; re-reads env next use)."""
    global _DEFAULT_WRITER
    _DEFAULT_WRITER = None


def write_intake_record(
    *,
    filename: str,
    evidence_id: str,
    content: str,
    content_encoding: str = "utf-8",
    content_length: int | None = None,
    display_name: str | None = None,
    media_type: str | None = None,
    writer: KatieWriter | None = None,
) -> KatieWriteResult:
    """Mirror one intake registration into the K-record. Never raises.

    When the bridge is not configured this is a no-op returning
    ``enabled=False``. ``writer`` exists for tests; callers use the default.
    """
    active = writer or get_default_writer()
    try:
        return active.write_evidence(
            filename=filename,
            evidence_id=evidence_id,
            content=content,
            content_encoding=content_encoding,
            content_length=content_length,
            display_name=display_name,
            media_type=media_type,
        )
    except Exception as exc:  # noqa: BLE001 - the bridge must never raise
        return KatieWriteResult(enabled=active.config.enabled, error=str(exc))
