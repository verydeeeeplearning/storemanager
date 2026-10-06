"""Actual default APP publisher and only-own request reader; no real egress."""

from dataclasses import replace
from threading import Event
from time import monotonic

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.infrastructure.api.main import create_app
from src.infrastructure.composition import parts
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateSagaToolRegistry,
    AggregateSagaWorker,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_contact_preparation_api_pg import client, post
from test.integration.test_manager_contact_preparation_pg import inquiry as inquiry
from test.integration.test_manager_contact_preparation_pg import prepare
from test.integration.test_manager_contact_product_approval_pg import approve
from test.integration.test_manager_contact_product_approval_pg import (
    staged_contact as staged_contact,
)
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


def resume(item):
    response = approve(item)
    assert response.status_code == 200, response.text
    (claim,) = item.queue.claim_due("contact-app:resume", item.scope, limit=1)
    outcome = item.driver(claim, item.scope)
    assert outcome.done and outcome.termination_reason == "completed"
    _settle(item.queue, claim, item.scope, outcome)


def staff_api(item, recipient):
    identity = replace(
        item.owner, actor_id=recipient, role="staff", store_id=item.source.scope.store_id
    )
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: identity,
            schedule_service=item.service,
        )
    )


def test_default_effect_owner_publishes_exact_app_content_and_only_own_reader(staged_contact):
    item = staged_contact
    resume(item)
    worker = parts.build_aggregate_saga_worker(item.source.env["app"])
    assert worker.dispatch(item.scope, worker_id="contact-app:initial") == 2
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 2
    )
    assert (
        item.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_receipts WHERE "
            "result='app_available'"
        ).fetchone()["n"]
        == 2
    )
    before = item.admin.execute(
        "SELECT count(*) AS n FROM manager_vacancy_contact_receipts"
    ).fetchone()["n"]
    for recipient in item.recipients:
        api = staff_api(item, recipient)
        response = api.get(
            f"/v1/vacancies/{item.vacancy}/me", headers={"Authorization": "Bearer staff"}
        )
        assert response.status_code == 200, response.text
        (message,) = response.json()["data"]["contact_messages"]
        assert message["message"] == item.contact.message
        assert message["phase"] == "initial" and message["channel"] == "app"
        assert message["availability_state"] == "available"
        assert message["published_at"] is not None
        assert set(message) == {
            "id",
            "phase",
            "message",
            "channel",
            "sender_label",
            "published_at",
            "availability_state",
        }
        other = next(staff for staff in item.recipients if staff != recipient)
        assert other not in response.text
        assert (
            "private_snapshot_hash" not in response.text
            and "canonical_decision_hash" not in response.text
        )
        assert (
            api.get(
                f"/v1/vacancies/{item.vacancy}/me", headers={"Authorization": "Bearer staff"}
            ).status_code
            == 200
        )
    assert (
        item.admin.execute("SELECT count(*) AS n FROM manager_vacancy_contact_receipts").fetchone()[
            "n"
        ]
        == before
    )
    assert worker.dispatch(item.scope, worker_id="contact-app:before-due") == 0
    assert (
        item.admin.execute(
            "SELECT count(*) AS n FROM approved_action_steps WHERE status='pending' AND "
            "started_at IS NULL AND attempt_count=0"
        ).fetchone()["n"]
        == 2
    )


def test_default_effect_owner_keeps_current_kill_switch_before_app_publication(staged_contact):
    item = staged_contact
    resume(item)
    item.admin.execute(
        "UPDATE tenant_policies SET effect_kill_switch=true WHERE tenant_id=%s",
        (item.owner.tenant_id,),
    )
    worker = parts.build_aggregate_saga_worker(item.source.env["app"])
    assert worker.dispatch(item.scope, worker_id="contact-app:killed") == 0
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 0
    )
    assert (
        item.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_receipts WHERE "
            "result='app_available'"
        ).fetchone()["n"]
        == 0
    )


def wait_until_reviewed_due(item):
    limit = monotonic() + 35
    while (
        item.admin.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        < item.contact.followup_at
    ):
        assert monotonic() < limit, "actual database clock did not reach the reviewed due time"
        Event().wait(0.05)


