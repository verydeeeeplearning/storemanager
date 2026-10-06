"""Default current-source reviewer -> atomic approval -> canonical nonce resume.

Registered source/artifact/model fixtures remain synthetic. No delivery is claimed.
"""

import pytest
from fastapi.testclient import TestClient
from src.infrastructure.api.main import create_app
from src.infrastructure.composition import parts

from test.integration.test_manager_contact_preparation_pg import inquiry as inquiry
from test.integration.test_manager_contact_runtime_link_pg import attach
from test.integration.test_manager_contact_runtime_link_pg import linked_inquiry as linked_inquiry
from test.integration.test_manager_contact_source_transaction_pg import _publish, _stop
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


@pytest.fixture
def staged_contact(linked_inquiry):
    item = linked_inquiry
    item.link = attach(item)
    (claim,) = item.queue.claim_due("contact-approve:stage", item.scope, limit=1)
    item.driver = _tick_driver(item.source.env["app"])
    outcome = item.driver(claim, item.scope)
    assert outcome.termination_reason == "waiting_approval"
    _settle(item.queue, claim, item.scope, outcome)
    item.approval = item.admin.execute(
        "SELECT * FROM approval_requests WHERE run_id=%s", (item.link["run_id"],)
    ).fetchone()
    service = parts.build_product_approval_service()
    assert service is not None
    item.api = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: item.owner,
            schedule_service=item.service,
            product_approval_service=service,
        )
    )
    return item


def approve(item):
    return item.api.post(
        f"/v1/approvals/approval:{item.approval['id']}/decision",
        headers={"Authorization": "Bearer owner"},
        json={"decision": "approve", "expected_preview_hash": item.approval["preview_hash"]},
    )


def test_default_reviewer_lists_only_exact_current_public_inquiry(staged_contact):
    item = staged_contact
    response = item.api.get("/v1/approvals", headers={"Authorization": "Bearer owner"})
    assert response.status_code == 200, response.text
    (review,) = response.json()["items"]
    assert review["review_state"] == "ready"
    assert review["manager_contact_preview"] == item.preparation["manager_contact_preview"]
    assert "selected_manager" not in review["manager_contact_preview"]
    assert "canonical_decision" not in review["manager_contact_preview"]
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


def test_normal_http_approval_resumes_once_through_the_existing_nonce_owner(staged_contact):
    item = staged_contact
    response = approve(item)
    assert response.status_code == 200, response.text
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 1
    assert (
        item.admin.execute("SELECT count(*) AS n FROM approved_action_steps").fetchone()["n"] == 4
    )
    (claim,) = item.queue.claim_due("contact-approve:resume", item.scope, limit=1)
    assert claim.status == "resuming"
    outcome = item.driver(claim, item.scope)
    assert outcome.done and outcome.termination_reason == "completed"
    _settle(item.queue, claim, item.scope, outcome)
    assert item.admin.execute("SELECT count(*) AS n FROM graph_resumes").fetchone()["n"] == 1
    assert item.queue.claim_due("contact-approve:replay", item.scope, limit=10) == ()
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 0
    )


def test_new_current_source_fact_redacts_the_review_and_blocks_atomic_approval(staged_contact):
    item = staged_contact
    _publish(item.source)
    review = item.api.get("/v1/approvals", headers={"Authorization": "Bearer owner"}).json()[
        "items"
    ][0]
    assert review["review_state"] == "unavailable" and review["manager_contact_preview"] is None
    response = approve(item)
    assert response.status_code == 409, response.text
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
    assert (
        item.admin.execute("SELECT count(*) AS n FROM approved_action_steps").fetchone()["n"] == 0
    )


def test_real_stop_after_approval_cancels_unstarted_linked_saga_and_resume(staged_contact):
    item = staged_contact
    response = approve(item)
    assert response.status_code == 200, response.text
    stopped = _stop(item.source)
    assert stopped.status_code == 200, stopped.text
    assert item.admin.execute("SELECT status FROM outbox").fetchone()["status"] == "cancelled"
    assert {
        row["status"]
        for row in item.admin.execute("SELECT status FROM approved_action_steps").fetchall()
    } == {"cancelled"}
    assert item.queue.claim_due("contact-approve:stopped", item.scope, limit=10) == ()
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 0
    )


def test_current_peer_owner_can_review_without_changing_the_original_sender(staged_contact):
    from dataclasses import replace
    from uuid import uuid4

    item = staged_contact
    original_owner = item.owner
    peer = str(uuid4())
    item.admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), original_owner.tenant_id, peer, original_owner.store_id),
    )
    item.owner = replace(original_owner, actor_id=peer)
    review = item.api.get("/v1/approvals", headers={"Authorization": "Bearer owner"})
    assert review.status_code == 200, review.text
    assert review.json()["items"][0]["review_state"] == "ready"
    assert approve(item).status_code == 200
    stored = item.admin.execute(
        "SELECT * FROM approval_requests WHERE id=%s", (item.approval["id"],)
    ).fetchone()
    assert str(stored["decided_by"]) == peer
    assert str(stored["caller_actor_id"]) == original_owner.actor_id
    assert stored["manager_contact_preview"] == item.preparation["manager_contact_preview"]


