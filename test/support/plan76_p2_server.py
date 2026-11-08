"""P2 실제 Agent Server의 합성 조립과 로컬 trace. 운영 기본 공급자가 아닙니다."""

from __future__ import annotations

import atexit
import json
import os
import threading
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from agents.shared.access import auth as auth
from agents.shared.factory import GraphRequest, configure_graph_provider, guarded_container
from agents.shared.seoul_memory import HttpManagerMemory
from agents.shared.seoul_store import SeoulStore, build_seoul_container
from agents.shared.storage import (
    StorageBinding,
    StoragePrincipal,
    StorageServices,
    configure_storage_services,
)
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.infrastructure.agents.readonly_replay import RefusingNotifier, build_readonly_replay_graph
from src.infrastructure.agents.tools.manager_memory import build_manager_memory_tools
from src.infrastructure.evaluation import agent_server
from src.infrastructure.evaluation.replay_auth import (
    InMemoryReplayGrantLedger,
    ReplayAuthorizer,
    ReplaySource,
)

from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.support.plan76_graphs import bindings, profile
from test.support.plan76_p2_seoul import SCOPES, SOURCE, now, source

TRACE = Path(os.environ["STOREOS_P2_LOCAL_TRACE"])
TRACE.parent.mkdir(parents=True, exist_ok=True)
LOCK = threading.Lock()


def clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(k): clean(v)
            for k, v in value.items()
            if k
            not in {
                "configurable",
                "langgraph_auth_user",
            }
        }
    if isinstance(value, (tuple, list)):
        return [clean(v) for v in value]
    if hasattr(value, "model_dump"):
        return clean(value.model_dump())
    return (
        value
        if isinstance(value, (str, int, float, bool)) or value is None
        else type(value).__name__
    )


def record(event: str, **data: Any) -> None:
    with LOCK, TRACE.open("a", encoding="utf-8") as file:
        file.write(
            json.dumps(
                {
                    "event": event,
                    "at": datetime.now(UTC).isoformat(),
                    **clean(data),
                },
                ensure_ascii=False,
            )
            + "\n"
        )


class Trace(BaseCallbackHandler):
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
        record(
            "model_end",
            run_id=str(kwargs.get("run_id")),
            generations=[
                [generation.message for generation in row] for row in response.generations
            ],
        )

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        record("model_error", run_id=str(kwargs.get("run_id")), error=str(error))

    def on_tool_start(self, serialized: Any, input_str: str, **kwargs: Any) -> None:
        record(
            "tool_start",
            run_id=str(kwargs.get("run_id")),
            parent_run_id=str(kwargs.get("parent_run_id")),
            name=serialized.get("name"),
            arguments=kwargs.get("inputs") or input_str,
        )

    def on_tool_end(self, output: Any, **kwargs: Any) -> None:
        record("tool_end", run_id=str(kwargs.get("run_id")), output=output)


def header(headers: Any, key: str) -> str:
    value = headers.get(key.encode()) or headers.get(key) or ""
    return value.decode() if isinstance(value, bytes) else value


def authenticate(headers: Any) -> StoragePrincipal:
    token, ref = header(headers, "x-p2-token"), header(headers, "x-p2-storage-ref")
    cleanup = token.startswith("cleanup-")
    key = token.removeprefix("cleanup-").removeprefix("owner-")
    if key not in SCOPES or key in source().get("revoked", []):
        raise PermissionDenied("synthetic storage identity rejected")
    return StoragePrincipal(
        SCOPES[key],
        ref,
        cleanup,
        header(headers, "x-storeos-replay-grant") or None,
    )


def resolve(ref: str, scope: Any) -> StorageBinding:
    row = source()["records"][ref]
    return StorageBinding(
        ref=ref,
        scope=SCOPES[row["owner"]],
        thread_id=row["thread_id"],
        source_ref=row["source_ref"],
        input_expires_at=datetime.fromisoformat(row["expires_at"]),
    )


configure_storage_services(StorageServices(authenticate=authenticate, resolve=resolve, clock=now))
clients = {
    key: httpx.Client(
        base_url=os.environ["STOREOS_P2_SEOUL_URL"],
        timeout=5,
        trust_env=False,
        headers={"Authorization": f"Bearer synthetic-{key}"},
    )
    for key in SCOPES
}
atexit.register(lambda: [client.close() for client in clients.values()])


class Access:
    def resolve(self, identity: Any) -> ConversationAccess:
        key = next(key for key, scope in SCOPES.items() if scope.tenant_id == identity.tenant_id)
        if key in source().get("revoked", []):
            raise PermissionDenied("synthetic membership revoked")
        return ConversationAccess(
            identity.tenant_id,
            identity.actor_id,
            frozenset({SCOPES[key].store_id}),
            "owner",
        )


def replay_graph(config: Any, authority: Any, check: Any) -> Any:
    from langchain_core.tools import StructuredTool

    key = next(key for key, scope in SCOPES.items() if scope.tenant_id == authority.tenant_id)
    store = SeoulStore(clients[key], store_id=SCOPES[key].store_id, assert_current=check)
    container = build_seoul_container(store=store, notifier=RefusingNotifier())
    tool = StructuredTool.from_function(
        func=lambda: "synthetic margin=0.625",
        name="manager_margin_evidence",
        description="합성 읽기 전용 마진",
    )
    model = ScriptedChatModel(
        responses=[
            tool_call_message("manager_margin_evidence", {}),
            final_message("synthetic replay complete"),
        ]
    )
    return build_readonly_replay_graph(
        container,
        model=model,
        read_tools=[tool],
        authority_check=check,
        profile_loader=profile,
    ).graph


