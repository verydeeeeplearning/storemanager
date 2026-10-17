"""점주가 대화에서 말한 목표의 성공 기준을 기록하는 도구 (PLAN71 R2, DEC-R03).

모델은 점주 원문에서 그대로 옮긴 문장, 이루려는 지표(primary)와 해치지 말아야 할 지표(guard),
관찰 기간만 선언한다. 매장, 화자, 메시지, 호출 신원, 현재 권한은 서버가 정한다. 인용이 점주의
이 메시지에 없으면 기록하지 않는다. 점주가 말하지 않은 지표를 모델이 더해 넣을 수 없도록 보조
지표는 이 도구가 받지 않는다.

모델이 고칠 수 있는 거절(인용 불일치, 잘못된 값, 기준 버전 충돌, 목표가 여럿)은 예외로 run을
죽이지 않고 구조화된 결과로 돌려준다. 결과의 `outcome`이 `applied`가 아니면 기록했다고 말하지
않아야 한다.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_goal_criteria import OwnerGoalCriteria
from src.domain.entities.manager_goal_criteria import (
    DEFINITION_MAX_LENGTH,
    LABEL_MAX_LENGTH,
    STATEMENT_MAX_LENGTH,
    CriterionOrigin,
    MetricDirection,
    MetricRole,
    OutcomeMetric,
    RevisionRefusal,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.operating_instruction import QuoteNotInSource
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id

TOOL_NAME = "manager_set_goal_outcome"
MAX_OWNER_METRICS = 6

_REFUSAL_MESSAGES = {
    RevisionRefusal.STALE_VERSION: (
        "기준의 버전이 바뀌어 적용하지 않았습니다. 현재 기준을 다시 확인한 뒤 말씀을 반영합니다."
    ),
    RevisionRefusal.NOT_A_REVISION: "현재 기준과 같아 바꾸지 않았습니다.",
}


class OwnerMetricArgument(BaseModel):
    """점주가 말한 지표 하나. 보조 지표는 에이전트만 만들 수 있어 여기에 없다."""

    model_config = ConfigDict(extra="forbid")
    key: str = Field(
        pattern=r"^[a-z][a-z0-9_]{0,63}$",
        description="영문 소문자와 밑줄로 된 지표 이름. 예: stockout_days",
    )
    label: str = Field(min_length=1, max_length=LABEL_MAX_LENGTH, description="점주가 부른 이름")
    role: Literal["primary", "guard"] = Field(
        description="primary는 점주가 이루려는 것, guard는 해치지 말아야 하는 것입니다."
    )
    direction: Literal[
        "decrease_from_baseline", "not_increase_from_baseline", "at_least", "at_most"
    ] = Field(
        description="decrease_from_baseline은 기준값보다 작아야 하고, not_increase_from_baseline은 "
        "기준값보다 커지면 안 되며, at_least는 이상, at_most는 이하입니다."
    )
    reference: Decimal = Field(
        ge=Decimal("-1000000000000"),
        le=Decimal("1000000000000"),
        description="점주가 말했거나 점주의 현재 수치에서 가져온 기준값. 지어내지 않습니다.",
    )
    definition: str = Field(
        min_length=1,
        max_length=DEFINITION_MAX_LENGTH,
        description="이 지표를 어떤 자료로 어떻게 세는지 한 문장",
    )


class ManagerSetGoalOutcomeArguments(BaseModel):
    """🔒 테넌트, 행위자, 역할, 매장, 메시지 필드가 없다. 알 수 없는 필드는 거부한다."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    goal_id: str | None = Field(
        default=None,
        description="기준을 정할 목표. 비우면 점주의 활성 목표가 하나일 때 그 목표를 씁니다.",
    )
    statement_quote: str = Field(
        min_length=1,
        max_length=STATEMENT_MAX_LENGTH,
        description="점주가 이번 메시지에서 성공 기준을 말한 문장을 바꾸지 않고 그대로 옮긴 것",
    )
    metrics: list[OwnerMetricArgument] = Field(min_length=1, max_length=MAX_OWNER_METRICS)
    window_start: date = Field(description="관찰을 시작하는 날(YYYY-MM-DD)")
    window_end: date = Field(description="관찰을 끝내는 날(YYYY-MM-DD). 최대 366일입니다.")
    expected_version: int | None = Field(
        default=None,
        ge=1,
        description="이미 기준이 있으면 지금 기준의 버전. 처음이면 비웁니다.",
    )
    runtime: ToolRuntime[StoreOsContext]