@pytest.mark.parametrize("inquiry", [{"followup_seconds": 12}], indirect=True)
@pytest.mark.parametrize("reply", [None, "available", "question"])
def test_real_clock_followup_rechecks_own_reply_and_survives_worker_restart(staged_contact, reply):
    item = staged_contact
    resume(item)
    worker = parts.build_aggregate_saga_worker(item.source.env["app"])
    assert worker.dispatch(item.scope, worker_id="contact-app:initial") == 2
    assert worker.dispatch(item.scope, worker_id="contact-app:early") == 0
    if reply is not None:
        response = staff_api(item, item.recipients[0]).post(
            f"/v1/vacancies/{item.vacancy}/responses/me",
            headers={"Authorization": "Bearer staff"},
            json={"response": reply, "idempotency_key": "contact-app:own-response"},
        )
        assert response.status_code == 201, response.text
        assert response.json()["artifact_kind"] == "candidate_response"
    wait_until_reviewed_due(item)
    restarted = parts.build_aggregate_saga_worker(item.source.env["app"])
    assert restarted.dispatch(item.scope, worker_id="contact-app:followup") == 2
    receipts = item.admin.execute(
        "SELECT recipient_id,phase,result,skip_reason,published_at FROM "
        "manager_vacancy_contact_receipts ORDER BY recipient_id,phase"
    ).fetchall()
    assert len(receipts) == 4
    expected_visible = 4 if reply is None else 3
    assert sum(row["result"] == "app_available" for row in receipts) == expected_visible
    for recipient in item.recipients:
        initial = next(
            row
            for row in receipts
            if row["recipient_id"] == recipient and row["phase"] == "initial"
        )
        followup = next(
            row
            for row in receipts
            if row["recipient_id"] == recipient and row["phase"] == "followup"
        )
        assert initial["published_at"] < item.contact.followup_at
        if reply is not None and recipient == item.recipients[0]:
            assert followup["result"] == "skipped" and followup["skip_reason"] == "answered"
            assert followup["published_at"] is None
        else:
            assert (
                followup["result"] == "app_available"
                and followup["published_at"] >= item.contact.followup_at
            )
    assert restarted.dispatch(item.scope, worker_id="contact-app:retry") == 0
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"]
        == expected_visible
    )


@pytest.mark.parametrize(
    "change",
    [
        "source",
        "stop",
        "caller_revoked",
        "approver_revoked",
        "recipient_revoked",
        "recipient_resigned",
        "tool_revoked",
    ],
)
def test_current_authority_changes_before_actual_app_effect_create_no_content(
    staged_contact, change
):
    item = staged_contact
    resume(item)
    if change == "source":
        _publish(item.source)
    elif change == "stop":
        stopped = _stop(item.source)
        assert stopped.status_code == 200, stopped.text
    elif change in {"caller_revoked", "approver_revoked"}:
        actor = (
            item.owner.actor_id
            if change == "caller_revoked"
            else str(item.approval["decided_by"] or item.owner.actor_id)
        )
        item.admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (actor,)
        )
    elif change == "recipient_revoked":
        item.admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (item.recipients[0],)
        )
    elif change == "recipient_resigned":
        item.admin.execute(
            "UPDATE staff SET employment_status='resigned' WHERE staff_id=%s", (item.recipients[0],)
        )
    else:
        item.admin.execute(
            "UPDATE tenant_policies SET allowed_tools=%s WHERE tenant_id=%s",
            (Jsonb(["manager_schedule_context"]), item.owner.tenant_id),
        )
    worker = parts.build_aggregate_saga_worker(item.source.env["app"])
    assert worker.dispatch(item.scope, worker_id="contact-app:changed") == 0
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 0
    )
    assert (
        item.admin.execute("SELECT count(*) AS n FROM manager_vacancy_contact_receipts").fetchone()[
            "n"
        ]
        == 0
    )


