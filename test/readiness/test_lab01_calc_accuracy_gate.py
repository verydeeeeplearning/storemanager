"""LAB-01 계산정확도 출시 게이트 — 노무사 요율/산정 사인오프 전 release 차단 (PLAN_36 Phase6).

산정규칙(5인 면제·§56 휴일 단계·근로자의날 특례)과 요율(장기요양·최저임금) 실값은 노무사
사인오프 후 적재된다. 그 전까지 lab01_calc_accuracy 항목은 release_claim을 차단한다(fail-closed).
"""

import pytest
from src.domain.services.release_gates import readiness_gate

pytestmark = [pytest.mark.readiness]

_ENTRY_ID = (
    "test/readiness/test_lab01_calc_accuracy_gate.py"
    "::test_lab01_calc_accuracy_blocks_release_until_signoff"
)


def test_lab01_calc_accuracy_blocks_release_until_signoff():
    entry = {
        "test_id": _ENTRY_ID,
        "w12_requirement": "lab01_calc_accuracy",
        "blocking": True,
        "implementation_state": "blocked_on_signoff",
        "last_result": "blocked",
        "release_claim_allowed": False,
    }
    # 사인오프 전 — 신선 결과가 passing이어도 release_claim 미허용이라 차단.
    blocked = readiness_gate([entry], fresh_results={_ENTRY_ID: "passing"})
    assert blocked["ready"] is False
    assert "lab01_calc_accuracy" in blocked["failures"]

    # 사인오프 후(실값 적재·release_claim 허용) — 통과.
    signed = {
        **entry,
        "implementation_state": "passing",
        "last_result": "passing",
        "release_claim_allowed": True,
    }
    ok = readiness_gate([signed], fresh_results={_ENTRY_ID: "passing"})
    assert ok == {"ready": True, "failures": ()}
