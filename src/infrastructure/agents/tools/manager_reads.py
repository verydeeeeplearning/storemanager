"""실행 run과 접수자에 결속한 조사 도구. 부모 전용 KernelToolMiddleware 없이도 실행합니다."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date
from typing import Any
from uuid import UUID

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied, ToolPolicyDenied
from src.domain.interfaces.ports import ExternalEffect, RunContext, ToolCallEnvelope, ToolResult
from src.domain.services.manager_workload_catalog import MANAGER_TOOL_NAMES, MANAGER_WORKLOAD_ROUTES
from src.infrastructure.agents.manager_action_choice import (
    AuthorizedManagerChoice,
    manager_selection_id,
)
from src.infrastructure.agents.middleware.manager_privacy import sanitize_manager_text_data
from src.infrastructure.agents.quota_wrap_up import QuotaWrapUp, quota_turn_key
from src.infrastructure.kernel.policy_hook import (
    PolicyBoundExecutor,
    StaticToolPolicyGateway,
    ToolPolicyViolation,
)
from src.infrastructure.observability.tracing_tools import TracingToolExecutor
from src.infrastructure.runtime.tool_execution import _projected_result

_FEATURES = {
    name: route.feature_id
    for route in MANAGER_WORKLOAD_ROUTES.values()
    for name in (route.context_tool, route.compute_tool)
    if name is not None
}
_DESCRIPTIONS = {
    "manager_schedule_context": (
        "현재 매장의 근무표, 결원별 최신 회신 상태와 가능 시간을 읽습니다. "
        "각 responses 항목은 후보별 최신 상태입니다. "
        "교체된 이전 회신 수와 최신 사건 시각을 포함합니다. "
        "회신과 선정 제안은 실제 근무 배정이나 출근 확인이 아닙니다. "
        "coverage와 blocking_inputs는 주간 초안의 상태이며 회신 누락을 뜻하지 않습니다. "
        "확인된 회신 범위에서만 판단하고, 미회신자와 전체 후보의 가능 여부는 추정하지 않습니다. "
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
    "manager_inventory_context": (
        "view를 생략하면 수요 ID·수요 커서가 있을 때 수요 장부를, 그 외에는 재고를 읽습니다. "
        "demands로 두면 같은 매장의 수요·공급 장부를 읽습니다. "
        "특정 수요의 업무에서는 demand_id를 바로 읽습니다. 다른 기간 수요를 찾을 때도 "
        "원래 수요의 정확한 sku를 넣어 demands를 조회합니다. 해당 품목을 찾았으면 "
        "전 매장 목록의 다른 품목까지 이어 읽지 않습니다. "
        "sku는 조회 결과나 점주 원문의 전체 품목명을 그대로 씁니다. 일부 글자만 보내지 않습니다. "
        "demands에서는 실제 입고, 수락된 미입고, 확인 전 물량, "
        "배정되지 않은 늦은 공급을 구별합니다. "
        "목록의 demand_id를 지정하면 해당 수요의 할당과 최근 수기 확인·입고 근거를 읽습니다. "
        "목록은 next_after_demand_id를 after_demand_id로 이어 읽고, "
        "수요 상세의 할당은 next_after_allocation_id를 after_allocation_id로 이어 읽습니다. "
        "이어 읽을 때 직전 state_ref를 expected_state_ref로 보냅니다. "
        "request_status=source_changed면 이전 페이지를 버리고 restart_query로 다시 읽습니다. "
        "이때 빈 items는 수요가 없다는 뜻이 아닙니다. "
        "view·sku·demand_id 필터를 바꾸면 이전 커서와 expected_state_ref를 빼고 "
        "첫 페이지부터 읽습니다. truncated·allocations_truncated와 "
        "receipts_truncated·supplier_events_truncated는 확인한 범위를 제한합니다. "
        "fulfilled는 필요 기간 내 입고 충족이며 품절·폐기 개선을 뜻하지 않습니다. "
        "demand_timing은 그 수요에 연결된 공급만 정확한 마감과 대조합니다. "
        "received_and_pending_quantity는 받은 양과 미입고 점유의 합계이며 미입고량이 아닙니다. "
        "pending_quantity가 아직 받지 못한 점유량입니다. 재배분 전후에는 이 값을 비교합니다. "
        "원래 주문의 reallocatable_pending_quantity는 실제 추가 주문까지 포함한 전체 미입고입니다. "
        "예를 들어 수요 점유 잔량 5kg과 추가 주문 2kg을 합쳐 7kg을 옮길 수 있습니다. "
        "recorded_order_quantity는 직접 기록한 주문량이며 공급자 수락량이 아닙니다. "
        "수락 확인은 recorded_supplier_accepted_quantity와 그 단위·시각·근거를 읽습니다. "
        "수락 확인이 없으면 null이며 주문량으로 채우지 않습니다. 수락량은 입고를 포함한 "
        "누적 기록이고 취소 이후의 현재 미입고는 원장의 confirmed_pending_quantity로 확인합니다. "
        "일반 7일 재고 계산 안에 들어도 이 수요 마감에는 늦을 수 있습니다. "
        "마감 후·예정일 미확인·예정 시각 경과 물량은 마감 전 충족이 아니며 기존 점유는 유지합니다. "
        "수기 주문·수락 사실은 공급자 시스템의 수신증이 아닙니다. "
        "입고 이력의 unassigned_receipt_quantity_limit은 전표상 미배정 한도이며 "
        "현재 가용 재고가 아닙니다. stock의 가용량과 함께 대조합니다. "
        "실제 배정 결과의 reservation_ref가 있어야 해당 물량의 예약을 확인한 것입니다. "
        "입고 근거의 source_ref와 공급자 확인 근거를 구별하며 입력 채널을 추정하지 않습니다. "
        "품목 이름을 알면 sku로 그 품목을 조회합니다. "
        "stock에서 sku를 생략하면 최대 50개를 읽되 응답 크기에 맞춰 줄입니다. "
        "truncated=true이면 전체 매장 재고를 확인한 것으로 보고하지 않습니다. "
        "next_after_sku가 있으면 그 값을 after_sku에, state_ref를 expected_state_ref에 넣어 "
        "다음 페이지를 읽습니다. 마지막 페이지까지 같은 state_ref여야 한 번의 전체 점검입니다. "
        "근거가 바뀌어 거절되면 첫 페이지부터 다시 읽습니다. "
        "현재 매장의 실사·입출고를 대조한 가용 재고와 발주 계산을 읽습니다. "
        "예측 기간·자료 품질·실제 오차를 구별합니다. "
        "inclusion_unknown은 실사 포함 여부를 모르는 이동입니다. "
        "빈 자료를 재고 0으로 보지 않습니다. 옛 confidence는 입력 품질이며 정확도가 아닙니다. "
        "daily_expected_units는 하루 평균이고 period_actual_units는 대상 기간 전체 합계입니다. "
        "예측의 매장 전체 수요와 품목별 실제 발주 필요량을 구별합니다. "
        "snapshot_quantity는 실사 수량, movement_net_quantity는 이후 입출고 순증감입니다. "
        "known_on_hand_quantity는 이동 반영 후 보유량입니다. "
        "reserved_quantity는 현재 업무를 포함해 수요에 배정한 실물 예약의 합계입니다. "
        "available_stock_to_use는 보유량에서 예약량을 뺀 가용량이며 실사 수량이 아닙니다. "
        "recorded_order_balance_quantity는 수기 주문·공급자 기록의 "
        "아직 도착하지 않은 잔량입니다. "
        "여기에는 취소 뒤 늦게 수락돼 수요에 배정되지 않은 잠재 공급도 들어갑니다. "
        "이 값을 확정 미입고나 충족량으로 부르지 않습니다. "
        "수요에 배정된 확정 미입고는 demands의 confirmed_pending_quantity로만 확인합니다. "
        "할당의 supply_state=settled이면 전부 입고·해제돼 현재 대기 물량이 없습니다. "
        "날짜는 projection_business_date와 관측 시각의 서울 시간대를 따릅니다. "
        "점주에게는 내부 코드 대신 쉬운 한국어와 백분율로 설명합니다. "
        "발주 후보는 공급자 주문·수락·입고나 품절 개선의 증거가 아닙니다."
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
        authorized_choice: AuthorizedManagerChoice | None = None,
        tracer: Any | None = None,
        quota_wrap_up: QuotaWrapUp | None = None,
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
        executor = PolicyBoundExecutor(gateway)
        self._executor = (
            TracingToolExecutor(executor, tracer, lambda _call: ctx)
            if tracer is not None
            else executor
        )
        self._authorized_choice = authorized_choice
        self._quota_wrap_up = quota_wrap_up

    def call(  # noqa: PLR0913
        self,
        name: str,
        arguments: Mapping[str, Any],
        call_id: str,
        *,
        selection_id: str | None = None,
        turn_key: str | None = None,
    ) -> str:
        self._assert_runnable()
        if name not in MANAGER_TOOL_NAMES:
            raise PermissionDenied("tool is outside the manager observation routes")
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("read tool requires its actual runtime call identity")
        spec = self._gateway.registry.resolve(name, "mgr01")
        if spec is None or spec.external_effect is not ExternalEffect.NONE:
            raise PermissionDenied("manager observation spec is unavailable")
        canonical_arguments = dict(arguments)
        if name == "manager_inventory_context":
            for key, length in (
                ("sku", 200),
                ("after_sku", 200),
                ("expected_state_ref", 64),
                ("view", 10),
                ("demand_id", 36),
                ("after_demand_id", 36),
                ("after_allocation_id", 36),
            ):
                if key not in canonical_arguments:
                    continue
                value = canonical_arguments[key]
                if not isinstance(value, str) or not value.strip() or len(value) > length:
                    raise InvalidValue("inventory read selector is invalid")
            if "after_sku" in canonical_arguments and (
                "expected_state_ref" not in canonical_arguments or "sku" in canonical_arguments
            ):
                raise InvalidValue("inventory continuation requires its previous state reference")
            demand_keys = {"demand_id", "after_demand_id", "after_allocation_id"}
            for key in demand_keys.intersection(canonical_arguments):
                value = canonical_arguments[key]
                try:
                    valid = str(UUID(value)) == value
                except (ValueError, TypeError, AttributeError):
                    valid = False
                if not valid:
                    raise InvalidValue("inventory demand selector requires a canonical UUID")
            if "view" not in canonical_arguments and demand_keys.intersection(canonical_arguments):
                canonical_arguments["view"] = "demands"
            view = canonical_arguments.get("view", "stock")
            if view not in {"stock", "demands"}:
                raise InvalidValue("inventory view must be stock or demands")
            if view == "stock" and demand_keys.intersection(canonical_arguments):
                raise InvalidValue("stock view does not accept demand selectors")
            if view == "demands" and "after_sku" in canonical_arguments:
                raise InvalidValue("demand view does not accept a stock continuation")
            if {"after_demand_id", "after_allocation_id"}.intersection(
                canonical_arguments
            ) and "expected_state_ref" not in canonical_arguments:
                raise InvalidValue("demand continuation requires its previous state reference")
        if (
            name not in {"manager_grant_context", "manager_inventory_context"}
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
            if self._authorized_choice is not None:
                if selection_id is None:
                    raise InvalidValue("manager read selection requires its saved model identity")
                choice = self._authorized_choice(name, _arguments, selection_id, call_id)
                if choice is not None:
                    digest = hashlib.sha256(
                        json.dumps(dict(choice), sort_keys=True, ensure_ascii=False).encode()
                    ).hexdigest()
                    ref = f"ref:manager-action-handover:{digest}"
                    return _projected_result(
                        call,
                        payload_ref=ref,
                        projection=choice,
                        provenance_refs=(ref,),
                    )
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
                    **(
                        {
                            f"manager_inventory_{key}": _arguments[key]
                            for key in (
                                "sku",
                                "after_sku",
                                "expected_state_ref",
                                "view",
                                "demand_id",
                                "after_demand_id",
                                "after_allocation_id",
                            )
                            if key in _arguments
                        }
                        if name == "manager_inventory_context"
                        else {}
                    ),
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
            # 한도 거부만 모델에게 마무리 안내로 돌려준다. 원천은 읽지 않았고 거부 기록은 남았다.
            notice = (
                self._quota_wrap_up.notice(exc.reason_code, turn_key or call_id, tool_name=name)
                if self._quota_wrap_up is not None
                else None
            )
            if notice is not None:
                return notice
            raise ToolPolicyDenied(
                "manager read tool was denied by its frozen policy",
                reason_code=exc.reason_code,
            ) from exc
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
    authorized_choice: AuthorizedManagerChoice | None = None,
    tracer: Any | None = None,
    quota_wrap_up: QuotaWrapUp | None = None,
) -> tuple[BaseTool, ...]:
    adapter = ManagerReadToolAdapter(
        ctx=ctx,
        access=access,
        sources=sources,
        gateway=gateway,
        scope=scope,
        assert_runnable=assert_runnable,
        authorized_choice=authorized_choice,
        tracer=tracer,
        quota_wrap_up=quota_wrap_up,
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
                call_id = runtime.tool_call_id or ""
                selection = (
                    manager_selection_id(
                        runtime.state, tool_name=name, tool_call_id=call_id, arguments=arguments
                    )
                    if authorized_choice is not None
                    else None
                )
                return adapter.call(
                    name,
                    arguments,
                    call_id,
                    selection_id=selection,
                    turn_key=quota_turn_key(runtime.state, call_id),
                )

            schema = dict(spec.arguments_schema)
            schema["properties"] = dict(schema.get("properties") or {})
            schema["required"] = list(schema.get("required") or [])
            return StructuredTool.from_function(
                func=read, name=name, description=_DESCRIPTIONS[name], args_schema=schema
            )

        tools.append(build(name, spec))
    return tuple(tools)