def test_staff_receipt_rls_is_own_read_only_and_revocation_is_immediate(staged_contact):
    item = staged_contact
    resume(item)
    assert (
        parts.build_aggregate_saga_worker(item.source.env["app"]).dispatch(
            item.scope, worker_id="contact-app:rls"
        )
        == 2
    )
    staff_id = item.recipients[0]
    with (
        item.source.env["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        GucTenantScope(item.owner.tenant_id, staff_id, "staff").apply(conn)
        rows = cur.execute("SELECT * FROM manager_vacancy_contact_receipts").fetchall()
        assert len(rows) == 1 and rows[0]["recipient_id"] == staff_id
    item.admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (staff_id,)
    )
    with (
        item.source.env["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        GucTenantScope(item.owner.tenant_id, staff_id, "staff").apply(conn)
        assert cur.execute("SELECT * FROM manager_vacancy_contact_receipts").fetchall() == []
    with pytest.raises(InsufficientPrivilege), item.source.env["app"]() as conn, conn.transaction():
        GucTenantScope(item.owner.tenant_id, item.owner.actor_id, "owner").apply(conn)
        conn.execute("DELETE FROM manager_vacancy_contact_receipts")
    with pytest.raises(InsufficientPrivilege):
        item.admin.execute(
            "UPDATE manager_vacancy_contact_receipts SET published_at=clock_timestamp()"
        )


def test_new_normal_preparation_cannot_republish_the_same_vacancy_recipient_phase(staged_contact):
    item = staged_contact
    resume(item)
    worker = parts.build_aggregate_saga_worker(item.source.env["app"])
    assert worker.dispatch(item.scope, worker_id="contact-app:first") == 2
    item.preparation = prepare(item, key="contact-app:second-preparation")
    item.link = attach(item)
    (claim,) = item.queue.claim_due("contact-app:second-stage", item.scope, limit=1)
    outcome = item.driver(claim, item.scope)
    assert outcome.termination_reason == "waiting_approval"
    _settle(item.queue, claim, item.scope, outcome)
    item.approval = item.admin.execute(
        "SELECT * FROM approval_requests WHERE run_id=%s", (item.link["run_id"],)
    ).fetchone()
    resume(item)
    assert (
        parts.build_aggregate_saga_worker(item.source.env["app"]).dispatch(
            item.scope, worker_id="contact-app:second"
        )
        == 2
    )
    rows = item.admin.execute(
        "SELECT phase,result,skip_reason FROM manager_vacancy_contact_receipts ORDER BY result"
    ).fetchall()
    assert len(rows) == 4
    assert sum(row["result"] == "app_available" for row in rows) == 2
    assert (
        sum(row["result"] == "skipped" and row["skip_reason"] == "already_recorded" for row in rows)
        == 2
    )
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 2
    )


@pytest.mark.parametrize(
    "change", ["caller_revoked", "recipient_revoked", "receipt_insert_failure"]
)
def test_actual_change_after_started_claim_rolls_back_app_content_without_unknown_effect(
    staged_contact, change
):
    item = staged_contact
    resume(item)
    owned = parts.build_aggregate_saga_worker(item.source.env["app"])
    called = False

    def effect(claim, scope):
        nonlocal called
        if not called:
            called = True
            actual = item.admin.execute(
                "SELECT started_at,status FROM approved_action_steps WHERE step_id=%s",
                (claim.step_id,),
            ).fetchone()
            assert actual["started_at"] is not None and actual["status"] == "leased"
            if change in {"caller_revoked", "recipient_revoked"}:
                actor = item.owner.actor_id if change == "caller_revoked" else item.recipients[0]
                item.admin.execute(
                    "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (actor,)
                )
            else:
                item.admin.execute(
                    "CREATE FUNCTION public.synthetic_contact_receipt_failure() RETURNS "
                    "trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic "
                    "rollback proof' USING ERRCODE='23514'; END $$"
                )
                item.admin.execute(
                    "CREATE TRIGGER synthetic_contact_receipt_failure BEFORE INSERT ON "
                    "manager_vacancy_contact_receipts FOR EACH ROW EXECUTE FUNCTION "
                    "public.synthetic_contact_receipt_failure()"
                )
        spec = owned._registry.resolve(claim)
        assert spec is not None
        return spec.handler(claim, scope)

    registry = AggregateSagaToolRegistry(
        replace(spec, handler=effect) if spec.tool_name == "manager_vacancy_contact" else spec
        for spec in owned._registry._bindings.values()
    )
    worker = AggregateSagaWorker(owned._service, registry, owned._authorizer)
    try:
        assert worker.dispatch(item.scope, worker_id="contact-app:effect-gap") == 0
        assert called
        assert (
            item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"]
            == 0
        )
        assert (
            item.admin.execute(
                "SELECT count(*) AS n FROM manager_vacancy_contact_receipts"
            ).fetchone()["n"]
            == 0
        )
        states = item.admin.execute("SELECT status FROM approved_action_steps").fetchall()
        assert sum(row["status"] == "failed" for row in states) == 1
        assert all(row["status"] in {"failed", "cancelled"} for row in states)
        assert item.admin.execute("SELECT status FROM outbox").fetchone()["status"] == "dead_letter"
    finally:
        if change == "receipt_insert_failure":
            item.admin.execute(
                "DROP TRIGGER IF EXISTS synthetic_contact_receipt_failure ON "
                "manager_vacancy_contact_receipts"
            )
            item.admin.execute("DROP FUNCTION IF EXISTS public.synthetic_contact_receipt_failure()")


@pytest.mark.parametrize("owner_scoped", [True, False])
def test_actual_product_http_entry_links_and_reaches_staff_app_through_normal_owners(
    linked_inquiry,
    owner_scoped,
):
    item = linked_inquiry
    if not owner_scoped:
        item.owner = replace(item.owner, store_id=None)
    service = parts.build_schedule_service(runtime_gateway=item.gateway)
    assert service is not None
    api = client(item, service=service)
    response = post(api, item)
    assert response.status_code == 201, response.text
    queued = response.json()
    assert queued["runtime_linkage_status"] == "linked"
    assert queued["run_id"] is not None
    assert "aggregate_steps" not in queued and "step_payloads" not in queued
    assert post(api, item).json() == queued
    (claim,) = item.queue.claim_due("contact-app:http-stage", item.scope, limit=1)
    assert claim.run_id == queued["run_id"]
    item.driver = _tick_driver(item.source.env["app"])
    outcome = item.driver(claim, item.scope)
    assert outcome.termination_reason == "waiting_approval"
    _settle(item.queue, claim, item.scope, outcome)
    item.approval = item.admin.execute(
        "SELECT * FROM approval_requests WHERE run_id=%s", (queued["run_id"],)
    ).fetchone()
    item.api = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: item.owner,
            schedule_service=service,
            product_approval_service=parts.build_product_approval_service(),
        )
    )
    resume(item)
    assert (
        parts.build_aggregate_saga_worker(item.source.env["app"]).dispatch(
            item.scope, worker_id="contact-app:http-publish"
        )
        == 2
    )
    own = staff_api(item, item.recipients[0]).get(
        f"/v1/vacancies/{item.vacancy}/me", headers={"Authorization": "Bearer staff"}
    )
    assert own.status_code == 200, own.text
    assert own.json()["data"]["contact_messages"][0]["message"] == item.contact.message


