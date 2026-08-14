import pytest
from psycopg.errors import CheckViolation, UniqueViolation
from src.domain.entities.core import Actor
from src.infrastructure.kernel.approval_reader import (
    ApprovalStateConflict,
    PostgresApprovalProcessor,
    PostgresApprovalStager,
)
from src.infrastructure.outbox.worker import ApprovalNotApproved
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]


def _actor(tenant_id: str, role: str = "tenant") -> Actor:
    return Actor(id=tenant_id, role=role, tenant_id=tenant_id)


def _park_runtime_approval(pg_admin, conn_factory, scope, seed_tenants):
    """A staged R3 action with the immutable preview/payload envelope."""
    import uuid

    run_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, store_id, run_version, status) "
        "VALUES (%s, %s, %s, 0, 'waiting_approval')",
        (run_id, scope.tenant_id, seed_tenants["store_a"]),
    )
    payload_ref = f"payload:{run_id}"
    approval_id = PostgresApprovalStager(conn_factory)(
        run_id,
        scope,
        {
            "tool_name": "notify_send",
            "category": "notify",
            "tier": "R3",
            "idempotency_key": f"tool:{run_id}",
            "outbox_idempotency_key": f"act:{run_id}",
            "job_type": "capability_act",
            "payload_ref": payload_ref,
            "preview_ref": f"preview:{run_id}",
            "requester_actor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "auth_type": "platform_service_account",
            "caller_actor_id": "",
            "store_id": seed_tenants["store_a"],
            "tool_call_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"tool:{run_id}")),
        },
    )
    return approval_id, run_id, payload_ref


def test_rejected_approval_cannot_enqueue(seed_tenants, make_approval, outbox_service, pg_admin):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-rej")
    pg_admin.execute("UPDATE approval_requests SET status='rejected' WHERE id=%s", (appr,))

    with pytest.raises(ApprovalNotApproved):
        outbox_service.approve_and_enqueue(
            approval_request_id=appr,
            approver=_actor(seed_tenants["tenant_a"]),
            job_type="notify",
            payload_ref="p",
            idempotency_key="idem-rej",
            scope=scope,
        )

    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (appr,)
    ).fetchone()
    assert row["count"] == 0


