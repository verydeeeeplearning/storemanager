"""LAB-01 자격 판정 점주 노출 게이트 — 노무사 사인오프 전 release 차단 (PLAN_36 §9-7).

연차·퇴직금 자격 판정의 점주 노출(및 실 임계값 80%·365일 적재)은 노무사 사인오프가 필요하다.
그 전까지 lab01_eligibility_exposure 항목은 release_claim을 차단한다(fail-closed).
"""

import pytest
from src.domain.services.release_gates import readiness_gate

pytestmark = [pytest.mark.readiness]

_ENTRY_ID = (
    "test/readiness/test_lab01_eligibility_exposure_gate.py"
    "::test_lab01_eligibility_exposure_blocks_release_until_signoff"
)


def test_lab01_eligibility_exposure_blocks_release_until_signoff():
    entry = {
        "test_id": _ENTRY_ID,
        "w12_requirement": "lab01_eligibility_exposure",
        "blocking": True,
        "implementation_state": "blocked_on_signoff",
        "last_result": "blocked",
        "release_claim_allowed": False,
    }
    blocked = readiness_gate([entry], fresh_results={_ENTRY_ID: "passing"})
    assert blocked["ready"] is False
    assert "lab01_eligibility_exposure" in blocked["failures"]

    signed = {
        **entry,
        "implementation_state": "passing",
        "last_result": "passing",
        "release_claim_allowed": True,
    }
    ok = readiness_gate([signed], fresh_results={_ENTRY_ID: "passing"})
    assert ok == {"ready": True, "failures": ()}
