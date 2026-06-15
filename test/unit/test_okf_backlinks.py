"""자체 역링크 인덱서(스펙 프리미티브 아님)

PLAN: PLAN_01 Phase 7 · 진단 B-6
수용 기준:
  - 자체 역링크 인덱서(스펙 프리미티브 아님)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_01 Phase 7 · 진단 B-6"),
]


def test_okf_backlinks_indexer():
    # TODO(GREEN): concept 링크 → 역링크 인덱스 생성·조회
    raise AssertionError("RED 스텁 — PLAN_01 Phase 7 · 진단 B-6 구현 후 활성")
