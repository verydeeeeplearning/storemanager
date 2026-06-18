"""하네스 self-check — 앱 구현 없이도 green인 유일한 백엔드 테스트.

'테스트 인프라(픽스처·페이크·계약·마커)가 살아있다'를 증명한다.
Playwright의 e2e/selftest 와 동형 역할. 여기서 검증하는 불변식(write-path·테넌트 격리·승인 role)은
실제 src 구현이 생기면 awaiting_impl 테스트가 동일 명세를 '진짜' 어댑터로 다시 검증한다.
"""
from __future__ import annotations

import pytest
from src.domain.interfaces import ports
from test.fakes import (
    CrossTenantAccess,
    FakeTenantScope,
    IllegalTransition,
    InMemoryApprovalGate,
    InMemoryStateRepository,
    PermissionDenied,
)


def test_contracts_import():
    """contract-first 포트 표면이 존재한다 (PLAN_01 P1)."""
    for name in (
        "StateRepository",
        "ApprovalGate",
        "OKFPort",
        "NotifyPort",
        "Outbox",
        "TenantScope",
        "ModelGatewayPort",
        "ToolPolicyGateway",
        "PolicyProviderPort",
        "RuntimeIdentity",
        "RuntimeControlKnobs",
        "ActionRiskTier",
    ):
        assert hasattr(ports, name), f"포트 누락: {name}"


def test_fixtures_wire(make_actor, fake_state_repo, fake_approval_gate, tenant_a):
    """conftest 픽스처가 동작한다."""
    actor = make_actor(role="tenant", tenant_id=tenant_a)
    assert actor.role == "tenant"
    assert isinstance(fake_state_repo, InMemoryStateRepository)
    assert isinstance(fake_approval_gate, InMemoryApprovalGate)


def test_write_path_state_machine_invariant():
    """write-path 상태머신: 합법 전이 통과, 불법 전이 거부 (SPEC §5.5)."""
    gate = InMemoryApprovalGate()
    from test.fakes import FakeActor

    admin = FakeActor(id="a", role="tenant", tenant_id="t1")
    req = gate.stage({"kind": "okf", "diff": {}})
    result = gate.approve(req, admin)
    assert result["state"] == "committed"
    # 이미 committed → 추가 전이 불가
    with pytest.raises(IllegalTransition):
        gate._advance(gate._reqs[req], "approved")


def test_approval_requires_admin_role():
    """비-admin role은 approve 불가 (SPEC §4.4 role 재검증)."""
    gate = InMemoryApprovalGate()
    from test.fakes import FakeActor

    staff = FakeActor(id="s", role="staff", tenant_id="t1")
    req = gate.stage({"kind": "okf"})
    with pytest.raises(PermissionDenied):
        gate.approve(req, staff)


def test_tenant_isolation_invariant(tenant_a, tenant_b):
    """테넌트 A 스코프는 B의 행을 보지 못하고, B로 삽입할 수 없다 (SPEC §7.2)."""
    repo = InMemoryStateRepository()
    scope_a = FakeTenantScope(tenant_id=tenant_a)
    scope_b = FakeTenantScope(tenant_id=tenant_b)

    repo.insert("sales", {"id": "s1", "tenant_id": tenant_a, "amount": 100}, scope_a)
    repo.insert("sales", {"id": "s2", "tenant_id": tenant_b, "amount": 200}, scope_b)

    assert [r["id"] for r in repo.query("sales", {}, scope_a)] == ["s1"]
    assert [r["id"] for r in repo.query("sales", {}, scope_b)] == ["s2"]

    with pytest.raises(CrossTenantAccess):
        repo.insert("sales", {"id": "x", "tenant_id": tenant_b}, scope_a)
