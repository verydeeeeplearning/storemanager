"""업무 자동배정의 **자격 판정** — PLAN_57 Phase 5.

## 🔴 왜 이 파일이 먼저인가

화면은 오랫동안 `자동 처리된 것` 이라는 제목으로 **그냥 기한 지난 업무**를 그렸다.
봉투에 자동배정 신호가 아예 없었으므로 그 제목은 근거 없는 주장이었고, PLAN_57 Phase 1
이 그것을 `기한이 지난 업무` 로 되돌려 두었다.

이 모듈은 그 제목을 되돌릴 **근거**를 만든다. 그런데 자동배정에서 위험한 것은
*"배정이 틀리는 것"* 이 아니라 **"배정하면 안 될 때 배정하는 것"** 이다 — 그래서 여기서
검사하는 것의 대부분은 *거절*이고, 거절은 **이유가 서로 달라야** 한다.

## 🔒 거절 이유를 뭉치지 않는다

`정책이 없다` · `점주가 껐다` · `오늘 근무자가 없다` 는 점주가 해야 할 행동이 전부 다르다.
하나로 뭉치면 화면은 *"자동배정 0건"* 만 말하게 되고, 그것은 세 가지 **다른** 상태에 대한
같은 문장이다 — 그러면 가드 하나가 죽어도 다른 가드가 대신 막아 테스트가 계속 초록이다.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.task_auto_assignment import (
    AUTO_ASSIGN_ACTION,
    AutoAssignment,
    AutoAssignRefusal,
    ShiftCandidate,
    TaskAssignmentOrigin,
    propose_task_assignee,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DUE = datetime(2026, 8, 25, 9, 0, tzinfo=UTC)  # 서울 18:00 — 마감 점검


def _shift(staff_id: str, *, start_h: int, end_h: int) -> ShiftCandidate:
    """UTC 기준 시각으로 근무 구간 하나."""
    day = datetime(2026, 8, 25, tzinfo=UTC)
    return ShiftCandidate(
        staff_id=staff_id,
        planned_start=day + timedelta(hours=start_h),
        planned_end=day + timedelta(hours=end_h),
    )


def _propose(
    *,
    candidates: tuple[ShiftCandidate, ...],
    allowed: tuple[str, ...] = (AUTO_ASSIGN_ACTION,),
    forbidden: tuple[str, ...] = (),
    due_at: datetime = _DUE,
) -> AutoAssignment | AutoAssignRefusal:
    return propose_task_assignee(
        due_at=due_at,
        candidates=candidates,
        allowed_actions=allowed,
        forbidden_actions=forbidden,
    )


class TestTheRefusalsAreDistinct:
    def test_an_absent_policy_refuses_and_says_so(self) -> None:
        """🔒 **기본은 안 한다.** 점주가 위임한 적이 없으면 자동배정은 일어나지 않는다."""
        assert _propose(candidates=(_shift("a", start_h=0, end_h=12),), allowed=()) is (
            AutoAssignRefusal.POLICY_ABSENT
        )

    def test_an_explicit_forbid_wins_over_an_allow(self) -> None:
        """🔒 **deny-wins.** 허용과 금지가 같이 있으면 금지가 이긴다 — 그리고 그 사실이
        `POLICY_ABSENT` 와 **다른 이유**로 보고된다. 점주는 자기가 껐다는 것을 알아야 한다."""
        outcome = _propose(
            candidates=(_shift("a", start_h=0, end_h=12),),
            allowed=(AUTO_ASSIGN_ACTION,),
            forbidden=(AUTO_ASSIGN_ACTION,),
        )
        assert outcome is AutoAssignRefusal.POLICY_FORBIDS

    def test_nobody_on_duty_refuses_with_its_own_reason(self) -> None:
        assert _propose(candidates=()) is AutoAssignRefusal.NO_CANDIDATE

    def test_a_shift_that_does_not_cover_the_due_time_is_not_a_candidate(self) -> None:
        """🔴 **아무에게나 주지 않는다.** 오전만 근무하는 사람에게 마감 점검을 맡기면
        그 업무는 반드시 미이행이 된다 — 배정하지 않는 것보다 나쁘다."""
        assert _propose(candidates=(_shift("morning", start_h=0, end_h=6),)) is (
            AutoAssignRefusal.NO_CANDIDATE
        )


class TestThePickIsDeterministicAndExplainable:
    def test_the_only_person_on_duty_gets_it(self) -> None:
        outcome = _propose(candidates=(_shift("closer", start_h=6, end_h=12),))
        assert isinstance(outcome, AutoAssignment)
        assert outcome.assignee_id == "closer"

    def test_the_person_who_stays_latest_gets_it(self) -> None:
        """🥇 **고른 근거가 설명 가능해야 한다.** 마감까지 남아 있는 사람이 그 일을 실제로
        할 수 있는 사람이다. *"먼저 온 사람"* 도 규칙이지만 마감 업무에는 근거가 약하다."""
        outcome = _propose(
            candidates=(
                _shift("early", start_h=0, end_h=10),
                _shift("late", start_h=6, end_h=14),
            )
        )
        assert isinstance(outcome, AutoAssignment)
        assert outcome.assignee_id == "late"

    def test_a_tie_is_broken_the_same_way_every_time(self) -> None:
        """🔒 **같은 입력에 같은 답.** 무작위로 고르면 두 번 돌린 시연이 다른 사람을
        가리키고, 그러면 *"왜 이 사람인가"* 에 답할 수 없다."""
        pair = (_shift("bravo", start_h=6, end_h=12), _shift("alpha", start_h=6, end_h=12))
        first = _propose(candidates=pair)
        second = _propose(candidates=tuple(reversed(pair)))
        assert isinstance(first, AutoAssignment)
        assert first.assignee_id == "alpha"
        assert second == first

    def test_the_basis_names_the_shift_that_justified_the_pick(self) -> None:
        """🔒 **`auto` 는 근거 없이 존재하면 안 된다.** 나중에 *"이건 누가 정했나"* 를
        물었을 때 답할 수 있어야 한다 — 마이그레이션의 CHECK 도 같은 것을 요구한다."""
        shift = _shift("closer", start_h=6, end_h=12)
        outcome = _propose(candidates=(shift,))
        assert isinstance(outcome, AutoAssignment)
        assert outcome.basis == (
            f"shift:{shift.planned_start.isoformat()}/{shift.planned_end.isoformat()}"
        )


class TestTheInputsAreCheckedNotAssumed:
    def test_a_naive_due_time_is_rejected(self) -> None:
        """⚠️ 시간대 없는 시각은 조용히 UTC 로 읽히고, 서울 자정 근처에서만 하루가
        어긋난다 — 낮에 확인하면 영원히 정상이다([[timezone-boundary-defects]])."""
        with pytest.raises(InvalidValue):
            _propose(
                candidates=(_shift("a", start_h=6, end_h=12),),
                due_at=datetime(2026, 8, 25, 9, 0),
            )

    def test_a_naive_shift_is_rejected(self) -> None:
        """🔒 **만들어지는 순간 거부한다.** 제안 시점까지 미루면 잘못된 근무 구간이
        객체로 존재하는 구간이 생기고, 그 사이에 누가 그것을 다른 데 쓴다."""
        with pytest.raises(InvalidValue):
            ShiftCandidate(
                staff_id="a",
                planned_start=datetime(2026, 8, 25, 6, 0),
                planned_end=datetime(2026, 8, 25, 12, 0),
            )

    def test_a_shift_that_ends_before_it_starts_is_rejected(self) -> None:
        with pytest.raises(InvalidValue):
            ShiftCandidate(
                staff_id="a",
                planned_start=datetime(2026, 8, 25, 12, 0, tzinfo=UTC),
                planned_end=datetime(2026, 8, 25, 6, 0, tzinfo=UTC),
            )

    def test_a_blank_staff_id_is_rejected(self) -> None:
        """🔒 빈 담당자로 배정하면 `staff_tasks.assignee_id` 가 빈 문자열이 된다 —
        NOT NULL 은 그것을 막지 못한다."""
        with pytest.raises(InvalidValue):
            ShiftCandidate(
                staff_id="   ",
                planned_start=datetime(2026, 8, 25, 6, 0, tzinfo=UTC),
                planned_end=datetime(2026, 8, 25, 12, 0, tzinfo=UTC),
            )


def test_the_refusal_vocabulary_matches_what_the_screen_renders() -> None:
    """🔒 경계를 넘는 어휘는 **양쪽에 닿는 곳**에서 고정한다.

    화면(`web/lib/staff-tasks.ts`)의 `AUTO_ASSIGN_REFUSAL_COPY` 가 이 셋을 번역한다.
    하나가 늘거나 이름이 바뀌면 화면은 오류가 아니라 **일반 문구**로 조용히 떨어지고,
    그러면 점주는 *"정책이 없다"* 와 *"근무자가 없다"* 를 구별할 수 없다 — 해야 할 행동이
    전혀 다른데도([[sensor-cannot-reach-across-the-boundary]]).

    ⚠️ 파이썬이 그 파일을 **읽을 수 있으므로** 여기가 양쪽에 닿는 자리다. 반대쪽(TS)에서
       파이썬 enum 을 읽는 방법은 없다.
    """
    source = (_REPO_ROOT / "web" / "lib" / "staff-tasks.ts").read_text(encoding="utf-8")
    block = re.search(
        r"export const AUTO_ASSIGN_REFUSAL_COPY = \{(.*?)\} as const;", source, re.DOTALL
    )
    assert block is not None, "화면의 거절 문구 표를 못 찾았다 — 이름이 바뀌었나?"
    screen = set(re.findall(r"^\s*([a-z_]+):", block.group(1), re.MULTILINE))

    # 🥇 양성 대조 — 아무것도 못 골랐으면 아래 비교는 공허하다.
    assert screen, "화면 쪽 거절 어휘를 하나도 못 골랐다 — 정규식이 빗나갔다"
    domain = sorted(refusal.value for refusal in AutoAssignRefusal)
    assert screen == set(domain), (
        f"도메인과 화면의 거절 어휘가 갈렸다 — 도메인 {domain} vs 화면 {sorted(screen)}."
    )


def test_the_two_origins_are_the_whole_vocabulary() -> None:
    """🔒 마이그레이션의 CHECK 와 **같은 어휘**여야 한다. 한쪽이 늘면 다른 쪽에서 거부되고,
    그 실패는 배정 화면에서 *"저장하지 못했습니다"* 로만 보인다."""
    assert {origin.value for origin in TaskAssignmentOrigin} == {"manual", "auto"}
