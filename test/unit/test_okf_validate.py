"""frontmatter parseable + type 비어있지 않음(conformance)

PLAN: PLAN_01 Phase 7 · SPEC §6.5 · 진단 B
수용 기준:
  - frontmatter parseable + type 비어있지 않음(conformance)
  - 미지 type/필드/broken link로 거부 안 함(permissive)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_01 Phase 7 · SPEC §6.5 · 진단 B"),
]


def test_okf_validate_conformance_permissive():
    # TODO(GREEN): valid/invalid frontmatter; permissive 소비 모델
    raise AssertionError("RED 스텁 — PLAN_01 Phase 7 · SPEC §6.5 · 진단 B 구현 후 활성")
