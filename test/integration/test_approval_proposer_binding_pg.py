"""Reserved agent authorship never becomes human authority; immutable caller/audit evidence."""

import json
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from src.domain.entities.core import Actor
from src.infrastructure.kernel.approval_reader import (
    ApprovalStateConflict,
    PostgresApprovalProcessor,
    PostgresApprovalStager,
)
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateSagaWorker,
    PostgresAggregateDispatchAuthorizer,
)
from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService
from src.infrastructure.runtime.schedule_approval import build_schedule_aggregate_registry

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_product_workflow_gateway_pg import _OWNER
from test.integration.test_schedule_api_pg import schedule_client as schedule_client

# This file will be copied into the canonical integration directory only after full completes.
from test.integration.test_schedule_single_owner_approval_pg import _approve, _settle, _staged

pytestmark = pytest.mark.integration
_RESERVED = "b6d8da0e-6bea-533c-a9d9-65b19d2fd797"


def _intent(state, **overrides):
    row = state.approval
    value = {
        "tool_name": row["target_kind"],
        "tier": row["action_risk_tier"],
        "category": "commit",
        "preview_ref": row["preview_ref"],
        "payload_ref": row["payload_ref"],
        "job_type": row["outbox_job_type"],
        "outbox_idempotency_key": row["outbox_idempotency_key"],
        "required_approval_role": row["required_role"],
        "requester_actor_id": str(row["requester_actor_id"]),
        "auth_type": "on_behalf_of",
        "caller_actor_id": _OWNER,
        "tool_call_id": str(row["tool_call_id"]),
        "store_id": DB_STORE_A,
        "idempotency_key": f"f03:schedule-confirm:{state.prepared['id']}",
        "execute_before": row["execute_before"],
        "aggregate_steps": row["aggregate_steps"],
        "action_preview": row["action_preview"],
    }
    value.update(overrides)
    return value


def test_new_staging_persists_one_caller_audit_and_exact_receipt_replay_is_read_only(
    schedule_client, app_conn_factory
):
    state = _staged(schedule_client, app_conn_factory)
    audits = state.admin.execute(
        "SELECT diff_ref FROM audit_log WHERE action='approval.staged'"
    ).fetchall()
    assert len(audits) == 1
    evidence = json.loads(audits[0]["diff_ref"])
    assert evidence["caller_actor_id"] == _OWNER and evidence["auth_type"] == "on_behalf_of"
    assert evidence["requester_actor_id"] == _RESERVED
    before = state.admin.execute("SELECT row_to_json(a) AS row FROM approval_requests a").fetchall()
    assert PostgresApprovalStager(app_conn_factory)(
        state.run_id, state.scope, _intent(state)
    ) == str(state.approval["id"])
    assert (
        state.admin.execute("SELECT row_to_json(a) AS row FROM approval_requests a").fetchall()
        == before
    )
    assert (
        state.admin.execute(
            "SELECT count(*) AS n FROM audit_log WHERE action='approval.staged'"
        ).fetchone()["n"]
        == 1
    )
    assert state.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


@pytest.mark.parametrize(
    "changed",
    [
        {"caller_actor_id": "55555555-5555-4555-8555-555555555555"},
        {"auth_type": "platform_service_account", "caller_actor_id": None},
    ],
)
def test_forged_caller_or_auth_type_never_relabels_an_existing_approval(
    schedule_client, app_conn_factory, changed
):
    state = _staged(schedule_client, app_conn_factory)
    before = state.admin.execute("SELECT row_to_json(a) AS row FROM approval_requests a").fetchall()
    with pytest.raises(ApprovalStateConflict):
        PostgresApprovalStager(app_conn_factory)(
            state.run_id, state.scope, _intent(state, **changed)
        )
    assert (
        state.admin.execute("SELECT row_to_json(a) AS row FROM approval_requests a").fetchall()
        == before
    )
    assert state.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


@pytest.mark.parametrize(
    "column,value", [("caller_actor_id", str(uuid4())), ("auth_type", "platform_service_account")]
)
def test_stored_caller_evidence_is_immutable_even_for_the_database_owner(
    schedule_client, app_conn_factory, column, value
):
    state = _staged(schedule_client, app_conn_factory)
    with pytest.raises(CheckViolation, match="immutable"):
        state.admin.execute(
            f"UPDATE approval_requests SET {column}=%s WHERE id=%s", (value, state.approval["id"])
        )


@pytest.mark.parametrize("table,column", [("tenant_memberships", "user_id"), ("staff", "staff_id")])
@pytest.mark.parametrize(
    "value", [_RESERVED, _RESERVED.upper(), "{" + _RESERVED + "}", _RESERVED.replace("-", "")]
)
def test_reserved_proposer_cannot_be_registered_as_any_human_identity(
    schedule_client, app_conn_factory, table, column, value
):
    _client, admin = schedule_client
    if table == "tenant_memberships":
        statement = (
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'owner','active')"
        )
        args = (str(uuid4()), DB_TENANT_A, value, DB_STORE_A)
    else:
        statement = (
            "INSERT INTO staff(id,tenant_id,staff_id,employment_status) "
            "VALUES (%s,%s,%s,'employed')"
        )
        args = (str(uuid4()), DB_TENANT_A, value)
    with pytest.raises(CheckViolation) as caught:
        admin.execute(statement, args)
    expected = (
        "membership_excludes_agent_proposer"
        if table == "tenant_memberships"
        else "staff_excludes_agent_proposer"
    )
    assert caught.value.diag.constraint_name == expected


