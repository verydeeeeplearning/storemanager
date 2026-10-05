"""PLAN68 K06: a due wakeup occurrence is claimed once, and only a recheck may stay in monitoring.

The commitment comes from the real resume-monitoring API (K05). Its fixed clock is in the past,
so the commitment is already due by the database clock the claim trigger uses.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from src.domain.entities.wakeup_claim import (
    WakeupClaimStatus,
    hold_claim_for_attention,
    release_claim,
)
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import (
    PostgresWakeupClaims,
    db_now,
)
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.integration.test_manager_next_check_owner_pg import _commitments, _resume, _seed

pytestmark = pytest.mark.integration


@pytest.fixture
def due(pg_admin, app_conn_factory, seed_tenants):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)
    [commitment] = _commitments(pg_admin, case.case_id)
    return {"tenant": case.tenant_id, "case": case, "commitment": commitment}


@contextmanager
def _tx(app_conn_factory, tenant: str) -> Iterator[Any]:
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            yield cur


def _claim(app_conn_factory, tenant, owner="tick-a:1", **kwargs):
    with _tx(app_conn_factory, tenant) as cur:
        return PostgresWakeupClaims().claim_due_in_transaction(
            cur, tenant, owner=owner, lease_seconds=kwargs.pop("lease", 60), limit=10, **kwargs
        )


def _row(pg_admin, commitment_id) -> dict:
    with pg_admin.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM agent_wakeup_claims WHERE commitment_id=%s", (commitment_id,))
        return cur.fetchone()


def test_a_due_commitment_is_claimed_once_and_a_live_lease_hides_it(due, app_conn_factory):
    [first] = _claim(app_conn_factory, due["tenant"])
    assert str(first.commitment.commitment_id) == str(due["commitment"]["commitment_id"])
    assert first.stored.claim.status is WakeupClaimStatus.CLAIMED
    assert (first.stored.claim.claim_generation, first.stored.version) == (1, 1)
    assert _claim(app_conn_factory, due["tenant"], owner="tick-b:2") == []


def test_two_workers_racing_get_the_occurrence_exactly_once(due, app_conn_factory, pg_admin):
    claims = PostgresWakeupClaims()
    with _tx(app_conn_factory, due["tenant"]) as held:
        first = claims.claim_due_in_transaction(
            held, due["tenant"], owner="tick-a:1", lease_seconds=60, limit=10
        )
        # The first transaction still holds the commitment row; the second skips it.
        second = _claim(app_conn_factory, due["tenant"], owner="tick-b:2")
    assert len(first) == 1 and second == []
    assert _row(pg_admin, due["commitment"]["commitment_id"])["lease_owner"] == "tick-a:1"


def test_a_released_claim_is_reclaimed_with_the_next_generation(due, app_conn_factory):
    [first] = _claim(app_conn_factory, due["tenant"])
    claims = PostgresWakeupClaims()
    with _tx(app_conn_factory, due["tenant"]) as cur:
        released = release_claim(
            first.stored.claim,
            owner="tick-a:1",
            generation=1,
            error_code="run_unavailable",
            now=db_now(cur),
        )
        claims.save_in_transaction(cur, released, first.stored)
    [second] = _claim(app_conn_factory, due["tenant"], owner="tick-b:2")
    assert (second.stored.claim.claim_generation, second.stored.claim.attempts) == (2, 2)
    assert second.stored.claim.lease_owner == "tick-b:2"


def test_spent_attempts_close_the_claim_for_a_person(due, app_conn_factory):
    claims = PostgresWakeupClaims()
    [current] = _claim(app_conn_factory, due["tenant"], max_attempts=1)
    with _tx(app_conn_factory, due["tenant"]) as cur:
        released = release_claim(
            current.stored.claim,
            owner="tick-a:1",
            generation=1,
            error_code="run_unavailable",
            now=db_now(cur),
        )
        claims.save_in_transaction(cur, released, current.stored)
    [closed] = _claim(app_conn_factory, due["tenant"], owner="tick-b:2", max_attempts=1)
    assert closed.stored.claim.status is WakeupClaimStatus.ATTENTION
    assert closed.stored.claim.error_code == "attempt_limit"
    # Q03: admission was durably spent before handover. A failed handover remains unresolved,
    # but another worker cannot immediately occupy the next pass with the same old attention.
    assert closed.stored.claim.attention_attempts == 1
    assert closed.stored.claim.attention_retry_at is not None
    assert _claim(app_conn_factory, due["tenant"], owner="tick-c:3") == []


def test_a_stale_version_cannot_overwrite_a_newer_claim(due, app_conn_factory):
    [first] = _claim(app_conn_factory, due["tenant"])
    claims = PostgresWakeupClaims()
    with _tx(app_conn_factory, due["tenant"]) as cur:
        claims.save_in_transaction(
            cur,
            hold_claim_for_attention(first.stored.claim, error_code="owner_access_lost"),
            first.stored,
        )
    with pytest.raises(ManagerCaseConflict), _tx(app_conn_factory, due["tenant"]) as cur:
        claims.save_in_transaction(
            cur,
            hold_claim_for_attention(first.stored.claim, error_code="run_failed"),
            first.stored,
        )


def test_another_tenant_sees_and_claims_nothing(due, app_conn_factory, seed_tenants):
    _claim(app_conn_factory, due["tenant"])
    other = seed_tenants["tenant_b"]
    with _tx(app_conn_factory, other) as cur:
        cur.execute("SELECT count(*) n FROM agent_wakeup_claims")
        assert cur.fetchone()["n"] == 0
    assert _claim(app_conn_factory, other) == []


@pytest.mark.parametrize(
    "sql",
    [
        # a claim never starts past generation 1, and never for a commitment that is not due
        "UPDATE agent_wakeup_claims SET status='done',run_id=NULL,version=version+1 "
        "WHERE commitment_id=%(c)s",
        "UPDATE agent_wakeup_claims SET status='claimed',claim_generation=claim_generation+1,"
        "attempts=attempts+1,version=version+1 WHERE commitment_id=%(c)s",
        "DELETE FROM agent_wakeup_claims WHERE commitment_id=%(c)s",
        "UPDATE agent_wakeup_claims SET attempts=attempts+5,version=version+1,"
        "lease_until=lease_until-interval '1 second' WHERE commitment_id=%(c)s",
    ],
)
def test_the_database_rejects_moves_the_domain_does_not_make(due, app_conn_factory, sql):
    _claim(app_conn_factory, due["tenant"])
    with pytest.raises(psycopg.Error), _tx(app_conn_factory, due["tenant"]) as cur:
        cur.execute(sql, {"c": str(due["commitment"]["commitment_id"])})


def test_the_database_rejects_a_claim_of_a_commitment_that_is_not_due(due, pg_admin):
    with pytest.raises(psycopg.Error), pg_admin.transaction():
        pg_admin.execute(
            "UPDATE agent_wakeup_commitments SET status='cancelled',closed_at=now(),"
            "version=version+1,reason_code='owner_stopped' WHERE commitment_id=%s",
            (due["commitment"]["commitment_id"],),
        )
        pg_admin.execute(
            "INSERT INTO agent_wakeup_claims(tenant_id,commitment_id,status,claim_generation,"
            "attempts,lease_owner,lease_until,version,created_at,updated_at) "
            "VALUES (%s,%s,'claimed',1,1,'x',now()+interval '1 minute',1,now(),now())",
            (due["tenant"], due["commitment"]["commitment_id"]),
        )


def _case_update(pg_admin, case_id, assignments: str, params: tuple = ()) -> None:
    pg_admin.execute(
        f"UPDATE manager_cases SET {assignments},version=version+1 WHERE case_id=%s",
        (*params, case_id),
    )


def test_a_monitoring_case_may_only_move_its_next_check_while_staying_in_monitoring(due, pg_admin):
    """Only a recheck that also supersedes the ledger commitment may stay in monitoring."""
    case_id = due["case"].case_id
    row = pg_admin.execute(
        "SELECT next_check_at FROM manager_cases WHERE case_id=%s", (case_id,)
    ).fetchone()
    later = row["next_check_at"] + timedelta(hours=4)
    with pg_admin.transaction(), pg_admin.cursor(row_factory=dict_row) as cur:
        _case_update(
            cur,
            case_id,
            "next_check_at=%s,evidence_refs=evidence_refs||%s",
            (later, [f"manager-work-evidence:{uuid4()}"]),
        )
        moved = replace(due["case"], lifecycle=CaseLifecycle.MONITORING, next_check_at=later)
        PostgresWakeupLedger(lambda: pg_admin).schedule_case_monitoring_in_transaction(
            cur,
            moved,
            source_ref=f"wakeup-recheck:{uuid4()}",
            created_by="manager-recheck",
            now=row["next_check_at"],
        )
    [active] = [c for c in _commitments(pg_admin, case_id) if c["status"] == "active"]
    assert active["due_at"] == later
    for assignments, params in (
        # moving only the case's next check, without the ledger, is drift (K05 invariant)
        ("next_check_at=next_check_at+interval '1 hour'", ()),
        ("next_check_at=next_check_at+interval '1 hour',title=title||' changed'", ()),
        ("next_check_at=NULL", ()),
        ("severity=severity", ()),
        ("evidence_refs='{}'::text[],next_check_at=next_check_at+interval '1 hour'", ()),
    ):
        with pytest.raises(psycopg.Error), pg_admin.transaction():
            _case_update(pg_admin, case_id, assignments, params)


@pytest.mark.security
def test_the_owner_lookup_answers_only_the_worker_for_a_claimed_occurrence(due, app_conn_factory):
    """0148: the SECURITY DEFINER lookup is narrower than the snapshot RLS it steps around."""
    tenant, commitment_id = due["tenant"], str(due["commitment"]["commitment_id"])
    lookup = "SELECT * FROM app.manager_recheck_owner(%s,%s)"
    with _tx(app_conn_factory, tenant) as cur:
        cur.execute(lookup, (tenant, commitment_id))
        assert cur.fetchall() == [], "no claim yet, so nothing is being consumed"
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant, str(uuid4()), "owner").apply(conn)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(lookup, (tenant, commitment_id))
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(str(uuid4())).apply(conn)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(lookup, (tenant, commitment_id))


def test_recheck_rounds_restart_after_a_person_resumes(due, pg_admin, app_conn_factory):
    """Only the unbroken run of recheck-made commitments counts toward the round limit."""
    first = due["commitment"]
    columns = [name for name in first if name not in {"version"}]

    def insert(source_ref: str, supersedes: Any) -> str:
        commitment_id = str(uuid4())
        values = {
            **{name: first[name] for name in columns},
            "commitment_id": commitment_id,
            "source_ref": source_ref,
            "supersedes_id": supersedes,
            "status": "superseded",
            "closed_at": first["created_at"],
        }
        pg_admin.execute(
            f"INSERT INTO agent_wakeup_commitments({','.join(values)},version) "
            f"VALUES ({','.join(['%s'] * len(values))},2)",
            tuple(values.values()),
        )
        return commitment_id

    # Bypass the binding triggers only to build a history the counting query reads.
    pg_admin.execute("SET session_replication_role=replica")
    try:
        a = str(first["commitment_id"])
        b = insert(f"wakeup-recheck:{a}", a)
        c = insert(f"wakeup-recheck:{b}", b)
        d = insert("case-event:person-resumed-again", c)
        e = insert(f"wakeup-recheck:{d}", d)
    finally:
        pg_admin.execute("SET session_replication_role=DEFAULT")
    ledger = PostgresWakeupLedger(app_conn_factory)
    with _tx(app_conn_factory, due["tenant"]) as cur:
        rounds = {
            name: ledger.consecutive_rounds_in_transaction(
                cur, ledger.get_in_transaction(cur, due["tenant"], value), "wakeup-recheck:"
            )
            for name, value in {"a": a, "b": b, "c": c, "d": d, "e": e}.items()
        }
    assert rounds == {"a": 0, "b": 1, "c": 2, "d": 0, "e": 1}


def test_advanced_rounds_count_and_keep_the_interval_before_the_advance(
    due, pg_admin, app_conn_factory
):
    """PLAN68 K07 (user decision 2026-10-05): a source-event commitment is a round, and the
    next round after it returns to the interval that was in force before the advance."""
    first = due["commitment"]
    columns = [name for name in first if name not in {"version"}]
    base = first["created_at"]

    def insert(source_ref: str, supersedes: Any, interval: timedelta) -> str:
        commitment_id = str(uuid4())
        values = {
            **{name: first[name] for name in columns},
            "commitment_id": commitment_id,
            "source_ref": source_ref,
            "supersedes_id": supersedes,
            "status": "superseded",
            "created_at": base,
            "due_at": base + interval,
            "closed_at": base + interval,
        }
        pg_admin.execute(
            f"INSERT INTO agent_wakeup_commitments({','.join(values)},version) "
            f"VALUES ({','.join(['%s'] * len(values))},2)",
            tuple(values.values()),
        )
        return commitment_id

    pg_admin.execute("SET session_replication_role=replica")
    try:
        a = str(first["commitment_id"])
        b = insert(f"wakeup-recheck:{a}", a, timedelta(hours=4))
        c = insert(f"source-event:{uuid4()}:{first['subject_id']}", b, timedelta(seconds=1))
        d = insert(f"source-event:{uuid4()}:{first['subject_id']}", c, timedelta(seconds=1))
        e = insert(f"wakeup-recheck:{d}", d, timedelta(hours=4))
        alone = insert(f"source-event:{uuid4()}:{first['subject_id']}", None, timedelta(seconds=1))
    finally:
        pg_admin.execute("SET session_replication_role=DEFAULT")
    ledger = PostgresWakeupLedger(app_conn_factory)
    with _tx(app_conn_factory, due["tenant"]) as cur:

        def get(value):
            return ledger.get_in_transaction(cur, due["tenant"], value)

        rounds = {
            name: ledger.consecutive_rounds_in_transaction(
                cur, get(value), "wakeup-recheck:", "source-event:"
            )
            for name, value in {"a": a, "b": b, "c": c, "d": d, "e": e}.items()
        }
        intervals = {
            name: ledger.recheck_interval_in_transaction(
                cur, get(value), advanced_prefix="source-event:"
            )
            for name, value in {"b": b, "c": c, "d": d, "e": e, "alone": alone}.items()
        }
        only_rechecks = ledger.consecutive_rounds_in_transaction(cur, get(e), "wakeup-recheck:")
    assert rounds == {"a": 0, "b": 1, "c": 2, "d": 3, "e": 4}
    assert only_rechecks == 1, "the K06-only count still stops at an advanced commitment"
    assert intervals == {
        "b": timedelta(hours=4),
        "c": timedelta(hours=4),
        "d": timedelta(hours=4),
        "e": timedelta(hours=4),
        "alone": None,
    }
