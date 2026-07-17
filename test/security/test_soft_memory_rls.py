from __future__ import annotations

import hashlib
from uuid import uuid4

import psycopg
import pytest
from src.domain.services.soft_memory import MemoryCandidate, MemoryNamespace
from src.infrastructure.memory.postgres_store import PostgresSoftMemoryStore
from src.infrastructure.persistence.tenant_scope import GucTenantScope


def test_soft_memory_is_tenant_and_user_scoped_by_rls(
    pg_admin: object,
    app_conn_factory: object,
    seed_tenants: dict[str, str],
) -> None:
    user_a, user_b, same_tenant_user = str(uuid4()), str(uuid4()), str(uuid4())
    pg_admin.execute(  # type: ignore[attr-defined]
        "INSERT INTO users(id,tenant_id,role) VALUES "
        "(%s,%s,'owner'),(%s,%s,'owner'),(%s,%s,'owner')",
        (
            user_a,
            seed_tenants["tenant_a"],
            user_b,
            seed_tenants["tenant_b"],
            same_tenant_user,
            seed_tenants["tenant_a"],
        ),
    )
    pg_admin.execute(  # type: ignore[attr-defined]
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) VALUES "
        "(gen_random_uuid(),%s,%s,'owner','active'),"
        "(gen_random_uuid(),%s,%s,'owner','active'),"
        "(gen_random_uuid(),%s,%s,'owner','active')",
        (
            seed_tenants["tenant_a"],
            user_a,
            seed_tenants["tenant_b"],
            user_b,
            seed_tenants["tenant_a"],
            same_tenant_user,
        ),
    )
    consent_a = str(uuid4())
    pg_admin.execute(  # type: ignore[attr-defined]
        "INSERT INTO consent_records(id,tenant_id,subject_id,purpose,channel,status,version) "
        "VALUES (%s,%s,%s,'agent_soft_memory','agent','granted','v1')",
        (consent_a, seed_tenants["tenant_a"], user_a),
    )
    store = PostgresSoftMemoryStore(app_conn_factory)  # type: ignore[arg-type]
    ns_a = MemoryNamespace(seed_tenants["tenant_a"], user_a, "store-assistant")
    proposed = store.propose(
        ns_a,
        MemoryCandidate(
            kind="style",
            key="emoji_use",
            value="none",
            consent_ref=f"consent:{consent_a}",
            legal_basis="consent",
            provenance_ref="feedback:a",
            source_digest="b" * 64,
            confidence=1.0,
            ttl_days=30,
        ),
    )
    with app_conn_factory() as conn, conn.transaction():  # type: ignore[operator]
        GucTenantScope(seed_tenants["tenant_a"], user_a, "owner").apply(conn)
        missing_approval = str(uuid4())
        assert (
            conn.execute(
                "SELECT id FROM app.activate_soft_memory(%s,%s,%s,%s,%s,now(),%s,%s,%s)",
                (
                    seed_tenants["tenant_a"],
                    user_a,
                    "store-assistant",
                    proposed.memory_id,
                    proposed.version,
                    missing_approval,
                    f"approval:{missing_approval}",
                    str(uuid4()),
                ),
            ).fetchall()
            == []
        )
        assert (
            conn.execute(
                "SELECT status FROM agent_soft_memories WHERE id=%s", (proposed.memory_id,)
            ).fetchone()[0]
            == "proposed"
        )

    approval_id, run_id = str(uuid4()), str(uuid4())
    value_digest = pg_admin.execute(  # type: ignore[attr-defined]
        "SELECT value_digest FROM agent_soft_memories WHERE id=%s",
        (proposed.memory_id,),
    ).fetchone()["value_digest"]
    pg_admin.execute(  # type: ignore[attr-defined]
        "INSERT INTO graph_runs(run_id,tenant_id,run_version,status) VALUES (%s,%s,0,'created')",
        (run_id, seed_tenants["tenant_a"]),
    )
    payload_ref = f"memory:{proposed.memory_id}:activate:v1"
    pg_admin.execute(  # type: ignore[attr-defined]
        "INSERT INTO approval_requests("
        "id,tenant_id,run_id,tool_call_id,requester_actor_id,required_role,"
        "action_risk_tier,target_kind,target_id,action_hash,preview_hash,"
        "preview_ref,payload_ref,payload_hash,outbox_job_type,outbox_idempotency_key,"
        "idempotency_key,status,decided_at,decided_by) "
        "VALUES (%s,%s,%s,%s,%s,'subject','R2','soft_memory',%s,%s,%s,%s,%s,%s,"
        "'soft_memory_activate',%s,%s,'approved',now(),%s)",
        (
            approval_id,
            seed_tenants["tenant_a"],
            run_id,
            str(uuid4()),
            str(uuid4()),
            proposed.memory_id,
            value_digest,
            value_digest,
            f"memory-preview:{proposed.memory_id}:{value_digest}",
            payload_ref,
            hashlib.sha256(payload_ref.encode()).hexdigest(),
            f"soft-memory-activate:{proposed.memory_id}",
            f"soft-memory:{proposed.memory_id}",
            user_a,
        ),
    )
    store.approve(
        ns_a,
        proposed.memory_id,
        expected_version=proposed.version,
        approver_id=user_a,
        approval_ref=f"approval:{approval_id}",
    )

    assert (
        store.retrieve(MemoryNamespace(seed_tenants["tenant_b"], user_b, "store-assistant")) == ()
    )
    assert (
        store.export_user(
            MemoryNamespace(seed_tenants["tenant_a"], str(uuid4()), "store-assistant")
        )
        == ()
    )

    with app_conn_factory() as conn, conn.transaction():  # type: ignore[operator]
        GucTenantScope(seed_tenants["tenant_b"], user_b, "owner").apply(conn)
        assert conn.execute("SELECT id FROM agent_soft_memories").fetchall() == []

    with app_conn_factory() as conn, conn.transaction():  # type: ignore[operator]
        GucTenantScope(seed_tenants["tenant_a"], same_tenant_user, "owner").apply(conn)
        assert conn.execute("SELECT id FROM agent_soft_memories").fetchall() == []
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute(
                "UPDATE agent_soft_memories SET status='tombstoned',version=version+1 "
                "WHERE tenant_id=%s AND id=%s",
                (seed_tenants["tenant_a"], proposed.memory_id),
            )

    with app_conn_factory() as conn, conn.transaction():  # type: ignore[operator]
        GucTenantScope(seed_tenants["tenant_a"], user_a, "owner").apply(conn)
        assert len(conn.execute("SELECT id FROM agent_soft_memories").fetchall()) == 1
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute(
                "UPDATE agent_soft_memories SET provenance_ref='feedback:forged' "
                "WHERE tenant_id=%s AND id=%s",
                (seed_tenants["tenant_a"], proposed.memory_id),
            )
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute(
                "UPDATE agent_soft_memory_events SET details='{}'::jsonb "
                "WHERE tenant_id=%s AND memory_id=%s",
                (seed_tenants["tenant_a"], proposed.memory_id),
            )

        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute(
                "INSERT INTO agent_soft_memory_events("
                "id,tenant_id,user_id,memory_id,event_name,actor_id,event_ref) "
                "VALUES (gen_random_uuid(),%s,%s,%s,'deleted',%s,'memory:forged')",
                (
                    seed_tenants["tenant_a"],
                    user_a,
                    proposed.memory_id,
                    user_a,
                ),
            )
