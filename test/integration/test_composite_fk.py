"""타 테넌트 store_id로 row 삽입 시 (tenant_id, store_id) 복합 FK 거부.

PLAN: PLAN_01 Phase 2 · SPEC §7.1 · 진단 #10
GREEN: 로컬 Postgres(Docker). DB 미가용 시 conftest pg_migrated가 skip.
"""

import uuid

import pytest

pytestmark = [pytest.mark.integration]


def test_composite_fk_rejects_foreign_store(seed_tenants, pg_admin):
    # tenant=A 인데 store=B의 store_id를 참조 → (tenant_id, store_id) 복합 FK 위반.
    # superuser(RLS 우회)로 시도해도 FK는 DB 레벨에서 강제됨을 확인.
    with pytest.raises(Exception) as exc:
        pg_admin.execute(
            "INSERT INTO sales(id, tenant_id, store_id, amount) VALUES (%s, %s, %s, 9)",
            (str(uuid.uuid4()), seed_tenants["tenant_a"], seed_tenants["store_b"]),
        )
    assert "foreign key" in str(exc.value).lower()


def test_composite_fk_allows_matching_store(seed_tenants, pg_admin):
    # 같은 테넌트의 store_id는 허용.
    pg_admin.execute(
        "INSERT INTO sales(id, tenant_id, store_id, amount) VALUES (%s, %s, %s, 9)",
        (str(uuid.uuid4()), seed_tenants["tenant_a"], seed_tenants["store_a"]),
    )


def _insert_graph_run(pg_admin, tenant_id: str, run_id: str) -> None:
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) "
        "VALUES (%s, %s, 0, 'created')",
        (run_id, tenant_id),
    )


def _insert_approval(pg_admin, tenant_id: str, run_id: str) -> str:
    approval_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO approval_requests(id, tenant_id, run_id, tool_call_id, "
        "requester_actor_id, required_role, action_risk_tier, target_kind, target_id, "
        "action_hash, preview_hash, idempotency_key, status) "
        "VALUES (%s,%s,%s,%s,%s,'tenant','R3','tool','target','h','p',%s,'pending')",
        (approval_id, tenant_id, run_id, str(uuid.uuid4()), str(uuid.uuid4()), approval_id),
    )
    return approval_id


def test_runtime_fk_rejects_cross_tenant_checkpoint(seed_tenants, pg_admin):
    run_id = str(uuid.uuid4())
    _insert_graph_run(pg_admin, seed_tenants["tenant_a"], run_id)

    with pytest.raises(Exception) as exc:
        pg_admin.execute(
            "INSERT INTO graph_checkpoints(tenant_id, run_id, event_name) VALUES (%s, %s, 'x')",
            (seed_tenants["tenant_b"], run_id),
        )
    assert "foreign key" in str(exc.value).lower()


def test_runtime_fk_rejects_cross_tenant_approval_resume_outbox_driver(seed_tenants, pg_admin):
    run_a = str(uuid.uuid4())
    run_b = str(uuid.uuid4())
    _insert_graph_run(pg_admin, seed_tenants["tenant_a"], run_a)
    _insert_graph_run(pg_admin, seed_tenants["tenant_b"], run_b)
    approval_a = _insert_approval(pg_admin, seed_tenants["tenant_a"], run_a)

    with pytest.raises(Exception) as exc:
        _insert_approval(pg_admin, seed_tenants["tenant_b"], run_a)
    assert "foreign key" in str(exc.value).lower()

    with pytest.raises(Exception) as exc:
        pg_admin.execute(
            "INSERT INTO graph_resumes(id, tenant_id, run_id, approval_request_id, resume_nonce) "
            "VALUES (%s, %s, %s, %s, 'nonce')",
            (str(uuid.uuid4()), seed_tenants["tenant_b"], run_b, approval_a),
        )
    assert "foreign key" in str(exc.value).lower()

    with pytest.raises(Exception) as exc:
        pg_admin.execute(
            "INSERT INTO outbox(id, tenant_id, approval_request_id, idempotency_key, "
            "job_type, payload_ref, status) VALUES (%s,%s,%s,'idem','job','payload','pending')",
            (str(uuid.uuid4()), seed_tenants["tenant_b"], approval_a),
        )
    assert "foreign key" in str(exc.value).lower()

    outbox_a = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO outbox(id, tenant_id, approval_request_id, idempotency_key, "
        "job_type, payload_ref, status) VALUES (%s,%s,%s,'idem-a','job','payload','pending')",
        (outbox_a, seed_tenants["tenant_a"], approval_a),
    )
    with pytest.raises(Exception) as exc:
        pg_admin.execute(
            "INSERT INTO driver_calls(tenant_id, outbox_id, idempotency_key, status) "
            "VALUES (%s, %s, 'driver-b', 'ok')",
            (seed_tenants["tenant_b"], outbox_a),
        )
    assert "foreign key" in str(exc.value).lower()
