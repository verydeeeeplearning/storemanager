"""Canonical native effects and promises must agree with the owner Case GET."""

from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.domain.services.manager_next_check_display import NextCheckConsumerState
from src.infrastructure.api.manager import PostgresManagerService, create_manager_router
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now

from test.integration.test_manager_inventory_pending_retarget_pg import assigned_late
from test.integration.test_manager_inventory_reallocation_pg import (
    ACTION,
    followups_for,
    operational,
)
from test.integration.test_manager_inventory_reallocation_pg import env as env
from test.integration.test_manager_inventory_reallocation_pg import parent as parent
from test.integration.test_manager_inventory_reallocation_pg import pending as pending
from test.integration.test_manager_inventory_reallocation_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def prepare(item, *, effect=True):
    first, child, target = assigned_late(item)
    from dataclasses import replace
    from decimal import Decimal

    from src.domain.entities.manager_inventory import InventoryReallocationRequest

    item.request = replace(item.request, demand_id=first)
    context = operational(item, allowed=(ACTION,))
    case_id = context.identity.authority_context["manager_case_id"]
    followups = followups_for(item)
    if effect:
        moved = item.service.reallocate(
            context, InventoryReallocationRequest(child, target, Decimal(5)), "visible-move"
        )
        assert moved["outcome"] == "reallocated"
    followups.record_result(
        context, case_id, "합성 수요와 현재 기록을 확인했습니다.", "visible-result"
    )
    return context, case_id, followups


def client_for(item, *, now, consumer):
    access = item.env["access"]
    owner = ProductIdentity(access.tenant_id, access.actor_id, access.role, item.store)
    service = PostgresManagerService(
        item.env["app"], now=lambda: now, next_check_consumer=lambda: consumer
    )
    app = FastAPI()
    app.include_router(create_manager_router(identity_resolver=lambda _: owner, service=service))
    return TestClient(app), service, owner


@pytest.mark.parametrize("consumer", list(NextCheckConsumerState))
@pytest.mark.parametrize("overdue", [False, True])
def test_owner_get_uses_the_actual_native_followup_purpose(pending, consumer, overdue):
    item = pending
    context, case_id, followups = prepare(item)
    with item.env["admin"].cursor() as cursor:
        now = db_now(cursor)
    promise = followups.schedule_check(
        context, case_id, now + timedelta(minutes=10), "visible-check"
    )
    now = promise.due_at + timedelta(seconds=1) if overdue else now
    client, _, _ = client_for(item, now=now, consumer=consumer)
    response = client.get(
        "/v1/manager/cases/" + case_id, headers={"Authorization": "Bearer synthetic-owner"}
    )
    assert response.status_code == 200
    value = response.json()
    assert value["next_check_state"] == ("overdue" if overdue else "scheduled")
    assert value["next_check_commitment_id"] == promise.commitment_id
    assert (
        datetime.fromisoformat(value["execution_next_check_at"].replace("Z", "+00:00"))
        == promise.due_at
    )
    expected = (
        ("overdue" if overdue else "scheduled")
        if consumer is NextCheckConsumerState.HEALTHY
        else consumer.value
    )
    assert value["next_check_display"] == expected


def test_owner_get_and_case_list_use_canonical_internal_effects(pending):
    item = pending
    _, case_id, _ = prepare(item)
    with item.env["admin"].cursor() as cursor:
        now = db_now(cursor)
    client, service, owner = client_for(item, now=now, consumer=NextCheckConsumerState.HEALTHY)
    response = client.get(
        "/v1/manager/cases/" + case_id, headers={"Authorization": "Bearer synthetic-owner"}
    )
    assert response.status_code == 200
    value = response.json()
    assert value["execution_status"] == "internal_applied"
    assert value["case"]["execution_status"] == "internal_applied"
    assert value["completion_status"] == "not_satisfied"
    assert value["execution_receipts"] == [], "an internal ledger write is not a provider receipt"
    listed = service.list_cases(
        owner, store_id=item.store, feature_id="F07", lifecycle=None, limit=100
    )
    assert (
        next(row for row in listed.items if row.case_id == case_id).execution_status.value
        == "internal_applied"
    )


