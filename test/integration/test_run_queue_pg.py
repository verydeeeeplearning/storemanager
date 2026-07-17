"""PostgresRunQueue — DB-as-queue claim/lease 멱등 (PLAN_34 §3.3 · IMPL_TRAJECTORY A1).

`deploy.contracts.InMemoryRunQueue` 계약을 실 Postgres(graph_runs lease_owner/lease_expires_at)로
재현한다: lease 기반 이중 claim 0, visibility timeout 재claim, 완료/재큐, 테넌트 격리(RLS).
DB 미가용 시 graceful skip.
"""

import uuid
from dataclasses import asdict

import pytest
from psycopg.types.json import Jsonb
from src.infrastructure.kernel.run_queue import PostgresRunQueue

from test.builders import make_identity, make_policy
from test.conftest import DB_STORE_A, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration


def _seed_run(pg_admin, tenant_id, *, status="created"):
    run_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) VALUES (%s, %s, 0, %s)",
        (run_id, tenant_id, status),
    )
    return run_id


def _expire_lease(pg_admin, run_id: str) -> None:
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at = now() - interval '1 min' WHERE run_id = %s",
        (run_id,),
    )


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )


def test_claim_due_then_excludes_leased(_seed, pg_admin, app_conn_factory, scope_a):
    r1 = _seed_run(pg_admin, DB_TENANT_A)
    r2 = _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory)

    claims = q.claim_due("tick-a", scope_a, limit=10)
    assert all(c.lease_owner == "tick-a" for c in claims)
    first = {c.run_id for c in claims}
    second = {c.run_id for c in q.claim_due("tick-b", scope_a, limit=10)}

    assert first == {r1, r2}  # 처음엔 둘 다 claim
    assert second == set()  # lease 유효 → 이중 claim 0


def test_visibility_timeout_reclaims(_seed, pg_admin, app_conn_factory, scope_a):
    r1 = _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory)
    assert {c.run_id for c in q.claim_due("tick-a", scope_a)} == {r1}
    assert q.claim_due("tick-b", scope_a) == ()  # 아직 lease 유효

    # lease 만료 시뮬레이션 → 다른 워커가 재claim
    _expire_lease(pg_admin, r1)
    reclaimed = q.claim_due("tick-b", scope_a)
    assert tuple(c.run_id for c in reclaimed) == (r1,)


def test_complete_marks_terminal_and_unclaimable(_seed, pg_admin, app_conn_factory, scope_a):
    r1 = _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory)
    [claim] = q.claim_due("tick-a", scope_a)
    assert q.complete(
        r1,
        scope_a,
        worker_id="tick-a",
        run_version=claim.run_version,
        termination_reason="completed",
    )

    # 만료시켜도 terminal이면 재claim 0
    _expire_lease(pg_admin, r1)
    assert q.claim_due("tick-b", scope_a) == ()


def test_complete_maps_reason_to_terminal_status(_seed, pg_admin, app_conn_factory, scope_a):
    # F-D-4: 종료 reason → 동명 terminal status. budget/drift가 거짓 'completed'로 뭉치지 않는다.
    q = PostgresRunQueue(app_conn_factory)
    cases = {
        "completed": "completed",
        "budget_exhausted": "budget_exhausted",
        "policy_drift": "policy_drift",
        "approval_rejected": "approval_rejected",
        "weird_reason": "completed",  # 미매핑 → COMPLETED 기본
    }
    for reason, expected_status in cases.items():
        run_id = _seed_run(pg_admin, DB_TENANT_A)
        [claim] = q.claim_due("tick-a", scope_a)
        assert q.complete(
            run_id,
            scope_a,
            worker_id="tick-a",
            run_version=claim.run_version,
            termination_reason=reason,
        )
        row = pg_admin.execute(
            "SELECT status, termination_reason FROM graph_runs WHERE run_id = %s", (run_id,)
        ).fetchone()
        assert row["status"] == expected_status
        assert row["termination_reason"] == reason


def test_release_requeues_for_next_tick(_seed, pg_admin, app_conn_factory, scope_a):
    r1 = _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory)
    [claim] = q.claim_due("tick-a", scope_a)
    assert q.release(
        r1,
        scope_a,
        worker_id="tick-a",
        run_version=claim.run_version,
    )

    assert {c.run_id for c in q.claim_due("tick-b", scope_a)} == {r1}


def test_renew_extends_live_lease_without_changing_fencing_generation(
    _seed, pg_admin, app_conn_factory, scope_a
):
    run_id = _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory, lease_seconds=600)
    [claim] = q.claim_due("tick-a", scope_a)
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at = now() + interval '1 min' "
        "WHERE run_id = %s",
        (run_id,),
    )

    assert q.renew(
        run_id,
        scope_a,
        worker_id="tick-a",
        run_version=claim.run_version,
    )
    row = pg_admin.execute(
        "SELECT run_version, lease_expires_at > now() + interval '9 min' AS extended "
        "FROM graph_runs WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    assert row == {"run_version": claim.run_version, "extended": True}


def test_expired_owner_cannot_renew_or_transition(
    _seed, pg_admin, app_conn_factory, scope_a
):
    run_id = _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory)
    [claim] = q.claim_due("tick-a", scope_a)
    _expire_lease(pg_admin, run_id)

    kwargs = {"worker_id": "tick-a", "run_version": claim.run_version}
    assert not q.renew(run_id, scope_a, **kwargs)
    assert not q.release(run_id, scope_a, **kwargs)
    assert not q.park_waiting(run_id, scope_a, **kwargs)
    assert not q.complete(run_id, scope_a, termination_reason="completed", **kwargs)


