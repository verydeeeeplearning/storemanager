"""LAB-01 보안 불변식 — 자동 제출 금지(R4). 노무사 전속 행위는 핸드오프 경유만.

AI는 계산/초안만. 실제 신고 제출·분쟁·근로자성 판단은 LaborerOutsourcingPort.handoff로만
위임된다(자격·법적책임). 신고서가 코드 경로로 자동 제출될 수 없음을 강제한다.
"""

import pytest
from src.domain.entities.payroll import LaborFilingDraft
from src.domain.errors import InvalidValue
from src.domain.interfaces import ports
from src.domain.services.labor_payroll import draft_filing


@pytest.mark.security
def test_filing_cannot_be_constructed_as_submitted():
    # 'submitted'/'filed' 등 비-draft 상태는 엔티티 단계에서 거부 → 자동 제출 불가
    for bad in ("submitted", "filed", "approved"):
        with pytest.raises(InvalidValue):
            LaborFilingDraft(kind="4대보험", payload_ref="ref", status=bad)


@pytest.mark.security
def test_draft_filing_factory_never_submits():
    draft = draft_filing("급여신고", "ref")
    assert isinstance(draft, LaborFilingDraft)
    assert draft.status == "draft"


@pytest.mark.security
def test_submission_path_is_only_via_outsourcing_port():
    # 제출 경계는 LaborerOutsourcingPort.handoff 하나뿐(자격 필요 행위 위임)
    assert hasattr(ports, "LaborerOutsourcingPort")
    assert hasattr(ports.LaborerOutsourcingPort, "handoff")
    # labor_payroll 서비스에 직접 '제출' 함수가 없어야 한다(초안만)
    from src.domain.services import labor_payroll

    public = {n for n in dir(labor_payroll) if not n.startswith("_")}
    assert not any("submit" in n.lower() for n in public)
