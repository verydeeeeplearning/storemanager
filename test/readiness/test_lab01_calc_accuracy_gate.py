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
    assert blocked["ready"] is False, (
        "사인오프 없이 release 가 열렸다 — 이 게이트의 요점이 사라졌다"
    )
    assert "lab01_calc_accuracy" in blocked["failures"], (
        "차단 사유 목록에 `lab01_calc_accuracy` 가 없다. "
        "🔒 이 게이트가 열리면 **급여 금액이 점주에게 공개된다**(지금은 검수 전이라 "
        "`/labor` 화면이 금액을 가린다). "
        "여는 조건은 코드가 아니라 **사람**이다 — 노무 전문가가 maker 와 독립적으로 요율·"
        "산정·자격 임계를 승인하고 Ed25519 서명을 남겨야 한다. 코딩 에이전트가 이 값을 "
        "임의로 바꾸면 안 된다(`AGENTS.md` W0.5 · `PLAN_36`)."
    )

    # 독립 검토자가 정확한 코드/데이터 digest를 승인한 증거가 있을 때만 통과.
    ok = readiness_gate(
        [entry],
        fresh_results={_ENTRY_ID: "passing"},
        approval_evidence_results={"lab01_calc_accuracy": True},
    )
    assert ok == {"ready": True, "failures": ()}
