"""Resume the manager's bounded graph pieces within one live request window."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from time import monotonic
from typing import Any

from langchain_core.messages import AIMessage

from src.domain.errors import DomainError, InvalidValue
from src.domain.interfaces.ports import (
    ManagerAgentMessagesPort,
    ManagerAgentWakeupsPort,
    RunContext,
)
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.checkpoint_safety import checkpoint_thread_id, mask_identity_in_model_text
from src.infrastructure.agents.manager_agent import manager_agent_initial_input
from src.infrastructure.agents.tick_driver import (
    PIECE_LIMIT_EVENT,
    AgentGraphDriver,
    piece_recursion_limit,
)
from src.infrastructure.agents.tools.manager_margin_grounding import (
    unverified_terminal_notice,
    withheld_margin_notice,
)
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.tick import DriveOutcome

REQUEST_WINDOW_EVENT = "manager.request_window"


class ManagerRequestWindowReached(DomainError):
    """A checkpointed node may resume under the next request's live lease."""


def _request_wait() -> DriveOutcome:
    return DriveOutcome(done=False, event_name=REQUEST_WINDOW_EVENT, termination_reason="running")


def _final_answer(snapshot: Any) -> str | None:
    """도구가 게시하지 않고 끝난 run의 종료 문장. 두 runner가 이 함수의 결과만 게시한다.

    답변 도구와 같은 근거 대조를 지난 문장만 돌려준다. 보류된 시도 뒤, 또는 도구를 거치지
    않고 마진 근거만 읽은 run의 자유 문장은 고정 안내로 바꾼다.
    """

    values = getattr(snapshot, "values", None)
    messages = values.get("messages", ()) if isinstance(values, Mapping) else ()
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            if message.tool_calls:
                return None
            text = message.text.strip()
            return (
                withheld_margin_notice(messages)
                or (unverified_terminal_notice(messages, text) if text else None)
                or text
                or None
            )
    return None


@dataclass(frozen=True)
class ManagerAgentGraphRunner:
    graph_factory: Callable[[RunContext, Callable[[], None]], Any]
    resolve_context: Callable[[ClaimedRun, Any], RunContext]
    runtime_context_for: Callable[[RunContext], Any]
    wakeups: ManagerAgentWakeupsPort
    messages: ManagerAgentMessagesPort
    deadline_monotonic: Callable[[], float]
    now_monotonic: Callable[[], float] = monotonic
    safety_margin_seconds: float = 30.0
    minimum_call_window_seconds: float = 0.0

    def __post_init__(self) -> None:
        for value in (self.safety_margin_seconds, self.minimum_call_window_seconds):
            if not math.isfinite(value) or value < 0:
                raise InvalidValue("manager request windows must be finite nonnegative seconds")

    def _window_available(self, *, reserve: float) -> bool:
        now, deadline = self.now_monotonic(), self.deadline_monotonic()
        if not math.isfinite(now) or not math.isfinite(deadline):
            raise InvalidValue("manager request requires a finite monotonic deadline")
        return now + reserve + self.safety_margin_seconds < deadline

    def __call__(self, claimed: ClaimedRun, scope: Any) -> DriveOutcome:
        def current() -> RunContext:
            context = self.resolve_context(claimed, scope)
            if context.identity.run_id != claimed.run_id or context.identity.tenant_id != getattr(
                scope, "tenant_id", None
            ):
                raise InvalidValue("manager context differs from its claimed tenant run")
            if context.run_version != claimed.run_version or context.lease_owner != (
                claimed.lease_owner or None
            ):
                raise VersionUnavailable("manager context differs from its actual run lease")
            self.messages.assert_run_lease(context)
            self.wakeups.assert_current(context)
            return context

        context = current()
        if not self._window_available(reserve=self.minimum_call_window_seconds):
            return _request_wait()

        def assert_runnable() -> None:
            current()
            if not self._window_available(reserve=self.minimum_call_window_seconds):
                raise ManagerRequestWindowReached("manager request window reached")

        graph = self.graph_factory(context, assert_runnable)
        driver = AgentGraphDriver(
            graph=graph,
            context_for=lambda _claimed, _scope: self.runtime_context_for(current()),
            initial_input=lambda _claimed, _scope: manager_agent_initial_input(
                {
                    "messages": [
                        {
                            "role": "user",
                            "content": mask_identity_in_model_text(
                                self.wakeups.load_input(current())
                            ),
                        }
                    ],
                }
            ),
            piece_limit=piece_recursion_limit(graph),
        )
        while True:
            try:
                assert_runnable()
                outcome = driver(claimed, scope)
            except ManagerRequestWindowReached:
                # Sync durability keeps the pending node; next request uses None
                # through AgentGraphDriver rather than injecting the source twice.
                return _request_wait()
            if outcome.done:
                if outcome.termination_reason != "completed":
                    return outcome
                context = current()
                if not self._window_available(reserve=0):
                    return _request_wait()
                if self.messages.published_answer(context) is None:
                    config = {
                        "configurable": {
                            "thread_id": checkpoint_thread_id(
                                context.identity.tenant_id, claimed.run_id
                            )
                        }
                    }
                    answer = _final_answer(graph.get_state(config))
                    if answer is None:
                        raise InvalidValue("completed manager graph has no durable answer")
                    self.messages.publish_answer(context, answer, "final-answer")
                return outcome
            if outcome.event_name not in {PIECE_LIMIT_EVENT, "agent.pending"}:
                return outcome
