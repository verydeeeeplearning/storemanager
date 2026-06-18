"""Law reference adapter contract.

PLAN: PLAN_02 Phase 4
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_02 law ref"),
]


def test_law_service_text_stores_okf_rule_reference_without_using_llm_for_calculation():
    raise AssertionError("RED 스텁 — law ref adapter 구현 후 활성")
