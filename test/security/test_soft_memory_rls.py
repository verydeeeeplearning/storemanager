from __future__ import annotations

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
    user_a, user_b = str(uuid4()), str(uuid4())
    pg_admin.execute(  # type: ignore[attr-defined]
        "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner'),(%s,%s,'owner')",
        (user_a, seed_tenants["tenant_a"], user_b, seed_tenants["tenant_b"]),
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
    approval_id, run_id = str(uuid4()), str(uuid4())
    value_digest = pg_admin.execute(  # type: ignore[attr-defined]
        "SELECT value_digest FROM agent_soft_memories WHERE id=%s",
        (proposed.memory_id,),
    ).fetchone()["value_digest"]
    pg_admin.execute(  # type: ignore[attr-defined]
        "INSERT INTO graph_runs(run_id,tenant_id,run_version,status) VALUES (%s,%s,0,'created')",
        (run_id, seed_tenants["tenant_a"]),
    )
    pg_admin.execute(  # type: ignore[attr-defined]
        "INSERT INTO approval_requests("
        "id,tenant_id,run_id,tool_call_id,requester_actor_id,required_role,"
        "action_risk_tier,target_kind,target_id,action_hash,preview_hash,"
        "idempotency_key,status,decided_at,decided_by) "
        "VALUES (%s,%s,%s,%s,%s,'owner','R2','soft_memory',%s,%s,%s,%s,"
        "'approved',now(),%s)",
        (
            approval_id,
            seed_tenants["tenant_a"],
            run_id,
            str(uuid4()),
            user_a,
            proposed.memory_id,
            value_digest,
            value_digest,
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
        GucTenantScope(seed_tenants["tenant_b"]).apply(conn)
        assert conn.execute("SELECT id FROM agent_soft_memories").fetchall() == []

    with app_conn_factory() as conn, conn.transaction():  # type: ignore[operator]
        GucTenantScope(seed_tenants["tenant_a"]).apply(conn)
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
