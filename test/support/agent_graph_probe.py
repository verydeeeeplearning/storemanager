"""조립된 deepagents 그래프를 안쪽에서 읽는 시험 도우미 (PLAN_70 Phase 4).

4.2(general-purpose 부재), 4.12(하위 에이전트 상속), 5.14(매니저 하위 에이전트)가 같은
도우미를 쓴다. 컴파일된 그래프는 `SubAgentMiddleware` 인스턴스를 들고 있지 않으므로
`task` 도구를 통해 읽는다. 읽는 방법이 둘이고, 둘이 어긋나면 설치본 형식이 바뀐 것이다.

1. 존재하지 않는 이름으로 `task` 를 호출하면 허용 목록을 알려 준다(모델 호출 없음).
2. `task` 도구 설명의 `Available agent types` 구간에서 `- 이름: 설명` 줄을 뽑는다.

🔒 읽는 쪽이 눈먼 상태로 초록이 되는 일을 막으려고, 이 도우미를 쓰는 시험은 반드시
general-purpose 가 **실제로 보이는** 양성 대조군(`bare_deep_agent`)을 함께 둔다.
"""

from __future__ import annotations

import dataclasses
import re
from typing import Any

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend
from deepagents.backends.protocol import ExecuteResponse, SandboxBackendProtocol
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool

from test.support.models import ScriptedChatModel

GENERAL_PURPOSE = "general-purpose"

_ALLOWED_MARKER = "the only allowed types are"
_AGENT_LIST_START = "Available agent types and the tools they have access to:"
_AGENT_LIST_END = "Specify subagent_type"


class ControlModel(ScriptedChatModel):
    """양성 대조군 전용 모델 클래스.

    deepagents 의 하네스 프로필 레지스트리는 **프로세스 전역**이고 모델 클래스 이름으로
    조회된다. 운영 조립은 자기가 받은 모델 클래스를 등록하므로(`ScriptedChatModel` 포함),
    대조군이 같은 클래스를 쓰면 다른 시험이 먼저 등록한 순간 general-purpose 가 꺼져
    대조군이 거짓 초록이 된다. 그래서 어떤 조립도 등록하지 않는 별도 클래스를 쓴다.
    """


class ToolRecordingModel(ScriptedChatModel):
    """모델이 **실제로 보는** 도구 이름을 기록한다.

    `tools_by_name` 은 ToolNode 에 등록된 도구 전부이고, 하네스 프로필의 `excluded_tools`
    는 모델 요청에서만 도구를 뺀다. 모델에게 보이는지는 `bind_tools` 인자로만 알 수 있다.
    """

    seen_tool_names: list[frozenset[str]] = []

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        self.seen_tool_names.append(frozenset(_tool_name(tool) for tool in tools))
        return self


def _tool_name(tool: Any) -> str:
    if isinstance(tool, BaseTool):
        return tool.name
    if isinstance(tool, dict):
        function = tool.get("function")
        if isinstance(function, dict):
            return str(function.get("name", ""))
        return str(tool.get("name", ""))
    return str(getattr(tool, "name", tool))


class ShellStateBackend(StateBackend, SandboxBackendProtocol):
    """명령 실행을 지원하는 것으로 보이는 시험용 백엔드.

    deepagents 는 기본 백엔드가 `SandboxBackendProtocol` 이면 내장 `execute` 도구를 모델에게
    보인다. 운영 백엔드(`StateBackend` 기본)는 그렇지 않아서 지금은 숨겨져 있을 뿐이다.
    """

    @property
    def id(self) -> str:
        return "shell-state-test-backend"

    def execute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:
        return ExecuteResponse(output="", exit_code=0, truncated=False)


def with_shell_backend(container: Any) -> Any:
    """컨테이너의 라우팅은 그대로 두고 기본 백엔드만 `ShellStateBackend` 로 바꾼다."""
    original = container.backend
    return dataclasses.replace(
        container, backend=CompositeBackend(default=ShellStateBackend(), routes=original.routes)
    )


def final_reply_model(model_class: type[ScriptedChatModel] = ScriptedChatModel) -> Any:
    """도구 호출 없이 한 번 답하고 끝나는 모델."""
    return model_class(responses=[AIMessage(content="확인했습니다")])


def bare_deep_agent(model: Any) -> Any:
    """프레임워크 기본 그대로의 `create_deep_agent`. general-purpose 가 보이는 상태다."""
    return create_deep_agent(model=model)


def graph_tool_names(graph: Any) -> frozenset[str]:
    """ToolNode 에 등록된 도구 이름 전부(모델에게 숨긴 도구도 포함)."""
    return frozenset(graph.nodes["tools"].bound.tools_by_name)


def subagent_names_by_invalid_call(graph: Any) -> frozenset[str]:
    """방법 1. 없는 이름으로 `task` 를 불러 허용 목록을 받는다."""
    tools = graph.nodes["tools"].bound.tools_by_name
    task = tools.get("task")
    if task is None:
        return frozenset()
    reply = task.func("probe", "__none__", None)
    assert isinstance(reply, str), f"task 도구 응답 형식이 바뀌었다: {reply!r}"
    assert _ALLOWED_MARKER in reply, f"task 도구 응답 형식이 바뀌었다: {reply!r}"
    allowed = reply.split(_ALLOWED_MARKER, 1)[1]
    return frozenset(re.findall(r"`([^`]+)`", allowed))


def subagent_names_by_description(graph: Any) -> frozenset[str]:
    """방법 2. `task` 도구 설명의 에이전트 목록 구간에서 읽는다."""
    tools = graph.nodes["tools"].bound.tools_by_name
    task = tools.get("task")
    if task is None:
        return frozenset()
    text = task.description
    assert _AGENT_LIST_START in text and _AGENT_LIST_END in text, (
        f"task 도구 설명 형식이 바뀌었다: {text[:200]!r}"
    )
    section = text.split(_AGENT_LIST_START, 1)[1].split(_AGENT_LIST_END, 1)[0]
    return frozenset(re.findall(r"^- ([^:\n]+):", section, flags=re.MULTILINE))


def subagent_names(graph: Any) -> frozenset[str]:
    """그래프의 `task` 도구가 허용하는 하위 에이전트 이름. `task` 가 없으면 빈 집합.

    두 읽기 방법이 서로 다른 집합을 내면 설치본 형식이 바뀐 것이므로 실패시킨다.
    """
    by_call = subagent_names_by_invalid_call(graph)
    by_description = subagent_names_by_description(graph)
    assert by_call == by_description, (
        f"하위 에이전트 읽기 방법이 어긋난다: 호출={sorted(by_call)} 설명={sorted(by_description)}"
    )
    return by_call


def model_visible_tool_names(graph: Any, model: ToolRecordingModel) -> frozenset[str]:
    """그래프를 한 번 돌려 모델의 첫 요청에 실린 도구 이름을 돌려준다."""
    model.seen_tool_names.clear()
    graph.invoke(
        {"messages": [{"role": "user", "content": "점검"}]},
        {"recursion_limit": 25, "configurable": {"thread_id": "agent-graph-probe"}},
    )
    assert model.seen_tool_names, "모델이 한 번도 도구를 바인딩받지 못했다"
    return model.seen_tool_names[0]
