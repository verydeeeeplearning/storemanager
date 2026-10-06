"""Owning PG tests for current-source validation in a caller-owned transaction.

The selected F03 head comes from the real intake/tick/confirm owners. Only the
model is controlled; no decision/head or lifecycle is inserted by this fixture.
This proves source locks for a later contact owner, not delivery or parent stop.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_next_action import NextActionSubjectKind
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.errors import PermissionDenied
from src.domain.services.korea_time import KST
from src.infrastructure.composition.parts import (
    build_manager_decision_repository,
    build_runtime_tool_registry,
)
from src.infrastructure.persistence.manager_event_repository import PostgresManagerEventRepository
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_events_pg import event
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import (
    FixedModelGateway,
    _artifacts,
)
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import accepted_case

pytestmark = [pytest.mark.integration, pytest.mark.security]


class StaffingGateway(FixedModelGateway):
    def __init__(self, *, business_date: str):
        super().__init__()
        self._business_date = business_date

    def complete(self, request, policy, budget):
        result = super().complete(request, policy, budget)
        if result.tool_calls[0].name == "ManagerInterpretationOutput":
            task = result.tool_calls[0].arguments["items"][0]
            task.update(
                workload="staffing",
                work_summary="직원 응답을 확인하고 근무 문의안을 준비합니다.",
                business_date=self._business_date,
            )
        return result


@pytest.fixture
def contact_source(env, start_worker, monkeypatch, request):
    tenant = env["access"].tenant_id
    env["admin"].execute(
        "UPDATE tenant_policies SET allowed_tools=%s WHERE tenant_id=%s",
        (Jsonb(getattr(request, "param", ["manager_schedule_context"])), tenant),
    )
    # Match the controlled interpretation to the vacancy fixture before the
    # actual intake/tick/confirm owners publish their immutable evidence.
    params = getattr(getattr(request.node, "callspec", None), "params", {}).get("inquiry", {})
    hour = params.get("shift_hour", 8) if isinstance(params, dict) else 8
    day = (
        (datetime.now(UTC) + timedelta(days=2))
        .replace(hour=hour, minute=0, second=0, microsecond=0)
        .astimezone(KST)
        .date()
    )
    runner, gateway = start_worker(StaffingGateway(business_date=day.isoformat()))
    client, case_id = accepted_case(env, runner, monkeypatch)
    assert gateway.stages == ["interpret", "plan"]
    row = (
        env["admin"]
        .execute(
            "SELECT store_id,feature_id,primary_capability_id FROM manager_cases "
            "WHERE tenant_id=%s AND case_id=%s",
            (tenant, case_id),
        )
        .fetchone()
    )
    assert (row["feature_id"], row["primary_capability_id"]) == ("F03", "peo01")
    scope = ManagerWorkScope(tenant, str(row["store_id"]))
    access = PostgresManagerRepositoryAccess(env["app"])
    identity = ProductIdentity(tenant, env["access"].actor_id, "owner", scope.store_id)
    actor = access.resolve_human(identity, scope=scope)
    repo = build_manager_decision_repository(
        runtime_artifacts=_artifacts(),
        registry=build_runtime_tool_registry(),
    )
    assert repo is not None
    existing = repo.selected(
        scope=scope,
        actor=actor,
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=case_id,
    )
    assert existing is not None and existing[1].capability_ref == "mgr01"
    return SimpleNamespace(
        env=env,
        client=client,
        scope=scope,
        actor=actor,
        repo=repo,
        access=access,
        case_id=case_id,
        existing=existing,
    )


def _selected(source, cur):
    return source.repo.selected_in_transaction(
        cur,
        scope=source.scope,
        actor=source.actor,
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=source.case_id,
    )


def test_real_mgr01_head_is_checked_in_the_callers_existing_transaction(contact_source):
    source = contact_source
    with source.env["app"]() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(source.scope.tenant_id).apply(conn)
        cur.execute("SELECT txid_current() AS id,pg_backend_pid() AS pid")
        before = cur.fetchone()
        assert _selected(source, cur) == source.existing
        cur.execute("SELECT txid_current() AS id,pg_backend_pid() AS pid")
        assert cur.fetchone() == before
        cur.execute("SELECT count(*) AS n FROM approval_requests")
        assert cur.fetchone()["n"] == 0


def test_previously_resolved_owner_cannot_read_after_membership_is_revoked(contact_source):
    source = contact_source
    source.env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (source.scope.tenant_id, source.actor.principal_id),
    )
    with source.env["app"]() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(source.scope.tenant_id).apply(conn)
        with pytest.raises(PermissionDenied):
            _selected(source, cur)


def _publish(source):
    repo = PostgresManagerEventRepository(
        source.access,
        retention_policy_ref="retention:synthetic-contact-source",
        retention_seconds=3600,
    )
    fact = event(
        {"scope": source.scope},
        source_event_id=f"contact-source:{uuid4()}",
        correlation_ref=f"case:{source.case_id}",
    )
    return repo.append(fact, actor=source.actor)


def test_new_correlated_fact_invalidates_the_old_head_for_contact_read(contact_source):
    source = contact_source
    _publish(source)
    with source.env["app"]() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(source.scope.tenant_id).apply(conn)
        with pytest.raises(ManagerContractConflict):
            _selected(source, cur)


def _stop(source):
    version = source.client.get(
        f"/v1/manager/cases/{source.case_id}", headers={"Authorization": "Bearer owner"}
    ).json()["case"]["version"]
    return source.client.post(
        f"/v1/manager/cases/{source.case_id}/stop",
        headers={"Authorization": "Bearer owner"},
        json={
            "expected_case_version": version,
            "idempotency_key": "contact-source:stop",
            "actor_intent": "이번 직원 문의를 중지합니다.",
            "client_observed_at": datetime.now(UTC).isoformat(),
        },
    )


def test_actual_case_stop_first_blocks_old_selected_source(contact_source):
    source = contact_source
    stopped = _stop(source)
    assert stopped.status_code == 200, stopped.text
    with source.env["app"]() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(source.scope.tenant_id).apply(conn)
        with pytest.raises(ManagerContractConflict):
            _selected(source, cur)


@pytest.mark.parametrize("operation", ["stop", "source_fact"])
def test_source_guard_first_holds_case_and_correlation_until_caller_commit(
    contact_source, operation
):
    source = contact_source
    validated, release = Event(), Event()
    seen = {}

    def hold():
        with (
            source.env["app"]() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            GucTenantScope(source.scope.tenant_id).apply(conn)
            assert _selected(source, cur) == source.existing
            cur.execute("SELECT pg_backend_pid() AS pid")
            seen["reader_pid"] = cur.fetchone()["pid"]
            validated.set()
            assert release.wait(10)
        return "committed"

    with ThreadPoolExecutor(max_workers=2) as pool:
        reader = pool.submit(hold)
        assert validated.wait(10)
        writer = pool.submit(_stop if operation == "stop" else _publish, source)
        try:
            deadline = monotonic() + 5
            blocked = False
            while monotonic() < deadline:
                row = (
                    source.env["admin"]
                    .execute(
                        "SELECT EXISTS(SELECT 1 FROM pg_stat_activity "
                        "WHERE %s=ANY(pg_blocking_pids(pid))) AS blocked",
                        (seen["reader_pid"],),
                    )
                    .fetchone()
                )
                if row["blocked"]:
                    blocked = True
                    break
                sleep(0.02)
            assert blocked and not writer.done()
        finally:
            release.set()
        assert reader.result(timeout=10) == "committed"
        outcome = writer.result(timeout=10)
        if operation == "stop":
            assert outcome.status_code == 200, outcome.text
    with source.env["app"]() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(source.scope.tenant_id).apply(conn)
        with pytest.raises(ManagerContractConflict):
            _selected(source, cur)


def test_human_acceptance_is_internal_evidence_not_provider_delivery(contact_source):
    source = contact_source
    detail = source.client.get(
        f"/v1/manager/cases/{source.case_id}", headers={"Authorization": "Bearer owner"}
    )
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["execution_status"] == "not_executed"
    assert body["execution_receipts"] == []
    assert "stop" in body["case"]["available_actions"]
    assert any(item["ref"].startswith("intent-command:") for item in body["evidence"])
