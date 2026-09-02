"""Sherlock-domain exception hierarchy.

Every exception chains to :class:`SherlockError` so callers can catch the
whole application domain with one ``except SherlockError``.
"""

from __future__ import annotations


class SherlockError(Exception):
    """Base exception for all Sherlock application errors."""


class SherlockValidationError(SherlockError):
    """Raised when a Sherlock object violates an application invariant."""


class DuplicateWorkspaceError(SherlockError):
    """Raised when a workspace name or id is already present."""


class UnknownWorkspaceError(SherlockError):
    """Raised when a workspace id cannot be resolved in the application."""


class DuplicateEvidenceError(SherlockError):
    """Raised when an evidence reference is registered more than once."""


class UnknownEvidenceError(SherlockError):
    """Raised when an evidence reference cannot be resolved in the store."""


class ReasoningUnavailableError(SherlockError):
    """Raised when the ERIE reasoning/retrieval service cannot complete.

    This is a service-state failure (backend unavailable, timed out, or the
    engine violated its contract), never an epistemic statement about the
    evidence. Callers must not collapse it into a "no support" result.
    """
