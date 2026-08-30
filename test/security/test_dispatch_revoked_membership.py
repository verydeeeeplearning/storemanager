from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from psycopg.types.json import Jsonb
from src.domain.entities.core import Actor
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.infrastructure.kernel.approval_reader import (
    PostgresApprovalProcessor,
    PostgresApprovalStager,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateSagaToolRegistry,
    AggregateSagaToolSpec,
    AggregateSagaWorker,
    PostgresAggregateDispatchAuthorizer,
)
from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_identity, make_policy

pytestmark = [pytest.mark.security, pytest.mark.integration]

_TOOL = "reviewed_notify"
_SCHEMA = "sha256:reviewed-notify-v1"
_PURPOSE = "staff_notification"
_CHANNEL = "internal_reviewed"


def _authorized_saga(pg_admin, app_conn_factory, seed_tenants):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    run_id = str(uuid4())
    requester_id = str(uuid4())
    approver_id = str(uuid4())
    deadline = datetime.now(UTC) + timedelta(hours=1)
    identity = make_identity(
        tenant_id=tenant_id,
        store_id=store_id,
        run_id=run_id,
        actor_id=requester_id,
        actor_role="store_manager",
        auth_type="on_behalf_of",
        caller_actor_id=requester_id,
        authority_context={},
    )
    policy = make_policy(
        tenant_id=tenant_id,
        allowed_tools={_TOOL: "R3"},
        revocation_epoch=0,
    )
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,"
        "max_runs_per_day,allowed_models,allowed_tools,effect_kill_switch) "
        "VALUES (%s,10000,100,%s,%s,false)",
        (tenant_id, Jsonb(["claude"]), Jsonb([_TOOL])),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'store_manager','active'),"
        "(%s,%s,%s,NULL,'owner','active')",
        (uuid4(), tenant_id, requester_id, store_id, uuid4(), tenant_id, approver_id),
    )
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status,capability,"
        "snapshot_schema_version,runtime_identity,policy_snapshot) "
        "VALUES (%s,%s,%s,0,'waiting_approval','mon03',%s,%s,%s)",
        # 🔒 활성 스냅샷 버전을 **상수에서** 읽는다 — 리터럴로 박으면 버전이
        #    올라갈 때 이 테스트만 조용히 legacy 행을 만든다.
        (
            run_id,
            tenant_id,
            store_id,
            ACTIVE_SNAPSHOT_SCHEMA_VERSION,
            Jsonb(asdict(identity)),
            Jsonb(asdict(policy)),
        ),
    )
    consent_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO consent_records(id,tenant_id,subject_id,purpose,channel,status,version) "
        "VALUES (%s,%s,'subject:one',%s,%s,'granted','v1')",
        (consent_id, tenant_id, _PURPOSE, _CHANNEL),
    )
    approval_id = PostgresApprovalStager(app_conn_factory)(
        run_id,
        scope,
        {
            "tool_name": "aggregate_saga",
            "category": "commit",
            "tier": "R3",
            "preview_ref": f"preview:{run_id}",
            "requester_actor_id": requester_id,
            "auth_type": "on_behalf_of",
            "caller_actor_id": requester_id,
            "store_id": store_id,
            "required_approval_role": "store_mgr",
            "tool_call_id": str(uuid5(NAMESPACE_URL, f"aggregate-security:{run_id}")),
            "execute_before": deadline,
            "aggregate_steps": [
                {
                    "step_kind": "notify",
                    "tool_name": _TOOL,
                    "tool_schema_hash": _SCHEMA,
                    "risk_tier": "R3",
                    "target_ref": "subject:one",
                    "payload_ref": f"payload:{run_id}",
                    "idempotency_key": f"aggregate-security:{run_id}",
                }
            ],
        },
    )
    PostgresApprovalProcessor(app_conn_factory).approve(
        approval_id,
        scope,
        approver=Actor(id=approver_id, role="tenant", tenant_id=tenant_id),
    )
    PostgresRunStateStore(app_conn_factory).consume_resume_nonce(
        run_id,
        approval_id,
        f"{run_id}:resume",
        scope,
    )
    pg_admin.execute(
        "UPDATE graph_runs SET status='completed',run_version=run_version+1 "
        "WHERE run_id=%s AND status='resuming'",
        (run_id,),
    )
    return {
        "tenant_id": tenant_id,
        "scope": scope,
        "approval_id": approval_id,
        "requester_id": requester_id,
        "approver_id": approver_id,
        "consent_id": consent_id,
    }


