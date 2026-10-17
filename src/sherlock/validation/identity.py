"""Application identity validation.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.identity import (
    canonical_sherlock_id as _canonical_sherlock_id,
)
from sherlock.models import (
    SherlockIdentity,
)

from ._core import ValidationIssue, ValidationResult, _issue


def validate_sherlock_identity(
    identity: SherlockIdentity | None,
) -> ValidationResult:
    """Validate a :class:`SherlockIdentity`."""
    if identity is None:
        return ValidationResult.fail(
            _issue("missing_identity", "SherlockIdentity must not be null.")
        )

    issues: list[ValidationIssue] = []

    from sherlock.identity import is_sherlock_id

    if not is_sherlock_id(identity.application_id):
        issues.append(
            _issue(
                "invalid_application_id",
                "application_id must be a 'sherlock_' id.",
            )
        )

    if not identity.application_name or not str(identity.application_name).strip():
        issues.append(
            _issue(
                "missing_application_name",
                "application_name must be non-empty.",
            )
        )

    if identity.application_name and str(identity.application_name).strip():
        expected = _canonical_sherlock_id(identity.application_name)
        if identity.application_id != expected:
            issues.append(
                _issue(
                    "application_id_mismatch",
                    f"application_id {identity.application_id!r} does not match "
                    f"deterministic id {expected!r}.",
                )
            )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
