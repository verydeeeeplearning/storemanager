"""`create_deep_agent` 의 단일 조립 지점으로, general-purpose 하위 에이전트를 끈다.

PLAN: PLAN_70 Phase 4 (4.2, 4.7) · 설계 §4.11 2번

## 결함

`create_deep_agent` 는 하위 에이전트를 하나도 넘기지 않아도 general-purpose(GP) 하위
에이전트를 자동으로 붙인다(설치본 `deepagents==0.7.5`, `graph.py` 의 GP 삽입 분기). GP 는
부모의 도구를 전부 받지만 부모 `middleware=` 에 넣은 TenantScope·ReviewGate·HITL 은 받지
않는다. 그래서 모델이 `task(subagent_type="general-purpose")` 로 우회하면 patrol 의
`emit_signal`, concierge 의 `agent_execute` 를 매장 범위 고정과 사람 승인 없이 부를 수
있었다.

## 막는 방법 (세 겹)

1. **하네스 프로필 등록.** 조립할 때마다 그 모델의 조회 키로 `HarnessProfile` 을 등록한다.
   프로필은 `general_purpose_subagent.enabled=False` 로 GP 를 끄고, 프레임워크 내장
   `execute` 도구를 `excluded_tools` 로 모델에게서 뺀다.
2. **조립 직후 검사.** 컴파일된 그래프의 `task` 도구가 허용하는 이름에 `general-purpose`
   가 있으면 조립을 실패시킨다. 프로필 키가 모델 객체와 어긋나면 등록은 조용히 빗나가고
   GP 는 남는다. 이 검사가 그 조용한 실패를 조립 실패로 바꾼다.
3. **호출 자리 하나.** `create_deep_agent` 는 이 모듈의 `assemble_deep_agent` 에서만 부른다
   (`test/harness/test_deep_agent_single_assembly.py` 가 강제한다). Phase 5 의 매니저
   에이전트도 이 함수를 거쳐야 같은 보호를 받는다.
4. **하위 에이전트 봉인과 상속 검사** (PLAN_70 Phase 4 · 4.12). 이름 있는 하위 에이전트도
   부모 `middleware=` 를 상속받지 못한다(spec 의 `middleware` 만 받는다). 그래서 조립이 모든
   spec 에 대해 (a) `seal_subagent` 를 다시 적용하고(도구 권위), (b) 도구 등급이 부모 도구의
   최고 등급을 넘지 않는지 보고, (c) 부모 middleware 중 부모 전용으로 분류하지 않은 것을 spec 이
   모두 싣는지 보고, (d) `store_id` 를 받는 도구가 spec 의 매장 범위 대상인지 보고, (e) spec 이
   자체 `permissions` 를 가지면 원장 쓰기 거부가 남아 있는지 본다. 어느 하나라도 어긋나면 조립을
   실패시킨다. 봉인을 거치지 않은 spec 은 이 검사를 통과하지 못한다.

## 키를 모델 객체에서 계산하는 이유

프로필은 모델 키로 조회된다. 문자열 모델이면 그 문자열, 모델 객체면
`provider:identifier`, `identifier`(콜론 포함일 때), `provider` 순이다
(`harness_profiles._harness_profile_for_model`). 운영 모델 `GatewayBoundModel` 은 식별자
속성이 없고 provider 가 클래스 이름에서 파생되므로, 클래스 이름을 하드코딩하지 않고
deepagents 가 조회에 쓰는 것과 같은 함수로 키를 계산한다. 이 두 함수는 내부 모듈
(`deepagents._models`)에 있다. 업그레이드로 어긋나면 `test_langchain_ecosystem.py` 의
필수 심볼 검사와 위 2번의 조립 직후 검사가 먼저 빨개진다.

## 한계

`excluded_tools` 는 모델 요청에서 도구를 빼는 것이고, 도구 노드에 등록된 도구를 지우지는
않는다. 지금 운영 백엔드(`StateBackend` 기본)는 명령 실행을 지원하지 않아 deepagents 가
`execute` 를 스스로 숨기고 있다. 프로필 제외는 백엔드가 바뀌어도 숨김이 유지되게 하는
이중 방어다.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Mapping, Sequence
from typing import Any

from deepagents import (
    GeneralPurposeSubagentProfile,
    HarnessProfile,
    SubAgent,
    create_deep_agent,
    register_harness_profile,
)
from deepagents._models import get_model_identifier, get_model_provider
from deepagents.middleware.filesystem import _check_fs_permission
from langchain.agents.middleware import AgentMiddleware, HumanInTheLoopMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from src.domain.errors import SubagentPolicyError
from src.infrastructure.agents.middleware.guardrails import ModelCallBudget
from src.infrastructure.agents.middleware.kernel_tools import KernelToolMiddleware
from src.infrastructure.agents.middleware.manager_operational_terminal import (
    OperationalTerminalMiddleware,
    PublishedAnswerEndMiddleware,
)
from src.infrastructure.agents.middleware.manager_tool_policy import ManagerServiceToolMiddleware
from src.infrastructure.agents.middleware.review_gate import ReviewGate
from src.infrastructure.agents.middleware.tenant_scope import STORE_ID_ARG, TenantScopeMiddleware
from src.infrastructure.agents.persistence.backend import LEDGER_GLOB
from src.infrastructure.agents.subagent_authority import (
    assert_within_parent_authority,
    seal_subagent,
)

GENERAL_PURPOSE_SUBAGENT = "general-purpose"
"""deepagents 가 자동으로 붙이는 하위 에이전트의 이름."""

BUILTIN_EXECUTE_TOOL = "execute"
"""deepagents 내장 셸 실행 도구. 우리 집행 도구(`agent_execute`)와는 다른 이름이다."""

_HARNESS_PROFILE = HarnessProfile(
    general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
    excluded_tools=frozenset({BUILTIN_EXECUTE_TOOL}),
)

_registered_keys: set[str] = set()
_registration_lock = threading.Lock()

_ALLOWED_TYPES_MARKER = "the only allowed types are"
_PROBE_SUBAGENT_NAME = "__storeos_probe_none__"

PARENT_ONLY_MIDDLEWARE: tuple[type[AgentMiddleware[Any, Any]], ...] = (
    ReviewGate,
    HumanInTheLoopMiddleware,
    KernelToolMiddleware,
    ManagerServiceToolMiddleware,
    OperationalTerminalMiddleware,
    PublishedAnswerEndMiddleware,
)
"""하위 에이전트가 받지 않는 부모 전용 middleware. **목록에 없는 부모 middleware 는 모두 상속한다.**

