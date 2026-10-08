"""Real bounded queue claims under adversarial PostgreSQL join plans."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import _APP_DSN, DB_STORE_B, DB_TENANT_B
from test.integration.test_runtime_settlement_recovery_pg import _create

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("nested_loop", [False, True])
@pytest.mark.parametrize("limit", [1, 3])
def test_claim_limit_bounds_actual_leases_with_exclusion_and_locked_head(
    seed_tenants, pg_admin, app_conn_factory, scope_a, nested_loop, limit
):
    ids = [_create(app_conn_factory, scope_a) for _ in range(8)]
    foreign = _create(app_conn_factory, GucTenantScope(DB_TENANT_B), store_id=DB_STORE_B)
    for index, run_id in enumerate(ids):
        pg_admin.execute(
            "UPDATE graph_runs SET created_at=now()+make_interval(secs => %s) WHERE run_id=%s",
            (index, run_id),
        )

    def factory():
        conn = app_conn_factory()
        if nested_loop:
            # A valid planner choice must never change the queue's batch bound.
            conn.execute(
                "SET enable_hashjoin=off; SET enable_mergejoin=off; SET enable_material=off; "
                "SET enable_hashagg=off; SET enable_indexscan=off; SET enable_bitmapscan=off"
            )
            conn.commit()
        return conn

    with app_conn_factory() as holder, holder.transaction():
        scope_a.apply(holder)
        holder.execute("SELECT run_id FROM graph_runs WHERE run_id=%s FOR UPDATE", (ids[0],))
        claims = PostgresRunQueue(factory).claim_due(
            "bounded", scope_a, limit=limit, exclude_run_ids=(ids[1],)
        )
        assert len(claims) == limit
        assert {c.run_id for c in claims} == set(ids[2 : 2 + limit])
        leased = pg_admin.execute(
            "SELECT run_id FROM graph_runs WHERE lease_owner='bounded'"
        ).fetchall()
        assert {str(row["run_id"]) for row in leased} == {c.run_id for c in claims}
        assert foreign not in {c.run_id for c in claims}


@pytest.mark.parametrize("limit", [1, 3])
def test_concurrent_workers_keep_each_batch_bound_and_disjoint(
    seed_tenants, pg_admin, app_conn_factory, scope_a, limit
):
    seeded = {_create(app_conn_factory, scope_a) for _ in range(12)}
    barrier = Barrier(4)

    def factory():
        conn = app_conn_factory()
        conn.execute(
            "SET enable_hashjoin=off; SET enable_mergejoin=off; SET enable_material=off; "
            "SET enable_hashagg=off; SET enable_indexscan=off; SET enable_bitmapscan=off"
        )
        conn.commit()
        return conn

    def claim(index):
        barrier.wait(timeout=10)
        return PostgresRunQueue(factory).claim_due(f"bounded-{index}", scope_a, limit=limit)

    with ThreadPoolExecutor(max_workers=4) as pool:
        batches = list(pool.map(claim, range(4)))
    assert all(len(batch) <= limit for batch in batches)
    all_ids = [item.run_id for batch in batches for item in batch]
    assert len(all_ids) == len(set(all_ids))
    assert set(all_ids) <= seeded
    assert len(all_ids) == min(len(seeded), 4 * limit)


@pytest.mark.parametrize("stats", ["fresh", "stale"])
def test_two_due_runs_keep_limit_after_large_table_statistics(
    seed_tenants, pg_admin, app_conn_factory, scope_a, stats, tmp_path
):
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,run_version,status) "
        "SELECT gen_random_uuid(),%s,0,'completed' FROM generate_series(1,5000)",
        (scope_a.tenant_id,),
    )
    pg_admin.execute("ANALYZE graph_runs")
    if stats == "fresh":
        pg_admin.execute("DELETE FROM graph_runs WHERE status='completed'")
        pg_admin.execute("ANALYZE graph_runs")
    else:
        pg_admin.execute("DELETE FROM graph_runs WHERE status='completed'")
    ids = [_create(app_conn_factory, scope_a) for _ in range(2)]
    plans = []

    class ExplainCursor(psycopg.Cursor):
        def execute(self, query, params=None, **kwargs):
            if (
                isinstance(query, str)
                and not query.startswith("EXPLAIN")
                and "LIMIT %(limit)s" in query
                and "RETURNING" in query
            ):
                plans.append(
                    self.connection.execute("EXPLAIN (FORMAT JSON) " + query, params).fetchone()[0]
                )
            return super().execute(query, params, **kwargs)

    def factory():
        conn = psycopg.connect(_APP_DSN, cursor_factory=ExplainCursor)
        conn.execute(
            "SET enable_hashjoin=off; SET enable_mergejoin=off; SET enable_material=off; "
            "SET enable_hashagg=off; SET enable_indexscan=off; SET enable_bitmapscan=off"
        )
        conn.commit()
        return conn

    claims = PostgresRunQueue(factory).claim_due("two-due", scope_a, limit=1)
    (tmp_path / "plan.json").write_text(json.dumps(plans, indent=2), encoding="utf-8")
    assert len(claims) == 1, json.dumps(plans)
    assert claims[0].run_id == ids[0]
