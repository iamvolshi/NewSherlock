"""Tests for Sherlock models — immutability, bounds, defaults."""

from __future__ import annotations

import pytest

from sherlock.models import (
    SherlockApplication,
    SherlockConfiguration,
    SherlockIdentity,
    SherlockProfile,
    SherlockSummary,
    SherlockWorkspace,
)


class TestSherlockConfiguration:
    def test_defaults(self) -> None:
        config = SherlockConfiguration()
        assert config.default_workspace == ""
        assert config.enabled_modules == ()
        assert config.enabled_specialists == ()
        assert config.default_strategy == ""
        assert config.metadata == {}

    def test_immutable(self) -> None:
        config = SherlockConfiguration(enabled_modules=("module_1",))
        with pytest.raises(AttributeError):
            config.enabled_modules = ()  # type: ignore[misc]


class TestSherlockWorkspace:
    def test_defaults(self) -> None:
        workspace = SherlockWorkspace("workspace_1", "alpha")
        assert workspace.investigation_ids == ()
        assert workspace.active_session_id == ""
        assert workspace.metadata == {}

    def test_requires_id(self) -> None:
        with pytest.raises(ValueError, match="workspace_id"):
            SherlockWorkspace("", "alpha")

    def test_requires_name(self) -> None:
        with pytest.raises(ValueError, match="workspace_name"):
            SherlockWorkspace("workspace_1", "")

    def test_immutable(self) -> None:
        workspace = SherlockWorkspace("workspace_1", "alpha")
        with pytest.raises(AttributeError):
            workspace.workspace_name = "beta"  # type: ignore[misc]


class TestSherlockProfile:
    def test_defaults(self) -> None:
        profile = SherlockProfile("profile_1")
        assert profile.supported_capabilities == ()
        assert profile.supported_objectives == ()
        assert profile.supported_workflows == ()

    def test_requires_id(self) -> None:
        with pytest.raises(ValueError, match="profile_id"):
            SherlockProfile("")

    def test_immutable(self) -> None:
        profile = SherlockProfile("profile_1", supported_workflows=("workflow_1",))
        with pytest.raises(AttributeError):
            profile.supported_workflows = ()  # type: ignore[misc]


class TestSherlockSummary:
    def test_defaults(self) -> None:
        summary = SherlockSummary()
        assert summary.application_id == ""
        assert summary.workspace_count == 0
        assert summary.investigation_count == 0
        assert summary.active_session_count == 0
        assert summary.enabled_module_count == 0

    def test_negative_counts(self) -> None:
        with pytest.raises(ValueError, match="non-negative"):
            SherlockSummary(workspace_count=-1)

    def test_immutable(self) -> None:
        summary = SherlockSummary(workspace_count=1)
        with pytest.raises(AttributeError):
            summary.workspace_count = 2  # type: ignore[misc]


class TestSherlockIdentity:
    def test_fields(self) -> None:
        identity = SherlockIdentity("sherlock_1", "sherlock")
        assert identity.application_id == "sherlock_1"
        assert identity.application_name == "sherlock"

    def test_immutable(self) -> None:
        identity = SherlockIdentity("sherlock_1", "sherlock")
        with pytest.raises(AttributeError):
            identity.application_name = "other"  # type: ignore[misc]


class TestSherlockApplication:
    def test_defaults(self) -> None:
        application = SherlockApplication(
            "sherlock_1", "sherlock", "platform_1", "host_1", "application_runtime_1"
        )
        assert isinstance(application.configuration, SherlockConfiguration)
        assert application.workspaces == ()
        assert application.profile is None
        assert isinstance(application.summary, SherlockSummary)
        assert application.metadata == {}

    def test_immutable(self) -> None:
        application = SherlockApplication(
            "sherlock_1", "sherlock", "platform_1", "host_1", "application_runtime_1"
        )
        with pytest.raises(AttributeError):
            application.application_name = "other"  # type: ignore[misc]

    def test_str_is_id(self) -> None:
        application = SherlockApplication(
            "sherlock_1", "sherlock", "platform_1", "host_1", "application_runtime_1"
        )
        assert str(application) == "sherlock_1"
