"""durable resume exactly-once — stage 멱등 + graph_resumes 단일소비 (PLAN_38 F-D-3, INV-2).

PostgresApprovalStager(승인행 멱등 생성)와 PostgresResumeNonceConsumer(graph_resumes UNIQUE)가
재구동·크래시를 가로질러 act가 정확히 1회만 일어나게 하는 백킹을 실 PG로 검증한다.
"""

import uuid

import pytest
from src.infrastructure.kernel.approval_reader import (
    ApprovalStateConflict,
    PostgresApprovalStager,
)
from src.infrastructure.kernel.run_state_store import (
    PostgresResumeNonceConsumer,
    PostgresRunStateStore,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_identity, make_policy

pytestmark = [pytest.mark.integration]


def _create(store, run_id, scope, *, store_id=None):
    return store.create(
        make_identity(
            tenant_id=scope.tenant_id,
            store_id=store_id,
            run_id=run_id,
            actor_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            actor_role="platform_service_account",
            auth_type="platform_service_account",
            caller_actor_id=None,
        ),
        make_policy(tenant_id=scope.tenant_id),
        scope,
    )


def _count_resumes(conn_factory, scope, run_id) -> int:
    with conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM graph_resumes WHERE run_id = %s", (run_id,))
            return int(cur.fetchone()[0])


def test_stage_idempotent_and_nonce_consumes_exactly_once(seed_tenants, app_conn_factory, pg_admin):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    stager = PostgresApprovalStager(app_conn_factory)
    store = PostgresRunStateStore(app_conn_factory)
    consumer = PostgresResumeNonceConsumer(store)
    run_id = str(uuid.uuid4())
    intent = {
        "tool_name": "propose_x",
        "category": "propose",
        "tier": "R2",
        "requester_actor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "auth_type": "platform_service_account",
        "caller_actor_id": "",
        "tool_call_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"tool:{run_id}")),
        "preview_ref": f"preview:{run_id}",
        "store_id": seed_tenants["store_a"],
    }
    _create(store, run_id, scope, store_id=seed_tenants["store_a"])
    assert store.load(run_id, scope).identity.store_id == seed_tenants["store_a"]

    aid1 = stager(run_id, scope, intent)
    aid2 = stager(run_id, scope, intent)
    assert aid1 == aid2  # 멱등 — 재구동/재시드에도 승인행 1개
    approval = pg_admin.execute(
        "SELECT store_id, requester_actor_id, tool_call_id, action_hash, preview_hash "
        "FROM approval_requests WHERE id=%s",
        (aid1,),
    ).fetchone()
    assert str(approval["requester_actor_id"]) == intent["requester_actor_id"]
    assert str(approval["store_id"]) == seed_tenants["store_a"]
    assert str(approval["tool_call_id"]) == intent["tool_call_id"]
    assert len(approval["action_hash"]) == len(approval["preview_hash"]) == 64
    with pytest.raises(ApprovalStateConflict):
        stager(run_id, scope, {**intent, "preview_ref": "preview:changed"})

    assert consumer(run_id, aid1, scope) is True  # 1차 소비 → act 진행
    assert consumer(run_id, aid1, scope) is False  # 2차 = 이미 소비 → act 우회(INV-2)
    assert _count_resumes(app_conn_factory, scope, run_id) == 1  # graph_resumes 정확히 1행


@pytest.mark.parametrize(
    "identity",
    [
        {
            "requester_actor_id": "",
            "auth_type": "platform_service_account",
            "caller_actor_id": "",
        },
        {
            "requester_actor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "auth_type": "on_behalf_of",
            "caller_actor_id": "",
        },
    ],
)
def test_stager_fails_closed_without_durable_requester(seed_tenants, app_conn_factory, identity):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = str(uuid.uuid4())
    _create(PostgresRunStateStore(app_conn_factory), run_id, scope)
    intent = {
        "tool_name": "propose_x",
        "tier": "R2",
        "tool_call_id": str(uuid.uuid4()),
        "preview_ref": f"preview:{run_id}",
        **identity,
    }
    with pytest.raises(ValueError):
        PostgresApprovalStager(app_conn_factory)(run_id, scope, intent)


def test_unstaged_tier_is_clamped_to_valid_approval_tier(seed_tenants, app_conn_factory):
    # interrupt-kind인데 tier가 R1(승인테이블 CHECK 위반)이면 R2로 클램프돼 INSERT 성공.
    scope = GucTenantScope(seed_tenants["tenant_a"])
    stager = PostgresApprovalStager(app_conn_factory)
    store = PostgresRunStateStore(app_conn_factory)
    run_id = str(uuid.uuid4())
    _create(store, run_id, scope)
    aid = stager(
        run_id,
        scope,
        {
            "tool_name": "propose_x",
            "tier": "R1",
            "requester_actor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "auth_type": "platform_service_account",
            "caller_actor_id": "",
            "tool_call_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"tool:{run_id}")),
            "preview_ref": f"preview:{run_id}",
        },
    )
    assert aid  # CHECK 위반 없이 생성됨


def test_stager_rejects_store_different_from_durable_run(seed_tenants, app_conn_factory):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = str(uuid.uuid4())
    _create(
        PostgresRunStateStore(app_conn_factory),
        run_id,
        scope,
        store_id=seed_tenants["store_a"],
    )
    intent = {
        "tool_name": "propose_x",
        "tier": "R2",
        "requester_actor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "auth_type": "platform_service_account",
        "caller_actor_id": "",
        "tool_call_id": str(uuid.uuid4()),
        "preview_ref": f"preview:{run_id}",
        "store_id": "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
    }
    with pytest.raises(ApprovalStateConflict, match="store"):
        PostgresApprovalStager(app_conn_factory)(run_id, scope, intent)
