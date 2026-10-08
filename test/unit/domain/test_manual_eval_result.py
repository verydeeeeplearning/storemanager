"""ManualCheckEvalResult 구조화 출력 계약.

PLAN: PLAN_03 Phase 3 · PLAN_31 T3-F5
GREEN: frozen dataclass 필드 + status Literal.

`finalize_projection`(이 타입만 소비하고 dict/자유텍스트는 TypeError)은 `evaluate_manual_check`
와 함께 PLAN_70 Phase 3 D-23 에서 지웠다. 이 타입을 쓰는 운영 코드는 이제 없다.
"""

from src.domain.entities.manual_check_eval_result import ManualCheckEvalResult
from src.domain.value_objects.manual_eval import ItemResult


def _result() -> ManualCheckEvalResult:
    return ManualCheckEvalResult(
        check_id="c1",
        status="PASS",
        confidence=0.9,
        checklist_results=(ItemResult("i1", True),),
        grader_rounds=1,
        escalated=False,
    )


def test_eval_result_fields_present():
    r = _result()
    assert r.check_id == "c1"
    assert r.status == "PASS"
    assert r.confidence == 0.9
    assert r.checklist_results[0].item_id == "i1"
    assert r.grader_rounds == 1
    assert r.escalated is False
