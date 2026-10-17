"""The model selects only recorded sources and an exact physical quantity."""

import json
from decimal import Decimal

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_inventory import ManagerInventory
from src.domain.entities.manager_inventory import (
    InventoryApportionRequest,
    InventoryReallocationRequest,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id

TOOL_NAME = "manager_apportion_received_stock"
REALLOCATION_TOOL_NAME = "manager_reallocate_pending_stock"


class InventoryApportionArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    demand_id: str = Field(min_length=36, max_length=36)
    source_receipt_id: str = Field(min_length=36, max_length=36)
    quantity: str = Field(min_length=1, max_length=32, description="입고 원래 단위의 정확한 수량")
    runtime: ToolRuntime[StoreOsContext]


def build_manager_inventory_tool(service: ManagerInventory, *, context: RunContext) -> BaseTool:
    def apportion(
        demand_id: str,
        source_receipt_id: str,
        quantity: str,
        runtime: ToolRuntime[StoreOsContext],
    ) -> str:
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("inventory runtime differs from the bound store")
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("inventory assignment requires its injected call identity")
        try:
            request = InventoryApportionRequest(demand_id, source_receipt_id, Decimal(quantity))
        except (InvalidValue, ArithmeticError, ValueError) as exc:
            return json.dumps(
                {"outcome": "refused", "reason": "invalid_request", "message": str(exc)}
            )
        return json.dumps(service.apportion(context, request, call_id), ensure_ascii=False)

    return StructuredTool.from_function(
        func=apportion,
        name=TOOL_NAME,
        args_schema=InventoryApportionArguments,
        description="실제 입고 기록의 배정되지 않은 잔량을 필요한 수요에 배정합니다. "
        "배정량은 현재 가용 실재고 안에서 수요 마감까지 예약합니다(최대 14일). "
        "이미 사용·폐기됐거나 다른 수요가 예약한 재고를 다시 배정하지 않습니다. "
        "먼저 재고 수요 "
        "조회로 정확한 수요·입고 ID와 남은 물량을 읽습니다. 별도의 여유 입고 자동 배정 위임이 "
        "있을 때만 처리하며 수량 단위는 원래 입고 전표에서 정합니다. 주문·공급자 연락·새 재고 "
        "입고는 발생하지 않습니다. outcome이 apportioned일 때만 배정했다고 말하고, "
        "품절·폐기 감소나 사업 목표 달성을 추정하지 않습니다. refused이면 이유를 확인하고 "
        "같은 요청을 반복하지 않습니다.",
    )


class InventoryReallocationArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    source_allocation_id: str = Field(min_length=36, max_length=36)
    target_demand_id: str = Field(min_length=36, max_length=36)
    expected_pending_quantity: str = Field(
        min_length=1,
        max_length=32,
        description="조회한 현재 할당의 order.reallocatable_pending_quantity 전체, 변경 감지용",
    )
    transfer_quantity: str | None = Field(
        default=None,
        min_length=1,
        max_length=32,
        description="이번에 옮길 양. 조회 잔량 이내이며 생략하면 전체를 옮깁니다.",
    )
    runtime: ToolRuntime[StoreOsContext]


def build_manager_reallocation_tool(service: ManagerInventory, *, context: RunContext) -> BaseTool:
    def reallocate(
        source_allocation_id: str,
        target_demand_id: str,
        expected_pending_quantity: str,
        runtime: ToolRuntime[StoreOsContext],
        transfer_quantity: str | None = None,
    ) -> str:
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("inventory runtime differs from the bound store")
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("pending assignment requires its injected call identity")
        try:
            request = InventoryReallocationRequest(
                source_allocation_id,
                target_demand_id,
                Decimal(expected_pending_quantity),
                Decimal(transfer_quantity) if transfer_quantity is not None else None,
            )
        except (InvalidValue, ArithmeticError, ValueError) as exc:
            return json.dumps(
                {"outcome": "refused", "reason": "invalid_request", "message": str(exc)}
            )
        return json.dumps(
            service.reallocate(context, request, call_id), ensure_ascii=False, default=str
        )

    return StructuredTool.from_function(
        func=reallocate,
        name=REALLOCATION_TOOL_NAME,
        args_schema=InventoryReallocationArguments,
        description="현재 업무 수요에 늦게 도착할 주문 잔량을 같은 품목·단위의 뒤 기간 수요에 "
        "배분합니다. expected_pending_quantity는 조회 잔량 전체이고 transfer_quantity는 이번 "
        "배분량입니다. 일부만 옮긴 뒤 다시 조회한 잔량으로 다음 수요에 이어 배분할 수 있습니다. "
        "두 수요·원래 주문·최신 납기를 먼저 조회합니다. "
        "이미 배분한 미입고도 최신 납기가 현재 수요 마감보다 다시 늦어지면 재이동합니다. "
        "source_allocation_id에는 조회한 현재 할당 ID를 보냅니다. "
        "물리 원천 주문 ID로 바꾸지 않습니다. "
        "실제 주문이 발주안보다 줄었다면 정정으로 해제한 양을 제외한 현재 잔량만 보냅니다. "
        "늘었다면 추가 주문을 포함하고, 취소됐다면 취소량을 제외한 현재 "
        "order.reallocatable_pending_quantity를 보냅니다. 해제된 옛 할당을 다시 열지 않습니다. "
        "할당의 pending_quantity와 다를 수 있습니다. 두 수량을 구별해 설명합니다. "
        "별도 미입고 재배분 위임이 필요합니다. 주문·연락·실제 입고는 만들지 않으며 원래 수요의 "
        "부족분을 채운 것도 아닙니다. outcome이 reallocated일 때만 옮겼다고 말합니다. "
        "두 수요를 다시 확인하고 원래 업무의 남은 부족분을 계속 처리합니다. "
        "refused이면 현재 근거를 확인하고 같은 요청을 반복하지 않습니다.",
    )