def test_claim_exclusion_prevents_same_request_from_reclaiming_released_run(
    _seed, pg_admin, app_conn_factory, scope_a
):
    _seed_run(pg_admin, DB_TENANT_A)
    _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory)
    [first] = q.claim_due("tick-a", scope_a, limit=1)
    assert q.release(
        first.run_id,
        scope_a,
        worker_id="tick-a",
        run_version=first.run_version,
    )

    [second] = q.claim_due(
        "tick-a",
        scope_a,
        limit=1,
        exclude_run_ids=(first.run_id,),
    )
    assert second.run_id != first.run_id


def test_stale_worker_cannot_complete_after_reclaim(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory)
    [first] = q.claim_due("tick-a", scope_a)
    _expire_lease(pg_admin, run_id)
    [second] = q.claim_due("tick-b", scope_a)

    assert not q.complete(
        run_id,
        scope_a,
        worker_id="tick-a",
        run_version=first.run_version,
        termination_reason="completed",
    )
    row = pg_admin.execute(
        "SELECT status, termination_reason, lease_owner, run_version "
        "FROM graph_runs WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    assert row["status"] == "created"
    assert row["termination_reason"] is None
    assert row["lease_owner"] == "tick-b"
    assert row["run_version"] == second.run_version


def test_stale_worker_cannot_release_after_reclaim(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory)
    [first] = q.claim_due("tick-a", scope_a)
    _expire_lease(pg_admin, run_id)
    [second] = q.claim_due("tick-b", scope_a)

    assert not q.release(
        run_id,
        scope_a,
        worker_id="tick-a",
        run_version=first.run_version,
    )
    row = pg_admin.execute(
        "SELECT status, lease_owner, lease_expires_at, run_version "
        "FROM graph_runs WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    assert row["status"] == "created"
    assert row["lease_owner"] == "tick-b"
    assert row["lease_expires_at"] is not None
    assert row["run_version"] == second.run_version


def test_stale_worker_cannot_park_waiting_after_reclaim(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory)
    [first] = q.claim_due("tick-a", scope_a)
    _expire_lease(pg_admin, run_id)
    [second] = q.claim_due("tick-b", scope_a)

    assert not q.park_waiting(
        run_id,
        scope_a,
        worker_id="tick-a",
        run_version=first.run_version,
    )
    row = pg_admin.execute(
        "SELECT status, lease_owner, run_version FROM graph_runs WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    assert row["status"] == "created"
    assert row["lease_owner"] == "tick-b"
    assert row["run_version"] == second.run_version


def test_waiting_approval_not_claimed(_seed, pg_admin, app_conn_factory, scope_a):
    """HITL 대기(waiting_approval) run은 tick이 claim하지 않는다(사람 게이트)."""
    _seed_run(pg_admin, DB_TENANT_A, status="waiting_approval")
    q = PostgresRunQueue(app_conn_factory)
    assert q.claim_due("tick-a", scope_a) == ()


@pytest.mark.parametrize("schema_version", (1, 2))
def test_contract_terminalizes_pre_v3_without_leasing_it(
    _seed, pg_admin, app_conn_factory, scope_a, schema_version
):
    run_id = str(uuid.uuid4())
    identity = asdict(
        make_identity(tenant_id=DB_TENANT_A, store_id=DB_STORE_A, run_id=run_id)
    )
    if schema_version == 1:
        identity.pop("executable_digest", None)
    with pg_admin.transaction():
        pg_admin.execute("SET LOCAL session_replication_role = replica")
        pg_admin.execute(
            "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status,"
            "capability,runtime_identity,policy_snapshot,snapshot_schema_version) "
            "VALUES (%s,%s,%s,0,'created','mon03',%s,%s,%s)",
            (
                run_id,
                DB_TENANT_A,
                DB_STORE_A,
                Jsonb(identity),
                Jsonb(asdict(make_policy(tenant_id=DB_TENANT_A))),
                schema_version,
            ),
        )

    assert PostgresRunQueue(app_conn_factory).claim_due("tick-v2", scope_a) == ()
    row = pg_admin.execute(
        "SELECT status,termination_reason,lease_owner FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    assert row == {
        "status": "failed",
        "termination_reason": "version_unavailable",
        "lease_owner": None,
    }


def test_tenant_isolated_claim(_seed, pg_admin, app_conn_factory, scope_a):
    """tenant A run은 tenant B 스코프로 claim 불가(RLS)."""
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    r_a = _seed_run(pg_admin, DB_TENANT_A)
    q = PostgresRunQueue(app_conn_factory)
    scope_b = GucTenantScope(DB_TENANT_B)
    assert q.claim_due("tick-b", scope_b) == ()  # B는 A run 못 봄
    assert {c.run_id for c in q.claim_due("tick-a", scope_a)} == {r_a}
