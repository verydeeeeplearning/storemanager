"""K09 interim direct-adapter fences on actual app-role PG, without delivery.

Private decisions/recipients here are canonical synthetic fixture values, not a
production source ACL or producer. No trigger/RLS bypass is used for the calls.
"""

import hashlib
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from psycopg.errors import CheckViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.domain.entities.core import Actor
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.services.manager_contact_preview import (
    ManagerContactPreview,
    prepare_manager_contact_stager_preview,
    validate_manager_contact_approval_source,
)
from src.infrastructure.kernel.approval_reader import (
    ApprovalNotFound,
    ApprovalStateConflict,
    PostgresApprovalProcessor,
    PostgresApprovalStager,
)
from src.infrastructure.outbox.worker import ApprovalNotApproved, OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.unit.domain.test_manager_contact_preview import contact, selected

pytestmark = [pytest.mark.integration, pytest.mark.security]

_REQUESTER = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
_APPROVER = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"


@pytest.fixture(autouse=True)
def _real_nonbypass_app_role(app_conn_factory):
    with app_conn_factory() as conn:
        row = conn.execute(
            "SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
    assert row == ("app", False, False)


def _actor(tenant_id, *, actor_id=_APPROVER):
    return Actor(id=actor_id, role="tenant", tenant_id=tenant_id)


def _scope(tenant_id):
    return GucTenantScope(tenant_id, actor_id=_APPROVER, actor_role="owner")


def _canonical_review(pg_admin, tenant_id, store_id):
    at = pg_admin.execute("SELECT clock_timestamp() AS at").fetchone()["at"]
    template = selected()
    fixture_selected = replace(
        template,
        decision=replace(
            template.decision,
            scope=ManagerWorkScope(tenant_id, store_id),
            created_at=at,
            basis=tuple(
                replace(
                    basis,
                    observed_at=at - timedelta(minutes=1),
                    stale_after=at + timedelta(hours=1),
                )
                for basis in template.decision.basis
            ),
        ),
    )
    fixture_contact = replace(contact(), window_start=at, window_end=at + timedelta(hours=1))
    value = ManagerContactPreview(fixture_selected, fixture_contact, at, at + timedelta(minutes=30))
    return prepare_manager_contact_stager_preview(
        preview=value,
        current_selected=fixture_selected,
        current_contact=fixture_contact,
        at=at,
        max_action_preview_chars=4500,
    )


def _new_run(pg_admin, tenant_id, store_id):
    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status) "
        "VALUES (%s,%s,%s,0,'waiting_approval')",
        (run_id, tenant_id, store_id),
    )
    return run_id


def _stage(pg_admin, app_conn_factory, seed_tenants, *, typed=True):
    """Reuse the existing approved-outbox R3 parked-run/envelope fixture structure."""
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope = _scope(tenant_id)
    run_id = _new_run(pg_admin, tenant_id, store_id)
    payload_ref = f"payload:{run_id}"
    intent = {
        "tool_name": "notify_send",
        "category": "notify",
        "tier": "R3",
        "idempotency_key": f"tool:{run_id}",
        "outbox_idempotency_key": f"act:{run_id}",
        "job_type": "capability_act",
        "payload_ref": payload_ref,
        "preview_ref": f"preview:{run_id}",
        "requester_actor_id": _REQUESTER,
        "auth_type": "platform_service_account",
        "caller_actor_id": "",
        "store_id": store_id,
        "tool_call_id": str(uuid5(NAMESPACE_URL, f"tool:{run_id}")),
    }
    review = _canonical_review(pg_admin, tenant_id, store_id) if typed else None
    guard = None
    if typed:
        intent.update(review.stager_fields())

        def guard(cur, current_run, current_scope, public, current_intent):
            # Same-cursor canonical fixture validation only, not production ACL proof.
            assert current_run == run_id and current_scope == scope and current_intent == intent
            cur.execute("SELECT clock_timestamp() AS at")
            validate_manager_contact_approval_source(
                public,
                current_selected=review.preview.selected,
                current_contact=review.preview.contact,
                at=cur.fetchone()["at"],
            )

    stager = PostgresApprovalStager(app_conn_factory, manager_contact_source_guard=guard)
    approval_id = stager(run_id, scope, intent)
    return SimpleNamespace(
        approval_id=approval_id,
        run_id=run_id,
        payload_ref=payload_ref,
        scope=scope,
        actor=_actor(tenant_id),
        intent=intent,
        stager=stager,
        review=review,
    )


