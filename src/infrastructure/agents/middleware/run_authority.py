"""실행 확인 middleware. 모델 호출 전과 도구 호출 전에 run 이 아직 구동 가능한지 본다.

PLAN: PLAN_70 Phase 4 (4.4, 4.9) · 설계 §4.5 2번, §4.11 5번

## 결함

중지 요청(`graph_runs.stop_requested_at`)은 `graph.invoke` 가 끝난 뒤에야 `run_tick` 이
소비한다. 그래프 안에는 중지를 읽는 곳이 없어서, 모델 호출이 상한까지 이어지는 동안 중지가
무시되고 중지 뒤에도 도구가 실행될 수 있었다. run 버전(재claim, 승인 만료)도 driver 시작에서
한 번만 확인했다.

## 동작

- `before_model`: 모델을 부르기 **전에** 확인한다. 도구 실행 뒤 루프가 모델로 돌아올 때마다
  실행되므로 모델 호출마다 한 번 확인한다.
- `wrap_tool_call`: **모든** 도구 호출 전에 확인한다. 읽기 도구라도 중지 뒤에 계속 부르면
  비용과 데이터 노출이 생긴다.
- 확인 함수(`assert_runnable`)가 던진 예외는 가공하지 않고 그대로 올린다.
  `RunStopRequested`(중지)와 `VersionUnavailable`(낡은 claim)이 `graph.invoke` 밖으로 나가
  `run_tick` 의 기존 분기(중지 소비, 결정적 실패)에 들어간다. `ToolNode` 는 기본 설정에서
  `wrap_tool_call` 이 던진 예외를 `ToolMessage` 오류로 바꾸지 않고 다시 던진다.

## 확인 함수는 주입한다

이 클래스는 무엇을 확인하는지 모른다. 운영 조립은 `RunContextResolver.resolve` 를 호출하는
함수를 넘긴다(중지를 run 버전보다 먼저 본다). 그래서 이 모듈은 application 계층을 import 하지
않고, Phase 5 가 접수자 권한 확인을 같은 자리에 합칠 수 있다.

## 한계

이미 시작된 모델 호출과 도구 호출은 중단하지 않는다. 반영 시점은 '다음 호출 전'이다.
회사 전체 정지(D-44)는 이 확인에 넣지 않는다. 그것은 승인된 발송 직전에 막는 장치다.

## 단계 수

`before_model` 은 그래프 노드를 하나 더하므로 모델 호출마다 그래프 단계가 1개 늘어난다.
`recursion_limit` 을 정할 때 이 증가를 반영해야 한다.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command


class RunAuthorityMiddleware(AgentMiddleware[Any, Any]):
    """모델 호출 전과 모든 도구 호출 전에 `assert_runnable()` 을 부른다.

    `assert_runnable` 은 run 이 더는 구동 가능하지 않으면 예외를 던지고, 가능하면 `None` 을
    돌려준다. 이 클래스는 예외를 잡지도 바꾸지도 않는다.
    """

    def __init__(self, *, assert_runnable: Callable[[], None]) -> None:
        super().__init__()
        self._assert_runnable = assert_runnable

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        self._assert_runnable()
        return None

    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        # 확인 함수는 동기 DB 조회일 수 있다. 이벤트 루프를 막지 않으려고 스레드로 보낸다.
        await asyncio.to_thread(self._assert_runnable)
        return None

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        self._assert_runnable()
        return handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        await asyncio.to_thread(self._assert_runnable)
        return await handler(request)
