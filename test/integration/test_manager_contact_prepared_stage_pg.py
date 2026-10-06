"""Current selected source -> normal queue/default prepared driver -> approval only.

The real current source and frozen run come from their normal owners. Registered
artifact/model pins are synthetic. This is not approval, delivery or model quality.
"""

import pytest
from src.application.run_context import RunContextResolver
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.composition import build_prepared_decision_driver
from src.infrastructure.kernel.approval_reader import PostgresApprovalStager
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore

from test.integration.test_manager_contact_preparation_pg import inquiry as inquiry
from test.integration.test_manager_contact_runtime_link_pg import attach
from test.integration.test_manager_contact_runtime_link_pg import linked_inquiry as linked_inquiry
from test.integration.test_manager_contact_source_transaction_pg import _stop
from test.integration.test_manager_contact_source_transaction_pg import (
    contact_source as contact_source,
)
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_schedule_single_owner_approval_pg import _settle, _tick_driver

pytestmark = [
    pytest.mark.integration,
    pytest.mark.security,
    pytest.mark.parametrize(
        "contact_source", [["manager_schedule_context", "schedule_vacancy_inquire"]], indirect=True
    ),
]


def test_actual_queue_default_driver_stages_one_exact_public_inquiry_without_an_effect(
    linked_inquiry,
):
    item = linked_inquiry
    link = attach(item)
    (claim,) = item.queue.claim_due("contact-stage:normal", item.scope, limit=1)
    outcome = _tick_driver(item.source.env["app"])(claim, item.scope)
    assert outcome.termination_reason == "waiting_approval" and not outcome.done
    _settle(item.queue, claim, item.scope, outcome)
    approval = item.admin.execute(
        "SELECT * FROM approval_requests WHERE run_id=%s", (link["run_id"],)
    ).fetchone()
    assert approval["status"] == "pending"
    assert approval["target_kind"] == "schedule_vacancy_inquire"
    assert approval["manager_contact_preview"] == item.preparation["manager_contact_preview"]
    assert (
        approval["manager_contact_semantic_hash"]
        == item.preparation["manager_contact_semantic_hash"]
    )
    assert approval["aggregate_steps"] == item.preparation["aggregate_steps"]
    assert approval["aggregate_payload_hash"] == item.preparation["aggregate_payload_hash"]
    assert str(approval["caller_actor_id"]) == item.owner.actor_id
    assert str(approval["requester_actor_id"]) != item.owner.actor_id
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 0
    )
    assert (
        item.admin.execute(
            "SELECT count(*) AS n FROM manager_cases WHERE lifecycle='detected'"
        ).fetchone()["n"]
        == 1
    )
    ctx = RunContextResolver(run_store=PostgresRunStateStore(item.source.env["app"])).resolve(
        str(link["run_id"]), item.scope
    )
    replay = build_prepared_decision_driver(item.source.env["app"])(ctx, item.scope)
    assert replay.payload_ref == outcome.payload_ref
    assert item.admin.execute("SELECT count(*) AS n FROM approval_requests").fetchone()["n"] == 1


def test_stop_after_policy_resolution_before_stage_refuses_pending_insert(linked_inquiry):
    item = linked_inquiry
    link = attach(item)
    ctx = RunContextResolver(run_store=PostgresRunStateStore(item.source.env["app"])).resolve(
        str(link["run_id"]), item.scope
    )
    driver = build_prepared_decision_driver(item.source.env["app"])
    decision, binding = driver.resolve(ctx, item.scope)
    assert not decision.blocked
    intent = driver._intent(ctx, decision.tool_call, binding, decision.tool_decision)
    assert _stop(item.source).status_code == 200
    with pytest.raises(ManagerContractConflict):
        driver.stage_approval(str(link["run_id"]), item.scope, intent)
    assert item.admin.execute("SELECT count(*) AS n FROM approval_requests").fetchone()["n"] == 0


def test_unconfigured_stager_does_not_gain_contact_authority_from_exact_public_shape(
    linked_inquiry,
):
    item = linked_inquiry
    link = attach(item)
    ctx = RunContextResolver(run_store=PostgresRunStateStore(item.source.env["app"])).resolve(
        str(link["run_id"]), item.scope
    )
    driver = build_prepared_decision_driver(item.source.env["app"])
    decision, binding = driver.resolve(ctx, item.scope)
    intent = driver._intent(ctx, decision.tool_call, binding, decision.tool_decision)
    with pytest.raises(PermissionDenied):
        PostgresApprovalStager(item.source.env["app"])(str(link["run_id"]), item.scope, intent)


