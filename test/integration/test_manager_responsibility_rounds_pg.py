"""Actual default tick consumes a reviewed finite parent into genuine child work."""

from datetime import datetime, timedelta

import pytest
from src.infrastructure.composition import build_tick_runtime

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import _artifacts
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recurring_acceptance_pg import accepted_parent
from test.integration.test_manager_recurring_acceptance_pg import declared_window as declared_window
from test.integration.test_manager_recurring_acceptance_pg import recurring_api as recurring_api

pytestmark = [pytest.mark.integration, pytest.mark.security]


def default_worker(value, admin_conn_factory):
    runner = build_tick_runtime(
        app_factory=value["env"]["app"],
        admin_factory=admin_conn_factory,
        model_gateway=value["gateway"],
        dispatcher=lambda ref: ref,
        artifact_resolver=_artifacts(),
        worker_id="synthetic-parent-round",
    )
    assert runner is not None
    return runner


def test_default_tick_creates_one_genuine_child_for_the_original_latest_reviewed_slot(
    recurring_api, admin_conn_factory
):
    value = recurring_api
    _, parent, first, snapshot = accepted_parent(value, "ACTIVE")
    runner = default_worker(value, admin_conn_factory)
    report = runner()
    env = value["env"]
    children = env["admin"].execute("SELECT * FROM manager_cases").fetchall()
    assert len(children) == 1, report
    [child] = children
    assert child["source_type"] == "manager_responsibility"
    assert child["goal_ref"] == "accepted-responsibility:" + str(snapshot["snapshot_id"])
    assert child["lifecycle"] != "resolved"
    [round_value] = env["admin"].execute("SELECT * FROM agent_responsibility_rounds").fetchall()
    assert round_value["responsibility_id"] == parent["responsibility_id"]
    assert round_value["case_id"] == child["case_id"] and round_value["ordinal"] == 0
    assert round_value["stop_epoch"] == 0
    assert round_value["slot_at"] == datetime.fromisoformat(env["recurring_terms"]["starts_at"])
    [promise] = (
        env["admin"]
        .execute(
            "SELECT * FROM agent_wakeup_commitments WHERE subject_kind='responsibility' AND status='active'"
        )
        .fetchall()
    )
    assert promise["commitment_id"] != first["commitment_id"]
    assert promise["due_at"] == round_value["slot_at"] + timedelta(seconds=86400)
    assert (
        env["admin"]
        .execute("SELECT payload->>'completion_ref' value FROM agent_responsibilities")
        .fetchone()["value"]
        is None
    )
    assert value["gateway"].stages == ["interpret", "plan"]
    before = env["admin"].execute("SELECT * FROM agent_responsibility_rounds").fetchall()
    runner()
    assert env["admin"].execute("SELECT * FROM agent_responsibility_rounds").fetchall() == before
    assert len(env["admin"].execute("SELECT * FROM manager_cases").fetchall()) == 1


@pytest.mark.parametrize("declared_window", [1], indirect=True)
def test_default_tick_preserves_a_real_future_reservation_without_early_child_or_model_call(
    recurring_api, admin_conn_factory
):
    value = recurring_api
    _, parent, first, _ = accepted_parent(value, "SCHEDULED")
    default_worker(value, admin_conn_factory)()
    env = value["env"]
    assert env["admin"].execute("SELECT * FROM manager_cases").fetchall() == []
    [current] = env["admin"].execute("SELECT * FROM agent_responsibilities").fetchall()
    assert current == parent
    assert env["admin"].execute("SELECT * FROM agent_wakeup_commitments").fetchall() == [first]
    assert value["gateway"].stages == ["interpret", "plan"]


def test_lost_current_acceptor_cannot_read_sources_or_create_a_parent_round(
    recurring_api, admin_conn_factory
):
    value = recurring_api
    _, parent, first, _ = accepted_parent(value, "ACTIVE")
    env = value["env"]
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='inactive' WHERE tenant_id=%s AND user_id=%s",
        (env["access"].tenant_id, env["access"].actor_id),
    )
    report = default_worker(value, admin_conn_factory)()
    claims = (
        env["admin"]
        .execute(
            "SELECT * FROM agent_wakeup_claims WHERE commitment_id=%s", (first["commitment_id"],)
        )
        .fetchall()
    )
    assert len(claims) == 1, report
    assert claims[0]["status"] == "attention" and claims[0]["error_code"] == "owner_access_lost"
    assert env["admin"].execute("SELECT * FROM manager_cases").fetchall() == []
    [current] = env["admin"].execute("SELECT * FROM agent_responsibilities").fetchall()
    assert current == parent and current["payload"]["completion_ref"] is None
    assert value["gateway"].stages == ["interpret", "plan"]