agent_server.configure_replay_server(
    authorizer=ReplayAuthorizer(
        key=b"p2-synthetic-replay-key-32-bytes-only",
        access=Access(),
        ledger=InMemoryReplayGrantLedger(),
        clock=now,
    ),
    source_resolver=lambda run: ReplaySource(
        run_id="synthetic-source",
        tenant_id=SCOPES["a"].tenant_id,
        store_id=SCOPES["a"].store_id,
        actor_id=SCOPES["a"].actor_id,
        role="owner",
    ),
    graph_provider=replay_graph,
)


class Model(ScriptedChatModel):
    kind: str
    binding_ref: str

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        record(
            "bound_tools",
            kind=self.kind,
            tools=[
                {"name": tool.name, "schema": tool.tool_call_schema.model_json_schema()}
                if hasattr(tool, "name")
                else tool
                for tool in tools
            ],
        )
        return self

    def _generate(
        self,
        messages: Any,
        stop: Any = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(list(messages))
        text = next(
            (message.content for message in reversed(messages) if message.type == "human"), ""
        )
        if text == "p2:expire":
            data = source()
            data["now"] = data["records"][self.binding_ref]["expires_at"]
            pending = SOURCE.with_suffix(".model-swap")
            pending.write_text(json.dumps(data), encoding="utf-8")
            pending.replace(SOURCE)
        if text in {"p2:write-file", "p2:read-file", "p2:read-other"}:
            name = "write_file" if text == "p2:write-file" else "read_file"
            previous = [
                message
                for message in messages
                if isinstance(message, ToolMessage) and message.name == name
            ]
            if previous:
                if text == "p2:read-file":
                    assert "P2 SEOUL FILE SENTINEL" in previous[-1].content
                response = final_message("synthetic filesystem confirmed")
            else:
                arguments = {"file_path": "/store/profile/p2-synthetic.txt"}
                if name == "write_file":
                    arguments["content"] = "P2 SEOUL FILE SENTINEL"
                response = tool_call_message(name, arguments)
        elif text in {"p2:remember", "p2:recall"}:
            name = "memory_write" if text == "p2:remember" else "memory_query"
            previous = [
                message
                for message in messages
                if isinstance(message, ToolMessage) and message.name == name
            ]
            if previous:
                if text == "p2:recall":
                    assert "P2 합성 선호" in previous[-1].content
                response = final_message("synthetic memory confirmed")
            else:
                arguments = (
                    {"category": "owner_preference", "text": "P2 합성 선호"}
                    if text == "p2:remember"
                    else {"query": "P2 합성"}
                )
                response = tool_call_message(name, arguments)
        elif self.kind == "concierge":
            response = (
                final_message("synthetic complete")
                if any(isinstance(message, ToolMessage) for message in messages)
                else tool_call_message(
                    "agent_execute", {"action": "synthetic", "detail": "fake only"}
                )
            )
        else:
            response = (
                final_message("synthetic complete")
                if any(isinstance(message, ToolMessage) for message in messages)
                else tool_call_message("retrieve_criteria", {})
            )
        return ChatResult(generations=[ChatGeneration(message=response)])


def provide(request: GraphRequest) -> Any:
    binding = bindings(request.graph_kind, scope=request.scope)
    if hasattr(binding, "container"):
        key = next(key for key, scope in SCOPES.items() if scope == request.scope)
        store = SeoulStore(
            clients[key], store_id=request.scope.store_id, assert_current=binding.assert_current
        )
        container = build_seoul_container(store=store, notifier=RefusingNotifier())
        container = guarded_container(container, binding.assert_current)
        model = Model(
            kind=request.graph_kind,
            binding_ref=request.user.storage_ref,
            responses=[AIMessage(content="")],
        )
        updates = {"container": container, "model": model}
        if request.graph_kind == "manager":
            from agents.shared.storage import storage_check_for_user

            check = storage_check_for_user(request.user, thread_id=request.thread_id)
            access = ConversationAccess(
                request.scope.tenant_id,
                request.scope.actor_id,
                frozenset({request.scope.store_id}),
                "owner",
            )
            memory = HttpManagerMemory(
                clients[key],
                access=access,
                store_id=request.scope.store_id,
                assert_current=check,
            )
            updates["tools"] = build_manager_memory_tools(
                memory,
                access=access,
                store_id=request.scope.store_id,
                run_id=resolve(request.user.storage_ref, request.scope).thread_id,
            )
        binding = replace(binding, **updates)

    class Traced(type(binding)):
        async def build(self, config: Any, request: Any) -> Any:
            return (await super().build(config, request)).with_config(callbacks=[Trace()])

    return Traced(
        **{
            key: getattr(binding, key)
            for key, field in binding.__dataclass_fields__.items()
            if key != "graph_kind"
        }
    )


configure_graph_provider(provide)
