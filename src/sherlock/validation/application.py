"""Top-level application validation (delegates to section validators).

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from sherlock.identity import (
    canonical_profile_id as _canonical_profile_id,
)
from sherlock.identity import (
    canonical_sherlock_id as _canonical_sherlock_id,
)
from sherlock.identity import (
    canonical_workspace_id as _canonical_workspace_id,
)
from sherlock.models import (
    SherlockApplication,
)

from ._core import (
    ValidationIssue,
    ValidationResult,
    _is_host_id,
    _is_platform_id,
    _is_runtime_id,
    _issue,
)
from .configuration import validate_sherlock_configuration
from .profile import validate_sherlock_profile
from .summary import compute_summary, validate_sherlock_summary
from .workspace import validate_sherlock_workspace


def validate_sherlock_application(
    application: SherlockApplication | None,
) -> ValidationResult:
    """Validate a :class:`SherlockApplication`.

    Checks deterministic identity, unique workspaces, valid platform/host/
    runtime references, workspace integrity, profile consistency, and summary
    consistency.
    """
    if application is None:
        return ValidationResult.fail(
            _issue("missing_application", "SherlockApplication must not be null.")
        )

    issues: list[ValidationIssue] = []

    if not application.application_id or not application.application_id.startswith(
        "sherlock_"
    ):
        issues.append(
            _issue(
                "invalid_application_id",
                "application_id must be a 'sherlock_' id.",
            )
        )

    if (
        not application.application_name
        or not str(application.application_name).strip()
    ):
        issues.append(
            _issue(
                "missing_application_name",
                "application_name must be non-empty.",
            )
        )

    if application.application_name and str(application.application_name).strip():
        expected = _canonical_sherlock_id(application.application_name)
        if application.application_id != expected:
            issues.append(
                _issue(
                    "application_id_mismatch",
                    f"application_id {application.application_id!r} does not "
                    f"match deterministic id {expected!r}.",
                )
            )

    if not _is_platform_id(application.platform_id):
        issues.append(
            _issue(
                "invalid_platform_reference",
                "platform_id must be a 'platform_' id.",
            )
        )

    if not _is_host_id(application.host_id):
        issues.append(
            _issue(
                "invalid_host_reference",
                "host_id must be a 'host_' id.",
            )
        )

    if not _is_runtime_id(application.runtime_id):
        issues.append(
            _issue(
                "invalid_runtime_reference",
                "runtime_id must be an 'application_runtime_' id.",
            )
        )

    config_result = validate_sherlock_configuration(application.configuration)
    for issue in config_result.issues:
        issues.append(issue)

    workspace_ids: set[str] = set()
    workspace_names: set[str] = set()
    for workspace in application.workspaces:
        workspace_result = validate_sherlock_workspace(workspace)
        for issue in workspace_result.issues:
            issues.append(issue)

        expected_workspace_id = _canonical_workspace_id(
            workspace.workspace_name, application.application_id
        )
        if workspace.workspace_id != expected_workspace_id:
            issues.append(
                _issue(
                    "workspace_id_mismatch",
                    f"workspace {workspace.workspace_name!r} has an incorrect "
                    f"workspace_id {workspace.workspace_id!r}.",
                )
            )

        if workspace.workspace_id in workspace_ids:
            issues.append(
                _issue(
                    "duplicate_workspace",
                    f"duplicate workspace {workspace.workspace_id!r}.",
                )
            )
        workspace_ids.add(workspace.workspace_id)

        if workspace.workspace_name in workspace_names:
            issues.append(
                _issue(
                    "duplicate_workspace_name",
                    f"workspace name {workspace.workspace_name!r} is used more "
                    "than once.",
                )
            )
        workspace_names.add(workspace.workspace_name)

        source_ids: set[str] = set()
        source_names: set[str] = set()
        for source in workspace.sources:
            if source.source_id in source_ids:
                issues.append(
                    _issue(
                        "duplicate_source",
                        f"duplicate source {source.source_id!r} in workspace "
                        f"{workspace.workspace_id!r}.",
                    )
                )
            source_ids.add(source.source_id)

            if source.source_name in source_names:
                issues.append(
                    _issue(
                        "duplicate_source_name",
                        f"source name {source.source_name!r} is used more than "
                        f"once in workspace {workspace.workspace_id!r}.",
                    )
                )
            source_names.add(source.source_name)

        if workspace.active_source_id and workspace.active_source_id not in source_ids:
            issues.append(
                _issue(
                    "unresolved_active_source",
                    "active_source_id must reference an existing source.",
                )
            )

    if (
        application.configuration.default_workspace
        and application.configuration.default_workspace not in workspace_ids
    ):
        issues.append(
            _issue(
                "unresolved_default_workspace",
                "default_workspace must reference an existing workspace.",
            )
        )

    profile_result = validate_sherlock_profile(application.profile)
    for issue in profile_result.issues:
        issues.append(issue)

    if application.profile is not None:
        expected_profile_id = _canonical_profile_id(application.application_id)
        if application.profile.profile_id != expected_profile_id:
            issues.append(
                _issue(
                    "profile_id_mismatch",
                    f"profile_id {application.profile.profile_id!r} does not "
                    f"match deterministic id {expected_profile_id!r}.",
                )
            )

    computed_summary = compute_summary(application)
    if application.summary != computed_summary:
        issues.append(
            _issue(
                "summary_consistency",
                "SherlockApplication.summary must match the derived summary.",
            )
        )
    summary_result = validate_sherlock_summary(application.summary)
    for issue in summary_result.issues:
        issues.append(issue)

    return ValidationResult(valid=len(issues) == 0, issues=tuple(issues))
