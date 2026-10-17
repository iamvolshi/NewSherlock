"""Investigator-profile validation.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.models import (
    SherlockProfile,
)

from ._core import (
    ValidationIssue,
    ValidationResult,
    _is_capability_id,
    _is_objective_id,
    _is_workflow_id,
    _issue,
)


def validate_sherlock_profile(
    profile: SherlockProfile | None,
) -> ValidationResult:
    """Validate a :class:`SherlockProfile`: identity and references."""
    if profile is None:
        return ValidationResult.ok()

    issues: list[ValidationIssue] = []

    if not profile.profile_id or not str(profile.profile_id).strip():
        issues.append(
            _issue(
                "missing_profile_id",
                "profile_id must be non-empty.",
            )
        )

    for i, capability in enumerate(profile.supported_capabilities):
        if not _is_capability_id(capability):
            issues.append(
                _issue(
                    "invalid_capability_reference",
                    f"supported_capabilities[{i}] has an invalid reference "
                    f"{capability!r}.",
                )
            )

    for i, objective in enumerate(profile.supported_objectives):
        if not _is_objective_id(objective):
            issues.append(
                _issue(
                    "invalid_objective_reference",
                    f"supported_objectives[{i}] has an invalid reference "
                    f"{objective!r}.",
                )
            )

    for i, workflow in enumerate(profile.supported_workflows):
        if not _is_workflow_id(workflow):
            issues.append(
                _issue(
                    "invalid_workflow_reference",
                    f"supported_workflows[{i}] has an invalid reference {workflow!r}.",
                )
            )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
