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


class ManagerProposalSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    recurrence_seconds: StrictInt = Field(ge=300, le=31_622_400)
    restart_mode: Literal["latest_only"]


class ManagerProposalItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["task", "responsibility", "check"]
    feature_id: Literal["F03", "F05", "F06"]
    work_summary: str = Field(min_length=1, max_length=2000)
    due_at: AwareDatetime | None = None
    schedule: ManagerProposalSchedule | None = None
    completion_conditions: list[str] = Field(default_factory=list, max_length=20)
    business_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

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
        result = service.propose(
            context,
            declarations=tuple(
                ManagerProposalItem.model_validate(item).declaration() for item in items
            ),
            goal_title=goal_title,
            tool_call_id=call_id,
        )
        return json.dumps(
            {
                "status": "draft",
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
                    }
                    for draft in result.drafts
                ],
                "review_required": True,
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
        "저장은 검토 초안이며 사람의 접수 전에는 실행하지 않습니다.",
    )
