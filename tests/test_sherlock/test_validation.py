"""Tests for Sherlock validation — invariants, integrity, consistency."""

from __future__ import annotations

from dataclasses import replace

import pytest

from sherlock.identity import (
    canonical_profile_id,
    canonical_sherlock_id,
    canonical_workspace_id,
    sherlock_identity,
)
from sherlock.lifecycle import (
    add_workspace,
    change_configuration,
    create_application,
    update_profile,
)
from sherlock.models import (
    SherlockApplication,
    SherlockConfiguration,
    SherlockIdentity,
    SherlockProfile,
    SherlockWorkspace,
)
from sherlock.validation import (
    ValidationResult,
    compute_summary,
    validate_sherlock_application,
    validate_sherlock_configuration,
    validate_sherlock_identity,
    validate_sherlock_profile,
    validate_sherlock_summary,
    validate_sherlock_workspace,
)


def make_application() -> SherlockApplication:
    application = create_application(
        "sherlock",
        platform_id="platform_1",
        host_id="host_1",
        runtime_id="application_runtime_1",
    )
    application = change_configuration(application, enabled_modules=("module_1",))
    application = update_profile(
        application,
        supported_capabilities=("capability_1",),
        supported_objectives=("objective_1",),
        supported_workflows=("workflow_1",),
    )
    application = add_workspace(
        application,
        "alpha",
        investigation_ids=("investigation_1",),
        active_session_id="session_1",
    )
    return application


class TestConfigurationValidation:
    def test_valid(self) -> None:
        configuration = SherlockConfiguration(
            default_workspace="workspace_1",
            enabled_modules=("module_1",),
            enabled_specialists=("specialist_1",),
            default_strategy="strategy_1",
        )
        assert validate_sherlock_configuration(configuration).valid

    def test_null(self) -> None:
        assert not validate_sherlock_configuration(None).valid

    def test_invalid_default_workspace(self) -> None:
        configuration = SherlockConfiguration(default_workspace="session_1")
        result = validate_sherlock_configuration(configuration)
        assert any(i.code == "invalid_default_workspace" for i in result.issues)

    def test_duplicate_module(self) -> None:
        configuration = SherlockConfiguration(enabled_modules=("module_1", "module_1"))
        result = validate_sherlock_configuration(configuration)
        assert any(i.code == "duplicate_enabled_module" for i in result.issues)

    def test_invalid_specialist(self) -> None:
        configuration = SherlockConfiguration(enabled_specialists=("module_1",))
        result = validate_sherlock_configuration(configuration)
        assert any(i.code == "invalid_enabled_specialist" for i in result.issues)

    def test_invalid_default_strategy(self) -> None:
        configuration = SherlockConfiguration(default_strategy="workflow_1")
        result = validate_sherlock_configuration(configuration)
        assert any(i.code == "invalid_default_strategy" for i in result.issues)


class TestWorkspaceValidation:
    def test_valid(self) -> None:
        workspace = SherlockWorkspace(
            "workspace_1",
            "alpha",
            investigation_ids=("investigation_1",),
            active_session_id="session_1",
        )
        assert validate_sherlock_workspace(workspace).valid

    def test_null(self) -> None:
        assert not validate_sherlock_workspace(None).valid

    def test_invalid_investigation_reference(self) -> None:
        workspace = SherlockWorkspace(
            "workspace_1", "alpha", investigation_ids=("evidence_1",)
        )
        result = validate_sherlock_workspace(workspace)
        assert any(i.code == "invalid_investigation_reference" for i in result.issues)

    def test_invalid_session_reference(self) -> None:
        workspace = SherlockWorkspace("workspace_1", "alpha", active_session_id="x")
        result = validate_sherlock_workspace(workspace)
        assert any(i.code == "invalid_session_reference" for i in result.issues)


class TestProfileValidation:
    def test_valid(self) -> None:
        profile = SherlockProfile(
            "profile_1",
            supported_capabilities=("capability_1",),
            supported_objectives=("objective_1",),
            supported_workflows=("workflow_1",),
        )
        assert validate_sherlock_profile(profile).valid

    def test_null_is_valid(self) -> None:
        assert validate_sherlock_profile(None).valid

    def test_invalid_capability_reference(self) -> None:
        profile = SherlockProfile("profile_1", supported_capabilities=("objective_1",))
        result = validate_sherlock_profile(profile)
        assert any(i.code == "invalid_capability_reference" for i in result.issues)

    def test_invalid_objective_reference(self) -> None:
        profile = SherlockProfile("profile_1", supported_objectives=("workflow_1",))
        result = validate_sherlock_profile(profile)
        assert any(i.code == "invalid_objective_reference" for i in result.issues)

    def test_invalid_workflow_reference(self) -> None:
        profile = SherlockProfile("profile_1", supported_workflows=("capability_1",))
        result = validate_sherlock_profile(profile)
        assert any(i.code == "invalid_workflow_reference" for i in result.issues)


