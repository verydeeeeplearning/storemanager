from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from psycopg.types.json import Jsonb
from src.application.automations.create_automation_run import (
    AutomationEventWorker,
    AutomationTriggerEvent,
    PlatformServicePrincipal,
    create_automation_run,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import BudgetExhausted, InvalidValue, PermissionDenied
from src.infrastructure.api.automation import PostgresAutomationService
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.automation_worker import (
    PostgresPlatformServicePrincipalResolver,
)
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

pytestmark = pytest.mark.integration

_OWNER = "automation-owner"
_PRINCIPAL = "99999999-9999-9999-9999-999999999999"
_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)


def _bundle() -> dict[str, str]:
    return {
        "graph_version": "graph-v1",
        "executable_digest": "sha256:" + ("1" * 64),
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }


@pytest.fixture
def automation_runtime(seed_tenants, pg_admin, app_conn_factory):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (gen_random_uuid(),%s,%s,%s,'owner','active')",
        (tenant_id, _OWNER, store_id),
    )
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant_id, '["deepseek-chat"]', '["draft_grant_match"]'),
    )
    pg_admin.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (gen_random_uuid(),%s,'mon03','known-v1',"
        "'known_good',100,%s,'deepseek-chat')",
        (tenant_id, Jsonb(_bundle())),
    )
    service = PostgresAutomationService(app_conn_factory)
    automation = service.create(
        ProductIdentity(tenant_id, _OWNER, "owner", store_id),
        capability="mon03",
        trigger_kind="event",
        cron_expr=None,
        event_name="grant.deadline_near",
        max_action_risk_tier="R3",
        store_id=store_id,
    )
    factory = PostgresAgentRunFactory(
        app_conn_factory,
        policy_provider=PostgresPolicyProvider(app_conn_factory, registry=StaticToolRegistry()),
    )
    principal = PlatformServicePrincipal(
        tenant_id=tenant_id,
        principal_id=_PRINCIPAL,
        credential_version="scheduler-2026-07",
        revocation_epoch=3,
        active=True,
    )
    pg_admin.execute(
        "INSERT INTO proactive_service_principals("
        "tenant_id,principal_id,credential_version,revocation_epoch,active,change_reason_ref) "
        "VALUES (%s,%s,%s,%s,true,'audit://bootstrap/plan40-wp2')",
        (
            tenant_id,
            principal.principal_id,
            principal.credential_version,
            principal.revocation_epoch,
        ),
    )
    return tenant_id, store_id, automation["id"], service, factory, principal


def _event(
    tenant_id: str, automation_id: str, *, event_id: str = "grant:deadline:42"
) -> AutomationTriggerEvent:
    return AutomationTriggerEvent(
        tenant_id=tenant_id,
        automation_id=automation_id,
        trigger_kind="event",
        event_id=event_id,
        event_name="grant.deadline_near",
        occurred_at=_NOW - timedelta(minutes=1),
        observed_at=_NOW,
        payload_ref=f"normalized:grant:{event_id}",
        payload_hash="sha256:" + ("a" * 64),
    )


def _create(event, factory, principal):
    return create_automation_run(
        event,
        resolve_principal=lambda _tenant_id: principal,
        gateway=factory,
        salt_version="routing-v1",
        max_event_age=timedelta(minutes=5),
    )


