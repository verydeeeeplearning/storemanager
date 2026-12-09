"""run_queue 동시성 characterization — SKIP LOCKED 클레임 격리 (PLAN_38 9C dyn-concurrency).

timing-독립 불변식만 단언(비-flaky): N 워커가 동시에 claim_due해도 (1) 같은 run을 두 워커가
claim하지 않고(FOR UPDATE SKIP LOCKED → disjoint), (2) 만료 lease는 재claim되며, (3) 테넌트 격리.
Barrier+ThreadPool로 최대 경합을 만들되 결과 불변식만 검사한다. PG 미가용 시 graceful skip.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from src.infrastructure.kernel.run_queue import PostgresRunQueue

from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))


def _seed_runs(pg_admin, n: int) -> set[str]:
    ids = set()
    for _ in range(n):
        rid = str(uuid.uuid4())
        pg_admin.execute(
            "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) "
            "VALUES (%s, %s, 0, 'created')",
            (rid, DB_TENANT_A),
        )
        ids.add(rid)
    return ids


def test_concurrent_claims_are_disjoint(_seed, pg_admin, app_conn_factory, scope_a):
    seeded = _seed_runs(pg_admin, 24)
    workers = 6
    queue = PostgresRunQueue(app_conn_factory)
    barrier = Barrier(workers)

    def _claim(worker_i: int) -> list[str]:
        barrier.wait()  # 최대 경합: 동시에 claim 진입
        return [c.run_id for c in queue.claim_due(f"w{worker_i}", scope_a, limit=10)]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        claimed_lists = list(pool.map(_claim, range(workers)))

    flat = [rid for lst in claimed_lists for rid in lst]
    # 불변식: 어떤 run도 두 번 claim되지 않는다(SKIP LOCKED 격리).
    assert len(flat) == len(set(flat)), "동일 run이 2개 워커에 claim됨(이중 처리)"
    # claim된 run은 전부 seed 집합에 속한다.
    assert set(flat) <= seeded


@pytest.mark.parametrize("prefer_nested_loop", [False, True], ids=["default", "nested-loop"])
def test_claim_limit_is_global_and_skips_locked_candidates(
    _seed, pg_admin, app_conn_factory, scope_a, prefer_nested_loop
):
    seeded = _seed_runs(pg_admin, 6)
    ordered = sorted(seeded)
    for index, run_id in enumerate(ordered):
        pg_admin.execute(
            "UPDATE graph_runs SET created_at = now() + make_interval(secs => %s) "
            "WHERE run_id = %s",
            (index, run_id),
        )

    def connect():
        conn = app_conn_factory()
        if prefer_nested_loop:
            conn.execute("SET enable_hashjoin = off; SET enable_mergejoin = off")
            conn.commit()
        return conn

    queue = PostgresRunQueue(connect)
    with pg_admin.transaction():
        pg_admin.execute(
            "SELECT run_id FROM graph_runs WHERE run_id = %s FOR UPDATE", (ordered[0],)
        )
        claimed = queue.claim_due("bounded-w1", scope_a, limit=1)
        assert [run.run_id for run in claimed] == ordered[1:2]
        batch = queue.claim_due("bounded-w2", scope_a, limit=2)
        assert {run.run_id for run in batch} == set(ordered[2:4])
        leases = pg_admin.execute(
            "SELECT lease_owner, count(*) AS count FROM graph_runs "
            "WHERE lease_owner IS NOT NULL GROUP BY lease_owner"
        ).fetchall()
        assert {row["lease_owner"]: row["count"] for row in leases} == {
            "bounded-w1": 1,
            "bounded-w2": 2,
        }

    assert queue.claim_due("lock-released", scope_a, limit=1)[0].run_id == ordered[0]


def test_expired_lease_is_reclaimed(_seed, pg_admin, app_conn_factory, scope_a):
    [rid] = _seed_runs(pg_admin, 1)
    queue = PostgresRunQueue(app_conn_factory)
    assert {c.run_id for c in queue.claim_due("w1", scope_a)} == {rid}
    # 만료 전엔 재claim 0
    assert queue.claim_due("w2", scope_a) == ()
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at = now() - interval '1 min' WHERE run_id = %s",
        (rid,),
    )
    assert {c.run_id for c in queue.claim_due("w2", scope_a)} == {rid}  # 만료 → 재claim


def test_claim_is_tenant_isolated(_seed, pg_admin, app_conn_factory, scope_a):
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    from test.conftest import DB_TENANT_B

    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'B')", (DB_TENANT_B,))
    [rid] = _seed_runs(pg_admin, 1)  # tenant A run
    queue = PostgresRunQueue(app_conn_factory)
    # tenant B 스코프로는 A run claim 불가(RLS).
    assert queue.claim_due("wb", GucTenantScope(DB_TENANT_B)) == ()
    assert {c.run_id for c in queue.claim_due("wa", scope_a)} == {rid}
