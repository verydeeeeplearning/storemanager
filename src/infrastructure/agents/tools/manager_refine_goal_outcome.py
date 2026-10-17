"""운영 run이 목표의 측정 방법을 다듬는 도구 (PLAN71 R2, DEC-R03).

모델이 고칠 수 있는 것은 두 가지뿐이다. 하나는 점주가 정한 지표를 어떤 자료로 어떻게 세는지에 대한
서술(label, definition)이고, 다른 하나는 보조 지표 추가다. 점주가 말한 목표 문장, 기간, 주 지표와
방어 지표의 기준값, 방향, 삭제는 이 도구가 받지 않으며, 받지 않는 값은 저장 계층과 데이터베이스가
다시 거절한다. 거절은 예외로 run을 죽이지 않고 이유를 담은 결과로 돌려준다.
"""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from typing import Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_goal_criteria import AgentGoalCriteria
from src.domain.entities.manager_goal_criteria import (
    DEFINITION_MAX_LENGTH,
    LABEL_MAX_LENGTH,
    REASON_MAX_LENGTH,
    CriterionOrigin,
    GoalCriteria,
    MetricDirection,
    MetricRole,
    OutcomeMetric,
    RevisionKind,
    RevisionRefusal,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id

TOOL_NAME = "manager_refine_goal_outcome"
MAX_UPDATES = 4
MAX_AUXILIARY = 3

_REFUSAL_MESSAGES = {
    RevisionRefusal.WEAKENS_GOAL: (
        "점주가 말한 기준(목표 문장, 기간, 주 지표와 방어 지표의 기준값과 방향)은 바꿀 수 없어 "
        "적용하지 않았습니다. 바꾸고 싶다면 점주에게 묻습니다."
    ),
    RevisionRefusal.CHANGE_DOES_NOT_MATCH_KIND: (
        "고르신 종류와 다른 내용이 섞여 있어 적용하지 않았습니다. 측정 방법 서술은 "
        "measurement_definition, 보조 지표 추가는 auxiliary_goal로 따로 보냅니다."
    ),
    RevisionRefusal.NOT_A_REVISION: "현재 기준과 같아 바꾸지 않았습니다.",
    RevisionRefusal.STALE_VERSION: "기준이 그사이 바뀌어 적용하지 않았습니다. 다시 확인합니다.",
    RevisionRefusal.AGENT_MAY_NOT_CHANGE_GOAL: "목표 자체는 에이전트가 바꿀 수 없습니다.",
}


class DefinitionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$", description="서술을 고칠 지표의 이름")
    definition: str = Field(
        min_length=1,
        max_length=DEFINITION_MAX_LENGTH,
        description="이 지표를 어떤 자료로 어떻게 세는지 한 문장",
    )
    label: str | None = Field(default=None, max_length=LABEL_MAX_LENGTH)


class AuxiliaryMetric(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    label: str = Field(min_length=1, max_length=LABEL_MAX_LENGTH)
    direction: Literal[
        "decrease_from_baseline", "not_increase_from_baseline", "at_least", "at_most"
    ]
    reference: Decimal = Field(ge=Decimal("-1000000000000"), le=Decimal("1000000000000"))
    definition: str = Field(min_length=1, max_length=DEFINITION_MAX_LENGTH)


class ManagerRefineGoalOutcomeArguments(BaseModel):
    """🔒 테넌트, 행위자, 역할, 매장, 목표 필드가 없다. 목표는 서버가 묶은 Case에서 정한다."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    kind: Literal["measurement_definition", "auxiliary_goal"] = Field(
        description="measurement_definition은 점주가 정한 지표의 측정 서술을 다듬고, "
        "auxiliary_goal은 성공을 정하지 못하는 보조 지표를 더합니다."
    )
    reason: str = Field(
        min_length=1, max_length=REASON_MAX_LENGTH, description="왜 이렇게 다듬는지 한 문장"
    )
    definition_updates: list[DefinitionUpdate] | None = Field(
        default=None, min_length=1, max_length=MAX_UPDATES
    )
    auxiliary_metrics: list[AuxiliaryMetric] | None = Field(
        default=None, min_length=1, max_length=MAX_AUXILIARY
    )
    runtime: ToolRuntime[StoreOsContext]


def _body(outcome: str, **fields: object) -> str:
    return json.dumps({"outcome": outcome, **fields}, ensure_ascii=False)


def _definition_builder(updates: list[DefinitionUpdate]):
    def build(current: GoalCriteria) -> GoalCriteria:
        wanted = {
            item.key: item
            for item in (
                u if isinstance(u, DefinitionUpdate) else DefinitionUpdate.model_validate(u)
                for u in updates
            )
        }
        unknown = set(wanted) - {metric.key for metric in current.metrics}
        if unknown:
            raise InvalidValue(f"unknown metric keys: {sorted(unknown)}")
        return replace(
            current,
            metrics=tuple(
                replace(
                    metric,
                    definition=wanted[metric.key].definition.strip(),
                    label=(wanted[metric.key].label or metric.label).strip(),
                )
                if metric.key in wanted
                else metric
                for metric in current.metrics
            ),
        )

    return build


def _auxiliary_builder(additions: list[AuxiliaryMetric]):
    def build(current: GoalCriteria) -> GoalCriteria:
        added = tuple(
            OutcomeMetric(
                key=item.key,
                label=item.label.strip(),
                role=MetricRole.AUXILIARY,
                origin=CriterionOrigin.AGENT_DEFINED,
                direction=MetricDirection(item.direction),
                reference=item.reference,
                definition=item.definition.strip(),
            )
            for item in (
                a if isinstance(a, AuxiliaryMetric) else AuxiliaryMetric.model_validate(a)
                for a in additions
            )
        )
        return replace(current, metrics=(*current.metrics, *added))

    return build


def build_manager_refine_goal_outcome_tool(
    service: AgentGoalCriteria, *, context: RunContext
) -> BaseTool:
    def manager_refine_goal_outcome(  # noqa: PLR0913
        kind: Literal["measurement_definition", "auxiliary_goal"],
        reason: str,
        runtime: ToolRuntime[StoreOsContext],
        definition_updates: list[DefinitionUpdate] | None = None,
        auxiliary_metrics: list[AuxiliaryMetric] | None = None,
    ) -> str:
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("goal refinement requires its injected runtime call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("goal refinement runtime differs from the bound manager store")
        revision = RevisionKind(kind)
        if revision is RevisionKind.MEASUREMENT_DEFINITION:
            if not definition_updates or auxiliary_metrics:
                return _body(
                    "rejected",
                    reason="invalid_request",
                    message="measurement_definition에는 definition_updates만 보냅니다.",
                )
            build = _definition_builder(definition_updates)
        else:
            if not auxiliary_metrics or definition_updates:
                return _body(
                    "rejected",
                    reason="invalid_request",
                    message="auxiliary_goal에는 auxiliary_metrics만 보냅니다.",
                )
            build = _auxiliary_builder(auxiliary_metrics)
        try:
            change = service.refine(
                context, kind=revision, build=build, reason=reason.strip(), tool_call_id=call_id
            )
        except InvalidValue as exc:
            return _body("rejected", reason="invalid_request", message=str(exc))
        except ManagerContractConflict:
            return _body(
                "rejected",
                reason="call_changed",
                message="같은 도구 호출에서 내용이 달라졌습니다. 새 개정은 새 호출로 보냅니다.",
            )
        if not change.applied or change.criteria is None:
            refusal = change.refusal or RevisionRefusal.NOT_A_REVISION
            return _body(
                "not_applied",
                reason=refusal.value,
                message=_REFUSAL_MESSAGES[refusal],
            )
        return _body(
            "applied",
            criteria_version=change.criteria.version,
            already_recorded=change.replayed,
            message="측정 방법을 기록했습니다. 점주가 정한 기준은 그대로이며, 달성 여부는 "
            "실제 관측으로만 판정합니다.",
        )

    return StructuredTool.from_function(
        func=manager_refine_goal_outcome,
        name=TOOL_NAME,
        args_schema=ManagerRefineGoalOutcomeArguments,
        description="맡은 업무의 목표에서 점주가 정한 지표를 세는 방법이 불분명할 때 그 서술을 "
        "더 분명히 하거나(measurement_definition), 성공을 정하지 않는 보조 지표를 "
        "더합니다(auxiliary_goal). 점주가 말한 목표 문장, 기간, 기준값, 방향은 바꿀 수 없고 "
        "지표를 지울 수도 없습니다. 결과(outcome)가 applied가 아니면 바뀌었다고 말하지 않습니다.",
    )
