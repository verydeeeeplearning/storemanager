"""Q03 source-clock regression; prior eleven full failures remain undiagnosed.

Freeze only the model guard's worker clock; every actual source/claim read continues
to use the existing synthetic database clock. A native run must prove the behavior.
"""

from datetime import timedelta

import pytest
from src.infrastructure.agents import manager_intelligence

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_policy_clock_pg import database_now, freeze_host
from test.integration.test_manager_recheck_tick_e2e_pg import accepted_case

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("worker_offset_days", [-1, 1])
def test_live_native_intake_planning_uses_canonical_source_time_not_the_worker_clock(
    env, start_worker, monkeypatch, worker_offset_days
):
    runner, gateway = start_worker()
    freeze_host(
        monkeypatch,
        manager_intelligence,
        database_now(env) + timedelta(days=worker_offset_days),
    )
    client, case_id = accepted_case(env, runner, monkeypatch)
    assert case_id
    response = client.get(f"/v1/manager/cases/{case_id}", headers={"Authorization": "Bearer owner"})
    assert response.status_code == 200, response.text
    assert gateway.stages == ["interpret", "plan"]
    assert (
        env["admin"]
        .execute(
            "SELECT count(*) AS n FROM agent_accepted_intent_snapshots WHERE case_id=%s",
            (case_id,),
        )
        .fetchone()["n"]
        == 1
    )
    assert env["admin"].execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
