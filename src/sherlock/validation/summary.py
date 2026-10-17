"""Summary computation and validation.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.models import (
    SherlockApplication,
    SherlockSummary,
)

from ._core import ValidationIssue, ValidationResult, _issue


def compute_summary(application: SherlockApplication) -> SherlockSummary:
    """Derive the application summary deterministically."""
    investigation_count = sum(
        len(workspace.investigation_ids) for workspace in application.workspaces
    )
    active_session_count = sum(
        1 for workspace in application.workspaces if workspace.active_session_id
    )
    return SherlockSummary(
        application_id=application.application_id,
        workspace_count=len(application.workspaces),
        investigation_count=investigation_count,
        active_session_count=active_session_count,
        enabled_module_count=len(application.configuration.enabled_modules),
    )


def validate_sherlock_summary(
    summary: SherlockSummary | None,
) -> ValidationResult:
    """Validate a :class:`SherlockSummary`: derived counts."""
    if summary is None:
        return ValidationResult.ok()

    issues: list[ValidationIssue] = []

    for name in (
        "workspace_count",
        "investigation_count",
        "active_session_count",
        "enabled_module_count",
    ):
        val = getattr(summary, name)
        if val < 0:
            issues.append(
                _issue(
                    "negative_count",
                    f"SherlockSummary.{name} must be non-negative.",
                )
            )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
