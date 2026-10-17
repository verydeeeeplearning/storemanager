"""폭주 제동 middleware. 같은 호출이나 진전 없는 차례가 정책 값만큼 이어지면 run 을 멈춘다.

PLAN: PLAN_70 Phase 4 (4.15, 4.17) · D-15

## 결함

정책의 `max_repeated_tool_calls`(기본 30)와 `max_no_progress_turns`(기본 20)는 run 문맥까지
옮겨졌지만 그 값을 읽어 정지를 판정하는 코드가 없었다. 값은 '남은 유일한 runaway 제동'으로
소개됐지만 실제로는 아무것도 막지 못했고, 값의 존재만 재던 시험이 그 거짓을 초록으로 가렸다.
모델이 같은 호출을 되풀이하면 모델 호출 상한(400)까지 비용을 쓰고서야 멈췄다.

## 동작

- **같은 호출 반복.** 같은 도구를 같은 인자로 연속으로 `max_repeated_tool_calls` 번까지 허용하고
  그다음 요청에서 멈춘다. 호출 순서는 한 메시지 안의 병렬 호출까지 펼쳐서 센다. 다른 호출이 하나라도
  끼면 연속이 끊긴다. 인자는 키 순서를 정규화해 비교한다.
- **진전 없는 차례.** 한 차례는 모델이 낸 도구 호출 묶음과 그 결과다. 같은 호출과 같은 결과가
  `max_no_progress_turns` 번 이어진 뒤에 모델이 같은 호출을 다시 요청하면 멈춘다. 결과가 달라지면
  진전이 있는 것으로 본다. 결과가 같으면 이 제동이 반복 제동(기본 30)보다 먼저 걸린다.
- **하위 에이전트 호출 수.** 한 run 이 `task` 를 `max_subagent_calls` 번까지 허용하고 그다음
  요청에서 멈춘다(정책 `max_subagents`, P71 loop). 설명을 바꿔 가며 부르면 위 두 제동을 피하므로
  인자와 상관없이 횟수만 센다. 한 메시지 안의 병렬 호출도 각각 센다.
- 멈춤은 `RepeatedToolCallLimitReachedError` / `NoProgressLimitReachedError` /
  `SubagentCallLimitReachedError` 로 알린다. 모두 `RunLimitReachedError` 라서 `AgentGraphDriver` 가
  일반 실패로 살균하지 않고 한도 종류를 종료 사유와 감사 기록에 남긴다.

## 설계 선택

- 계수는 `state["messages"]` 에서 매번 유도한다. 체크포인트에 쌓인 메시지를 읽으므로 조각 한도
  (`recursion_limit`)와 승인 재개를 건너 누적되고, 새 상태 채널이 필요 없다.
- `wrap_tool_call` 에서 구현한다. `before_model`/`after_model` 은 그래프 노드를 하나 더해 모델
  호출당 단계 수를 늘리고, 그러면 `recursion_limit` 조각 크기를 다시 계산해야 한다.
- 값이 0 이하이거나 없으면 조립을 실패시킨다. 0 을 '제동 없음'으로 읽으면 폭주 제동이 조용히 꺼진다.

## 한계

`store_id` 인자는 비교에서 뺀다(`TenantScopeMiddleware` 가 덮어쓰는 값이다). 나머지 인자가 조금씩
달라지는 루프(예를 들어 질의 문장을 매번 바꾸는 경우)는 잡지 못한다. 그것은 모델 호출
상한(400)과 게이트웨이 예산이 끝낸다. 이 제동은 같은 호출의 되풀이만 잡는다.

위치는 `RunAuthorityMiddleware` 바로 뒤다. 중지 요청이 폭주 제동보다 먼저 반영된다.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langgraph.types import Command

from src.domain.agents.errors import (
    NoProgressLimitReachedError,
    RepeatedToolCallLimitReachedError,
    SubagentCallLimitReachedError,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RuntimeControlKnobs
from src.domain.services.loop_limits import WorkKind, run_limits
from src.infrastructure.agents.middleware.tenant_scope import STORE_ID_ARG

SUBAGENT_TOOL = "task"
"""deepagents 가 하위 에이전트를 부르는 도구 이름."""


@dataclass(frozen=True)
class _Call:
    call_id: str
    signature: str


@dataclass(frozen=True)
class _Turn:
    """모델이 한 번에 낸 도구 호출 묶음과 그 결과."""

    calls: tuple[str, ...]
    call_ids: tuple[str, ...]
    results: tuple[str, ...]


def _signature(call: Any) -> str:
    """도구 이름과 정규화한 인자. 키 순서가 달라도 같은 호출이다.

    `store_id` 는 뺀다. `TenantScopeMiddleware` 가 실행 직전에 컨텍스트의 매장으로 덮어쓰므로
    모델이 이 값만 바꿔 가며 불러도 실제 호출은 같다. 넣으면 제동을 피하는 길이 된다.
    """
    arguments = {k: v for k, v in (call.get("args") or {}).items() if k != STORE_ID_ARG}
    args = json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)
    return f"{call.get('name', '')}\x00{args}"


def _result_signature(message: ToolMessage) -> str:
    content = json.dumps(message.content, sort_keys=True, ensure_ascii=False, default=str)
    return f"{getattr(message, 'status', 'success')}\x00{content}"


def _ordered_calls(messages: Sequence[BaseMessage]) -> list[_Call]:
    return [
        _Call(call_id=str(call.get("id")), signature=_signature(call))
        for message in messages
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    ]


def _turns(messages: Sequence[BaseMessage]) -> list[_Turn]:
    """도구 호출을 낸 AI 메시지마다 한 차례. 결과가 아직 없는 호출은 빈 문자열로 둔다."""
    turns: list[_Turn] = []
    results_by_id: dict[str, str] = {}
    for message in messages:
        if isinstance(message, ToolMessage):
            results_by_id[str(message.tool_call_id)] = _result_signature(message)
    for message in messages:
        if isinstance(message, AIMessage) and message.tool_calls:
            ids = tuple(str(call.get("id")) for call in message.tool_calls)
            turns.append(
                _Turn(
                    calls=tuple(_signature(call) for call in message.tool_calls),
                    call_ids=ids,
                    results=tuple(results_by_id.get(call_id, "") for call_id in ids),
                )
            )
    return turns


class RunawayBrakeMiddleware(AgentMiddleware[Any, Any]):
    """같은 도구 호출의 되풀이와 진전 없는 차례를 정책 값에서 멈춘다 (`wrap_tool_call`)."""

    def __init__(
        self,
        *,
        max_repeated_tool_calls: int,
        max_no_progress_turns: int,
        max_subagent_calls: int | None = None,
    ) -> None:
        super().__init__()
        for name, value in (
            ("max_repeated_tool_calls", max_repeated_tool_calls),
            ("max_no_progress_turns", max_no_progress_turns),
        ):
            if type(value) is not int or value < 1:
                raise InvalidValue(
                    f"{name} 는 1 이상의 정수여야 한다 (받은 값: {value!r}) - "
                    "값이 없으면 폭주 제동 없이 구동하지 않는다"
                )
        if max_subagent_calls is not None and (
            type(max_subagent_calls) is not int or max_subagent_calls < 1
        ):
            raise InvalidValue(
                "max_subagent_calls 는 1 이상의 정수이거나 None 이어야 한다 "
                f"(받은 값: {max_subagent_calls!r})"
            )
        self._max_repeated = max_repeated_tool_calls
        self._max_no_progress = max_no_progress_turns
        self._max_subagent_calls = max_subagent_calls

    @classmethod
    def from_control(
        cls, control: RuntimeControlKnobs, *, kind: WorkKind = WorkKind.ONLINE_AGENT
    ) -> RunawayBrakeMiddleware:
        """run 문맥의 정책 값에서 만든다. 값이 없으면(0) `InvalidValue` 로 조립이 실패한다.

        하위 에이전트 호출 수는 정책의 `max_subagents` 를 따른다. 0 은 '이 스냅샷에 값이 없다'는
        뜻이지 제한 없음이 아니므로 작업 종류(`loop_limits.RUN_LIMITS`)의 기본값을 쓴다.
        """
        default = run_limits(kind).subagent_tasks
        return cls(
            max_repeated_tool_calls=control.max_repeated_tool_calls,
            max_no_progress_turns=control.max_no_progress_turns,
            max_subagent_calls=control.max_subagents if control.max_subagents > 0 else default,
        )

    @property
    def max_repeated_tool_calls(self) -> int:
        return self._max_repeated

    @property
    def max_no_progress_turns(self) -> int:
        return self._max_no_progress

    @property
    def max_subagent_calls(self) -> int | None:
        return self._max_subagent_calls

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        self._check(request)
        return handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        self._check(request)
        return await handler(request)

    def _check(self, request: ToolCallRequest) -> None:
        messages = list((request.state or {}).get("messages") or ())
        self._check_repeated(messages, request.tool_call)
        self._check_no_progress(messages, request.tool_call)
        self._check_subagents(messages, request.tool_call)

    def _check_subagents(self, messages: Sequence[BaseMessage], current: Any) -> None:
        if self._max_subagent_calls is None or current.get("name") != SUBAGENT_TOOL:
            return
        calls = _ordered_calls(messages)
        current_id = str(current.get("id"))
        position = next(
            (i for i in range(len(calls) - 1, -1, -1) if calls[i].call_id == current_id),
            None,
        )
        if position is None:
            calls.append(_Call(call_id=current_id, signature=_signature(current)))
            position = len(calls) - 1
        used = sum(
            1
            for call in calls[: position + 1]
            if call.signature.split("\x00", 1)[0] == SUBAGENT_TOOL
        )
        if used > self._max_subagent_calls:
            raise SubagentCallLimitReachedError(
                f"하위 에이전트 호출이 {self._max_subagent_calls}번을 넘었습니다. "
                "조사를 끝없이 맡기는 루프를 막으려고 폭주 제동이 실행을 끊습니다."
            )

    def _check_repeated(self, messages: Sequence[BaseMessage], current: Any) -> None:
        calls = _ordered_calls(messages)
        current_id = str(current.get("id"))
        position = next(
            (i for i in range(len(calls) - 1, -1, -1) if calls[i].call_id == current_id),
            None,
        )
        if position is None:
            calls.append(_Call(call_id=current_id, signature=_signature(current)))
            position = len(calls) - 1
        streak = 1
        while (
            position - streak >= 0
            and calls[position - streak].signature == calls[position].signature
        ):
            streak += 1
        if streak > self._max_repeated:
            raise RepeatedToolCallLimitReachedError(
                f"같은 도구 호출 {current.get('name')!r} 가 연속 {self._max_repeated}번을 "
                "넘었습니다. 루프가 수렴하지 않아 폭주 제동이 실행을 끊습니다."
            )

    def _check_no_progress(self, messages: Sequence[BaseMessage], current: Any) -> None:
        turns = _turns(messages)
        current_id = str(current.get("id"))
        pending = next(
            (i for i in range(len(turns) - 1, -1, -1) if current_id in turns[i].call_ids), None
        )
        completed = turns[:pending] if pending is not None else turns
        if not completed:
            return
        last = completed[-1]
        pending_calls = turns[pending].calls if pending is not None else (_signature(current),)
        if pending_calls != last.calls:
            return
        same = 0
        for turn in reversed(completed):
            if turn.calls != last.calls or turn.results != last.results or "" in turn.results:
                break
            same += 1
        if same >= self._max_no_progress:
            raise NoProgressLimitReachedError(
                f"같은 호출과 같은 결과가 {self._max_no_progress}번 이어졌습니다. "
                "진전이 없어 폭주 제동이 실행을 끊습니다."
            )
