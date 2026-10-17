"""Validation primitives: issues, results, and identity predicates.

Part of the ``sherlock.validation`` package; all public names are
re-exported from ``sherlock.validation`` so existing imports keep working.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ValidationIssue:
    """A single validation finding."""

    code: str
    message: str


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of validating a Sherlock object."""

    valid: bool
    issues: tuple[ValidationIssue, ...] = field(default_factory=tuple)

    def __bool__(self) -> bool:
        return self.valid

    @classmethod
    def ok(cls) -> ValidationResult:
        return cls(valid=True)

    @classmethod
    def fail(cls, *issues: ValidationIssue) -> ValidationResult:
        return cls(valid=False, issues=tuple(issues))


def _issue(code: str, message: str) -> ValidationIssue:
    return ValidationIssue(code=code, message=message)


def _is_platform_id(pid: str | None) -> bool:
    return bool(pid) and isinstance(pid, str) and pid.startswith("platform_")


def _is_host_id(hid: str | None) -> bool:
    return bool(hid) and isinstance(hid, str) and hid.startswith("host_")


def _is_runtime_id(rid: str | None) -> bool:
    return bool(rid) and isinstance(rid, str) and rid.startswith("application_runtime_")


def _is_investigation_id(iid: str | None) -> bool:
    return bool(iid) and isinstance(iid, str) and iid.startswith("investigation_")


def _is_session_id(sid: str | None) -> bool:
    return bool(sid) and isinstance(sid, str) and sid.startswith("session_")


def _is_capability_id(cid: str | None) -> bool:
    return bool(cid) and isinstance(cid, str) and cid.startswith("capability_")


def _is_objective_id(oid: str | None) -> bool:
    return bool(oid) and isinstance(oid, str) and oid.startswith("objective_")


def _is_workflow_id(wid: str | None) -> bool:
    return bool(wid) and isinstance(wid, str) and wid.startswith("workflow_")


def _is_strategy_id(sid: str | None) -> bool:
    return bool(sid) and isinstance(sid, str) and sid.startswith("strategy_")


def _is_specialist_id(sid: str | None) -> bool:
    return bool(sid) and isinstance(sid, str) and sid.startswith("specialist_")


def _is_source_id(sid: str | None) -> bool:
    return bool(sid) and isinstance(sid, str) and sid.startswith("evidence_source_")


def is_evidence_id(eid: str | None) -> bool:
    """True if ``eid`` is a canonical ERIE evidence identity.

    Accepts the deterministic evidence entity identities ERIE produces
    (``artifact_`` for a raw artifact and ``canonical_`` for a deduplicated
    canonical artifact). A ``source_`` id identifies a source, not evidence, so
    it is not accepted.
    """
    return bool(eid) and isinstance(eid, str) and (
        eid.startswith("artifact_") or eid.startswith("canonical_")
    )
