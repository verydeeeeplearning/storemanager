"""Append-only attendance correction lifecycle for PLAN_40 F04."""

from __future__ import annotations

from enum import StrEnum

from src.domain.errors import InvalidValue


class AttendanceCorrectionState(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    DISPUTED = "disputed"


class AttendanceCorrectionEvent(StrEnum):
    REQUESTED = "requested"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    DISPUTED = "disputed"


_TRANSITIONS = {
    (None, AttendanceCorrectionEvent.REQUESTED): AttendanceCorrectionState.PENDING,
    (
        AttendanceCorrectionState.PENDING,
        AttendanceCorrectionEvent.APPROVED,
    ): AttendanceCorrectionState.APPROVED,
    (
        AttendanceCorrectionState.PENDING,
        AttendanceCorrectionEvent.REJECTED,
    ): AttendanceCorrectionState.REJECTED,
    (
        AttendanceCorrectionState.PENDING,
        AttendanceCorrectionEvent.WITHDRAWN,
    ): AttendanceCorrectionState.WITHDRAWN,
    (
        AttendanceCorrectionState.APPROVED,
        AttendanceCorrectionEvent.DISPUTED,
    ): AttendanceCorrectionState.DISPUTED,
    (
        AttendanceCorrectionState.REJECTED,
        AttendanceCorrectionEvent.DISPUTED,
    ): AttendanceCorrectionState.DISPUTED,
    (
        AttendanceCorrectionState.DISPUTED,
        AttendanceCorrectionEvent.APPROVED,
    ): AttendanceCorrectionState.APPROVED,
    (
        AttendanceCorrectionState.DISPUTED,
        AttendanceCorrectionEvent.REJECTED,
    ): AttendanceCorrectionState.REJECTED,
}


def transition_attendance_correction(
    current: AttendanceCorrectionState | None,
    event: AttendanceCorrectionEvent,
) -> AttendanceCorrectionState:
    try:
        return _TRANSITIONS[(current, event)]
    except KeyError as exc:
        raise InvalidValue(
            f"invalid attendance correction transition: {current!s} -> {event.value}"
        ) from exc


# ── 행위 자격 술어 (진단 #21 — api affordance/강제 발산 해소) ──
# 화면이 제시하는 액션과 서버가 실제로 허용하는 액션은 **같은 규칙**을 써야 한다.
# 예전에는 엔벨로프가 자체 role×state 매트릭스를 갖고 있어 강제와 어긋났다:
# 동료 건에 '이의제기'가 뜨거나(누르면 403), 점주가 자기 요청을 철회할 권한이 있는데
# 버튼이 없거나, auditor·요청자 본인에게 A2 결재 버튼이 떴다.

DECIDE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
"""A2 정정 결재(승인/반려) 가능 역할."""

WITHDRAW_ROLES = DECIDE_ROLES | {"staff"}
"""정정 철회 가능 역할 — 실제 철회 여부는 '요청자 본인'까지 만족해야 한다."""

ACTION_DISPUTE = "dispute"
ACTION_WITHDRAW = "withdraw"
ACTION_RECORD_A2_DECISION = "record_a2_decision"


def can_dispute_correction(
    *,
    actor_role: str,
    actor_id: str,
    subject_staff_id: str,
    state: AttendanceCorrectionState,
) -> bool:
    """직원 본인이 자기 근태 정정 결과에 이의를 제기할 수 있는가."""
    return (
        actor_role == "staff"
        and actor_id == subject_staff_id
        and state in {AttendanceCorrectionState.APPROVED, AttendanceCorrectionState.REJECTED}
    )


def can_withdraw_correction(
    *,
    actor_role: str,
    actor_id: str,
    requested_by: str,
    state: AttendanceCorrectionState,
) -> bool:
    """요청자 본인이 아직 대기 중인 자기 정정 요청을 철회할 수 있는가."""
    return (
        actor_role in WITHDRAW_ROLES
        and actor_id == requested_by
        and state is AttendanceCorrectionState.PENDING
    )


def can_decide_correction(
    *,
    actor_role: str,
    actor_id: str,
    requested_by: str,
    state: AttendanceCorrectionState,
) -> bool:
    """A2 결재 권한이 있는 제3자가 결재할 수 있는가(maker-checker — 요청자 본인 불가)."""
    return (
        actor_role in DECIDE_ROLES
        and actor_id != requested_by
        and state in {AttendanceCorrectionState.PENDING, AttendanceCorrectionState.DISPUTED}
    )


def available_correction_actions(
    *,
    actor_role: str,
    actor_id: str,
    subject_staff_id: str,
    requested_by: str,
    state: AttendanceCorrectionState,
) -> tuple[str, ...]:
    """이 행위자에게 제시할 정정 액션 — 서버 강제와 동일한 술어로 산출한다."""
    return tuple(
        action
        for allowed, action in (
            (
                can_dispute_correction(
                    actor_role=actor_role,
                    actor_id=actor_id,
                    subject_staff_id=subject_staff_id,
                    state=state,
                ),
                ACTION_DISPUTE,
            ),
            (
                can_withdraw_correction(
                    actor_role=actor_role,
                    actor_id=actor_id,
                    requested_by=requested_by,
                    state=state,
                ),
                ACTION_WITHDRAW,
            ),
            (
                can_decide_correction(
                    actor_role=actor_role,
                    actor_id=actor_id,
                    requested_by=requested_by,
                    state=state,
                ),
                ACTION_RECORD_A2_DECISION,
            ),
        )
        if allowed
    )