class TestSummaryValidation:
    def test_null_is_valid(self) -> None:
        assert validate_sherlock_summary(None).valid

    def test_valid(self) -> None:
        assert validate_sherlock_summary(compute_summary(make_application())).valid

    def test_negative_count_raises_at_construction(self) -> None:
        from sherlock.models import SherlockSummary

        with pytest.raises(ValueError, match="non-negative"):
            SherlockSummary(workspace_count=-1)


class TestIdentityValidation:
    def test_valid_identity(self) -> None:
        assert validate_sherlock_identity(sherlock_identity("sherlock")).valid

    def test_null(self) -> None:
        assert not validate_sherlock_identity(None).valid

    def test_wrong_prefix(self) -> None:
        identity = SherlockIdentity("platform_x", "sherlock")
        result = validate_sherlock_identity(identity)
        assert any(i.code == "invalid_application_id" for i in result.issues)

    def test_missing_name(self) -> None:
        identity = SherlockIdentity("sherlock_x", "")
        result = validate_sherlock_identity(identity)
        assert any(i.code == "missing_application_name" for i in result.issues)

    def test_id_mismatch(self) -> None:
        identity = SherlockIdentity("sherlock_wrong", "sherlock")
        result = validate_sherlock_identity(identity)
        assert any(i.code == "application_id_mismatch" for i in result.issues)


class TestApplicationValidation:
    def test_valid(self) -> None:
        result = validate_sherlock_application(make_application())
        assert isinstance(result, ValidationResult)
        assert result.valid

    def test_null(self) -> None:
        assert not validate_sherlock_application(None).valid

    def test_id_mismatch(self) -> None:
        application = make_application()
        result = validate_sherlock_application(
            replace(application, application_id="sherlock_wrong")
        )
        assert any(i.code == "application_id_mismatch" for i in result.issues)

    def test_missing_application_name(self) -> None:
        application = make_application()
        result = validate_sherlock_application(
            replace(application, application_name="")
        )
        assert any(i.code == "missing_application_name" for i in result.issues)

    def test_invalid_platform_reference(self) -> None:
        application = make_application()
        result = validate_sherlock_application(
            replace(application, platform_id="engine_1")
        )
        assert any(i.code == "invalid_platform_reference" for i in result.issues)

    def test_invalid_host_reference(self) -> None:
        application = make_application()
        result = validate_sherlock_application(replace(application, host_id="engine_1"))
        assert any(i.code == "invalid_host_reference" for i in result.issues)

    def test_invalid_runtime_reference(self) -> None:
        application = make_application()
        result = validate_sherlock_application(
            replace(application, runtime_id="runtime_1")
        )
        assert any(i.code == "invalid_runtime_reference" for i in result.issues)

    def test_unresolved_default_workspace(self) -> None:
        application = make_application()
        configuration = replace(
            application.configuration, default_workspace="workspace_ghost"
        )
        result = validate_sherlock_application(
            replace(application, configuration=configuration)
        )
        assert any(i.code == "unresolved_default_workspace" for i in result.issues)

    def test_workspace_id_mismatch(self) -> None:
        application = make_application()
        workspaces = (
            replace(application.workspaces[0], workspace_id="workspace_wrong"),
        )
        result = validate_sherlock_application(
            replace(application, workspaces=workspaces)
        )
        assert any(i.code == "workspace_id_mismatch" for i in result.issues)

    def test_duplicate_workspace(self) -> None:
        application = make_application()
        duplicated = application.workspaces[0]
        result = validate_sherlock_application(
            replace(application, workspaces=(duplicated, duplicated))
        )
        assert any(i.code == "duplicate_workspace" for i in result.issues)

    def test_profile_id_mismatch(self) -> None:
        application = make_application()
        assert application.profile is not None
        profile = replace(application.profile, profile_id="profile_wrong")
        result = validate_sherlock_application(replace(application, profile=profile))
        assert any(i.code == "profile_id_mismatch" for i in result.issues)

    def test_summary_inconsistency(self) -> None:
        application = make_application()
        stale = replace(application.summary, workspace_count=999)
        result = validate_sherlock_application(replace(application, summary=stale))
        assert any(i.code == "summary_consistency" for i in result.issues)

    def test_canonical_id_reproducible(self) -> None:
        application = make_application()
        assert application.application_id == canonical_sherlock_id("sherlock")

    def test_workspace_ids_reproducible(self) -> None:
        application = make_application()
        for workspace in application.workspaces:
            assert workspace.workspace_id == canonical_workspace_id(
                workspace.workspace_name, application.application_id
            )

    def test_profile_id_reproducible(self) -> None:
        application = make_application()
        assert application.profile is not None
        assert application.profile.profile_id == canonical_profile_id(
            application.application_id
        )
