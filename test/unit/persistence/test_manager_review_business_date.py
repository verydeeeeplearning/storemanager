"""PLAN68 U04: the review card's business date comes only from the exact bound evidence.

A fake cursor stands in for the RLS-filtered read, so these pin the selection rules: the
exact basis version, one date or none, and nothing invented when evidence is unreadable.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

from src.domain.entities.manager_next_action import ManagerActionBasis
from src.infrastructure.persistence.manager_intent_repository import (
    PostgresManagerIntentRepository,
)
from test.unit.domain.test_manager_intent_contracts import draft

NOW = datetime.now(UTC)


class FakeCursor:
    """Returns the evidence rows an owner can see; records the ids it was asked for."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.asked: list[str] = []

    def execute(self, _sql: str, params: tuple[Any, ...]) -> None:
        self.asked = list(params[1])

    def fetchall(self) -> list[dict[str, Any]]:
        return [row for row in self.rows if row["evidence_id"] in self.asked]


def evidence_basis(evidence_id: str, version: int = 1) -> ManagerActionBasis:
    return ManagerActionBasis(
        f"manager-work-evidence:{evidence_id}", version, NOW, NOW + timedelta(hours=1)
    )


def with_basis(*basis: ManagerActionBasis):
    value = draft()
    return replace(value, payload=replace(value.payload, basis=basis))


def row(evidence_id: str, version: int, business_date: str | None) -> dict[str, Any]:
    return {
        "evidence_id": evidence_id,
        "evidence_version": version,
        "business_date": business_date,
    }


def dates(drafts, rows):
    return PostgresManagerIntentRepository._business_dates(
        FakeCursor(rows), str(uuid4()), tuple(drafts)
    )


def test_the_exact_basis_version_supplies_the_date():
    evidence = str(uuid4())
    value = with_basis(evidence_basis(evidence, 2))
    found = dates([value], [row(evidence, 1, "2026-07-01"), row(evidence, 2, "2026-07-16")])
    assert found == {value.intent_id: date(2026, 7, 16)}


def test_a_newer_or_older_version_is_not_borrowed():
    evidence = str(uuid4())
    value = with_basis(evidence_basis(evidence, 2))
    assert dates([value], [row(evidence, 3, "2026-07-16")]) == {}


def test_evidence_naming_two_dates_or_none_gives_no_date():
    first, second = str(uuid4()), str(uuid4())
    two = with_basis(evidence_basis(first), evidence_basis(second))
    assert dates([two], [row(first, 1, "2026-07-16"), row(second, 1, "2026-07-17")]) == {}
    undated = with_basis(evidence_basis(first))
    assert dates([undated], [row(first, 1, None)]) == {}


def test_unreadable_evidence_and_non_evidence_basis_give_no_date():
    evidence = str(uuid4())
    hidden = with_basis(evidence_basis(evidence))
    assert dates([hidden], []) == {}, "RLS-hidden or expired evidence is not a date"
    plain = draft()  # basis is a reviewed source, not work evidence
    cursor = FakeCursor([])
    assert PostgresManagerIntentRepository._business_dates(cursor, "t", (plain,)) == {}
    assert cursor.asked == [], "no evidence query without an evidence basis"
