from __future__ import annotations

import hashlib
import json
from uuid import uuid4

import pytest
from psycopg import IntegrityError
from src.application.use_cases.product_actions import ProductAction, ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.kernel.approval_reader import (
    ApprovalNotFound,
    ApprovalStateConflict,
    PostgresApprovalStager,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration]

_PROPOSER = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
_APPROVER = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
_OTHER_PROPOSER = "cccccccc-cccc-cccc-cccc-cccccccccccc"
_OTHER_APPROVER = "dddddddd-dddd-dddd-dddd-dddddddddddd"
_STORE_A2 = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
_HQ = "ffffffff-ffff-ffff-ffff-ffffffffffff"
_MANAGER = "99999999-9999-9999-9999-999999999999"
_MULTI_OWNER = "88888888-8888-8888-8888-888888888888"


@pytest.fixture(autouse=True)
def _active_product_memberships(seed_tenants, pg_admin):
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
        (_STORE_A2, DB_TENANT_A),
    )
    rows = (
        (DB_TENANT_A, DB_STORE_A, _PROPOSER),
        (DB_TENANT_A, DB_STORE_A, _APPROVER),
        (DB_TENANT_A, _STORE_A2, _OTHER_PROPOSER),
        (DB_TENANT_A, _STORE_A2, _OTHER_APPROVER),
        (DB_TENANT_B, DB_STORE_B, _PROPOSER),
        (DB_TENANT_B, DB_STORE_B, _APPROVER),
    )
    for tenant_id, store_id, actor_id in rows:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'owner','active')",
            (str(uuid4()), tenant_id, actor_id, store_id),
        )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,NULL,'hq_admin','active')",
        (str(uuid4()), DB_TENANT_A, _HQ),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'store_manager','active')",
        (str(uuid4()), DB_TENANT_A, _MANAGER, DB_STORE_A),
    )
    for store_id in (DB_STORE_A, _STORE_A2):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'owner','active')",
            (str(uuid4()), DB_TENANT_A, _MULTI_OWNER, store_id),
        )


def _identity(tenant_id: str, actor_id: str) -> ProductIdentity:
    if tenant_id == DB_TENANT_B:
        store_id = DB_STORE_B
    elif actor_id in {_OTHER_PROPOSER, _OTHER_APPROVER}:
        store_id = _STORE_A2
    else:
        store_id = DB_STORE_A
    return ProductIdentity(tenant_id, actor_id, "owner", store_id)


def _hq_identity() -> ProductIdentity:
    return ProductIdentity(DB_TENANT_A, _HQ, "hq_admin")


def _manager_identity() -> ProductIdentity:
    return ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A)


def _stage(service: PostgresProductApprovalService, tenant_id: str, idem: str):
    return service.stage(
        _identity(tenant_id, _PROPOSER),
        ProductAction("orders", "발주 승인", idem),
    )


def _stage_runtime_approval(
    pg_admin,
    app_conn_factory,
    *,
    tenant_id: str = DB_TENANT_A,
    store_id: str | None = DB_STORE_A,
    required_role: str = "store_mgr",
) -> tuple[str, str]:
    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status,capability) "
        "VALUES (%s,%s,%s,0,'waiting_approval','mon03')",
        (run_id, tenant_id, store_id),
    )
    approval_id = PostgresApprovalStager(app_conn_factory)(
        run_id,
        GucTenantScope(tenant_id),
        {
            "tier": "R2",
            "tool_name": "grant_apply",
            "preview_ref": f"preview:{run_id}",
            "payload_ref": f"payload:{run_id}",
            "outbox_idempotency_key": f"act:{run_id}",
            "job_type": "capability_act",
            "required_approval_role": required_role,
            "requester_actor_id": _PROPOSER,
            "auth_type": "on_behalf_of",
            "caller_actor_id": _PROPOSER,
            "tool_call_id": str(uuid4()),
            "store_id": store_id or "",
        },
    )
    return run_id, approval_id