def _snapshot(app_conn_factory, staged):
    with app_conn_factory() as conn, conn.transaction():
        staged.scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM approval_requests WHERE id=%s", (staged.approval_id,))
            approval = cur.fetchone()
            cur.execute("SELECT * FROM graph_runs WHERE run_id=%s", (staged.run_id,))
            run = cur.fetchone()
            cur.execute(
                "SELECT * FROM outbox WHERE approval_request_id=%s ORDER BY id",
                (staged.approval_id,),
            )
            outbox = cur.fetchall()
            cur.execute(
                "SELECT * FROM approved_action_steps WHERE approval_request_id=%s ORDER BY step_id",
                (staged.approval_id,),
            )
            steps = cur.fetchall()
            cur.execute(
                "SELECT * FROM graph_checkpoints WHERE run_id=%s ORDER BY seq", (staged.run_id,)
            )
            checkpoints = cur.fetchall()
            cur.execute(
                "SELECT * FROM graph_resumes WHERE approval_request_id=%s ORDER BY id",
                (staged.approval_id,),
            )
            resumes = cur.fetchall()
    assert approval is not None and run is not None
    return dict(
        approval=approval,
        run=run,
        outbox=outbox,
        steps=steps,
        checkpoints=checkpoints,
        resumes=resumes,
    )


def _enqueue(app_conn_factory, staged, *, changed=False):
    return OutboxService(app_conn_factory).approve_and_enqueue(
        approval_request_id=staged.approval_id,
        approver=staged.actor,
        scope=staged.scope,
        job_type="capability_act",
        payload_ref=staged.payload_ref + (":changed" if changed else ""),
        idempotency_key=f"act:{staged.run_id}" + (":changed" if changed else ""),
    )


def _terminal_fixture(pg_admin, staged, *, receipt):
    """Seed a historical approved row with constraints enabled; never call delivery."""
    with pg_admin.transaction():
        pg_admin.execute(
            "UPDATE approval_requests SET status='approved',decided_at=clock_timestamp(),"
            "decided_by=%s WHERE id=%s",
            (staged.actor.id, staged.approval_id),
        )
        pg_admin.execute(
            "UPDATE graph_runs SET status='resuming',run_version=run_version+1 WHERE run_id=%s",
            (staged.run_id,),
        )
        if receipt:
            pg_admin.execute(
                "INSERT INTO outbox(id,tenant_id,approval_request_id,idempotency_key,job_type,"
                "payload_ref,status) VALUES "
                "(gen_random_uuid(),%s,%s,%s,'capability_act',%s,'pending')",
                (
                    staged.scope.tenant_id,
                    staged.approval_id,
                    f"act:{staged.run_id}",
                    staged.payload_ref,
                ),
            )


