"""One canonical tick stage: exact source restore, bounded plan, private durable candidate."""

from collections.abc import Callable
from typing import Any

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_plan_preparation import ManagerPlanPreparation
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerIntelligencePort,
    ManagerPlanResultsPort,
    ManagerPlanSourcePort,
    RunContext,
)
from src.infrastructure.runtime.tick import DriveOutcome


class ManagerPlanConsumer:
    def __init__(
        self,
        *,
        source: ManagerPlanSourcePort,
        results: ManagerPlanResultsPort,
        access_for: Callable[[RunContext], ConversationAccess],
        intelligence_for: Callable[
            [RunContext, ManagerPlanPreparation, ConversationAccess], ManagerIntelligencePort
        ],
    ) -> None:
        self._source, self._results, self._access_for, self._intelligence_for = (
            source,
            results,
            access_for,
            intelligence_for,
        )

    def __call__(self, context: RunContext, claimed: Any, scope: Any) -> DriveOutcome:
        if (
            context.identity.run_id != claimed.run_id
            or context.identity.tenant_id != scope.tenant_id
            or not context.lease_owner
            or context.lease_owner != claimed.lease_owner
            or context.run_version != claimed.run_version
        ):
            raise InvalidValue("manager plan consumer claim differs from resolved run")
        access = self._access_for(context)
        prepared = self._source.restore(context, access)
        candidate = self._results.get(prepared, context, access)
        if candidate is None:
            candidate = self._intelligence_for(context, prepared, access).plan(prepared.input)
            if self._source.restore(context, access) != prepared:
                raise PermissionDenied("manager plan source changed during model call")
            self._results.save(prepared, candidate, context, access)
        return DriveOutcome(
            done=True,
            event_name="manager_plan_prepared",
            payload_ref=f"manager-plan-result:{context.identity.run_id}",
        )
