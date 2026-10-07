"""PLAN68 rounds 4.3: a round child is rechecked (K06) and reassessed (K08-A) for its acceptor.

The round opens the child in monitoring with its copied head (4.2). The next tick rechecks the
child like an accepted single Case: for the recurring acceptor, against the reviewed completion
contract, on its own round's Korean business day (D5, user decision 2026-10-07). A source change
found by that recheck reserves a K08-A reassessment, which picks the child's next action and
supersedes the copy.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.services.korea_time import kst_date
from src.infrastructure.api.finance import MenuCostEntryBody, PostgresFinanceService, SalesEntryBody
from src.infrastructure.persistence import manager_wakeup_store
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.manager_wakeup_store import (
    PostgresManagerRecheckTargets,
    tenant_transaction,
)

from test.integration import test_manager_recurring_preview_pg as preview_test
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import FixedModelGateway
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_reassessment_tick_e2e_pg import (
    EVIDENCE,
    ReassessGateway,
    _decisions,
    _head,
    _reassess,
)
from test.integration.test_manager_recheck_tick_e2e_pg import case_row, rows, wait_until_due
from test.integration.test_manager_recurring_acceptance_pg import accepted_parent
from test.integration.test_manager_recurring_acceptance_pg import declared_window as declared_window
from test.integration.test_manager_recurring_acceptance_pg import recurring_api as recurring_api
from test.integration.test_manager_responsibility_rounds_pg import default_worker
from test.integration.test_manager_source_event_tick_e2e_pg import (
    _next_round,
    _reservations,
    _results,
    _without_attestation,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]


class ChildReassessGateway(ReassessGateway):
    """ReassessGateway that also answers the recurring intake the round tests start from."""

    def __init__(self, **kwargs: Any) -> None:
        ReassessGateway.__init__(self)
        FixedModelGateway.__init__(self, **kwargs)


@pytest.fixture
def reassessing(monkeypatch):
    """Requested before ``recurring_api`` so its gateway can also judge a reassessment."""
    monkeypatch.setattr(preview_test, "FixedModelGateway", ChildReassessGateway)
    monkeypatch.setenv("MANAGER_SOURCE_EVENTS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_REASSESSMENT_ENABLED", "1")


def _child_round(value, admin_conn_factory) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    """Accept the recurring review and run the tick that opens its first child."""
    _, _, _, snapshot = accepted_parent(value, "ACTIVE")
    runner = default_worker(value, admin_conn_factory)
    runner()
    [child] = value["env"]["admin"].execute("SELECT * FROM manager_cases").fetchall()
    assert child["lifecycle"] == "monitoring", child
    return runner, child, snapshot


def _frozen_day(snapshot: dict[str, Any]) -> date:
    return date.fromisoformat(snapshot["payload"]["business_date"])


def _round_day(env, case_id) -> date:
    """D5: the child's business day is its round slot's Korean calendar day."""
    [round_value] = rows(env, "agent_responsibility_rounds", "case_id=%s", case_id)
    return kst_date(round_value["slot_at"])


def _active_recheck(env, case_id) -> dict[str, Any]:
    [active] = rows(
        env,
        "agent_wakeup_commitments",
        "subject_id=%s AND purpose='case_monitoring_recheck' AND status='active'",
        case_id,
    )
    return active


def _recheck(env, runner, case_id) -> dict[str, Any]:
    """Run the tick at which the child's active recheck is due and return its result."""
    before = len(_results(env, case_id))
    wait_until_due(_active_recheck(env, case_id)["due_at"])
    report = runner()
    results = _results(env, case_id)
    assert len(results) == before + 1, report
    return results[-1]


def _finance(env, child) -> tuple[PostgresFinanceService, ProductIdentity]:
    access = env["access"]
    owner = ProductIdentity(access.tenant_id, access.actor_id, "owner", str(child["store_id"]))
    return PostgresFinanceService(env["app"], stale_after=timedelta(hours=24)), owner


def _save_sales(env, child, day: date) -> None:
    """The acceptor records one business day's sales count."""
    service, owner = _finance(env, child)
    service.record_sales_entry(
        owner,
        SalesEntryBody(
            store_id=owner.store_id,
            business_date=day,
            menu_id="m9",
            units_sold=3,
            idempotency_key=f"round-child-sale-{uuid4()}",
        ),
    )


def _save_menu_cost(env, child, day: date) -> None:
    """The acceptor records one business day's menu cost."""
    service, owner = _finance(env, child)
    service.record_menu_cost(
        owner,
        MenuCostEntryBody(
            store_id=owner.store_id,
            menu_id="m9",
            name="round latte",
            unit_cost_krw=2000,
            sell_price_krw=8000,
            effective_from=day,
        ),
    )


