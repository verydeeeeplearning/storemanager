"""P3 실제 Native Server. 기존 조립과 callback을 재사용하는 합성 평가만 허용합니다."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import httpx
from agents.replay.remote import HttpReplayProvider
from agents.shared.access import auth as auth
from agents.shared.execution_access import HttpExecutionAuthority
from agents.shared.factory import configure_graph_provider
from agents.shared.storage import configure_storage_services
from langchain_core.messages import ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from src.infrastructure.evaluation import agent_server

from test.support import plan76_p2_server as p2
from test.support.models import tool_call_message

client = httpx.Client(
    base_url=p2.clients["a"].base_url,
    timeout=10,
    trust_env=False,
    headers={"x-storeos-agent-service": "p3-synthetic-service-only"},
)
remote = HttpExecutionAuthority(client)
configure_storage_services(remote.services(clock=p2.now))
p2.resolve = remote.resolve


class Model(p2.Model):
    def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any):
        text = next(
            (message.content for message in reversed(messages) if message.type == "human"), ""
        )
        if text == "p3:stop" and not any(isinstance(message, ToolMessage) for message in messages):
            response = client.post("/synthetic/source-stop/" + self.binding_ref)
            response.raise_for_status()
            return ChatResult(
                generations=[ChatGeneration(message=tool_call_message("retrieve_criteria", {}))]
            )
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def provide(request: Any):
    binding = p2.provide(request)
    if hasattr(binding, "model"):
        binding = replace(
            binding,
            model=Model(
                kind=request.graph_kind,
                binding_ref=request.user.storage_ref,
                responses=binding.model.responses,
            ),
        )
    return binding


configure_graph_provider(provide)

agent_server.configure_replay_graph_provider(HttpReplayProvider(remote, p2.replay_graph))