@pytest.mark.parametrize("changed", ["recipient_membership", "recipient_employment", "caller"])
def test_current_authority_revocation_refuses_atomic_contact_approval(staged_contact, changed):
    item = staged_contact
    if changed == "recipient_membership":
        item.admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
            (item.owner.tenant_id, item.recipients[0]),
        )
    elif changed == "recipient_employment":
        item.admin.execute(
            "UPDATE staff SET employment_status='resigned' WHERE tenant_id=%s AND staff_id=%s",
            (item.owner.tenant_id, item.recipients[0]),
        )
    else:
        item.admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
            (item.owner.tenant_id, item.owner.actor_id),
        )
    result = approve(item)
    assert result.status_code in {403, 409}, result.text
    assert (
        item.admin.execute("SELECT status FROM approval_requests").fetchone()["status"] == "pending"
    )
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
    assert (
        item.admin.execute("SELECT count(*) AS n FROM approved_action_steps").fetchone()["n"] == 0
    )
    assert item.admin.execute("SELECT count(*) AS n FROM graph_resumes").fetchone()["n"] == 0


def test_pending_staff_writer_refuses_approval_without_partial_rows(
    staged_contact, admin_conn_factory
):
    item = staged_contact
    with admin_conn_factory() as writer:
        writer.execute(
            "UPDATE staff SET employment_status='resigned' WHERE tenant_id=%s AND staff_id=%s",
            (item.owner.tenant_id, item.recipients[0]),
        )
        response = approve(item)
        assert response.status_code == 409, response.text
        writer.rollback()
    assert (
        item.admin.execute("SELECT status FROM approval_requests").fetchone()["status"] == "pending"
    )
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


def test_actual_step_insert_failure_rolls_back_approval_outbox_and_resume(staged_contact):
    from psycopg.errors import CheckViolation

    item = staged_contact
    item.admin.execute(
        "CREATE FUNCTION public.contact_test_refuse_step() RETURNS trigger "
        "LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'synthetic step failure' "
        "USING ERRCODE='23514'; END$$"
    )
    item.admin.execute(
        "CREATE TRIGGER contact_test_refuse_step BEFORE INSERT "
        "ON approved_action_steps FOR EACH ROW EXECUTE FUNCTION "
        "public.contact_test_refuse_step()"
    )
    try:
        with pytest.raises(CheckViolation, match="synthetic step failure"):
            approve(item)
    finally:
        item.admin.execute("DROP TRIGGER contact_test_refuse_step ON approved_action_steps")
        item.admin.execute("DROP FUNCTION public.contact_test_refuse_step()")
    assert (
        item.admin.execute("SELECT status FROM approval_requests").fetchone()["status"] == "pending"
    )
    assert (
        item.admin.execute(
            "SELECT status FROM graph_runs WHERE run_id=%s", (item.link["run_id"],)
        ).fetchone()["status"]
        == "waiting_approval"
    )
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
    assert (
        item.admin.execute("SELECT count(*) AS n FROM approved_action_steps").fetchone()["n"] == 0
    )
    assert item.admin.execute("SELECT count(*) AS n FROM graph_resumes").fetchone()["n"] == 0


def test_stop_winning_first_blocks_the_same_actual_approval(staged_contact):
    item = staged_contact
    assert _stop(item.source).status_code == 200
    result = approve(item)
    assert result.status_code == 409, result.text
    assert (
        item.admin.execute("SELECT status FROM approval_requests").fetchone()["status"]
        == "cancelled"
    )
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


def test_actual_approval_commit_precedes_competing_case_stop(staged_contact, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic, sleep

    from src.infrastructure.persistence.manager_contact_preparations import (
        PostgresManagerContactPreparations,
    )

    item = staged_contact
    entered, release = Event(), Event()
    seen = {}
    original = PostgresManagerContactPreparations.validate_approval_in_transaction

    def hold(self, cur, *args, **kwargs):
        result = original(self, cur, *args, **kwargs)
        cur.execute("SELECT pg_backend_pid() AS pid")
        seen["pid"] = cur.fetchone()["pid"]
        entered.set()
        assert release.wait(10)
        return result

    monkeypatch.setattr(
        PostgresManagerContactPreparations, "validate_approval_in_transaction", hold
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        approving = pool.submit(approve, item)
        assert entered.wait(10)
        stopping = pool.submit(_stop, item.source)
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
            assert blocked, "actual Case stop must wait for the real approval transaction"
            assert not stopping.done()
            assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
        finally:
            release.set()
        response = approving.result(timeout=10)
        assert response.status_code == 200, response.text
        stopped = stopping.result(timeout=10)
    assert stopped.status_code == 200, stopped.text
    assert item.admin.execute("SELECT status FROM outbox").fetchone()["status"] == "cancelled"
    assert item.queue.claim_due("contact-approve:after-native-stop", item.scope, limit=10) == ()
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 0
    )


def test_current_cycle_writer_cannot_make_case_first_approval_wait(
    staged_contact, admin_conn_factory
):
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic, sleep

    item = staged_contact
    with admin_conn_factory() as writer:
        writer.execute(
            "SELECT id FROM schedule_cycles WHERE tenant_id=%s AND id=%s FOR UPDATE",
            (item.owner.tenant_id, item.cycle),
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            deciding = pool.submit(approve, item)
            try:
                deadline = monotonic() + 2
                while monotonic() < deadline and not deciding.done():
                    sleep(0.01)
                assert deciding.done(), (
                    "Case-first approval must refuse a held cycle, "
                    "not wait behind a cycle-first employee writer"
                )
                response = deciding.result(timeout=5)
                assert response.status_code == 409, response.text
            finally:
                writer.rollback()
    assert (
        item.admin.execute("SELECT status FROM approval_requests").fetchone()["status"] == "pending"
    )
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
