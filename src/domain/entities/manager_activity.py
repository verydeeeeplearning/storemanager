"""Current manager activity metadata; all displayed labels are closed domain vocabulary."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from src.domain.entities.manager_conversation import _aware, _uuid
from src.domain.errors import InvalidValue
from src.domain.value_objects.run_state import TERMINAL_STATES


class ActivityKind(StrEnum):
    AUDIT = "audit"
    RUN_FINISHED = "run_finished"
    CASE_ACTIVE = "case_active"
    FOLLOWUP_SCHEDULED = "followup_scheduled"
    APPROVAL_PENDING = "approval_pending"
    OWNER_QUESTION = "owner_question"


_CASE_LABELS = {
    "detected": "확인할 업무가 있어요.",
    "assessing": "업무의 근거를 확인하고 있어요.",
    "planned": "업무를 준비하고 있어요.",
    "awaiting_approval": "업무 승인을 기다리고 있어요.",
    "executing": "업무를 처리하고 있어요.",
    "monitoring": "업무를 살피고 있어요.",
    "needs_takeover": "사람이 맡아야 할 업무가 있어요.",
}
_RUN_LABELS = {
    "completed": "매니저 실행이 끝났어요.",
    "failed": "매니저 실행을 마치지 못했어요.",
    "timed_out": "매니저 실행 시간이 끝났어요.",
    "budget_exhausted": "매니저 실행 한도에 도달했어요.",
    "cancelled": "매니저 실행을 중지했어요.",
    "approval_rejected": "승인이 반려되어 실행을 멈췄어요.",
    "policy_denied": "현재 권한으로 실행할 수 없어요.",
    "model_blocked": "매니저 실행이 차단됐어요.",
    "policy_drift": "권한이 바뀌어 실행을 멈췄어요.",
}
_ENTRY_ID = re.compile(r"^[a-z_]+:(?:proposal:|approval:)?[0-9a-f-]{36}$")


@dataclass(frozen=True, slots=True)
class ActivityEntry:
    entry_id: str
    kind: ActivityKind
    store_id: str
    occurred_at: datetime
    status: str
    scheduled_for: datetime | None = None
    case_id: str | None = None
    approval_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ActivityKind) or not _ENTRY_ID.fullmatch(self.entry_id):
            raise InvalidValue("activity requires its closed kind and stable source ID")
        _uuid(self.entry_id.rsplit(":", 1)[-1], "activity source")
        _uuid(self.store_id, "activity store")
        _aware(self.occurred_at, "activity time")
        if self.case_id is not None:
            _uuid(self.case_id, "activity case")
        if self.approval_id is not None:
            if not re.fullmatch(r"(?:proposal|approval):[0-9a-f-]{36}", self.approval_id):
                raise InvalidValue("activity approval link is outside the reviewed queue")
            _uuid(self.approval_id.split(":")[1], "activity approval")
        if self.kind is ActivityKind.FOLLOWUP_SCHEDULED:
            if self.scheduled_for is None or self.status != "active" or self.case_id is None:
                raise InvalidValue("scheduled activity requires an actual active promise")
            _aware(self.scheduled_for, "activity appointment")
            if self.scheduled_for <= self.occurred_at:
                raise InvalidValue("scheduled activity must preserve its future appointment")
        elif self.scheduled_for is not None:
            raise InvalidValue("only an actual promise carries a scheduled time")
        allowed = {
            ActivityKind.AUDIT: {"recorded"},
            ActivityKind.RUN_FINISHED: {str(status) for status in TERMINAL_STATES},
            ActivityKind.CASE_ACTIVE: set(_CASE_LABELS),
            ActivityKind.FOLLOWUP_SCHEDULED: {"active"},
            ActivityKind.APPROVAL_PENDING: {"pending"},
            ActivityKind.OWNER_QUESTION: {"pending"},
        }
        if self.status not in allowed[self.kind]:
            raise InvalidValue("activity status is outside its actual source lifecycle")
        if (self.kind is ActivityKind.APPROVAL_PENDING) != (self.approval_id is not None):
            raise InvalidValue("only current pending approvals carry an approval link")

    @property
    def label(self) -> str:
        if self.kind is ActivityKind.CASE_ACTIVE:
            return _CASE_LABELS[self.status]
        if self.kind is ActivityKind.RUN_FINISHED:
            return _RUN_LABELS[self.status]
        return {
            ActivityKind.AUDIT: "매니저 활동을 기록했어요.",
            ActivityKind.FOLLOWUP_SCHEDULED: "다음 확인을 예약했어요.",
            ActivityKind.APPROVAL_PENDING: "승인을 기다리고 있어요.",
            ActivityKind.OWNER_QUESTION: "점주님의 확인을 기다리고 있어요.",
        }[self.kind]


@dataclass(frozen=True, slots=True)
class ActivityPosition:
    occurred_at: datetime
    entry_id: str


@dataclass(frozen=True, slots=True)
class ActivityReadPage:
    items: tuple[ActivityEntry, ...]
    has_more: bool


@dataclass(frozen=True, slots=True)
class ActivityPage:
    items: tuple[ActivityEntry, ...]
    next_cursor: str | None
    as_of: datetime
