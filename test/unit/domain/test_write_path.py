"""proposed→staged→approved→committed / rejected 전이 규칙

PLAN: PLAN_01 Phase 1 · SPEC §5.5
수용 기준:
  - proposed→staged→approved→committed / rejected 전이 규칙
  - 불법 전이(예: committed→approved) 거부

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_01 Phase 1 · SPEC §5.5"),
]


def test_write_path_transitions():
    # TODO(GREEN): 상태머신 합법/불법 전이 (참고 구현: test/fakes.WRITE_PATH_TRANSITIONS)
    raise AssertionError("RED 스텁 — PLAN_01 Phase 1 · SPEC §5.5 구현 후 활성")
