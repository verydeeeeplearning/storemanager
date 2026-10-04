"""PLAN68 K05: the wakeup ledger is the single owner of a case's next check.

`manager_cases.next_check_at` is a projection. These tests drive the real API and Postgres and
read the ledger with an app-role connection where visibility matters.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import CaseChange
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.persistence.manager_case_repository import (
    ManagerCaseConflict,
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 7, 14, 3, 0, tzinfo=UTC)
_OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
_AUTH = {"Authorization": "Bearer owner"}


def _seed(pg_admin, app_conn_factory, seed_tenants, *, lifecycle=CaseLifecycle.NEEDS_TAKEOVER):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), tenant_id, _OWNER, store_id),
    )
    opened = make_case_change(tenant_id, store_id, source_fingerprint=uuid4().hex * 2)
    case = PostgresManagerCaseRepository(app_conn_factory).create(
        CaseChange(
            # No linked run/approval/outbox: takeover then has nothing to stop but the case.
            case=replace(
                opened.case, lifecycle=lifecycle, run_refs=(), approval_refs=(), outbox_refs=()
            ),
            event=opened.event,
        ),
        GucTenantScope(tenant_id),
        store_id=store_id,
    )
    identity = ProductIdentity(tenant_id, _OWNER, "owner", store_id)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda _token: identity,
        manager_service=PostgresManagerService(app_conn_factory, now=lambda: _NOW),
    )
    return TestClient(app), case


def _resume_body(next_check_at: str, *, key: str = "k05-resume", version: int = 1) -> dict:
    return {
        "expected_case_version": version,
        "idempotency_key": key,
        "actor_intent": "watch the stopped work again later",
        "client_observed_at": _NOW.isoformat(),
        "monitoring_ref": "monitoring:case:k05",
        "next_check_at": next_check_at,
        "evidence_refs": ["evidence:k05"],
    }


def _resume(client, case, next_check_at=None, **kwargs):
    when = next_check_at or (_NOW + timedelta(hours=2)).isoformat()
    response = client.post(
        f"/v1/manager/cases/{case.case_id}/resume-monitoring",
        headers=_AUTH,
        json=_resume_body(when, **kwargs),
    )
    assert response.status_code == 200, response.text
    return response


def _commitments(pg_admin, case_id: str) -> list[dict]:
    with pg_admin.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM agent_wakeup_commitments WHERE subject_id=%s "
            "ORDER BY created_at,version",
            (case_id,),
        )
        return cur.fetchall()


def _detail(client, case) -> dict:
    response = client.get(f"/v1/manager/cases/{case.case_id}", headers=_AUTH)
    assert response.status_code == 200, response.text
    return response.json()


def test_resume_registers_one_active_commitment_that_the_detail_traces(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    due = _NOW + timedelta(hours=2)
    _resume(client, case, due.isoformat())
    _resume(client, case, due.isoformat())  # replay converges

    rows = _commitments(pg_admin, case.case_id)
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "active"
    assert row["purpose"] == "case_monitoring_recheck"
    assert row["due_at"] == due
    assert row["source_ref"].startswith("case-event:")
    assert row["created_by"] == _OWNER
    detail = _detail(client, case)
    assert detail["next_check_state"] == "scheduled"
    assert detail["next_check_commitment_id"] == str(row["commitment_id"])


def test_a_case_next_check_without_a_commitment_is_reported_unregistered(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants, lifecycle=CaseLifecycle.PLANNED)
    assert case.next_check_at is not None
    detail = _detail(client, case)
    assert detail["next_check_state"] == "unregistered"
    assert detail["next_check_commitment_id"] is None


def test_leaving_monitoring_cancels_the_commitment_in_the_same_transaction(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)
    takeover = client.post(
        f"/v1/manager/cases/{case.case_id}/takeover",
        headers=_AUTH,
        json={
            "expected_case_version": 2,
            "idempotency_key": "k05-takeover",
            "actor_intent": "stop watching",
            "client_observed_at": _NOW.isoformat(),
        },
    )
    assert takeover.status_code == 200, takeover.text
    assert takeover.json()["lifecycle"] == "needs_takeover"

    rows = _commitments(pg_admin, case.case_id)
    assert [row["status"] for row in rows] == ["cancelled"]
    assert rows[0]["reason_code"] == "case_left_monitoring"
    assert rows[0]["version"] == 2
    # The case keeps its old next_check_at, so the screen must not call it scheduled.
    assert _detail(client, case)["next_check_state"] == "unregistered"


def test_resuming_again_after_takeover_cancels_then_registers_a_new_commitment(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)
    takeover = client.post(
        f"/v1/manager/cases/{case.case_id}/takeover",
        headers=_AUTH,
        json={
            "expected_case_version": 2,
            "idempotency_key": "k05-takeover-2",
            "actor_intent": "stop watching",
            "client_observed_at": _NOW.isoformat(),
        },
    )
    assert takeover.status_code == 200, takeover.text
    later = _NOW + timedelta(days=1)
    _resume(client, case, later.isoformat(), key="k05-resume-2", version=3)

    rows = _commitments(pg_admin, case.case_id)
    assert [row["status"] for row in rows] == ["cancelled", "active"]
    assert rows[1]["due_at"] == later
    assert _detail(client, case)["next_check_commitment_id"] == str(rows[1]["commitment_id"])


def test_a_direct_next_check_edit_on_a_monitoring_case_is_rejected(
    pg_admin, app_conn_factory, seed_tenants
):
    """Drift is prevented, not only detected: the lifecycle guard forbids a monitoring case
    from updating itself, so a legacy writer cannot move next_check_at under the ledger.
    The detection rule (`next_check_state` MISMATCH) is covered by the domain unit test."""
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)
    with pytest.raises(psycopg.errors.CheckViolation):
        pg_admin.execute(
            "UPDATE manager_cases SET next_check_at=next_check_at+interval '1 hour',"
            "version=version+1 WHERE case_id=%s",
            (case.case_id,),
        )
    detail = _detail(client, case)
    assert detail["next_check_state"] == "scheduled"
    assert detail["next_check_commitment_id"] is not None


def test_kst_and_utc_spellings_store_the_same_instant(pg_admin, app_conn_factory, seed_tenants):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case, "2026-07-15T00:00:00+09:00")
    rows = _commitments(pg_admin, case.case_id)
    assert rows[0]["due_at"] == datetime(2026, 7, 14, 15, 0, tzinfo=UTC)
    assert _detail(client, case)["next_check_state"] == "scheduled"


def test_concurrent_schedules_for_the_same_purpose_leave_one_active(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)
    monitoring = PostgresManagerCaseRepository(app_conn_factory).load(
        case.case_id, GucTenantScope(case.tenant_id), store_id=case.store_id
    )
    ledger = PostgresWakeupLedger(app_conn_factory)
    scope = GucTenantScope(case.tenant_id)
    first_holds = threading.Event()
    release_first = threading.Event()
    outcomes: dict[str, object] = {}

    def schedule(name: str, source_ref: str, *, hold: bool) -> None:
        try:
            with app_conn_factory() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    ledger.schedule_case_monitoring_in_transaction(
                        cur,
                        monitoring,
                        source_ref=source_ref,
                        created_by=_OWNER,
                        now=_NOW + timedelta(seconds=1),
                    )
                    if hold:
                        first_holds.set()
                        release_first.wait(10)
            outcomes[name] = "committed"
        except ManagerCaseConflict as exc:
            outcomes[name] = exc

    first = threading.Thread(target=schedule, args=("first", "k05:race:1"), kwargs={"hold": True})
    first.start()
    assert first_holds.wait(10)
    second = threading.Thread(
        target=schedule, args=("second", "k05:race:2"), kwargs={"hold": False}
    )
    second.start()
    second.join(1)
    assert second.is_alive(), "the second schedule must wait for the first transaction"
    release_first.set()
    first.join(10)
    second.join(10)

    assert outcomes["first"] == "committed"
    assert isinstance(outcomes["second"], ManagerCaseConflict)
    statuses = [row["status"] for row in _commitments(pg_admin, case.case_id)]
    assert statuses.count("active") == 1
    assert statuses.count("superseded") == 1


def _app_cursor(app_conn_factory, tenant_id: str):
    conn = app_conn_factory()
    GucTenantScope(tenant_id).apply(conn)
    return conn


@pytest.mark.parametrize(
    "mutation",
    [
        "UPDATE agent_wakeup_commitments SET due_at=due_at+interval '1 hour' WHERE subject_id=%s",
        "DELETE FROM agent_wakeup_commitments WHERE subject_id=%s",
    ],
)
def test_app_role_cannot_rewrite_or_delete_a_commitment(
    pg_admin, app_conn_factory, seed_tenants, mutation
):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)
    with _app_cursor(app_conn_factory, case.tenant_id) as conn:
        # Positive control: the app role sees the row it is about to try to change.
        assert (
            conn.execute(
                "SELECT count(*) FROM agent_wakeup_commitments WHERE subject_id=%s", (case.case_id,)
            ).fetchone()[0]
            == 1
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(mutation, (case.case_id,))


@pytest.mark.parametrize("variant", ["not_monitoring", "due_mismatch", "responsibility"])
def test_raw_app_insert_must_bind_to_the_monitoring_case(
    pg_admin, app_conn_factory, seed_tenants, variant
):
    lifecycle = (
        CaseLifecycle.PLANNED if variant == "not_monitoring" else CaseLifecycle.NEEDS_TAKEOVER
    )
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants, lifecycle=lifecycle)
    if variant != "not_monitoring":
        _resume(client, case)
    due = {
        "not_monitoring": case.next_check_at,
        "due_mismatch": _NOW + timedelta(hours=5),
        "responsibility": _NOW + timedelta(hours=2),
    }[variant]
    kind = "responsibility" if variant == "responsibility" else "manager_case"
    with _app_cursor(app_conn_factory, case.tenant_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO agent_wakeup_commitments(tenant_id,commitment_id,subject_kind,"
                "subject_id,store_id,purpose,due_at,status,version,source_ref,reason_code,"
                "created_by,created_at) VALUES (%s,%s,%s,%s,%s,'case_monitoring_recheck',%s,"
                "'active',1,%s,'monitoring_resumed',%s,%s)",
                (
                    case.tenant_id,
                    str(uuid4()),
                    kind,
                    case.case_id,
                    case.store_id,
                    due,
                    f"raw:{variant}",
                    _OWNER,
                    _NOW,
                ),
            )


def test_another_tenant_sees_no_commitment(pg_admin, app_conn_factory, seed_tenants):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)
    with _app_cursor(app_conn_factory, case.tenant_id) as conn:
        own = conn.execute("SELECT count(*) FROM agent_wakeup_commitments").fetchone()[0]
    with _app_cursor(app_conn_factory, seed_tenants["tenant_b"]) as conn:
        other = conn.execute("SELECT count(*) FROM agent_wakeup_commitments").fetchone()[0]
    assert (own, other) == (1, 0)


def test_a_closed_case_shows_no_next_check(pg_admin, app_conn_factory, seed_tenants):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants, lifecycle=CaseLifecycle.FAILED)
    assert case.next_check_at is not None
    detail = _detail(client, case)
    assert detail["next_check_state"] == "none"
    assert detail["next_check_commitment_id"] is None


def test_a_rejected_schedule_rolls_back_the_case_change(pg_admin, app_conn_factory, seed_tenants):
    """The ledger write shares the case transaction: beyond the horizon, nothing changes."""
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    response = client.post(
        f"/v1/manager/cases/{case.case_id}/resume-monitoring",
        headers=_AUTH,
        json=_resume_body((_NOW + timedelta(days=400)).isoformat()),
    )
    assert response.status_code == 422, response.text
    row = pg_admin.execute(
        "SELECT lifecycle,version FROM manager_cases WHERE case_id=%s", (case.case_id,)
    ).fetchone()
    assert (row["lifecycle"], row["version"]) == ("needs_takeover", 1)
    assert _commitments(pg_admin, case.case_id) == []


def test_repository_replay_of_the_same_source_returns_the_same_commitment(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)
    monitoring = PostgresManagerCaseRepository(app_conn_factory).load(
        case.case_id, GucTenantScope(case.tenant_id), store_id=case.store_id
    )
    source_ref = _commitments(pg_admin, case.case_id)[0]["source_ref"]
    ledger = PostgresWakeupLedger(app_conn_factory)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(case.tenant_id).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            replayed = ledger.schedule_case_monitoring_in_transaction(
                cur, monitoring, source_ref=source_ref, created_by=_OWNER, now=_NOW
            )
    rows = _commitments(pg_admin, case.case_id)
    assert len(rows) == 1
    assert replayed.commitment_id == str(rows[0]["commitment_id"])