@pytest.mark.parametrize("inquiry", [{"followup_seconds": 12}], indirect=True)
def test_followup_never_uses_precommit_publication_time(staged_contact):
    item = staged_contact
    resume(item)
    # Actual DB INSERT is stamped first; commit happens after the reviewed due instant.
    item.admin.execute(
        "CREATE OR REPLACE FUNCTION app.synthetic_delay_contact_commit() RETURNS trigger "
        "LANGUAGE plpgsql AS $$ BEGIN IF NEW.phase='initial' THEN PERFORM pg_sleep(13); "
        "END IF; RETURN NEW; END $$"
    )
    item.admin.execute(
        "CREATE TRIGGER zz_synthetic_delay_contact_commit BEFORE INSERT ON "
        "manager_vacancy_contact_receipts FOR EACH ROW "
        "EXECUTE FUNCTION app.synthetic_delay_contact_commit()"
    )
    default = parts.build_aggregate_saga_worker(item.source.env["app"])
    initial_only = AggregateSagaWorker(
        default._service, default._registry, default._authorizer, max_steps_per_tick=2
    )
    try:
        assert initial_only.dispatch(item.scope, worker_id="contact-app:delayed-commit") == 2
    finally:
        item.admin.execute(
            "DROP TRIGGER zz_synthetic_delay_contact_commit ON manager_vacancy_contact_receipts"
        )
        item.admin.execute("DROP FUNCTION app.synthetic_delay_contact_commit()")
    rows = item.admin.execute(
        "SELECT recipient_id,published_at FROM manager_vacancy_contact_receipts "
        "WHERE phase='initial' ORDER BY published_at"
    ).fetchall()
    assert len(rows) == 2 and rows[0]["published_at"] < item.contact.followup_at
    assert item.admin.execute("SELECT clock_timestamp() AS now").fetchone()["now"] > (
        item.contact.followup_at
    )
    restarted = parts.build_aggregate_saga_worker(item.source.env["app"])
    assert restarted.dispatch(item.scope, worker_id="contact-app:after-delayed-commit") == 2
    followups = item.admin.execute(
        "SELECT result,skip_reason FROM manager_vacancy_contact_receipts WHERE phase='followup'"
    ).fetchall()
    assert len(followups) == 2
    assert all(
        row["result"] == "skipped" and row["skip_reason"] == "initial_too_late" for row in followups
    )
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 2
    )


