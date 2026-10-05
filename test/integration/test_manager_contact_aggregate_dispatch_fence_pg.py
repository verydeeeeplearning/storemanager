"""Draft deny-only K09 aggregate fence on app-role Postgres; never run in freeze.

Historical/adversarial approved fixtures obey existing schema/guards. They are
not a production contact source, approval producer or proof of delivery. Admin
seeding is explicit; every adapter/authorization call uses app/NOBYPASSRLS.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.domain.value_objects.approval_saga import (
    aggregate_payload_hash,
    aggregate_steps_payload,
    canonicalize_aggregate_steps,
)
from src.domain.value_objects.manager import CancelOutcome
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateDispatchAuthorizationDenied,
    AggregateSagaToolRegistry,
    AggregateSagaWorker,
    PostgresAggregateDispatchAuthorizer,
    _BoundAuthorizationGuard,
)
from src.infrastructure.outbox.aggregate_saga import (
    AggregateSagaConflict,
    PostgresAggregateSagaService,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.schedule_approval import (
    SCHEDULE_NOTIFY_SCHEMA,
    SCHEDULE_NOTIFY_TOOL,
    build_schedule_aggregate_registry,
)

from test.builders import make_identity, make_policy
from test.integration.test_manager_contact_direct_approval_fence_pg import _canonical_review

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture(autouse=True)
def _real_nonbypass_app_role(app_conn_factory):
    with app_conn_factory() as conn:
        row = conn.execute(
            "SELECT current_user,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
    assert row == ("app", False, False)


def _seed(pg_admin, app_conn_factory, seed_tenants, *, marker="legacy", overrides=None):
    """Canonical snapshot + constraint-valid historical approval/outbox/step.

    This fixture never invokes contact approve or treats the synthetic public
    shape as source authority. No trigger, RLS or immutable envelope is disabled.
    """
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    requester, approver = str(uuid4()), str(uuid4())
    run_id, approval_id, outbox_id = str(uuid4()), str(uuid4()), str(uuid4())
    scope = GucTenantScope(tenant_id)
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,allowed_models,allowed_tools) "
        "VALUES (%s,%s,%s) ON CONFLICT(tenant_id) DO UPDATE "
        "SET allowed_models=EXCLUDED.allowed_models,allowed_tools=EXCLUDED.allowed_tools",
        (tenant_id, Jsonb(["claude"]), Jsonb(["schedule_confirm"])),
    )
    for actor_id, role in ((requester, "store_manager"), (approver, "owner")):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )
    identity = make_identity(
        tenant_id=tenant_id,
        store_id=store_id,
        run_id=run_id,
        actor_id=requester,
        actor_role="store_manager",
        auth_type="on_behalf_of",
        caller_actor_id=requester,
        session_id=f"fixture:historical:{run_id}",
        thread_id=f"fixture:historical:{run_id}",
        idempotency_key=f"fixture:run:{run_id}",
    )
    policy = make_policy(tenant_id=tenant_id, allowed_tools={"schedule_confirm": "R3"})
    run_store = PostgresRunStateStore(app_conn_factory)
    state = run_store.create(identity, policy, scope, capability="peo01")
    for status in (
        RunStatus.CONTEXT_LOADING,
        RunStatus.PLANNING,
        RunStatus.RUNNING,
        RunStatus.WAITING_APPROVAL,
    ):
        state = run_store.compare_and_set(state, status.value, scope)

    review = _canonical_review(pg_admin, tenant_id, store_id)
    deadline = review.public_preview.review_expires_at
    payload = review.public_preview.to_payload() if marker == "typed" else None
    semantic_hash = review.public_preview.semantic_hash if marker == "typed" else None
    preview_ref = {
        "typed": review.stager_fields()["preview_ref"],
        "reserved": "manager-contact:",
        "unknown": "manager-contact:v999:unknown",
        "legacy": "legacy:review",
    }[marker]
    action_preview = (
        review.action_preview if marker == "typed" else "Synthetic historical aggregate"
    )
    frozen = canonicalize_aggregate_steps(
        run_id=run_id,
        approval_risk_tier="R3",
        execute_before=deadline,
        steps=[
            {
                "step_kind": "notify",
                "tool_name": SCHEDULE_NOTIFY_TOOL,
                "tool_schema_hash": SCHEDULE_NOTIFY_SCHEMA,
                "risk_tier": "R3",
                "target_ref": f"staff:{requester}",
                "payload_ref": f"fixture:historical:{run_id}:notification",
                "payload_hash": hashlib.sha256(run_id.encode()).hexdigest(),
                "idempotency_key": f"fixture:step:{run_id}",
            }
        ],
    )
    aggregate_steps = aggregate_steps_payload(frozen)
    aggregate_hash = aggregate_payload_hash(frozen)
    payload_ref = f"aggregate-saga:sha256:{aggregate_hash}"
    contact_fields = {
        "manager_contact_preview": payload,
        "manager_contact_semantic_hash": semantic_hash,
    }
    contact_fields.update(overrides or {})
    envelope = {
        "run_id": run_id,
        "tool_name": "schedule_confirm",
        "action_preview": action_preview,
        "category": "commit",
        "tier": "R3",
        "preview_ref": preview_ref,
        "payload_ref": payload_ref,
        "payload_hash": aggregate_hash,
        "outbox_job_type": "aggregate_saga",
        "outbox_idempotency_key": f"fixture:aggregate:{run_id}",
        "aggregate_payload_hash": aggregate_hash,
        "execute_before": deadline.isoformat(),
        "store_id": store_id,
        "required_approval_role": "store_mgr",
    }
    if marker == "typed":
        envelope.update(contact_fields)
    preview_hash = hashlib.sha256(
        json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    # Preserve the existing stager's envelope/hash convention without invoking
    # the still-disabled contact producer or manufacturing a source grant.
    action_hash = hashlib.sha256(
        f"schedule_confirm\0approve:{run_id}\0{aggregate_hash}\0"
        f"fixture:aggregate:{run_id}\0{aggregate_hash}\0{deadline.isoformat()}".encode()
    ).hexdigest()
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "INSERT INTO approval_requests(id,tenant_id,store_id,run_id,tool_call_id,"
            "requester_actor_id,required_role,action_risk_tier,target_kind,target_id,"
            "action_hash,preview_hash,preview_ref,payload_ref,payload_hash,outbox_job_type,"
            "outbox_idempotency_key,idempotency_key,action_preview,execute_before,"
            "aggregate_steps,aggregate_payload_hash,manager_contact_preview,"
            "manager_contact_semantic_hash,status) VALUES "
            "(%s,%s,%s,%s,%s,%s,'store_mgr','R3','schedule_confirm',%s,%s,%s,%s,%s,%s,"
            "'aggregate_saga',%s,%s,%s,%s,%s,%s,%s,%s,'pending')",
            (
                approval_id,
                tenant_id,
                store_id,
                run_id,
                str(uuid4()),
                requester,
                run_id,
                action_hash,
                preview_hash,
                preview_ref,
                payload_ref,
                aggregate_hash,
                f"fixture:aggregate:{run_id}",
                f"approve:{run_id}",
                action_preview,
                deadline,
                Jsonb(aggregate_steps),
                aggregate_hash,
                Jsonb(contact_fields["manager_contact_preview"])
                if contact_fields["manager_contact_preview"] is not None
                else None,
                contact_fields["manager_contact_semantic_hash"],
            ),
        )
    # Explicit historical state fixture. Never call a contact approve API.
    pg_admin.execute(
        "UPDATE approval_requests SET status='approved',decided_at=clock_timestamp(),"
        "decided_by=%s WHERE tenant_id=%s AND id=%s",
        (approver, tenant_id, approval_id),
    )
    state = run_store.compare_and_set(state, RunStatus.RESUMING.value, scope)
    run_store.compare_and_set(state, RunStatus.COMPLETED.value, scope)
    pg_admin.execute(
        "INSERT INTO graph_resumes(id,tenant_id,run_id,approval_request_id,"
        "resume_nonce,consumed_at) "
        "VALUES (%s,%s,%s,%s,%s,clock_timestamp())",
        (str(uuid4()), tenant_id, run_id, approval_id, f"fixture:consumed:{run_id}"),
    )
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "INSERT INTO outbox(id,tenant_id,approval_request_id,idempotency_key,job_type,"
            "payload_ref,aggregate_payload_hash,execute_before,status) "
            "VALUES (%s,%s,%s,%s,'aggregate_saga',%s,%s,%s,'pending')",
            (
                outbox_id,
                tenant_id,
                approval_id,
                f"fixture:aggregate:{run_id}",
                payload_ref,
                aggregate_hash,
                deadline,
            ),
        )
        step = asdict(frozen[0])
        conn.execute(
            "INSERT INTO approved_action_steps(tenant_id,approval_request_id,aggregate_outbox_id,"
            "step_index,step_id,step_kind,tool_name,tool_schema_hash,risk_tier,target_ref,"
            "payload_ref,payload_hash,idempotency_key,precondition_step_ids,compensation_ref,"
            "execute_before,max_attempts,timeout_seconds) VALUES "
            "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                tenant_id,
                approval_id,
                outbox_id,
                step["step_index"],
                step["step_id"],
                step["step_kind"],
                step["tool_name"],
                step["tool_schema_hash"],
                step["risk_tier"],
                step["target_ref"],
                step["payload_ref"],
                step["payload_hash"],
                step["idempotency_key"],
                list(step["precondition_step_ids"]),
                step["compensation_ref"],
                step["execute_before"],
                step["max_attempts"],
                step["timeout_seconds"],
            ),
        )
    return SimpleNamespace(
        scope=scope,
        approval_id=approval_id,
        outbox_id=outbox_id,
        run_id=run_id,
        step_id=frozen[0].step_id,
        deadline=deadline,
        requester=requester,
        approver=approver,
        seed=seed_tenants,
    )


def _snapshot(pg_admin, env):
    return {
        "approval": pg_admin.execute(
            "SELECT * FROM approval_requests WHERE id=%s", (env.approval_id,)
        ).fetchone(),
        "run": pg_admin.execute(
            "SELECT * FROM graph_runs WHERE run_id=%s", (env.run_id,)
        ).fetchone(),
        "outbox": pg_admin.execute("SELECT * FROM outbox WHERE id=%s", (env.outbox_id,)).fetchone(),
        "step": pg_admin.execute(
            "SELECT * FROM approved_action_steps WHERE step_id=%s", (env.step_id,)
        ).fetchone(),
        "resume": pg_admin.execute(
            "SELECT * FROM graph_resumes WHERE approval_request_id=%s", (env.approval_id,)
        ).fetchone(),
        "deliveries": pg_admin.execute(
            "SELECT count(*) AS n FROM notification_deliveries WHERE tenant_id=%s",
            (env.scope.tenant_id,),
        ).fetchone()["n"],
    }


def _spec(app_conn_factory, current):
    spec = build_schedule_aggregate_registry(app_conn_factory).resolve(current)
    assert spec is not None
    return spec


def _guard(app_conn_factory, env, current):
    return _BoundAuthorizationGuard(
        PostgresAggregateDispatchAuthorizer(app_conn_factory),
        current,
        env.scope,
        _spec(app_conn_factory, current),
    )


def _worker(app_conn_factory, env):
    """Actual contract identity, test-only effect sentinel; no production handler added."""
    saga = PostgresAggregateSagaService(app_conn_factory)
    effects = []

    def handler(current, _scope):
        effects.append(current.step_id)
        return "fixture:sentinel-effect-receipt"

    # Resolve the existing server-owned contract without claiming/starting an effect.
    with app_conn_factory() as conn, conn.transaction():
        env.scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM approved_action_steps WHERE step_id=%s", (env.step_id,))
            row = cur.fetchone()
    contract = SimpleNamespace(
        tool_name=row["tool_name"],
        tool_schema_hash=row["tool_schema_hash"],
        risk_tier=row["risk_tier"],
    )
    spec = build_schedule_aggregate_registry(app_conn_factory).resolve(contract)
    assert spec is not None
    return AggregateSagaWorker(
        saga,
        AggregateSagaToolRegistry((replace(spec, handler=handler),)),
        PostgresAggregateDispatchAuthorizer(app_conn_factory),
    ), effects


@pytest.mark.parametrize("marker", ["typed", "reserved", "unknown"])
def test_contact_actual_direct_confirm_denies_and_rolls_back_only_start(
    pg_admin, app_conn_factory, seed_tenants, marker
):
    env = _seed(pg_admin, app_conn_factory, seed_tenants, marker=marker)
    saga = PostgresAggregateSagaService(app_conn_factory)
    current = saga.claim_next(env.scope, worker_id="fixture-worker")
    assert current is not None
    before = _snapshot(pg_admin, env)
    with pytest.raises(AggregateDispatchAuthorizationDenied):
        saga.confirm_dispatch(
            current, env.scope, authorization_guard=_guard(app_conn_factory, env, current)
        )
    assert _snapshot(pg_admin, env) == before
    assert before["step"]["status"] == "leased" and before["step"]["started_at"] is None
    assert before["approval"]["status"] == "approved" and before["run"]["status"] == "completed"


@pytest.mark.parametrize("marker", ["typed", "reserved", "unknown"])
def test_contact_actual_worker_permanently_rejects_without_handler_or_receipt(
    pg_admin, app_conn_factory, seed_tenants, marker
):
    env = _seed(pg_admin, app_conn_factory, seed_tenants, marker=marker)
    current_worker, effects = _worker(app_conn_factory, env)
    before = _snapshot(pg_admin, env)
    assert current_worker.dispatch(env.scope, worker_id="fixture-worker") == 0
    after = _snapshot(pg_admin, env)
    assert effects == [] and after["deliveries"] == before["deliveries"] == 0
    assert after["approval"] == before["approval"] and after["run"] == before["run"]
    assert after["resume"] == before["resume"]
    assert after["step"]["status"] == "failed" and after["step"]["started_at"] is None
    assert after["step"]["receipt_ref"] is None and after["step"]["lease_owner"] is None
    assert after["outbox"]["status"] == "dead_letter" and after["outbox"]["lease_owner"] is None
    assert current_worker.dispatch(env.scope, worker_id="fixture-worker") == 0
    assert _snapshot(pg_admin, env) == after and effects == []


def test_legacy_null_marker_real_authorizer_allows_start_without_calling_handler(
    pg_admin, app_conn_factory, seed_tenants
):
    env = _seed(pg_admin, app_conn_factory, seed_tenants)
    saga = PostgresAggregateSagaService(app_conn_factory)
    current = saga.claim_next(env.scope, worker_id="fixture-worker")
    assert current is not None
    before = _snapshot(pg_admin, env)
    assert before["approval"]["manager_contact_preview"] is None
    assert before["approval"]["manager_contact_semantic_hash"] is None
    assert before["run"]["snapshot_schema_version"] == ACTIVE_SNAPSHOT_SCHEMA_VERSION
    assert saga.confirm_dispatch(
        current, env.scope, authorization_guard=_guard(app_conn_factory, env, current)
    )
    after = _snapshot(pg_admin, env)
    assert after["step"]["started_at"] is not None and after["step"]["receipt_ref"] is None
    assert after["deliveries"] == before["deliveries"] == 0
    assert after["approval"] == before["approval"] and after["run"] == before["run"]


@pytest.mark.parametrize("forged", ["approval", "outbox", "step"])
def test_exact_current_ids_cannot_use_another_legacy_approval_or_aggregate(
    pg_admin, app_conn_factory, seed_tenants, forged
):
    first = _seed(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        marker="typed" if forged == "approval" else "legacy",
    )
    other = _seed(pg_admin, app_conn_factory, seed_tenants)
    saga = PostgresAggregateSagaService(app_conn_factory)
    claimed = [saga.claim_next(first.scope, worker_id="fixture-worker") for _ in range(2)]
    assert all(value is not None for value in claimed)
    by_outbox = {value.aggregate_outbox_id: value for value in claimed}
    current, second = by_outbox[first.outbox_id], by_outbox[other.outbox_id]
    changes = {
        "approval": {"approval_request_id": second.approval_request_id},
        "outbox": {"aggregate_outbox_id": second.aggregate_outbox_id},
        "step": {"step_id": second.step_id},
    }[forged]
    wrong = replace(current, **changes)
    before = (_snapshot(pg_admin, first), _snapshot(pg_admin, other))
    with pytest.raises(AggregateDispatchAuthorizationDenied):
        saga.confirm_dispatch(
            wrong, first.scope, authorization_guard=_guard(app_conn_factory, first, wrong)
        )
    assert (_snapshot(pg_admin, first), _snapshot(pg_admin, other)) == before


@pytest.mark.parametrize("field", ["tenant", "missing-step"])
def test_foreign_scope_or_missing_step_keeps_existing_lease_conflict(
    pg_admin, app_conn_factory, seed_tenants, field
):
    env = _seed(pg_admin, app_conn_factory, seed_tenants)
    saga = PostgresAggregateSagaService(app_conn_factory)
    current = saga.claim_next(env.scope, worker_id="fixture-worker")
    assert current is not None
    before = _snapshot(pg_admin, env)
    scope = GucTenantScope(seed_tenants["tenant_b"]) if field == "tenant" else env.scope
    wrong = replace(current, step_id=str(uuid4())) if field == "missing-step" else current
    with pytest.raises(AggregateSagaConflict):
        saga.confirm_dispatch(
            wrong, scope, authorization_guard=_guard(app_conn_factory, env, wrong)
        )
    assert _snapshot(pg_admin, env) == before


@pytest.mark.parametrize("missing", ["payload", "hash"])
def test_partial_typed_rows_remain_sql_constraint_denials_not_legacy_fixtures(
    pg_admin, app_conn_factory, seed_tenants, missing
):
    field = "manager_contact_preview" if missing == "payload" else "manager_contact_semantic_hash"
    with pytest.raises(CheckViolation) as raised:
        _seed(pg_admin, app_conn_factory, seed_tenants, marker="typed", overrides={field: None})
    assert raised.value.diag.constraint_name == "approval_requests_manager_contact_public_preview"
    assert pg_admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


@pytest.mark.parametrize("terminal", ["completed", "outcome_unknown"])
def test_prior_started_contact_terminal_receipt_is_retained_without_new_dispatch(
    pg_admin, app_conn_factory, seed_tenants, terminal
):
    env = _seed(pg_admin, app_conn_factory, seed_tenants, marker="typed")
    saga = PostgresAggregateSagaService(app_conn_factory)
    current = saga.claim_next(env.scope, worker_id="fixture-worker")
    assert current is not None
    # Historical already-started fixture, with the actual leased-row guard enabled.
    pg_admin.execute(
        "UPDATE approved_action_steps SET started_at=clock_timestamp() "
        "WHERE tenant_id=%s AND step_id=%s AND status='leased'",
        (env.scope.tenant_id, env.step_id),
    )
    receipt = "fixture:prior-contact-receipt" if terminal == "completed" else None
    saga.finish_step(current, env.scope, outcome=terminal, receipt_ref=receipt)
    before = _snapshot(pg_admin, env)
    current_worker, effects = _worker(app_conn_factory, env)
    assert current_worker.dispatch(env.scope, worker_id="fixture-worker") == 0
    assert _snapshot(pg_admin, env) == before and effects == []
    assert before["step"]["status"] == terminal and before["step"]["receipt_ref"] == receipt


@pytest.mark.parametrize("early", ["cancel", "expiry"])
def test_cancel_or_expiry_wins_before_marker_authorization(
    pg_admin, app_conn_factory, seed_tenants, early
):
    env = _seed(pg_admin, app_conn_factory, seed_tenants, marker="typed")
    saga = PostgresAggregateSagaService(app_conn_factory)
    if early == "cancel":
        assert saga.request_cancel(env.approval_id, env.scope) is CancelOutcome.CONFIRMED
        assert saga.claim_next(env.scope, worker_id="fixture-worker") is None
        expected = "cancelled"
    else:
        assert (
            saga.claim_next(
                env.scope, worker_id="fixture-worker", now=env.deadline + timedelta(seconds=1)
            )
            is None
        )
        expected = "expired_unexecuted"
    after = _snapshot(pg_admin, env)
    assert after["outbox"]["status"] == expected
    assert after["step"]["started_at"] is None and after["step"]["receipt_ref"] is None
    assert after["deliveries"] == 0