- `ReviewGate`: 부모의 `emit_signal` 판정을 게이트한다. 하위 에이전트는 그 도구를 받지 못한다.
- `HumanInTheLoopMiddleware`: 부모의 집행 도구(`agent_execute`)를 사람 승인 경계로 감싼다.
  하위 에이전트는 외부 효과 도구를 받지 못한다.
- `KernelToolMiddleware`: 커널 도구 호출을 정책 게이트웨이로 보낸다. 하위 에이전트에는 커널
  도구를 주지 않는다. 주더라도 스텁 도구는 이 middleware 없이 실행되면 실패한다(fail-closed).
- `ManagerServiceToolMiddleware`: 부모의 답변·초안·기억 도구를 검사합니다. 조사 하위 에이전트는
  이 도구를 받지 않고 읽기 adapter의 정책 경계를 사용합니다.
- `OperationalTerminalMiddleware`: 부모가 실제로 남긴 완료·인계 영수증으로만 그래프를 종료합니다.
  조사 하위 에이전트는 업무를 완료·인계하지 않습니다.
- `PublishedAnswerEndMiddleware`: 부모의 실제 저장 답변과 검증된 대기 근거로 추가 생성을 멈춥니다.
  조사 하위 에이전트는 부모의 대화나 업무 결과를 게시하지 않습니다.

