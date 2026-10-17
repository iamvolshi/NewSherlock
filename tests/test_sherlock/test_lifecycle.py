"""Tests for Sherlock lifecycle — pure, immutable, deterministic."""

from __future__ import annotations

import pytest

from sherlock.exceptions import (
    DuplicateWorkspaceError,
    SherlockValidationError,
    UnknownWorkspaceError,
)
from sherlock.identity import (
    canonical_profile_id,
    canonical_sherlock_id,
    canonical_workspace_id,
)
from sherlock.lifecycle import (
    add_workspace,
    change_configuration,
    create_application,
    create_identity,
    derive_summary,
    remove_workspace,
    update_profile,
    validate,
)
from sherlock.models import (
    SherlockApplication,
    SherlockProfile,
    SherlockSummary,
    SherlockWorkspace,
)


def _application() -> SherlockApplication:
    return create_application(
        "sherlock",
        platform_id="platform_1",
        host_id="host_1",
        runtime_id="application_runtime_1",
    )


class TestCreateIdentity:
    def test_deterministic(self) -> None:
        assert create_identity("sherlock") == create_identity("sherlock")

    def test_prefix(self) -> None:
        assert create_identity("sherlock").startswith("sherlock_")

    def test_rejects_empty(self) -> None:
        with pytest.raises(SherlockValidationError, match="required"):
            create_identity("")


class TestCreateApplication:
    def test_creates_application(self) -> None:
        application = _application()
        assert isinstance(application, SherlockApplication)
        assert application.application_name == "sherlock"
        assert application.application_id == canonical_sherlock_id("sherlock")

    def test_deterministic(self) -> None:
        a = create_application(
            "sherlock",
            platform_id="platform_1",
            host_id="host_1",
            runtime_id="application_runtime_1",
        )
        b = create_application(
            "sherlock",
            platform_id="platform_1",
            host_id="host_1",
            runtime_id="application_runtime_1",
        )
        assert a == b

    def test_references_are_ids_only(self) -> None:
        application = _application()
        assert application.platform_id == "platform_1"
        assert application.host_id == "host_1"
        assert application.runtime_id == "application_runtime_1"

    def test_empty_summary(self) -> None:
        application = _application()
        assert application.summary.workspace_count == 0

    def test_default_profile(self) -> None:
        application = _application()
        assert isinstance(application.profile, SherlockProfile)
        assert application.profile.profile_id == canonical_profile_id(
            application.application_id
        )

    def test_rejects_empty_name(self) -> None:
        with pytest.raises(SherlockValidationError, match="name"):
            create_application(
                "",
                platform_id="platform_1",
                host_id="host_1",
                runtime_id="application_runtime_1",
            )

    def test_rejects_bad_platform(self) -> None:
        with pytest.raises(SherlockValidationError, match="platform"):
            create_application(
                "sherlock",
                platform_id="engine_1",
                host_id="host_1",
                runtime_id="application_runtime_1",
            )

    def test_rejects_bad_host(self) -> None:
        with pytest.raises(SherlockValidationError, match="host"):
            create_application(
                "sherlock",
                platform_id="platform_1",
                host_id="engine_1",
                runtime_id="application_runtime_1",
            )

    def test_rejects_bad_runtime(self) -> None:
        with pytest.raises(SherlockValidationError, match="runtime"):
            create_application(
                "sherlock",
                platform_id="platform_1",
                host_id="host_1",
                runtime_id="runtime_1",
            )


class TestAddWorkspace:
    def test_adds_workspace(self) -> None:
        application = _application()
        updated = add_workspace(application, "alpha")
        assert len(updated.workspaces) == 1
        assert isinstance(updated.workspaces[0], SherlockWorkspace)
        assert updated.workspaces[0].workspace_name == "alpha"
        assert updated.workspaces[0].workspace_id == canonical_workspace_id(
            "alpha", application.application_id
        )
        assert updated.summary.workspace_count == 1

    def test_adds_multiple(self) -> None:
        application = add_workspace(_application(), "alpha")
        updated = add_workspace(application, "beta")
        assert [w.workspace_name for w in updated.workspaces] == ["alpha", "beta"]
        assert updated.summary.workspace_count == 2

    def test_carries_investigation_ids(self) -> None:
        application = add_workspace(
            _application(), "alpha", investigation_ids=("investigation_1",)
        )
        assert application.workspaces[0].investigation_ids == ("investigation_1",)
        assert application.summary.investigation_count == 1

    def test_counts_active_sessions(self) -> None:
        application = add_workspace(
            _application(), "alpha", active_session_id="session_1"
        )
        assert application.summary.active_session_count == 1

    def test_duplicate_workspace_raises(self) -> None:
        application = add_workspace(_application(), "alpha")
        with pytest.raises(DuplicateWorkspaceError, match="already"):
            add_workspace(application, "alpha")

    def test_rejects_empty_name(self) -> None:
        with pytest.raises(SherlockValidationError, match="workspace name"):
            add_workspace(_application(), "")

    def test_original_unchanged(self) -> None:
        application = _application()
        _ = add_workspace(application, "alpha")
        assert application.workspaces == ()