def _body(outcome: str, **fields: object) -> str:
    return json.dumps({"outcome": outcome, **fields}, ensure_ascii=False)


def _metric(raw: OwnerMetricArgument | dict[str, object]) -> OutcomeMetric:
    item = raw if isinstance(raw, OwnerMetricArgument) else OwnerMetricArgument.model_validate(raw)
    return OutcomeMetric(
        key=item.key,
        label=item.label.strip(),
        role=MetricRole(item.role),
        origin=CriterionOrigin.OWNER_STATED,
        direction=MetricDirection(item.direction),
        reference=item.reference,
        definition=item.definition.strip(),
    )


def build_manager_set_goal_outcome_tool(
    service: OwnerGoalCriteria, *, context: RunContext
) -> BaseTool:
    def manager_set_goal_outcome(  # noqa: PLR0913
        statement_quote: str,
        metrics: list[OwnerMetricArgument],
        window_start: date,
        window_end: date,
        runtime: ToolRuntime[StoreOsContext],
        goal_id: str | None = None,
        expected_version: int | None = None,
    ) -> str:
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("goal criteria require the injected runtime call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("goal criteria runtime differs from the bound manager store")
        try:
            change = service.state(
                context,
                goal_id=goal_id,
                statement_quote=statement_quote,
                metrics=tuple(_metric(item) for item in metrics),
                window_start=window_start,
                window_end=window_end,
                expected_version=expected_version,
                tool_call_id=call_id,
            )
        except QuoteNotInSource:
            return _body(
                "rejected",
                reason="statement_quote_not_in_message",
                message="인용한 문장이 점주의 이번 메시지에 없어 기록하지 않았습니다. "
                "점주가 직접 한 말만 성공 기준이 됩니다.",
            )
        except InvalidValue as exc:
            return _body("rejected", reason="invalid_request", message=str(exc))
        except ManagerContractConflict:
            return _body(
                "rejected",
                reason="version_conflict",
                message="기준이 이미 바뀌었거나 같은 호출에서 내용이 달라졌습니다. 현재 기준을 "
                "확인한 뒤 새 호출로 다시 시도합니다.",
            )
        if change.choices:
            return _body(
                "choose_goal",
                goals=[
                    {
                        "goal_id": choice.goal_id,
                        "title": choice.title,
                        "criteria_version": choice.criteria_version,
                    }
                    for choice in change.choices
                ],
                message="기준을 정할 목표가 여러 개입니다. 점주에게 어느 목표인지 확인한 뒤 "
                "goal_id를 넣어 다시 호출합니다.",
            )
        if not change.applied or change.criteria is None:
            refusal = change.refusal or RevisionRefusal.NOT_A_REVISION
            return _body(
                "not_applied",
                reason=refusal.value,
                message=_REFUSAL_MESSAGES.get(refusal, "기준을 바꾸지 않았습니다."),
            )
        return _body(
            "applied",
            goal_id=change.criteria.goal_id,
            criteria_version=change.criteria.version,
            already_recorded=change.replayed,
            message="점주가 말한 기준을 목표에 기록했습니다. 달성 여부는 실제 관측으로만 "
            "판정하며, 아직 달성했다고 말하지 않습니다.",
        )

    return StructuredTool.from_function(
        func=manager_set_goal_outcome,
        name=TOOL_NAME,
        args_schema=ManagerSetGoalOutcomeArguments,
        description="점주가 이번 메시지에서 목표의 성공 기준(이루려는 지표, 해치지 말아야 할 지표, "
        "관찰 기간)을 분명히 말했을 때 그 기준을 목표에 기록합니다. 점주가 말하지 않은 지표나 "
        "기준값을 더하지 않습니다. 이미 기준이 있는 목표를 점주가 정정하면 expected_version에 "
        "현재 버전을 넣습니다. 결과(outcome)가 applied가 아니면 기록했다고 말하지 않습니다.",
    )
