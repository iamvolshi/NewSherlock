"""Tests for Sherlock identity — determinism, reproducibility, invariants."""

from __future__ import annotations

import pytest

from sherlock.exceptions import SherlockValidationError
from sherlock.identity import (
    IDENTITY_HASH_LENGTH,
    PROFILE_PREFIX,
    SCHEMA_VERSION,
    SEPARATOR,
    SHERLOCK_PREFIX,
    WORKSPACE_PREFIX,
    canonical_profile_id,
    canonical_sherlock_id,
    canonical_workspace_id,
    is_profile_id,
    is_sherlock_id,
    is_workspace_id,
    normalize_application_name,
    sherlock_identity,
)
from sherlock.models import SherlockIdentity
from sherlock.validation import validate_sherlock_identity


class TestIsSherlockId:
    def test_valid_prefix(self) -> None:
        assert is_sherlock_id("sherlock_abc123")

    def test_rejects_other_prefixes(self) -> None:
        assert not is_sherlock_id("workspace_abc")
        assert not is_sherlock_id("")
        assert not is_sherlock_id(None)


class TestReferencePrefixes:
    def test_workspace(self) -> None:
        assert is_workspace_id("workspace_1")
        assert not is_workspace_id("sherlock_1")

    def test_profile(self) -> None:
        assert is_profile_id("profile_1")
        assert not is_profile_id("workspace_1")

    def test_prefix_constants(self) -> None:
        assert SHERLOCK_PREFIX == "sherlock_"
        assert WORKSPACE_PREFIX == "workspace_"
        assert PROFILE_PREFIX == "profile_"
        assert SCHEMA_VERSION == 1
        assert SEPARATOR == "|"
        assert IDENTITY_HASH_LENGTH == 16


class TestNormalize:
    def test_strips(self) -> None:
        assert normalize_application_name("  sherlock  ") == "sherlock"

    def test_empty(self) -> None:
        assert normalize_application_name(None) == ""
        assert normalize_application_name("") == ""


class TestCanonicalSherlockId:
    def test_deterministic(self) -> None:
        assert canonical_sherlock_id("sherlock") == canonical_sherlock_id("sherlock")

    def test_different_names_differ(self) -> None:
        assert canonical_sherlock_id("sherlock") != canonical_sherlock_id("sherlock-x")

    def test_prefix(self) -> None:
        assert canonical_sherlock_id("sherlock").startswith(SHERLOCK_PREFIX)

    def test_hash_length(self) -> None:
        digest = canonical_sherlock_id("sherlock")[len(SHERLOCK_PREFIX) :]
        assert len(digest) == IDENTITY_HASH_LENGTH

    def test_rejects_empty_name(self) -> None:
        with pytest.raises(SherlockValidationError, match="required"):
            canonical_sherlock_id("")

    def test_normalized_input_identical(self) -> None:
        assert canonical_sherlock_id("sherlock") == canonical_sherlock_id(" sherlock ")


class TestCanonicalWorkspaceId:
    def test_deterministic(self) -> None:
        application_id = canonical_sherlock_id("sherlock")
        assert canonical_workspace_id(
            "alpha", application_id
        ) == canonical_workspace_id("alpha", application_id)

    def test_prefix(self) -> None:
        application_id = canonical_sherlock_id("sherlock")
        assert canonical_workspace_id("alpha", application_id).startswith(
            WORKSPACE_PREFIX
        )

    def test_different_workspaces_differ(self) -> None:
        application_id = canonical_sherlock_id("sherlock")
        assert canonical_workspace_id(
            "alpha", application_id
        ) != canonical_workspace_id("beta", application_id)

    def test_rejects_empty_name(self) -> None:
        with pytest.raises(SherlockValidationError, match="required"):
            canonical_workspace_id("", "sherlock_x")

    def test_rejects_bad_application_id(self) -> None:
        with pytest.raises(SherlockValidationError, match="sherlock_"):
            canonical_workspace_id("alpha", "workspace_x")


class TestCanonicalProfileId:
    def test_deterministic(self) -> None:
        application_id = canonical_sherlock_id("sherlock")
        assert canonical_profile_id(application_id) == canonical_profile_id(
            application_id
        )

    def test_prefix(self) -> None:
        application_id = canonical_sherlock_id("sherlock")
        assert canonical_profile_id(application_id).startswith(PROFILE_PREFIX)

    def test_rejects_bad_application_id(self) -> None:
        with pytest.raises(SherlockValidationError, match="sherlock_"):
            canonical_profile_id("profile_x")


class TestSherlockIdentity:
    def test_bundle_fields(self) -> None:
        identity = sherlock_identity("sherlock")
        assert isinstance(identity, SherlockIdentity)
        assert identity.application_name == "sherlock"
        assert identity.application_id == canonical_sherlock_id("sherlock")

    def test_reproducible(self) -> None:
        assert sherlock_identity("sherlock") == sherlock_identity("sherlock")

    def test_identity_bundle_validates(self) -> None:
        identity = sherlock_identity("sherlock")
        assert validate_sherlock_identity(identity).valid