class TestRemoveWorkspace:
    def test_removes_workspace(self) -> None:
        application = add_workspace(_application(), "alpha")
        updated = remove_workspace(application, application.workspaces[0].workspace_id)
        assert updated.workspaces == ()
        assert updated.summary.workspace_count == 0

    def test_unknown_workspace_raises(self) -> None:
        with pytest.raises(UnknownWorkspaceError, match="not in"):
            remove_workspace(_application(), "workspace_ghost")

    def test_clears_default_workspace(self) -> None:
        application = add_workspace(_application(), "alpha")
        application = change_configuration(
            application, default_workspace=application.workspaces[0].workspace_id
        )
        updated = remove_workspace(application, application.workspaces[0].workspace_id)
        assert updated.configuration.default_workspace == ""

    def test_original_unchanged(self) -> None:
        application = add_workspace(_application(), "alpha")
        workspace_id = application.workspaces[0].workspace_id
        _ = remove_workspace(application, workspace_id)
        assert len(application.workspaces) == 1


class TestChangeConfiguration:
    def test_changes_default_workspace(self) -> None:
        application = add_workspace(_application(), "alpha")
        workspace_id = application.workspaces[0].workspace_id
        updated = change_configuration(application, default_workspace=workspace_id)
        assert updated.configuration.default_workspace == workspace_id

    def test_rejects_unknown_default_workspace(self) -> None:
        with pytest.raises(SherlockValidationError, match="not in"):
            change_configuration(_application(), default_workspace="workspace_1")

    def test_changes_enabled_modules(self) -> None:
        application = _application()
        updated = change_configuration(
            application, enabled_modules=("module_1", "module_2")
        )
        assert updated.configuration.enabled_modules == ("module_1", "module_2")
        assert updated.summary.enabled_module_count == 2

    def test_keeps_unset_values(self) -> None:
        application = change_configuration(
            _application(), enabled_modules=("module_1",)
        )
        updated = change_configuration(application, default_strategy="strategy_1")
        assert updated.configuration.enabled_modules == ("module_1",)
        assert updated.configuration.default_strategy == "strategy_1"

    def test_original_unchanged(self) -> None:
        application = add_workspace(_application(), "alpha")
        workspace_id = application.workspaces[0].workspace_id
        _ = change_configuration(application, default_workspace=workspace_id)
        assert application.configuration.default_workspace == ""


class TestUpdateProfile:
    def test_updates_capabilities(self) -> None:
        application = _application()
        updated = update_profile(
            application,
            supported_capabilities=("capability_1",),
            supported_objectives=("objective_1",),
            supported_workflows=("workflow_1",),
        )
        assert updated.profile is not None
        assert updated.profile.supported_capabilities == ("capability_1",)
        assert updated.profile.supported_objectives == ("objective_1",)
        assert updated.profile.supported_workflows == ("workflow_1",)

    def test_profile_id_preserved(self) -> None:
        application = _application()
        assert application.profile is not None
        updated = update_profile(application, supported_capabilities=("capability_1",))
        assert updated.profile is not None
        assert updated.profile.profile_id == application.profile.profile_id

    def test_original_unchanged(self) -> None:
        application = _application()
        _ = update_profile(application, supported_capabilities=("capability_1",))
        assert application.profile is not None
        assert application.profile.supported_capabilities == ()


class TestDeriveSummary:
    def test_derives_counts(self) -> None:
        application = _application()
        application = add_workspace(
            application, "alpha", investigation_ids=("investigation_1",)
        )
        application = change_configuration(application, enabled_modules=("module_1",))
        summary = derive_summary(application)
        assert isinstance(summary, SherlockSummary)
        assert summary.workspace_count == 1
        assert summary.investigation_count == 1
        assert summary.enabled_module_count == 1
        assert summary.application_id == application.application_id

    def test_rejects_none(self) -> None:
        with pytest.raises(SherlockValidationError, match="None"):
            derive_summary(None)  # type: ignore[arg-type]


class TestValidateWrapper:
    def test_application(self) -> None:
        assert validate(_application()).valid

    def test_none(self) -> None:
        assert not validate(None).valid

    def test_configuration(self) -> None:
        application = _application()
        assert validate(application.configuration).valid

    def test_workspace(self) -> None:
        application = add_workspace(_application(), "alpha")
        assert validate(application.workspaces[0]).valid

    def test_profile(self) -> None:
        application = _application()
        assert validate(application.profile).valid

    def test_summary(self) -> None:
        application = _application()
        assert validate(application.summary).valid

    def test_identity(self) -> None:
        from sherlock.identity import sherlock_identity

        assert validate(sherlock_identity("sherlock")).valid


class TestNoSideEffects:
    def test_pure_operations_do_not_mutate(self) -> None:
        application = _application()
        before = application.summary
        _ = add_workspace(application, "alpha")
        _ = change_configuration(application, enabled_modules=("module_1",))
        assert application.summary == before
        assert application.workspaces == ()
