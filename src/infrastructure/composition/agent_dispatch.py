"""PLAN76 P5. 기존 원천·실행·결과 소유자의 명시적 조립 없이는 시작하지 않습니다."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.agent_execution.dispatch import (
    AgentDispatchWorker,
    AgentWork,
    ResultOwner,
    WorkQueue,
)
from src.infrastructure.agent_execution.service import ExecutionService
from src.infrastructure.agent_execution.service_scope import ServiceIdentity
from src.infrastructure.api.feature_flags import Plan40FeatureFlags


@dataclass(frozen=True)
class DispatchBindings:
    queues: Callable[[], Sequence[WorkQueue]]
    services: Callable[[ProductIdentity | ServiceIdentity], ExecutionService] | None = None
    owners: Callable[[ProductIdentity | ServiceIdentity], ResultOwner] | None = None
    for_work: Callable[[AgentWork], tuple[ExecutionService, ResultOwner]] | None = None


def build_agent_dispatch_worker(
    *,
    bindings: DispatchBindings | None = None,
    flags: Plan40FeatureFlags | None = None,
    limit: int = 25,
) -> AgentDispatchWorker | None:
    selected = flags or Plan40FeatureFlags.from_env(os.environ)
    if not selected.enabled("AGENT_REMOTE_DISPATCH"):
        return None
    if bindings is None:
        raise RuntimeError(
            "remote dispatch requires canonical sources, execution and result owners"
        )
    return AgentDispatchWorker(
        bindings.queues, bindings.services, bindings.owners, limit, bindings.for_work
    )
