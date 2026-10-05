"""A sleeping occurrence uses current policy and actual source freshness on waking."""

from datetime import timedelta

import pytest
from psycopg.types.json import Jsonb
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.runtime import manager_work_sources

from test.integration.test_manager_recheck_tick_e2e_pg import (
    case_row,
    monitoring_case,
    rows,
    wait_until_due,
)
from test.integration.test_manager_recheck_tick_e2e_pg import (
    env as env,
)
from test.integration.test_manager_recheck_tick_e2e_pg import (
    recheck_worker as recheck_worker,
)
from test.integration.test_manager_recheck_tick_e2e_pg import (
    start_worker as start_worker,
)

pytestmark = pytest.mark.integration


def test_source_that_expires_while_sleeping_is_not_a_fresh_completion(
    env, recheck_worker, monkeypatch
):
    runner, gateway, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    stages = list(gateway.stages)
    # Shorten the real finance adapter's freshness policy after initial planning.
    # It still reads the actual source rows; no timestamp or source response is rewritten.
    monkeypatch.setattr(
        manager_work_sources,
        "PostgresFinanceService",
        lambda connect: PostgresFinanceService(connect, stale_after=timedelta(seconds=1)),
    )
    runner, _, _ = recheck_worker(gateway)
    wait_until_due(work["due"])
    report = runner()
    assert report["manager_wakeup_errors"] == []
    commitment_id = str(work["commitment"]["commitment_id"])
    [result] = rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id)
    assert (result["source_coverage"], result["outcome"], result["reason_code"]) == (
        "stale",
        "needs_takeover",
        "source_stale",
    )
    assert result["source_digest"] is not None
    assert case_row(env, work["case_id"])["lifecycle"] == "needs_takeover"
    assert gateway.stages == stages


def test_policy_revoked_while_sleeping_blocks_source_and_bounds_retries(
    env, recheck_worker, monkeypatch
):
    monkeypatch.setenv("MANAGER_WAKEUP_MAX_ATTEMPTS", "2")
    runner, gateway, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    stages = list(gateway.stages)
    env["admin"].execute(
        "UPDATE tenant_policies SET allowed_models=%s WHERE tenant_id=%s",
        (Jsonb([]), env["access"].tenant_id),
    )
    wait_until_due(work["due"])
    commitment_id = str(work["commitment"]["commitment_id"])
    for attempt in (1, 2):
        report = runner()
        assert [row[1:] for row in report["manager_wakeup_errors"]] == [
            [commitment_id, "InvalidValue"]
        ]
        [claim] = rows(env, "agent_wakeup_claims", "commitment_id=%s", commitment_id)
        assert (claim["status"], claim["attempts"], claim["error_code"], claim["run_id"]) == (
            "claimed",
            attempt,
            "run_unavailable",
            None,
        )
        db_now = env["admin"].execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        assert claim["lease_until"] <= db_now, "failed allocation releases the current lease"
        assert rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id) == []
    report = runner()
    assert [row[1:] for row in report["manager_wakeup_outcomes"]] == [
        [commitment_id, "attempt_limit"]
    ]
    [result] = rows(env, "agent_manager_recheck_results", "commitment_id=%s", commitment_id)
    assert result["source_coverage"] is None and result["source_digest"] is None
    assert case_row(env, work["case_id"])["lifecycle"] == "needs_takeover"
    assert (
        rows(env, "graph_runs", "runtime_identity->'authority_context'->>'manager_stage'='recheck'")
        == []
    )
    assert gateway.stages == stages