def _seed_marker(
    pg_admin,
    app_conn_factory,
    seed_tenants,
    *,
    payload=None,
    semantic_hash=None,
    execute_before=None,
    preview_ref="manager-contact:fixture-reserved",
    action_preview="Synthetic reserved marker",
):
    """0157 permits reserved refs with both typed columns NULL; partial rows must fail."""
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope = _scope(tenant_id)
    run_id, approval_id = _new_run(pg_admin, tenant_id, store_id), str(uuid4())
    payload_ref = f"payload:{run_id}"
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "INSERT INTO approval_requests(id,tenant_id,store_id,run_id,tool_call_id,"
            "requester_actor_id,required_role,action_risk_tier,target_kind,target_id,"
            "action_hash,preview_hash,preview_ref,payload_ref,payload_hash,outbox_job_type,"
            "outbox_idempotency_key,idempotency_key,action_preview,execute_before,"
            "manager_contact_preview,manager_contact_semantic_hash,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,'tenant','R3','notify_send',%s,%s,%s,%s,%s,%s,"
            "'capability_act',%s,%s,%s,%s,%s,%s,'pending')",
            (
                approval_id,
                tenant_id,
                store_id,
                run_id,
                str(uuid4()),
                _REQUESTER,
                run_id,
                hashlib.sha256(run_id.encode()).hexdigest(),
                hashlib.sha256(approval_id.encode()).hexdigest(),
                preview_ref,
                payload_ref,
                hashlib.sha256(payload_ref.encode()).hexdigest(),
                f"act:{run_id}",
                f"approve:{run_id}",
                action_preview,
                execute_before,
                Jsonb(payload) if payload is not None else None,
                semantic_hash,
            ),
        )
    return SimpleNamespace(
        approval_id=approval_id,
        run_id=run_id,
        payload_ref=payload_ref,
        scope=scope,
        actor=_actor(tenant_id),
    )


@pytest.mark.parametrize("noop_guard", [False, True])
def test_typed_processor_approve_is_closed_before_generic_guard_and_all_writes(
    pg_admin, app_conn_factory, seed_tenants, noop_guard
):
    staged = _stage(pg_admin, app_conn_factory, seed_tenants)
    before = _snapshot(app_conn_factory, staged)
    assert before["approval"]["status"] == "pending"
    assert (
        before["approval"]["manager_contact_preview"] == staged.review.public_preview.to_payload()
    )
    assert (
        before["approval"]["manager_contact_semantic_hash"]
        == staged.review.public_preview.semantic_hash
    )
    assert before["run"]["status"] == "waiting_approval" and before["outbox"] == []
    calls = []
    with pytest.raises(ApprovalStateConflict, match="manager contact"):
        PostgresApprovalProcessor(app_conn_factory).approve(
            staged.approval_id,
            staged.scope,
            approver=staged.actor,
            expected_preview_hash=before["approval"]["preview_hash"],
            approval_guard=(lambda *args: calls.append(args)) if noop_guard else None,
        )
    assert calls == [] and _snapshot(app_conn_factory, staged) == before


def test_typed_pending_outbox_helper_cannot_approve_or_create_effect(
    pg_admin, app_conn_factory, seed_tenants
):
    staged = _stage(pg_admin, app_conn_factory, seed_tenants)
    before = _snapshot(app_conn_factory, staged)
    with pytest.raises(ApprovalNotApproved, match="manager contact"):
        _enqueue(app_conn_factory, staged)
    assert _snapshot(app_conn_factory, staged) == before


@pytest.mark.parametrize("receipt", [False, True])
def test_already_approved_typed_helper_refuses_new_or_changed_effect(
    pg_admin, app_conn_factory, seed_tenants, receipt
):
    staged = _stage(pg_admin, app_conn_factory, seed_tenants)
    _terminal_fixture(pg_admin, staged, receipt=receipt)
    before = _snapshot(app_conn_factory, staged)
    assert before["approval"]["status"] == "approved"
    assert len(before["outbox"]) == int(receipt)
    with pytest.raises(ApprovalNotApproved, match="manager contact"):
        _enqueue(app_conn_factory, staged, changed=True)
    assert _snapshot(app_conn_factory, staged) == before


