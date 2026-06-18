"""Bizinfo fetch integration contract.

PLAN: PLAN_02 Phase 3 · PLAN_04 MON-03
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_02 Bizinfo fetch"),
]


def test_bizinfo_fetch_uses_crtfc_key_pagination_and_daily_quota():
    raise AssertionError("RED 스텁 — Bizinfo fetch 구현 후 활성")
