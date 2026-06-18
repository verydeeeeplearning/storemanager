"""Bizinfo API mapper contract.

PLAN: PLAN_02 Phase 3 · PLAN_04 MON-03
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_02 Bizinfo mapper"),
]


def test_bizinfo_response_maps_to_grant_catalog_fields():
    raise AssertionError("RED 스텁 — Bizinfo mapper 구현 후 활성")
