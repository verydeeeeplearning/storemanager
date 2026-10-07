"""Decision subtypes whose provenance is a reviewed recurring responsibility.

The accepted parent's decision and each round child's copied head name their handoff
(`responsibility_handoff_ref`, `round_handoff_ref`) instead of an accepted single Case one.
"""

from dataclasses import dataclass

from src.domain.entities.manager_next_action import (
    ManagerNextAction,
    NextActionKind,
    NextActionSubjectKind,
)
from src.domain.entities.manager_responsibility import _uuid
from src.domain.errors import InvalidValue


@dataclass(frozen=True, slots=True, kw_only=True)
class ManagerResponsibilityAcceptedDecision(ManagerNextAction):
    responsibility_handoff_ref: str

    def __post_init__(self) -> None:
        ManagerNextAction.__post_init__(self)
        _uuid(self.responsibility_handoff_ref, "responsibility_handoff_ref")
        if (
            self.subject_kind is not NextActionSubjectKind.RESPONSIBILITY
            or self.producer_handoff_ref is not None
            or self.supersedes_decision_id is None
            or self.action_kind is not NextActionKind.RECHECK
            or self.next_check_at is None
            or self.stop_epoch != 0
        ):
            raise InvalidValue(
                "accepted parent requires its own original review and scheduled recheck"
            )


@dataclass(frozen=True, slots=True, kw_only=True)
class ManagerResponsibilityRoundDecision(ManagerNextAction):
    """PLAN68 rounds: a round child's head, copied from the plan frozen at acceptance.

    The round record names the review, the parent epoch and the slot, so the copy needs no
    private draft. 0174 checks the copy against the frozen plan, the round and the child.
    """

    round_handoff_ref: str

    def __post_init__(self) -> None:
        ManagerNextAction.__post_init__(self)
        _uuid(self.round_handoff_ref, "round_handoff_ref")
        if (
            self.subject_kind is not NextActionSubjectKind.CASE
            or self.producer_handoff_ref is not None
            or self.supersedes_decision_id is None
            or self.stop_epoch != 0
        ):
            raise InvalidValue("a round head is a Case copy of one original plan and round")
