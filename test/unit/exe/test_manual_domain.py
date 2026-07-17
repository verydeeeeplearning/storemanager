"""Manual(space×slot×checklist), ChecklistItem + 이행판정 규칙.

PLAN: PLAN_03 Phase 1 · SPEC §12.2
GREEN: judge()가 결정적으로 PASS/FAIL/INVALID를 산출(필수 항목 기준, photo 무효→INVALID).
"""

from src.domain.entities.manual import ChecklistItem, CheckStatus, Manual
from src.domain.value_objects.manual_eval import ItemResult, judge


def _manual() -> Manual:
    return Manual(
        id="m1",
        tenant_id="t1",
        space="주방",
        slot="마감",
        items=(
            ChecklistItem(id="i1", description="가스 잠금", required=True),
            ChecklistItem(id="i2", description="바닥 청소", required=True),
            ChecklistItem(id="i3", description="냉장고 정리", required=False),
        ),
    )


def test_manual_construction_and_required_items():
    m = _manual()
    assert m.space == "주방"
    assert m.slot == "마감"
    assert m.required_item_ids() == {"i1", "i2"}  # 선택(i3) 제외


def test_manual_domain_and_eval_rules():
    m = _manual()
    # 모든 필수 완료 → PASS (선택 i3 미완료여도 무관).
    assert judge(m, (ItemResult("i1", True), ItemResult("i2", True)), photo_valid=True) is (
        CheckStatus.PASS
    )
    # 필수 하나 미완료 → FAIL.
    assert judge(m, (ItemResult("i1", True), ItemResult("i2", False)), photo_valid=True) is (
        CheckStatus.FAIL
    )
    # photo 무효(흐림/누락) → INVALID (항목 완료 여부와 무관).
    assert judge(m, (ItemResult("i1", True), ItemResult("i2", True)), photo_valid=False) is (
        CheckStatus.INVALID
    )
    # 결과 누락(빈 results) → 필수 미충족 → FAIL.
    assert judge(m, (), photo_valid=True) is CheckStatus.FAIL
