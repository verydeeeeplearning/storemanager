"""PLAN68 K08-A: the tick driver's entry for one mgr01 reassessment run.

The K06 stage claims a due reassessment occurrence and links one run; the same tick's run_tick
drives it here. The consumer only checks the claim and the run, then hands the judgement to the
`ReassessManagerCase` use case, which reads the case, calls the model with real tools and
applies the result.
"""

from __future__ import annotations

from typing import Any

from src.application.use_cases.reassess_manager_case import ReassessManagerCase
from src.domain.interfaces.ports import RunContext
from src.infrastructure.persistence.manager_reassessment_store import (
    PostgresManagerReassessments,
)
from src.infrastructure.runtime.manager_instructions import require_private_reassess_context
from src.infrastructure.runtime.manager_recheck_consumer import require_claimed_run
from src.infrastructure.runtime.tick import DriveOutcome


class ManagerReassessConsumer:
    def __init__(self, *, store: PostgresManagerReassessments, reassess: ReassessManagerCase):
        self._store, self._reassess = store, reassess

    def __call__(self, context: RunContext, claimed: Any, scope: Any) -> DriveOutcome:
        require_private_reassess_context(context)
        require_claimed_run(context, claimed, scope, "reassessment")
        state = self._store.occurrence_state(context)
        if state == "waiting_link":
            return DriveOutcome(done=False, event_name="manager_reassessment_waiting_link")
        if state == "ready":
            self._reassess(context)
        commitment = context.identity.authority_context["manager_wakeup_commitment_id"]
        return DriveOutcome(
            done=True,
            event_name="manager_reassessment_finished",
            payload_ref=f"manager-reassessment:{commitment}",
        )
