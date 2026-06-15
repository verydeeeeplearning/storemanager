"""동일 idempotency_key 중복 commit/발송 1회만

PLAN: PLAN_01 Phase 6 · 진단 S2
수용 기준:
  - 동일 idempotency_key 중복 commit/발송 1회만
  - interrupt 전 외부호출 0건

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_01 Phase 6 · 진단 S2"),
]


def test_outbox_idempotent_single_dispatch():
    # TODO(GREEN): 같은 키 2회 enqueue → 1회 dispatch; 승인 전 side-effect 0
    raise AssertionError("RED 스텁 — PLAN_01 Phase 6 · 진단 S2 구현 후 활성")
