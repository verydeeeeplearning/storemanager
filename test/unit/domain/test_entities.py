"""Actor/PendingWrite/ApprovalRequest/AuditLog/AutonomyState 생성·불변식

PLAN: PLAN_01 Phase 1 · SPEC §2.2
수용 기준:
  - 5개 핵심 엔티티 생성 + 불변식
  - Actor.role ∈ Role enum
  - AutonomyState.level ∈ AutonomyLevel
"""

import dataclasses

import pytest
from src.domain.entities import (
    Actor,
    ApprovalRequest,
    AuditLog,
    AutonomyState,
    PendingWrite,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.value_objects import (
    AutonomyLevel,
    Role,
    StoreId,
    TenantId,
    WriteState,
)

_T = "11111111-1111-1111-1111-111111111111"
_S = "33333333-3333-3333-3333-333333333333"


def test_actor_role_must_be_in_enum():
    # 문자열 role 은 Role 로 강제 정규화되고, 미지의 role 은 InvalidValue 다(권한 부여 안 함).
    a = Actor(id="a1", role="staff", tenant_id=TenantId(_T))  # type: ignore[arg-type]
    assert a.role is Role.STAFF
    with pytest.raises(InvalidValue):
        Actor(id="a2", role="superadmin", tenant_id=TenantId(_T))  # type: ignore[arg-type]


def test_actor_is_runtime_principal():
    a = Actor(id="user-agent", role=Role.AGENT, tenant_id=TenantId(_T), store_scope=(StoreId(_S),))
    assert a.role is Role.AGENT
    assert a.store_scope == (StoreId(_S),)


def test_actor_is_frozen():
    a = Actor(id="a", role=Role.STAFF, tenant_id=TenantId(_T))
    with pytest.raises(dataclasses.FrozenInstanceError):
        a.role = Role.PLATFORM  # type: ignore[misc]


def test_pending_write_defaults_to_proposed():
    pw = PendingWrite(
        id="pw-1", kind="okf_patch", target="c:x", diff={"k": "v"}, proposer="user-agent"
    )
    assert pw.status is WriteState.PROPOSED


def test_approval_request_carries_risk_and_target():
    req = ApprovalRequest(
        id="req-1",
        pending_write_id="pw-1",
        requester_actor_id="user-agent",
        required_role=Role.TENANT,
        action_risk_tier=ActionRiskTier.R4,
        target_kind="okf",
        target_id="c:x",
    )
    assert req.action_risk_tier is ActionRiskTier.R4
    assert req.status is WriteState.STAGED


def test_audit_log_records_actor_action_target():
    log = AuditLog(
        id="a-1",
        actor_id="user-tenant",
        action="commit",
        target="pw-1",
        ts="2026-06-19T00:00:00Z",
        diff_ref="diff:1",
    )
    assert log.action == "commit"
    assert log.actor_id == "user-tenant"


def test_autonomy_state_level_is_enum():
    st = AutonomyState(
        id="as-1", tenant_id=TenantId(_T), capability="MON-01", level=AutonomyLevel.L1
    )
    assert st.level is AutonomyLevel.L1
    # 문자열 정규화
    st2 = AutonomyState(id="as-2", tenant_id=TenantId(_T), capability="PEO-01", level="L2")  # type: ignore[arg-type]
    assert st2.level is AutonomyLevel.L2
    with pytest.raises(InvalidValue):
        AutonomyState(id="as-3", tenant_id=TenantId(_T), capability="x", level="L9")  # type: ignore[arg-type]
