"""PLAN68 K08-A: 새 사실에 따른 재판단을 언제 예약하고 언제 멈추는지 정한다.

사용자 결정(2026-10-05)에 따라 재판단은 K06 재확인이 원천 변화(`read_changed`)를 확인하고
업무를 완료하지 않았을 때만 예약한다. 재확인 회차마다 모델을 부르지 않는다. 같은 사실은 한
번만 판단하며, 새 사실에도 같은 행동을 반복하거나 재판단 상한에 도달하면 사람에게 넘긴다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import timedelta
from enum import StrEnum

from src.domain.entities.manager_reassessment import ActionSignature
from src.domain.entities.wakeup_commitment import _uuid
from src.domain.errors import InvalidValue
from src.domain.services.manager_source_read_state import SourceReadState
from src.domain.value_objects.manager import CaseLifecycle

__all__ = [
    "DEFAULT_MAX_REASSESSMENTS",
    "MAX_SAME_ACTION_REPEATS",
    "REASSESSMENT_DELAY",
    "REASSESSMENT_PREFIX",
    "ActionSignature",
    "ReassessmentVerdict",
    "is_reassessment_commitment",
    "judge_reassessment",
    "reassessment_source_ref",
    "should_reassess",
]

REASSESSMENT_PREFIX = "reassess:"
#: 새 사실에도 같은 행동을 연속으로 고른 횟수가 이 값에 이르면 다음 같은 행동은 사람에게 넘긴다.
MAX_SAME_ACTION_REPEATS = 2
DEFAULT_MAX_REASSESSMENTS = 6
#: 재판단 예약의 due. 원장은 due_at>created_at 를 요구한다.
REASSESSMENT_DELAY = timedelta(seconds=1)

_DIGEST = re.compile(r"[0-9a-f]{64}")


class ReassessmentVerdict(StrEnum):
    ACCEPT = "accept"
    ESCALATE_REPEATED = "escalate_repeated"
    ESCALATE_LIMIT = "escalate_limit"


def should_reassess(
    *, read_state: SourceReadState | None, outcome: str, lifecycle: CaseLifecycle
) -> bool:
    """재확인 결과가 재판단을 예약하는지. 원천이 바뀌었고 monitoring 을 유지한 회차만 해당한다.

    🔒 조회 실패, 기준 미확보, 자료 오래됨, 변화 없음은 새 사실이 아니다. 완료되었거나 사람에게
       넘어간 업무도 재판단하지 않는다.
    """

    return (
        read_state is SourceReadState.CHANGED
        and outcome == "keep_monitoring"
        and lifecycle is CaseLifecycle.MONITORING
    )


def reassessment_source_ref(case_id: str, origin_id: str, source_digest: str) -> str:
    """재판단 약속의 출처.

    `source_digest` 는 원천 watermark digest 다. `origin_id` 는 변화를 확인한 원장 약속(재확인
    회차 또는 재예약한 재판단)이다. 따라서 같은 회차의 재실행은 약속 1개로 수렴하고, 자료가
    A→B→A 로 돌아와도 마지막 변화가 다시 예약된다.
    """

    _uuid(case_id, "case_id")
    _uuid(origin_id, "origin_id")
    if not _DIGEST.fullmatch(source_digest or ""):
        raise InvalidValue("reassessment digest must be a lowercase sha256")
    return f"{REASSESSMENT_PREFIX}{case_id}:{origin_id}:{source_digest}"


def is_reassessment_commitment(source_ref: str) -> bool:
    return source_ref.startswith(REASSESSMENT_PREFIX)


def judge_reassessment(
    previous: Sequence[ActionSignature],
    current: ActionSignature,
    *,
    max_reassessments: int = DEFAULT_MAX_REASSESSMENTS,
) -> ReassessmentVerdict:
    """이번 재판단 결과를 받아들일지 정한다. `previous` 는 오래된 순서다."""

    if type(max_reassessments) is not int or max_reassessments < 1:
        raise InvalidValue("max_reassessments must be a positive integer")
    if len(previous) >= max_reassessments:
        return ReassessmentVerdict.ESCALATE_LIMIT
    recent = previous[-MAX_SAME_ACTION_REPEATS:]
    if len(recent) == MAX_SAME_ACTION_REPEATS and all(item == current for item in recent):
        return ReassessmentVerdict.ESCALATE_REPEATED
    return ReassessmentVerdict.ACCEPT
