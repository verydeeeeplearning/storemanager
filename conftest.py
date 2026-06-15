"""pytest 루트 conftest — 백엔드 Agent Kernel 테스트 하네스.

RED 스텁 자동 skip 정책:
  @pytest.mark.awaiting_impl("PLAN_xx Phase y") 가 붙은 테스트는 src/ 구현 전까지 자동 skip된다.
  구현(GREEN) 시 마커를 제거하면 본문이 활성화된다(플랜의 RED→GREEN 단계).

공통 픽스처: actor/tenant 빌더, in-memory 페이크(test/fakes.py)를 노출한다.
"""
from __future__ import annotations

import pytest


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for item in items:
        marker = item.get_closest_marker("awaiting_impl")
        if marker is not None:
            plan = marker.args[0] if marker.args else "src 구현 대기"
            item.add_marker(
                pytest.mark.skip(reason=f"awaiting_impl: {plan} — src/ GREEN 단계에서 활성")
            )


# ─────────────────────────── 공통 픽스처 (페이크 기반) ───────────────────────────
@pytest.fixture
def tenant_a() -> str:
    return "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def tenant_b() -> str:
    return "22222222-2222-2222-2222-222222222222"


@pytest.fixture
def make_actor():
    """Actor 빌더 — role/tenant/store_scope를 가진 단순 namespace.

    실제 도메인 Actor(src/domain/value_objects)가 생기면 이 빌더를 그 타입으로 교체한다.
    """
    from test.fakes import FakeActor

    def _make(role: str = "staff", tenant_id: str = "11111111-1111-1111-1111-111111111111",
              store_scope: tuple[str, ...] = ()):
        return FakeActor(id=f"user-{role}", role=role, tenant_id=tenant_id, store_scope=store_scope)

    return _make


@pytest.fixture
def fake_state_repo():
    from test.fakes import InMemoryStateRepository

    return InMemoryStateRepository()


@pytest.fixture
def fake_approval_gate():
    from test.fakes import InMemoryApprovalGate

    return InMemoryApprovalGate()
