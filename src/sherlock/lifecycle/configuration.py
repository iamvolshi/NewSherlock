"""Configuration, profile, summary, and validation operations.

Part of the ``sherlock.lifecycle`` package; all public names are
re-exported from ``sherlock.lifecycle`` so existing imports keep working.
"""

from __future__ import annotations

from typing import Any

from sherlock.exceptions import (
    SherlockValidationError,
)
from sherlock.models import (
    SherlockApplication,
    SherlockConfiguration,
    SherlockIdentity,
    SherlockProfile,
    SherlockSummary,
    SherlockWorkspace,
)
from sherlock.validation import (
    compute_summary,
    validate_sherlock_application,
    validate_sherlock_profile,
)

from ._core import _finalize, _rebuild_application


def change_configuration(
    application: SherlockApplication,
    *,
    default_workspace: str | None = None,
    enabled_modules: tuple[str, ...] | None = None,
    enabled_specialists: tuple[str, ...] | None = None,
    default_strategy: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with updated configuration.

    Configuration is descriptive only — it never configures services.
    """
    if application is None:
        raise SherlockValidationError("Cannot configure None.")

    current = application.configuration
    resolved_default_workspace = (
        str(default_workspace).strip()
        if default_workspace is not None
        else current.default_workspace
    )
    if resolved_default_workspace and not any(
        workspace.workspace_id == resolved_default_workspace
        for workspace in application.workspaces
    ):
        raise SherlockValidationError(
            f"default_workspace {resolved_default_workspace!r} is not in "
            "this application."
        )

    configuration = SherlockConfiguration(
        default_workspace=resolved_default_workspace,
        enabled_modules=(
            tuple(enabled_modules)
            if enabled_modules is not None
            else current.enabled_modules
        ),
        enabled_specialists=(
            tuple(enabled_specialists)
            if enabled_specialists is not None
            else current.enabled_specialists
        ),
        default_strategy=(
            str(default_strategy).strip()
            if default_strategy is not None
            else current.default_strategy
        ),
        metadata=dict(metadata if metadata is not None else current.metadata),
    )

    return _finalize(_rebuild_application(application, configuration=configuration))


def update_profile(
    application: SherlockApplication,
    *,
    supported_capabilities: tuple[str, ...] | None = None,
    supported_objectives: tuple[str, ...] | None = None,
    supported_workflows: tuple[str, ...] | None = None,
) -> SherlockApplication:
    """Return a new :class:`SherlockApplication` with an updated profile.

    The profile references Capability, Objective, and Workflow ids only.
    """
    if application is None:
        raise SherlockValidationError("Cannot update a profile on None.")

    current = application.profile
    if current is None:
        raise SherlockValidationError("This application has no profile to update.")

    profile = SherlockProfile(
        profile_id=current.profile_id,
        supported_capabilities=(
            tuple(supported_capabilities)
            if supported_capabilities is not None
            else current.supported_capabilities
        ),
        supported_objectives=(
            tuple(supported_objectives)
            if supported_objectives is not None
            else current.supported_objectives
        ),
        supported_workflows=(
            tuple(supported_workflows)
            if supported_workflows is not None
            else current.supported_workflows
        ),
    )

    profile_result = validate_sherlock_profile(profile)
    if not profile_result.valid:
        raise SherlockValidationError(
            "; ".join(i.message for i in profile_result.issues)
        )

    return _finalize(_rebuild_application(application, profile=profile))


def derive_summary(application: SherlockApplication) -> SherlockSummary:
    """Derive the immutable :class:`SherlockSummary`.

    Summary is derived only.
    """
    if application is None:
        raise SherlockValidationError("Cannot derive a summary for None.")
    return compute_summary(application)


def validate(
    obj: (
        SherlockApplication
        | SherlockConfiguration
        | SherlockWorkspace
        | SherlockProfile
        | SherlockSummary
        | SherlockIdentity
        | None
    ),
) -> Any:
    """Validate a Sherlock object (convenience wrapper).

    Returns :class:`ValidationResult`.
    """
    from sherlock.validation import (
        ValidationIssue,
        ValidationResult,
    )

    if obj is None:
        return ValidationResult.fail(
            ValidationIssue(code="missing_object", message="Object must not be null.")
        )
    if isinstance(obj, SherlockApplication):
        return validate_sherlock_application(obj)
    if isinstance(obj, SherlockConfiguration):
        from sherlock.validation import validate_sherlock_configuration

        return validate_sherlock_configuration(obj)
    if isinstance(obj, SherlockWorkspace):
        from sherlock.validation import validate_sherlock_workspace

        return validate_sherlock_workspace(obj)
    if isinstance(obj, SherlockProfile):
        return validate_sherlock_profile(obj)
    if isinstance(obj, SherlockSummary):
        from sherlock.validation import validate_sherlock_summary

        return validate_sherlock_summary(obj)
    if isinstance(obj, SherlockIdentity):
        from sherlock.validation import validate_sherlock_identity

        return validate_sherlock_identity(obj)
    return ValidationResult.ok()