def _dispatch(app_conn_factory, setup, effects: list[str], *, with_handler: bool = True):
    specs = ()
    if with_handler:
        specs = (
            AggregateSagaToolSpec(
                _TOOL,
                _SCHEMA,
                "R3",
                lambda _claim, _scope: effects.append("effect") or "receipt:reviewed",
                consent_purpose=_PURPOSE,
                consent_channel=_CHANNEL,
            ),
        )
    worker = AggregateSagaWorker(
        PostgresAggregateSagaService(app_conn_factory),
        AggregateSagaToolRegistry(specs),
        PostgresAggregateDispatchAuthorizer(app_conn_factory),
    )
    return worker.dispatch(setup["scope"], worker_id="security-aggregate-worker")


def test_exact_frozen_and_current_authority_dispatches_registered_fake_handler(
    pg_admin, app_conn_factory, seed_tenants
):
    setup = _authorized_saga(pg_admin, app_conn_factory, seed_tenants)
    effects: list[str] = []

    assert _dispatch(app_conn_factory, setup, effects) == 1
    assert effects == ["effect"]
    row = pg_admin.execute(
        "SELECT outbox.status AS outbox_status,step.status AS step_status,step.receipt_ref "
        "FROM outbox JOIN approved_action_steps step ON step.aggregate_outbox_id=outbox.id "
        "WHERE outbox.approval_request_id=%s",
        (setup["approval_id"],),
    ).fetchone()
    assert row == {
        "outbox_status": "dispatched",
        "step_status": "completed",
        "receipt_ref": "receipt:reviewed",
    }


@pytest.mark.parametrize("principal", ["requester", "approver"])
def test_approve_then_membership_revoked_has_zero_effect(
    principal, pg_admin, app_conn_factory, seed_tenants
):
    setup = _authorized_saga(pg_admin, app_conn_factory, seed_tenants)
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (setup["tenant_id"], setup[f"{principal}_id"]),
    )
    effects: list[str] = []

    assert _dispatch(app_conn_factory, setup, effects) == 0
    assert effects == []
    assert (
        pg_admin.execute(
            "SELECT status FROM outbox WHERE approval_request_id=%s",
            (setup["approval_id"],),
        ).fetchone()["status"]
        == "dead_letter"
    )


@pytest.mark.parametrize("revocation", ["consent", "safety_epoch", "kill_switch"])
def test_current_safety_revocation_has_zero_effect(
    revocation, pg_admin, app_conn_factory, seed_tenants
):
    setup = _authorized_saga(pg_admin, app_conn_factory, seed_tenants)
    if revocation == "consent":
        pg_admin.execute(
            "UPDATE consent_records SET status='revoked' WHERE id=%s",
            (setup["consent_id"],),
        )
    elif revocation == "safety_epoch":
        pg_admin.execute(
            "INSERT INTO delegation_policy_revocations("
            "id,tenant_id,revocation_epoch,forbidden_actions,reason_ref,created_by) "
            "VALUES (%s,%s,1,%s,'reason:safety-stop','security-test')",
            (uuid4(), setup["tenant_id"], [_TOOL]),
        )
    else:
        pg_admin.execute(
            "UPDATE tenant_policies SET effect_kill_switch=true WHERE tenant_id=%s",
            (setup["tenant_id"],),
        )
    effects: list[str] = []

    assert _dispatch(app_conn_factory, setup, effects) == 0
    assert effects == []


def test_false_kill_switch_does_not_enable_an_unregistered_connector(
    pg_admin, app_conn_factory, seed_tenants
):
    setup = _authorized_saga(pg_admin, app_conn_factory, seed_tenants)
    effects: list[str] = []

    assert _dispatch(app_conn_factory, setup, effects, with_handler=False) == 0
    assert effects == []
    row = pg_admin.execute(
        "SELECT policy.effect_kill_switch,outbox.status AS outbox_status,"
        "step.status AS step_status "
        "FROM tenant_policies policy JOIN outbox ON outbox.tenant_id=policy.tenant_id "
        "JOIN approved_action_steps step ON step.aggregate_outbox_id=outbox.id "
        "WHERE outbox.approval_request_id=%s",
        (setup["approval_id"],),
    ).fetchone()
    assert row == {
        "effect_kill_switch": False,
        "outbox_status": "dead_letter",
        "step_status": "failed",
    }
