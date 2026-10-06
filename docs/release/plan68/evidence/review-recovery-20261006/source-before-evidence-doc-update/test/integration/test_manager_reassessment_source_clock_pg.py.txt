"""Q03 follow-up: source-owner time through actual reassessment tools.

Only the model guard host clock changes; native sources retain canonical DB time.
"""

from datetime import timedelta

import pytest
from src.infrastructure.agents import manager_intelligence

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_policy_clock_pg import database_now, freeze_host
from test.integration.test_manager_reassessment_tick_e2e_pg import (
    EVIDENCE,
    _changed_round,
    _decisions,
    _head,
    _monitoring_with_baseline,
    _reassess,
)
from test.integration.test_manager_reassessment_tick_e2e_pg import (
    reassess_worker as reassess_worker,
)
from test.integration.test_manager_source_event_tick_e2e_pg import _save_sale

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.mark.parametrize("worker_offset_days", [-1, 1])
def test_native_reassessment_reads_actual_tools_using_the_source_owner_clock(
    env, reassess_worker, monkeypatch, worker_offset_days
):
    runner, gateway, _ = reassess_worker()
    case_id = _monitoring_with_baseline(env, runner, monkeypatch)
    original = _decisions(env, case_id)[0]
    _changed_round(env, runner, case_id, _save_sale)
    freeze_host(
        monkeypatch,
        manager_intelligence,
        database_now(env) + timedelta(days=worker_offset_days),
    )
    result = _reassess(env, runner, case_id)
    assert (result["outcome"], result["reason_code"]) == ("selected", "missing_input")
    assert [call["tool_name"] for call in result["tool_calls"]] == [EVIDENCE]
    assert result["tool_calls"][0]["status"] == "executed"
    assert result["candidate"]["action_kind"] == "request_missing_input"
    decisions = _decisions(env, case_id)
    assert [row["decision_version"] for row in decisions] == [1, 2]
    assert decisions[0] == original
    assert str(_head(env, case_id)["decision_id"]) == str(result["decision_id"])
    assert gateway.stages[-2:] == ["reassess-tool", "reassess"]
    assert env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def test_current_policy_revocation_before_first_provider_blocks_reassessment(
    env, reassess_worker, monkeypatch
):
    from psycopg.types.json import Jsonb
    from src.infrastructure.persistence.manager_reassessment_store import (
        PostgresManagerReassessments,
    )

    from test.integration.test_manager_reassessment_tick_e2e_pg import _reservations
    from test.integration.test_manager_recheck_tick_e2e_pg import rows, wait_until_due

    original_validate = PostgresManagerReassessments.validate_input
    checked = []

    def validate_then_revoke(self, context, value):
        checked_at = original_validate(self, context, value)
        checked.append(checked_at)
        if len(checked) == 1:
            # The first real source check is valid. The next provider guard must
            # re-read the actual policy after this committed change.
            env["admin"].execute(
                "UPDATE tenant_policies SET allowed_models=%s WHERE tenant_id=%s",
                (Jsonb([]), env["access"].tenant_id),
            )
        return checked_at

    monkeypatch.setattr(PostgresManagerReassessments, "validate_input", validate_then_revoke)
    runner, gateway, _ = reassess_worker()
    case_id = _monitoring_with_baseline(env, runner, monkeypatch)
    original_decisions = _decisions(env, case_id)
    _changed_round(env, runner, case_id, _save_sale)
    active = [row for row in _reservations(env, case_id) if row["status"] == "active"]
    assert len(active) == 1
    wait_until_due(active[0]["due_at"])
    runner()
    assert len(checked) == 1, "the second source check must refuse the revoked current policy"
    assert gateway.reassess_requests == [], (
        "no provider call is allowed after actual policy revocation"
    )
    assert _decisions(env, case_id) == original_decisions
    assert rows(env, "outbox", "true") == []