def test_same_transaction_cannot_forge_postcommit_availability(staged_contact):
    item = staged_contact
    resume(item)
    item.admin.execute(
        "CREATE OR REPLACE FUNCTION app.synthetic_same_transaction_observation() RETURNS "
        "trigger LANGUAGE plpgsql AS $$ BEGIN INSERT INTO "
        "manager_vacancy_contact_availability_observations(tenant_id,receipt_id,store_id,step_id) "
        "VALUES(NEW.tenant_id,NEW.id,NEW.store_id,NEW.step_id); RETURN NEW; END $$"
    )
    item.admin.execute(
        "CREATE TRIGGER synthetic_same_transaction_observation AFTER INSERT ON "
        "manager_vacancy_contact_receipts FOR EACH ROW EXECUTE FUNCTION "
        "app.synthetic_same_transaction_observation()"
    )
    try:
        worker = parts.build_aggregate_saga_worker(item.source.env["app"])
        assert worker.dispatch(item.scope, worker_id="contact-app:same-transaction") == 0
        assert (
            item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"]
            == 0
        )
        assert (
            item.admin.execute(
                "SELECT count(*) AS n FROM manager_vacancy_contact_receipts"
            ).fetchone()["n"]
            == 0
        )
        assert item.admin.execute("SELECT status FROM outbox").fetchone()["status"] == "dead_letter"
        assert (
            item.admin.execute(
                "SELECT count(*) AS n FROM approved_action_steps WHERE status='failed'"
            ).fetchone()["n"]
            == 1
        )
    finally:
        item.admin.execute(
            "DROP TRIGGER synthetic_same_transaction_observation ON "
            "manager_vacancy_contact_receipts"
        )
        item.admin.execute("DROP FUNCTION app.synthetic_same_transaction_observation()")


def test_postcommit_observation_failure_preserves_content_as_unknown_without_retry(staged_contact):
    item = staged_contact
    resume(item)
    item.admin.execute(
        "CREATE OR REPLACE FUNCTION app.synthetic_observation_failure() RETURNS trigger "
        "LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic postcommit proof' "
        "USING ERRCODE='23514'; END $$"
    )
    item.admin.execute(
        "CREATE TRIGGER synthetic_observation_failure BEFORE INSERT ON "
        "manager_vacancy_contact_availability_observations FOR EACH ROW "
        "EXECUTE FUNCTION app.synthetic_observation_failure()"
    )
    try:
        worker = parts.build_aggregate_saga_worker(item.source.env["app"])
        assert worker.dispatch(item.scope, worker_id="contact-app:postcommit-failure") == 0
        assert (
            item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"]
            == 1
        )
        assert (
            item.admin.execute(
                "SELECT count(*) AS n FROM manager_vacancy_contact_receipts "
                "WHERE result='app_available'"
            ).fetchone()["n"]
            == 1
        )
        assert (
            item.admin.execute(
                "SELECT count(*) AS n FROM manager_vacancy_contact_availability_observations"
            ).fetchone()["n"]
            == 0
        )
        assert (
            item.admin.execute(
                "SELECT count(*) AS n FROM approved_action_steps WHERE status='outcome_unknown'"
            ).fetchone()["n"]
            == 1
        )
        assert (
            parts.build_aggregate_saga_worker(item.source.env["app"]).dispatch(
                item.scope, worker_id="contact-app:unknown-restart"
            )
            == 0
        )
        receipt = item.admin.execute(
            "SELECT recipient_id FROM manager_vacancy_contact_receipts"
        ).fetchone()
        own = staff_api(item, receipt["recipient_id"]).get(
            f"/v1/vacancies/{item.vacancy}/me", headers={"Authorization": "Bearer staff"}
        )
        assert own.status_code == 200 and len(own.json()["data"]["contact_messages"]) == 1
        stopped = _stop(item.source)
        assert stopped.status_code == 200, stopped.text
        assert (
            item.admin.execute(
                "SELECT lifecycle FROM manager_cases WHERE case_id=%s", (item.source.case_id,)
            ).fetchone()["lifecycle"]
            == "needs_takeover"
        )
    finally:
        item.admin.execute(
            "DROP TRIGGER synthetic_observation_failure ON "
            "manager_vacancy_contact_availability_observations"
        )
        item.admin.execute("DROP FUNCTION app.synthetic_observation_failure()")


