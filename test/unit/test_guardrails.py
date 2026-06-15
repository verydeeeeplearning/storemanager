"""행동별 최대 자율성, 금액 cap, 야간 발송 금지, rate limit

PLAN: PLAN_06 Phase 3 · 진단 S8 · SPEC §8.3
수용 기준:
  - 행동별 최대 자율성, 금액 cap, 야간 발송 금지, rate limit
  - kill switch(테넌트/capability/driver), shadow mode

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_06 Phase 3 · 진단 S8 · SPEC §8.3"),
]


def test_autonomy_guardrails_by_action():
    # TODO(GREEN): guardrail 단위: cap 초과 차단, 야간 발송 거부, kill switch
    raise AssertionError("RED 스텁 — PLAN_06 Phase 3 · 진단 S8 · SPEC §8.3 구현 후 활성")
