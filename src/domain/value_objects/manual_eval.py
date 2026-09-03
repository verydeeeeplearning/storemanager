"""이행판정 규칙 — 순수 도메인 결정 함수 (PLAN_03 Phase 1 · SPEC §12.2 · PLAN_61 Phase 5.10).

photo 무효(흐림/누락)면 INVALID, **판정할 기준이 없어도 INVALID**, 필수 항목이 하나라도
미완료면 FAIL, 전부 완료면 PASS. 결정적 규칙 — Vision confidence와 분리(confidence 게이트는
grader/application 소관).

## 🔴 "기준이 없다" 를 `PASS` 로 접지 않는다 (PLAN_61 Phase 5.10)

종전 코드는 이랬다:

    if manual.required_item_ids() <= done_ids:
        return CheckStatus.PASS

매뉴얼이 비면 `frozenset() <= done_ids` 가 **언제나 True** 라서, 기준이 하나도 없는 매장에서
아무것도 안 해도 **무조건 `PASS`** 였다(2026-08-31 실측). 소규모 프랜차이즈·자영업의 **기본
상태가 바로 그것**이므로 이것은 드문 경계가 아니라 **다수 경로**다.

🔒 시스템이 안 도는 것보다 **의미 없는 초록**이 나쁘다 — 안 돌면 누군가 고치지만 초록은
아무도 안 본다.

🔒 **`CheckStatus` 에 값을 더하지 않았다.** `UNKNOWN` 을 더하면 `Literal` 계약 2곳
(`ManualCheckEvalResult` · `manual_check_evaluated`)과 소비자들이 함께 움직인다. `INVALID` 의
기존 의미가 이미 *"판정할 수 없음"* 이고, 화면(`ChecklistJudgmentBoard`)이 그것을 받아 사람에게
`PASS`·`FAIL` 선택지를 준다 — 빈 선언이 갈 자리가 정확히 거기다.

⚠️ 대신 **사유**가 필요하다. `INVALID` 하나가 두 가지를 뜻하게 됐으므로, 화면이
*"사진을 다시 찍어 주세요"* 와 *"점검 기준이 아직 없습니다"* 를 갈라 말할 수 있어야 한다 —
같은 문장을 쓰면 점주가 사진을 다시 찍고 또 같은 화면을 본다. `judge_reason()` 이 그것이다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from src.domain.entities.manual import CheckStatus, Manual

JudgeReason = Literal["photo_invalid", "no_standard"]
"""`INVALID` 의 사유. 판정이 난 경우엔 `None` 이다."""


@dataclass(frozen=True)
class ItemResult:
    item_id: str
    done: bool


def judge_reason(
    manual: Manual, item_results: tuple[ItemResult, ...], *, photo_valid: bool
) -> JudgeReason | None:
    """`INVALID` 라면 왜인가. 판정이 났으면 `None`.

    🔒 **사진이 사유를 이긴다.** 둘 다여도 사진이 먼저다 — 사진이 없으면 기준이 있어도
    판정할 수 없고, 점주가 먼저 할 일은 사진을 다시 찍는 것이다.
    """
    if not photo_valid:
        return "photo_invalid"
    if not manual.required_item_ids():
        return "no_standard"
    return None


def judge(
    manual: Manual, item_results: tuple[ItemResult, ...], *, photo_valid: bool
) -> CheckStatus:
    """체크리스트 대비 이행판정.

    · 사진 무효 → `INVALID`
    · 🔴 **필수 기준이 하나도 없음 → `INVALID`** (판정할 것이 없다. `PASS` 가 아니다)
    · 필수 항목 미완료 → `FAIL`
    · 전부 완료 → `PASS`
    """
    if not photo_valid:
        return CheckStatus.INVALID
    required = manual.required_item_ids()
    if not required:
        # 🔴 판정할 기준이 없다. 여기서 PASS 를 돌려주면 `frozenset() <= x` 가 만드는
        #    거짓 초록이 그대로 돌아온다.
        return CheckStatus.INVALID
    done_ids = {r.item_id for r in item_results if r.done}
    if required <= done_ids:
        return CheckStatus.PASS
    return CheckStatus.FAIL
