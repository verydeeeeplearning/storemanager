"""PLAN68 K08-A: a model reassessment is reserved on the K05 ledger beside the recheck.

The same facts converge on one reservation, newer facts supersede an older one, the
reservation never moves the case's next check, and it is cancelled with the recheck when the
case leaves monitoring. The K06 recheck stage does not hand it out.
"""

from __future__ import annotations

import time
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from src.domain.entities.wakeup_commitment import CASE_REASSESSMENT
from src.domain.services.manager_reassessment import reassessment_source_ref
from src.infrastructure.persistence.manager_case_repository import (
    ManagerCaseConflict,
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_recheck_consumer import REASSESSMENT_DELAY

from test.integration.test_manager_next_check_owner_pg import _commitments
from test.integration.test_manager_wakeup_claims_pg import _claim, _tx
from test.integration.test_manager_wakeup_claims_pg import due as due

pytestmark = pytest.mark.integration

DIGEST_A = "a" * 64
DIGEST_B = "b" * 64


def _reserve(app_conn_factory, due: dict[str, Any], digest: str, origin: str | None = None) -> Any:
    origin = origin or str(due["commitment"]["commitment_id"])
    case_id, tenant = due["case"].case_id, due["tenant"]
    with _tx(app_conn_factory, tenant) as cur:
        case = PostgresManagerCaseRepository(app_conn_factory).lock_in_transaction(
            cur, case_id, GucTenantScope(tenant), store_id=due["case"].store_id
        )
        now = db_now(cur)
        return PostgresWakeupLedger(app_conn_factory).schedule_case_reassessment_in_transaction(
            cur,
            case,
            source_ref=reassessment_source_ref(case_id, origin, digest),
            due_at=now + REASSESSMENT_DELAY,
            created_by="manager-recheck",
            now=now,
        )


def _by_purpose(pg_admin, case_id: str, purpose: str) -> list[dict[str, Any]]:
    return [row for row in _commitments(pg_admin, case_id) if row["purpose"] == purpose]


def _leave_monitoring(app_conn_factory, due: dict[str, Any]) -> None:
    with _tx(app_conn_factory, due["tenant"]) as cur:
        cur.execute(
            "UPDATE manager_cases SET lifecycle='needs_takeover',next_check_at=NULL,"
            "version=version+1 WHERE case_id=%s",
            (due["case"].case_id,),
        )


def test_the_same_facts_converge_on_one_reservation(due, pg_admin, app_conn_factory):
    first = _reserve(app_conn_factory, due, DIGEST_A)
    again = _reserve(app_conn_factory, due, DIGEST_A)

    assert again.commitment_id == first.commitment_id
    [row] = _by_purpose(pg_admin, due["case"].case_id, CASE_REASSESSMENT)
    assert row["status"] == "active" and row["reason_code"] == "source_changed"


def test_newer_facts_supersede_the_older_reservation(due, pg_admin, app_conn_factory):
    first = _reserve(app_conn_factory, due, DIGEST_A)
    second = _reserve(app_conn_factory, due, DIGEST_B)

    rows = {
        str(r["commitment_id"]): r
        for r in _by_purpose(pg_admin, due["case"].case_id, CASE_REASSESSMENT)
    }
    assert rows[first.commitment_id]["status"] == "superseded"
    assert rows[second.commitment_id]["status"] == "active"
    assert str(rows[second.commitment_id]["supersedes_id"]) == first.commitment_id


def test_the_reservation_leaves_the_recheck_and_next_check_alone(due, pg_admin, app_conn_factory):
    before = due["commitment"]
    _reserve(app_conn_factory, due, DIGEST_A)

    [recheck] = _by_purpose(pg_admin, due["case"].case_id, "case_monitoring_recheck")
    assert (recheck["commitment_id"], recheck["status"]) == (before["commitment_id"], "active")
    with pg_admin.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT next_check_at FROM manager_cases WHERE case_id=%s", (due["case"].case_id,)
        )
        assert cur.fetchone()["next_check_at"] == before["due_at"]
    ledger = PostgresWakeupLedger(app_conn_factory)
    with _tx(app_conn_factory, due["tenant"]) as cur:
        current = ledger.get_in_transaction(cur, due["tenant"], str(before["commitment_id"]))
        rounds = ledger.consecutive_rounds_in_transaction(
            cur, current, "wakeup-recheck:", "source-event:"
        )
    assert rounds == 0, "a reservation is not a recheck round"


