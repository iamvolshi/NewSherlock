"""Sherlock-domain validation.

Application invariants only. No infrastructure validation. Validation
recomputes deterministic identity and checks structural invariants.

This is a package: validators live in per-entity submodules and are
re-exported here, so ``from sherlock.validation import validate_sherlock_claim``
keeps working exactly as before.
"""

from __future__ import annotations

from ._core import (
    ValidationIssue,
    ValidationResult,
    is_evidence_id,
)
from .application import (
    validate_sherlock_application,
)
from .claim import (
    validate_sherlock_claim,
)
from .collection import (
    validate_sherlock_collection,
)
from .configuration import (
    validate_sherlock_configuration,
)
from .finding import (
    validate_sherlock_finding,
)
from .identity import (
    validate_sherlock_identity,
)
from .profile import (
    validate_sherlock_profile,
)
from .relationship import (
    validate_sherlock_relationship,
)
from .source import (
    validate_sherlock_source,
)
from .summary import (
    compute_summary,
    validate_sherlock_summary,
)
from .timeline import (
    validate_timeline_event,
    validate_timeline_events,
)
from .workspace import (
    validate_sherlock_workspace,
)

__all__ = [
    "ValidationIssue",
    "ValidationResult",
    "is_evidence_id",
    "compute_summary",
    "validate_sherlock_application",
    "validate_sherlock_identity",
    "validate_sherlock_configuration",
    "validate_sherlock_workspace",
    "validate_sherlock_source",
    "validate_sherlock_finding",
    "validate_sherlock_claim",
    "validate_sherlock_relationship",
    "validate_sherlock_collection",
    "validate_timeline_event",
    "validate_timeline_events",
    "validate_sherlock_profile",
    "validate_sherlock_summary",
]
