"""업무 자동배정의 자격 판정 — PLAN_57 Phase 5.

## 🔴 무엇이 없었나

점검 현황 화면은 `자동 처리된 것` 이라는 제목으로 `tasks.filter(overdue)` — **그냥 기한이
지난 업무** — 를 그렸다. 봉투에는 자동배정 표식이 아예 없었으므로 그 제목은 근거 없는
주장이었다. 하필 이 제품의 서사가 *"제안만 하고 실행하지 않는다"* 라서, 근거 없이
*"자동으로 처리했다"* 고 말하는 것은 그 서사와 정면으로 부딪힌다.

⇒ 이 모듈이 그 표식의 **근거**를 만든다.

## 🔒 자동배정은 "누가" 만 정한다

점주가 *무엇을·언제까지* 를 말하고, 시스템이 **누가** 를 고른다. 이것이 승인 대기열을
우회하지 않는 이유이기도 하다 — 업무 지시는 원래 점주의 직접 쓰기이고
(`POST /v1/staff-tasks`), 거기에 승인 게이트가 있었던 적이 없다. 우리가 여는 것은
*담당자 선택*이지 *새로운 실행 권한*이 아니다.

⚠️ 그러니 이 모듈은 `allowed_a0_actions` 를 읽되 **도구 게이트웨이를 건드리지 않는다.**
   `test_the_a0_allowlist_is_carried_but_does_not_loosen_the_gate` 가 지키는 것은
   *"정책 한 줄이 R3 알림을 동기 실행으로 바꾸지 못한다"* 이고, 그 결정은 PLAN_54 C3 이
   소유한다. 여기서 여는 것은 그 게이트 **밖**이다.

## 🥇 거절은 이유가 서로 달라야 한다

`정책이 없다` · `점주가 껐다` · `오늘 근무자가 없다` 는 점주가 해야 할 행동이 전부 다르다.
하나로 뭉치면 화면은 세 상태에 대해 같은 문장 하나만 말하게 되고, 가드 하나가 죽어도
다른 가드가 대신 막아 테스트가 계속 초록이다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from src.domain.errors import InvalidValue

#: 점주가 위임 정책의 `allowed_a0_actions` 에 적는 행동 이름.
#:
#: 🔒 이 문자열이 정본이다 — 라우트·시드·화면이 각자 적으면 한 곳만 바뀌는 날
#:    *"허용했는데 안 된다"* 가 되고, 그 증상은 **오류 없이** 0건으로만 보인다.
AUTO_ASSIGN_ACTION = "staff_task_auto_assign"

#: 자동배정이 걸리는 위임 정책의 기능 칸. 화면, 대화, 소비 경로가 같은 값을 읽는다.
#:
#: 🔒 **F02 = 마감 점검**이다(`FEATURE_SLI_CATALOG` 의 `manual_close_check_duration_ms`).
#:    위임 정책은 기능별로 나뉘므로, 점주가 *점검* 에 대해 위임한 것이 *발주* 나
#:    *홍보* 로 새지 않는다. 여기에 다른 기능을 적으면 점주가 허용한 적 없는 곳에서
#:    자동배정이 돈다.
AUTO_ASSIGN_FEATURE_ID = "F02"


class TaskAssignmentOrigin(StrEnum):
    """담당자를 **누가 골랐나**.

    🔒 마이그레이션 `0093` 의 CHECK 와 같은 어휘다. 한쪽이 늘면 다른 쪽이 거부하고,
       그 실패는 화면에서 *"저장하지 못했습니다"* 로만 보인다.
    """

    MANUAL = "manual"
    AUTO = "auto"


class AutoAssignRefusal(StrEnum):
    """배정하지 **않은** 이유. 0건은 오류가 아니라 답이다."""

    #: 점주가 명시적으로 금지했다. deny-wins 이므로 허용보다 먼저 본다.
    POLICY_FORBIDS = "policy_forbids"
    #: 위임한 적이 없다 — 기본 상태다.
    POLICY_ABSENT = "policy_absent"
    #: 마감 시각에 근무하는 사람이 없다.
    NO_CANDIDATE = "no_candidate"


@dataclass(frozen=True)
class ShiftCandidate:
    """마감 시각에 근무 중일 수 있는 사람 하나."""

    staff_id: str
    planned_start: datetime
    planned_end: datetime

    def __post_init__(self) -> None:
        if not self.staff_id.strip():
            # 🔒 NOT NULL 은 빈 문자열을 막지 못한다. 빈 담당자로 배정된 업무는
            #    누구의 화면에도 뜨지 않으면서 목록에는 남는다.
            raise InvalidValue("shift candidate must name a staff member")
        _aware(self.planned_start, "planned_start")
        _aware(self.planned_end, "planned_end")
        if self.planned_end <= self.planned_start:
            raise InvalidValue("shift must end after it starts")

    def covers(self, moment: datetime) -> bool:
        return self.planned_start <= moment <= self.planned_end


@dataclass(frozen=True)
class AutoAssignment:
    """시스템이 고른 담당자와 **그렇게 고른 근거**."""

    assignee_id: str
    basis: str


def _aware(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{field} must be timezone-aware")


def propose_task_assignee(
    *,
    due_at: datetime,
    candidates: tuple[ShiftCandidate, ...],
    allowed_actions: tuple[str, ...],
    forbidden_actions: tuple[str, ...],
) -> AutoAssignment | AutoAssignRefusal:
    """마감 시각에 근무 중인 사람 중 **마감까지 남아 있는 사람**을 고른다.

    🥇 *"마감까지 남아 있는 사람"* 인 이유: 그 사람이 그 업무를 실제로 할 수 있는
       사람이다. 오전만 근무하는 사람에게 마감 점검을 맡기면 그 업무는 **반드시**
       미이행이 되고, 그것은 배정하지 않은 것보다 나쁘다(잘못된 배정은 이행률까지
       깎는다).

    ⚠️ 동점은 `staff_id` 로 가른다 — 무작위로 고르면 같은 시연을 두 번 돌렸을 때 다른
       사람을 가리키고, 그러면 *"왜 이 사람인가"* 에 답할 수 없다.
    """
    _aware(due_at, "due_at")
    # 🔒 금지를 먼저 본다. 허용과 금지가 같이 적혀 있으면 금지가 이긴다 —
    #    `compile_delegation_policy` 도 같은 순서로 판단한다(`allowed - forbidden`).
    if AUTO_ASSIGN_ACTION in forbidden_actions:
        return AutoAssignRefusal.POLICY_FORBIDS
    if AUTO_ASSIGN_ACTION not in allowed_actions:
        return AutoAssignRefusal.POLICY_ABSENT

    on_duty = [candidate for candidate in candidates if candidate.covers(due_at)]
    if not on_duty:
        return AutoAssignRefusal.NO_CANDIDATE

    chosen = max(on_duty, key=lambda candidate: (candidate.planned_end, candidate.staff_id))
    latest_end = chosen.planned_end
    # 동점이면 `staff_id` 가 **작은** 쪽으로 간다 — `max` 의 tie-break 와 반대이므로
    # 여기서 한 번 더 좁힌다. 두 규칙을 한 키에 섞으면 읽는 사람이 반드시 틀린다.
    chosen = min(
        (candidate for candidate in on_duty if candidate.planned_end == latest_end),
        key=lambda candidate: candidate.staff_id,
    )
    return AutoAssignment(
        assignee_id=chosen.staff_id,
        basis=f"shift:{chosen.planned_start.isoformat()}/{chosen.planned_end.isoformat()}",
    )
