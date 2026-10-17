"""Authored only: typed receipt timestamp equality keeps exact Case/event/lease commit guards."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from psycopg.errors import CheckViolation
from psycopg.types.json import Jsonb
from src.domain.value_objects.manager import CaseLifecycle

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import count
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def modify_staged_result(value, monkeypatch, transform):
    original = value["tools"]._stage

    def stage(cur, *args, **kwargs):
        def execute(sql, parameters):
            assert sql.startswith("INSERT INTO agent_manager_case_tool_receipts")
            changed = list(parameters)
            body = dict(changed[16].obj)
            transform(body)
            changed[16] = Jsonb(body)
            return cur.execute(sql, tuple(changed))

        return original(SimpleNamespace(execute=execute), *args, **kwargs)

    monkeypatch.setattr(value["tools"], "_stage", stage)


def run_action(value, action):
    context, case_id = value["context"], value["case_id"]
    if action == "complete_case":
        return value["tools"].complete_case(context, case_id, "terminal-result")
    return value["tools"].ask_owner(
        context, case_id, "검토한 조건을 확인해 주세요.", "terminal-result"
    )


@pytest.mark.parametrize("action", ["complete_case", "ask_owner"])
def test_same_opened_instant_with_different_offset_commits_canonical_terminal_result(
    followup_env,
    monkeypatch,
    action,
):
    value = followup_env

    def same_instant(body):
        instant = datetime.fromisoformat(body["opened_at"])
        body["opened_at"] = instant.astimezone(timezone(timedelta(hours=9))).isoformat()

    modify_staged_result(value, monkeypatch, same_instant)
    result = run_action(value, action)
    assert result.lifecycle is (
        CaseLifecycle.RESOLVED if action == "complete_case" else CaseLifecycle.NEEDS_TAKEOVER
    )
    receipt = value["tools"].terminal_receipt(value["context"])
    assert receipt and receipt.action == action
    assert receipt.own_run_stop is (action == "ask_owner")
    assert count(value, "agent_manager_case_tool_receipts") == 1


@pytest.mark.security
@pytest.mark.parametrize(
    "change",
    [
        "missing_opened",
        "missing_nullable",
        "null_opened",
        "number",
        "naive",
        "different_instant",
        "resolved_null",
        "different_case_json",
    ],
)
def test_malformed_or_changed_time_cannot_commit_a_receipt_or_case_event(
    followup_env,
    monkeypatch,
    change,
):
    value = followup_env
    before = value["cases"].load(
        value["case_id"], value["scope"], store_id=value["context"].identity.store_id
    )

    def malformed(body):
        if change == "missing_opened":
            body.pop("opened_at")
        elif change == "missing_nullable":
            body.pop("next_check_at")
        elif change == "null_opened":
            body["opened_at"] = None
        elif change == "number":
            body["opened_at"] = 42
        elif change == "naive":
            body["opened_at"] = (
                datetime.fromisoformat(body["opened_at"]).replace(tzinfo=None).isoformat()
            )
        elif change == "different_instant":
            body["opened_at"] = (
                datetime.fromisoformat(body["opened_at"]) + timedelta(seconds=1)
            ).isoformat()
        elif change == "resolved_null":
            body["resolved_at"] = None
        else:
            body["owner_ref"] = "another-owner"

    modify_staged_result(value, monkeypatch, malformed)
    with pytest.raises(CheckViolation):
        run_action(value, "complete_case")
    current = value["cases"].load(
        value["case_id"], value["scope"], store_id=value["context"].identity.store_id
    )
    assert current == before
    assert count(value, "agent_manager_case_tool_receipts") == 0
    assert count(value, "agent_manager_case_notes") == 0