def _round_dates_only(monkeypatch) -> None:
    """🔒 D5: a round child's business date is its round's own day. The acceptance's private work
    evidence may already be gone, so the recheck must never look a date up there."""

    def refused(*_args, **_kwargs):
        raise AssertionError("a round child reads its round's day, not work evidence")

    monkeypatch.setattr(manager_wakeup_store, "work_evidence_business_dates", refused)


@pytest.mark.parametrize("declared_window", [-1], indirect=True)
def test_the_next_tick_rechecks_the_child_for_its_acceptor_on_its_round_business_date(
    recurring_api, admin_conn_factory, monkeypatch
):
    value = recurring_api
    env = value["env"]
    runner, child, snapshot = _child_round(value, admin_conn_factory)
    # The window started a day ago, so the latest slot's day is not the reviewed (D1) day.
    round_day = _round_day(env, child["case_id"])
    assert round_day == _frozen_day(snapshot) + timedelta(days=1)
    stages = list(value["gateway"].stages)
    _round_dates_only(monkeypatch)
    promise = _active_recheck(env, child["case_id"])

    result = _recheck(env, runner, child["case_id"])

    # No sales or cost exist for the round's day yet, so the child keeps waiting for them.
    assert (result["outcome"], result["reason_code"]) == ("keep_monitoring", "evidence_required")
    assert result["source_read_state"] == "no_baseline"
    [claim] = rows(env, "agent_wakeup_claims", "commitment_id=%s", promise["commitment_id"])
    assert claim["status"] == "done"
    [run] = rows(env, "graph_runs", "run_id=%s", claim["run_id"])
    assert run["status"] == "completed"
    authority = run["runtime_identity"]["authority_context"]
    assert authority["manager_stage"] == "recheck"
    assert authority["manager_business_date"] == round_day.isoformat()
    assert authority["manager_feature_id"] == snapshot["payload"]["reviewed_payload"]["feature_id"]
    assert run["runtime_identity"]["actor_id"] == str(snapshot["accepted_by"])
    after = case_row(env, child["case_id"])
    assert after["lifecycle"] == "monitoring"
    assert after["version"] == child["version"] + 1
    next_promise = _active_recheck(env, child["case_id"])
    assert next_promise["supersedes_id"] == promise["commitment_id"]
    assert next_promise["due_at"] == after["next_check_at"]
    assert value["gateway"].stages == stages, "a recheck must not call the model"


def test_a_child_whose_reviewed_contract_is_met_is_resolved(
    recurring_api, admin_conn_factory, monkeypatch
):
    value = recurring_api
    env = value["env"]
    runner, child, _ = _child_round(value, admin_conn_factory)
    _without_attestation(monkeypatch)
    day = _round_day(env, child["case_id"])
    _save_sales(env, child, day)
    _save_menu_cost(env, child, day)

    result = _recheck(env, runner, child["case_id"])

    assert (result["outcome"], result["reason_code"]) == ("resolve", "completion_met")
    assert result["source_coverage"] == "complete"
    resolved = case_row(env, child["case_id"])
    assert resolved["lifecycle"] == "resolved" and resolved["resolved_at"] is not None
    assert (
        rows(
            env,
            "agent_wakeup_commitments",
            "subject_id=%s AND status='active'",
            child["case_id"],
        )
        == []
    )


def test_a_child_whose_acceptor_lost_access_is_handed_over_without_reading_the_source(
    recurring_api, admin_conn_factory, monkeypatch
):
    """Before 4.3 the lookup found no acceptor at all and the outcome was the same, so the
    test also records what the lookup answered while the occurrence was claimed: the acceptor,
    whose membership no longer grants a manager role."""
    value = recurring_api
    env = value["env"]
    runner, child, snapshot = _child_round(value, admin_conn_factory)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='inactive' WHERE tenant_id=%s AND user_id=%s",
        (env["access"].tenant_id, env["access"].actor_id),
    )
    answers: list[list[dict[str, Any]]] = []
    accepted = PostgresManagerRecheckTargets._accepted

    def observed(self, commitment):
        with tenant_transaction(env["app"], commitment.tenant_id) as cur:
            cur.execute(
                "SELECT * FROM app.manager_round_child_owner(%s,%s)",
                (commitment.tenant_id, commitment.commitment_id),
            )
            answers.append(cur.fetchall())
        return accepted(self, commitment)

    monkeypatch.setattr(PostgresManagerRecheckTargets, "_accepted", observed)

    result = _recheck(env, runner, child["case_id"])

    assert [[(str(r["accepted_by"]), r["role"]) for r in rows_] for rows_ in answers] == [
        [(str(snapshot["accepted_by"]), None)]
    ]
    assert (result["outcome"], result["reason_code"]) == ("needs_takeover", "owner_access_lost")
    assert result["source_coverage"] is None, "the source was never read"
    assert case_row(env, child["case_id"])["lifecycle"] == "needs_takeover"