def _counts(pg_admin) -> dict[str, int]:
    return {
        table: pg_admin.execute(f"SELECT count(*) FROM {table}").fetchone()["count"]
        for table in ("graph_runs", "approval_requests", "outbox")
    }


def test_product_proposal_replay_is_visible_with_preview_and_creates_no_runtime_rows(
    seed_tenants, app_conn_factory, pg_admin
):
    tenant_id = seed_tenants["tenant_a"]
    service = PostgresProductApprovalService(app_conn_factory)

    first = _stage(service, tenant_id, "proposal:bridge")
    second = _stage(service, tenant_id, "proposal:bridge")
    queue = service.list_pending(_identity(tenant_id, _APPROVER))

    assert first.status == second.status == "proposal_pending"
    assert first.record["id"] == second.record["id"]
    assert len(queue) == 1
    item = queue[0]
    assert item["id"] == f"proposal:{first.record['id']}"
    assert item["kind"] == "proposal"
    assert item["source"] == "product_proposal"
    assert item["action_preview"] == "발주 승인"
    assert len(item["preview_hash"]) == 64
    assert _counts(pg_admin) == {"graph_runs": 0, "approval_requests": 0, "outbox": 0}


def test_proposal_decision_is_cas_only_and_never_executes(seed_tenants, app_conn_factory, pg_admin):
    tenant_id = seed_tenants["tenant_a"]
    service = PostgresProductApprovalService(app_conn_factory)
    staged = _stage(service, tenant_id, "proposal:approve")
    item = service.list_pending(_identity(tenant_id, _APPROVER))[0]

    kind = service.decide(
        _identity(tenant_id, _APPROVER), item["id"], "approve", item["preview_hash"]
    )
    replay = _stage(service, tenant_id, "proposal:approve")

    row = pg_admin.execute(
        "SELECT status, decided_by, decided_at FROM pending_writes WHERE id=%s",
        (staged.record["id"],),
    ).fetchone()
    assert kind == "proposal"
    assert row["status"] == "approved"
    assert row["decided_by"] == _APPROVER
    assert row["decided_at"] is not None
    assert replay.status == "approved"
    assert service.list_pending(_identity(tenant_id, _APPROVER)) == []
    assert _counts(pg_admin) == {"graph_runs": 0, "approval_requests": 0, "outbox": 0}
    with pytest.raises(ApprovalStateConflict):
        service.decide(_identity(tenant_id, _APPROVER), item["id"], "approve", item["preview_hash"])


def test_low_risk_product_record_is_accepted_and_not_in_inbox(seed_tenants, app_conn_factory):
    tenant_id = seed_tenants["tenant_a"]
    service = PostgresProductApprovalService(app_conn_factory)
    result = service.stage(
        _identity(tenant_id, _PROPOSER), ProductAction("margin", "다시 계산", "margin:1")
    )

    assert result.status == "accepted"
    assert result.record["status"] == "accepted"
    assert service.list_pending(_identity(tenant_id, _APPROVER)) == []


def test_store_manager_can_review_non_effectful_proposal_for_own_store(
    seed_tenants, app_conn_factory
):
    service = PostgresProductApprovalService(app_conn_factory)
    service.stage(
        _manager_identity(),
        ProductAction("schedule", "근무표 변경", "proposal:manager"),
    )
    item = service.list_pending(_manager_identity())[0]
    assert item["store_id"] == DB_STORE_A
    assert item["store_name"] == "A1"
    assert (
        service.decide(_manager_identity(), item["id"], "approve", item["preview_hash"])
        == "proposal"
    )


