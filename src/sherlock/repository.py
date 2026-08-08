"""Durable Sherlock repository for Sherlock-owned application state.

A concrete local durable implementation of the ``SherlockRepository`` port,
backed by a deterministic, versioned, inspectable JSON file. It persists
Sherlock-owned application state only — never ERIE ``Evidence``, never ERIE
domain objects.

In addition to the repository port operations, the concrete implementation
stores a small ERIE-recovery envelope (the deterministic ERIE identities needed
to reconnect investigation/session context across restart). The two persistence
responsibilities remain separate: this repository owns Sherlock state, and
ERIE's ``FileEvidenceStore`` owns ERIE evidence.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from sherlock.exceptions import SherlockValidationError
from sherlock.identity import (
    canonical_sherlock_id as _canonical_sherlock_id,
)
from sherlock.models import (
    SherlockApplication,
    SherlockSummary,
)
from sherlock.serialization import (
    application_from_dict as _application_from_dict,
)
from sherlock.serialization import (
    application_to_dict as _application_to_dict,
)
from sherlock.validation import compute_summary as _compute_summary

__all__ = [
    "FORMAT_NAME",
    "SCHEMA_VERSION",
    "FileSherlockRepository",
    "SherlockRepositoryError",
]

FORMAT_NAME = "sherlock.repository"
SCHEMA_VERSION = 1


class SherlockRepositoryError(Exception):
    """Raised when Sherlock persistence data is invalid or corrupt."""


class FileSherlockRepository:
    """A durable Sherlock repository backed by a single JSON file.

    Applications are keyed by their deterministic ``sherlock_`` application id.
    The file is rewritten atomically (temporary file + atomic replace) on every
    mutation.
    """

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._records: dict[str, dict[str, Any]] = {}
        if self._path.exists():
            self._load()

    # -- SherlockRepository port -------------------------------------------

    def create_application(self, application_name: str) -> SherlockApplication:
        """Create a deterministic unbound application record.

        The bound application (referencing an ERIE Platform/Host/Runtime) is
        created through the Sherlock lifecycle and persisted via
        :meth:`upsert_application`.
        """
        normalized = str(application_name).strip()
        if not normalized:
            raise SherlockValidationError("An application name is required.")
        application = SherlockApplication(
            application_id=_canonical_sherlock_id(normalized),
            application_name=normalized,
            platform_id="",
            host_id="",
            runtime_id="",
        )
        self.upsert_application(application)
        return application

    def get_application(self, application_id: str) -> SherlockApplication | None:
        """Return the persisted application with ``sherlock_`` id, or None."""
        record = self._records.get(application_id)
        if record is None:
            return None
        try:
            return _application_from_dict(record["application"])
        except (KeyError, TypeError, ValueError) as exc:
            raise SherlockRepositoryError(
                f"persisted application {application_id!r} is invalid: {exc}"
            ) from None

    def upsert_application(
        self, application: SherlockApplication
    ) -> SherlockApplication:
        """Insert or replace ``application`` (idempotent by id)."""
        existing = self._records.get(application.application_id, {})
        self._records[application.application_id] = {
            "application": _application_to_dict(application),
            "recovery": dict(existing.get("recovery", {})),
        }
        self._persist()
        return application

    def list_applications(self) -> tuple[SherlockApplication, ...]:
        """Return all persisted applications, sorted by application id."""
        applications: list[SherlockApplication] = []
        for application_id in sorted(self._records):
            application = self.get_application(application_id)
            if application is not None:
                applications.append(application)
        return tuple(applications)

    def derive_summary(self, application: SherlockApplication) -> SherlockSummary:
        """Derive the immutable application summary."""
        return _compute_summary(application)

    # -- ERIE recovery envelope (concrete extension) -----------------------

    def store_recovery(
        self, application_id: str, recovery: dict[str, Any]
    ) -> None:
        """Store the ERIE recovery envelope for an application."""
        if application_id not in self._records:
            raise SherlockRepositoryError(
                f"application {application_id!r} is not persisted."
            )
        self._records[application_id]["recovery"] = dict(recovery)
        self._persist()

    def get_recovery(self, application_id: str) -> dict[str, Any] | None:
        """Return the ERIE recovery envelope for an application, or None."""
        record = self._records.get(application_id)
        if record is None:
            return None
        return dict(record.get("recovery", {}))

    # -- persistence --------------------------------------------------------

    def _persist(self) -> None:
        payload: dict[str, Any] = {
            "format": FORMAT_NAME,
            "schema_version": SCHEMA_VERSION,
            "applications": self._records,
        }
        text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
        temporary = self._path.with_name(self._path.name + ".tmp")
        try:
            temporary.write_text(text, encoding="utf-8")
            os.replace(temporary, self._path)
        except OSError as exc:
            raise SherlockRepositoryError(
                f"cannot persist Sherlock repository {self._path}: {exc}"
            ) from None

    def _load(self) -> None:
        try:
            raw = self._path.read_text(encoding="utf-8")
        except OSError as exc:
            raise SherlockRepositoryError(
                f"cannot read Sherlock repository {self._path}: {exc}"
            ) from None
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise SherlockRepositoryError(
                f"Sherlock repository {self._path} is malformed: {exc}"
            ) from None

        if not isinstance(data, dict) or data.get("format") != FORMAT_NAME:
            raise SherlockRepositoryError(
                f"Sherlock repository {self._path} has an unsupported format."
            )
        version = data.get("schema_version")
        if version != SCHEMA_VERSION:
            raise SherlockRepositoryError(
                f"Sherlock repository {self._path} has unsupported schema version "
                f"{version!r}; expected {SCHEMA_VERSION}."
            )
        applications = data.get("applications")
        if not isinstance(applications, dict):
            raise SherlockRepositoryError(
                "Sherlock repository applications must be an object."
            )
        records: dict[str, dict[str, Any]] = {}
        for application_id, record in applications.items():
            if not isinstance(record, dict) or not isinstance(
                record.get("application"), dict
            ):
                raise SherlockRepositoryError(
                    f"persisted application {application_id!r} is invalid."
                )
            records[application_id] = {
                "application": dict(record["application"]),
                "recovery": dict(record.get("recovery", {})),
            }
        self._records = records
