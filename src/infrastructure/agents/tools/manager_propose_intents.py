"""Closed model declarations; source, store, producer and call identity stay runtime owned."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from typing import Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt

from src.application.use_cases.autonomous_manager_intents import AutonomousManagerIntents
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_intent import (
    intent_json_metadata,
    intent_preview_hash,
)
from src.domain.entities.manager_recurring_intent import (
    ManagerRecurringIntentPayload,
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id

_ACCEPTED_MESSAGE = (
    "점주가 이 업무의 접수를 미리 위임해 두어 검토 없이 접수했습니다. 접수된 업무로 안내하되 "
    "점주가 직접 확인했다고 말하지 않습니다."
)
_DRAFT_MESSAGE = "검토 초안으로 저장했습니다. 점주가 접수해야 업무가 시작됩니다."
_REFUSAL_MESSAGES = {
    "not_delegated": "이 업무의 접수는 위임되지 않아 검토 초안으로 저장했습니다. 점주가 접수해야 "
    "업무가 시작됩니다.",
    "prohibited": "점주가 이 업무의 자동 접수를 금지해 검토 초안으로 저장했습니다. 점주가 직접 "
    "접수해야 업무가 시작됩니다.",
    "unsupported_feature": "이 기능은 위임 접수를 지원하지 않아 검토 초안으로 저장했습니다. "
    "점주가 접수해야 업무가 시작됩니다.",
}


class ManagerProposalSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    recurrence_seconds: StrictInt = Field(ge=300, le=31_622_400)
    restart_mode: Literal["latest_only"]


class ManagerProposalItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["task", "responsibility", "check"]
    feature_id: Literal["F03", "F05", "F06", "F07"]
    work_summary: str = Field(min_length=1, max_length=2000)
    due_at: AwareDatetime | None = None
    schedule: ManagerProposalSchedule | None = None
    completion_conditions: list[str] = Field(default_factory=list, max_length=20)
    inventory_demand_id: str | None = Field(
        default=None,
        description="F07 TASK의 실제 수요 ID. 지정하면 서버가 수요 충족을 원장으로 검증합니다. "
        "이 경우 completion_conditions는 비워 둡니다. 재고 업무를 제안하기 전에 수요를 조회합니다.",
    )
    business_date: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="F03·F05의 조회 날짜만 입력합니다. F07은 현재 재고 원장이므로 생략합니다.",
    )

    def declaration(self) -> AutonomousIntentDeclaration:
        schedule = self.schedule
        return AutonomousIntentDeclaration(
            kind=AutonomousIntentKind(self.kind),
            feature_id=self.feature_id,
            work_summary=self.work_summary,
            due_at=self.due_at,
            schedule=None
            if schedule is None
            else ManagerResponsibilitySchedule(
                starts_at=schedule.starts_at,
                ends_at=schedule.ends_at,
                recurrence_seconds=schedule.recurrence_seconds,
                restart_mode=ResponsibilityRestartMode(schedule.restart_mode),
            ),
            completion_conditions=tuple(self.completion_conditions),
            business_date=None
            if self.business_date is None
            else date.fromisoformat(self.business_date),
            inventory_demand_id=self.inventory_demand_id,
        )


class ManagerProposalArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    items: list[ManagerProposalItem] = Field(min_length=1, max_length=20)
    goal_title: str | None = Field(default=None, min_length=1, max_length=240)
    runtime: ToolRuntime[StoreOsContext]


def build_manager_propose_intents_tool(
    service: AutonomousManagerIntents, *, context: RunContext
) -> BaseTool:
    def manager_propose_intents(
        items: list[ManagerProposalItem],
        runtime: ToolRuntime[StoreOsContext],
        goal_title: str | None = None,
    ) -> str:
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("manager proposal requires its injected runtime call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("proposal runtime differs from the bound manager store")
        declarations = []
        for index, item in enumerate(items):
            try:
                declarations.append(ManagerProposalItem.model_validate(item).declaration())
            except InvalidValue as exc:
                # 모델이 고칠 수 있는 선언 오류다. 예외로 내보내면 run 전체가 실패해 점주가 답을
                # 받지 못한다. 어느 항목이 왜 안 되는지 알려 다시 내게 한다. 한 항목이라도
                # 틀리면 묶음 전체를 저장하지 않는다.
                return json.dumps(
                    {
                        "status": "rejected",
                        "reason": "invalid_declaration",
                        "item_index": index,
                        "detail": str(exc)[:200],
                        "message": "이 묶음은 저장하지 않았습니다. 해당 항목을 고쳐 전체를 다시 "
                        "제안합니다. 확인(check)에는 명시 시각(due_at)이, 반복 책임에는 유한 "
                        "일정(schedule)이 필요합니다.",
                    },
                    ensure_ascii=False,
                )
        try:
            result = service.propose(
                context,
                declarations=tuple(declarations),
                goal_title=goal_title,
                tool_call_id=call_id,
            )
        except InvalidValue as exc:
            return json.dumps(
                {
                    "status": "rejected",
                    "reason": "invalid_proposal",
                    "detail": str(exc)[:200],
                    "message": "이 묶음은 저장하지 않았습니다. 요청의 길이·수·기간과 조회 근거를 "
                    "확인하고 고친 뒤 다시 제안합니다.",
                },
                ensure_ascii=False,
            )
        accepted_cases = (
            {}
            if result.acceptance is None
            else {item.intent_id: item.case_id for item in result.acceptance.outcomes}
        )
        accepted = result.acceptance is not None
        inventory_cases: list[str] = []
        for draft in result.drafts:
            arguments = draft.payload.tool_arguments or {}
            declaration = arguments.get("autonomous_declaration", {})
            case_id = accepted_cases.get(draft.intent_id)
            if (
                case_id
                and draft.payload.feature_id == "F07"
                and declaration.get("kind") == "task"
                and arguments.get("inventory_objective")
            ):
                inventory_cases.append(case_id)
        return json.dumps(
            {
                "status": "accepted" if accepted else "draft",
                "goal_id": result.goal_id,
                "goal_title": result.title,
                "items": [
                    {
                        "intent_id": draft.intent_id,
                        "draft_version": draft.version,
                        "preview_hash": intent_preview_hash(draft),
                        "kind": (draft.payload.tool_arguments or {})
                        .get("autonomous_declaration", {})
                        .get("kind", draft.payload.kind.value),
                        "feature_id": draft.payload.feature_id,
                        "work_summary": draft.payload.work_summary,
                        "due_at": draft.payload.due_at,
                        "schedule": asdict(draft.payload.schedule)
                        if isinstance(draft.payload, ManagerRecurringIntentPayload)
                        else None,
                        "expires_at": draft.expires_at,
                        "case_id": accepted_cases.get(draft.intent_id),
                    }
                    for draft in result.drafts
                ],
                "review_required": not accepted,
                "acceptance_refusal": result.acceptance_refusal,
                **(
                    {
                        "operational_execution": {
                            "case_ids": inventory_cases,
                            "context": "separate_operational_case",
                            "current_state": "accepted",
                            "authority": "rechecked_at_execution",
                            "instruction": "접수한 업무는 별도 운영 실행에서 현재 권한과 자료를 "
                            "확인해 처리합니다. 대화에 배정 도구가 없다는 이유로 실행 수단이나 "
                            "기능이 없다고 설명하지 않습니다. 현재는 접수 상태로 안내하고 실제 "
                            "완료 여부와 결과는 해당 업무의 기록으로 확인합니다.",
                        },
                    }
                    if inventory_cases
                    else {}
                ),
                "message": _ACCEPTED_MESSAGE
                if accepted
                else _REFUSAL_MESSAGES.get(result.acceptance_refusal or "", _DRAFT_MESSAGE),
            },
            default=intent_json_metadata,
            ensure_ascii=False,
        )

    return StructuredTool.from_function(
        func=manager_propose_intents,
        name="manager_propose_intents",
        args_schema=ManagerProposalArguments,
        description="연결 근거에 맞는 업무·반복 책임·다음 확인 초안을 제안합니다. "
        "한 목표의 항목은 goal_title로 묶고, 반복에는 유한 일정, 확인에는 명시 시각을 넣습니다. "
        "조회 날짜는 business_date에 보존하고 날짜나 근거가 없으면 먼저 질문합니다. "
        "점주가 해당 업무 접수를 미리 위임했으면(<operating_delegations>의 accept_*_work) 같은 "
        "호출에서 접수된 업무가 되고, 그렇지 않으면 검토 초안으로 저장해 점주의 접수 전에는 "
        "실행하지 않습니다. 결과의 status로 구분합니다.",
    )
