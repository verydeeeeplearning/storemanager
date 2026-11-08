"""Change-set outcomes and transitions for workflow edits (PLAN_72 Phase 2).

A clear edit that passes the standard checks is applied at once; the owner is told
afterwards and can undo it. A blocked edit is never applied: it waits until the owner
cancels it or asks for a different change.
"""

from __future__ import annotations

from typing import Any

from src.domain.entities.store_workflow import WorkflowConflict

CHANGE_STATUSES = ("applied", "blocked", "cancelled", "undone", "save_failed")
CHANGE_ORIGINS = ("manager", "studio")
_TRANSITIONS = {("blocked", "cancel"): "cancelled", ("applied", "undo"): "undone"}


def change_outcome(report: dict[str, Any]) -> str:
    """Only a known passing or warning report applies; anything else waits."""
    return "applied" if report.get("status") in {"passed", "warning"} else "blocked"


def next_change_status(current: str, action: str) -> str:
    try:
        return _TRANSITIONS[(current, action)]
    except KeyError:
        raise WorkflowConflict("현재 변경안 상태에서는 요청한 처리를 할 수 없습니다.") from None


def require_undoable(*, result_revision: int | None, head_draft_revision: int) -> None:
    """Undo must not discard an edit that was saved after the change."""
    if result_revision is None or result_revision != head_draft_revision:
        raise WorkflowConflict(
            "변경 뒤에 업무 방식이 다시 바뀌어 되돌릴 수 없습니다. 최신 버전을 확인해 주세요."
        )


# Chat activation is an operational effect, so it needs the owner's own request words.
# A negation anywhere wins: a false refusal makes the manager ask, never act.
_ACTIVATION_TERMS = (
    "적용",
    "반영",
    "운영",
    "켜",
    "활성",
    "돌아가게",
    "돌려",
    "실행되게",
    "매일",
    "예약",
    "자동으로",
)
_NEGATION_TERMS = (
    "하지 마",
    "하지 말",
    "지 마세요",
    "말고",
    "않게",
    "적용하지",
    "반영하지",
    "운영하지",
    "켜지 마",
)


def requests_activation(text: str) -> bool:
    """Whether the owner's quoted words ask to put the workflow into operation."""
    if any(term in text for term in _NEGATION_TERMS):
        return False
    return any(term in text for term in _ACTIVATION_TERMS)
