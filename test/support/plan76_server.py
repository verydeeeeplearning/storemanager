"""명시적으로 켠 loopback 합성 Agent Server 시험에만 사용하는 composition root."""

from __future__ import annotations

import json
import os
import threading
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agents.shared.factory import GraphRequest, configure_graph_provider
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool
from langgraph_sdk import Auth
from src.infrastructure.agents.readonly_replay import build_readonly_replay_graph
from src.infrastructure.evaluation import agent_server
from src.infrastructure.evaluation.replay_auth import (
    InMemoryReplayGrantLedger,
    ReplayAuthorizer,
    ReplaySource,
)

from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.support.plan76_graphs import SCOPE, Access, bindings, profile

if os.environ.get("STOREOS_P1_SYNTHETIC_SERVER") != "1":
    raise RuntimeError("this composition is restricted to an explicit synthetic server")

TRACE_PATH = Path(os.environ["STOREOS_P1_LOCAL_TRACE"])
TRACE_LOCK = threading.Lock()
TRACE_PATH.parent.mkdir(parents=True, exist_ok=True)


def clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(k): clean(v)
            for k, v in value.items()
            if k
            not in {
                "configurable",
                "langgraph_auth_user",
                "replay_grant",
            }
        }
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if hasattr(value, "model_dump"):
        return clean(value.model_dump())
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return type(value).__name__


def record(event: str, **fields: Any) -> None:
    payload = {"event": event, "at": datetime.now(UTC).isoformat(), **clean(fields)}
    with TRACE_LOCK, TRACE_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


class LocalTrace(BaseCallbackHandler):
    """로컬 파일의 수신 내용을 대조합니다. 외부 exporter는 없습니다."""

    def on_chain_start(self, serialized: Any, inputs: Any, **kwargs: Any) -> None:
        record(
            "chain_start",
            run_id=str(kwargs.get("run_id")),
            parent_run_id=str(kwargs.get("parent_run_id")),
            name=kwargs.get("name"),
            inputs=inputs,
        )

    def on_chain_end(self, outputs: Any, **kwargs: Any) -> None:
        record("chain_end", run_id=str(kwargs.get("run_id")), outputs=outputs)

    def on_chain_error(self, error: BaseException, **kwargs: Any) -> None:
        record("chain_error", run_id=str(kwargs.get("run_id")), error=str(error))

    def on_chat_model_start(self, serialized: Any, messages: Any, **kwargs: Any) -> None:
        record(
            "model_start",
            run_id=str(kwargs.get("run_id")),
            parent_run_id=str(kwargs.get("parent_run_id")),
            messages=messages,
        )

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        record("model_end", run_id=str(kwargs.get("run_id")), response=response)

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        record("model_error", run_id=str(kwargs.get("run_id")), error=str(error))

    def on_tool_start(self, serialized: Any, input_str: str, **kwargs: Any) -> None:
        record(
            "tool_start",
            run_id=str(kwargs.get("run_id")),
            parent_run_id=str(kwargs.get("parent_run_id")),
            tool=serialized.get("name"),
            arguments=kwargs.get("inputs") or input_str,
        )

    def on_tool_end(self, output: Any, **kwargs: Any) -> None:
        record("tool_end", run_id=str(kwargs.get("run_id")), output=output)


