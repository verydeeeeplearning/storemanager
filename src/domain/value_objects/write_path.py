"""Write-path 상태 머신 (SPEC §5.5). PLAN_01 Phase 1.

proposed ─▶ staged ─▶ ┬ approved ─▶ committed
                      └ rejected
terminal(committed/rejected)은 immutable. test/fakes.WRITE_PATH_TRANSITIONS와 동치.
"""

from __future__ import annotations

from enum import StrEnum

from ..errors import IllegalTransition


class WriteState(StrEnum):
    PROPOSED = "proposed"
    STAGED = "staged"
    APPROVED = "approved"
    COMMITTED = "committed"
    REJECTED = "rejected"


# 합법 전이표 — fakes.WRITE_PATH_TRANSITIONS의 canonical 원본.
WRITE_PATH_TRANSITIONS: dict[WriteState, frozenset[WriteState]] = {
    WriteState.PROPOSED: frozenset({WriteState.STAGED}),
    WriteState.STAGED: frozenset({WriteState.APPROVED, WriteState.REJECTED}),
    WriteState.APPROVED: frozenset({WriteState.COMMITTED}),
    WriteState.COMMITTED: frozenset(),
    WriteState.REJECTED: frozenset(),
}


def can_transition(current: WriteState, target: WriteState) -> bool:
    return target in WRITE_PATH_TRANSITIONS[current]


def transition(current: WriteState, target: WriteState) -> WriteState:
    """합법 전이면 target 반환, 아니면 IllegalTransition."""
    if not can_transition(current, target):
        raise IllegalTransition(f"불법 write-path 전이: {current.value} -> {target.value}")
    return target
