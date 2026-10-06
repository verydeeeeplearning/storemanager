"""PLAN68 rounds: the tick driver's entry for one model-free mgr01 round run.

The consumption stage claims a due parent occurrence and links one run; the same tick's run_tick
drives it here. The consumer only checks the run, then the store opens the child, records the
signed round and the next parent wakeup, and closes the claim in one acceptor transaction.
"""

from __future__ import annotations

from typing import Any

from src.domain.interfaces.ports import RunContext
from src.infrastructure.persistence.manager_responsibility_round_store import (
    PostgresResponsibilityRounds,
)
from src.infrastructure.runtime.manager_instructions import require_private_round_context
from src.infrastructure.runtime.manager_recheck_consumer import require_claimed_run
from src.infrastructure.runtime.tick import DriveOutcome


class ManagerRoundConsumer:
    def __init__(self, *, rounds: PostgresResponsibilityRounds) -> None:
        self._rounds = rounds

    def __call__(self, context: RunContext, claimed: Any, scope: Any) -> DriveOutcome:
        require_private_round_context(context)
        require_claimed_run(context, claimed, scope, "round")
        if self._rounds.open_round(context) == "waiting_link":
            return DriveOutcome(done=False, event_name="manager_round_waiting_link")
        commitment = context.identity.authority_context["manager_wakeup_commitment_id"]
        return DriveOutcome(
            done=True,
            event_name="manager_round_finished",
            payload_ref=f"manager-round:{commitment}",
        )
