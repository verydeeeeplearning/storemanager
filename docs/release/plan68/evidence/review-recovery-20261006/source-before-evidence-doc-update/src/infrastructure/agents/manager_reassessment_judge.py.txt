"""PLAN68 K08-A: `ManagerReassessmentJudgePort` over the gateway-bound model and real tools.

The tools come from the same per-run supplier the other runs use (`build_agent_kernel_tools`),
built with the reassessment middleware so every call is authorized, executed and recorded.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, cast

from src.domain.entities.manager_reassessment import ManagerReassessmentInput
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ModelGatewayPort, RunContext, TenantScope
from src.domain.interfaces.ports.manager_reassessment import ReassessmentJudgement
from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence
from src.infrastructure.agents.middleware.manager_reassess_tools import (
    ManagerReassessToolMiddleware,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope


class GatewayManagerReassessmentJudge:
    def __init__(
        self,
        gateway: ModelGatewayPort,
        kernel_tools_for: Callable[[RunContext, Any], tuple[Any, Any]],
        *,
        source_validator: Callable[[RunContext, ManagerReassessmentInput], datetime] | None = None,
    ) -> None:
        if not callable(source_validator):
            raise PermissionDenied("reassessment requires its current source validator")
        self._gateway, self._tools_for = gateway, kernel_tools_for
        self._source_validator = source_validator

    def judge(self, context: RunContext, value: ManagerReassessmentInput) -> ReassessmentJudgement:
        identity = context.identity
        scope = cast(
            TenantScope, GucTenantScope(identity.tenant_id, identity.actor_id, identity.actor_role)
        )
        tools, middleware = self._tools_for(context, scope)
        if middleware is not None and not isinstance(middleware, ManagerReassessToolMiddleware):
            raise PermissionDenied("reassessment tools need their recording policy middleware")
        # 🔒 run 의 도구 공급자는 레지스트리 전체를 만든다. 모델에는 입력의 선택지만 준다.
        offered = {option.name for option in value.tools}
        bound = tuple(tool for tool in tools if tool.name in offered)
        if middleware is not None:
            middleware.limit_to(offered)
        return GatewayManagerIntelligence(
            context,
            self._gateway,
            reassessment_validator=lambda candidate: self._source_validator(context, candidate),
        ).reassess(value, tools=bound, middleware=middleware)