새 middleware 를 부모에 추가하면 하위 에이전트도 받아야 조립이 통과한다. 하위 에이전트에 필요
없다고 판단하면 이 목록에 근거와 함께 올린다. 기본이 상속인 것은 새 가드가 하위 에이전트에서
조용히 빠지는 일을 막기 위해서다(`test_subagent_inheritance.py`).
"""

_LEDGER_PATH_SAMPLE = LEDGER_GLOB.replace("**", "probe")
"""원장 쓰기 거부 규칙이 실제로 걸리는지 보려고 쓰는 대표 경로."""


def harness_profile_key(model: str | BaseChatModel) -> str:
    """deepagents 가 이 모델의 하네스 프로필을 조회할 때 쓰는 키.

    문자열 모델은 그 문자열이다. 모델 객체는 deepagents 와 같은 순서로 계산한다.
    키를 만들 수 없으면(provider 도 식별자도 읽지 못함) 등록이 빗나갈 것이므로 실패시킨다.
    """
    if isinstance(model, str):
        return model
    provider = get_model_provider(model)
    identifier = get_model_identifier(model)
    if provider and identifier and ":" not in identifier:
        return f"{provider}:{identifier}"
    if identifier and ":" in identifier:
        return identifier
    if provider:
        return provider
    raise SubagentPolicyError(
        f"하네스 프로필 키를 계산할 수 없다: {type(model).__name__} 에서 provider 와 "
        "식별자를 읽지 못했다. general-purpose 하위 에이전트를 끌 수 없으므로 조립하지 않는다"
    )


def disable_general_purpose(model: str | BaseChatModel) -> str:
    """이 모델의 하네스 프로필에 'GP 끔, 내장 execute 제외'를 멱등으로 등록하고 키를 돌려준다.

    레지스트리는 프로세스 전역이고 같은 키로 다시 등록하면 병합 로그가 쌓인다.
    `/tick` 은 run 마다 조립하므로 키별로 한 번만 등록한다.
    """
    key = harness_profile_key(model)
    with _registration_lock:
        if key not in _registered_keys:
            register_harness_profile(key, _HARNESS_PROFILE)
            _registered_keys.add(key)
    return key


def declared_subagent_names(graph: CompiledStateGraph[Any, Any, Any]) -> frozenset[str]:
    """컴파일된 그래프의 `task` 도구가 허용하는 하위 에이전트 이름. `task` 도구가 없으면 빈 집합.

    컴파일된 그래프는 `SubAgentMiddleware` 인스턴스를 들고 있지 않다. 존재하지 않는 이름으로
    `task` 를 부르면 모델 호출 없이 허용 목록을 알려 주므로 그것을 읽는다.
    읽지 못하면 확인할 수 없다는 뜻이므로 빈 집합이 아니라 실패다.
    """
    tools = _tools_by_name(graph)
    task = tools.get("task")
    if task is None:
        return frozenset()
    func = getattr(task, "func", None)
    if func is None:
        raise SubagentPolicyError("task 도구에서 하위 에이전트 목록을 읽을 수 없다: func 가 없다")
    reply = func("probe", _PROBE_SUBAGENT_NAME, None)
    if not isinstance(reply, str) or _ALLOWED_TYPES_MARKER not in reply:
        raise SubagentPolicyError(
            "task 도구에서 하위 에이전트 목록을 읽을 수 없다: 응답 형식이 바뀌었다 "
            "(deepagents 버전 이동 의심)"
        )
    return frozenset(re.findall(r"`([^`]+)`", reply.split(_ALLOWED_TYPES_MARKER, 1)[1]))


def assert_no_general_purpose(graph: CompiledStateGraph[Any, Any, Any]) -> None:
    """조립된 그래프에 general-purpose 하위 에이전트가 보이면 조립을 실패시킨다."""
    if GENERAL_PURPOSE_SUBAGENT in declared_subagent_names(graph):
        raise SubagentPolicyError(
            f"{GENERAL_PURPOSE_SUBAGENT} 하위 에이전트가 조립에 남았다. 부모 middleware 를 "
            "받지 못하는 우회 경로이므로 조립하지 않는다 "
            "(하네스 프로필 키가 모델과 어긋났을 수 있다)"
        )


def _tools_by_name(graph: CompiledStateGraph[Any, Any, Any]) -> Mapping[str, Any]:
    try:
        return graph.nodes["tools"].bound.tools_by_name  # type: ignore[no-any-return,attr-defined]
    except (KeyError, AttributeError) as exc:
        raise SubagentPolicyError(
            "조립된 그래프에서 도구 목록을 읽을 수 없다 (langgraph 버전 이동 의심)"
        ) from exc


def assert_subagents_inherit_parent(
    subagents: Sequence[Mapping[str, Any]],
    *,
    parent_tools: Sequence[BaseTool],
    parent_middleware: Sequence[AgentMiddleware[Any, Any]],
) -> None:
    """모든 하위 에이전트 spec 이 봉인을 통과하고 부모의 가드를 싣는지 확인한다.

    `deepagents` 는 부모 `middleware=` 를 이름 있는 하위 에이전트에 상속하지 않으므로,
    spec 에 실리지 않은 가드는 하위 에이전트에서 조용히 빠진다. 어긋나면 `SubagentPolicyError`.
    """
    for spec in subagents:
        name = str(spec.get("name", "<unnamed>"))
        seal_subagent(spec)
        assert_within_parent_authority(spec, parent_tools)
        _assert_carries_parent_guards(spec, name, parent_middleware)
        _assert_store_scoped_tools(spec, name)
        _assert_ledger_stays_denied(spec, name)


def _assert_carries_parent_guards(
    spec: Mapping[str, Any], name: str, parent_middleware: Sequence[AgentMiddleware[Any, Any]]
) -> None:
    carried = list(spec.get("middleware") or ())
    for parent in parent_middleware:
        if isinstance(parent, PARENT_ONLY_MIDDLEWARE):
            continue
        matching = [item for item in carried if isinstance(item, type(parent))]
        if not matching:
            raise SubagentPolicyError(
                f"subagent {name!r} 가 부모 middleware {type(parent).__name__} 를 싣지 않았다 "
                "- deepagents 는 부모 middleware 를 이름 있는 하위 에이전트에 상속하지 않는다. "
                "spec 의 middleware 에 실어야 하고, 하위 에이전트에 필요 없다면 "
                "PARENT_ONLY_MIDDLEWARE 에 근거와 함께 올린다"
            )
        if isinstance(parent, ModelCallBudget):
            larger = [
                item.max_model_calls
                for item in matching
                if isinstance(item, ModelCallBudget)
                and item.max_model_calls > parent.max_model_calls
            ]
            if larger:
                raise SubagentPolicyError(
                    f"subagent {name!r} 의 ModelCallBudget 상한 {larger[0]} 가 부모 상한 "
                    f"{parent.max_model_calls} 보다 크다 - 하위 에이전트 상한은 부모 이하여야 한다"
                )


def _assert_store_scoped_tools(spec: Mapping[str, Any], name: str) -> None:
    """`store_id` 를 인자로 받는 도구는 모두 spec 의 매장 범위 주입 대상이어야 한다."""
    scoped: set[str] = set()
    for item in spec.get("middleware") or ():
        if isinstance(item, TenantScopeMiddleware):
            scoped |= set(item.tool_names)
    for tool in spec.get("tools") or ():
        arguments = getattr(tool, "args", None) or {}
        tool_name = str(getattr(tool, "name", tool))
        if STORE_ID_ARG in arguments and tool_name not in scoped:
            raise SubagentPolicyError(
                f"subagent {name!r} 의 도구 {tool_name!r} 는 {STORE_ID_ARG} 를 인자로 받는데 "
                "TenantScopeMiddleware 의 주입 대상이 아니다 - 모델이 다른 매장을 고를 수 있다"
            )


def _assert_ledger_stays_denied(spec: Mapping[str, Any], name: str) -> None:
    """spec 이 자체 `permissions` 를 가지면 부모 규칙을 통째로 대체한다. 원장 쓰기 거부는 남긴다."""
    own = spec.get("permissions")
    if own is None:
        return
    if _check_fs_permission(list(own), "write", _LEDGER_PATH_SAMPLE) != "deny":
        raise SubagentPolicyError(
            f"subagent {name!r} 의 permissions 가 원장({LEDGER_GLOB}) 쓰기 거부를 잃었다 "
            "- spec 의 permissions 는 부모 규칙을 통째로 대체한다"
        )


def assemble_deep_agent(  # noqa: PLR0913
    *,
    model: str | BaseChatModel,
    tools: Sequence[BaseTool],
    subagents: Sequence[SubAgent] | None,
    middleware: Sequence[AgentMiddleware[Any, Any]],
    backend: Any,
    permissions: Any,
    context_schema: type[Any],
    store: Any,
    checkpointer: BaseCheckpointSaver[Any] | None,
    system_prompt: str | None = None,
    skills: Sequence[str] | None = None,
) -> CompiledStateGraph[Any, Any, Any]:
    """Store OS 가 `create_deep_agent` 를 부르는 유일한 자리.

    호출 전에 하위 에이전트 spec 의 봉인과 상속을 확인하고, GP 끄기 프로필을 등록한다. 호출
    직후에는 GP 가 남았는지 확인한다.
    """
    specs = list(subagents or [])
    assert_subagents_inherit_parent(specs, parent_tools=tools, parent_middleware=middleware)
    disable_general_purpose(model)
    graph = create_deep_agent(
        model=model,
        tools=list(tools),
        subagents=specs,
        middleware=list(middleware),
        backend=backend,
        permissions=permissions,
        context_schema=context_schema,
        store=store,
        checkpointer=checkpointer,
        system_prompt=system_prompt,
        skills=list(skills) if skills is not None else None,
    )
    assert_no_general_purpose(graph)
    return graph
