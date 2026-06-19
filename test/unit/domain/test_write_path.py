"""proposed→staged→approved→committed / rejected 전이 규칙 + 승인 role 재검증

PLAN: PLAN_01 Phase 1 · SPEC §5.5
수용 기준:
  - 합법 전이만 허용, 불법 전이(committed→approved 등)는 IllegalTransition
  - 도메인 전이표가 test/fakes.WRITE_PATH_TRANSITIONS와 동치(parity)
  - 승인/거부는 admin role만(PermissionDenied), 제안자≠승인자 분리(SPEC §5.5.1)
"""
import pytest
from src.domain.entities import Actor, ApprovalRequest, PendingWrite
from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.value_objects import Role, TenantId, WriteState
from src.domain.value_objects.write_path import (
    WRITE_PATH_TRANSITIONS,
    can_transition,
    transition,
)

from test.fakes import WRITE_PATH_TRANSITIONS as FAKE_TRANSITIONS

_T = "11111111-1111-1111-1111-111111111111"


# ─────────────── 전이표 ───────────────
def test_legal_transitions():
    assert transition(WriteState.PROPOSED, WriteState.STAGED) is WriteState.STAGED
    assert transition(WriteState.STAGED, WriteState.APPROVED) is WriteState.APPROVED
    assert transition(WriteState.APPROVED, WriteState.COMMITTED) is WriteState.COMMITTED
    assert transition(WriteState.STAGED, WriteState.REJECTED) is WriteState.REJECTED


@pytest.mark.parametrize(
    "src_state,dst",
    [
        (WriteState.COMMITTED, WriteState.APPROVED),   # terminal 불변
        (WriteState.PROPOSED, WriteState.COMMITTED),   # 단계 건너뜀
        (WriteState.REJECTED, WriteState.STAGED),      # terminal 불변
        (WriteState.APPROVED, WriteState.REJECTED),    # approved 후 거부 불가
    ],
)
def test_illegal_transitions_raise(src_state, dst):
    assert not can_transition(src_state, dst)
    with pytest.raises(IllegalTransition):
        transition(src_state, dst)


def test_domain_transition_table_parity_with_fakes():
    """도메인 전이표 == 페이크 전이표 (문자열 키/값으로 비교)."""
    domain_as_str = {
        state.value: {t.value for t in targets}
        for state, targets in WRITE_PATH_TRANSITIONS.items()
    }
    assert domain_as_str == FAKE_TRANSITIONS


# ─────────────── PendingWrite 상태 진행 ───────────────
def test_pending_write_advances_through_legal_path():
    pw = PendingWrite(id="pw-1", kind="okf_patch", target="concept:x", diff={"a": 1},
                      proposer="user-agent")
    assert pw.status is WriteState.PROPOSED
    staged = pw.stage()
    assert staged.status is WriteState.STAGED
    assert pw.status is WriteState.PROPOSED        # 원본 불변(immutable)
    committed = staged.approve().commit()
    assert committed.status is WriteState.COMMITTED


def test_pending_write_illegal_jump_raises():
    pw = PendingWrite(id="pw-2", kind="okf_patch", target="t", diff={}, proposer="a")
    with pytest.raises(IllegalTransition):
        pw.commit()   # proposed -> committed 불가


# ─────────────── 승인 role 재검증 (SPEC §5.5.1) ───────────────
def _actor(role: str) -> Actor:
    return Actor(id=f"user-{role}", role=Role(role), tenant_id=TenantId(_T))


def test_staff_cannot_approve():
    req = ApprovalRequest(id="req-1", pending_write_id="pw-1",
                          requester_actor_id="user-agent", required_role=Role.TENANT,
                          action_risk_tier=ActionRiskTier.R3, target_kind="okf",
                          target_id="x")
    with pytest.raises(PermissionDenied):
        req.approve(_actor("staff"))


def test_admin_can_approve_and_audit_separates_proposer():
    req = ApprovalRequest(id="req-2", pending_write_id="pw-1",
                          requester_actor_id="user-agent", required_role=Role.TENANT,
                          action_risk_tier=ActionRiskTier.R3, target_kind="okf",
                          target_id="x")
    approved = req.approve(_actor("tenant"))
    assert approved.status is WriteState.APPROVED
    assert approved.approver_actor_id == "user-tenant"
    assert approved.approver_actor_id != approved.requester_actor_id  # 제안자≠승인자