def test_automation_event_creates_one_frozen_platform_run_and_technical_audit(
    automation_runtime, pg_admin
):
    tenant_id, store_id, automation_id, _service, factory, principal = automation_runtime
    event = _event(tenant_id, automation_id)

    first = _create(event, factory, principal)
    replay = _create(event, factory, principal)

    assert first.created is True and replay.created is False
    assert first.run_id == replay.run_id
    row = pg_admin.execute(
        "SELECT capability,status,runtime_identity,policy_snapshot FROM graph_runs "
        "WHERE tenant_id=%s AND run_id=%s",
        (tenant_id, first.run_id),
    ).fetchone()
    assert row["capability"] == "mon03" and row["status"] == "created"
    identity = row["runtime_identity"]
    assert identity["tenant_id"] == tenant_id
    assert identity["store_id"] == store_id
    assert identity["actor_id"] == _PRINCIPAL
    assert identity["actor_role"] == identity["auth_type"] == "platform_service_account"
    assert identity["caller_actor_id"] is None
    assert identity["authority_context"] == {
        "authority_kind": "automation",
        "automation_id": automation_id,
        "source_event_id": event.event_id,
        "source_payload_ref": event.payload_ref,
        "source_payload_hash": event.payload_hash,
        "service_credential_version": "scheduler-2026-07",
        "service_revocation_epoch": 3,
    }
    assert row["policy_snapshot"]["approval_thresholds"]["R3"] == "store_mgr"
    assert row["policy_snapshot"]["approval_thresholds"]["R4"] == "tenant"
    for table in (
        "runtime_canary_assignments",
        "tenant_run_quota_charges",
    ):
        assert (
            pg_admin.execute(
                f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s AND run_id=%s",
                (tenant_id, first.run_id),
            ).fetchone()["n"]
            == 1
        )
    audit = pg_admin.execute(
        "SELECT actor_id::text,action,diff_ref::jsonb AS details FROM audit_log "
        "WHERE tenant_id=%s AND target=%s",
        (tenant_id, first.run_id),
    ).fetchone()
    assert audit["actor_id"] == _PRINCIPAL
    assert audit["action"] == "automation_run_created"
    assert audit["details"]["policy_snapshot_hash"] == row["policy_snapshot"]["snapshot_hash"]
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM automation_inbox WHERE tenant_id=%s",
            (tenant_id,),
        ).fetchone()["n"]
        == 0
    )

    changed_payload = AutomationTriggerEvent(
        **{**event.__dict__, "payload_hash": "sha256:" + ("b" * 64)}
    )
    with pytest.raises(InvalidValue, match="different authority"):
        _create(changed_payload, factory, principal)


def test_trusted_event_worker_resolves_durable_principal_and_creates_frozen_run(
    automation_runtime, app_conn_factory, pg_admin
):
    tenant_id, _store_id, automation_id, _service, factory, principal = automation_runtime
    worker = AutomationEventWorker(
        resolve_principal=PostgresPlatformServicePrincipalResolver(app_conn_factory),
        gateway=factory,
        salt_version="routing-v1",
        max_event_age=timedelta(minutes=5),
    )

    created = worker.handle(_event(tenant_id, automation_id, event_id="grant:deadline:worker:42"))

    identity = pg_admin.execute(
        "SELECT runtime_identity FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
        (tenant_id, created.run_id),
    ).fetchone()["runtime_identity"]
    assert created.created is True
    assert identity["actor_id"] == principal.principal_id
    assert identity["caller_actor_id"] is None
    assert identity["authority_context"]["service_credential_version"] == (
        principal.credential_version
    )
    assert identity["authority_context"]["service_revocation_epoch"] == (principal.revocation_epoch)


def test_event_retry_after_credential_rotation_returns_original_frozen_run(
    automation_runtime, app_conn_factory, pg_admin
):
    tenant_id, _store_id, automation_id, _service, factory, principal = automation_runtime
    event = _event(tenant_id, automation_id, event_id="grant:deadline:rotation:42")
    first = _create(event, factory, principal)
    pg_admin.execute(
        "UPDATE proactive_service_principals SET credential_version='scheduler-2026-08',"
        "revocation_epoch=4,active=true,change_reason_ref='audit://rotation/4' "
        "WHERE tenant_id=%s",
        (tenant_id,),
    )
    worker = AutomationEventWorker(
        resolve_principal=PostgresPlatformServicePrincipalResolver(app_conn_factory),
        gateway=factory,
        salt_version="routing-v1",
        max_event_age=timedelta(minutes=5),
    )

    replay = worker.handle(event)

    assert replay.run_id == first.run_id
    assert replay.created is False
    frozen = pg_admin.execute(
        "SELECT runtime_identity FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
        (tenant_id, first.run_id),
    ).fetchone()["runtime_identity"]
    assert frozen["authority_context"]["service_credential_version"] == (
        principal.credential_version
    )
    assert frozen["authority_context"]["service_revocation_epoch"] == (principal.revocation_epoch)