def test_actual_case_stop_after_publication_keeps_content_and_cancels_followups(staged_contact):
    item = staged_contact
    resume(item)
    worker = parts.build_aggregate_saga_worker(item.source.env["app"])
    assert worker.dispatch(item.scope, worker_id="contact-app:initial-before-stop") == 2
    before = item.admin.execute(
        "SELECT lifecycle,version FROM manager_cases WHERE case_id=%s", (item.source.case_id,)
    ).fetchone()
    assert before["lifecycle"] == "detected"
    stopped = _stop(item.source)
    assert stopped.status_code == 200, stopped.text
    after = item.admin.execute(
        "SELECT lifecycle,version FROM manager_cases WHERE case_id=%s", (item.source.case_id,)
    ).fetchone()
    assert after["lifecycle"] == "needs_takeover" and after["version"] == before["version"] + 2
    assert (
        item.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_receipts WHERE "
            "result='app_available'"
        ).fetchone()["n"]
        == 2
    )
    states = item.admin.execute("SELECT status FROM approved_action_steps").fetchall()
    assert sum(row["status"] == "completed" for row in states) == 2
    assert sum(row["status"] == "cancelled" for row in states) == 2
    assert (
        parts.build_aggregate_saga_worker(item.source.env["app"]).dispatch(
            item.scope, worker_id="contact-app:stopped-restart"
        )
        == 0
    )


def test_case_stop_second_transition_failure_rolls_back_all_authorities(staged_contact):
    from psycopg.errors import CheckViolation

    item = staged_contact
    resume(item)
    worker = parts.build_aggregate_saga_worker(item.source.env["app"])
    assert worker.dispatch(item.scope, worker_id="contact-app:before-stop-rollback") == 2
    before = item.admin.execute(
        "SELECT lifecycle,version FROM manager_cases WHERE case_id=%s", (item.source.case_id,)
    ).fetchone()
    event_count = item.admin.execute(
        "SELECT count(*) AS n FROM manager_case_events WHERE case_id=%s", (item.source.case_id,)
    ).fetchone()["n"]
    item.admin.execute(
        "CREATE OR REPLACE FUNCTION app.synthetic_contact_stop_failure() RETURNS trigger "
        "LANGUAGE plpgsql AS $$ BEGIN IF NEW.lifecycle='needs_takeover' THEN "
        "RAISE EXCEPTION 'synthetic stop transaction proof' USING ERRCODE='23514'; "
        "END IF; RETURN NEW; END $$"
    )
    item.admin.execute(
        "CREATE TRIGGER synthetic_contact_stop_failure BEFORE UPDATE ON manager_cases "
        "FOR EACH ROW EXECUTE FUNCTION app.synthetic_contact_stop_failure()"
    )
    try:
        with pytest.raises(CheckViolation):
            _stop(item.source)
        assert (
            item.admin.execute(
                "SELECT lifecycle,version FROM manager_cases WHERE case_id=%s",
                (item.source.case_id,),
            ).fetchone()
            == before
        )
        assert (
            item.admin.execute(
                "SELECT count(*) AS n FROM manager_case_events WHERE case_id=%s",
                (item.source.case_id,),
            ).fetchone()["n"]
            == event_count
        )
        assert (
            item.admin.execute(
                "SELECT count(*) AS n FROM approved_action_steps WHERE "
                "status='pending' AND cancel_requested_at IS NULL"
            ).fetchone()["n"]
            == 2
        )
        assert item.admin.execute("SELECT status,cancel_requested_at FROM outbox").fetchone() == {
            "status": "pending",
            "cancel_requested_at": None,
        }
        assert (
            item.admin.execute(
                "SELECT count(*) AS n FROM manager_vacancy_contact_receipts "
                "WHERE result='app_available'"
            ).fetchone()["n"]
            == 2
        )
    finally:
        item.admin.execute("DROP TRIGGER synthetic_contact_stop_failure ON manager_cases")
        item.admin.execute("DROP FUNCTION app.synthetic_contact_stop_failure()")


