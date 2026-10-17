"""PLAN_66 GOV-01~03 pure contract tests."""

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.governance import (
    counts_for_statuses,
    normalize_kinds,
    validate_digest,
)


def test_digest_requires_lowercase_sha256_reference() -> None:
    digest = "a" * 64
    assert validate_digest(digest) == digest
    with pytest.raises(InvalidValue):
        validate_digest("A" * 64)
    with pytest.raises(InvalidValue):
        validate_digest("a" * 63)


def test_resource_kinds_are_unique_and_allowlisted() -> None:
    assert normalize_kinds(
        ["sales", "sales", "attendance"], allowed=frozenset({"sales", "attendance"})
    ) == (
        "sales",
        "attendance",
    )
    with pytest.raises(InvalidValue):
        normalize_kinds(["unknown"], allowed=frozenset({"sales"}))


def test_purge_counts_must_reconcile_every_item() -> None:
    counts = counts_for_statuses(["completed", "held", "failed", "pending", "skipped"])
    assert counts.total == 5
    assert counts.completed == 2
    assert counts.status == "partial"
    with pytest.raises(InvalidValue):
        # The helper receives statuses, so an unknown bucket cannot disappear.
        counts_for_statuses(["completed", "not-a-status"])


def test_manager_records_are_inside_the_return_and_purge_boundary() -> None:
    from src.domain.services.governance import ALLOWED_MANIFEST_KINDS, ALLOWED_PURGE_KINDS

    assert {
        "manager_conversations",
        "manager_intents",
        "manager_cases",
        "manager_memory",
        "agent_workspace",
    } <= ALLOWED_MANIFEST_KINDS
    assert {
        "manager_conversation",
        "manager_intent",
        "manager_case",
        "manager_case_note",
        "manager_operational_output",
        "manager_memory",
        "agent_workspace",
    } <= ALLOWED_PURGE_KINDS
