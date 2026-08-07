"""Integration tests: Sherlock bound to the ERIE Platform.

These tests prove Sherlock can start, bind to ERIE through its public
interfaces, validate successfully, and shut down cleanly.
"""

from __future__ import annotations

import pytest
from erie.platform.application_runtime import RuntimeLifecycleState
from erie.platform.host import ApplicationState
from erie.platform.host import validate as validate_host
from erie.platform.validation import validate_platform

from sherlock import (
    SherlockBinding,
    SherlockRuntimeState,
    is_running,
    is_stopped,
    shutdown,
    start,
    status,
)
from sherlock.exceptions import SherlockValidationError


class TestStart:
    def test_returns_started_binding(self) -> None:
        binding = start("sherlock")
        assert isinstance(binding, SherlockBinding)
        assert is_running(binding)
        assert not is_stopped(binding)
        assert binding.state == SherlockRuntimeState.STARTED

    def test_application_references_erie_ids(self) -> None:
        binding = start("sherlock")
        assert binding.application.platform_id == binding.platform.platform_id
        assert binding.application.host_id == binding.host.host_id
        assert binding.application.runtime_id == binding.runtime.runtime_id

    def test_erie_objects_validate(self) -> None:
        binding = start("sherlock")
        assert validate_platform(binding.platform).valid
        assert validate_host(binding.host).valid

    def test_runtime_is_active(self) -> None:
        binding = start("sherlock")
        assert binding.runtime.lifecycle.state == RuntimeLifecycleState.ACTIVE

    def test_hosted_application_is_active(self) -> None:
        binding = start("sherlock")
        for hosted in binding.host.applications:
            if hosted.application_id == binding.application.application_id:
                assert hosted.state == ApplicationState.ACTIVE
                break
        else:  # pragma: no cover - guard for the loop above
            pytest.fail("application not hosted")

    def test_session_id_is_deterministic(self) -> None:
        first = start("sherlock")
        second = start("sherlock")
        assert (
            first.runtime.context.session_id == second.runtime.context.session_id
        )

    def test_identity_is_deterministic(self) -> None:
        first = start("sherlock")
        second = start("sherlock")
        assert first.application.application_id == second.application.application_id
        assert first.platform.platform_id == second.platform.platform_id
        assert first.runtime.runtime_id == second.runtime.runtime_id

    def test_status_reports_running(self) -> None:
        binding = start("sherlock")
        assert "started" in status(binding)

    def test_rejects_blank_name(self) -> None:
        with pytest.raises(SherlockValidationError, match="requires an application name"):
            start("   ")


class TestShutdown:
    def test_returns_stopped_binding(self) -> None:
        binding = shutdown(start("sherlock"))
        assert isinstance(binding, SherlockBinding)
        assert is_stopped(binding)
        assert not is_running(binding)
        assert binding.state == SherlockRuntimeState.STOPPED

    def test_runtime_stopped(self) -> None:
        binding = shutdown(start("sherlock"))
        assert binding.runtime.lifecycle.state == RuntimeLifecycleState.STOPPED

    def test_hosted_application_stopped(self) -> None:
        binding = shutdown(start("sherlock"))
        for hosted in binding.host.applications:
            if hosted.application_id == binding.application.application_id:
                assert hosted.state == ApplicationState.STOPPED
                break
        else:  # pragma: no cover - guard for the loop above
            pytest.fail("application not hosted")

    def test_shutdown_is_idempotent(self) -> None:
        stopped = shutdown(start("sherlock"))
        assert shutdown(stopped) is stopped

    def test_status_reports_stopped(self) -> None:
        binding = shutdown(start("sherlock"))
        assert "stopped" in status(binding)
