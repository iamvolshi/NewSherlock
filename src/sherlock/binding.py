"""Sherlock's ERIE platform binding.

This module turns Sherlock from a standalone library into an ERIE consumer. It
constructs the application's connection to the ERIE Platform, Application Host,
and Application Runtime using only ERIE's public interfaces, then constructs and
validates the :class:`SherlockApplication` that references those objects by id.

Sherlock owns application semantics only. The ERIE Platform, Host, and Runtime
remain responsible for all engine, runtime, and platform semantics. Nothing here
duplicates platform behavior and ERIE is never modified.

All operations are pure and immutable. ``start`` returns a new
:class:`SherlockBinding`; ``shutdown`` returns a new binding in the stopped
state. There are no hidden side effects, no UUIDs, and no timestamps.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import cast

from erie.adapters import (
    register_file_storage as _register_file_storage,
)
from erie.adapters import (
    register_memory_storage as _register_memory_storage,
)
from erie.adapters import (
    register_reasoning_engine as _register_reasoning_engine,
)
from erie.adapters import (
    register_retriever as _register_retriever,
)
from erie.api.evidence import EvidenceStore
from erie.api.intelligence import ReasoningEngine
from erie.api.retrieval import Retriever
from erie.core.container import Container
from erie.investigation.identity import (
    canonical_investigation_id as _canonical_investigation_id,
)
from erie.platform import (
    ApplicationHost,
    ApplicationRuntime,
    ApplicationState,
    Platform,
    RuntimeLifecycleState,
)
from erie.platform import (
    change_state as _change_host_state,
)
from erie.platform import (
    create_host as _create_host,
)
from erie.platform import (
    create_platform as _create_platform,
)
from erie.platform import (
    create_runtime as _create_runtime,
)
from erie.platform import (
    host_application as _host_application,
)
from erie.platform.application_runtime import (
    change_state as _change_runtime_state,
)
from erie.platform.application_runtime import (
    validate as _validate_runtime,
)
from erie.platform.host import (
    validate as _validate_host,
)
from erie.platform.validation import (
    validate_platform as _validate_platform,
)
from erie.session.identity import (
    canonical_session_id as _canonical_session_id,
)

from sherlock.exceptions import SherlockError, SherlockValidationError
from sherlock.lifecycle import (
    create_application as _create_application,
)
from sherlock.lifecycle import (
    create_identity as _create_identity,
)
from sherlock.models import SherlockApplication
from sherlock.validation import (
    validate_sherlock_application as _validate_application,
)

__all__ = [
    "SherlockBinding",
    "SherlockRuntimeState",
    "start",
    "shutdown",
    "status",
    "is_running",
    "is_stopped",
]


class SherlockRuntimeState(StrEnum):
    """Semantic lifecycle state of a bound Sherlock application."""

    STOPPED = "stopped"
    STARTED = "started"


@dataclass(frozen=True)
class SherlockBinding:
    """One bound Sherlock application: references to ERIE objects only.

    Holds references to the ERIE Platform, Application Host, and Application
    Runtime that back the application, the :class:`SherlockApplication` model
    that references them by id, and resolved ERIE :class:`EvidenceStore`,
    :class:`Retriever`, and :class:`ReasoningEngine` handles obtained through
    the container. The binding owns no Engine, Runtime, or Platform semantics —
    it holds handles only.
    """

    application: SherlockApplication
    platform: Platform
    host: ApplicationHost
    runtime: ApplicationRuntime
    evidence_store: EvidenceStore
    retriever: Retriever
    reasoning_engine: ReasoningEngine
    state: SherlockRuntimeState = SherlockRuntimeState.STOPPED

    @property
    def hosted_application_id(self) -> str:
        """The ``hosted_`` id of this application on its host."""
        return _hosted_application_id(self.host, self.application.application_id)


def _hosted_application_id(host: ApplicationHost, application_id: str) -> str:
    """Resolve the hosted application id for ``application_id`` on ``host``."""
    for hosted in host.applications:
        if hosted.application_id == application_id:
            return cast(str, hosted.hosted_application_id)
    raise SherlockError(
        f"application {application_id!r} is not hosted on {host.host_id!r}."
    )


def _verify(
    platform: Platform,
    host: ApplicationHost,
    runtime: ApplicationRuntime,
    application: SherlockApplication,
) -> None:
    """Raise if any ERIE object or the Sherlock application fails validation."""
    invalid: list[tuple[str, str]] = []
    for label, result in (
        ("platform", _validate_platform(platform)),
        ("host", _validate_host(host)),
        ("runtime", _validate_runtime(runtime)),
        ("application", _validate_application(application)),
    ):
        if not result.valid:
            message = (
                "; ".join(issue.message for issue in result.issues)
                if result.issues
                else "validation failed"
            )
            invalid.append((label, message))
    if invalid:
        details = ", ".join(f"{label}: {message}" for label, message in invalid)
        raise SherlockValidationError(f"binding validation failed: {details}")


def start(
    application_name: str,
    *,
    platform_name: str = "sherlock_platform",
    schema_version: int = 1,
    evidence_store_path: str | None = None,
) -> SherlockBinding:
    """Start a Sherlock application bound to the ERIE Platform.

    Constructs an ERIE Platform, Hosts the Sherlock application, creates an
    Application Runtime context, and constructs and validates the
    :class:`SherlockApplication` referencing them by id.

    Evidence storage is configured explicitly. When ``evidence_store_path`` is
    provided, ERIE's durable file-backed ``EvidenceStore`` is resolved at that
    path; otherwise ERIE's in-memory store is used (ephemeral/test use).

    Raises :class:`SherlockValidationError` when any bound object fails
    validation.
    """
    if not application_name or not str(application_name).strip():
        raise SherlockValidationError(
            "A Sherlock application requires an application name."
        )

    application_id = _create_identity(application_name, schema_version=schema_version)

    platform = _create_platform(platform_name, schema_version=schema_version)
    host = _create_host(platform.platform_id)
    host = _host_application(host, application_id, application_name)

    hosted_id = _hosted_application_id(host, application_id)
    host = _change_host_state(host, hosted_id, ApplicationState.LOADED)
    host = _change_host_state(host, hosted_id, ApplicationState.ACTIVE)

    investigation_id = _canonical_investigation_id(
        application_name, schema_version=schema_version
    )
    session_id = _canonical_session_id(
        investigation_id, schema_version=schema_version
    )

    runtime = _create_runtime(host, application_id, session_id)
    runtime = _change_runtime_state(runtime, RuntimeLifecycleState.BOUND)
    runtime = _change_runtime_state(runtime, RuntimeLifecycleState.READY)
    runtime = _change_runtime_state(runtime, RuntimeLifecycleState.ACTIVE)

    application = _create_application(
        application_name,
        platform_id=platform.platform_id,
        host_id=host.host_id,
        runtime_id=runtime.runtime_id,
        schema_version=schema_version,
    )

    _verify(platform, host, runtime, application)

    container = Container()
    if evidence_store_path:
        _register_file_storage(container, evidence_store_path)
    else:
        _register_memory_storage(container)
    evidence_store = cast(EvidenceStore, container.resolve(EvidenceStore))
    _register_retriever(container, evidence_store)
    retriever = cast(Retriever, container.resolve(Retriever))
    _register_reasoning_engine(container)
    reasoning_engine = cast(ReasoningEngine, container.resolve(ReasoningEngine))

    return SherlockBinding(
        application=application,
        platform=platform,
        host=host,
        runtime=runtime,
        evidence_store=evidence_store,
        retriever=retriever,
        reasoning_engine=reasoning_engine,
        state=SherlockRuntimeState.STARTED,
    )


def shutdown(binding: SherlockBinding) -> SherlockBinding:
    """Stop a bound Sherlock application, returning a new stopped binding."""
    if binding.state == SherlockRuntimeState.STOPPED:
        return binding

    hosted_id = _hosted_application_id(binding.host, binding.application.application_id)
    host = _change_host_state(binding.host, hosted_id, ApplicationState.STOPPED)
    runtime = _change_runtime_state(binding.runtime, RuntimeLifecycleState.STOPPED)

    return SherlockBinding(
        application=binding.application,
        platform=binding.platform,
        host=host,
        runtime=runtime,
        evidence_store=binding.evidence_store,
        retriever=binding.retriever,
        reasoning_engine=binding.reasoning_engine,
        state=SherlockRuntimeState.STOPPED,
    )


def is_running(binding: SherlockBinding) -> bool:
    """Return whether the bound application is in the started state."""
    return binding.state == SherlockRuntimeState.STARTED


def is_stopped(binding: SherlockBinding) -> bool:
    """Return whether the bound application is in the stopped state."""
    return binding.state == SherlockRuntimeState.STOPPED


def status(binding: SherlockBinding) -> str:
    """Return a one-line human-readable status summary of the binding."""
    application = binding.application
    return (
        "Sherlock application "
        f"{application.application_id!r} ({application.application_name}) "
        f"[{binding.state.value}] "
        f"bound to platform {binding.platform.platform_id!r}, "
        f"host {binding.host.host_id!r}, runtime {binding.runtime.runtime_id!r} "
        f"on session {binding.runtime.context.session_id!r}."
    )