def test_typed_reject_preserves_terminal_transition_and_exact_stager_receipt(
    pg_admin, app_conn_factory, seed_tenants
):
    staged = _stage(pg_admin, app_conn_factory, seed_tenants)
    before = _snapshot(app_conn_factory, staged)
    PostgresApprovalProcessor(app_conn_factory).reject(
        staged.approval_id,
        staged.scope,
        approver=staged.actor,
        expected_preview_hash=before["approval"]["preview_hash"],
    )
    rejected = _snapshot(app_conn_factory, staged)
    assert rejected["approval"]["status"] == "rejected"
    assert str(rejected["approval"]["decided_by"]) == staged.actor.id
    assert rejected["run"]["status"] == rejected["run"]["termination_reason"] == "approval_rejected"
    assert rejected["outbox"] == rejected["steps"] == []

    def stale_source(*_):
        pytest.fail("terminal exact receipt must not require fresh contact source")

    assert (
        PostgresApprovalStager(app_conn_factory, manager_contact_source_guard=stale_source)(
            staged.run_id, staged.scope, staged.intent
        )
        == staged.approval_id
    )
    assert _snapshot(app_conn_factory, staged) == rejected


@pytest.mark.parametrize("invalid", ["hash", "self"])
def test_typed_reject_keeps_expected_hash_and_separation_of_duties(
    pg_admin, app_conn_factory, seed_tenants, invalid
):
    staged = _stage(pg_admin, app_conn_factory, seed_tenants)
    before = _snapshot(app_conn_factory, staged)
    with pytest.raises((ApprovalStateConflict, PermissionError)):
        PostgresApprovalProcessor(app_conn_factory).reject(
            staged.approval_id,
            staged.scope,
            approver=staged.actor
            if invalid == "hash"
            else _actor(staged.scope.tenant_id, actor_id=_REQUESTER),
            expected_preview_hash="f" * 64
            if invalid == "hash"
            else before["approval"]["preview_hash"],
        )
    assert _snapshot(app_conn_factory, staged) == before


@pytest.mark.parametrize("missing", ["payload", "hash"])
def test_partial_contact_storage_is_refused_by_0157_without_disabling_constraints(
    pg_admin, app_conn_factory, seed_tenants, missing
):
    review = _canonical_review(pg_admin, seed_tenants["tenant_a"], seed_tenants["store_a"])
    with pytest.raises(CheckViolation) as raised:
        _seed_marker(
            pg_admin,
            app_conn_factory,
            seed_tenants,
            payload=None if missing == "payload" else review.public_preview.to_payload(),
            semantic_hash=None if missing == "hash" else review.public_preview.semantic_hash,
            execute_before=review.preview.review_expires_at,
            preview_ref=review.stager_fields()["preview_ref"],
            action_preview=review.action_preview,
        )
    assert raised.value.diag.constraint_name == "approval_requests_manager_contact_public_preview"


@pytest.mark.parametrize("adapter", ["processor", "outbox"])
def test_schema_allowed_reserved_null_marker_is_still_closed_at_direct_adapter(
    pg_admin, app_conn_factory, seed_tenants, adapter
):
    staged = _seed_marker(pg_admin, app_conn_factory, seed_tenants)
    before = _snapshot(app_conn_factory, staged)
    assert before["approval"]["manager_contact_preview"] is None
    assert before["approval"]["manager_contact_semantic_hash"] is None
    assert before["approval"]["preview_ref"].startswith("manager-contact:")
    calls = []
    if adapter == "processor":
        with pytest.raises(ApprovalStateConflict, match="manager contact"):
            PostgresApprovalProcessor(app_conn_factory).approve(
                staged.approval_id,
                staged.scope,
                approver=staged.actor,
                approval_guard=lambda *args: calls.append(args),
            )
    else:
        with pytest.raises(ApprovalNotApproved, match="manager contact"):
            _enqueue(app_conn_factory, staged)
    assert calls == [] and _snapshot(app_conn_factory, staged) == before