def test_the_recheck_stage_does_not_hand_out_a_reservation(due, app_conn_factory):
    reserved = _reserve(app_conn_factory, due, DIGEST_A)
    time.sleep(REASSESSMENT_DELAY.total_seconds() + 0.2)
    claimed = [c.commitment.commitment_id for c in _claim(app_conn_factory, due["tenant"])]
    assert reserved.commitment_id not in claimed


def test_leaving_monitoring_cancels_the_reservation_too(due, pg_admin, app_conn_factory):
    _reserve(app_conn_factory, due, DIGEST_A)
    _leave_monitoring(app_conn_factory, due)
    statuses = {
        row["purpose"]: row["status"] for row in _commitments(pg_admin, due["case"].case_id)
    }
    assert statuses == {"case_monitoring_recheck": "cancelled", CASE_REASSESSMENT: "cancelled"}


def test_a_case_that_is_not_monitoring_cannot_be_reserved(due, pg_admin, app_conn_factory):
    _leave_monitoring(app_conn_factory, due)
    with pytest.raises(ManagerCaseConflict):
        _reserve(app_conn_factory, due, DIGEST_A)
    assert _by_purpose(pg_admin, due["case"].case_id, CASE_REASSESSMENT) == []


@pytest.mark.security
def test_the_database_refuses_a_reservation_for_a_case_that_is_not_monitoring(
    due, app_conn_factory
):
    _leave_monitoring(app_conn_factory, due)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with _tx(app_conn_factory, due["tenant"]) as cur:
            cur.execute(
                "INSERT INTO agent_wakeup_commitments(tenant_id,commitment_id,subject_kind,"
                "subject_id,store_id,purpose,due_at,status,version,source_ref,reason_code,"
                "created_by,created_at) VALUES (%s,gen_random_uuid(),'manager_case',%s,%s,"
                "'case_reassessment',now()+interval '1 minute','active',1,%s,'source_changed',"
                "'x',now())",
                (
                    due["tenant"],
                    due["case"].case_id,
                    due["case"].store_id,
                    reassessment_source_ref(
                        due["case"].case_id, str(due["commitment"]["commitment_id"]), DIGEST_A
                    ),
                ),
            )


@pytest.mark.security
def test_another_tenant_does_not_see_the_reservation(due, app_conn_factory, seed_tenants):
    _reserve(app_conn_factory, due, DIGEST_A)
    with _tx(app_conn_factory, seed_tenants["tenant_b"]) as cur:
        cur.execute("SELECT count(*) AS n FROM agent_wakeup_commitments")
        assert cur.fetchone()["n"] == 0


def test_facts_that_come_back_in_a_later_round_are_reserved_again(due, pg_admin, app_conn_factory):
    """A -> B -> A: the last change is a new fact for the case even though A was judged once."""
    first = _reserve(app_conn_factory, due, DIGEST_A, origin=str(uuid4()))
    _reserve(app_conn_factory, due, DIGEST_B, origin=str(uuid4()))
    back = _reserve(app_conn_factory, due, DIGEST_A, origin=str(uuid4()))

    assert back.commitment_id != first.commitment_id
    active = [
        row
        for row in _by_purpose(pg_admin, due["case"].case_id, CASE_REASSESSMENT)
        if row["status"] == "active"
    ]
    assert [str(row["commitment_id"]) for row in active] == [back.commitment_id]
