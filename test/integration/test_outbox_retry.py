"""실패 job 재시도, retry 가능/불가 구분

PLAN: PLAN_01 Phase 6
수용 기준:
  - 실패 job 재시도, retry 가능/불가 구분
  - raw+normalized 분리 저장

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_01 Phase 6"),
]


def test_outbox_retry_and_payload_split():
    # TODO(GREEN): 실패 job 재시도 경로 + raw/normalized 분리
    raise AssertionError("RED 스텁 — PLAN_01 Phase 6 구현 후 활성")