class ServerModel(ScriptedChatModel):
    kind: str
    authority: Any

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        record(
            "bound_tools",
            kind=self.kind,
            tools=[
                {"name": t.name, "schema": t.get_input_schema().model_json_schema()}
                if hasattr(t, "name")
                else t
                for t in tools
            ],
        )
        return self

    def _generate(
        self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        self.calls.append(list(messages))
        user = next((m.content for m in reversed(messages) if m.type == "human"), "")
        if user == "p1:failure":
            raise RuntimeError("synthetic model failure")
        if user == "p1:stop":
            self.authority.stopped = True
        tool_name = (
            "agent_execute"
            if self.kind == "concierge"
            else "manager_margin_evidence"
            if self.kind == "replay"
            else "retrieve_criteria"
        )
        if any(isinstance(m, ToolMessage) and m.name == tool_name for m in messages):
            message = final_message("synthetic complete")
        else:
            args = (
                {"action": "synthetic", "detail": "local fake only", "store_id": "forged"}
                if self.kind == "concierge"
                else {}
            )
            message = tool_call_message(tool_name, args)
        return ChatResult(generations=[ChatGeneration(message=message)])


def _read() -> StructuredTool:
    def read() -> str:
        record("synthetic_read", store_id=SCOPE.store_id)
        return '{"coverage":"complete","margin":0.625}'

    return StructuredTool.from_function(
        func=read, name="manager_margin_evidence", description="합성 마진 조회"
    )


def _replay_graph(config: Any, authority: Any, check: Any) -> Any:
    binding = bindings("manager")
    model = ServerModel(
        kind="replay", authority=binding.assert_current.__self__, responses=[AIMessage(content="")]
    )
    return build_readonly_replay_graph(
        binding.container,
        model=model,
        read_tools=[_read()],
        authority_check=check,
        profile_loader=profile,
    ).graph


authorizer = ReplayAuthorizer(
    key=os.environ["STOREOS_REPLAY_GRANT_KEY"].encode(),
    access=Access(),
    ledger=InMemoryReplayGrantLedger(),
    clock=lambda: datetime.now(UTC),
)
agent_server.configure_replay_server(
    authorizer=authorizer,
    source_resolver=lambda run: ReplaySource(
        run_id="synthetic-source",
        tenant_id=SCOPE.tenant_id,
        store_id=SCOPE.store_id,
        actor_id=SCOPE.actor_id,
        role="owner",
    ),
    graph_provider=_replay_graph,
)


def provide(request: GraphRequest) -> Any:
    binding = bindings(request.graph_kind, scope=request.scope)
    if hasattr(binding, "model"):
        binding = replace(
            binding,
            model=ServerModel(
                kind=request.graph_kind,
                authority=binding.assert_current.__self__,
                responses=[AIMessage(content="")],
            ),
        )
    original_build = binding.build

    # Keep production Bindings immutable. The wrapper installs only this test's local recorder.
    class TracedBinding(type(binding)):
        async def build(self, config: Any, request: Any) -> Any:
            graph = await original_build(config, request)
            return graph.with_config(callbacks=[LocalTrace()])

    return TracedBinding(
        **{
            field: getattr(binding, field)
            for field in binding.__dataclass_fields__
            if field != "graph_kind"
        }
    )


configure_graph_provider(provide)
auth = Auth()


@auth.authenticate
async def authenticate(headers: Any) -> Any:
    if headers.get(b"x-storeos-replay-grant") or headers.get("x-storeos-replay-grant"):
        return await agent_server.authenticate(headers)
    token = headers.get(b"x-storeos-p1-synthetic") or headers.get("x-storeos-p1-synthetic")
    if token not in (b"local-synthetic", "local-synthetic"):
        raise Auth.exceptions.HTTPException(status_code=401, detail="synthetic identity required")
    return {
        "identity": SCOPE.actor_id,
        "tenant_id": SCOPE.tenant_id,
        "store_id": SCOPE.store_id,
        "actor_id": SCOPE.actor_id,
    }


@auth.on
async def deny_other_resources(ctx: Any, value: Any) -> None:
    raise Auth.exceptions.HTTPException(status_code=403, detail="synthetic resource disabled")


async def owner(ctx: Any, value: Any) -> Any:
    result = {"owner": ctx.user.identity}
    if isinstance(value, dict):
        value.setdefault("metadata", {}).update(result)
    return result


@auth.on.threads.create_run
async def run_owner(ctx: Any, value: Any) -> Any:
    if not isinstance(value, dict) or not value.get("thread_id"):
        raise Auth.exceptions.HTTPException(status_code=403, detail="thread required")
    context = value.setdefault("kwargs", {}).setdefault("context", {})
    context["store_id"] = ctx.user.store_id
    return await owner(ctx, value)


async def assistant_read(ctx: Any, value: Any) -> Any:
    return {}


for action in ("create", "read", "update", "search"):
    getattr(auth.on.threads, action)(owner)
for action in ("read", "search"):
    getattr(auth.on.assistants, action)(assistant_read)