def test_automation_event_retry_is_serialized_to_one_run(automation_runtime, pg_admin):
    tenant_id, _store_id, automation_id, _service, factory, principal = automation_runtime
    event = _event(tenant_id, automation_id)
    workers = 6
    barrier = Barrier(workers)

    def invoke(_index: int):
        barrier.wait(timeout=10)
        return _create(event, factory, principal)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(invoke, range(workers)))

    assert len({item.run_id for item in results}) == 1
    assert sum(item.created for item in results) == 1
    run_id = results[0].run_id
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, run_id),
        ).fetchone()["n"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM audit_log WHERE tenant_id=%s AND target=%s",
            (tenant_id, run_id),
        ).fetchone()["n"]
        == 1
    )


@pytest.mark.security
@pytest.mark.readiness
def test_disabled_unknown_and_quota_exhausted_automations_create_no_run(
    automation_runtime, pg_admin
):
    """무인 실행의 끄기(kill switch)와 하루 실행 한도(rate limit)를 실제 경로에서 잰다.

    출시 게이트 `automation_unattended_guardrails` 의 증거다(PLAN_70 Phase 3 D-09). 예전에는
    호출자가 스스로 선언한 참·거짓 표를 검사하는 함수가 이 게이트였고, 그 표는 실행 경로에
    닿지 않았다. 금액 상한과 야간 발송 금지는 대상 행동이 아직 없어 이 게이트에 없다.
    """
    tenant_id, store_id, automation_id, service, factory, principal = automation_runtime
    owner = ProductIdentity(tenant_id, _OWNER, "owner", store_id)
    service.set_enabled(owner, automation_id=automation_id, enabled=False)
    with pytest.raises(PermissionDenied, match="disabled"):
        _create(_event(tenant_id, automation_id), factory, principal)
    assert pg_admin.execute("SELECT count(*) AS n FROM graph_runs").fetchone()["n"] == 0

    service.set_enabled(owner, automation_id=automation_id, enabled=True)
    pg_admin.execute(
        "UPDATE tenant_policies SET max_runs_per_day=1 WHERE tenant_id=%s",
        (tenant_id,),
    )
    _create(_event(tenant_id, automation_id), factory, principal)
    with pytest.raises(BudgetExhausted, match="quota"):
        _create(
            _event(tenant_id, automation_id, event_id="grant:deadline:43"),
            factory,
            principal,
        )
    assert pg_admin.execute("SELECT count(*) AS n FROM graph_runs").fetchone()["n"] == 1

    with pytest.raises(InvalidValue, match="unknown capability"):
        service.create(
            owner,
            capability="future01",
            trigger_kind="event",
            cron_expr=None,
            event_name="grant.deadline_near",
            max_action_risk_tier="R1",
            store_id=store_id,
        )
    assert pg_admin.execute("SELECT count(*) AS n FROM graph_runs").fetchone()["n"] == 1


def test_tenant_wide_schedule_requires_explicit_worker_policy(automation_runtime, pg_admin):
    tenant_id, _store_id, _automation_id, service, factory, principal = automation_runtime
    hq_id = "automation-hq"
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (gen_random_uuid(),%s,%s,NULL,'hq_admin','active')",
        (tenant_id, hq_id),
    )
    schedule = service.create(
        ProductIdentity(tenant_id, hq_id, "hq_admin"),
        capability="mon03",
        trigger_kind="schedule",
        cron_expr="0 9 * * *",
        event_name=None,
        max_action_risk_tier="R3",
        store_id=None,
    )
    event = AutomationTriggerEvent(
        tenant_id=tenant_id,
        automation_id=schedule["id"],
        trigger_kind="schedule",
        event_id="schedule:2026-07-14T09:00:00+09:00",
        event_name=None,
        occurred_at=_NOW,
        observed_at=_NOW,
        payload_ref="normalized:schedule:daily-grant-scan",
        payload_hash="sha256:" + ("c" * 64),
    )

    with pytest.raises(PermissionDenied, match="tenant-wide"):
        _create(event, factory, principal)
    created = create_automation_run(
        event,
        resolve_principal=lambda _tenant_id: principal,
        gateway=factory,
        salt_version="routing-v1",
        max_event_age=timedelta(minutes=5),
        allow_tenant_wide=True,
    )

    assert created.created is True
    assert (
        pg_admin.execute(
            "SELECT store_id FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, created.run_id),
        ).fetchone()["store_id"]
        is None
    )
