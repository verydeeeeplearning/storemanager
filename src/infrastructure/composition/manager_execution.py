"""One actual scoped manager source/result owner for the API and dispatcher."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.infrastructure.agent_execution.authority import ExecutionAuthority
from src.infrastructure.agent_execution.manager_owner import PostgresManagerExecutionOwner
from src.infrastructure.agent_execution.postgres_dispatch import PostgresDispatchQueue
from src.infrastructure.agent_execution.postgres_ledger import PostgresExecutionLedger
from src.infrastructure.agent_execution.service import ExecutionService
from src.infrastructure.agents.manager_agent import manager_agent_initial_input
from src.infrastructure.agents.manager_runner import _final_answer
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.composition.agent_dispatch import DispatchBindings


@dataclass(frozen=True)
class ManagerExecutionBindings:
    owner: PostgresManagerExecutionOwner
    service: ExecutionService
    queue: PostgresDispatchQueue

    def dispatch(self) -> DispatchBindings:
        def owned(identity: Any) -> None:
            if (identity.tenant_id, identity.actor_id) != (
                self.owner.scope.tenant_id,
                self.owner.scope.actor_id,
            ):
                from src.domain.errors import PermissionDenied

                raise PermissionDenied("manager dispatch differs from its bound actor")

        def service(identity: Any) -> ExecutionService:
            owned(identity)
            return self.service

        def owner(identity: Any) -> PostgresManagerExecutionOwner:
            owned(identity)
            return self.owner

        return DispatchBindings(lambda: (self.queue,), service, owner)


def build_manager_execution(
    *,
    connect: Callable[[], Any],
    scope: Any,
    wakeups: Any,
    client_for: Callable[..., Any],
    signing_key: bytes,
    clock: Callable[[], Any],
    flags: Plan40FeatureFlags,
    store_id: str | None = None,
    resume_from_approval: Callable[..., Any] | None = None,
) -> ManagerExecutionBindings | None:
    if not flags.enabled("AGENT_REMOTE_EXECUTION"):
        return None
    owner = PostgresManagerExecutionOwner(
        connect=connect,
        scope=scope,
        wakeups=wakeups,
        initial_input=manager_agent_initial_input,
        final_answer=_final_answer,
        store_id=store_id,
        resume_from_approval=resume_from_approval,
    )
    ledger = PostgresExecutionLedger(connect, owner.scope)
    authority = ExecutionAuthority(
        key=signing_key, ledger=ledger, current=owner.source.current, clock=clock
    )
    service = ExecutionService(
        authority,
        owner.source,
        client_for,
        completion_for=owner.completed,
        prepare_dispatch=owner.prepare,
    )
    queue = PostgresDispatchQueue(
        connect=connect, scope=owner.scope, identity_for=owner.identity_for, manager_only=True
    )
    return ManagerExecutionBindings(owner, service, queue)