def test_a_source_change_reassesses_the_child_and_supersedes_its_copied_head(
    reassessing, recurring_api, admin_conn_factory, monkeypatch
):
    value = recurring_api
    env = value["env"]
    env["admin"].execute(
        "INSERT INTO proactive_service_principals(tenant_id,principal_id,credential_version,"
        "revocation_epoch,change_reason_ref) VALUES (%s,%s,'source-v1',0,'operator:synthetic')",
        (env["access"].tenant_id, str(uuid4())),
    )
    runner, child, snapshot = _child_round(value, admin_conn_factory)
    case_id = child["case_id"]
    [copied] = _decisions(env, case_id)
    assert _recheck(env, runner, case_id)["source_read_state"] == "no_baseline"

    # Only the round day's sales count arrives; the cost is still missing.
    day = _round_day(env, case_id)
    _save_sales(env, child, day)
    before = len(_results(env, case_id))
    runner()  # 4.4: K07 moves the child's recheck earlier.
    _next_round(env, runner, case_id, before)
    assert _results(env, case_id)[-1]["source_read_state"] == "read_changed"
    assert len(_reservations(env, case_id)) == 1

    judged = _reassess(env, runner, case_id)

    assert (judged["outcome"], judged["reason_code"]) == ("selected", "missing_input")
    assert [c["tool_name"] for c in judged["tool_calls"]] == [EVIDENCE]
    assert judged["candidate"]["action_kind"] == "request_missing_input"
    decisions = _decisions(env, case_id)
    assert [d["decision_version"] for d in decisions] == [1, 2]
    assert decisions[1]["payload"]["supersedes_decision_id"] == str(copied["decision_id"])
    assert decisions[1]["round_handoff_ref"] is None
    assert str(_head(env, case_id)["decision_id"]) == str(judged["decision_id"])
    refs = {item["evidence_ref"] for item in decisions[1]["payload"]["basis"]}
    [round_value] = rows(env, "agent_responsibility_rounds", "case_id=%s", case_id)
    assert f"manager-accepted-responsibility:{snapshot['snapshot_id']}" in refs
    assert f"manager-responsibility-round:{round_value['round_id']}" in refs
    # D4: the child's own receipt event is part of the basis the judgement cites.
    [event] = rows(env, "agent_manager_events", "event_type='source.fact_changed'")
    assert f"manager-event:{event['event_id']}" in refs
    [run] = rows(env, "graph_runs", "run_id=%s", judged["run_id"])
    assert run["runtime_identity"]["actor_id"] == str(snapshot["accepted_by"])
    authority = run["runtime_identity"]["authority_context"]
    assert authority["manager_business_date"] == day.isoformat()
    assert case_row(env, case_id)["lifecycle"] == "monitoring"


def test_the_round_child_owner_lookup_answers_only_a_claimed_occurrence_for_the_worker(
    recurring_api, admin_conn_factory
):
    """Like app.manager_recheck_owner: no human session may call it, and the tenant wakeup
    worker gets an answer only for an occurrence it has claimed."""
    value = recurring_api
    env = value["env"]
    _, child, _ = _child_round(value, admin_conn_factory)
    promise = _active_recheck(env, child["case_id"])
    tenant_id = env["access"].tenant_id
    lookup = "SELECT * FROM app.manager_round_child_owner(%s,%s)"
    with tenant_transaction(env["app"], tenant_id) as cur:
        cur.execute(lookup, (tenant_id, promise["commitment_id"]))
        assert cur.fetchall() == [], "an unclaimed occurrence has no owner answer"
    access = PostgresManagerRepositoryAccess(env["app"])
    scope = ManagerWorkScope(tenant_id, str(child["store_id"]))
    owner = value["owner"]
    actor = access.resolve_human(
        ProductIdentity(owner.tenant_id, owner.actor_id, owner.role, scope.store_id), scope=scope
    )
    only_worker = "round child owner lookup is for the tenant wakeup worker only"
    with (
        pytest.raises(InsufficientPrivilege, match=only_worker),
        access.session(scope, actor) as cur,
    ):
        cur.execute(lookup, (tenant_id, promise["commitment_id"]))
    with (
        pytest.raises(InsufficientPrivilege, match=only_worker),
        tenant_transaction(env["app"], tenant_id) as cur,
    ):
        cur.execute(lookup, (str(uuid4()), promise["commitment_id"]))
    [config] = (
        env["admin"]
        .execute(
            "SELECT proconfig FROM pg_proc WHERE oid='app.manager_round_child_owner(uuid,uuid)'"
            "::regprocedure"
        )
        .fetchall()
    )
    assert config["proconfig"] == ["search_path=pg_catalog, public, app, pg_temp"]