def test_actual_stop_after_started_claim_prevents_the_local_app_effect(staged_contact):
    item = staged_contact
    resume(item)
    owned = parts.build_aggregate_saga_worker(item.source.env["app"])
    called = False

    def stop_before_effect(claim, scope):
        nonlocal called
        called = True
        actual = item.admin.execute(
            "SELECT started_at FROM approved_action_steps WHERE step_id=%s", (claim.step_id,)
        ).fetchone()
        assert actual["started_at"] is not None
        stopped = _stop(item.source)
        assert stopped.status_code == 200, stopped.text
        spec = owned._registry.resolve(claim)
        return spec.handler(claim, scope)

    registry = AggregateSagaToolRegistry(
        replace(spec, handler=stop_before_effect)
        if spec.tool_name == "manager_vacancy_contact"
        else spec
        for spec in owned._registry._bindings.values()
    )
    worker = AggregateSagaWorker(owned._service, registry, owned._authorizer)
    assert worker.dispatch(item.scope, worker_id="contact-app:stop-before-effect") == 0 and called
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 0
    )
    assert (
        item.admin.execute("SELECT count(*) AS n FROM manager_vacancy_contact_receipts").fetchone()[
            "n"
        ]
        == 0
    )
    assert (
        item.admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE case_id=%s", (item.source.case_id,)
        ).fetchone()["lifecycle"]
        == "needs_takeover"
    )
    assert (
        parts.build_aggregate_saga_worker(item.source.env["app"]).dispatch(
            item.scope, worker_id="contact-app:after-started-stop"
        )
        == 0
    )


def test_real_publication_transaction_precedes_competing_stop(staged_contact, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from src.infrastructure.api.schedules import PostgresScheduleService

    item = staged_contact
    resume(item)
    entered, release = Event(), Event()
    seen = {}
    original = PostgresScheduleService._create_candidate_snapshot

    def hold(self, cur, *args, **kwargs):
        value = original(self, cur, *args, **kwargs)
        cur.execute("SELECT pg_backend_pid() AS pid")
        seen["pid"] = cur.fetchone()["pid"]
        entered.set()
        assert release.wait(10)
        return value

    monkeypatch.setattr(PostgresScheduleService, "_create_candidate_snapshot", hold)
    default = parts.build_aggregate_saga_worker(item.source.env["app"])
    worker = AggregateSagaWorker(
        default._service, default._registry, default._authorizer, max_steps_per_tick=1
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        publishing = pool.submit(
            worker.dispatch, item.scope, worker_id="contact-app:held-publication"
        )
        assert entered.wait(10)
        stopping = pool.submit(_stop, item.source)
        try:
            deadline, blocked = monotonic() + 5, False
            while monotonic() < deadline:
                if item.admin.execute(
                    "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE "
                    "%s=ANY(pg_blocking_pids(pid))) AS blocked",
                    (seen["pid"],),
                ).fetchone()["blocked"]:
                    blocked = True
                    break
                Event().wait(0.01)
            assert blocked and not stopping.done(), (
                "actual stop must wait for the actual Case-first publication transaction"
            )
            assert (
                item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()[
                    "n"
                ]
                == 0
            )
        finally:
            release.set()
        assert publishing.result(timeout=10) in {0, 1}
        stopped = stopping.result(timeout=10)
    assert stopped.status_code == 200, stopped.text
    assert (
        item.admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE case_id=%s", (item.source.case_id,)
        ).fetchone()["lifecycle"]
        == "needs_takeover"
    )
    assert (
        item.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 1
    )
    assert (
        item.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_receipts WHERE "
            "result='app_available'"
        ).fetchone()["n"]
        == 1
    )
    assert (
        parts.build_aggregate_saga_worker(item.source.env["app"]).dispatch(
            item.scope, worker_id="contact-app:after-held-stop"
        )
        == 0
    )
