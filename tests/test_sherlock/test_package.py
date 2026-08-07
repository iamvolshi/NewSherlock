"""Tests for the sherlock package — exports and integration."""

from __future__ import annotations

import sherlock as sherlock_pkg


class TestPackageExports:
    def test_identity_exports(self) -> None:
        assert hasattr(sherlock_pkg, "SherlockIdentity")
        assert hasattr(sherlock_pkg, "canonical_sherlock_id")
        assert hasattr(sherlock_pkg, "canonical_workspace_id")
        assert hasattr(sherlock_pkg, "canonical_profile_id")
        assert hasattr(sherlock_pkg, "sherlock_identity")
        assert hasattr(sherlock_pkg, "is_sherlock_id")
        assert hasattr(sherlock_pkg, "is_workspace_id")
        assert hasattr(sherlock_pkg, "is_profile_id")
        assert hasattr(sherlock_pkg, "SHERLOCK_PREFIX")
        assert hasattr(sherlock_pkg, "WORKSPACE_PREFIX")
        assert hasattr(sherlock_pkg, "PROFILE_PREFIX")
        assert hasattr(sherlock_pkg, "SCHEMA_VERSION")

    def test_model_exports(self) -> None:
        assert hasattr(sherlock_pkg, "SherlockApplication")
        assert hasattr(sherlock_pkg, "SherlockConfiguration")
        assert hasattr(sherlock_pkg, "SherlockWorkspace")
        assert hasattr(sherlock_pkg, "SherlockProfile")
        assert hasattr(sherlock_pkg, "SherlockSummary")

    def test_lifecycle_exports(self) -> None:
        assert hasattr(sherlock_pkg, "create_application")
        assert hasattr(sherlock_pkg, "create_identity")
        assert hasattr(sherlock_pkg, "add_workspace")
        assert hasattr(sherlock_pkg, "remove_workspace")
        assert hasattr(sherlock_pkg, "change_configuration")
        assert hasattr(sherlock_pkg, "update_profile")
        assert hasattr(sherlock_pkg, "derive_summary")
        assert hasattr(sherlock_pkg, "validate")

    def test_validation_exports(self) -> None:
        assert hasattr(sherlock_pkg, "ValidationIssue")
        assert hasattr(sherlock_pkg, "ValidationResult")
        assert hasattr(sherlock_pkg, "validate_sherlock_application")
        assert hasattr(sherlock_pkg, "validate_sherlock_identity")
        assert hasattr(sherlock_pkg, "validate_sherlock_configuration")
        assert hasattr(sherlock_pkg, "validate_sherlock_workspace")
        assert hasattr(sherlock_pkg, "validate_sherlock_profile")
        assert hasattr(sherlock_pkg, "validate_sherlock_summary")
        assert hasattr(sherlock_pkg, "compute_summary")

    def test_contract_exports(self) -> None:
        assert hasattr(sherlock_pkg, "SherlockRepository")
        assert hasattr(sherlock_pkg, "SherlockValidator")
        assert hasattr(sherlock_pkg, "SherlockIdentityProvider")
        assert hasattr(sherlock_pkg, "create_application_for_name")
        assert hasattr(sherlock_pkg, "get_application")
        assert hasattr(sherlock_pkg, "upsert_application")

    def test_exception_exports(self) -> None:
        assert hasattr(sherlock_pkg, "SherlockError")
        assert hasattr(sherlock_pkg, "SherlockValidationError")
        assert hasattr(sherlock_pkg, "DuplicateWorkspaceError")
        assert hasattr(sherlock_pkg, "UnknownWorkspaceError")


class TestIntegration:
    def test_full_sherlock_flow(self) -> None:
        from sherlock import (
            add_workspace,
            change_configuration,
            create_application,
            derive_summary,
            update_profile,
            validate,
        )

        # Sherlock references a Platform, an Application Host, and an
        # Application Runtime by id — it never owns them.
        application = create_application(
            "sherlock",
            platform_id="platform_1",
            host_id="host_1",
            runtime_id="application_runtime_1",
        )
        application = add_workspace(
            application,
            "alpha",
            investigation_ids=("investigation_1",),
            active_session_id="session_1",
        )
        application = change_configuration(application, enabled_modules=("module_1",))
        application = update_profile(
            application, supported_capabilities=("capability_1",)
        )

        assert validate(application).valid
        assert application.summary.workspace_count == 1
        assert application.summary.investigation_count == 1
        assert application.summary.active_session_count == 1
        assert application.summary.enabled_module_count == 1

        summary = derive_summary(application)
        assert summary == application.summary

        # Sherlock consumes only — nothing is instantiated or executed.
        assert application.application_id.startswith("sherlock_")
        assert application.platform_id == "platform_1"
        assert application.host_id == "host_1"
        assert application.runtime_id == "application_runtime_1"
