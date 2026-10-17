"""Native Case commands bind their Case and call identity on the server."""

from __future__ import annotations

import json
from datetime import datetime

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool

from src.application.use_cases.manager_agent_followups import ManagerAgentFollowups
from src.domain.errors import FollowupLoopStopped, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id


def build_manager_case_tools(
    service: ManagerAgentFollowups, *, context: RunContext
) -> tuple[BaseTool, ...]:
    case_id = context.identity.authority_context.get("manager_case_id")
    if not isinstance(case_id, str) or not case_id:
        raise PermissionDenied("operational tools require their server-bound Case")

    def call_id(runtime: ToolRuntime[StoreOsContext]) -> str:
        value = runtime.tool_call_id
        if not isinstance(value, str) or not value.strip() or len(value) > 200:
            raise InvalidValue("Case tool needs its injected call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("Case tool runtime differs from its frozen store")
        return value

    def schedule_check(due_at: str, runtime: ToolRuntime[StoreOsContext]) -> str:
        try:
            due = datetime.fromisoformat(due_at)
        except (ValueError, TypeError) as exc:
            raise InvalidValue("next check needs an explicit timezone-aware ISO date") from exc
        try:
            result = service.schedule_check(context, case_id, due, call_id(runtime))
        except FollowupLoopStopped as stopped:
            # 진척 없는 후속 확인 고리를 끊고 사람에게 넘겼다. 인계는 이미 커밋됐고
            # 다음 모델 호출 전에 그래프가 끝난다. 예외로 두면 도구 오류로 읽혀
            # 같은 호출을 다시 시도할 수 있다.
            return json.dumps(
                {
                    "status": "needs_takeover",
                    "reason": stopped.reason_code,
                    "case_version": stopped.case_version,
                }
            )
        return json.dumps(
            {"commitment_id": result.commitment_id, "due_at": result.due_at.isoformat()}
        )

    def record_result(summary: str, runtime: ToolRuntime[StoreOsContext]) -> str:
        result = service.record_result(context, case_id, summary, call_id(runtime))
        return json.dumps({"case_version": result.version, "lifecycle": result.lifecycle.value})

    def complete_case(runtime: ToolRuntime[StoreOsContext]) -> str:
        result = service.complete_case(context, case_id, call_id(runtime))
        return json.dumps({"case_version": result.version, "lifecycle": result.lifecycle.value})

    def ask_owner(
        question: str, runtime: ToolRuntime[StoreOsContext], conflicting_instructions: bool = False
    ) -> str:
        result = service.ask_owner(
            context,
            case_id,
            question,
            call_id(runtime),
            conflicting_instructions=conflicting_instructions,
        )
        return json.dumps({"case_version": result.version, "lifecycle": result.lifecycle.value})

    def handover(reason_code: str, runtime: ToolRuntime[StoreOsContext]) -> str:
        result = service.handover(context, case_id, reason_code, call_id(runtime))
        return json.dumps({"case_version": result.version, "lifecycle": result.lifecycle.value})

    definitions = (
        (
            schedule_check,
            "schedule_check",
            "현재 monitoring 업무의 다음 확인을 예약합니다. "
            "미래 300초~366일 범위이며 외부 연락은 하지 않습니다.",
        ),
        (
            record_result,
            "record_result",
            "현재 업무의 확인 결과를 비공개로 기록합니다. "
            "결과 요약만으로 사업 완료를 주장하지 않습니다.",
        ),
        (
            complete_case,
            "complete_case",
            "서버가 정본 근거와 접수한 완료 계약, 필요한 사람 확인을 검사해 현재 업무를 끝냅니다.",
        ),
        (
            ask_owner,
            "ask_owner",
            "현재 업무에서 필요한 판단을 사장님에게 비공개로 묻습니다. "
            "지시가 충돌하면 conflicting_instructions=true로 판단 대기를 기록합니다.",
        ),
        (
            handover,
            "handover",
            "현재 업무를 사람에게 넘기고 관련 실행과 예약을 중지합니다. "
            "사유는 짧은 코드로 전달합니다.",
        ),
    )
    return tuple(
        StructuredTool.from_function(func=func, name=name, description=description)
        for func, name, description in definitions
    )
