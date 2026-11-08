"""Native question/handover -> actual recipient -> same Case and durable alert evidence."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.manager_agent_questions import ManagerAgentQuestions
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.agents.entities.delivery import DeliveryRecord
from src.domain.agents.value_objects.enums import DeliveryStatus
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.services.reminder_policy import ReminderPolicy
from src.domain.value_objects.delivery_stage import DeliveryStage
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.agents.persistence.ledger_repo import StoreLedger
from src.infrastructure.agents.store_seam import PostgresTenantStore
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.api.manager_agent_questions import create_manager_questions_router
from src.infrastructure.composition import build_agent_notifier
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_case_notifications import (
    PostgresManagerCaseNotifications,
)
from src.infrastructure.persistence.notification_reminders import PostgresNotificationAdmission

from test.builders import make_run_context
from test.integration.test_agent_notify_wiring_pg import _candidate
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def test_short_lived_question_records_cannot_cascade_delete_the_case_notification_budget(pg_admin):
    links = pg_admin.execute(
        "SELECT confdeltype FROM pg_constraint WHERE conrelid=%s::regclass "
        "AND confrelid=%s::regclass AND contype='f'",
        ("notification_reminder_attempts", "agent_manager_case_tool_receipts"),
    ).fetchall()
    assert all(row["confdeltype"] != "c" for row in links), (
        "question body retention must not reset the Case reminder budget"
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) n FROM pg_constraint WHERE conrelid=%s::regclass "
            "AND confrelid=%s::regclass AND contype='f'",
            ("notification_reminder_attempts", "notification_deliveries"),
        ).fetchone()["n"]
        == 1
    )


def _identity(value):
    actor = value["env"]["access"]
    return ProductIdentity(actor.tenant_id, actor.actor_id, actor.role)


def _detail(value):
    return PostgresManagerService(value["env"]["app"]).case_detail(
        _identity(value), value["case_id"]
    )


def _notes(value):
    return (
        value["env"]["admin"]
        .execute("SELECT * FROM notification_deliveries ORDER BY created_at,id")
        .fetchall()
    )


def _browser_snapshot(detail, name):
    # Public DTO from synthetic PG; no credentials or raw runtime input.
    folder = Path("tmp")
    folder.mkdir(exist_ok=True)
    (folder / f"reminder-native-browser-{name}.json").write_text(
        detail.model_dump_json(indent=2), encoding="utf-8"
    )


def _prior_alert(value, *, interval=21600):
    """A different legitimate run already published this Case to the same actual owner."""
    access, context = value["env"]["access"], value["context"]
    ctx = make_run_context(
        tenant_id=access.tenant_id,
        store_id=context.identity.store_id,
        actor_id=access.actor_id,
        run_id=str(uuid4()),
        capability="mon03",
    )
    ctx = replace(
        ctx,
        policy=replace(
            ctx.policy,
            autonomy_limits={
                **ctx.policy.autonomy_limits,
                "notification_reminder_interval_seconds": interval,
            },
        ),
    )
    PostgresRunStateStore(value["env"]["app"]).create(
        ctx.identity, ctx.policy, value["scope"], capability="mon03"
    )
    [claim] = PostgresRunQueue(value["env"]["app"]).claim_due(
        "prior-alert", value["scope"], limit=1
    )
    assert claim.run_id == ctx.identity.run_id
    ctx = replace(ctx, run_version=claim.run_version, lease_owner=claim.lease_owner)
    return build_agent_notifier(ctx=ctx, scope=value["scope"], app_factory=value["env"]["app"])


@pytest.mark.parametrize("action", ["ask_owner", "handover"])
def test_native_attention_is_published_to_the_actual_owner_on_the_same_case(followup_env, action):
    value, ctx = followup_env, followup_env["context"]
    if action == "ask_owner":
        value["tools"].ask_owner(ctx, value["case_id"], "확인할 자료가 필요합니다.", "native-alert")
    else:
        value["tools"].handover(ctx, value["case_id"], "needs_human", "native-alert")
    rows = _notes(value)
    assert len(rows) == 1, "a native attention transition must publish its own in-app notice"
    [note] = rows
    assert note["target_ref"] == value["env"]["access"].actor_id != ctx.identity.actor_id
    assert str(note["run_id"]) == ctx.identity.run_id and note["channel"] == "app"
    assert note["published_at"] and note["reached_at"] is None and note["read_at"] is None
    detail = _detail(value)
    state = getattr(detail, "notification", None)
    assert state and state.status == "app_published" and state.reason is None
    assert state.delivery_stage.value == "app_published"
    if action == "ask_owner":
        _browser_snapshot(detail, "published")
    assert detail.case.case_id == value["case_id"]
    assert detail.case.lifecycle == CaseLifecycle.NEEDS_TAKEOVER.value
    admin = value["env"]["admin"]
    assert admin.execute("SELECT count(*) n FROM manager_cases").fetchone()["n"] == 1
    assert admin.execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def test_cooldown_is_recorded_without_hiding_the_native_question(followup_env):
    value = followup_env
    notifier = _prior_alert(value)
    published = notifier.send("ignored", value["case_id"], _candidate())
    value["tools"].ask_owner(
        value["context"], value["case_id"], "추가 자료가 필요합니다.", "held-alert"
    )
    detail = _detail(value)
    state = getattr(detail, "notification", None)
    assert state and state.status == "suppressed" and state.reason == "cooldown"
    assert state.retry_at == published.evidence.published_at + timedelta(hours=6)
    _browser_snapshot(detail, "cooldown")
    assert detail.case.lifecycle == CaseLifecycle.NEEDS_TAKEOVER.value
    assert len(_notes(value)) == 1
    assert (
        value["env"]["admin"]
        .execute("SELECT count(*) n FROM agent_manager_case_notes")
        .fetchone()["n"]
        == 1
    )
    briefing = PostgresManagerService(value["env"]["app"]).today(
        _identity(value), store_id=value["context"].identity.store_id
    )
    items = [
        item
        for item in (*briefing.decision_items, *briefing.in_progress_items)
        if item.case_id == value["case_id"]
    ]
    assert len(items) == 1 and items[0].notification.reason == "cooldown"


def test_repeat_limit_survives_a_change_from_legacy_signal_to_native_attention(followup_env):
    value = followup_env
    notifier = _prior_alert(value, interval=1)
    for index in range(3):
        if index:
            sleep(1.05)
        assert (
            notifier.send("ignored", value["case_id"], _candidate(str(index))).status == "delivered"
        )
    value["tools"].handover(value["context"], value["case_id"], "needs_human", "capped-alert")
    state = getattr(_detail(value), "notification", None)
    assert state and state.status == "suppressed" and state.reason == "repeat_limit"
    assert len(_notes(value)) == 3


def test_a_case_write_failure_rolls_back_question_and_notification_together(
    followup_env, monkeypatch
):
    value = followup_env
    before = value["cases"].load(
        value["case_id"], value["scope"], store_id=value["context"].identity.store_id
    )

    def fail_after_preparation(*args, **kwargs):
        raise RuntimeError("synthetic Case write failure")

    monkeypatch.setattr(
        value["tools"]._cases, "compare_and_set_in_transaction", fail_after_preparation
    )
    with pytest.raises(RuntimeError, match="synthetic Case write failure"):
        value["tools"].ask_owner(
            value["context"], value["case_id"], "복구 시험입니다.", "rollback-alert"
        )
    assert _notes(value) == []
    admin = value["env"]["admin"]
    assert admin.execute("SELECT count(*) n FROM agent_manager_case_notes").fetchone()["n"] == 0
    assert (
        admin.execute("SELECT count(*) n FROM notification_reminder_attempts").fetchone()["n"] == 0
    )
    assert value["cases"].load(value["case_id"], value["scope"], store_id=before.store_id) == before


def test_inapp_failure_remains_visible_without_creating_an_external_send(followup_env, monkeypatch):
    value = followup_env

    def broken_deliver(*args, **kwargs):
        def fail(*args, **kwargs):
            raise RuntimeError("synthetic in-app publication failure")

        return fail

    monkeypatch.setattr(
        "src.infrastructure.drivers.notify.build_state_notification_deliver", broken_deliver
    )
    value["tools"].ask_owner(
        value["context"], value["case_id"], "질문은 보존합니다.", "failed-alert"
    )
    detail = _detail(value)
    state = getattr(detail, "notification", None)
    assert state and state.status == "suppressed" and state.reason == "publication_failed"
    _browser_snapshot(detail, "failed")
    assert detail.case.lifecycle == CaseLifecycle.NEEDS_TAKEOVER.value
    assert _notes(value) == []
    assert value["env"]["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


@pytest.mark.security
def test_another_authorized_owner_cannot_read_the_original_recipients_alert(followup_env):
    value = followup_env
    value["tools"].ask_owner(
        value["context"], value["case_id"], "원래 점주에게만 묻습니다.", "private-alert"
    )
    other = value["env"]["other"]
    detail = PostgresManagerService(value["env"]["app"]).case_detail(
        ProductIdentity(other.tenant_id, other.actor_id, other.role), value["case_id"]
    )
    assert detail.notification is None
    assert len(_notes(value)) == 1


@pytest.mark.security
def test_revocation_prevents_reading_alert_metadata_even_with_an_old_case(followup_env):
    value = followup_env
    case = value["tools"].ask_owner(
        value["context"], value["case_id"], "권한 시험입니다.", "revoked-alert"
    )
    reader = PostgresManagerCaseNotifications(value["env"]["app"])
    assert reader.read_many(_identity(value), (case,))
    value["env"]["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (case.tenant_id, value["env"]["access"].actor_id),
    )
    assert reader.read_many(_identity(value), (case,)) == {}


def test_native_alert_metadata_uses_its_parent_receipts_natural_retention(
    followup_env, monkeypatch
):
    value = followup_env
    monkeypatch.setattr(value["tools"], "_retention_seconds", 1)
    case = value["tools"].ask_owner(
        value["context"], value["case_id"], "보존 기한 시험입니다.", "short-alert"
    )
    reader = PostgresManagerCaseNotifications(value["env"]["app"])
    assert reader.read_many(_identity(value), (case,))
    sleep(1.1)
    assert reader.read_many(_identity(value), (case,)) == {}


@pytest.mark.security
def test_database_denies_a_forged_native_recipient_and_rolls_back_prepared_effects(
    followup_env, monkeypatch
):
    value = followup_env

    def forged(cur, context, access, source, *, receipt_id):
        from src.infrastructure.drivers.notify import build_state_notification_deliver
        from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

        recipient = value["env"]["other"].actor_id
        gate = PostgresNotificationAdmission(
            value["env"]["app"],
            context=context,
            scope=value["scope"],
            policy=ReminderPolicy.from_limits(context.policy.autonomy_limits),
            connection=cur.connection,
            recipient_ref=recipient,
            native_receipt_id=receipt_id,
        )

        def emit(connection):
            return build_state_notification_deliver(
                PostgresStateRepository(value["env"]["app"], connection=connection), value["scope"]
            )(
                {"id": recipient},
                {
                    "ref": "forged-native-key",
                    "run_id": context.identity.run_id,
                    "title": "synthetic",
                    "text": "synthetic",
                },
                "app",
            )

        gate.dispatch(
            case_ref=value["case_id"],
            attempt_ref="f" * 64,
            notification_key="forged-native-key",
            channel="app",
            emit=emit,
        )

    monkeypatch.setattr(value["tools"]._notifications, "publish_in_transaction", forged)
    with pytest.raises(InsufficientPrivilege):
        value["tools"].ask_owner(
            value["context"], value["case_id"], "수신자 시험입니다.", "forged-alert"
        )
    assert _notes(value) == []
    assert (
        value["env"]["admin"]
        .execute("SELECT count(*) n FROM agent_manager_case_notes")
        .fetchone()["n"]
        == 0
    )


def test_case_question_filter_is_applied_before_the_private_list_limit(followup_env):
    value = followup_env
    case = value["tools"].ask_owner(
        value["context"], value["case_id"], "이 업무의 자료입니다.", "case-question"
    )
    [question] = value["tools"].pending_questions(
        value["env"]["access"], store_id=case.store_id, case_id=case.case_id, limit=1
    )
    assert question.case_id == case.case_id
    app = FastAPI()
    app.include_router(
        create_manager_questions_router(
            service=ManagerAgentQuestions(
                value["tools"], PostgresManagerConversationAccess(value["env"]["app"])
            ),
            identity_resolver=lambda _token: _identity(value),
        )
    )
    with TestClient(app) as client:
        response = client.get(
            "/v1/manager/questions",
            params={"store_id": case.store_id, "case_id": case.case_id},
            headers={"Authorization": "Bearer synthetic-owner"},
        )
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    assert [row["case_id"] for row in response.json()["items"]] == [case.case_id]
    assert (
        value["tools"].pending_questions(
            value["env"]["access"], store_id=case.store_id, case_id=str(uuid4()), limit=1
        )
        == ()
    )


def test_a_suppressed_native_attempt_does_not_consume_a_later_legitimate_reminder(followup_env):
    value = followup_env
    notifier = _prior_alert(value, interval=1)
    assert notifier.send("ignored", value["case_id"], _candidate("first")).status == "delivered"
    value["tools"].ask_owner(
        value["context"], value["case_id"], "질문은 그대로 둡니다.", "held-budget"
    )
    assert _detail(value).notification.status == "suppressed"
    sleep(1.05)
    assert notifier.send("ignored", value["case_id"], _candidate("second")).status == "delivered"
    assert len(_notes(value)) == 2


def test_native_publication_never_acquires_a_second_database_connection(followup_env, monkeypatch):
    value = followup_env

    def forbidden_connection():
        pytest.fail("native publication must reuse its owning transaction")

    monkeypatch.setattr(value["tools"]._notifications, "_connect", forbidden_connection)
    value["tools"].ask_owner(
        value["context"], value["case_id"], "같은 트랜잭션입니다.", "bound-alert"
    )
    assert len(_notes(value)) == 1


@pytest.mark.parametrize(
    "status,stage,receipt",
    [
        (DeliveryStatus.UNKNOWN, None, None),
        (DeliveryStatus.QUEUED, DeliveryStage.PREPARED, "synthetic-unconfirmed-outbox"),
    ],
)
def test_legacy_unconfirmed_records_cannot_be_mistaken_for_an_empty_notification_history(
    followup_env,
    status,
    stage,
    receipt,
):
    value = followup_env
    StoreLedger(PostgresTenantStore(value["env"]["app"], scope=value["scope"])).record_delivery(
        DeliveryRecord(
            StoreId(value["context"].identity.store_id),
            CaseId(value["case_id"]),
            "app",
            status,
            datetime.now(UTC),
            delivery_stage=stage,
            receipt_ref=receipt,
        )
    )
    value["tools"].ask_owner(
        value["context"], value["case_id"], "이전 결과부터 확인합니다.", "legacy-alert"
    )
    state = _detail(value).notification
    assert state and state.status == "suppressed" and state.reason == "legacy_outcome"
    assert _notes(value) == []


@pytest.mark.parametrize("topic,posted", [("task_assigned", False), ("incident_opened", True)])
def test_native_notice_reads_the_owners_matching_topic_preference(followup_env, topic, posted):
    from uuid import uuid4

    value = followup_env
    actor = value["env"]["access"]
    admin = value["env"]["admin"]
    admin.execute(
        "INSERT INTO notification_preferences(id,tenant_id,user_id,topic,channel,opted_out) "
        "VALUES (%s,%s,%s,%s,'inapp',true)",
        (str(uuid4()), actor.tenant_id, actor.actor_id, topic),
    )
    value["tools"].ask_owner(
        value["context"], value["case_id"], "확인할 자료가 필요합니다.", "preference-alert"
    )
    assert len(_notes(value)) == int(posted)
    detail = _detail(value)
    assert detail.case.lifecycle == "needs_takeover"
    assert detail.notification is not None
    if posted:
        assert detail.notification.status == "app_published"
    else:
        assert detail.notification.status == "suppressed"
        assert detail.notification.reason == "opt_out"
        assert detail.notification.retry_at is None
        assert (
            admin.execute(
                "SELECT count(*) n FROM notification_reminder_attempts WHERE disposition='admitted'"
            ).fetchone()["n"]
            == 0
        )
        _browser_snapshot(detail, "opt-out")
    assert admin.execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def test_native_preference_query_failure_uses_the_existing_fail_open_policy(
    followup_env, monkeypatch
):
    from src.infrastructure.api import notification_preferences

    value = followup_env
    touched = []

    def broken(cur, **kwargs):
        touched.append(kwargs)
        cur.execute("SELECT * FROM synthetic_missing_preference_relation")

    monkeypatch.setattr(notification_preferences, "opted_out_user_ids", broken)
    value["tools"].ask_owner(
        value["context"], value["case_id"], "계속 확인할 수 있습니다.", "preference-query-failed"
    )
    assert len(touched) == 1
    assert len(_notes(value)) == 1


def test_native_schema_marker_is_required_before_claiming_publication(pg_admin):
    from psycopg import Rollback
    from psycopg.rows import dict_row

    with pg_admin.cursor(row_factory=dict_row) as cur:
        assert PostgresManagerCaseNotifications._available(cur)
        with pg_admin.transaction():
            cur.execute(
                "ALTER TABLE notification_reminder_attempts RENAME CONSTRAINT "
                "notification_reminder_opt_out_outcome TO synthetic_previous_schema_marker"
            )
            assert not PostgresManagerCaseNotifications._available(cur)
            raise Rollback()
        assert PostgresManagerCaseNotifications._available(cur)
