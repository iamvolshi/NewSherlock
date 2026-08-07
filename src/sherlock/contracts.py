"""Sherlock-domain contracts.

Defines interfaces only — what the Sherlock application layer requires of any
registry/storage backend. No implementations.

Sherlock consumes the frozen ERIE Engine, Runtime, and Platform. It never
changes them.
"""

from __future__ import annotations

from abc import abstractmethod
from typing import Protocol, runtime_checkable

from sherlock.models import (
    SherlockApplication,
    SherlockIdentity,
    SherlockSummary,
)

__all__ = [
    "SherlockRepository",
    "SherlockIdentityProvider",
    "SherlockValidator",
    "create_application_for_name",
    "get_application",
    "upsert_application",
    "is_sherlock_id",
    "canonical_sherlock_id",
    "SherlockIdentity",
]


def is_sherlock_id(sid: str | None) -> bool:
    """True if ``sid`` looks like a Sherlock application id (``sherlock_``)."""
    return bool(sid) and isinstance(sid, str) and sid.startswith("sherlock_")


def canonical_sherlock_id(
    application_name: str,
    *,
    schema_version: int = 1,
) -> str:
    from sherlock.identity import canonical_sherlock_id as _cid

    return _cid(application_name, schema_version=schema_version)


def create_application_for_name(
    registry: "SherlockRepository",
    application_name: str,
) -> SherlockApplication:
    """Create a deterministic Sherlock application for a name."""
    return registry.create_application(application_name)


def get_application(
    repo: "SherlockRepository", application_id: str
) -> SherlockApplication | None:
    """Fetch an application by its deterministic ``sherlock_`` id."""
    if not is_sherlock_id(application_id):
        from sherlock.exceptions import SherlockValidationError

        raise SherlockValidationError(
            f"{application_id!r} is not a valid canonical Sherlock id."
        )
    return repo.get_application(application_id)


def upsert_application(
    repo: "SherlockRepository", application: SherlockApplication
) -> SherlockApplication:
    """Upsert an application (idempotent by deterministic canonical id)."""
    return repo.upsert_application(application)


@runtime_checkable
class SherlockRepository(Protocol):
    """Storage contract the Sherlock layer requires of any backend.

    All reads are by deterministic application id.
    """

    @abstractmethod
    def create_application(self, application_name: str) -> SherlockApplication:
        """Create a deterministic Sherlock application."""

    @abstractmethod
    def get_application(self, application_id: str) -> SherlockApplication | None:
        """Return the application with ``sherlock_`` id, or None."""

    @abstractmethod
    def upsert_application(
        self, application: SherlockApplication
    ) -> SherlockApplication:
        """Insert or replace ``application`` (idempotent by id)."""

    @abstractmethod
    def list_applications(self) -> tuple[SherlockApplication, ...]:
        """Return all registered applications."""

    @abstractmethod
    def derive_summary(self, application: SherlockApplication) -> SherlockSummary:
        """Derive the immutable application summary."""


@runtime_checkable
class SherlockValidator(Protocol):
    """Validation contract for Sherlock objects."""

    @abstractmethod
    def validate_application(self, application: SherlockApplication) -> bool:
        """Return True if the application passes validation."""


@runtime_checkable
class SherlockIdentityProvider(Protocol):
    """Deterministic, storage-agnostic identity for Sherlock applications."""

    @abstractmethod
    def canonical_sherlock_id(
        self,
        application_name: str,
        *,
        schema_version: int = 1,
    ) -> str:
        """Return the deterministic application id from the application name."""

    @abstractmethod
    def sherlock_identity(
        self,
        application_name: str,
        *,
        schema_version: int = 1,
    ) -> SherlockIdentity:
        """Return the deterministic identity bundle for an application."""
