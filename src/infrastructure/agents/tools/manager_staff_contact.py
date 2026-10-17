"""Closed model declaration for the one reviewed staff contact of a native Case run."""

from __future__ import annotations

import json

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from src.application.use_cases.manager_staff_contact import ManagerStaffContacts
from src.domain.entities.manager_staff_contact import StaffContactRequest
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id


class ManagerStaffContactArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    vacancy_id: str = Field(min_length=36, max_length=36)
    recipient_ids: list[str] = Field(min_length=1, max_length=10)
    message: str = Field(min_length=1, max_length=2000)
    ends_at: AwareDatetime
    starts_at: AwareDatetime | None = None
    runtime: ToolRuntime[StoreOsContext]


def build_manager_staff_contact_tool(
    service: ManagerStaffContacts, *, context: RunContext
) -> BaseTool:
    def manager_prepare_staff_contact(
        vacancy_id: str,
        recipient_ids: list[str],
        message: str,
        ends_at: AwareDatetime,
        runtime: ToolRuntime[StoreOsContext],
        starts_at: AwareDatetime | None = None,
    ) -> str:
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("staff contact requires its injected runtime call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("staff contact runtime differs from the bound manager store")
        prepared = service.prepare(
            context,
            StaffContactRequest(
                vacancy_id=vacancy_id,
                recipient_ids=tuple(recipient_ids),
                message=message,
                ends_at=ends_at,
                starts_at=starts_at,
            ),
            call_id,
        )
        return json.dumps(
            {
                "status": "pending_approval",
                "preparation_id": prepared.preparation_id,
                "approval_request_id": prepared.approval_request_id,
                "case_version": prepared.case_version,
                "recipient_count": prepared.recipient_count,
                "window_start": prepared.window_start.isoformat(),
                "window_end": prepared.window_end.isoformat(),
                "sent": False,
                "hold_rule": "한국 시간 22:00부터 08:00 전까지는 발송하지 않습니다",
            },
            ensure_ascii=False,
        )

    return StructuredTool.from_function(
        func=manager_prepare_staff_contact,
        name="manager_prepare_staff_contact",
        args_schema=ManagerStaffContactArguments,
        description="접수한 결원 업무의 직원 연락 1건을 준비하고 승인 요청을 만듭니다. "
        "수신자, 문구, 연락 기간을 정확히 적습니다. 이 도구는 발송하지 않으며 "
        "점주 승인 뒤에도 한국 시간 22:00~08:00에는 발송하지 않습니다. "
        "한 번의 실행에서 1회만 부를 수 있고 문구나 대상을 바꾸려면 새 승인이 필요합니다.",
    )