def test_case_stop_cancels_its_actual_linked_pending_inquiry_and_run(linked_inquiry):
    item = linked_inquiry
    link = attach(item)
    (claim,) = item.queue.claim_due("contact-stage:stop", item.scope, limit=1)
    outcome = _tick_driver(item.source.env["app"])(claim, item.scope)
    _settle(item.queue, claim, item.scope, outcome)
    response = _stop(item.source)
    assert response.status_code == 200, response.text
    approval = item.admin.execute(
        "SELECT status FROM approval_requests WHERE run_id=%s", (link["run_id"],)
    ).fetchone()
    run = item.admin.execute(
        "SELECT status,stop_requested_at,stop_consumed_at FROM graph_runs WHERE run_id=%s",
        (link["run_id"],),
    ).fetchone()
    assert approval["status"] == "cancelled"
    assert (
        run["status"] == "cancelled"
        and run["stop_requested_at"] is not None
        and run["stop_consumed_at"] is not None
    )
    assert not item.queue.claim_due("contact-stage:stopped", item.scope, limit=10)
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


def test_pending_recipient_authority_change_blocks_actual_staging(
    linked_inquiry, admin_conn_factory
):
    item = linked_inquiry
    link = attach(item)
    ctx = RunContextResolver(run_store=PostgresRunStateStore(item.source.env["app"])).resolve(
        str(link["run_id"]), item.scope
    )
    with admin_conn_factory() as writer:
        writer.execute(
            "UPDATE staff SET employment_status='resigned' WHERE tenant_id=%s AND staff_id=%s",
            (item.owner.tenant_id, item.recipients[0]),
        )
        with pytest.raises(ManagerContractConflict, match="authority changed"):
            build_prepared_decision_driver(item.source.env["app"])(ctx, item.scope)
        writer.rollback()
    assert item.admin.execute("SELECT count(*) AS n FROM approval_requests").fetchone()["n"] == 0


def test_actual_staging_transaction_holds_case_before_a_competing_stop(linked_inquiry, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic, sleep

    from src.infrastructure.persistence.manager_contact_preparations import (
        PostgresManagerContactPreparations,
    )

    item = linked_inquiry
    link = attach(item)
    ctx = RunContextResolver(run_store=PostgresRunStateStore(item.source.env["app"])).resolve(
        str(link["run_id"]), item.scope
    )
    entered, release = Event(), Event()
    seen = {}
    original = PostgresManagerContactPreparations.validate_staging_in_transaction

    def hold(self, cur, *args, **kwargs):
        result = original(self, cur, *args, **kwargs)
        cur.execute("SELECT pg_backend_pid() AS pid")
        seen["pid"] = cur.fetchone()["pid"]
        entered.set()
        assert release.wait(10)
        return result

    monkeypatch.setattr(PostgresManagerContactPreparations, "validate_staging_in_transaction", hold)
    with ThreadPoolExecutor(max_workers=2) as pool:
        staging = pool.submit(
            build_prepared_decision_driver(item.source.env["app"]), ctx, item.scope
        )
        assert entered.wait(10)
        stopped = pool.submit(_stop, item.source)
        try:
            deadline, blocked = monotonic() + 5, False
            while monotonic() < deadline:
                if item.admin.execute(
                    "SELECT EXISTS(SELECT 1 FROM pg_stat_activity "
                    "WHERE %s=ANY(pg_blocking_pids(pid))) AS blocked",
                    (seen["pid"],),
                ).fetchone()["blocked"]:
                    blocked = True
                    break
                sleep(0.01)
            assert blocked, "the actual Case stop must wait for this source/staging transaction"
            assert not stopped.done()
            assert (
                item.admin.execute("SELECT count(*) AS n FROM approval_requests").fetchone()["n"]
                == 0
            )
        finally:
            release.set()
        assert staging.result(timeout=10).termination_reason == "waiting_approval"
        response = stopped.result(timeout=10)
    assert response.status_code == 200, response.text
    assert (
        item.admin.execute(
            "SELECT status FROM approval_requests WHERE run_id=%s", (link["run_id"],)
        ).fetchone()["status"]
        == "cancelled"
    )
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