def test_multi_store_owner_can_select_active_store_and_preview_freezes_it(
    seed_tenants, app_conn_factory
):
    service = PostgresProductApprovalService(app_conn_factory)
    jwt_default = ProductIdentity(DB_TENANT_A, _MULTI_OWNER, "owner", DB_STORE_A)
    assert service.list_stores(jwt_default) == [
        {"id": DB_STORE_A, "name": "A1"},
        {"id": _STORE_A2, "name": "A2"},
    ]

    selected = ProductIdentity(DB_TENANT_A, _MULTI_OWNER, "owner", _STORE_A2)
    staged = service.stage(
        selected,
        ProductAction("orders", "A2 발주 승인", "proposal:multi-store"),
    )
    assert str(staged.record["store_id"]) == _STORE_A2
    assert staged.record["diff"]["store_id"] == _STORE_A2
    assert service.list_pending(selected)[0]["store_id"] == _STORE_A2

    with pytest.raises(InvalidValue):
        service.stage(
            jwt_default,
            ProductAction("orders", "A2 발주 승인", "proposal:multi-store"),
        )
    with pytest.raises(PermissionDenied):
        service.stage(
            ProductIdentity(DB_TENANT_A, _MULTI_OWNER, "owner", DB_STORE_B),
            ProductAction("orders", "외부 매장 발주", "proposal:foreign-store"),
        )


def test_proposal_rejects_reused_key_and_hash_drift_but_allows_solo_owner_review(
    seed_tenants, app_conn_factory
):
    tenant_id = seed_tenants["tenant_a"]
    service = PostgresProductApprovalService(app_conn_factory)
    _stage(service, tenant_id, "proposal:guard")
    item = service.list_pending(_identity(tenant_id, _APPROVER))[0]

    with pytest.raises(InvalidValue):
        service.stage(
            _identity(tenant_id, _PROPOSER),
            ProductAction("campaigns", "캠페인 승인", "proposal:guard"),
        )
    with pytest.raises(ApprovalStateConflict):
        service.decide(_identity(tenant_id, _APPROVER), item["id"], "approve", "0" * 64)
    assert (
        service.decide(_identity(tenant_id, _PROPOSER), item["id"], "reject", item["preview_hash"])
        == "proposal"
    )


def test_proposal_replay_rejects_physical_store_different_from_frozen_preview(
    seed_tenants, app_conn_factory, pg_admin
):
    preview = {
        "store_id": DB_STORE_A,
        "surface": "orders",
        "action": "발주 승인",
        "risk_tier": "R3",
        "external_effect": False,
    }
    canonical = json.dumps(preview, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    pg_admin.execute(
        "INSERT INTO pending_writes(id,tenant_id,store_id,kind,target,diff,proposer,"
        "rationale,status,actor_id,risk_tier,idempotency_key,preview_hash) VALUES "
        "(%s,%s,%s,'product_proposal','orders',%s::jsonb,%s,'corrupt fixture',"
        "'pending',%s,'R3','proposal:store-drift',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            _STORE_A2,
            json.dumps(preview),
            _PROPOSER,
            _PROPOSER,
            hashlib.sha256(canonical.encode()).hexdigest(),
        ),
    )
    service = PostgresProductApprovalService(app_conn_factory)
    with pytest.raises(InvalidValue):
        _stage(service, DB_TENANT_A, "proposal:store-drift")


