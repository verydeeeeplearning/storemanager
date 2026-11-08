"""실제 알림 저장·영수증·원장의 전달 단계 일치를 확인합니다."""

import json

import pytest
from src.application.agents.use_cases.emit_signal import EmitSignalUseCase
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.value_objects.delivery_stage import DeliveryStage
from src.infrastructure.agents.external.clock import SystemClock
from src.infrastructure.agents.persistence.ledger_repo import StoreLedger
from src.infrastructure.agents.store_seam import PostgresTenantStore
from src.infrastructure.composition import build_agent_notifier

from test.integration.test_agent_notify_wiring_pg import _candidate, _rows, _seeded_ctx

pytestmark = pytest.mark.integration


def emitter(ctx, scope, app_conn_factory, *, channel):
    notifier = build_agent_notifier(
        ctx=ctx, scope=scope, app_factory=app_conn_factory, channel=channel
    )
    store = PostgresTenantStore(app_conn_factory, scope=scope)
    return EmitSignalUseCase(notifier=notifier, ledger=StoreLedger(store), clock=SystemClock())


def delivery_records(app_conn_factory, scope):
    rows = _rows(
        app_conn_factory,
        scope,
        "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace[1]='ledger'",
        (scope.tenant_id,),
    )
    return [json.loads(row["value"]["content"]) for row in rows]


def test_real_app_publication_and_replay_are_not_reported_as_recipient_reach(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    emit = emitter(ctx, scope_a, app_conn_factory, channel="app")
    first = emit.execute(StoreId(ctx.identity.store_id), CaseId("publication-proof"), _candidate())
    replay = emit.execute(StoreId(ctx.identity.store_id), CaseId("publication-proof"), _candidate())
    assert first.status.value == replay.status.value == "app_published"
    assert first.delivery_stage is replay.delivery_stage is DeliveryStage.APP_PUBLISHED
    rows = _rows(
        app_conn_factory,
        scope_a,
        "SELECT id,published_at,reached_at,read_at FROM notification_deliveries WHERE tenant_id=%s",
        (scope_a.tenant_id,),
    )
    assert len(rows) == 1
    assert first.receipt_ref == replay.receipt_ref == str(rows[0]["id"])
    assert rows[0]["published_at"] is not None
    assert rows[0]["reached_at"] is rows[0]["read_at"] is None
    records = delivery_records(app_conn_factory, scope_a)
    assert len(records) == 2
    assert all(
        r["delivery_stage"] == "app_published"
        and r["status"] == "app_published"
        and r["receipt_ref"] == first.receipt_ref
        for r in records
    )


def test_real_external_outbox_is_preparation_and_its_replay_has_no_fabricated_outcome(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    emit = emitter(ctx, scope_a, app_conn_factory, channel="kakao")
    first = emit.execute(StoreId(ctx.identity.store_id), CaseId("queue-proof"), _candidate())
    replay = emit.execute(StoreId(ctx.identity.store_id), CaseId("queue-proof"), _candidate())
    assert first.status.value == "queued" and first.delivery_stage is DeliveryStage.PREPARED
    assert replay.status.value == "queued" and replay.delivery_stage is DeliveryStage.PREPARED
    rows = _rows(
        app_conn_factory,
        scope_a,
        "SELECT id,status FROM outbox WHERE tenant_id=%s AND run_id=%s",
        (scope_a.tenant_id, ctx.identity.run_id),
    )
    assert len(rows) == 1 and rows[0]["status"] == "pending"
    assert first.receipt_ref == str(rows[0]["id"])
    records = delivery_records(app_conn_factory, scope_a)
    assert {r["status"] for r in records} == {"queued"}
    assert {r["delivery_stage"] for r in records} == {"prepared"}
