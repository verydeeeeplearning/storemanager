"""PLAN68 rounds 4.4: a source receipt reaches a round child (K07) on its own correlation.

A sales or menu cost receipt for a round child's business day (D5: its round slot's Korean day)
moves that child's recheck earlier and records one source event for it. Children of one review
share its intent, so each child's event correlates to the child itself, never to the shared
intent draft (D4). A receipt for another day does not reach the child.

F03 staff replies are not routed to round children yet (D6, user decision 2026-10-07): contact
preparation does not reach a round child, so no reply can name one. The sensor at the end turns
red when that changes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4, uuid5

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import ManagerContractConflict
from src.infrastructure.persistence.manager_contact_preparations import (
    PostgresManagerContactPreparations,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import rows, wait_until_due
from test.integration.test_manager_recurring_acceptance_pg import accepted_parent
from test.integration.test_manager_recurring_acceptance_pg import declared_window as declared_window
from test.integration.test_manager_recurring_acceptance_pg import recurring_api as recurring_api
from test.integration.test_manager_responsibility_rounds_pg import (
    ACTIVE_PARENT_WAKEUPS,
    default_worker,
)
from test.integration.test_manager_round_child_recheck_pg import (
    _active_recheck,
    _child_round,
    _frozen_day,
    _recheck,
    _round_day,
    _save_sales,
)
from test.integration.test_manager_source_event_tick_e2e_pg import _next_round, _results

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture
def source_events(recurring_api, monkeypatch):
    monkeypatch.setenv("MANAGER_SOURCE_EVENTS_ENABLED", "1")
    env = recurring_api["env"]
    env["admin"].execute(
        "INSERT INTO proactive_service_principals(tenant_id,principal_id,credential_version,"
        "revocation_epoch,change_reason_ref) VALUES (%s,%s,'source-v1',0,'operator:synthetic')",
        (env["access"].tenant_id, str(uuid4())),
    )
    return recurring_api


def _fact_events(env) -> list[dict]:
    return rows(env, "agent_manager_events", "event_type='source.fact_changed'")


def _only_outcome(report) -> tuple[str, str]:
    """The tick processed exactly one receipt: its id and its outcome."""
    [[_, receipt_id, outcome]] = report["manager_source_event_outcomes"]
    return receipt_id, outcome


def test_a_receipt_for_the_round_day_moves_the_child_recheck_earlier_on_its_own_correlation(
    source_events, admin_conn_factory
):
    value = source_events
    env = value["env"]
    runner, child, snapshot = _child_round(value, admin_conn_factory)
    case_id = child["case_id"]
    first = _recheck(env, runner, case_id)
    assert (first["outcome"], first["source_read_state"]) == ("keep_monitoring", "no_baseline")
    waiting = _active_recheck(env, case_id)
    assert waiting["due_at"] - datetime.now(UTC) > timedelta(minutes=4)

    _save_sales(env, child, _round_day(env, case_id))
    before = len(_results(env, case_id))
    report = runner()

    assert report["manager_source_event_errors"] == [], report
    receipt_id, outcome = _only_outcome(report)
    assert outcome == "applied"
    # The moved recheck may already have run in this tick, so find it by its source.
    [advanced] = rows(
        env,
        "agent_wakeup_commitments",
        "subject_id=%s AND source_ref LIKE 'source-event:%%'",
        case_id,
    )
    assert advanced["supersedes_id"] == waiting["commitment_id"]
    [event] = _fact_events(env)
    assert event["event_id"] == uuid5(UUID(receipt_id), f"manager_case:{case_id}")
    # 🔒 D4: the event correlates to this child, not to the review's shared intent draft.
    assert event["correlation_ref"] == f"case:{case_id}"
    assert event["correlation_ref"] != f"intent_draft:{snapshot['intent_id']}"
    _next_round(env, runner, case_id, before)
    assert _results(env, case_id)[-1]["source_read_state"] == "read_changed"


@pytest.mark.parametrize("declared_window", [-1], indirect=True)
def test_a_receipt_for_another_day_of_the_review_does_not_reach_the_child(
    source_events, admin_conn_factory
):
    value = source_events
    env = value["env"]
    runner, child, snapshot = _child_round(value, admin_conn_factory)
    case_id = child["case_id"]
    # The window started a day ago: the reviewed (D1) day is the day before this round's day.
    assert _round_day(env, case_id) == _frozen_day(snapshot) + timedelta(days=1)

    _save_sales(env, child, _frozen_day(snapshot))
    report = runner()

    assert report["manager_source_event_errors"] == [], report
    assert _only_outcome(report)[1] == "no_target"
    assert _fact_events(env) == []
    assert (
        rows(
            env,
            "agent_wakeup_commitments",
            "subject_id=%s AND source_ref LIKE 'source-event:%%'",
            case_id,
        )
        == []
    )


@pytest.mark.parametrize("declared_window", [(-240 / 86400, 300)], indirect=True)
def test_two_children_of_one_review_never_share_a_source_event_correlation(
    source_events, admin_conn_factory
):
    """A five minute cadence whose first slot is already due and whose second is due soon."""
    value = source_events
    env = value["env"]
    accepted_parent(value, "ACTIVE")
    runner = default_worker(value, admin_conn_factory)
    runner()
    [parent_wakeup] = env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall()
    wait_until_due(parent_wakeup["due_at"])
    # The second round's run may be linked in one tick and driven in the next.
    for _ in range(3):
        runner()
        rounds = (
            env["admin"]
            .execute("SELECT * FROM agent_responsibility_rounds ORDER BY ordinal")
            .fetchall()
        )
        if len(rounds) == 2:
            break
    assert [r["ordinal"] for r in rounds] == [0, 1]
    children = [str(r["case_id"]) for r in rounds]
    day = _round_day(env, children[0])
    reached = [c for c in children if _round_day(env, c) == day]

    _save_sales(env, {"store_id": rounds[0]["store_id"]}, day)
    report = runner()

    assert report["manager_source_event_errors"] == [], report
    receipt_id, outcome = _only_outcome(report)
    assert outcome == "applied"
    assert {(e["event_id"], e["correlation_ref"]) for e in _fact_events(env)} == {
        (uuid5(UUID(receipt_id), f"manager_case:{c}"), f"case:{c}") for c in reached
    }


def test_contact_preparation_does_not_reach_a_round_child_yet(recurring_api, admin_conn_factory):
    """D6 sensor. Contact preparation reads only the single Case review, so a round child can
    have no prepared contact and no staff reply can name it. When this test turns red, route
    staff replies (0168) to round children as well and then update this sensor."""
    value = recurring_api
    env = value["env"]
    _, child, _ = _child_round(value, admin_conn_factory)
    access = PostgresManagerRepositoryAccess(env["app"])
    scope = ManagerWorkScope(env["access"].tenant_id, str(child["store_id"]))
    owner = value["owner"]
    actor = access.resolve_human(
        ProductIdentity(owner.tenant_id, owner.actor_id, owner.role, scope.store_id), scope=scope
    )
    with (
        pytest.raises(
            ManagerContractConflict, match="contact reviewed weekly period is unavailable"
        ),
        access.session(scope, actor) as cur,
    ):
        PostgresManagerContactPreparations._require_reviewed_period(
            cur, scope, str(child["case_id"]), {}
        )