def test_proposal_preview_and_terminal_decision_are_database_immutable(
    seed_tenants, app_conn_factory, pg_admin
):
    tenant_id = seed_tenants["tenant_a"]
    service = PostgresProductApprovalService(app_conn_factory)
    staged = _stage(service, tenant_id, "proposal:immutable")
    item = service.list_pending(_identity(tenant_id, _APPROVER))[0]

    with pytest.raises(IntegrityError):
        pg_admin.execute(
            "UPDATE pending_writes SET diff='{}'::jsonb WHERE id=%s", (staged.record["id"],)
        )
    service.decide(_identity(tenant_id, _APPROVER), item["id"], "reject", item["preview_hash"])
    with pytest.raises(IntegrityError):
        pg_admin.execute(
            "UPDATE pending_writes SET decided_by=%s WHERE id=%s",
            (_PROPOSER, staged.record["id"]),
        )
    with pytest.raises(IntegrityError):
        pg_admin.execute(
            "INSERT INTO pending_writes(id,tenant_id,kind,target,diff,proposer,status,"
            "actor_id,risk_tier,idempotency_key,preview_hash,decided_by,decided_at) "
            "VALUES (%s,%s,'product_proposal','orders','{}',%s,'approved',%s,'R3',%s,%s,%s,now())",
            (
                str(uuid4()),
                tenant_id,
                _PROPOSER,
                _PROPOSER,
                "proposal:forged",
                "d" * 64,
                _APPROVER,
            ),
        )
    generic_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO pending_writes(id,tenant_id,kind,status) VALUES (%s,%s,'other','staged')",
        (generic_id, tenant_id),
    )
    with pytest.raises(IntegrityError):
        pg_admin.execute(
            "UPDATE pending_writes SET kind='product_proposal',status='approved' WHERE id=%s",
            (generic_id,),
        )


def test_proposal_inbox_and_decision_are_cross_tenant_isolated(seed_tenants, app_conn_factory):
    service = PostgresProductApprovalService(app_conn_factory)
    _stage(service, seed_tenants["tenant_a"], "proposal:tenant")
    item = service.list_pending(_identity(seed_tenants["tenant_a"], _APPROVER))[0]

    assert service.list_pending(_identity(seed_tenants["tenant_b"], _APPROVER)) == []
    with pytest.raises(ApprovalNotFound):
        service.decide(
            _identity(seed_tenants["tenant_b"], _APPROVER),
            item["id"],
            "approve",
            item["preview_hash"],
        )


def test_owner_inbox_and_decision_are_cross_store_isolated(seed_tenants, app_conn_factory):
    tenant_id = seed_tenants["tenant_a"]
    service = PostgresProductApprovalService(app_conn_factory)
    _stage(service, tenant_id, "proposal:store-a")
    service.stage(
        _identity(tenant_id, _OTHER_PROPOSER),
        ProductAction("orders", "A2 발주 승인", "proposal:store-a2"),
    )

    store_a_items = service.list_pending(_identity(tenant_id, _APPROVER))
    store_a2_items = service.list_pending(_identity(tenant_id, _OTHER_APPROVER))
    assert [item["store_id"] for item in store_a_items] == [DB_STORE_A]
    assert [item["store_id"] for item in store_a2_items] == [_STORE_A2]
    with pytest.raises(PermissionDenied):
        service.decide(
            _identity(tenant_id, _APPROVER),
            store_a2_items[0]["id"],
            "approve",
            store_a2_items[0]["preview_hash"],
        )


