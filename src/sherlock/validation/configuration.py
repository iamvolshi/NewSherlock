"""Configuration validation.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.models import (
    SherlockConfiguration,
)

from ._core import (
    ValidationIssue,
    ValidationResult,
    _is_specialist_id,
    _is_strategy_id,
    _issue,
)


def validate_sherlock_configuration(
    configuration: SherlockConfiguration | None,
) -> ValidationResult:
    """Validate a :class:`SherlockConfiguration`: refs and uniqueness."""
    if configuration is None:
        return ValidationResult.fail(
            _issue("missing_configuration", "SherlockConfiguration must not be null.")
        )

    issues: list[ValidationIssue] = []

    if (
        configuration.default_workspace
        and not configuration.default_workspace.startswith("workspace_")
    ):
        issues.append(
            _issue(
                "invalid_default_workspace",
                "default_workspace must be a 'workspace_' id.",
            )
        )

    seen_modules: set[str] = set()
    for i, module in enumerate(configuration.enabled_modules):
        if not module or not str(module).strip():
            issues.append(
                _issue(
                    "invalid_enabled_module",
                    f"enabled_modules[{i}] must be non-empty.",
                )
            )
        if module in seen_modules:
            issues.append(
                _issue(
                    "duplicate_enabled_module",
                    f"enabled_modules contains duplicate {module!r}.",
                )
            )
        seen_modules.add(module)

    seen_specialists: set[str] = set()
    for i, specialist in enumerate(configuration.enabled_specialists):
        if not _is_specialist_id(specialist):
            issues.append(
                _issue(
                    "invalid_enabled_specialist",
                    f"enabled_specialists[{i}] must be a 'specialist_' id.",
                )
            )
        if specialist in seen_specialists:
            issues.append(
                _issue(
                    "duplicate_enabled_specialist",
                    f"enabled_specialists contains duplicate {specialist!r}.",
                )
            )
        seen_specialists.add(specialist)

    if configuration.default_strategy and not _is_strategy_id(
        configuration.default_strategy
    ):
        issues.append(
            _issue(
                "invalid_default_strategy",
                "default_strategy must be a 'strategy_' id.",
            )
        )

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