def test_a_result_note_without_a_bound_internal_effect_is_not_execution(pending):
    item = pending
    _, case_id, _ = prepare(item, effect=False)
    with item.env["admin"].cursor() as cursor:
        now = db_now(cursor)
    client, _, _ = client_for(item, now=now, consumer=NextCheckConsumerState.HEALTHY)
    response = client.get(
        "/v1/manager/cases/" + case_id, headers={"Authorization": "Bearer synthetic-owner"}
    )
    assert response.status_code == 200
    assert response.json()["execution_status"] == "not_executed"
    assert (
        item.env["admin"]
        .execute(
            "SELECT count(*) n FROM inventory_pending_reallocations "
            "WHERE created_by_run_id IS NOT NULL"
        )
        .fetchone()["n"]
        == 0
    )


def test_conflicting_native_and_legacy_promises_are_not_presented_as_one_reservation(pending):
    item = pending
    context, case_id, followups = prepare(item)
    with item.env["admin"].cursor() as cursor:
        now = db_now(cursor)
    native = followups.schedule_check(
        context, case_id, now + timedelta(minutes=10), "native-reservation"
    )
    client, service, owner = client_for(item, now=now, consumer=NextCheckConsumerState.HEALTHY)
    _, case = service._load_case(owner, case_id)
    with item.env["app"]() as connection, connection.transaction():
        GucTenantScope(owner.tenant_id, owner.actor_id, owner.role).apply(connection)
        with connection.cursor(row_factory=dict_row) as cursor:
            legacy = service._wakeups.schedule_case_monitoring_in_transaction(
                cursor,
                case,
                source_ref="synthetic:legacy-reservation",
                created_by=owner.actor_id,
                now=now,
            )
    assert native.commitment_id != legacy.commitment_id
    response = client.get(
        "/v1/manager/cases/" + case_id, headers={"Authorization": "Bearer synthetic-owner"}
    )
    assert response.status_code == 200
    assert response.json()["next_check_state"] == "mismatch"
    assert response.json()["next_check_display"] == "mismatch"
    assert response.json()["next_check_commitment_id"] is None


def test_internal_effect_reader_does_not_turn_a_changed_head_into_not_executed(pending):
    item = pending
    context, case_id, followups = prepare(item)
    with item.env["admin"].cursor() as cursor:
        now = db_now(cursor)
    _, service, owner = client_for(item, now=now, consumer=NextCheckConsumerState.HEALTHY)
    _, before = service._load_case(owner, case_id)
    followups.schedule_check(context, case_id, now + timedelta(minutes=10), "advance-head")
    with pytest.raises(ManagerContractConflict, match="Case changed"):
        service._internal_effects.read_many(owner, (before,))


def test_internal_effect_reader_rechecks_current_membership(pending):
    item = pending
    _, case_id, _ = prepare(item)
    with item.env["admin"].cursor() as cursor:
        now = db_now(cursor)
    _, service, owner = client_for(item, now=now, consumer=NextCheckConsumerState.HEALTHY)
    _, case = service._load_case(owner, case_id)
    item.env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (owner.tenant_id, owner.actor_id),
    )
    with pytest.raises(PermissionDenied):
        service._internal_effects.read_many(owner, (case,))


def test_actual_native_question_is_waiting_for_facts_in_detail_and_list(pending):
    item = pending
    context, case_id, followups = prepare(item)
    followups.ask_owner(
        context, case_id, "합성 평가: 최근 실사 수량은 몇 kg입니까?", "visible-question"
    )
    with item.env["admin"].cursor() as cursor:
        now = db_now(cursor)
    client, service, owner = client_for(item, now=now, consumer=NextCheckConsumerState.HEALTHY)
    response = client.get(
        "/v1/manager/cases/" + case_id, headers={"Authorization": "Bearer synthetic-owner"}
    )
    assert response.status_code == 200
    detail = response.json()
    assert detail["execution_status"] == detail["case"]["execution_status"] == "waiting_for_facts"
    assert detail["retry_state"] == "NONE"
    assert detail["waiting_for"]["kind"] == "PROVIDE_FACTS"
    assert detail["completion_status"] == "not_satisfied"
    listed = service.list_cases(
        owner, store_id=item.store, feature_id="F07", lifecycle=None, limit=100
    )
    assert next(row for row in listed.items if row.case_id == case_id).execution_status.value == (
        "waiting_for_facts"
    )