def test_approve_and_outbox_enqueue_are_one_transaction(
    seed_tenants, make_approval, outbox_service
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-1")

    outbox_id = outbox_service.approve_and_enqueue(
        approval_request_id=appr,
        approver=_actor(seed_tenants["tenant_a"]),
        job_type="notify",
        payload_ref="p:1",
        idempotency_key="idem-1",
        scope=scope,
    )

    assert outbox_service.status_of(outbox_id, scope) == "pending"


def test_wrong_role_cannot_approve_and_enqueue(
    seed_tenants, make_approval, outbox_service, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-role")

    with pytest.raises(ApprovalNotApproved):
        outbox_service.approve_and_enqueue(
            approval_request_id=appr,
            approver=_actor(seed_tenants["tenant_a"], role="staff"),
            job_type="notify",
            payload_ref="p",
            idempotency_key="idem-role",
            scope=scope,
        )

    approval = pg_admin.execute(
        "SELECT status, decided_by FROM approval_requests WHERE id=%s", (appr,)
    ).fetchone()
    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (appr,)
    ).fetchone()
    assert approval["status"] == "pending"
    assert approval["decided_by"] is None
    assert row["count"] == 0


def test_wrong_tenant_cannot_approve_and_enqueue(
    seed_tenants, make_approval, outbox_service, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-tenant")

    with pytest.raises(ApprovalNotApproved):
        outbox_service.approve_and_enqueue(
            approval_request_id=appr,
            approver=_actor(seed_tenants["tenant_b"]),
            job_type="notify",
            payload_ref="p",
            idempotency_key="idem-tenant",
            scope=scope,
        )

    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (appr,)
    ).fetchone()
    assert row["count"] == 0


def test_duplicate_resume_cannot_enqueue_second_job(
    seed_tenants, make_approval, outbox_service, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    approver = _actor(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-2")

    id1 = outbox_service.approve_and_enqueue(
        approval_request_id=appr,
        approver=approver,
        job_type="notify",
        payload_ref="p",
        idempotency_key="idem-2",
        scope=scope,
    )
    id2 = outbox_service.approve_and_enqueue(
        approval_request_id=appr,
        approver=approver,
        job_type="notify",
        payload_ref="p",
        idempotency_key="idem-2",
        scope=scope,
    )

    assert id1 == id2
    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (appr,)
    ).fetchone()
    assert row["count"] == 1


def test_idempotency_key_unique_per_tenant(seed_tenants, outbox_service):
    scope_a = GucTenantScope(seed_tenants["tenant_a"])
    scope_b = GucTenantScope(seed_tenants["tenant_b"])

    first = outbox_service.enqueue(
        idempotency_key="k", job_type="notify", payload_ref="p", scope=scope_a
    )
    dup = outbox_service.enqueue(
        idempotency_key="k", job_type="notify", payload_ref="p", scope=scope_a
    )
    other = outbox_service.enqueue(
        idempotency_key="k", job_type="notify", payload_ref="p", scope=scope_b
    )

    assert first is not None and dup is None
    assert other is not None


def test_runtime_approval_atomically_binds_outbox_to_frozen_payload(
    seed_tenants, pg_admin, app_conn_factory, outbox_service
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    approval_id, run_id, payload_ref = _park_runtime_approval(
        pg_admin, app_conn_factory, scope, seed_tenants
    )

    PostgresApprovalProcessor(app_conn_factory).approve(
        approval_id, scope, approver=_actor(seed_tenants["tenant_a"])
    )

    row = pg_admin.execute(
        "SELECT a.status AS approval_status, a.preview_ref, a.payload_ref AS approval_payload_ref, "
        "a.payload_hash, a.outbox_idempotency_key, a.outbox_job_type, "
        "g.status AS run_status, o.approval_request_id, o.idempotency_key, o.job_type, "
        "o.payload_ref AS outbox_payload_ref "
        "FROM approval_requests a "
        "JOIN graph_runs g ON g.run_id = a.run_id "
        "JOIN outbox o ON o.approval_request_id = a.id "
        "WHERE a.id = %s",
        (approval_id,),
    ).fetchone()

    assert row["approval_status"] == "approved"
    assert row["run_status"] == "resuming"
    assert row["preview_ref"] == f"preview:{run_id}"
    assert row["approval_payload_ref"] == row["outbox_payload_ref"] == payload_ref
    assert len(row["payload_hash"]) == 64
    assert str(row["approval_request_id"]) == approval_id
    assert row["idempotency_key"] == row["outbox_idempotency_key"] == f"act:{run_id}"
    assert row["job_type"] == row["outbox_job_type"] == "capability_act"
    assert outbox_service.dispatch(scope, lambda _ref: "must-not-dispatch") == 0
    with pytest.raises(CheckViolation, match="outbox envelope is immutable"):
        pg_admin.execute(
            "UPDATE outbox SET payload_ref = 'payload:tampered' WHERE approval_request_id = %s",
            (approval_id,),
        )

    with pytest.raises(ApprovalStateConflict):
        PostgresApprovalProcessor(app_conn_factory).approve(
            approval_id, scope, approver=_actor(seed_tenants["tenant_a"])
        )
    count = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id = %s", (approval_id,)
    ).fetchone()["count"]
    assert count == 1


def test_runtime_approval_rolls_back_when_bound_outbox_cannot_enqueue(
    seed_tenants, pg_admin, app_conn_factory, outbox_service
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    approval_id, run_id, _payload_ref = _park_runtime_approval(
        pg_admin, app_conn_factory, scope, seed_tenants
    )
    outbox_service.enqueue(
        idempotency_key=f"act:{run_id}",
        job_type="other",
        payload_ref="payload:conflict",
        scope=scope,
    )

    with pytest.raises(UniqueViolation):
        PostgresApprovalProcessor(app_conn_factory).approve(
            approval_id, scope, approver=_actor(seed_tenants["tenant_a"])
        )

    approval = pg_admin.execute(
        "SELECT status FROM approval_requests WHERE id = %s", (approval_id,)
    ).fetchone()
    run = pg_admin.execute("SELECT status FROM graph_runs WHERE run_id = %s", (run_id,)).fetchone()
    assert approval["status"] == "pending"
    assert run["status"] == "waiting_approval"


def test_runtime_reject_is_atomic_and_never_enqueues_bound_outbox(
    seed_tenants, pg_admin, app_conn_factory
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    approval_id, run_id, _payload_ref = _park_runtime_approval(
        pg_admin, app_conn_factory, scope, seed_tenants
    )

    PostgresApprovalProcessor(app_conn_factory).reject(
        approval_id, scope, approver=_actor(seed_tenants["tenant_a"])
    )

    approval = pg_admin.execute(
        "SELECT status FROM approval_requests WHERE id = %s", (approval_id,)
    ).fetchone()
    run = pg_admin.execute("SELECT status FROM graph_runs WHERE run_id = %s", (run_id,)).fetchone()
    count = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id = %s", (approval_id,)
    ).fetchone()["count"]
    assert approval["status"] == "rejected"
    assert run["status"] == "approval_rejected"
    assert count == 0


# ─────────────────────────────────────────────────────────────────────────────
# C1 — 승인된 payload와 enqueue되는 payload는 **같아야** 한다 (PLAN_45 Phase 3.4)
#
# `approve_and_enqueue`는 job_type·payload_ref·idempotency_key를 **호출자에게서** 받는다.
# 즉 승인 요청 X를 승인하면서 payload Y를 enqueue할 수 있다. frozen payload 해시는 승인
# **요청**을 고정할 뿐, enqueue되는 내용까지 묶지는 못한다 — 그 사이가 열려 있다.
#
# 도너 executor_seam은 승인 행에 outbox_job_type·outbox_idempotency_key·payload_ref를
# 이미 저장한다(스키마가 그러라고 만들어졌다). 그 값으로만 enqueue하면 틈이 닫힌다.
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.security
def test_enqueue_is_bound_to_the_approved_rows_own_payload(
    seed_tenants, pg_admin, app_conn_factory
):
    """🔒 승인 행에 적힌 payload로만 enqueue된다 — 호출자가 바꿔치기할 수 없다."""
    from psycopg.rows import dict_row
    from src.infrastructure.outbox.worker import OutboxService

    scope = GucTenantScope(seed_tenants["tenant_a"])
    approval_id, _run_id, approved_payload_ref = _park_runtime_approval(
        pg_admin, app_conn_factory, scope, seed_tenants
    )

    outbox_id = OutboxService(app_conn_factory).approve_and_enqueue_stored(
        approval_request_id=approval_id,
        approver=_actor(seed_tenants["tenant_a"]),
        scope=scope,
    )

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT payload_ref, job_type, idempotency_key FROM outbox WHERE id=%s",
                (outbox_id,),
            )
            row = cur.fetchone()
            cur.execute(
                "SELECT payload_ref, outbox_job_type, outbox_idempotency_key "
                "FROM approval_requests WHERE id=%s",
                (approval_id,),
            )
            approved = cur.fetchone()

    # enqueue된 것이 승인된 것과 글자 단위로 같다.
    assert row["payload_ref"] == approved["payload_ref"] == approved_payload_ref
    assert row["job_type"] == approved["outbox_job_type"]
    assert row["idempotency_key"] == approved["outbox_idempotency_key"]


@pytest.mark.security
def test_stored_enqueue_refuses_an_unapproved_request(seed_tenants, pg_admin, app_conn_factory):
    """🔒 거부된 승인은 enqueue되지 않는다 — 미승인 side-effect 차단."""
    from src.infrastructure.outbox.worker import ApprovalNotApproved, OutboxService

    scope = GucTenantScope(seed_tenants["tenant_a"])
    approval_id, _run_id, _payload_ref = _park_runtime_approval(
        pg_admin, app_conn_factory, scope, seed_tenants
    )
    PostgresApprovalProcessor(app_conn_factory).reject(
        approval_id, scope, approver=_actor(seed_tenants["tenant_a"])
    )

    with pytest.raises(ApprovalNotApproved):
        OutboxService(app_conn_factory).approve_and_enqueue_stored(
            approval_request_id=approval_id,
            approver=_actor(seed_tenants["tenant_a"]),
            scope=scope,
        )


@pytest.mark.security
def test_an_approval_without_an_execution_envelope_is_not_enqueued(
    seed_tenants, pg_admin, app_conn_factory
):
    """🔒 실행 봉투가 없는 승인은 enqueue하지 않는다.

    `payload_ref`·`outbox_job_type`·`outbox_idempotency_key`는 **nullable**이다(실측) —
    outbox와 무관한 승인도 존재할 수 있다. 그런 행을 만나면 무엇을 실행할지 모르는 채
    빈 job을 만들지 말고 거부해야 한다.
    """
    import uuid

    from src.infrastructure.outbox.worker import ApprovalNotApproved, OutboxService

    scope = GucTenantScope(seed_tenants["tenant_a"])
    approval_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, store_id, run_version, status) "
        "VALUES (%s, %s, %s, 0, 'waiting_approval')",
        (run_id, seed_tenants["tenant_a"], seed_tenants["store_a"]),
    )
    pg_admin.execute(
        "INSERT INTO approval_requests(id, tenant_id, store_id, run_id, tool_call_id, "
        "requester_actor_id, required_role, action_risk_tier, target_kind, target_id, "
        "action_hash, preview_hash, idempotency_key, status) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'tenant', 'R3', 'agent', 'x', 'h', 'p', %s, 'pending')",
        (
            approval_id,
            seed_tenants["tenant_a"],
            seed_tenants["store_a"],
            run_id,
            str(uuid.uuid4()),
            "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            f"bare:{approval_id}",
        ),
    )

    with pytest.raises(ApprovalNotApproved, match="execution envelope"):
        OutboxService(app_conn_factory).approve_and_enqueue_stored(
            approval_request_id=approval_id,
            approver=_actor(seed_tenants["tenant_a"]),
            scope=scope,
        )

    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (approval_id,)
    ).fetchone()
    assert row["count"] == 0  # 빈 job이 생기지 않았다