@pytest.mark.parametrize(
    "auth,caller,requester",
    [
        (None, _OWNER, _RESERVED),
        (None, None, _RESERVED),
        ("on_behalf_of", None, _RESERVED),
        ("platform_service_account", _OWNER, _OWNER),
        ("unknown", None, _OWNER),
        ("on_behalf_of", _RESERVED, _OWNER),
        ("on_behalf_of", _OWNER, "55555555-5555-4555-8555-555555555555"),
    ],
)
def test_schema_rejects_partial_or_forged_proposer_caller_pairs(
    schedule_client, app_conn_factory, auth, caller, requester
):
    state = _staged(schedule_client, app_conn_factory)
    key = str(uuid4())
    action_hash = uuid4().hex * 2
    # A fresh insert tests the named CHECK; an UPDATE would only test immutability.
    with pytest.raises(CheckViolation) as caught:
        state.admin.execute(
            "INSERT INTO approval_requests(id,tenant_id,store_id,run_id,tool_call_id,"
            "requester_actor_id,"
            "required_role,action_risk_tier,target_kind,target_id,action_hash,preview_hash,preview_ref,"
            "payload_ref,payload_hash,outbox_job_type,outbox_idempotency_key,idempotency_key,status,"
            "auth_type,caller_actor_id) "
            "SELECT gen_random_uuid(),tenant_id,store_id,run_id,gen_random_uuid(),%s,required_role,"
            "action_risk_tier,target_kind,target_id,%s,preview_hash,preview_ref,payload_ref,payload_hash,"
            "outbox_job_type,outbox_idempotency_key,%s,'pending',%s,%s "
            "FROM approval_requests WHERE id=%s",
            (requester, action_hash, key, auth, caller, state.approval["id"]),
        )
    assert caught.value.diag.constraint_name == "approval_proposer_caller_binding"


@pytest.mark.parametrize(
    "proposer", [_RESERVED, _RESERVED.upper(), "{" + _RESERVED + "}", _RESERVED.replace("-", "")]
)
def test_internal_reserved_proposer_cannot_be_an_approver(
    schedule_client, app_conn_factory, proposer
):
    state = _staged(schedule_client, app_conn_factory)
    with pytest.raises(PermissionError, match="reserved"):
        PostgresApprovalProcessor(app_conn_factory).approve(
            str(state.approval["id"]),
            state.scope,
            approver=Actor(id=proposer, role="tenant", tenant_id=DB_TENANT_A),
            expected_preview_hash=state.approval["preview_hash"],
        )
    assert (
        state.admin.execute("SELECT status FROM approval_requests").fetchone()["status"]
        == "pending"
    )
    assert state.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


@pytest.mark.parametrize("revoked", ["caller", "approver"])
def test_revoked_real_human_authority_still_blocks_aggregate_effects(
    schedule_client, app_conn_factory, revoked
):
    state = _staged(schedule_client, app_conn_factory, single_owner=False)
    _approve(state)
    (claim,) = state.queue.claim_due("caller-binding-resume", state.scope, limit=1)
    outcome = state.driver(claim, state.scope)
    assert outcome.done and outcome.termination_reason == "completed"
    _settle(state.queue, claim, state.scope, outcome)
    actor = _OWNER if revoked == "caller" else state.approver
    state.admin.execute(
        "UPDATE tenant_memberships SET status='inactive' WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, actor),
    )
    worker = AggregateSagaWorker(
        PostgresAggregateSagaService(app_conn_factory),
        build_schedule_aggregate_registry(app_conn_factory),
        PostgresAggregateDispatchAuthorizer(app_conn_factory),
    )
    assert worker.dispatch(state.scope, worker_id="revoked-caller-authority") == 0
    assert state.admin.execute("SELECT count(*) AS n FROM shifts").fetchone()["n"] == 0
    assert (
        state.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"]
        == 0
    )


def test_historical_null_caller_envelope_remains_valid_and_cannot_be_backfilled(
    schedule_client, app_conn_factory
):
    state = _staged(schedule_client, app_conn_factory)
    row_id, key = str(uuid4()), str(uuid4())
    # An explicit historical row fixture, not an UPDATE of a published envelope.
    state.admin.execute(
        "INSERT INTO approval_requests(id,tenant_id,store_id,run_id,tool_call_id,"
        "requester_actor_id,required_role,action_risk_tier,target_kind,target_id,"
        "action_hash,preview_hash,preview_ref,payload_ref,payload_hash,outbox_job_type,"
        "outbox_idempotency_key,idempotency_key,status,auth_type,caller_actor_id) "
        "SELECT %s,tenant_id,store_id,run_id,gen_random_uuid(),%s,required_role,"
        "action_risk_tier,target_kind,target_id,%s,preview_hash,preview_ref,payload_ref,"
        "payload_hash,outbox_job_type,outbox_idempotency_key,%s,'pending',NULL,NULL "
        "FROM approval_requests WHERE id=%s",
        (row_id, _OWNER, uuid4().hex * 2, key, state.approval["id"]),
    )
    original = state.admin.execute(
        "SELECT row_to_json(a) AS row FROM approval_requests a WHERE id=%s", (row_id,)
    ).fetchone()
    assert original["row"]["auth_type"] is None and original["row"]["caller_actor_id"] is None
    with pytest.raises(CheckViolation, match="immutable"):
        state.admin.execute(
            "UPDATE approval_requests SET auth_type='on_behalf_of',caller_actor_id=%s WHERE id=%s",
            (_OWNER, row_id),
        )
    assert (
        state.admin.execute(
            "SELECT row_to_json(a) AS row FROM approval_requests a WHERE id=%s", (row_id,)
        ).fetchone()
        == original
    )
    assert state.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