def test_legacy_processor_approval_keeps_bound_effect_and_exact_receipt_replay(
    pg_admin, app_conn_factory, seed_tenants
):
    staged = _stage(pg_admin, app_conn_factory, seed_tenants, typed=False)
    before = _snapshot(app_conn_factory, staged)
    PostgresApprovalProcessor(app_conn_factory).approve(
        staged.approval_id,
        staged.scope,
        approver=staged.actor,
        expected_preview_hash=before["approval"]["preview_hash"],
    )
    approved = _snapshot(app_conn_factory, staged)
    assert approved["approval"]["status"] == "approved" and approved["run"]["status"] == "resuming"
    assert approved["approval"]["manager_contact_preview"] is None
    assert approved["approval"]["manager_contact_semantic_hash"] is None
    assert len(approved["outbox"]) == 1
    effect = approved["outbox"][0]
    assert (effect["payload_ref"], effect["job_type"], effect["idempotency_key"]) == (
        approved["approval"]["payload_ref"],
        approved["approval"]["outbox_job_type"],
        approved["approval"]["outbox_idempotency_key"],
    )
    assert _enqueue(app_conn_factory, staged) == str(effect["id"])
    assert staged.stager(staged.run_id, staged.scope, staged.intent) == staged.approval_id
    assert _snapshot(app_conn_factory, staged) == approved


def test_legacy_processor_reject_is_terminal_without_outbox(
    pg_admin, app_conn_factory, seed_tenants
):
    staged = _stage(pg_admin, app_conn_factory, seed_tenants, typed=False)
    PostgresApprovalProcessor(app_conn_factory).reject(
        staged.approval_id, staged.scope, approver=staged.actor
    )
    rejected = _snapshot(app_conn_factory, staged)
    assert rejected["approval"]["status"] == "rejected"
    assert rejected["run"]["status"] == "approval_rejected"
    assert rejected["outbox"] == rejected["steps"] == []


def test_legacy_helper_approval_keeps_existing_simple_fixture_receipt(
    pg_admin, app_conn_factory, seed_tenants, make_approval
):
    tenant_id = seed_tenants["tenant_a"]
    approval_id = make_approval(tenant_id, idem="k09-legacy-direct")
    run_id = str(
        pg_admin.execute(
            "SELECT run_id FROM approval_requests WHERE id=%s", (approval_id,)
        ).fetchone()["run_id"]
    )
    staged = SimpleNamespace(
        approval_id=approval_id,
        run_id=run_id,
        payload_ref="payload:legacy",
        actor=_actor(tenant_id),
        scope=_scope(tenant_id),
    )
    receipt = _enqueue(app_conn_factory, staged)
    approved = _snapshot(app_conn_factory, staged)
    assert approved["approval"]["status"] == "approved" and approved["run"]["status"] == "created"
    assert len(approved["outbox"]) == 1 and str(approved["outbox"][0]["id"]) == receipt
    assert _enqueue(app_conn_factory, staged) == receipt
    assert _snapshot(app_conn_factory, staged) == approved


@pytest.mark.parametrize("adapter", ["processor", "outbox"])
def test_other_tenant_app_scope_cannot_read_or_change_contact_approval(
    pg_admin, app_conn_factory, seed_tenants, adapter
):
    staged = _stage(pg_admin, app_conn_factory, seed_tenants)
    before = _snapshot(app_conn_factory, staged)
    foreign_scope = _scope(seed_tenants["tenant_b"])
    foreign_actor = _actor(seed_tenants["tenant_b"])
    calls = []
    if adapter == "processor":
        with pytest.raises(ApprovalNotFound):
            PostgresApprovalProcessor(app_conn_factory).approve(
                staged.approval_id,
                foreign_scope,
                approver=foreign_actor,
                approval_guard=lambda *args: calls.append(args),
            )
    else:
        with pytest.raises(ApprovalNotApproved, match="not found"):
            OutboxService(app_conn_factory).approve_and_enqueue(
                approval_request_id=staged.approval_id,
                approver=foreign_actor,
                scope=foreign_scope,
                job_type="capability_act",
                payload_ref=staged.payload_ref,
                idempotency_key="foreign",
            )
    assert calls == [] and _snapshot(app_conn_factory, staged) == before
