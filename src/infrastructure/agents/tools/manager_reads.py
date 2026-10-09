"""실행 run과 접수자에 결속한 조사 도구. 부모 전용 KernelToolMiddleware 없이도 실행합니다."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date
from typing import Any

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ExternalEffect, RunContext, ToolCallEnvelope, ToolResult
from src.domain.services.manager_workload_catalog import MANAGER_TOOL_NAMES, MANAGER_WORKLOAD_ROUTES
from src.infrastructure.agents.middleware.manager_privacy import sanitize_manager_text_data
from src.infrastructure.kernel.policy_hook import (
    PolicyBoundExecutor,
    StaticToolPolicyGateway,
    ToolPolicyViolation,
)
from src.infrastructure.runtime.tool_execution import _projected_result

_FEATURES = {
    name: route.feature_id
    for route in MANAGER_WORKLOAD_ROUTES.values()
    for name in (route.context_tool, route.compute_tool)
    if name is not None
}
_DESCRIPTIONS = {
    "manager_schedule_context": (
        "현재 매장의 근무표와 공백 근거를 읽습니다. "
        "business_date는 명시 조회 날짜 YYYY-MM-DD입니다. "
        "날짜가 없으면 미확인입니다."
    ),
    "manager_margin_evidence": (
        "현재 매장의 매출·원가 근거와 정본 계산 결과를 읽습니다. "
        "business_date는 명시 조회 날짜 YYYY-MM-DD입니다. 날짜가 없으면 미확인입니다."
    ),
    "manager_margin_compute": (
        "현재 매장의 정본 재무 서비스로 마진을 계산합니다. "
        "business_date는 명시 조회 날짜 YYYY-MM-DD이며 숫자는 연결된 원천을 사용합니다."
    ),
    "manager_grant_context": (
        "현재 매장의 지원사업 원천 신선도와 보존 중인 준비 상태를 읽습니다. 신청하지 않습니다."
    ),
}


class ManagerReadToolAdapter:
    def __init__(  # noqa: PLR0913
        self,
        *,
        ctx: RunContext,
        access: ConversationAccess,
        sources: Any,
        gateway: StaticToolPolicyGateway,
        scope: Any,
        assert_runnable: Callable[[], None],
    ) -> None:
        identity = ctx.identity
        if (
            ctx.capability != "mgr01"
            or identity.auth_type != "platform_service_account"
            or identity.actor_role != "platform_service_account"
            or identity.authority_context.get("manager_stage") != "agent"
            or identity.authority_context.get("acting_for_actor_id") != access.actor_id
            or identity.authority_context.get("acting_for_role") != access.role
            or identity.caller_actor_id != access.actor_id
            or access.tenant_id != identity.tenant_id
            or getattr(scope, "tenant_id", None) != identity.tenant_id
            or identity.store_id not in access.authorized_store_ids
            or access.role not in {"owner", "hq_admin", "store_manager"}
        ):
            raise PermissionDenied("manager read tools require verified current store scope")
        self._ctx, self._access = ctx, access
        self._sources, self._scope = sources, scope
        self._gateway, self._assert_runnable = gateway, assert_runnable
        self._executor = PolicyBoundExecutor(gateway)

    def call(self, name: str, arguments: Mapping[str, Any], call_id: str) -> str:
        self._assert_runnable()
        if name not in MANAGER_TOOL_NAMES:
            raise PermissionDenied("tool is outside the manager observation routes")
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("read tool requires its actual runtime call identity")
        spec = self._gateway.registry.resolve(name, "mgr01")
        if spec is None or spec.external_effect is not ExternalEffect.NONE:
            raise PermissionDenied("manager observation spec is unavailable")
        canonical_arguments = dict(arguments)
        if (
            name != "manager_grant_context"
            and canonical_arguments.get("business_date", ...) is None
        ):
            canonical_arguments.pop("business_date")
        call = ToolCallEnvelope(
            tool_call_id=call_id,
            identity=self._ctx.identity,
            tool_name=name,
            category=spec.category,
            action_risk_tier=spec.action_risk_tier,
            args_schema_ref=spec.args_schema_ref,
            arguments=canonical_arguments,
            idempotency_key=f"manager-read:{self._ctx.identity.run_id}:{call_id}",
            policy_version=self._ctx.identity.policy_version,
            input_schema_hash=spec.input_schema_hash,
        )

        def read(_arguments: Mapping[str, Any]) -> ToolResult:
            query_date = _arguments.get("business_date")
            if query_date is not None:
                try:
                    day = date.fromisoformat(query_date)
                except (TypeError, ValueError):
                    raise InvalidValue("manager query date must be canonical YYYY-MM-DD") from None
                if day.isoformat() != query_date:
                    raise InvalidValue("manager query date must be canonical YYYY-MM-DD")
            # 정책/감사를 지나는 실행 신원은 그대로입니다. 읽기 주체만 접수자로 결속합니다.
            identity = replace(
                self._ctx.identity,
                actor_id=self._access.actor_id,
                actor_role=self._access.role,
                auth_type="on_behalf_of",
                caller_actor_id=self._access.actor_id,
                authority_context={
                    **self._ctx.identity.authority_context,
                    "manager_feature_id": _FEATURES[name],
                    **({"manager_business_date": query_date} if query_date is not None else {}),
                },
            )
            projection = sanitize_manager_text_data(self._sources.read(identity, self._scope))
            encoded = json.dumps(
                projection,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            digest = hashlib.sha256(
                f"{identity.tenant_id}\0{identity.store_id}\0{encoded}".encode()
            ).hexdigest()
            ref = f"state:manager-work-context:{digest}"
            return _projected_result(
                call,
                payload_ref=ref,
                projection=projection,
                provenance_refs=(ref, "ref:tool-projection/schema/manager-context-v1"),
            )

        try:
            result = self._executor.execute(call, self._ctx.policy, read)
        except ToolPolicyViolation as exc:
            raise PermissionDenied("manager read tool was denied by its frozen policy") from exc
        if result.trusted_projection is None:
            raise InvalidValue("manager read tool returned no verified projection")
        return json.dumps(
            dict(result.trusted_projection),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )


def build_manager_read_tools(  # noqa: PLR0913
    *,
    ctx: RunContext,
    access: ConversationAccess,
    sources: Any,
    gateway: StaticToolPolicyGateway,
    scope: Any,
    assert_runnable: Callable[[], None],
) -> tuple[BaseTool, ...]:
    adapter = ManagerReadToolAdapter(
        ctx=ctx,
        access=access,
        sources=sources,
        gateway=gateway,
        scope=scope,
        assert_runnable=assert_runnable,
    )
    tools: list[BaseTool] = []
    for name in MANAGER_TOOL_NAMES:
        spec = gateway.registry.resolve(name, "mgr01")
        if (
            spec is None
            or spec.external_effect is not ExternalEffect.NONE
            or ctx.policy.allowed_tools.get(name) != spec.action_risk_tier.value
            or name in ctx.policy.forbidden_actions
        ):
            continue

        def build(name: str, spec: Any) -> BaseTool:
            def read(runtime: ToolRuntime, **arguments: Any) -> str:
                return adapter.call(name, arguments, runtime.tool_call_id or "")

            schema = dict(spec.arguments_schema)
            schema["properties"] = dict(schema.get("properties") or {})
            schema["required"] = list(schema.get("required") or [])
            return StructuredTool.from_function(
                func=read, name=name, description=_DESCRIPTIONS[name], args_schema=schema
            )

        tools.append(build(name, spec))
    return tuple(tools)
