"""ManualCheckEvalResult 구조화 출력 계약.

PLAN: PLAN_03 Phase 3 · PLAN_31 T3-F5
GREEN: frozen dataclass 필드 + status Literal, finalize_projection은 이 타입만 소비
(dict/자유텍스트 입력 시 TypeError).
"""

import pytest
from src.application.use_cases.evaluate_manual_check import finalize_projection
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


def test_finalize_projection_consumes_only_structured_result():
    proj = finalize_projection(_result())
    assert proj["status"] == "PASS"
    assert proj["check_id"] == "c1"

    # dict/자유텍스트 입력 → TypeError(자유텍스트 반환 경로 차단).
    with pytest.raises(TypeError):
        finalize_projection({"status": "PASS"})  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        finalize_projection("PASS")  # type: ignore[arg-type]
