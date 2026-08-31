"""PLAN_61 Phase 5.1 — **빈 선언은 `PASS` 가 아니다.**

🔴 이 계획 전체를 다시 쓰게 만든 결함이다. `judge()` 가 이렇게 돼 있었다:

    if manual.required_item_ids() <= done_ids:
        return CheckStatus.PASS

매뉴얼이 비면 `frozenset() <= done_ids` 는 **언제나 True** 다. 그래서 기준이 하나도 없는
매장에서 아무것도 안 해도 **무조건 `PASS`** 가 나온다.

🥇 **고치기 전에 눈으로 봤다** (2026-08-31 실측):

    빈 선언 · 사진 유효 · 아무것도 안 함 → PASS      ← 결함
    빈 선언 · 사진 무효                → INVALID
    항목 1 · 미완료                    → FAIL
    frozenset() <= set()               = True

시스템이 **안 도는 것이 아니라 의미 없는 초록을 낸다.** 그쪽이 더 나쁘다 — 안 돌면
누군가 고치지만, 초록은 아무도 안 본다.

🔒 **`CheckStatus` 에 값을 더하지 않는다.** `UNKNOWN` 을 더하면 `Literal` 계약 2곳
(`ManualCheckEvalResult` · `manual_check_evaluated`)과 문자열 소비자가 전부 함께 움직인다.
`INVALID` 의 기존 의미가 이미 *"판정할 수 없음"* 이고 화면도 그렇게 다룬다
(`ChecklistJudgmentBoard` 가 `PASS`·`FAIL` 선택지를 사람에게 준다).
"""

from __future__ import annotations

import pytest
from src.domain.entities.manual import ChecklistItem, CheckStatus, Manual
from src.domain.value_objects.manual_eval import ItemResult, judge, judge_reason

_TENANT = "11111111-1111-1111-1111-111111111111"


def _manual(*items: ChecklistItem) -> Manual:
    return Manual(id="m1", tenant_id=_TENANT, space="주방", slot="마감", items=items)


def test_empty_manual_is_invalid_not_pass() -> None:
    """🔴 판정할 기준이 없으면 **판정하지 않는다.** `PASS` 는 거짓 초록이다."""
    assert judge(_manual(), (), photo_valid=True) is CheckStatus.INVALID


def test_a_manual_with_only_optional_items_is_also_invalid() -> None:
    """🥇 **`required_item_ids()` 가 비는 길은 둘이다** — 항목이 없거나, 전부 선택이거나.

    후자는 항목 목록이 비어 있지 않아서 *"기준이 있다"* 처럼 보인다. 같은 `frozenset()` 이
    나오므로 같은 결함이고, 단언을 나누지 않으면 절반만 고쳐진다.
    """
    optional_only = _manual(ChecklistItem("i1", "권장 정리", required=False))

    assert optional_only.required_item_ids() == frozenset()
    assert judge(optional_only, (), photo_valid=True) is CheckStatus.INVALID


def test_invalid_carries_a_reason() -> None:
    """`INVALID` 가 두 사유를 겸하므로 사유를 따로 남긴다.

    🔒 화면이 *"사진을 다시 찍어 주세요"* 와 *"점검 기준이 아직 없습니다"* 를 갈라 말해야
    한다 — 같은 문장을 쓰면 점주가 사진을 다시 찍고 또 같은 화면을 본다.
    """
    assert judge_reason(_manual(), (), photo_valid=True) == "no_standard"
    assert judge_reason(_manual(), (), photo_valid=False) == "photo_invalid"


def test_photo_invalid_wins_over_missing_standard() -> None:
    """🔒 둘 다면 **사진**이 사유다 — 사진이 없으면 기준이 있어도 판정 못 한다."""
    full = _manual(ChecklistItem("i1", "가스 잠금", required=True))

    assert judge_reason(_manual(), (), photo_valid=False) == "photo_invalid"
    assert judge_reason(full, (), photo_valid=False) == "photo_invalid"


def test_a_judged_result_has_no_reason() -> None:
    """🥇 **양성 대조** — 판정이 난 경우엔 사유가 `None` 이다.

    없으면 `judge_reason` 이 *"언제나 무언가를 돌려준다"* 로 통과할 수 있다.
    """
    full = _manual(ChecklistItem("i1", "가스 잠금", required=True))

    assert judge_reason(full, (ItemResult("i1", True),), photo_valid=True) is None
    assert judge_reason(full, (), photo_valid=True) is None


def test_photo_invalid_still_returns_invalid() -> None:
    """회귀 단언 — 기존 경로는 안 바뀐다."""
    full = _manual(ChecklistItem("i1", "가스 잠금", required=True))

    assert judge(full, (ItemResult("i1", True),), photo_valid=False) is CheckStatus.INVALID


@pytest.mark.parametrize(
    ("done", "expected"),
    [
        ((ItemResult("i1", True),), CheckStatus.PASS),
        ((ItemResult("i1", False),), CheckStatus.FAIL),
        ((), CheckStatus.FAIL),
    ],
)
def test_a_real_standard_still_judges(done: tuple[ItemResult, ...], expected: CheckStatus) -> None:
    """🥇 **양성 대조** — 기준이 있으면 예전 그대로 판정한다.

    이 단언이 없으면 *"전부 INVALID 로 만들었다"* 도 위 테스트들을 통과한다.
    """
    full = _manual(ChecklistItem("i1", "가스 잠금", required=True))

    assert judge(full, done, photo_valid=True) is expected
