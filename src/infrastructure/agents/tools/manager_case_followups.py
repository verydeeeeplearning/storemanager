"""Native Case commands bind their Case and call identity on the server."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool

from src.application.use_cases.manager_agent_followups import ManagerAgentFollowups
from src.domain.errors import (
    FollowupLoopStopped,
    FollowupScheduleRejected,
    InvalidValue,
    PermissionDenied,
)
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
        injected_call = call_id(runtime)
        try:
            due = datetime.fromisoformat(due_at)
        except (ValueError, TypeError):
            return json.dumps(
                {"status": "refused", "reason": "invalid_check_time", "schedule_saved": False}
            )
        if due.tzinfo is None or due.utcoffset() is None:
            return json.dumps(
                {"status": "refused", "reason": "invalid_check_time", "schedule_saved": False}
            )
        try:
            result = service.schedule_check(context, case_id, due, injected_call)
        except FollowupScheduleRejected as rejected:
            return json.dumps(
                {
                    "status": "refused",
                    "reason": rejected.reason_code,
                    "schedule_saved": False,
                    "earliest_due_at": rejected.earliest_due_at.isoformat(),
                    "retention_expires_at": rejected.retention_expires_at.isoformat(),
                    "can_reschedule": rejected.earliest_due_at < rejected.retention_expires_at,
                }
            )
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
        artifact = next(
            (
                ref
                for ref in reversed(result.evidence_refs)
                if ref.startswith("manager-agent-case-result:")
            ),
            None,
        )
        return json.dumps(
            {
                "case_version": result.version,
                "lifecycle": result.lifecycle.value,
                "artifact_ref": artifact,
            }
        )

    def complete_case(runtime: ToolRuntime[StoreOsContext]) -> str:
        result = service.complete_case(context, case_id, call_id(runtime))
        return json.dumps({"case_version": result.version, "lifecycle": result.lifecycle.value})

    def ask_owner(
        question: str,
        runtime: ToolRuntime[StoreOsContext],
        conflicting_instructions: bool = False,
        question_purpose: Literal["facts", "feedback"] = "facts",
        artifact_ref: str = "",
        expected_interaction_version: int = 0,
    ) -> str:
        if question_purpose == "facts" and not artifact_ref and not expected_interaction_version:
            result = service.ask_owner(
                context,
                case_id,
                question,
                call_id(runtime),
                conflicting_instructions=conflicting_instructions,
            )
            return json.dumps({"case_version": result.version, "lifecycle": result.lifecycle.value})
        result = service.ask_owner(
            context,
            case_id,
            question,
            call_id(runtime),
            conflicting_instructions=conflicting_instructions,
            question_purpose=question_purpose,
            artifact_ref=artifact_ref or None,
            expected_interaction_version=expected_interaction_version or None,
        )
        return json.dumps({"case_version": result.version, "lifecycle": result.lifecycle.value})

    def handover(reason_code: str, runtime: ToolRuntime[StoreOsContext]) -> str:
        result = service.handover(context, case_id, reason_code, call_id(runtime))
        return json.dumps({"case_version": result.version, "lifecycle": result.lifecycle.value})

    definitions = (
        (
            schedule_check,
            "schedule_check",
            "결과 기록의 저장을 확인한 뒤 현재 업무의 다음 확인을 예약합니다. "
            "현재부터 최소 300초 뒤이며 운영 입력의 followup_constraints 보존기한 전이어야 합니다. "
            "수요 마감·납기와 확인 예약 시각을 구별하고 점주가 맡긴 확인 조건·간격을 지킵니다. "
            "refused이면 저장되지 않았습니다. 반환된 시각 범위 안에서 새 요청으로 고칩니다. "
            "current_result_required이면 결과 기록의 저장을 확인한 뒤 예약만 다시 요청합니다. "
            "유효 범위가 없으면 보존기한을 늘리거나 같은 거절 요청을 반복하지 않습니다.",
        ),
        (
            record_result,
            "record_result",
            "현재 업무에서 이미 확인한 결과를 비공개로 기록합니다. "
            "아직 저장하지 않은 다음 확인을 예약 완료라고 기록하지 않습니다. "
            "이 호출의 저장 결과를 받은 뒤 schedule_check를 별도 호출합니다. "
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
            "매장 기록으로 확인할 수 없는 사실을 사장님께 비공개 질문으로 남깁니다. "
            "답변 입력과 재개가 현재 업무로 이어집니다. 일반 답변으로 질문만 쓰면 "
            "업무 질문과 답변 입력란이 만들어지지 않습니다. 이 호출은 현재 실행을 끝내므로 "
            "필요한 결과 기록을 먼저 확인하고 다른 도구와 동시에 호출하지 않습니다. "
            "지시가 충돌하면 conflicting_instructions=true로 확인을 요청합니다. "
            "대화하며 진행인 업무에서 방금 record_result로 저장한 산출물에 의견을 받을 때만 "
            "question_purpose='feedback', artifact_ref=그 결과 참조, "
            "expected_interaction_version=현재 task_interaction 버전을 함께 보냅니다. "
            "승인·발송·연결된 실행이 진행 중이면 선택적 의견 대기를 만들지 않습니다. "
            "이 의견 대기는 사실 부족이나 실행 승인을 대신하지 않습니다.",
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
