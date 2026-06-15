"""production trace에 PII 미포함(마스킹)

PLAN: PLAN_06 Phase 2 · 진단 S7
수용 기준:
  - production trace에 PII 미포함(마스킹)
  - 테넌트별 trace off
  - retention 적용

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_06 Phase 2 · 진단 S7"),
]


def test_trace_redaction_and_tenant_optout():
    # TODO(GREEN): 4계층 trace; redaction default-on; per-tenant off
    raise AssertionError("RED 스텁 — PLAN_06 Phase 2 · 진단 S7 구현 후 활성")