@pytest.mark.parametrize(
    "item_id",
    ["", "proposal", "unknown:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "proposal:not-a-uuid"],
)
def test_malformed_inbox_namespace_is_rejected(seed_tenants, app_conn_factory, item_id: str):
    service = PostgresProductApprovalService(app_conn_factory)
    with pytest.raises(InvalidValue):
        service.decide(_identity(seed_tenants["tenant_a"], _APPROVER), item_id, "approve", "a" * 64)


def test_runtime_approval_inbox_resumes_run_with_one_pinned_outbox(
    seed_tenants, app_conn_factory, pg_admin
):
    run_id, approval_id = _stage_runtime_approval(pg_admin, app_conn_factory)
    service = PostgresProductApprovalService(app_conn_factory)

    item = service.list_pending(_identity(DB_TENANT_A, _APPROVER))[0]
    assert item["id"] == f"approval:{approval_id}"
    assert item["kind"] == "run"
    assert item["source"] == "runtime_approval"
    assert item["store_id"] == DB_STORE_A
    assert item["preview_ref"] == f"preview:{run_id}"
    with pytest.raises(IntegrityError):
        pg_admin.execute(
            "UPDATE approval_requests SET preview_hash=%s WHERE id=%s",
            ("e" * 64, approval_id),
        )
    with pytest.raises(IntegrityError):
        pg_admin.execute("UPDATE graph_runs SET store_id=%s WHERE run_id=%s", (_STORE_A2, run_id))

    assert (
        service.decide(
            _identity(DB_TENANT_A, _APPROVER),
            item["id"],
            "approve",
            item["preview_hash"],
        )
        == "run"
    )
    assert (
        pg_admin.execute("SELECT status FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()[
            "status"
        ]
        == "resuming"
    )
    assert (
        pg_admin.execute(
            "SELECT status FROM approval_requests WHERE id=%s", (approval_id,)
        ).fetchone()["status"]
        == "approved"
    )
    outbox = pg_admin.execute(
        "SELECT approval_request_id, status, payload_ref FROM outbox WHERE approval_request_id=%s",
        (approval_id,),
    ).fetchone()
    assert str(outbox["approval_request_id"]) == approval_id
    assert outbox["status"] == "pending"
    assert outbox["payload_ref"] == f"payload:{run_id}"


def test_tenant_wide_runtime_approval_is_visible_only_to_tenant_scope_reviewer(
    seed_tenants, app_conn_factory, pg_admin
):
    run_id, approval_id = _stage_runtime_approval(
        pg_admin,
        app_conn_factory,
        store_id=None,
        required_role="tenant",
    )
    service = PostgresProductApprovalService(app_conn_factory)

    assert service.list_pending(_identity(DB_TENANT_A, _APPROVER)) == []
    item = service.list_pending(_hq_identity())[0]
    assert item["id"] == f"approval:{approval_id}"
    assert service.decide(_hq_identity(), item["id"], "reject", item["preview_hash"]) == "run"
    assert (
        pg_admin.execute("SELECT status FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()[
            "status"
        ]
        == "approval_rejected"
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (approval_id,)
        ).fetchone()["count"]
        == 0
    )


def test_store_manager_cannot_elevate_to_tenant_runtime_approver(
    seed_tenants, app_conn_factory, pg_admin
):
    run_id, approval_id = _stage_runtime_approval(
        pg_admin,
        app_conn_factory,
        required_role="tenant",
    )
    service = PostgresProductApprovalService(app_conn_factory)

    assert service.list_pending(_manager_identity()) == []
    with pytest.raises(PermissionDenied):
        service.decide(_manager_identity(), f"approval:{approval_id}", "approve", "a" * 64)
    assert (
        pg_admin.execute(
            "SELECT status FROM approval_requests WHERE id=%s", (approval_id,)
        ).fetchone()["status"]
        == "pending"
    )
    assert (
        pg_admin.execute("SELECT status FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()[
            "status"
        ]
        == "waiting_approval"
    )


def test_legacy_runtime_approval_without_frozen_envelope_is_hidden_and_unapprovable(
    seed_tenants, app_conn_factory, pg_admin
):
    run_id, approval_id = str(uuid4()), str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status) "
        "VALUES (%s,%s,%s,0,'waiting_approval')",
        (run_id, DB_TENANT_A, DB_STORE_A),
    )
    pg_admin.execute(
        "INSERT INTO approval_requests(id,tenant_id,store_id,run_id,tool_call_id,"
        "requester_actor_id,required_role,action_risk_tier,target_kind,target_id,"
        "action_hash,preview_hash,idempotency_key,status) VALUES "
        "(%s,%s,%s,%s,%s,%s,'tenant','R2','x',%s,%s,%s,%s,'pending')",
        (
            approval_id,
            DB_TENANT_A,
            DB_STORE_A,
            run_id,
            str(uuid4()),
            _PROPOSER,
            run_id,
            "a" * 64,
            "b" * 64,
            f"approve:{run_id}",
        ),
    )
    service = PostgresProductApprovalService(app_conn_factory)
    assert service.list_pending(_hq_identity()) == []
    with pytest.raises(ApprovalStateConflict):
        service.decide(_hq_identity(), f"approval:{approval_id}", "approve", "b" * 64)
